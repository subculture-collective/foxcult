#pragma once

#include <QString>

// Explain why Foxcult cannot start, on stderr and in a window. Returns the exit status.
int showProblem(int argc, char **argv, const QString &problem, const QString &recovery);
