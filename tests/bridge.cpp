#include "protocol.h"
#include "titlebridge.h"

#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QTest>

using namespace Protocol;

static QByteArray frame(const QByteArray &message)
{
    const quint32 size = message.size();
    return QByteArray(reinterpret_cast<const char *>(&size), sizeof(size)) + message;
}

class BridgeTest : public QObject
{
    Q_OBJECT
    QTemporaryDir home;
    TitleBridge bridge;
    QProcessEnvironment env;
    QString helper;
    QString path;

    void start(QProcess &process, const QProcessEnvironment &environment,
               const QString &id = extensionId)
    {
        process.setProcessEnvironment(environment);
        process.start(helper, {path, id});
        QVERIFY(process.waitForStarted());
    }

private slots:
    void initTestCase()
    {
        QVERIFY(home.isValid());
        env.insert("HOME", home.path());
        QVERIFY(bridge.prepare(env));
        bridge.setBrowserPid(getpid());
        path = home.filePath(QString(manifest).mid(1));
        QFile file(path);
        QVERIFY(file.open(QIODevice::ReadOnly));
        const auto registration = QJsonDocument::fromJson(file.readAll()).object();
        QCOMPARE(registration["name"].toString(), QStringLiteral("foxcult"));
        QCOMPARE(registration["allowed_extensions"].toArray(), QJsonArray{"title@foxcult.local"});
        helper = registration["path"].toString();
        QVERIFY(QFileInfo(helper).isExecutable());
    }

    void wrongExtension()
    {
        QProcess process;
        start(process, env, "other@example.invalid");
        QTRY_COMPARE(process.state(), QProcess::NotRunning);
        QCOMPARE(process.exitCode(), 1);
        QVERIFY(process.readAllStandardOutput().isEmpty());
    }

    void rejectedHelper_data()
    {
        QTest::addColumn<QString>("reason");
        for (auto name : {"credential", "parent", "host"})
            QTest::newRow(name) << QString(name);
    }

    void rejectedHelper()
    {
        QFETCH(QString, reason);
        auto bad = env;
        if (reason == "credential")
            bad.insert("FOXCULT_KEY", QString(credentialSize, '0'));
        if (reason == "parent")
            bridge.setBrowserPid(getppid());
        if (reason == "host")
            bad.insert("FOXCULT_PID", QString::number(getppid()));

        QProcess process;
        start(process, bad);
        QSignalSpy changes(&bridge, &TitleBridge::titleChanged);
        // A rejected socket breaks the next write. Keep stdin open to detect it.
        QTRY_VERIFY([&] {
            if (process.state() == QProcess::NotRunning)
                return true;
            process.write(frame(R"(["tabs",1,[[2,"Wrong","about:blank",true,"Unassigned"]],[]])"));
            return false;
        }());
        bridge.setBrowserPid(getpid());
        QCOMPARE(process.exitCode(), 1);
        QCOMPARE(changes.size(), 0);
        QVERIFY(process.readAllStandardOutput().isEmpty());
    }

    void unrelatedPeer_data()
    {
        QTest::addColumn<bool>("connected");
        QTest::newRow("before helper") << false;
        QTest::newRow("while displaying title") << true;
    }

    void unrelatedPeer()
    {
        QFETCH(bool, connected);
        QProcess process;
        if (connected) {
            start(process, env);
            process.write(frame(R"(["tabs",1,[[2,"Private","about:blank",true,"Unassigned"]],[]])"));
            QTRY_COMPARE(bridge.title(), "Private");
        }

        sockaddr_un addr{};
        QVERIFY(address(addr, QFile::encodeName(home.path())));
        const int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0);
        QVERIFY(fd >= 0);
        QCOMPARE(::connect(fd, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)), 0);
        const auto key = env.value("FOXCULT_KEY").toLatin1();
        QCOMPARE(send(fd, key.data(), key.size(), MSG_NOSIGNAL), key.size());
        char byte;
        int received = -1;
        QTRY_VERIFY([&] {
            if (received < 0)
                received = recv(fd, &byte, 1, MSG_DONTWAIT);
            return received >= 0 || errno == ECONNRESET;
        }());
        QVERIFY(received <= 0);
        close(fd);
        if (connected) {
            QCOMPARE(bridge.title(), "Private");
            process.closeWriteChannel();
            QTRY_VERIFY(bridge.title().isEmpty());
            QTRY_COMPARE(process.state(), QProcess::NotRunning);
        }
    }

    void scopedCommands()
    {
        QProcess process;
        start(process, env);
        process.write(frame(R"(["tabs",1,[[4,"One","about:blank",false,"Unassigned"],[5,"One","about:newtab",true,"Unassigned"]],[]])"));
        QTRY_COMPARE(bridge.tabs().size(), 2);
        QVERIFY(!bridge.command("script", 4));
        QVERIFY(!bridge.command("select", 7));
        QVERIFY(!bridge.command("back", 4));
        QVERIFY(!bridge.command("navigate", 5, "javascript:alert(1)"));
        QVERIFY(!bridge.command("navigate", 5, "data:text/plain,abc"));
        QVERIFY(!bridge.command("navigate", 5, "not a url"));
        QVERIFY(bridge.command("navigate", 5, "https://example.org/page"));
        QTRY_VERIFY(process.bytesAvailable());
        QCOMPARE(process.readAllStandardOutput(), frame("[\"navigate\",1,5,\"https://example.org/page\"]"));
        QVERIFY(bridge.command("select", 4));
        QTRY_VERIFY(process.bytesAvailable());
        QCOMPARE(process.readAllStandardOutput(), frame(R"(["select",1,4])"));
        process.closeWriteChannel();
        QTRY_VERIFY(bridge.tabs().isEmpty());
        QTRY_COMPARE(process.state(), QProcess::NotRunning);
    }

    void spaces()
    {
        QProcess process;
        start(process, env);
        process.write(frame(R"(["tabs",1,[[7,"New","about:blank",true,"Personal"]],["Work"]])"));
        QTRY_COMPARE(bridge.tabs().size(), 1);
        QCOMPARE(bridge.tabs()[0].toMap()["space"].toString(), "Personal");
        QCOMPARE(bridge.missing(), QStringList{"Work"});
        QVERIFY(!bridge.command("create", -1, "Work"));
        QVERIFY(!bridge.command("create", -1, "Unknown"));
        QVERIFY(!bridge.command("create", -1));
        QVERIFY(bridge.command("create", -1, "Personal"));
        QTRY_VERIFY(process.bytesAvailable());
        QCOMPARE(process.readAllStandardOutput(), frame(R"(["create",1,-1,"Personal"])"));
        process.closeWriteChannel();
        QTRY_VERIFY(bridge.tabs().isEmpty());
        QTRY_COMPARE(process.state(), QProcess::NotRunning);
    }

    void reconnect()
    {
        for (int i = 0; i < 3; ++i) {
            QProcess process;
            start(process, env);
            process.write(frame(R"(["tabs",1,[[7,"New","about:blank",true,"Unassigned"]],[]])"));
            QTRY_COMPARE(bridge.tabs().size(), 1);
            process.kill();
            QTRY_VERIFY(bridge.tabs().isEmpty());
            QVERIFY(!bridge.command("create", -1, "Work"));
            QVERIFY(!bridge.command("reload", 7));
            QTRY_COMPARE(process.state(), QProcess::NotRunning);
        }
    }

    void malformed_data()
    {
        QTest::addColumn<QByteArray>("packet");
        QTest::newRow("bad json") << frame("[");
        QTest::newRow("command") << frame(R"(["open","bad"])");
        QTest::newRow("unknown space") << frame(R"(["tabs",1,[[2,"A","",true,"Other"]],[]])");
        QTest::newRow("wrong window") << frame(R"(["tabs",2,[[2,"Other","",true,"Unassigned"]],[]])");
        QTest::newRow("duplicate") << frame(R"(["tabs",1,[[2,"A","",true,"Unassigned"],[2,"B","",false,"Unassigned"]],[]])");
        QTest::newRow("no selection") << frame(R"(["tabs",1,[[2,"A","",false,"Unassigned"]],[]])");
        QTest::newRow("extra") << frame(R"(["title","bad",1])");
        QTest::newRow("wrong type") << frame(R"(["title",2])");
        QTest::newRow("control") << frame(R"(["tabs",1,[[2,"bad\n","",true,"Unassigned"]],[]])");
        QTest::newRow("long title") << frame("[\"tabs\",1,[[2,\"" + QByteArray(257, 'x') + "\",\"\",true,\"Unassigned\"]],[]]");
        QTest::newRow("empty") << frame({});
        QTest::newRow("oversize") << QByteArray(4, char(0xff));
        QTest::newRow("truncated") << frame("missing").chopped(2);
    }

    void malformed()
    {
        QFETCH(QByteArray, packet);
        QProcess process;
        start(process, env);
        process.write(frame(R"(["tabs",1,[[2,"One","about:blank",true,"Unassigned"]],[]])"));
        QTRY_COMPARE(bridge.title(), "One");
        process.write(frame(R"(["tabs",1,[[2,"Two","about:blank",true,"Unassigned"]],[]])"));
        QTRY_COMPARE(bridge.title(), "Two");
        QSignalSpy changes(&bridge, &TitleBridge::titleChanged);
        process.write(packet);
        if (qstrcmp(QTest::currentDataTag(), "truncated") == 0)
            process.closeWriteChannel();
        QTRY_VERIFY(bridge.title().isEmpty());
        QCOMPARE(changes.size(), 1);
        process.closeWriteChannel();
        QTRY_COMPARE(process.state(), QProcess::NotRunning);
        QVERIFY(process.readAllStandardOutput().isEmpty());
    }
};

QTEST_GUILESS_MAIN(BridgeTest)
#include "bridge.moc"
