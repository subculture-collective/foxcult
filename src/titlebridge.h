#pragma once

#include <QObject>
#include <QVariantList>
#include <QProcessEnvironment>

class TitleBridge : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString title READ title NOTIFY titleChanged)
    Q_PROPERTY(QStringList missing READ missing NOTIFY tabsChanged)
    Q_PROPERTY(QVariantList tabs READ tabs NOTIFY tabsChanged)

public:
    ~TitleBridge() override;
    bool prepare(QProcessEnvironment &env);
    void setBrowserPid(qint64 pid) { browserPid = pid; }
    QString title() const { return currentTitle; }

    QStringList missing() const { return unavailable; }
    QVariantList tabs() const { return rows; }
    Q_INVOKABLE bool command(const QString &action, int id, const QString &value = {});

signals:
    void tabsChanged();
    void titleChanged();

private:
    void acceptHelper();
    bool readPacket(int fd);
    void setTitle(const QString &title);

    int windowId = -1;
    QStringList unavailable;
    QVariantList rows;
    int listener = -1;
    int active = -1;
    qint64 browserPid = 0;
    QByteArray key;
    QString currentTitle;
};
