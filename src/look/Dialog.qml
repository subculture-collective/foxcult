import QtQuick
import QtQuick.Controls.impl
import QtQuick.Templates as T
import Foxcult

T.Dialog {
    id: control
    implicitWidth: Math.max(implicitContentWidth + leftPadding + rightPadding,
                            implicitHeaderWidth, implicitFooterWidth)
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
                    + implicitHeaderHeight + implicitFooterHeight
    horizontalPadding: 16
    verticalPadding: 12
    background: Rectangle {
        radius: Theme.radius
        color: control.palette.window
        border.color: control.palette.mid
    }
    header: Text {
        leftPadding: 16
        rightPadding: 16
        topPadding: 14
        text: control.title
        textFormat: Text.PlainText
        visible: control.title
        font.bold: true
        color: control.palette.windowText
        elide: Text.ElideRight
    }
    footer: DialogButtonBox { visible: count > 0 }
    T.Overlay.modal: Rectangle { color: Qt.alpha(control.palette.window, 0.5) }
    T.Overlay.modeless: Item {}
}
