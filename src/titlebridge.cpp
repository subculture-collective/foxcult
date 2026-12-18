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

using namespace Protocol;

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
    if (message.size() != 2 || message[0].toString() != "title" || !message[1].isString())
        return false;
    const auto title = message[1].toString();
    if (!title.isValidUtf16() || title.toUcs4().size() > 256
        || std::any_of(title.begin(), title.end(), [](QChar ch) {
            return ch.category() == QChar::Other_Control;
        }))
        return false;

    setTitle(title);
    return true;
}

void TitleBridge::setTitle(const QString &title)
{
    if (currentTitle != title) {
        currentTitle = title;
        emit titleChanged();
    }
}
