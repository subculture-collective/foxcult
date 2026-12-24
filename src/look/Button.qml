import QtQuick
import QtQuick.Controls.impl
import QtQuick.Templates as T
import Foxcult

T.Button {
    id: control
    implicitWidth: Math.max(implicitBackgroundWidth, implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight, implicitContentHeight + topPadding + bottomPadding)
    padding: 4
    horizontalPadding: 10
    hoverEnabled: true
    contentItem: MnemonicLabel {
        text: control.text
        textFormat: Text.PlainText
        font: control.font
        color: panel.filled ? control.palette.highlightedText : control.palette.buttonText
        elide: Text.ElideRight
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    background: Panel {
        id: panel
        implicitWidth: 80
        implicitHeight: Theme.px(28)
        control: control
        filled: control.highlighted && !control.flat && control.enabled
        pressed: control.down || control.checked
        bordered: !control.flat
    }
}
