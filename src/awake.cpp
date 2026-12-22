#include "awake.h"

#include <QtWaylandClient/QWaylandClientExtension>
#include <QWindow>
#include <qpa/qplatformwindow_p.h>

#include "qwayland-idle-inhibit-unstable-v1.h"

class IdleInhibitManager : public QWaylandClientExtensionTemplate<IdleInhibitManager>,
                           public QtWayland::zwp_idle_inhibit_manager_v1
{
public:
    IdleInhibitManager() : QWaylandClientExtensionTemplate(1) { initialize(); }
};

void keepAwake(QWindow *window, bool on)
{
    static auto *manager = new IdleInhibitManager;
    static zwp_idle_inhibitor_v1 *inhibitor = nullptr;
    if (on == (inhibitor != nullptr))
        return;
    if (!on) {
        zwp_idle_inhibitor_v1_destroy(inhibitor);
        inhibitor = nullptr;
        return;
    }
    auto *wayland = window->nativeInterface<QNativeInterface::Private::QWaylandWindow>();
    if (manager->isActive() && wayland && wayland->surface())
        inhibitor = manager->create_inhibitor(wayland->surface());
}
