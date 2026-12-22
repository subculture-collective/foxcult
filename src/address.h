#pragma once

#include <QByteArray>
#include <QString>
#include <QUrl>

// An http or https address in the form that Gecko loads, or nothing if it is not one.
inline QByteArray loadable(const QString &address)
{
    // Gecko leaves characters such as | and { unescaped, which QUrl's strict mode refuses.
    const QUrl url(address, QUrl::TolerantMode);
    if (!url.isValid() || url.host().isEmpty()
        || (url.scheme() != "http" && url.scheme() != "https"))
        return {};
    return url.toEncoded();
}

// The host that Gecko loads for an address, which rules match exactly and the user sees. Read back
// from what Gecko gets, so that a host name in another script is in its xn-- form, and a name in
// front of an @ is not taken for the host.
inline QString hostOf(const QString &address)
{
    const QString host = QUrl(QString::fromUtf8(loadable(address))).host(QUrl::FullyEncoded);
    return host.contains(u':') ? u'[' + host + u']' : host;
}
