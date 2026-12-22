import QtQuick
import QtQuick.Controls

// Chooses files inside the window: some to open, or one place to save to. Qt's own file dialog
// cannot choose more than one file, and the desktop's would be another window.
Rectangle {
    id: chooser

    property bool saves: false
    property bool multiple: false
    property string title
    // What a path is and what a folder holds. QML cannot tell, and Qt's folder model cannot
    // open a folder with # or ? in its name.
    property var exists
    property var isFolder
    property var list
    property var entries: []
    property string folder: "/"
    property var picked: []
    readonly property string target: folder.replace(/\/?$/, "/") + name.text

    signal chosen(var paths)
    signal canceled()

    function start(where, suggested) {
        name.text = suggested
        picked = []
        replace.close()
        go(isFolder(where) ? where : "/")
        if (saves) {
            name.forceActiveFocus()
            name.selectAll()
        } else {
            files.forceActiveFocus()
        }
    }
    function go(where) {
        if (!isFolder(where)) return
        folder = where.replace(/(.)\/$/, "$1")
        entries = list(folder)
        files.currentIndex = 0
        if (!multiple) picked = []
    }
    function pick(path) {
        if (saves) name.text = path.slice(path.lastIndexOf("/") + 1)
        else if (!multiple) picked = [path]
        else if (picked.includes(path)) picked = picked.filter(other => other !== path)
        else picked = [...picked, path]
    }
    function accept() {
        if (!accepter.enabled) return
        if (!saves) chosen(picked)
        else if (exists(target)) replace.open()
        else chosen([target])
    }

    color: palette.window
    Keys.onEscapePressed: canceled()
    // Keep the pointer off the page.
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        onWheel: wheel => wheel.accepted = true
    }

    Label {
        id: heading
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
        text: chooser.title
        // It can hold a site's name.
        textFormat: Text.PlainText
        elide: Text.ElideLeft
        font.bold: true
    }
    Button {
        id: up
        anchors { left: parent.left; top: heading.bottom; margins: 10 }
        width: 60
        text: "Up"
        enabled: chooser.folder !== "/"
        focusPolicy: Qt.NoFocus
        onClicked: chooser.go(chooser.folder.replace(/\/[^\/]*$/, "") || "/")
    }
    TextField {
        anchors { left: up.right; right: parent.right; top: up.top; leftMargin: 8; rightMargin: 10 }
        text: chooser.folder
        onAccepted: {
            chooser.go(text)
            text = Qt.binding(() => chooser.folder)
        }
        onActiveFocusChanged: if (!activeFocus) text = Qt.binding(() => chooser.folder)
        Accessible.name: "Folder"
    }
    ListView {
        id: files
        anchors {
            left: parent.left; right: parent.right; top: up.bottom; margins: 10
            bottom: chooser.saves ? name.top : accepter.top
        }
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        Keys.onSpacePressed: currentItem?.clicked()
        Keys.onReturnPressed: enter()
        Keys.onEnterPressed: enter()
        Keys.onPressed: event => { if (event.key === Qt.Key_Backspace) up.clicked() }
        // Opens a folder, or takes what is chosen, or the file under the cursor.
        function enter() {
            if (currentItem?.isFolder) return currentItem.clicked()
            if (currentItem && !chooser.picked.length) currentItem.clicked()
            chooser.accept()
        }
        model: chooser.entries
        delegate: ItemDelegate {
            id: item
            required property string modelData  // A folder's name ends with /.
            readonly property bool isFolder: modelData.endsWith("/")
            readonly property string path: chooser.folder.replace(/\/?$/, "/")
                                           + modelData.replace(/\/$/, "")
            width: ListView.view.width
            height: 32
            highlighted: chooser.saves ? modelData === name.text : chooser.picked.includes(path)
            focusPolicy: Qt.NoFocus
            contentItem: Text {
                text: item.modelData
                textFormat: Text.PlainText
                color: item.highlighted ? item.palette.highlightedText : item.palette.windowText
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideMiddle
            }
            background: Rectangle {
                // Where the arrow keys are.
                border.width: item.ListView.isCurrentItem && files.activeFocus ? 1 : 0
                border.color: item.palette.highlight
                color: item.highlighted ? item.palette.highlight
                    : item.hovered ? Qt.alpha(item.palette.windowText, 0.1) : "transparent"
            }
            onClicked: {
                if (isFolder) chooser.go(path)
                else chooser.pick(path)
            }
            onDoubleClicked: if (!isFolder && !chooser.multiple) chooser.accept()
        }
    }
    TextField {
        id: name
        visible: chooser.saves
        anchors { left: parent.left; right: parent.right; bottom: accepter.top; margins: 10 }
        Accessible.name: "File name"
        onAccepted: chooser.accept()
    }
    Label {
        anchors { left: parent.left; right: cancel.left; margins: 10
                  verticalCenter: accepter.verticalCenter }
        visible: chooser.multiple && chooser.picked.length > 0
        text: `${chooser.picked.length} chosen`
    }
    Button {
        id: cancel
        anchors { right: accepter.left; bottom: parent.bottom; margins: 10 }
        text: "Cancel"
        focusPolicy: Qt.NoFocus
        onClicked: chooser.canceled()
    }
    Button {
        id: accepter
        anchors { right: parent.right; bottom: parent.bottom; margins: 10 }
        text: chooser.saves ? "Save" : "Open"
        enabled: chooser.saves
            ? !["", ".", ".."].includes(name.text) && !name.text.includes("/")
              && !chooser.isFolder(chooser.target)
            : chooser.picked.length > 0
        focusPolicy: Qt.NoFocus
        onClicked: chooser.accept()
    }

    Dialog {
        id: replace
        palette: chooser.palette
        anchors.centerIn: parent
        width: Math.min(360, parent.width - 20)
        modal: true
        focus: true
        title: "Replace this file?"
        Label {
            width: parent.width
            text: `${name.text} already exists here.`
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        footer: DialogButtonBox {
            Button {
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                text: "Replace"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
        onAccepted: chooser.chosen([chooser.target])
    }
}
