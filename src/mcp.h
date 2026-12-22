#pragma once

#include <QString>

// What both ways of asking say when Foxcult does not answer.
constexpr const char *ABSENT_TEXT = "Foxcult is not running, or Agent access is off in its menu.";
constexpr const char *CLOSED_TEXT = "Foxcult has closed the connection.";

// Runs an MCP server on standard input and output until the input closes. The name is what the
// user sees when asked, or empty to use the client's own.
int serveMcp(const QString &name);
