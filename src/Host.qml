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

            ShellSurfaceItem {
                id: view
                Connections {
                    target: view.surface
                    function onHasContentChanged() {
                        if (view.surface.hasContent)
                            view.takeFocus()
                    }
                }
                focusOnClick: true
                autoCreatePopupItems: true
            }

            function fit() {
                if (browser && !browser.fullscreen && width > 0 && height > 0)
                    browser.sendMaximized(Qt.size(width, height))
            }

            onWidthChanged: fit()
            onHeightChanged: fit()
        }
    }

    XdgShell {
        onToplevelCreated: (toplevel, surface) => {
            if (!view.shellSurface) {
                host.browser = toplevel
                view.shellSurface = surface
                host.fit()
            }
        }
    }
}
