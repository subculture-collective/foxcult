// Open the profile as Foxcult would and print its path or the problem.
// With --hold, keep it until standard input closes, and print the addresses that arrive.
// With --send ADDRESS, hand it to the Foxcult that has the profile and print "sent".
#include "instance.h"

#include <cstdio>

#include <unistd.h>

#include <QCoreApplication>
#include <QSocketNotifier>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const bool disposable = app.arguments().contains("--disposable");
    const qsizetype send = app.arguments().indexOf("--send");
    bool sent = false;
    const Profile profile = send < 0 ? openProfile(disposable)
        : openOrSend(disposable, app.arguments().value(send + 1).toUtf8(), "token", sent);
    std::puts(qPrintable(sent ? QString("sent")
                              : profile.problem.isEmpty() ? profile.path : profile.problem));
    std::fflush(stdout);
    if (sent)
        return 0;
    if (app.arguments().contains("--hold")) {
        std::unique_ptr<Instance> instance;
        if (!disposable) {
            instance = std::make_unique<Instance>(profile.root,
                [](const QByteArray &address, const QByteArray &token,
                   const std::function<bool()> &accept) {
                    if (accept())
                        std::printf("got <%s> <%s>\n", address.constData(), token.constData());
                    else
                        std::printf("gave up <%s>\n", address.constData());
                    std::fflush(stdout);
                });
        }
        QSocketNotifier input(STDIN_FILENO, QSocketNotifier::Read);
        QObject::connect(&input, &QSocketNotifier::activated, &app, [&] {
            char buffer[64];
            if (read(STDIN_FILENO, buffer, sizeof buffer) <= 0)
                app.quit();
        });
        return app.exec();
    }
    return profile.problem.isEmpty() ? 0 : 1;
}
