#pragma once

#include <QObject>
#include <QProcessEnvironment>

class TitleBridge : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString title READ title NOTIFY titleChanged)

public:
    ~TitleBridge() override;
    bool prepare(QProcessEnvironment &env);
    void setBrowserPid(qint64 pid) { browserPid = pid; }
    QString title() const { return currentTitle; }

signals:
    void titleChanged();

private:
    void acceptHelper();
    bool readPacket(int fd);
    void setTitle(const QString &title);

    int listener = -1;
    int active = -1;
    qint64 browserPid = 0;
    QByteArray key;
    QString currentTitle;
};
