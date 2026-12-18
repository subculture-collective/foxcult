#include "protocol.h"
#include <cstdio>
#include <poll.h>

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

    // Relay complete native-endian frames in both directions. Avoid stdio
    // read-ahead so poll also sees the next frame in a burst.
    setbuf(stdin, nullptr);
    pollfd inputs[] = {{STDIN_FILENO, POLLIN, 0}, {fd, POLLIN, 0}};
    char frame[maxFrame];
    while (poll(inputs, 2, -1) > 0) {
        if (inputs[1].revents) {
            const auto n = recv(fd, frame, sizeof(frame), MSG_TRUNC);
            if (n <= 0 || n > maxFrame)
                return 1;
            const quint32 size = n;
            if (std::fwrite(&size, sizeof(size), 1, stdout) != 1
                || std::fwrite(frame, 1, size, stdout) != size || std::fflush(stdout))
                return 1;
        }
        if (inputs[0].revents) {
            quint32 size;
            const auto n = std::fread(&size, 1, sizeof(size), stdin);
            if (!n && std::feof(stdin))
                return 0;
            if (n != sizeof(size) || !size || size > sizeof(frame)
                || std::fread(frame, 1, size, stdin) != size
                || send(fd, frame, size, MSG_NOSIGNAL) != size)
                return 1;
        }
    }
    return 1;
}
