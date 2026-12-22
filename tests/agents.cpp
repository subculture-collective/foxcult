// Grants made-up tabs to programs. Takes commands from standard input, one per line, and prints the
// lists of requests and grants whenever they change:
//   on | off | tabs JSON | allow NUMBER TAB CONTAINER | refuse NUMBER | revoke NUMBER
#include "agents.h"

#include <cstdio>
#include <iostream>
#include <string>

#include <QCoreApplication>
#include <QJsonArray>
#include <QJsonDocument>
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
