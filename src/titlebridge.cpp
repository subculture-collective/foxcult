#include "titlebridge.h"
#include "protocol.h"

#include <algorithm>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QRandomGenerator>
#include <QSocketNotifier>
#include <QTimer>
#include <QSet>
#include <QUrl>

using namespace Protocol;

static const QStringList spaces{"Work", "Personal"};

static QString helperPath()
{
    return QCoreApplication::applicationDirPath() + "/omafoxx-helper";
}

TitleBridge::~TitleBridge()
{
    if (listener >= 0)
        close(listener);
}

bool TitleBridge::prepare(QProcessEnvironment &env)
{
    const auto home = env.value("HOME");
    const auto path = home + manifest;
    QFile file(path);
    const QJsonObject registration{
        {"name", "omafoxx"}, {"description", "Omafoxx tab title"},
        {"path", helperPath()}, {"type", "stdio"},
        {"allowed_extensions", QJsonArray{extensionId}}
    };
    const auto json = QJsonDocument(registration).toJson();
    if (!QDir().mkpath(QFileInfo(path).absolutePath())
        || !file.open(QIODevice::NewOnly | QIODevice::WriteOnly)
        || file.write(json) != json.size() || !file.flush())
        return false;

    sockaddr_un addr{};
    listener = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (listener < 0 || !address(addr, QFile::encodeName(home))
        || bind(listener, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) || listen(listener, 4))
        return false;

    quint32 random[credentialSize / (2 * sizeof(quint32))];
    QRandomGenerator::system()->fillRange(random);
    key = QByteArray(reinterpret_cast<const char *>(random), sizeof(random)).toHex();
    env.insert("OMAFOXX_KEY", QString::fromLatin1(key));
    env.insert("OMAFOXX_PID", QString::number(QCoreApplication::applicationPid()));

    auto *ready = new QSocketNotifier(listener, QSocketNotifier::Read, this);
    connect(ready, &QSocketNotifier::activated, this, &TitleBridge::acceptHelper);
    return true;
}

static bool isHelper(int fd, qint64 browserPid)
{
    const auto pid = peerPid(fd);
    if (pid <= 0 || browserPid <= 0)
        return false;
    const auto proc = QString("/proc/%1/").arg(pid);
    if (QFileInfo(proc + "exe").symLinkTarget() != helperPath())
        return false;

    QFile status(proc + "status");
    if (!status.open(QIODevice::ReadOnly))
        return false;
    for (const auto &line : status.readAll().split('\n')) {
        if (line.startsWith("PPid:"))
            return line.mid(5).trimmed().toLongLong() == browserPid;
    }
    return false;
}

void TitleBridge::acceptHelper()
{
    const int fd = accept4(listener, nullptr, nullptr, SOCK_NONBLOCK | SOCK_CLOEXEC);
    if (fd < 0)
        return;
    if (active >= 0 || !isHelper(fd, browserPid)) {
        close(fd);
        return;
    }

    auto *peer = new QSocketNotifier(fd, QSocketNotifier::Read, this);
    connect(peer, &QObject::destroyed, [fd] { close(fd); });
    QTimer::singleShot(2000, peer, [this, peer, fd] {
        if (active != fd) {
            peer->setEnabled(false);
            peer->deleteLater();
        }
    });
    connect(peer, &QSocketNotifier::activated, this, [this, peer, fd] {
        if (readPacket(fd))
            return;
        peer->setEnabled(false);
        peer->deleteLater();
        if (active == fd) {
            active = -1;
            rows.clear();
            unavailable.clear();
            emit tabsChanged();
            setTitle({});
        }
    });
}

bool TitleBridge::readPacket(int fd)
{
    char buffer[maxFrame];
    const auto size = recv(fd, buffer, sizeof(buffer), MSG_TRUNC);
    if (size <= 0 || size > maxFrame)
        return false;

    const auto packet = QByteArray::fromRawData(buffer, size);
    if (active == -1 && packet == key) {
        active = fd;
        return true;
    }
    if (active != fd)
        return false;

    const auto message = QJsonDocument::fromJson(packet).array();
    if (message.size() != 4 || message[0] != "tabs" || !message[2].isArray() || !message[3].isArray())
        return false;
    const int owner = message[1].toInt(-1);
    if (owner < 0 || (windowId >= 0 && owner != windowId))
        return false;

    QStringList missing;
    for (auto value : message[3].toArray()) {
        if (!spaces.contains(value.toString()) || missing.contains(value.toString()))
            return false;
        missing.append(value.toString());
    }
    QVariantList next;
    QSet<int> ids;
    QString title;
    int selected = 0;
    for (auto value : message[2].toArray()) {
        const auto row = value.toArray();
        const int id = row.at(0).toInt(-1);
        const auto space = row.at(4).toString();
        if (space != "Unassigned" && !spaces.contains(space))
            return false;
        if (row.size() != 5 || id < 0 || ids.contains(id) || !row[1].isString()
            || !row[2].isString() || !row[3].isBool())
            return false;
        ids.insert(id);
        const auto label = row[1].toString();
        if (!label.isValidUtf16() || label.toUcs4().size() > 256
            || std::any_of(label.begin(), label.end(), [](QChar ch) {
                return ch.category() == QChar::Other_Control;
            }))
            return false;
        if (row[3].toBool()) {
            ++selected;
            title = label;
        }
        next.append(QVariantMap{{"id", id}, {"title", label}, {"url", row[2].toString()},
                                {"space", space}, {"active", row[3].toBool()}});
    }
    if (selected != 1)
        return false;
    windowId = owner;
    if (rows != next || missing != unavailable) {
        unavailable = missing;
        rows = next;
        emit tabsChanged();
    }
    setTitle(title);
    return true;
}

bool TitleBridge::command(const QString &action, int id, const QString &value)
{
    if (active < 0 || rows.isEmpty() || (action != "navigate" && action != "create" && !value.isEmpty()))
        return false;
    QJsonArray message{action, windowId, id};
    if (action == "create") {
        if (id != -1 || unavailable.contains(value)
            || (value != "Unassigned" && !spaces.contains(value)))
            return false;
        message.append(value);
    } else {
        const auto target = std::find_if(rows.begin(), rows.end(), [id](const QVariant &row) {
            return row.toMap()["id"].toInt() == id;
        });
        if (target == rows.end())
            return false;
        if (action != "select" && action != "close") {
            if (!target->toMap()["active"].toBool())
                return false;
            if (action == "navigate") {
                const QUrl address(value, QUrl::StrictMode);
                if (!address.isValid() || address.host().isEmpty()
                    || (address.scheme() != "http" && address.scheme() != "https"))
                    return false;
                message.append(address.toString(QUrl::FullyEncoded));
            } else if (action != "back" && action != "forward" && action != "reload") {
                return false;
            }
        }
    }
    const auto data = QJsonDocument(message).toJson(QJsonDocument::Compact);
    return data.size() <= maxFrame
        && send(active, data.constData(), data.size(), MSG_NOSIGNAL) == data.size();
}

void TitleBridge::setTitle(const QString &title)
{
    if (currentTitle != title) {
        currentTitle = title;
        emit titleChanged();
    }
}
