import QtQuick
import QtQuick.Templates as T

T.DialogButtonBox {
    id: control
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    spacing: 8
    horizontalPadding: 16
    bottomPadding: 14
    alignment: Qt.AlignRight
    delegate: Button {}
    contentItem: ListView {
        id: list
        // Qt places the buttons only when the box changes, not when a text of theirs gets longer.
        transform: Translate { x: control.width - control.rightPadding - list.contentWidth - list.x }
        displayMarginEnd: control.width
        implicitWidth: contentWidth
        model: control.contentModel
        spacing: control.spacing
        orientation: ListView.Horizontal
        boundsBehavior: Flickable.StopAtBounds
        snapMode: ListView.SnapToItem
    }
}
