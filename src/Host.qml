import QtQuick
import QtWayland.Compositor
import QtWayland.Compositor.XdgShell

WaylandCompositor {
    WaylandOutput {
        sizeFollowsWindow: true
        window: Window {
            id: host
            property XdgToplevel browser
            title: titleBridge.title ? titleBridge.title + " — Omafoxx" : "Omafoxx"
            width: 1100
            height: 760
            visible: true
            color: "#1a1b26"
            property bool fullscreenRequested: false

            ShellSurfaceItem {
                id: view
                enabled: !dialog.visible
                // Firefox draws permission panels on child surfaces. Moving
                // keyboard focus to them deactivates the browser mid-click.
                onChildrenChanged: {
                    for (const child of children) {
                        if (child instanceof WaylandQuickItem)
                            child.focusOnClick = false
                    }
                }
                // Qt positions automatic popups at the unconstrained point,
                // including when a menu would fall outside the tile.
                function placeMenus() {
                    for (const child of children) {
                        if (child instanceof ShellSurfaceItem) {
                            child.x = Math.max(0, Math.min(child.x, width - child.width))
                            child.y = Math.max(0, Math.min(child.y, height - child.height))
                        }
                    }
                }
                onWidthChanged: Qt.callLater(placeMenus)
                onHeightChanged: Qt.callLater(placeMenus)
                Connections {
                    target: view.surface
                    function onHasContentChanged() {
                        if (view.surface?.hasContent)
                            view.takeFocus()
                    }
                }
                focusOnClick: true
                autoCreatePopupItems: true
            }

            // Firefox's GTK file chooser is a transient of the main window.
            ShellSurfaceItem {
                id: dialog
                visible: surface?.hasContent ?? false
                anchors.centerIn: parent
                autoCreatePopupItems: true
                onVisibleChanged: {
                    if (visible) takeFocus()
                    else if (view.surface) view.takeFocus()
                }
                onSurfaceDestroyed: shellSurface = null
            }

            Connections {
                target: host.browser
                function onSetFullscreen() {
                    host.fullscreenRequested = true
                    host.showFullScreen()
                }
                function onUnsetFullscreen() {
                    host.fullscreenRequested = false
                    // Switch Qt's output-resize handler back from fullscreen.
                    Qt.callLater(host.browser.setMaximized)
                    host.showNormal()
                    view.takeFocus()
                }
            }

            function fit() {
                if (dialog.shellSurface)
                    dialog.shellSurface.toplevel.sendMaximized(Qt.size(width, height))
                if (browser && !fullscreenRequested && width > 0 && height > 0)
                    browser.sendMaximized(Qt.size(width, height))
            }

            onWidthChanged: fit()
            onHeightChanged: fit()
        }
    }

    XdgShell {
        onPopupCreated: (popup, surface) => {
            surface.surface.destinationSizeChanged.connect(() => Qt.callLater(view.placeMenus))
        }
        onToplevelCreated: (toplevel, surface) => {
            if (!view.shellSurface) {
                host.browser = toplevel
                view.shellSurface = surface
                host.fit()
            } else {
                toplevel.parentToplevelChanged.connect(() => {
                    if (toplevel.parentToplevel === host.browser && !dialog.shellSurface) {
                        dialog.shellSurface = surface
                        host.fit()
                    }
                })
            }
        }
    }
}
