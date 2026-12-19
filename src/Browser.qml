import QtQuick
import QtQuick.Controls
import Foxcult

Window {
    id: host
    readonly property var selected: page.tabs.find(tab => tab.active)
    readonly property real tabId: selected?.id ?? 0
    readonly property string loaded: selected?.url ?? ""
    // Gecko's built-in container IDs for these two names.
    readonly property var spaces: [{ name: "Work", container: 2 },
                                   { name: "Personal", container: 1 },
                                   { name: "Unassigned", container: 0 }]
    readonly property var space: spaceOf(selected)

    title: selected?.title ? selected.title + " — Foxcult" : "Foxcult"
    width: 1100
    height: 760
    visible: true
    color: "#1a1b26"

    function spaceOf(tab) {
        return spaces.find(space => space.container === tab?.container) ?? spaces[2]
    }
    function focusPage() { page.forceActiveFocus() }
    // A new tab has no address at first. A tab opened by a page may stay that way for a while,
    // so only one the user asked for takes the focus straight away.
    property bool opening: false
    function openTab(container) {
        opening = true
        page.newTab(container)
    }
    function focusNewTab() {
        if (opening && loaded === "" || loaded === "about:blank") address.forceActiveFocus()
        opening = false
    }
    onTabIdChanged: {
        if (address.activeFocus) focusPage()
        address.reset()
        // Let both the tab ID and URL settle before moving focus.
        Qt.callLater(focusNewTab)
    }
    onLoadedChanged: {
        if (!address.editing) address.reset()
        Qt.callLater(focusNewTab)
    }

    Shortcut {
        sequence: "Ctrl+T"
        autoRepeat: false
        onActivated: host.openTab(host.space.container)
    }
    Shortcut {
        sequence: "Ctrl+W"
        autoRepeat: false
        onActivated: page.closeTab(host.tabId)
    }
    Shortcut {
        sequence: "Ctrl+L"
        onActivated: {
            address.forceActiveFocus()
            address.selectAll()
        }
    }
    Shortcut { sequence: "Alt+Left"; onActivated: page.back(host.tabId) }
    Shortcut { sequence: "Alt+Right"; onActivated: page.forward(host.tabId) }
    Shortcut { sequences: ["Ctrl+R", "F5"]; onActivated: page.reload(host.tabId) }

    Row {
        id: navigation
        width: parent.width
        height: 40
        enabled: host.tabId > 0

        component NavigationButton: Button {
            height: navigation.height
            width: 80
            focusPolicy: Qt.NoFocus
        }
        NavigationButton {
            text: "Back"
            enabled: host.selected?.canGoBack ?? false
            onClicked: { host.focusPage(); page.back(host.tabId) }
        }
        NavigationButton {
            text: "Forward"
            enabled: host.selected?.canGoForward ?? false
            onClicked: { host.focusPage(); page.forward(host.tabId) }
        }
        NavigationButton {
            text: "Reload"
            onClicked: { host.focusPage(); page.reload(host.tabId) }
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
                text = host.loaded === "about:blank" ? "" : host.loaded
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
            Keys.onEscapePressed: host.focusPage()
            onAccepted: {
                invalid = !page.load(host.tabId, text.trim())
                if (!invalid) host.focusPage()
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
            text: (checked ? "Show tabs" : "Hide tabs") + " · " + host.space.name
        }
    }

    Rectangle {
        id: sidebar
        anchors { top: navigation.bottom; right: parent.right; bottom: parent.bottom }
        visible: !toggle.checked
        width: visible ? Math.min(236, host.width * 0.25) : 0
        color: "#171c26"
        Column {
            id: spaceList
            width: parent.width
            Repeater {
                model: host.spaces
                Button {
                    required property var modelData
                    width: spaceList.width
                    height: 36
                    text: modelData.name
                    highlighted: host.space.name === modelData.name
                    focusPolicy: Qt.NoFocus
                    onClicked: {
                        if (host.space.name === modelData.name) return
                        const tab = page.tabs.find(tab => host.spaceOf(tab).name === modelData.name)
                        if (tab) page.selectTab(tab.id)
                        else host.openTab(modelData.container)
                    }
                }
            }
        }
        Button {
            id: create
            anchors.top: spaceList.bottom
            width: parent.width
            text: "+ New tab"
            focusPolicy: Qt.NoFocus
            onClicked: host.openTab(host.space.container)
        }
        ListView {
            anchors { top: create.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
            clip: true
            model: page.tabs.filter(tab => host.spaceOf(tab).name === host.space.name)
            delegate: Rectangle {
                id: row
                required property var modelData
                width: ListView.view.width
                height: 56
                color: modelData.active ? "#31435a" : "#171c26"
                Column {
                    anchors { left: parent.left; leftMargin: 10; right: close.left; verticalCenter: parent.verticalCenter }
                    Text {
                        width: parent.width
                        text: row.modelData.title || "New tab"
                        textFormat: Text.PlainText
                        color: "#f1f5fa"
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: row.modelData.url
                        textFormat: Text.PlainText
                        color: "#acbcd2"
                        font.pixelSize: 11
                        elide: Text.ElideRight
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: page.selectTab(row.modelData.id)
                }
                ToolButton {
                    id: close
                    anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                    text: "×"
                    palette.buttonText: "#f1f5fa"
                    Accessible.name: "Close tab"
                    focusPolicy: Qt.NoFocus
                    onClicked: page.closeTab(row.modelData.id)
                }
            }
        }
    }

    GeckoView {
        id: page
        anchors { left: parent.left; right: sidebar.left; top: navigation.bottom; bottom: parent.bottom }
        focus: true
        onLeavePromptChanged: "request" in leavePrompt ? leave.open() : leave.close()
    }

    // A page with unsaved input asks before its tab closes or moves on.
    Dialog {
        id: leave
        anchors.centerIn: parent
        width: Math.min(420, parent.width - 40)
        modal: true
        closePolicy: Popup.CloseOnEscape
        title: "Leave this page?"
        Label {
            width: parent.width
            text: page.leavePrompt.text ?? ""
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        footer: DialogButtonBox {
            Button {
                text: page.leavePrompt.stay || "Stay"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                text: page.leavePrompt.leave || "Leave"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
        onAccepted: page.answerLeavePrompt(true)
        onRejected: page.answerLeavePrompt(false)
        onClosed: host.focusPage()
    }
}
