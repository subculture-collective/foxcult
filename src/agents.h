#pragma once

// Lets programs of this user see the tabs that the user grants them, over a Unix socket. Nothing
// listens until the user turns this on, and a program learns nothing before it has a grant.
//
// Both sides send one JSON object per line, and the answers come in the order of the questions:
//   {"do": "ask", "name": "My script"}  waits for the user, then answers with the grant's token
//   {"do": "join", "token": "…"}        lets another connection use the same grant
//   {"do": "tabs"}                      lists the granted tabs
// An answer has "ok", and "error" and "message" if that is false.
//
// A grant is one tab or all tabs of a Space. It is never saved. It ends with the connection that
// asked for it, when the user revokes it, or when its tab closes.

#include <QHash>
#include <QJsonObject>
#include <QLocalServer>
#include <QObject>
#include <QVariantList>

class QLocalSocket;

// Where Foxcult listens, or nothing without a runtime directory.
inline QString agentSocket()
{
    const QString runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    return runtime.startsWith('/') ? runtime + "/foxcult/agents" : QString();
}

class Agents : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool on READ on WRITE setOn NOTIFY onChanged)
    // Why nothing listens although this is on.
    Q_PROPERTY(QString problem READ problem NOTIFY onChanged)
    Q_PROPERTY(QVariantList tabs READ tabs WRITE setTabs NOTIFY tabsChanged)
    // Programs that wait for the user's answer: each one's number, name and what started it.
    Q_PROPERTY(QVariantList requests READ requests NOTIFY requestsChanged)
    // The same for those with a grant, with the tab, or 0, and the Space's container.
    Q_PROPERTY(QVariantList grants READ grants NOTIFY grantsChanged)

public:
    explicit Agents(QObject *parent = nullptr) : QObject(parent) { }
    ~Agents() override
    {
        blockSignals(true);
        setOn(false);
    }

    bool on() const { return m_on; }
    void setOn(bool on);
    QString problem() const { return m_problem; }
    QVariantList tabs() const { return m_tabs; }
    void setTabs(const QVariantList &tabs);
    QVariantList requests() const { return m_requests; }
    QVariantList grants() const { return m_grants; }

    // Grants a tab, or all tabs of a Space if the tab is 0.
    Q_INVOKABLE void allow(int number, quint64 tab, int container);
    Q_INVOKABLE void refuse(int number);
    Q_INVOKABLE void revoke(int number);

Q_SIGNALS:
    void onChanged();
    void tabsChanged();
    void requestsChanged();
    void grantsChanged();

private:
    struct Client {
        int number = 0; // Of its request or grant.
        bool owner = false; // It asked, so the grant ends with it.
    };
    struct Grant {
        QByteArray token;
        QHash<quint64, int> ids; // The numbers by which the program knows its tabs.
    };

    void connected();
    void hear(QLocalSocket *socket);
    QJsonObject answer(QLocalSocket *socket, const QJsonObject &question);
    QJsonArray tabsOf(int number);
    void left(QLocalSocket *socket);
    void end(int number, const char *error, const QString &message);

    bool m_on = false;
    QString m_problem;
    QVariantList m_tabs;
    QVariantList m_requests;
    QVariantList m_grants;
    QLocalServer m_server;
    QHash<QLocalSocket *, Client> m_clients;
    QHash<int, Grant> m_granted; // By number.
    int m_last = 0;
};
