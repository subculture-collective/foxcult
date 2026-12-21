#pragma once

#include <QString>

// The program the desktop opens this link with, or an empty name if there is none.
QString programFor(const QString &url);
// Opens the link with that program. Returns false if it could not start.
bool openWithProgram(const QString &url);
