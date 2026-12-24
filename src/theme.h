#pragma once

#include <QColor>
#include <QFileSystemWatcher>
#include <QLocalSocket>
#include <QObject>
#include <QTimer>

class QGuiApplication;

// Makes Foxcult's own parts look like the desktop: the colors of Omarchy's theme, which it follows
// while it runs, and Hyprland's rounded corners. The colors that Qt has a role for are the
// application's palette. Without a theme that can be read it has dark colors of its own.
class Theme : public QObject {
    Q_OBJECT
    Q_PROPERTY(QColor chosen MEMBER m_chosen NOTIFY changed) // Behind the row that is chosen.
    Q_PROPERTY(QColor bad MEMBER m_bad NOTIFY changed)
    Q_PROPERTY(QColor good MEMBER m_good NOTIFY changed)
    Q_PROPERTY(QColor warning MEMBER m_warning NOTIFY changed)
    Q_PROPERTY(int radius MEMBER m_radius NOTIFY changed)
    Q_PROPERTY(int small MEMBER m_small CONSTANT)

public:
    // Gives the application the desktop's look, before it loads any QML.
    static void follow(QGuiApplication *app);
    explicit Theme(QObject *parent);
    // A height made for the usual text size, at the one that the user has set.
    Q_INVOKABLE int px(double size) const { return qRound(size * m_scale); }

Q_SIGNALS:
    void changed();

private:
    void read();
    void askRounding();

    QColor m_chosen, m_bad, m_good, m_warning;
    int m_radius = 0;
    int m_small;
    double m_scale;
    QFileSystemWatcher m_watcher;
    QTimer m_pause;
    QLocalSocket m_hyprland;
};
