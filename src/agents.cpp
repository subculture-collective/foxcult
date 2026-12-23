#include "agents.h"

#include "address.h"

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

constexpr const char *STALE = "The tab has another document by now.";
constexpr const char *ASKS = "The page asks the user whether to leave it.";

static QByteArray randomHex(int bytes)
{
    QByteArray random(bytes, Qt::Uninitialized);
    for (char &byte : random)
        byte = char(QRandomGenerator::system()->generate());
    return random.toHex();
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
        for (const Call &call : std::as_const(m_calls))
            delete call.limit;
        m_calls.clear();
        for (auto client = clients.begin(); client != clients.end(); ++client) {
            client.key()->disconnect(this);
            QJsonObject said = refusal("ended", "Foxcult no longer takes requests from programs.");
            said["over"] = true;
            send(client.key(), said);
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
    // First, so that the one who closed a tab hears of that before its grant ends with the tab.
    settleAll();
    // A copy, because a grant without its tab ends here.
    for (const QVariant &item : QVariantList(m_grants)) {
        const QVariantMap grant = item.toMap();
        const quint64 tab = grant["tab"].toULongLong();
        if (tab && std::none_of(tabs.begin(), tabs.end(), [&](const QVariant &item) {
                return item.toMap()["id"].toULongLong() == tab; }))
            end(grant["number"].toInt(), "ended", "The tab was closed.");
    }
}

void Agents::setLeavePrompt(const QVariantMap &prompt)
{
    m_leavePrompt = prompt;
    settleAll();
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
    // Nothing more is read while its request waits for the user, or its command for Foxcult.
    while (m_clients.contains(socket) && !m_clients[socket].call
           && at(m_requests, m_clients[socket].number) < 0) {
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
                return {{"ok", true}, {"session", grant->session}};
            }
        }
        QJsonObject over = refusal("ended", "This grant has ended.");
        over["over"] = true;
        return over;
    }
    if (what == "tabs" || what == "open" || what == "go" || what == "back" || what == "forward"
        || what == "reload" || what == "focus" || what == "close") {
        if (!client.number)
            return refusal("refused", "The user has not granted this program any tabs.");
        return control(socket, what, question);
    }
    return refusal("invalid", "Foxcult does not know this request.");
}

// Checks a command and begins it. Returns a refusal, or nothing if the reply comes later.
QJsonObject Agents::control(QLocalSocket *socket, const QString &what, const QJsonObject &question)
{
    const int number = m_clients[socket].number;
    if (what == "tabs") {
        QVariantList ids;
        for (const QVariantMap &tab : tabsOf(number))
            ids.append(tab["id"]);
        const int call = begin(socket, {socket, what});
        Q_EMIT engineWanted({{"number", call}, {"what", what}, {"tabs", ids}});
        return {};
    }

    const QVariantMap grant = m_grants[at(m_grants, number)].toMap();
    const int container = grant["container"].toInt();
    QVariantMap tab;
    if (what == "open") {
        if (grant["tab"].toULongLong())
            return refusal("refused", "A grant for one tab cannot open new ones.");
    } else {
        // Only a number that this program was given counts.
        const int given = question["tab"].toInt();
        const quint64 id = given > 0 ? m_granted[number].tabs.key(given) : 0;
        tab = tabOf(number, id);
        if (tab.isEmpty())
            return refusal("missing", "This grant has no tab with this number.");
    }
    for (const QVariant &item : std::as_const(m_spaces)) {
        const QVariantMap space = item.toMap();
        if (space["container"].toInt() != container)
            continue;
        if (space["archived"].toBool())
            return refusal("refused", "This Space is archived.");
        if (space["missing"].toBool())
            return refusal("refused", "This Space's container is missing.");
    }

    QVariantMap command{{"what", what}};
    if (what == "open" || what == "go") {
        const QString url = QString::fromUtf8(loadable(question["url"].toString()));
        if (url.isEmpty())
            return refusal("invalid", "Foxcult opens only http and https addresses.");
        // A host that a rule gives to another Space, or the site of another Space's Essential.
        const QString host = hostOf(url);
        const auto elsewhere = [&](const QVariant &item, const char *key) {
            const QVariantMap kept = item.toMap();
            const int own = kept["container"].toInt();
            return own >= 0 && own != container
                   && (key ? hostOf(kept[key].toString()) : kept["host"].toString()) == host;
        };
        if (std::any_of(m_rules.cbegin(), m_rules.cend(),
                        [&](const QVariant &rule) { return elsewhere(rule, nullptr); })
            || std::any_of(m_essentials.cbegin(), m_essentials.cend(),
                           [&](const QVariant &site) { return elsewhere(site, "url"); }))
            return refusal("refused", "Foxcult does not open this address in this Space.");
        command["url"] = url;
        command["container"] = container;
    }
    if (question.contains("document") && what != "focus" && what != "close" && what != "open") {
        const int given = question["document"].toInt();
        if (given <= 0)
            return refusal("invalid", "A document is a number.");
        const quint64 document = m_granted[number].documents.key(given);
        if (!document)
            return refusal("stale", STALE);
        command["document"] = document;
    }

    const quint64 id = tab["id"].toULongLong();
    if (const quint64 asking = m_leavePrompt.value("tab").toULongLong();
        asking && what != "open" && what != "focus") {
        if (asking == id)
            return refusal("asks", ASKS);
        // Gecko closes no tab meanwhile, and another page's question would answer this one with Stay.
        return refusal("busy", "A page asks the user whether to leave it. Try again after the answer.");
    }
    // Gecko closes one tab at a time.
    if (what == "close" && std::any_of(m_calls.cbegin(), m_calls.cend(),
                                       [](const Call &call) { return call.what == "close"; }))
        return refusal("busy", "Another tab is closing. Try again in a moment.");
    if (what == "go" || what == "back" || what == "forward" || what == "reload") {
        // Gecko gives a tab a page only when it is first shown.
        if (tab["discarded"].toBool())
            return refusal("refused", "This tab has not loaded since Foxcult started. Focus it first.");
        if (tab["crashed"].toBool())
            return refusal("refused", "This tab's page has crashed.");
    }
    // What puts another page in front.
    if (what == "focus" || tab["active"].toBool()) {
        Q_EMIT look();
        if (m_busy)
            return refusal("busy", "The user is busy in Foxcult. Try again in a moment.");
    }

    Call waiting{socket, what, id};
    waiting.restored = what == "focus" && tab["discarded"].toBool();
    const int call = begin(socket, waiting);
    if (what == "focus") {
        Q_EMIT focusWanted(id);
        settle(call);
    } else if (what == "close") {
        Q_EMIT closeWanted(id);
    } else {
        command["number"] = call;
        if (id)
            command["tab"] = id;
        Q_EMIT engineWanted(command);
    }
    return {};
}

int Agents::begin(QLocalSocket *socket, const Call &waiting)
{
    const int call = ++m_lastCall;
    Call &added = m_calls[call] = waiting;
    added.limit = new QTimer(this);
    added.limit->setSingleShot(true);
    connect(added.limit, &QTimer::timeout, this, [this, call] {
        finish(call, refusal("timeout", "Nothing came in 30 seconds. It may still happen."));
    });
    added.limit->start(m_limit);
    m_clients[socket].call = call;
    return call;
}

void Agents::done(const QVariantMap &result)
{
    const int call = result["number"].toInt();
    if (!m_calls.contains(call))
        return;
    m_calls[call].result = result;
    const QString error = result["error"].toString();
    if (error == "stale")
        finish(call, refusal("stale", STALE));
    else if (!error.isEmpty())
        finish(call, refusal("refused", "Foxcult could not do this."));
    else
        settle(call);
}

void Agents::settleAll()
{
    for (const int call : m_calls.keys())
        settle(call);
}

// Answers a command once the engine and the tab list have what it waits for.
void Agents::settle(int call)
{
    if (!m_calls.contains(call))
        return;
    const Call waiting = m_calls[call];
    const int number = m_clients[waiting.socket].number;
    const QString &what = waiting.what;
    const QString session = m_granted[number].session;

    if (what == "tabs") {
        if (waiting.result.isEmpty())
            return;
        const QVariantMap documents = waiting.result["documents"].toMap();
        QJsonArray tabs;
        for (const QVariantMap &tab : tabsOf(number)) {
            const QVariant document = documents.value(tab["id"].toString());
            tabs.append(entry(number, tab, document.isValid()
                ? QVariantMap{{"document", document}} : QVariantMap()));
        }
        return finish(call, {{"ok", true}, {"session", session}, {"tabs", tabs}});
    }

    // A new tab is known only from the engine's answer.
    const quint64 id = what == "open" ? waiting.result["tab"].toULongLong() : waiting.tab;
    if (!id)
        return;
    const QVariantMap tab = tabOf(number, id);
    if (what == "close") {
        if (std::none_of(m_tabs.cbegin(), m_tabs.cend(), [id](const QVariant &item) {
                return item.toMap()["id"].toULongLong() == id; }))
            return finish(call, {{"ok", true}, {"session", session},
                                 {"tab", m_granted[number].tabs.value(id)}});
        // The page asks before it closes.
        if (m_leavePrompt.value("tab").toULongLong() == id)
            finish(call, refusal("asks", ASKS));
        return;
    }
    if (tab.isEmpty()) {
        // The list can be a moment behind the engine for a new tab.
        if (what != "open")
            finish(call, refusal("missing", "The tab is gone."));
        return;
    }
    if (what == "focus") {
        if (!tab["active"].toBool())
            return;
        if (!waiting.looking) {
            m_calls[call].looking = true;
            Q_EMIT engineWanted({{"number", call}, {"what", "look"}, {"tab", id},
                                 {"restored", waiting.restored}});
            return;
        }
    } else if (what != "open" && m_leavePrompt.value("tab").toULongLong() == id) {
        return finish(call, refusal("asks", ASKS));
    }
    if (waiting.result.isEmpty())
        return;
    QJsonObject reply = entry(number, tab, waiting.result);
    reply["ok"] = true;
    reply["session"] = session;
    finish(call, reply);
}

void Agents::finish(int call, const QJsonObject &reply)
{
    if (!m_calls.contains(call))
        return;
    const Call waiting = m_calls.take(call);
    waiting.limit->deleteLater();
    m_clients[waiting.socket].call = 0;
    send(waiting.socket, reply);
    hear(waiting.socket); // What it sent meanwhile.
}

// Drops the command that a connection waits for.
void Agents::forget(QLocalSocket *socket)
{
    for (auto call = m_calls.begin(); call != m_calls.end();) {
        if (call->socket == socket) {
            call->limit->deleteLater();
            call = m_calls.erase(call);
        } else {
            ++call;
        }
    }
}

// The granted tabs that are open.
QList<QVariantMap> Agents::tabsOf(int number) const
{
    const QVariantMap grant = m_grants[at(m_grants, number)].toMap();
    const quint64 only = grant["tab"].toULongLong();
    QList<QVariantMap> found;
    for (const QVariant &item : m_tabs) {
        const QVariantMap tab = item.toMap();
        if (only ? tab["id"].toULongLong() == only
                 : tab["container"].toInt() == grant["container"].toInt())
            found.append(tab);
    }
    return found;
}

QVariantMap Agents::tabOf(int number, quint64 id) const
{
    for (const QVariantMap &tab : tabsOf(number)) {
        if (tab["id"].toULongLong() == id)
            return tab;
    }
    return {};
}

// A program gets its own numbers, because Gecko's would tell how much else is open.
static int numbered(QHash<quint64, int> &known, quint64 id)
{
    if (!known.contains(id))
        known.insert(id, int(known.size()) + 1);
    return known[id];
}

// A tab as a program sees it. The engine knows its page better than the list, which can lag.
QJsonObject Agents::entry(int number, const QVariantMap &tab, const QVariantMap &page)
{
    Grant &grant = m_granted[number];
    QJsonObject entry{{"tab", numbered(grant.tabs, tab["id"].toULongLong())},
                      {"title", page.value("title", tab["title"]).toString()},
                      {"url", page.value("url", tab["url"]).toString()},
                      {"active", tab["active"].toBool()}};
    if (const quint64 document = page.value("document").toULongLong())
        entry["document"] = numbered(grant.documents, document);
    return entry;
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
    const QByteArray token = randomHex(32);
    const QString session = QString::fromLatin1(randomHex(8));
    m_granted.insert(number, {token, session, {}, {}});
    Q_EMIT requestsChanged();
    Q_EMIT grantsChanged();
    for (auto client = m_clients.begin(); client != m_clients.end(); ++client) {
        if (client->number == number) {
            QLocalSocket *socket = client.key();
            send(socket, {{"ok", true}, {"token", QString::fromLatin1(token)}, {"session", session}});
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
    QJsonObject said = refusal(error, message);
    said["over"] = true;
    for (QLocalSocket *socket : std::as_const(gone)) {
        forget(socket);
        send(socket, said);
        socket->disconnectFromServer();
    }
}

void Agents::left(QLocalSocket *socket)
{
    const Client client = m_clients.take(socket);
    forget(socket);
    if (client.owner)
        end(client.number, "ended", "The program that held the grant has ended.");
}
