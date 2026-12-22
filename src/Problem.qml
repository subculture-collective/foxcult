import QtQuick
import QtQuick.Controls

Window {
    id: window
    required property string problem
    required property string recovery
    title: "Foxcult could not start"
    width: 640
    height: 320
    visible: true
    color: palette.window

    Column {
        anchors { fill: parent; margins: 24 }
        spacing: 16
        Text {
            width: parent.width
            text: window.problem
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            color: palette.windowText
            font.pixelSize: 18
        }
        TextEdit {
            width: parent.width
            text: window.recovery
            textFormat: TextEdit.PlainText
            wrapMode: TextEdit.Wrap
            readOnly: true
            selectByMouse: true
            color: palette.windowText
        }
        Button {
            text: "Close"
            focus: true
            onClicked: window.close()
            Keys.onReturnPressed: window.close()
            Keys.onEscapePressed: window.close()
        }
    }
}
