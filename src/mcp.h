#pragma once

#include <QJsonDocument>
#include <QJsonObject>
#include <QString>

// What both ways of asking say when Foxcult does not answer.
constexpr const char *ABSENT_TEXT = "Foxcult is not running, or Agent access is off in its menu.";
constexpr const char *CLOSED_TEXT = "Foxcult has closed the connection.";

// A successful reply as both ways print it.
inline QByteArray printed(QJsonObject reply)
{
    reply.remove("ok");
    return QJsonDocument(reply).toJson();
}

// Runs an MCP server on standard input and output until the input closes. The name is what the
// user sees when asked, or empty to use the client's own.
int serveMcp(const QString &name);
