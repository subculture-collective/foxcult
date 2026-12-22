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

static void openFolderOf(const char *uri)
{
    g_autoptr(GFile) file = g_file_new_for_uri(uri);
    g_autoptr(GFile) folder = g_file_get_parent(file);
    g_autofree char *address = g_file_get_uri(folder);
    g_autoptr(GError) error = nullptr;
    if (!g_app_info_launch_default_for_uri(address, nullptr, &error))
        qWarning("Could not open %s: %s", address, error->message);
}

// The file manager's answer to ShowItems.
static void shown(GObject *bus, GAsyncResult *result, gpointer data)
{
    g_autofree char *uri = static_cast<char *>(data);
    g_autoptr(GVariant) reply = g_dbus_connection_call_finish(G_DBUS_CONNECTION(bus), result,
                                                              nullptr);
    if (!reply)
        openFolderOf(uri);
}

void showFile(const QString &path)
{
    g_autoptr(GFile) file = g_file_new_for_path(path.toUtf8().constData());
    char *uri = g_file_get_uri(file);
    g_autoptr(GDBusConnection) bus = g_bus_get_sync(G_BUS_TYPE_SESSION, nullptr, nullptr);
    if (!bus) {
        openFolderOf(uri);
        g_free(uri);
        return;
    }
    const char *files[] = {uri, nullptr};
    // Selects the file in its folder. Nautilus and most other file managers offer this.
    g_dbus_connection_call(bus, "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                           "org.freedesktop.FileManager1", "ShowItems",
                           g_variant_new("(^ass)", files, ""), nullptr, G_DBUS_CALL_FLAGS_NONE,
                           -1, nullptr, shown, uri);
}
