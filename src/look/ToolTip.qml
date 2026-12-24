import QtQuick
import QtQuick.Templates as T
import Foxcult

T.ToolTip {
    id: control
    x: parent ? (parent.width - implicitWidth) / 2 : 0
    y: parent ? parent.height + 4 : 0
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    margins: 6
    padding: 6
    horizontalPadding: 8
    closePolicy: T.Popup.CloseOnEscape | T.Popup.CloseOnPressOutsideParent
                 | T.Popup.CloseOnReleaseOutsideParent
    contentItem: Text {
        text: control.text
        textFormat: Text.PlainText
        font: control.font
        color: control.palette.toolTipText
        wrapMode: Text.Wrap
    }
    background: Rectangle {
        radius: Math.min(Theme.radius, 6)
        color: control.palette.toolTipBase
        border.color: control.palette.mid
    }
}
