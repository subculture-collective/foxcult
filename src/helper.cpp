#include "protocol.h"
#include <cstdio>

int main(int argc, char **argv)
{
    using namespace Protocol;
    const auto home = qgetenv("HOME");
    const auto key = qgetenv("OMAFOXX_KEY");
    const auto host = qgetenv("OMAFOXX_PID").toInt();
    sockaddr_un addr{};
    if (argc != 3 || argv[1] != home + manifest || std::strcmp(argv[2], extensionId)
        || key.size() != credentialSize || host <= 0 || !address(addr, home))
        return 1;

    const int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
    if (fd < 0 || connect(fd, reinterpret_cast<sockaddr *>(&addr), sizeof(addr))
        || peerPid(fd) != host || send(fd, key.data(), key.size(), MSG_NOSIGNAL) != key.size())
        return 1;

    // Firefox prefixes each JSON message with a native-endian uint32.
    // Preserve the boundary as one local packet. Never write to Firefox.
    for (;;) {
        quint32 size;
        char frame[maxFrame];
        const auto n = std::fread(&size, 1, sizeof(size), stdin);
        if (!n && std::feof(stdin))
            return 0;
        if (n != sizeof(size) || !size || size > sizeof(frame)
            || std::fread(frame, 1, size, stdin) != size
            || send(fd, frame, size, MSG_NOSIGNAL) != size)
            return 1;
    }
}
