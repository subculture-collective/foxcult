// Grants made-up tabs to programs. Takes commands from standard input, one per line, and prints the
// lists of requests and grants whenever they change:
//   on | off | tabs JSON | allow NUMBER TAB CONTAINER | refuse NUMBER | revoke NUMBER
//   spaces JSON | rules JSON | essentials JSON | leave TAB | busy 0 or 1 | limit MILLISECONDS
//   hold | done JSON
// What the engine or the host would be asked to do is printed too. The engine answers "tabs" with
// each tab's ID times ten as its document, and other commands with that for their tab, or for a new
// tab 99. After "hold" it answers only what "done" says.
#include "agents.h"

#include <cstdio>
#include <iostream>
#include <string>

#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSocketNotifier>

static void print(const char *what, const QVariantList &list)
{
    std::printf("%s %s\n", what, QJsonDocument(QJsonArray::fromVariantList(list))
                                     .toJson(QJsonDocument::Compact).constData());
    std::fflush(stdout);
}

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    Agents agents;
    QObject::connect(&agents, &Agents::requestsChanged, [&] { print("requests", agents.requests()); });
    QObject::connect(&agents, &Agents::grantsChanged, [&] { print("grants", agents.grants()); });
    bool hold = false;
    QObject::connect(&agents, &Agents::focusWanted, [](quint64 tab) {
        std::printf("focus %llu\n", static_cast<unsigned long long>(tab));
        std::fflush(stdout);
    });
    QObject::connect(&agents, &Agents::closeWanted, [](quint64 tab) {
        std::printf("close %llu\n", static_cast<unsigned long long>(tab));
        std::fflush(stdout);
    });
    QObject::connect(&agents, &Agents::engineWanted, &app, [&](const QVariantMap &command) {
        std::printf("engine %s\n", QJsonDocument::fromVariant(command)
                                        .toJson(QJsonDocument::Compact).constData());
        std::fflush(stdout);
        if (hold)
            return;
        QVariantMap result{{"number", command["number"]}};
        if (command["what"] == "tabs") {
            QVariantMap documents;
            for (const QVariant &tab : command["tabs"].toList())
                documents[tab.toString()] = tab.toInt() * 10;
            result["documents"] = documents;
        } else {
            const int tab = command.value("tab", 99).toInt();
            result["tab"] = tab;
            result["document"] = tab * 10;
        }
        agents.done(result);
    }, Qt::QueuedConnection);
    std::cin.sync_with_stdio(false);
    QSocketNotifier input(0, QSocketNotifier::Read);
    QObject::connect(&input, &QSocketNotifier::activated, [&] {
        std::string text;
        do {
            if (!std::getline(std::cin, text))
                return app.quit();
            const QByteArray line = QByteArray::fromStdString(text);
            const QByteArrayList words = line.split(' ');
            if (words[0] == "on" || words[0] == "off") {
                agents.setOn(words[0] == "on");
                std::printf("problem %s\n", qPrintable(agents.problem()));
                std::fflush(stdout);
            } else if (words[0] == "tabs") {
                agents.setTabs(QJsonDocument::fromJson(line.mid(5)).array().toVariantList());
            } else if (words[0] == "spaces" || words[0] == "rules" || words[0] == "essentials") {
                agents.setProperty(words[0].constData(), QJsonDocument::fromJson(
                    line.mid(words[0].size() + 1)).array().toVariantList());
            } else if (words[0] == "leave") {
                const int tab = words[1].toInt();
                agents.setLeavePrompt(tab ? QVariantMap{{"tab", tab}} : QVariantMap());
            } else if (words[0] == "busy") {
                agents.setProperty("busy", words[1] == "1");
            } else if (words[0] == "limit") {
                agents.setLimit(words[1].toInt());
            } else if (words[0] == "hold") {
                hold = words.value(1) != "0";
            } else if (words[0] == "done") {
                agents.done(QJsonDocument::fromJson(line.mid(5)).object().toVariantMap());
            } else if (words[0] == "allow") {
                agents.allow(words[1].toInt(), words[2].toULongLong(), words[3].toInt());
            } else if (words[0] == "refuse") {
                agents.refuse(words[1].toInt());
            } else if (words[0] == "revoke") {
                agents.revoke(words[1].toInt());
            }
        } while (std::cin.rdbuf()->in_avail() > 0);
    });
    return app.exec();
}
