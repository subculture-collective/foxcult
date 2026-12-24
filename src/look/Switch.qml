import QtQuick
import QtQuick.Templates as T
import Foxcult

// Without a text beside it.
T.Switch {
    id: control
    implicitWidth: implicitIndicatorWidth + leftPadding + rightPadding
    implicitHeight: implicitIndicatorHeight + topPadding + bottomPadding
    padding: 6
    hoverEnabled: true
    indicator: Panel {
        x: control.leftPadding
        y: control.topPadding
        implicitWidth: Theme.px(34)
        implicitHeight: Theme.px(18)
        control: control
        filled: control.checked && control.enabled
        Rectangle {
            x: 3 + control.visualPosition * (parent.width - width - 6)
            y: 3
            width: height
            height: parent.height - 6
            radius: Math.min(Theme.radius, height / 4)
            color: parent.filled ? control.palette.highlightedText : control.palette.buttonText
            Behavior on x { enabled: !control.down; NumberAnimation { duration: 100 } }
        }
    }
}
