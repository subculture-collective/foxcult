#include "protocol.h"

#include <cstdio>

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalSocket>
#include <QProcess>
#include <QTimer>

// Firefox's DevTools server accepts a filesystem path instead of a TCP port.
// Keep the endpoint in a disposable subdirectory so even a delayed Firefox
// startup cannot leave a reachable listener after the timeout.
QString prepareStartup(const QString &home, QFile &preferences)
{
    const QString path = home + "/startup/rdp";
    if (!path.startsWith('/') || QFile::encodeName(path).size() >= sizeof(sockaddr_un::sun_path)
        || !QDir(home).mkdir("startup") || !QDir(home).mkdir("extension")
        || !QFile::copy(":/extension/manifest.json", home + "/extension/manifest.json")
        || !QFile::copy(":/extension/title.js", home + "/extension/title.js"))
        return {};

    const QByteArray prefs =
        "user_pref(\"devtools.chrome.enabled\", true);\n"
        "user_pref(\"devtools.debugger.remote-enabled\", true);\n"
        "user_pref(\"devtools.debugger.prompt-connection\", false);\n";
    if (!preferences.open(QIODevice::ReadWrite | QIODevice::Append))
        return {};
    preferences.seek(0);
    const bool ready = preferences.readAll().contains(prefs)
        || (preferences.write("\n") == 1 && preferences.write(prefs) == prefs.size()
            && preferences.flush());
    preferences.close();
    return ready ? path : QString();
}

class Startup : public QObject
{
public:
    Startup(QProcess &browser, const QString &path, const QString &extension)
        : QObject(&browser), path(path), extension(extension)
    {
        connect(&socket, &QLocalSocket::connected, this, [this, pid = browser.processId()] {
            if (Protocol::peerPid(socket.socketDescriptor()) != pid || !QFile::remove(this->path))
                finish(false);
        });
        connect(&socket, &QLocalSocket::readyRead, this, &Startup::receive);
        connect(&socket, &QLocalSocket::errorOccurred, this, [this](auto error) {
            // bind() creates the path before listen() can accept connections.
            if (error == QLocalSocket::ConnectionRefusedError)
                QTimer::singleShot(25, this, &Startup::waitForSocket);
            else
                finish(false);
        });
        QTimer::singleShot(15000, this, [this] { finish(false); });
        waitForSocket();
    }

private:
    void waitForSocket()
    {
        if (QFile::exists(path))
            socket.connectToServer(path);
        else
            QTimer::singleShot(25, this, &Startup::waitForSocket);
    }

    void finish(bool installed)
    {
        socket.disconnect(this);
        socket.abort();
        // Remove an empty directory first so a late bind cannot race cleanup.
        const auto dir = QFileInfo(path).absolutePath();
        if (!QDir().rmdir(dir) && (!QFile::remove(path) || !QDir().rmdir(dir)))
            std::fputs("Could not remove the Firefox startup endpoint.\n", stderr);
        if (!installed)
            std::fputs("Could not load the Omafoxx extension. Use about:debugging to load it manually.\n",
                       stderr);
        deleteLater();
    }

    void send(const QJsonObject &request)
    {
        const auto body = QJsonDocument(request).toJson(QJsonDocument::Compact);
        socket.write(QByteArray::number(body.size()) + ':' + body);
    }

    // The Firefox remote debugging protocol prefixes JSON with its UTF-8 byte count.
    void receive()
    {
        buffer += socket.readAll();
        while (!buffer.isEmpty()) {
            const auto colon = buffer.indexOf(':');
            if (colon < 0) {
                if (buffer.size() > 6)
                    finish(false);
                return;
            }
            bool ok;
            const int size = buffer.left(colon).toInt(&ok);
            if (!ok || colon > 6 || size <= 0 || size > Protocol::maxFrame)
                return finish(false);
            if (buffer.size() < colon + 1 + size)
                return;
            const auto reply = QJsonDocument::fromJson(buffer.mid(colon + 1, size)).object();
            buffer.remove(0, colon + 1 + size);
            if (reply.contains("error") || reply.value("from") != actor)
                return finish(false);

            if (stage == Greeting) {
                if (reply.value("applicationType") != "browser")
                    return finish(false);
                stage = Root;
                send({{"to", actor}, {"type", "getRoot"}});
            } else if (stage == Root) {
                actor = reply.value("addonsActor").toString();
                if (actor.isEmpty())
                    return finish(false);
                stage = Install;
                send({{"to", actor}, {"type", "installTemporaryAddon"}, {"addonPath", extension}});
            } else {
                return finish(reply.value("addon").toObject().value("id") == Protocol::extensionId);
            }
        }
    }

    const QString path;
    const QString extension;
    QLocalSocket socket;
    QByteArray buffer;
    QString actor = "root";
    enum { Greeting, Root, Install } stage = Greeting;
};

void loadExtension(QProcess &browser, const QString &path, const QString &home)
{
    new Startup(browser, path, home + "/extension");
}
