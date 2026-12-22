// Asks a running Foxcult for the tabs that the user grants, and controls them, see agents.h.
#include "agents.h"
#include "mcp.h"

#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstring>

#include <sys/wait.h>
#include <unistd.h>

#include <QCoreApplication>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QLocalSocket>

constexpr int USAGE = 2;
constexpr int REFUSED = 3; // Or a grant that has ended.
constexpr int ABSENT = 4;

static int usage()
{
    std::fputs("Usage: foxcultctl [--name NAME] tabs\n"
               "       foxcultctl [--name NAME] open URL\n"
               "       foxcultctl [--name NAME] go TAB URL [DOCUMENT]\n"
               "       foxcultctl [--name NAME] back|forward|reload TAB [DOCUMENT]\n"
               "       foxcultctl [--name NAME] focus|close TAB\n"
               "       foxcultctl [--name NAME] run COMMAND [ARGUMENT…]\n"
               "       foxcultctl [--name NAME] mcp\n\n"
               "Foxcult asks you which tab or Space the program may use. TAB is a number from\n"
               "tabs. With DOCUMENT, nothing happens if the tab shows another one by now.\n\n"
               "  tabs  prints the granted tabs as JSON.\n"
               "  open  opens a tab behind the current one.\n"
               "  focus brings a tab to the front, without raising Foxcult's window.\n"
               "  run   runs a command, whose own calls of foxcultctl share one grant until it ends.\n"
               "  mcp   serves the same as MCP tools on standard input and output.\n",
               stderr);
    return USAGE;
}

static int fail(int code, const QString &message)
{
    std::fprintf(stderr, "foxcultctl: %s\n", qPrintable(message));
    return code;
}

static QJsonObject ask(QLocalSocket &foxcult, const QJsonObject &question)
{
    foxcult.write(QJsonDocument(question).toJson(QJsonDocument::Compact) + '\n');
    foxcult.flush();
    while (!foxcult.canReadLine()) {
        if (!foxcult.waitForReadyRead(-1))
            return {{"message", CLOSED_TEXT}};
    }
    return QJsonDocument::fromJson(foxcult.readLine()).object();
}

// What the arguments ask for, or nothing if they are wrong.
static QJsonObject question(const QStringList &arguments)
{
    const QString what = arguments.value(0);
    const qsizetype count = arguments.size() - 1;
    QJsonObject question{{"do", what}};
    if (what == "tabs")
        return count == 0 ? question : QJsonObject();
    if (what == "open") {
        question["url"] = arguments.value(1);
        return count == 1 ? question : QJsonObject();
    }
    const bool goes = what == "go";
    const bool documented = goes || what == "back" || what == "forward" || what == "reload";
    const qsizetype least = goes ? 2 : 1;
    if ((!documented && what != "focus" && what != "close") || count < least
        || count > least + documented)
        return {};
    bool number = false;
    question["tab"] = arguments[1].toInt(&number);
    if (goes)
        question["url"] = arguments[2];
    if (number && count > least)
        question["document"] = double(arguments[least + 1].toLongLong(&number));
    return number ? question : QJsonObject();
}

// Why Foxcult said no, with its code if it gave one.
static QString refusal(const QJsonObject &reply)
{
    const QString code = reply["error"].toString();
    return (code.isEmpty() ? code : code + ": ") + reply["message"].toString();
}

// Runs the command while this process holds the grant, and returns its exit code.
static int run(const QByteArrayList &command)
{
    QList<char *> arguments;
    for (const QByteArray &argument : command)
        arguments.append(const_cast<char *>(argument.constData()));
    arguments.append(nullptr);
    // Ctrl+C goes to the command too, which decides what it does.
    std::signal(SIGINT, SIG_IGN);
    std::signal(SIGQUIT, SIG_IGN);
    const pid_t child = fork();
    if (child == 0) {
        std::signal(SIGINT, SIG_DFL);
        std::signal(SIGQUIT, SIG_DFL);
        execvp(arguments[0], arguments.data());
        std::fprintf(stderr, "foxcultctl: %s: %s\n", arguments[0], std::strerror(errno));
        _exit(errno == ENOENT ? 127 : 126);
    }
    int status = 0;
    if (child < 0 || waitpid(child, &status, 0) != child)
        return fail(1, qt_error_string());
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    QStringList arguments = app.arguments().mid(1);
    QString name;
    if (arguments.value(0) == "--name" && arguments.size() > 1) {
        name = arguments[1];
        arguments.remove(0, 2);
    }
    const QString what = arguments.value(0);
    if (what == "mcp" && arguments.size() == 1)
        return serveMcp(name);
    const bool runs = what == "run" && arguments.size() > 1;
    const QJsonObject asked = question(arguments);
    if (!runs && asked.isEmpty())
        return usage();
    if (name.isEmpty())
        name = runs ? QFileInfo(arguments[1]).fileName() : QStringLiteral("foxcultctl");

    QLocalSocket foxcult;
    foxcult.connectToServer(agentSocket());
    if (!foxcult.waitForConnected())
        return fail(ABSENT, ABSENT_TEXT);
    // Inside `run`, whose grant this call shares.
    const QByteArray token = qgetenv("FOXCULT_GRANT");
    const bool joins = !token.isEmpty() && !runs;
    if (!joins)
        std::fputs("foxcultctl: Waiting for your answer in Foxcult…\n", stderr);
    const QJsonObject grant = ask(foxcult, joins
        ? QJsonObject{{"do", "join"}, {"token", QString::fromLatin1(token)}}
        : QJsonObject{{"do", "ask"}, {"name", name}});
    if (!grant["ok"].toBool())
        return fail(REFUSED, refusal(grant));
    if (runs) {
        qputenv("FOXCULT_GRANT", grant["token"].toString().toLatin1());
        return run(QByteArrayList(argv + argc - (arguments.size() - 1), argv + argc));
    }
    const QJsonObject reply = ask(foxcult, asked);
    if (!reply["ok"].toBool())
        return fail(REFUSED, refusal(reply));
    std::fputs(printed(reply).constData(), stdout);
    return 0;
}
