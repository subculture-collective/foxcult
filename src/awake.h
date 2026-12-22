#pragma once

class QWindow;

// Keeps the screen on while the window is visible. The desktop drops this if Foxcult crashes.
void keepAwake(QWindow *window, bool on);
