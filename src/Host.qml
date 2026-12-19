import QtQuick
import QtQuick.Controls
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
            title: titleBridge.title ? titleBridge.title + " — Omafoxx" : "Omafoxx"
            width: 1100
            height: 760
            visible: true
            color: "#1a1b26"
            property bool fullscreenRequested: false

            property bool online: titleBridge.tabs.length > 0
            property bool connectedOnce: false
            onOnlineChanged: {
                if (online) connectedOnce = true
                else if (view.surface && !dialog.visible) view.takeFocus()
            }
            // Use the same creation path from the page and the address field.
            Shortcut {
                sequence: "Ctrl+T"
                enabled: create.enabled && navigation.visible && !dialog.visible
                autoRepeat: false
                onActivated: create.openTab()
            }

            Rectangle {
                id: sidebar
                anchors { top: navigation.bottom; right: parent.right; bottom: parent.bottom }
                visible: navigation.visible && !toggle.checked
                width: visible ? Math.min(236, host.width * 0.25) : 0
                enabled: host.online
                color: "#171c26"
                Text {
                    anchors { left: parent.left; right: parent.right; top: create.bottom; margins: 12 }
                    visible: !host.online
                    text: "Sidebar offline. Use Firefox while the helper reconnects."
                    color: "#acbcd2"
                    wrapMode: Text.Wrap
                }
                property string space: navigation.selected?.space ?? "Unassigned"
                Column {
                    id: spaces
                    width: parent.width
                    Repeater {
                        model: ["Work", "Personal", "Unassigned"]
                        Button {
                            required property string modelData
                            property bool missing: titleBridge.missing.includes(modelData)
                            width: spaces.width
                            height: 36
                            text: modelData + (missing ? " · container missing" : "")
                            highlighted: sidebar.space === modelData
                            palette.disabled.buttonText: "#a53734"
                            enabled: !missing
                            focusPolicy: Qt.NoFocus
                            onClicked: {
                                if (sidebar.space === modelData) return
                                const tab = titleBridge.tabs.find(row => row.space === modelData)
                                if (tab) titleBridge.command("select", tab.id)
                                else titleBridge.command("create", -1, modelData)
                            }
                        }
                    }
                }
                Button {
                    id: create
                    anchors.top: spaces.bottom
                    enabled: !titleBridge.missing.includes(sidebar.space)
                    width: parent.width
                    text: "+ New tab"
                    focusPolicy: Qt.NoFocus
                    function openTab() { titleBridge.command("create", -1, sidebar.space) }
                    onClicked: openTab()
                }
                ListView {
                    anchors { top: create.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
                    clip: true
                    model: titleBridge.tabs.filter(tab => tab.space === sidebar.space)
                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width
                        height: 56
                        color: modelData.active ? "#31435a" : "#171c26"
                        Column {
                            anchors { left: parent.left; leftMargin: 10; right: close.left; verticalCenter: parent.verticalCenter }
                            Text {
                                width: parent.width
                                text: modelData.title || "New tab"
                                textFormat: Text.PlainText
                                color: "#f1f5fa"
                                elide: Text.ElideRight
                            }
                            Text {
                                width: parent.width
                                text: modelData.url
                                textFormat: Text.PlainText
                                color: "#acbcd2"
                                font.pixelSize: 11
                                elide: Text.ElideRight
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: titleBridge.command("select", modelData.id)
                        }
                        ToolButton {
                            id: close
                            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                            text: "×"
                            palette.buttonText: "#f1f5fa"
                            Accessible.name: "Close tab"
                            focusPolicy: Qt.NoFocus
                            onClicked: titleBridge.command("close", modelData.id)
                        }
                    }
                }
            }

            Row {
                id: navigation
                width: parent.width
                visible: !host.fullscreenRequested && host.connectedOnce
                enabled: host.online
                height: visible ? 40 : 0
                property var selected: titleBridge.tabs.find(tab => tab.active)
                property int tabId: selected?.id ?? -1
                property string loaded: selected?.url ?? ""
                function focusNewTab() {
                    if (loaded === "about:blank" && visible && enabled && !dialog.visible)
                        address.forceActiveFocus()
                }
                onTabIdChanged: {
                    if (address.activeFocus) view.takeFocus()
                    address.reset()
                    // Let both the tab ID and URL settle before moving focus.
                    Qt.callLater(focusNewTab)
                }
                onLoadedChanged: {
                    if (!address.editing) address.reset()
                    Qt.callLater(focusNewTab)
                }

                Repeater {
                    model: ["Back", "Forward", "Reload"]
                    Button {
                        required property string modelData
                        text: modelData
                        height: navigation.height
                        width: 80
                        focusPolicy: Qt.NoFocus
                        onClicked: {
                            view.takeFocus()
                            titleBridge.command(modelData.toLowerCase(), navigation.tabId)
                        }
                    }
                }
                TextField {
                    id: address
                    width: Math.max(0, navigation.width - 240 - toggle.width)
                    height: navigation.height
                    property bool editing: false
                    property bool invalid: false
                    placeholderText: "Enter an HTTP or HTTPS address"
                    function reset() {
                        editing = invalid = false
                        text = navigation.loaded === "about:blank" ? "" : navigation.loaded
                        cursorPosition = 0
                    }
                    onTextEdited: {
                        editing = true
                        invalid = false
                    }
                    onActiveFocusChanged: {
                        if (activeFocus) selectAll()
                        else reset()
                    }
                    Keys.onEscapePressed: view.takeFocus()
                    Keys.onPressed: event => {
                        if (event.modifiers !== Qt.ControlModifier) return
                        if (event.key === Qt.Key_W) titleBridge.command("close", navigation.tabId)
                        else if (event.key === Qt.Key_L) selectAll()
                        else return
                        event.accepted = true
                    }
                    onAccepted: {
                        invalid = !titleBridge.command("navigate", navigation.tabId, text.trim())
                        if (!invalid) view.takeFocus()
                    }
                    rightPadding: editing ? 144 : 8
                    Label {
                        anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        visible: address.editing
                        text: address.invalid ? "Use http:// or https://" : "Editing"
                        color: address.invalid ? "#f88787" : "#b6a4fa"
                    }
                }
                Button {
                    id: toggle
                    height: navigation.height
                    focusPolicy: Qt.NoFocus
                    checkable: true
                    text: host.online ? (checked ? "Show tabs" : "Hide tabs") + " · " + sidebar.space
                                      : "Sidebar offline"
                }
            }

            Item {
                id: viewport
                anchors { left: parent.left; right: sidebar.left; top: navigation.bottom; bottom: parent.bottom }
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
