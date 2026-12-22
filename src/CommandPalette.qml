import QtQuick
import QtQuick.Controls

// Commands or tabs, found by typing a part of their name. It runs one and is gone.
Dialog {
    id: root
    // The window, for its focus.
    required property var host
    // Gives what there is to find, in order: what to call it, what to show beside it, why it cannot
    // be done now, or "", and what to do. A tab has its address as the detail, which is found too.
    property var entries: () => []
    property string hint
    // What gets the keys back. Set as long as it waits for them, so that it keeps what it has.
    property Item field: null
    // The text field's selection, which it loses with the focus.
    property var draft: ({})
    property int at: 0
    readonly property var rows: {
        if (!visible) return []
        const words = plain(search.text).split(/\s+/).filter(word => word)
        const starts = command => {
            const name = plain(command.name).split(/\s+/)
            return words.every(word => name.some(part => part.startsWith(word)))
        }
        const found = entries().filter(({ name, detail }) => {
            const text = plain(`${name} ${detail ?? ""}`)
            return words.every(word => text.includes(word))
        })
        // Names where the words start come first. Otherwise they stay in order.
        return [...found.filter(starts), ...found.filter(command => !starts(command))]
    }

    // Without case and accents.
    function plain(text) { return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase() }
    function find(hint, entries) {
        root.hint = hint
        root.entries = entries
        open()
    }
    function step(by) { if (rows.length) at = (at + by + rows.length) % rows.length }
    function choose(command) {
        if (!command || command.reason) return
        // First, so that the command finds the focus where it was, and no dialog over it.
        close()
        command.run()
    }

    anchors.centerIn: parent
    width: Math.min(460, parent.width - 40)
    height: Math.min(420, parent.height - 40)
    modal: true
    focus: true
    // At once, so that what follows close() sees it closed.
    enter: null
    exit: null
    onAboutToShow: {
        const item = host.activeFocusItem
        if (item instanceof TextInput)
            draft = { text: item.text, cursor: item.cursorPosition,
                      anchor: item.cursorPosition === item.selectionStart ? item.selectionEnd
                                                                          : item.selectionStart }
        field = item
        search.clear()
        at = 0
    }
    onOpened: {
        search.entered = false
        search.forceActiveFocus()
    }
    onClosed: {
        const item = field
        if (item?.visible) {
            item.forceActiveFocus()
            if (item instanceof TextInput && item.text === draft.text)
                item.select(draft.anchor, draft.cursor)
        } else {
            host.focusPage()
        }
        field = null
    }

    TextField {
        id: search
        // Enter runs on release, so that holding it cannot press it in what gets the keys next.
        property bool entered: false
        function enter(event) { return event.key === Qt.Key_Return || event.key === Qt.Key_Enter }
        width: parent.width
        placeholderText: root.hint
        onTextEdited: root.at = 0
        Keys.onUpPressed: root.step(-1)
        Keys.onDownPressed: root.step(1)
        Keys.onPressed: event => {
            if (!enter(event)) return
            event.accepted = true
            if (!event.isAutoRepeat) entered = true
        }
        Keys.onReleased: event => {
            if (!enter(event)) return
            event.accepted = true
            if (event.isAutoRepeat || !entered) return
            entered = false
            root.choose(root.rows[root.at])
        }
    }
    ListView {
        id: list
        anchors { fill: parent; topMargin: search.height + 8 }
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        model: root.rows
        function follow() { positionViewAtIndex(root.at, ListView.Contain) }
        onModelChanged: Qt.callLater(follow)
        Connections {
            target: root
            function onAtChanged() { list.follow() }
        }
        delegate: Rectangle {
            id: row
            required property var modelData
            required property int index
            width: ListView.view.width
            height: modelData.detail ? 44 : 30
            color: index === root.at ? Qt.alpha(root.palette.highlight, 0.25) : "transparent"
            Column {
                anchors { left: parent.left; right: note.left; margins: 8
                          verticalCenter: parent.verticalCenter }
                opacity: row.modelData.reason ? 0.5 : 1
                Text {
                    width: parent.width
                    text: row.modelData.name
                    textFormat: Text.PlainText // Names of Spaces are the user's, titles a page's.
                    color: root.palette.windowText
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    visible: text !== ""
                    text: row.modelData.detail ?? ""
                    textFormat: Text.PlainText
                    color: root.palette.windowText
                    opacity: 0.8
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
            }
            Text {
                id: note
                anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                width: Math.min(implicitWidth, parent.width * 0.6)
                text: row.modelData.reason || row.modelData.note
                textFormat: Text.PlainText
                color: root.palette.windowText
                opacity: row.modelData.reason ? 0.5 : 0.8
                elide: Text.ElideRight
            }
            MouseArea {
                anchors.fill: parent
                onClicked: root.choose(row.modelData)
            }
        }
        Label {
            visible: list.count === 0
            text: "Nothing found"
        }
    }
}
