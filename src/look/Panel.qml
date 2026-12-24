import QtQuick
import QtQuick.Templates as T
import Foxcult

// What a button, a field or a box to tick is drawn on.
Rectangle {
    required property T.Control control
    property bool filled: false // With the accent colour.
    property bool pressed: false
    property bool bordered: true
    radius: Math.min(Theme.radius, height / 4)
    color: filled ? pressed ? Qt.tint(control.palette.highlight, Qt.alpha(control.palette.window, 0.25))
                            : control.palette.highlight
        : pressed ? control.palette.mid
        : control.hovered && control.enabled ? control.palette.alternateBase
        : bordered ? control.palette.button : "transparent"
    border.width: bordered || control.visualFocus ? 1 : 0
    border.color: control.visualFocus ? filled ? control.palette.windowText : control.palette.highlight
        : filled ? "transparent" : control.enabled ? control.palette.mid : control.palette.alternateBase
}
