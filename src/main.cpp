#include "geckoview.h"
#include "problem.h"
#include "profile.h"

#include <clocale>
#include <cstdio>

#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQuickWindow>
#include <QTimer>

// Gecko has to stop before the window goes away.
class CloseFilter : public QObject
{
public:
    explicit CloseFilter(GeckoView *view) : QObject(view), m_view(view) { }
    bool eventFilter(QObject *, QEvent *event) override
    {
        if (event->type() != QEvent::Close || m_view->stop())
            return false;
        event->ignore();
        return true;
    }

private:
    GeckoView *m_view;
};

int main(int argc, char **argv)
{
    QQuickWindow::setGraphicsApi(QSGRendererInterface::OpenGL);
    QGuiApplication app(argc, argv);
    app.setDesktopFileName("foxcult");
    auto options = app.arguments().mid(1);
    const bool disposable = options.value(0) == "--disposable";
    if (disposable)
        options.removeFirst();
    if (options.size() > 1 || options.value(0).startsWith('-')) {
        std::fputs("Usage: foxcult [--disposable] [ADDRESS]\n", stderr);
        return 2;
    }
    // As Gecko will load it, so that the user sees the real host name.
    const auto link = QString::fromLatin1(GeckoView::webAddress(options.value(0)));
    if (!options.isEmpty() && link.isEmpty())
        return showProblem(argc, argv, "Foxcult cannot open this address.",
                           "It opens only addresses that start with http:// or https://.",
                           options.first());
    const Profile profile = openProfile(disposable);
    if (!profile.problem.isEmpty())
        return showProblem(argc, argv, profile.problem, profile.recovery, link);

    app.setQuitOnLastWindowClosed(false);
    std::setlocale(LC_NUMERIC, "C"); // Gecko parses numbers with the C library.
    qmlRegisterType<GeckoView>("Foxcult", 1, 0, "GeckoView");
    QQmlApplicationEngine engine;
    engine.load(QUrl("qrc:/src/Browser.qml"));
    if (engine.rootObjects().isEmpty())
        return 1;
    auto *window = engine.rootObjects().first();
    auto *view = window->findChild<GeckoView *>();
    window->installEventFilter(new CloseFilter(view));
    view->setProperty("link", link);
    QTimer::singleShot(0, view, [=, path = QFile::encodeName(profile.path)] {
        view->start(FOXCULT_ENGINE, path);
    });
    return app.exec();
}
