#include "instance.h"

#include <cerrno>
#include <cstdio>
#include <cstring>

#include <fcntl.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

#include <QElapsedTimer>
#include <QFile>
#include <QSocketNotifier>
#include <QThread>
#include <QTimer>

constexpr qsizetype LONGEST = 64 * 1024; // The longest message.
constexpr int PATIENCE = 2000;           // How long a sender may take to send it.
constexpr int ANSWER = 10000;            // How long to wait for the answer.
constexpr int STARTING = 10000;          // How long to wait for a Foxcult that starts or closes.
constexpr int MOST = 16;                 // Senders heard at the same time.

static int openDirectory(const QString &path)
{
    return open(QFile::encodeName(path).constData(), O_PATH | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
}

// Through the open directory, because a socket's path may have only 107 bytes.
static sockaddr_un socketAddress(int directory)
{
    sockaddr_un address{};
    address.sun_family = AF_UNIX;
    std::snprintf(address.sun_path, sizeof address.sun_path, "/proc/self/fd/%d/socket", directory);
    return address;
}

static bool sameUser(int socket)
{
    ucred peer{};
    socklen_t size = sizeof peer;
    return !getsockopt(socket, SOL_SOCKET, SO_PEERCRED, &peer, &size) && peer.uid == geteuid();
}

static bool printable(const QByteArray &text)
{
    return std::all_of(text.begin(), text.end(), [](char c) { return c > ' ' && c < 127; });
}

enum class Answer { Queued, Nobody, Silence };

// Nobody means that the address was not queued, so it is safe to send it again.
static Answer send(const QString &root, const QByteArray &message)
{
    const int directory = openDirectory(root);
    const int socket = ::socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    const auto result = [&](Answer answer) {
        ::close(socket);
        ::close(directory);
        return answer;
    };
    // Never follow a link, or use another user's file.
    struct stat info{};
    if (directory < 0 || socket < 0 || fstatat(directory, "socket", &info, AT_SYMLINK_NOFOLLOW)
        || !S_ISSOCK(info.st_mode) || info.st_uid != geteuid())
        return result(Answer::Nobody);
    const timeval limit{PATIENCE / 1000, 0};
    setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof limit);
    const sockaddr_un address = socketAddress(directory);
    if (connect(socket, reinterpret_cast<const sockaddr *>(&address), sizeof address)
        || !sameUser(socket)
        || ::send(socket, message.constData(), message.size(), MSG_NOSIGNAL) != message.size())
        return result(Answer::Nobody);

    QByteArray reply;
    QElapsedTimer waited;
    waited.start();
    bool givenUp = false;
    while (!reply.startsWith("ok\n")) {
        pollfd ready{socket, POLLIN, 0};
        if (!givenUp && poll(&ready, 1, qMax<qint64>(0, ANSWER - waited.elapsed())) <= 0) {
            // From here on the other side cannot answer, so it takes the address back. An answer
            // that is here already still counts.
            shutdown(socket, SHUT_RD);
            givenUp = true;
        }
        char buffer[8];
        const ssize_t size = recv(socket, buffer, sizeof buffer, givenUp ? MSG_DONTWAIT : 0);
        if (size <= 0)
            return result(givenUp ? Answer::Silence : Answer::Nobody);
        reply.append(buffer, size);
    }
    return result(Answer::Queued);
}

Profile openOrSend(bool disposable, const QByteArray &address, const QByteArray &token, bool &sent)
{
    sent = false;
    const QByteArray message = address + '\n' + (printable(token) ? token : QByteArray()) + '\n';
    QElapsedTimer waited;
    waited.start();
    for (;;) {
        Profile profile = openProfile(disposable);
        if (!profile.running || message.size() > LONGEST)
            return profile;
        const Answer answer = send(profile.root, message);
        sent = answer == Answer::Queued;
        if (answer != Answer::Nobody || waited.hasExpired(STARTING))
            return profile;
        QThread::msleep(100);
    }
}

namespace {

struct Client : QObject
{
    Client(QObject *parent, int socket)
        : QObject(parent), socket(socket), notifier(socket, QSocketNotifier::Read)
    { }
    ~Client() override
    {
        notifier.setEnabled(false);
        ::close(socket);
    }

    const int socket;
    QSocketNotifier notifier;
    QByteArray message;
    bool done = false;
};

// Takes what has arrived. A connection carries one message, so anything else drops it.
void hear(Client *client, const Instance::Receive &receive, bool late)
{
    if (client->done)
        return;
    bool ended = late;
    while (client->message.size() <= LONGEST) {
        char buffer[4096];
        const ssize_t size = recv(client->socket, buffer, sizeof buffer, MSG_DONTWAIT);
        if (size > 0) {
            client->message.append(buffer, size);
            continue;
        }
        ended = ended || size == 0 || errno != EAGAIN;
        break;
    }
    const bool complete = client->message.count('\n') >= 2;
    if (!complete && !ended && client->message.size() <= LONGEST)
        return;
    const QByteArrayList lines = client->message.split('\n');
    if (client->message.size() <= LONGEST && lines.size() == 3 && lines[2].isEmpty()
        && printable(lines[0]) && printable(lines[1])) {
        receive(lines[0], lines[1], [socket = client->socket] {
            return ::send(socket, "ok\n", 3, MSG_NOSIGNAL | MSG_DONTWAIT) == 3;
        });
    }
    client->done = true;
    client->notifier.setEnabled(false);
    client->deleteLater();
}

} // namespace

Instance::Instance(const QString &directory, Receive receive)
    : m_directory(openDirectory(directory)),
      m_socket(socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0)),
      m_receive(std::move(receive))
{
    // The caller holds the profile's lock, so anything called socket is left from a crash.
    // Removing a link removes only the link.
    const sockaddr_un address = socketAddress(m_directory);
    unlinkat(m_directory, "socket", 0);
    if (bind(m_socket, reinterpret_cast<const sockaddr *>(&address), sizeof address)
        || listen(m_socket, MOST)) {
        qWarning("Foxcult cannot take addresses from later launches: %s", strerror(errno));
        return;
    }
    auto notifier = std::make_unique<QSocketNotifier>(m_socket, QSocketNotifier::Read);
    QObject::connect(notifier.get(), &QSocketNotifier::activated, notifier.get(),
                     [this] { connected(); });
    m_clients = std::move(notifier);
}

void Instance::connected()
{
    const int socket = accept4(m_socket, nullptr, nullptr, SOCK_CLOEXEC);
    if (socket < 0)
        return;
    if (m_clients->children().size() >= MOST || !sameUser(socket)) {
        ::close(socket);
        return;
    }
    auto *client = new Client(m_clients.get(), socket);
    QObject::connect(&client->notifier, &QSocketNotifier::activated, client,
                     [this, client] { hear(client, m_receive, false); });
    QTimer::singleShot(PATIENCE, client, [this, client] { hear(client, m_receive, true); });
}

void Instance::close()
{
    if (m_socket < 0)
        return;
    if (m_clients)
        unlinkat(m_directory, "socket", 0);
    m_clients.reset();
    ::close(m_socket);
    ::close(m_directory);
    m_socket = m_directory = -1;
}
