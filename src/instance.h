#pragma once

// Foxcult that is already running takes addresses from later launches, over a Unix socket in the
// profile's parent directory. Only the user who owns the profile can reach it.
//
// A launch sends the address and its activation token, each followed by a newline. The answer
// "ok" means that the address is queued.

#include <functional>

#include <QByteArray>
#include <QObject>

#include "profile.h"

// Opens the profile. If another Foxcult has it, sends that one the address, which may be empty,
// and sets sent. Waits for one that is starting or closing.
Profile openOrSend(bool disposable, const QByteArray &address, const QByteArray &token, bool &sent);

class Instance
{
public:
    // accept answers the sender. It returns false if the sender has given up, and only if it
    // returns true may the address be queued.
    using Receive = std::function<void(const QByteArray &address, const QByteArray &token,
                                       const std::function<bool()> &accept)>;

    Instance(const QString &directory, Receive receive);
    ~Instance() { close(); }

    // Stops listening, so that later launches wait for the profile.
    void close();

private:
    void connected();

    int m_directory = -1;
    int m_socket = -1;
    Receive m_receive;
    std::unique_ptr<QObject> m_clients; // Also the notifier for new connections.
};
