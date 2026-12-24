#include "problem.h"
#include "theme.h"

#include <cstdio>
#include <memory>

#include <QGuiApplication>
#include <QQmlApplicationEngine>

int showProblem(int argc, char **argv, const QString &problem, const QString &recovery,
                const QString &address)
{
    // Print first. Without a display, Qt stops the process below.
    std::fprintf(stderr, "%s\n%s\n", qPrintable(problem), qPrintable(recovery));
    std::unique_ptr<QGuiApplication> app;
    if (!qGuiApp) {
        app = std::make_unique<QGuiApplication>(argc, argv);
        app->setDesktopFileName("foxcult");
        Theme::follow(app.get());
    }
    QQmlApplicationEngine engine;
    engine.setInitialProperties({{"problem", problem}, {"recovery", address.isEmpty() ? recovery
        : recovery + "\n\nNot opened:\n" + address}});
    engine.load(QUrl("qrc:/src/Problem.qml"));
    if (!engine.rootObjects().isEmpty())
        QGuiApplication::exec();
    return 1;
}
