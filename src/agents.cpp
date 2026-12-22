#include "agents.h"

#include <algorithm>

#include <sys/socket.h>
#include <unistd.h>

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLocalSocket>
#include <QRandomGenerator>
#include <QStandardPaths>
#include <QTimer>

constexpr int LONGEST = 64 * 1024; // The longest message.
constexpr int PATIENCE = 2000;     // How long a program may take to say what it wants.
constexpr int MOST = 64;           // Connections at the same time.
constexpr int WAITING = 5;         // Programs that wait for the user at the same time.

// The process at the other end, if it is this user's.
static pid_t peerOf(const QLocalSocket *socket)
{
    ucred peer{};
    socklen_t size = sizeof peer;
    const int file = int(socket->socketDescriptor());
    if (getsockopt(file, SOL_SOCKET, SO_PEERCRED, &peer, &size) || peer.uid != geteuid())
        return 0;
    return peer.pid;
}

// What the user sees. A name must not hide or turn around what stands beside it.
static QString readable(const QString &name, int longest)
{
    QString text;
    for (const QChar c : name.simplified()) {
        if (c.category() != QChar::Other_Control && c.category() != QChar::Other_Format)
            text.append(c);
    }
    return text.size() > longest ? text.left(longest - 1) + u'…' : text;
}

// The programs that led to this one, the nearest last. Only a hint, because a program can be
// called anything.
static QString startedBy(pid_t process)
{
    QStringList names;
    while (process > 1 && names.size() < 5) {
        const QString folder = QStringLiteral("/proc/%1").arg(process);
        const QString name = readable(QFileInfo(QFile::symLinkTarget(folder + "/exe")).fileName(), 30);
        if (name.isEmpty() || name == "systemd")
            break;
        if (names.isEmpty() || names.first() != name)
            names.prepend(name);
        QFile status(folder + "/stat");
        if (!status.open(QIODevice::ReadOnly))
            break;
        // The name in brackets can hold spaces and brackets too. After it come state and parent.
        const QByteArray line = status.readAll();
        process = line.mid(line.lastIndexOf(')') + 2).split(' ').value(1).toInt();
    }
    return names.join(QStringLiteral(" › "));
}

static QJsonObject refusal(const char *error, const QString &message)
{
    return {{"ok", false}, {"error", error}, {"message", message}};
}

static void send(QLocalSocket *socket, const QJsonObject &message)
{
    socket->write(QJsonDocument(message).toJson(QJsonDocument::Compact) + '\n');
    socket->flush();
}

static qsizetype at(const QVariantList &list, int number)
{
    for (qsizetype i = 0; i < list.size(); ++i) {
        if (list[i].toMap()["number"].toInt() == number)
            return i;
    }
    return -1;
}

void Agents::setOn(bool on)
{
    if (on == m_on)
        return;
    m_on = on;
    m_problem.clear();
    if (on) {
        const QString path = agentSocket();
        const QString folder = QFileInfo(path).path();
        const auto mode = QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner;
        connect(&m_server, &QLocalServer::newConnection, this, &Agents::connected,
                Qt::UniqueConnection);
        QLocalSocket other;
        if (!path.isEmpty())
            other.connectToServer(path);
        if (path.isEmpty()) {
            m_problem = "XDG_RUNTIME_DIR is not set.";
        } else if (other.waitForConnected(500)) {
            m_problem = "Another Foxcult already does this.";
        } else {
            QDir().mkpath(folder);
            QFile::setPermissions(folder, mode);
            QLocalServer::removeServer(path); // Left from a crash.
            m_server.setMaxPendingConnections(MOST);
            if (!m_server.listen(path))
                m_problem = m_server.errorString();
        }
    } else {
        m_server.close();
        const auto clients = m_clients;
        m_clients.clear();
        for (auto client = clients.begin(); client != clients.end(); ++client) {
            client.key()->disconnect(this);
            send(client.key(), refusal("ended", "Foxcult no longer takes requests from programs."));
            client.key()->disconnectFromServer();
        }
        m_granted.clear();
        m_requests.clear();
        m_grants.clear();
        Q_EMIT requestsChanged();
        Q_EMIT grantsChanged();
    }
    Q_EMIT onChanged();
}

void Agents::setTabs(const QVariantList &tabs)
{
    m_tabs = tabs;
    Q_EMIT tabsChanged();
    // A copy, because a grant without its tab ends here.
    for (const QVariant &item : QVariantList(m_grants)) {
        const QVariantMap grant = item.toMap();
        const quint64 tab = grant["tab"].toULongLong();
        if (tab && std::none_of(tabs.begin(), tabs.end(), [&](const QVariant &item) {
                return item.toMap()["id"].toULongLong() == tab; }))
            end(grant["number"].toInt(), "ended", "The tab was closed.");
    }
}

void Agents::connected()
{
    while (QLocalSocket *socket = m_server.nextPendingConnection()) {
        connect(socket, &QLocalSocket::disconnected, socket, &QObject::deleteLater);
        if (m_clients.size() >= MOST || !peerOf(socket)) {
            socket->abort();
            continue;
        }
        m_clients.insert(socket, {});
        socket->setReadBufferSize(LONGEST + 1);
        connect(socket, &QLocalSocket::disconnected, this, [this, socket] { left(socket); });
        connect(socket, &QLocalSocket::readyRead, this, [this, socket] { hear(socket); });
        QTimer::singleShot(PATIENCE, socket, [this, socket] {
            if (!m_clients.value(socket).number)
                socket->abort();
        });
        hear(socket);
    }
}

void Agents::hear(QLocalSocket *socket)
{
    // Nothing more is read while its request waits for the user.
    while (m_clients.contains(socket) && at(m_requests, m_clients[socket].number) < 0) {
        if (!socket->canReadLine()) {
            if (socket->bytesAvailable() > LONGEST)
                socket->abort();
            return;
        }
        const QJsonObject reply =
            answer(socket, QJsonDocument::fromJson(socket->readLine()).object());
        if (!reply.isEmpty())
            send(socket, reply);
    }
}

// Returns nothing if the user has to answer first.
QJsonObject Agents::answer(QLocalSocket *socket, const QJsonObject &question)
{
    Client &client = m_clients[socket];
    const QString what = question["do"].toString();
    if (what == "ask" && !client.number) {
        const QString name = readable(question["name"].toString(), 40);
        if (name.isEmpty())
            return refusal("invalid", "The program has to say its name.");
        if (m_requests.size() >= WAITING)
            return refusal("busy", "Other programs wait for the user already.");
        client = {++m_last, true};
        m_requests.append(QVariantMap{{"number", client.number}, {"name", name},
                                      {"startedBy", startedBy(peerOf(socket))}});
        Q_EMIT requestsChanged();
        return {};
    }
    if (what == "join" && !client.number) {
        const QByteArray token = question["token"].toString().toLatin1();
        for (auto grant = m_granted.cbegin(); grant != m_granted.cend(); ++grant) {
            if (grant->token == token) {
                client.number = grant.key();
                return {{"ok", true}};
            }
        }
        return refusal("ended", "This grant has ended.");
    }
    if (what == "tabs" && client.number)
        return {{"ok", true}, {"tabs", tabsOf(client.number)}};
    if (what == "tabs")
        return refusal("refused", "The user has not granted this program any tabs.");
    return refusal("invalid", "Foxcult does not know this request.");
}

QJsonArray Agents::tabsOf(int number)
{
    const QVariantMap grant = m_grants[at(m_grants, number)].toMap();
    const quint64 only = grant["tab"].toULongLong();
    Grant &granted = m_granted[number];
    QJsonArray found;
    for (const QVariant &item : std::as_const(m_tabs)) {
        const QVariantMap tab = item.toMap();
        const quint64 id = tab["id"].toULongLong();
        if (only ? id != only : tab["container"].toInt() != grant["container"].toInt())
            continue;
        // Its own numbers, because Gecko's would tell how many other tabs there are.
        if (!granted.ids.contains(id))
            granted.ids.insert(id, int(granted.ids.size()) + 1);
        found.append(QJsonObject{{"tab", granted.ids[id]}, {"title", tab["title"].toString()},
                                 {"url", tab["url"].toString()}, {"active", tab["active"].toBool()}});
    }
    return found;
}

void Agents::allow(int number, quint64 tab, int container)
{
    const qsizetype i = at(m_requests, number);
    if (i < 0)
        return;
    QVariantMap grant = m_requests.takeAt(i).toMap();
    grant["tab"] = tab;
    grant["container"] = container;
    m_grants.append(grant);
    QByteArray token(32, Qt::Uninitialized);
    QRandomGenerator::system()->generate(token.begin(), token.end());
    token = token.toHex();
    m_granted.insert(number, {token, {}});
    Q_EMIT requestsChanged();
    Q_EMIT grantsChanged();
    for (auto client = m_clients.begin(); client != m_clients.end(); ++client) {
        if (client->number == number) {
            QLocalSocket *socket = client.key();
            send(socket, {{"ok", true}, {"token", QString::fromLatin1(token)}});
            hear(socket); // What it sent meanwhile.
            break;
        }
    }
}

void Agents::refuse(int number)
{
    if (at(m_requests, number) >= 0)
        end(number, "refused", "You did not allow it.");
}

void Agents::revoke(int number)
{
    if (at(m_grants, number) >= 0)
        end(number, "ended", "You revoked the grant.");
}

// Drops a request or a grant, and tells everyone who uses it.
void Agents::end(int number, const char *error, const QString &message)
{
    if (const qsizetype i = at(m_requests, number); i >= 0) {
        m_requests.removeAt(i);
        Q_EMIT requestsChanged();
    }
    if (const qsizetype i = at(m_grants, number); i >= 0) {
        m_grants.removeAt(i);
        m_granted.remove(number);
        Q_EMIT grantsChanged();
    }
    QList<QLocalSocket *> gone;
    for (auto client = m_clients.begin(); client != m_clients.end();) {
        if (client->number == number) {
            gone.append(client.key());
            client = m_clients.erase(client);
        } else {
            ++client;
        }
    }
    for (QLocalSocket *socket : std::as_const(gone)) {
        send(socket, refusal(error, message));
        socket->disconnectFromServer();
    }
}

void Agents::left(QLocalSocket *socket)
{
    const Client client = m_clients.take(socket);
    if (client.owner)
        end(client.number, "ended", "The program that held the grant has ended.");
}
