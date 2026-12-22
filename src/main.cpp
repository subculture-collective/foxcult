#include "agents.h"
#include "colors.h"
#include "geckoview.h"
#include "instance.h"
#include "problem.h"
#include "profile.h"

#include <clocale>
#include <cstdio>

#include <QApplication>
#include <QQmlApplicationEngine>
#include <QQuickWindow>
#include <QTimer>

class WindowFilter : public QObject
{
public:
    WindowFilter(GeckoView *view, Instance *instance)
        : QObject(view), m_view(view), m_instance(instance)
    { }
    bool eventFilter(QObject *, QEvent *event) override
    {
        if (event->type() == QEvent::ThemeChange)
            useReadableColors();
        if (event->type() != QEvent::Close)
            return false;
        // Gecko has to stop before the window goes away.
        // There is no way back from closing, so later launches start a new Foxcult.
        if (m_instance)
            m_instance->close();
        if (m_view->stop())
            return false;
        event->ignore();
        return true;
    }

private:
    GeckoView *m_view;
    Instance *m_instance;
};

// Another launch asked for the window. Under Wayland its token lets the window come to the front.
static void bringToFront(QWindow *window, const QByteArray &token)
{
    if (!token.isEmpty())
        qputenv("XDG_ACTIVATION_TOKEN", token); // Where Qt looks for it.
    window->requestActivate();
    qunsetenv("XDG_ACTIVATION_TOKEN");
}

int main(int argc, char **argv)
{
    QQuickWindow::setGraphicsApi(QSGRendererInterface::OpenGL);
    // Read first, because Qt takes it away once it has a window.
    const QByteArray token = qgetenv("XDG_ACTIVATION_TOKEN");
    // Omarchy's Qt theme, qtengine 0.2.4, tells only this kind of application about a new theme.
    QApplication app(argc, argv);
    app.setDesktopFileName("foxcult");
    useReadableColors();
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
    bool sent = false;
    const Profile profile = openOrSend(disposable, link.toLatin1(), token, sent);
    if (sent)
        return 0;
    if (!profile.problem.isEmpty())
        return showProblem(argc, argv, profile.problem, profile.recovery, link);

    app.setQuitOnLastWindowClosed(false);
    std::setlocale(LC_NUMERIC, "C"); // Gecko parses numbers with the C library.
    qmlRegisterType<GeckoView>("Foxcult", 1, 0, "GeckoView");
    qmlRegisterType<Agents>("Foxcult", 1, 0, "Agents");
    QQmlApplicationEngine engine;
    engine.load(QUrl("qrc:/src/Browser.qml"));
    if (engine.rootObjects().isEmpty())
        return 1;
    auto *window = engine.rootObjects().first();
    auto *view = window->findChild<GeckoView *>();
    if (!link.isEmpty())
        view->addLink(link);
    std::unique_ptr<Instance> instance;
    if (!disposable) {
        instance = std::make_unique<Instance>(profile.root,
            [view, shown = qobject_cast<QWindow *>(window)](const QByteArray &address,
                                                            const QByteArray &token,
                                                            const std::function<bool()> &accept) {
                // Checked again, because anything of this user's can connect.
                const QString url = QString::fromLatin1(
                    GeckoView::webAddress(QString::fromLatin1(address)));
                if (!address.isEmpty() && (url.isEmpty() || !view->hasRoom()))
                    return;
                if (!accept())
                    return;
                if (!url.isEmpty())
                    view->addLink(url);
                bringToFront(shown, token);
            });
    }
    window->installEventFilter(new WindowFilter(view, instance.get()));
    // The launcher chose the engine: the build folder's, or the installed one.
    QTimer::singleShot(0, view, [=, path = QFile::encodeName(profile.path)] {
        view->start(QFile::encodeName(qEnvironmentVariable("GRE_HOME", FOXCULT_ENGINE)), path);
    });
    return app.exec();
}
