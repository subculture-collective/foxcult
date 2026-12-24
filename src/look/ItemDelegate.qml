import QtQuick
import QtQuick.Controls.impl
import QtQuick.Templates as T
import Foxcult

T.ItemDelegate {
    id: control
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    padding: 6
    horizontalPadding: 10
    hoverEnabled: true
    contentItem: MnemonicLabel {
        text: control.text
        textFormat: Text.PlainText
        font: control.font
        color: control.palette.text
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle {
        color: control.highlighted ? Theme.chosen
            : control.hovered ? control.palette.alternateBase : "transparent"
    }
}
