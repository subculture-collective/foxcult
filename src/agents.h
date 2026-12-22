#pragma once

// Lets programs of this user see and control the tabs that the user grants them, over a Unix
// socket. Nothing listens until the user turns this on, and a program learns nothing before it has a grant.
//
// Both sides send one JSON object per line, and the answers come in the order of the questions:
//   {"do": "ask", "name": "My script"}  waits for the user, then answers with the grant's token
//   {"do": "join", "token": "…"}        lets another connection use the same grant
//   {"do": "tabs"}                      lists the granted tabs
//   {"do": "open", "url": "…"}          a new tab in the granted Space, behind the current one
//   {"do": "go", "tab": 1, "url": "…"}  also "back", "forward" and "reload", without "url"
//   {"do": "focus", "tab": 1}           brings the tab to the front, without raising the window
//   {"do": "close", "tab": 1}
// "go", "back", "forward" and "reload" take a "document" too, and do nothing if the tab has another
// one by now. An answer has "ok", and "error" and "message" if that is false, with "over" if the
// grant is gone. A successful one has "session", which is another one for every grant. One about a
// tab has its "tab", "title", "url", "active" and "document". A tab gets another document number when
// it loads a page.
//
// The errors are "missing" (no such tab in this grant), "invalid", "refused", "stale" (another
// document), "asks" (the page asks the user whether to leave it), "busy" (the user is busy in Foxcult),
// "timeout" and "ended".
//
// A grant is one tab or all tabs of a Space. It is never saved. It ends with the connection that
// asked for it, when the user revokes it, or when its tab closes.

#include <QHash>
#include <QJsonObject>
#include <QLocalServer>
#include <QObject>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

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
    // The page's Spaces, site rules, Essentials and question about leaving, as GeckoView has them.
    Q_PROPERTY(QVariantList spaces MEMBER m_spaces)
    Q_PROPERTY(QVariantList rules MEMBER m_rules)
    Q_PROPERTY(QVariantList essentials MEMBER m_essentials)
    Q_PROPERTY(QVariantMap leavePrompt MEMBER m_leavePrompt WRITE setLeavePrompt)
    // Whether the user is busy in the window. Set it when look() asks.
    Q_PROPERTY(bool busy MEMBER m_busy)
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
    void setLeavePrompt(const QVariantMap &prompt);
    // How long a command may take. Only the tests change it.
    void setLimit(int milliseconds) { m_limit = milliseconds; }
    QVariantList requests() const { return m_requests; }
    QVariantList grants() const { return m_grants; }

    // Grants a tab, or all tabs of a Space if the tab is 0.
    Q_INVOKABLE void allow(int number, quint64 tab, int container);
    Q_INVOKABLE void refuse(int number);
    Q_INVOKABLE void revoke(int number);
    // What the engine answers to engineWanted(), with its number.
    Q_INVOKABLE void done(const QVariantMap &result);

Q_SIGNALS:
    void onChanged();
    void tabsChanged();
    void requestsChanged();
    void grantsChanged();
    void look(); // Set busy now.
    void engineWanted(const QVariantMap &command);
    void focusWanted(quint64 tab);
    void closeWanted(quint64 tab);

private:
    struct Client {
        int number = 0; // Of its request or grant.
        bool owner = false; // It asked, so the grant ends with it.
        int call = 0; // The command that it waits for. Its next one is read after the reply.
    };
    struct Grant {
        QByteArray token;
        QString session; // A random name, so that another grant's numbers are not taken for these.
        // The numbers by which the program knows its tabs and their documents.
        QHash<quint64, int> tabs;
        QHash<quint64, int> documents;
    };

    // A command that waits for the engine or for the tab list.
    struct Call {
        QLocalSocket *socket = nullptr;
        QString what;
        quint64 tab = 0;
        bool restored = false; // Focus has to load the tab's page.
        bool looking = false; // Focus has asked the engine about the tab.
        QVariantMap result; // The engine's answer.
        QTimer *limit = nullptr;
    };

    void connected();
    void hear(QLocalSocket *socket);
    QJsonObject answer(QLocalSocket *socket, const QJsonObject &question);
    QJsonObject control(QLocalSocket *socket, const QString &what, const QJsonObject &question);
    int begin(QLocalSocket *socket, const Call &call);
    void settle(int call);
    void settleAll();
    void finish(int call, const QJsonObject &reply);
    void forget(QLocalSocket *socket);
    QList<QVariantMap> tabsOf(int number) const;
    QVariantMap tabOf(int number, quint64 id) const;
    QJsonObject entry(int number, const QVariantMap &tab, const QVariantMap &page);
    void left(QLocalSocket *socket);
    void end(int number, const char *error, const QString &message);

    bool m_on = false;
    QString m_problem;
    QVariantList m_tabs;
    QVariantList m_spaces;
    QVariantList m_rules;
    QVariantList m_essentials;
    QVariantMap m_leavePrompt;
    bool m_busy = false;
    int m_limit = 30000;
    QHash<int, Call> m_calls; // By number.
    int m_lastCall = 0;
    QVariantList m_requests;
    QVariantList m_grants;
    QLocalServer m_server;
    QHash<QLocalSocket *, Client> m_clients;
    QHash<int, Grant> m_granted; // By number.
    int m_last = 0;
};
