import QtQuick
import QtWayland.Compositor
import QtWayland.Compositor.XdgShell

WaylandCompositor {
    WaylandOutput {
        sizeFollowsWindow: true
        // Qt also sends maximize configurations when the output changes.
        availableGeometry: Qt.rect(0, 0, viewport.width, viewport.height)
        window: Window {
            id: host
            property XdgToplevel browser
            title: browser?.title ? browser.title + " — Foxcult" : "Foxcult"
            width: 1100
            height: 760
            visible: true
            color: "#1a1b26"
            property bool fullscreenRequested: false

            Item {
                id: viewport
                anchors.fill: parent
                clip: true
                onWidthChanged: Qt.callLater(host.fit)
                onHeightChanged: Qt.callLater(host.fit)
            }

            ShellSurfaceItem {
                id: view
                parent: viewport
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
                parent: viewport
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
                    Qt.callLater(() => {
                        if (!host.browser || host.fullscreenRequested) return
                        host.browser.setMaximized()
                        host.fit()
                    })
                    host.showNormal()
                    view.takeFocus()
                }
            }

            function fit() {
                const width = viewport.width
                const height = viewport.height
                if (width <= 0 || height <= 0) return
                if (dialog.shellSurface)
                    dialog.shellSurface.toplevel.sendMaximized(Qt.size(width, height))
                if (browser && !fullscreenRequested)
                    browser.sendMaximized(Qt.size(width, height))
            }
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
