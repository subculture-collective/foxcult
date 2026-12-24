import QtQuick
import QtQuick.Controls
import Foxcult

// What a page shows and then waits for: a message, a question, a login. It covers only its own
// half of the window, and waits with its tab.
FocusScope {
    id: cover

    // The tab's first dialog, from extensions/Dialogs.sys.mjs, or undefined.
    property var asked
    readonly property int number: asked?.number ?? 0
    readonly property string kind: asked?.kind ?? ""
    // A click or key that was meant for the page must not answer a dialog that just appeared.
    readonly property bool settling: settle.running

    signal answered(var command)
    signal pressed()

    function answer(yes) {
        if (settling || !number) return
        answered({ command: "answerDialog", number, yes: yes || kind === "alert", value: field.text,
                   password: password.text, checked: stop.visible && stop.checked })
        password.clear()
    }
    function begin() {
        field.text = asked?.value ?? ""
        password.clear()
        stop.checked = false
        settle.restart()
        if (field.visible) {
            field.focus = true
            field.selectAll()
        } else {
            plain.focus = true
        }
    }

    visible: number > 0
    onNumberChanged: {
        settle.restart() // At once, because the one before may have just been answered.
        Qt.callLater(begin) // When the fields that the kind shows have followed it.
    }
    Component.onCompleted: Qt.callLater(begin)
    Keys.onPressed: event => {
        const enter = event.key === Qt.Key_Return || event.key === Qt.Key_Enter
        if (!enter && event.key !== Qt.Key_Escape) return
        event.accepted = true
        if (!event.isAutoRepeat) answer(enter)
    }

    Timer { id: settle; interval: 1000 }
    // Also for one that appeared while Foxcult was in the background.
    Connections {
        target: cover.Window.window
        function onActiveChanged() { if (cover.Window.active) settle.restart() }
    }

    // Keeps the pointer off the page, and hides one that another page is about to replace.
    Rectangle {
        anchors.fill: parent
        color: Qt.alpha(palette.window, cover.asked?.address ? 1 : 0.6)
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
            onPressed: {
                cover.forceActiveFocus()
                cover.pressed()
            }
            onWheel: wheel => wheel.accepted = true
        }
    }

    Rectangle {
        anchors.centerIn: parent
        width: Math.min(Theme.px(420), parent.width - 12)
        height: Math.min(parent.height, content.height + 2 * content.y)
        clip: true
        color: palette.window
        border.color: palette.mid
        radius: Theme.radius
        MouseArea { anchors.fill: parent }
        Item { id: plain }

        Column {
            id: content
            x: 16
            y: 14
            width: parent.width - 32
            spacing: 8

            // The site comes first. A long name loses its start, so the part that says whose site
            // it is stays.
            Label {
                width: parent.width
                text: cover.asked?.site || "This page"
                textFormat: Text.PlainText
                font.bold: true
                elide: Text.ElideLeft
            }
            Label {
                width: parent.width
                visible: text !== ""
                text: cover.kind === "login"
                    ? (cover.asked.proxy ? "is a proxy that wants a name and password."
                                         : "wants a name and password.")
                    : cover.asked?.own ? "" : "says:"
                wrapMode: Text.Wrap
            }
            Label {
                width: parent.width
                visible: cover.asked?.exposed ?? false
                text: "Not secure: others may read the password."
                color: Theme.bad
                wrapMode: Text.Wrap
            }
            Label {
                width: parent.width
                visible: cover.kind === "login" && message.text !== ""
                text: `The ${cover.asked?.proxy ? "proxy" : "site"} calls this login:`
                color: palette.placeholderText
                wrapMode: Text.Wrap
            }
            Flickable {
                width: parent.width
                // What does not fit scrolls.
                height: Math.min(contentHeight, Math.max(36, cover.height - 200))
                visible: message.text !== ""
                contentHeight: message.height
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                ScrollBar.vertical: ScrollBar {}
                Label {
                    id: message
                    width: parent.width
                    text: cover.asked?.text ?? ""
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                }
            }
            TextField {
                id: field
                width: parent.width
                visible: cover.kind === "prompt" || cover.kind === "login"
                placeholderText: cover.kind === "login" ? "Name" : ""
            }
            TextField {
                id: password
                width: parent.width
                visible: cover.kind === "login"
                placeholderText: "Password"
                echoMode: TextInput.Password
            }
            CheckBox {
                id: stop
                width: parent.width
                visible: text !== ""
                text: cover.asked?.check ?? ""
            }
            Row {
                anchors.right: parent.right
                spacing: 8
                Button {
                    visible: cover.kind !== "alert"
                    enabled: !cover.settling
                    text: "Cancel"
                    Keys.onReturnPressed: event => { if (!event.isAutoRepeat) cover.answer(false) }
                    Keys.onEnterPressed: event => { if (!event.isAutoRepeat) cover.answer(false) }
                    onClicked: cover.answer(false)
                }
                Button {
                    enabled: !cover.settling
                    highlighted: true
                    text: cover.kind === "login" ? "Sign in" : cover.asked?.accept || "OK"
                    onClicked: cover.answer(true)
                }
            }
        }
    }
}
