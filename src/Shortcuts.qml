import QtQuick
import QtQuick.Controls
import Foxcult

// Shows what the keyboard can do, and lets the user give an action another key.
Dialog {
    id: root
    // From Browser.qml. Each has a name for session.json, one for the user, and its first keys.
    required property var actions
    required property var page
    property string recording: "" // The action that waits for its new key.
    property string problem: ""
    // Text fields and pages would miss these.
    readonly property var needed: ["Ctrl+A", "Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Z"]

    // The user's keys, or else those that the action starts with and that no other action was given.
    function keysOf(action) {
        const own = page.shortcuts
        return own[action.id] ?? action.keys.filter(
            key => !actions.some(other => own[other.id]?.includes(key)))
    }
    function userOf(key) { return actions.find(action => keysOf(action).includes(key)) }
    // Without keys, the action gets back those that it starts with.
    function change(action, keys) {
        const own = Object.assign({}, page.shortcuts)
        delete own[action.id]
        if (keys && keys.join() !== action.keys.join()) own[action.id] = keys
        page.shortcuts = own
    }
    function record(action) {
        problem = ""
        recording = action.id
        recorder.forceActiveFocus()
    }
    function press(event) {
        event.accepted = true
        if (event.isAutoRepeat) return
        const action = actions.find(action => action.id === recording)
        const key = page.shortcutName(event.key, event.modifiers)
        if (event.key === Qt.Key_Escape) return list.forceActiveFocus()
        if (key === "Backspace") {
            change(action, [])
            return list.forceActiveFocus()
        }
        if (!key) return // Only Ctrl, Alt or Shift so far.
        const user = userOf(key)
        problem = needed.includes(key) ? `Pages and text fields need ${key}.`
            : !/^((Ctrl|Alt|Meta)\+|Shift\+(Alt|Meta)\+|(Shift\+)?F\d+$)/.test(key)
                ? "Use a key together with Ctrl or Alt, or one of F1 to F12."
            : user && user !== action ? `${key} is already used for “${user.name}”.` : ""
        if (problem) return
        change(action, [key])
        list.forceActiveFocus()
    }

    anchors.centerIn: parent
    width: Math.min(Theme.px(520), parent.width - 40)
    height: Math.min(460, parent.height - 40)
    modal: true
    focus: true
    title: "Keyboard shortcuts"
    onOpened: problem = ""

    Item {
        id: recorder
        // Before the shortcuts themselves, and before Escape closes the dialog.
        Keys.onShortcutOverride: event => event.accepted = true
        Keys.onPressed: event => root.press(event)
        onActiveFocusChanged: if (!activeFocus) root.recording = ""
    }
    ListView {
        id: list
        anchors { fill: parent; bottomMargin: hint.height + 8 }
        clip: true
        focus: true
        spacing: 4
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        // Not rows that are made again, which would lose the focus and the place.
        model: root.actions
        delegate: Row {
            id: row
            required property var modelData
            readonly property bool waits: root.recording === modelData.id
            readonly property bool changed: root.page.shortcuts[modelData.id] !== undefined
            width: ListView.view.width - 12
            spacing: 8
            Column {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - keys.width - reset.width - 16
                Label {
                    width: parent.width
                    text: row.modelData.name
                    elide: Text.ElideRight
                }
                Label {
                    width: parent.width
                    visible: row.changed
                    text: "At first " + row.modelData.keys.join(" or ")
                    font.pixelSize: Theme.small
                    elide: Text.ElideRight
                }
            }
            Button {
                id: keys
                width: Theme.px(190)
                highlighted: row.waits
                text: row.waits ? "Press the new key" : root.keysOf(row.modelData).join(" or ") || "None"
                Accessible.name: `${row.modelData.name}: ${text}`
                onClicked: root.record(row.modelData)
            }
            Button {
                id: reset
                width: Theme.px(70)
                opacity: row.changed ? 1 : 0
                enabled: row.changed
                text: "Reset"
                onClicked: {
                    const taken = row.modelData.keys.map(key => [key, root.userOf(key)])
                        .find(([, user]) => user && user !== row.modelData)
                    root.change(row.modelData)
                    root.problem = taken ? `${taken[0]} stays with “${taken[1].name}”.` : ""
                }
            }
        }
    }
    Label {
        id: hint
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        text: root.problem || (root.recording ? "Escape keeps the old key. Backspace leaves the action without one."
                                              : "Click a key to change it.")
        color: root.problem ? Theme.bad : palette.windowText
        wrapMode: Text.Wrap
    }
    footer: DialogButtonBox {
        Button {
            text: "Reset all"
            enabled: Object.keys(root.page.shortcuts).length > 0
            DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
            onClicked: {
                root.problem = ""
                root.page.shortcuts = ({})
            }
        }
        Button {
            text: "Close"
            DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
        }
    }
}
