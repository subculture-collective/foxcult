import QtQuick
import QtQuick.Controls.impl
import QtQuick.Templates as T
import Foxcult

T.MenuItem {
    id: control
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: Theme.px(28)
    horizontalPadding: 8
    spacing: 8
    hoverEnabled: true
    contentItem: MnemonicLabel {
        leftPadding: control.checkable ? control.indicator.width + control.spacing : 0
        rightPadding: control.subMenu ? control.arrow.width + control.spacing : 0
        text: control.text
        textFormat: Text.PlainText
        font: control.font
        color: control.palette.windowText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    indicator: Panel {
        x: control.leftPadding
        y: (control.height - height) / 2
        width: Theme.px(14)
        height: width
        visible: control.checkable
        control: control
        filled: control.checked && control.enabled
        Icon {
            anchors { fill: parent; margins: 1 }
            visible: control.checked
            name: "check"
            color: control.enabled ? control.palette.highlightedText : control.palette.windowText
        }
    }
    arrow: Icon {
        x: control.width - width - control.rightPadding
        y: (control.height - height) / 2
        width: 12
        height: 12
        visible: control.subMenu
        name: "forward"
        color: control.palette.windowText
    }
    background: Rectangle {
        radius: Math.min(Theme.radius, 6)
        color: Theme.chosen
        visible: control.down || control.highlighted
    }
}
