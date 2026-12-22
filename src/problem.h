#pragma once

#include <QString>

// Explain why Foxcult cannot start, on stderr and in a window. Returns the exit status. Only the
// window shows the address that Foxcult was asked to open, because stderr may end up in a log.
int showProblem(int argc, char **argv, const QString &problem, const QString &recovery,
                const QString &address = {});
