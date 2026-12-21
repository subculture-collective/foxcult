// GIO's headers use names that Qt defines as macros, so they come first.
#include <gio/gio.h>

#include "programs.h"

#include <QUrl>

static GAppInfo *programFor(const QByteArray &scheme)
{
    return scheme.isEmpty() ? nullptr : g_app_info_get_default_for_uri_scheme(scheme.constData());
}

QString programFor(const QString &url)
{
    g_autoptr(GAppInfo) program = programFor(QUrl(url).scheme().toUtf8());
    return program ? QString::fromUtf8(g_app_info_get_display_name(program)) : QString();
}

bool openWithProgram(const QString &url)
{
    g_autoptr(GAppInfo) program = programFor(QUrl(url).scheme().toUtf8());
    if (!program)
        return false;
    const QByteArray link = url.toUtf8();
    GList links = {const_cast<char *>(link.constData()), nullptr, nullptr};
    g_autoptr(GError) error = nullptr;
    if (g_app_info_launch_uris(program, &links, nullptr, &error))
        return true;
    qWarning("Could not start %s: %s", g_app_info_get_display_name(program), error->message);
    return false;
}
