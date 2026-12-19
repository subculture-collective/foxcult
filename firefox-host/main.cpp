#include <cstdio>
#include <cstring>
#include <memory>
#include <unistd.h>
#include <wayland-server.h>

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QProcess>
#include <QQmlApplicationEngine>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QWaylandCompositor>

bool installClipboard(wl_display *display);

// GTK and Gecko bind separate keyboards on the same seat. Qt 6.12 sends focus
// and keys to only one binding. Mirror those events within that client only.
static void mirrorKeyboard(void *, wl_protocol_logger_type type,
                           const wl_protocol_logger_message *event)
{
    static bool forwarding = false;
    if (forwarding || type != WL_PROTOCOL_LOGGER_EVENT
        || std::strcmp(wl_resource_get_class(event->resource), "wl_keyboard") != 0
        || event->message_opcode < WL_KEYBOARD_ENTER
        || event->message_opcode > WL_KEYBOARD_MODIFIERS)
        return;

    forwarding = true;
    auto message = *event;
    auto copy = [](wl_resource *resource, void *data) {
        auto *event = static_cast<const wl_protocol_logger_message *>(data);
        if (resource != event->resource && std::strcmp(wl_resource_get_class(resource), "wl_keyboard") == 0)
            wl_resource_post_event_array(resource, event->message_opcode,
                                         const_cast<wl_argument *>(event->arguments));
        return WL_ITERATOR_CONTINUE;
    };
    wl_client_for_each_resource(wl_resource_get_client(event->resource), copy, &message);
    forwarding = false;
}

int main(int argc, char **argv)
{
    const auto firefox = QStandardPaths::findExecutable("firefox");
    if (firefox.isEmpty()) {
        std::fputs("Firefox not found on PATH. Install stock Firefox or add its directory to PATH.\n", stderr);
        return 1;
    }

    if (!qEnvironmentVariableIsSet("QT_WAYLAND_HARDWARE_INTEGRATION"))
        qputenv("QT_WAYLAND_HARDWARE_INTEGRATION", "linux-dmabuf-v1");
    QGuiApplication app(argc, argv);
    const auto options = app.arguments().mid(1);
    const bool keepTest = qgetenv("FOXCULT_KEEP_TEST_PROFILE") == "1";
    if (!options.isEmpty()) {
        std::fputs("Usage: firefox-host (set FOXCULT_KEEP_TEST_PROFILE=1 to keep its profile)\n", stderr);
        return 1;
    }
    const auto runtime = QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation);
    QTemporaryDir session(runtime + "/foxcult-XXXXXX");
    if (!session.isValid() || !QFile::copy(":/input.html", session.filePath("input.html"))) {
        std::fputs("Could not create a temporary Firefox session.\n", stderr);
        return 1;
    }

    // The nested display cannot export a desktop portal parent handle.
    // Use Firefox's GTK chooser so its transient stays inside this window.
    QString profile = session.filePath("profile");
    if (keepTest)
        profile = runtime + "/foxcult-test-profile";
    const bool reuse = keepTest && QFileInfo::exists(profile);
    if (QFileInfo(profile).isSymLink() || (!reuse && !QDir().mkdir(profile))) {
        std::fputs("Could not open the Foxcult test profile.\n", stderr);
        return 1;
    }
    QFile preferences(profile + "/user.js");
    const QByteArray picker = "user_pref(\"widget.use-xdg-desktop-portal.file-picker\", 0);\n";
    if (reuse) {
        const QFileInfo info(preferences);
        if (!info.isFile() || info.isSymLink() || info.ownerId() != geteuid()
            || !preferences.open(QIODevice::ReadOnly) || preferences.read(picker.size()) != picker) {
            std::fputs("Unrecognized Foxcult profile.\n", stderr);
            return 1;
        }
    } else if (!preferences.open(QIODevice::NewOnly | QIODevice::WriteOnly)
               || preferences.write(picker) != picker.size() || !preferences.flush()) {
        std::fputs("Could not configure the Firefox file chooser.\n", stderr);
        return 1;
    }
    preferences.close();

    const auto socket = session.filePath("wayland");
    QQmlApplicationEngine engine;
    engine.setInitialProperties({{"socketName", socket.toUtf8()}});
    engine.load(QUrl("qrc:/Host.qml"));
    auto *host = qobject_cast<QWaylandCompositor *>(engine.rootObjects().value(0));
    if (!host || !host->isCreated())
        return 1;

    std::unique_ptr<wl_protocol_logger, decltype(&wl_protocol_logger_destroy)> keyboardRelay(
        wl_display_add_protocol_logger(host->display(), mirrorKeyboard, nullptr),
        wl_protocol_logger_destroy);
    if (!keyboardRelay) {
        std::fputs("Could not initialize Firefox keyboard input.\n", stderr);
        return 1;
    }

    if (!installClipboard(host->display())) {
        std::fputs("Could not initialize Firefox clipboard.\n", stderr);
        return 1;
    }

    // Even a kept profile gets a fresh home and socket.
    auto env = QProcessEnvironment::systemEnvironment();
    env.remove("WAYLAND_SOCKET");
    env.insert("WAYLAND_DISPLAY", socket);
    env.insert("GDK_BACKEND", "wayland");
    env.insert("HOME", session.path());
    env.insert("XDG_CACHE_HOME", session.filePath("cache"));
    env.insert("XDG_CONFIG_HOME", session.filePath("config"));
    env.insert("XDG_DATA_HOME", session.filePath("data"));
    env.insert("XDG_STATE_HOME", session.filePath("state"));

    QProcess browser;
    browser.setProcessEnvironment(env);
    browser.setProcessChannelMode(QProcess::ForwardedChannels);
    QObject::connect(&browser, &QProcess::finished, &app,
                     [](int code, QProcess::ExitStatus status) {
                         QCoreApplication::exit(status == QProcess::NormalExit ? code : 1);
                     }, Qt::QueuedConnection);
    const QStringList args{"-no-remote", "-profile", profile,
                           QUrl::fromLocalFile(session.filePath("input.html")).toString()};
    browser.start(firefox, args);
    if (!browser.waitForStarted()) {
        std::fprintf(stderr, "Could not start Firefox: %s\n", qPrintable(browser.errorString()));
        return 1;
    }

    const int result = app.exec();
    if (browser.state() != QProcess::NotRunning) {
        browser.terminate();
        if (!browser.waitForFinished(3000)) {
            browser.kill();
            browser.waitForFinished();
        }
    }
    return result;
}
