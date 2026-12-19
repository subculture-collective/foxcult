// Open the profile as Foxcult would and print its path or the problem.
// With --hold, keep it until standard input closes.
#include "profile.h"

#include <cstdio>

#include <QCoreApplication>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    const Profile profile = openProfile(app.arguments().contains("--disposable"));
    std::puts(qPrintable(profile.problem.isEmpty() ? profile.path : profile.problem));
    std::fflush(stdout);
    if (app.arguments().contains("--hold"))
        std::getchar();
    return profile.problem.isEmpty() ? 0 : 1;
}
