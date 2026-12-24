import QtQuick
import QtQuick.Controls.impl
import QtQuick.Templates as T
import Foxcult

T.CheckBox {
    id: control
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: Math.max(implicitContentHeight, implicitIndicatorHeight) + topPadding + bottomPadding
    verticalPadding: 6
    spacing: 8
    hoverEnabled: true
    indicator: Panel {
        x: control.leftPadding
        y: (control.height - height) / 2
        implicitWidth: Theme.px(16)
        implicitHeight: Theme.px(16)
        control: control
        filled: control.checked && control.enabled
        Icon {
            anchors { fill: parent; margins: 2 }
            visible: control.checked
            name: "check"
            color: control.enabled ? control.palette.highlightedText : control.palette.buttonText
        }
    }
    contentItem: MnemonicLabel {
        leftPadding: control.indicator.width + control.spacing
        text: control.text
        textFormat: Text.PlainText
        font: control.font
        color: control.palette.windowText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
}
