#pragma once

#include <cstring>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

#include <QByteArray>

namespace Protocol {
constexpr auto extensionId = "title@omafoxx.local";
constexpr auto manifest = "/.mozilla/native-messaging-hosts/omafoxx.json";
constexpr int credentialSize = 64; // 256 bits encoded in hex
constexpr int maxFrame = 128 * 1024;

inline bool address(sockaddr_un &addr, const QByteArray &home)
{
    const auto path = home + "/title";
    if (home.isEmpty() || path.size() >= sizeof(addr.sun_path))
        return false;
    addr.sun_family = AF_UNIX;
    std::memcpy(addr.sun_path, path.constData(), path.size() + 1);
    return true;
}

inline pid_t peerPid(int fd)
{
    ucred peer{};
    socklen_t size = sizeof(peer);
    if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &size) || peer.uid != geteuid())
        return -1;
    return peer.pid;
}
}
