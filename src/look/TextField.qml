import QtQuick
import QtQuick.Controls.impl
import QtQuick.Templates as T
import Foxcult

T.TextField {
    id: control
    implicitWidth: Math.max(contentWidth, placeholder.implicitWidth) + leftPadding + rightPadding
    implicitHeight: Math.max(implicitBackgroundHeight, contentHeight + topPadding + bottomPadding)
    padding: 4
    leftPadding: 8
    rightPadding: 8
    color: palette.text
    selectionColor: palette.highlight
    selectedTextColor: palette.highlightedText
    placeholderTextColor: palette.placeholderText
    verticalAlignment: TextInput.AlignVCenter
    T.ContextMenu.menu: Menu {
        palette: control.palette
        UndoAction { editor: control }
        RedoAction { editor: control }
        MenuSeparator {}
        CutAction { editor: control }
        CopyAction { editor: control }
        PasteAction { editor: control }
        DeleteAction { editor: control }
        MenuSeparator {}
        SelectAllAction { editor: control }
    }
    PlaceholderText {
        id: placeholder
        x: control.leftPadding
        y: control.topPadding
        width: control.width - control.leftPadding - control.rightPadding
        height: control.height - control.topPadding - control.bottomPadding
        text: control.placeholderText
        font: control.font
        color: control.placeholderTextColor
        verticalAlignment: control.verticalAlignment
        visible: !control.length && !control.preeditText
        elide: Text.ElideRight
    }
    background: Rectangle {
        implicitHeight: Theme.px(28)
        radius: Math.min(Theme.radius, height / 4)
        color: control.palette.base
        border.color: control.activeFocus ? control.palette.highlight : control.palette.mid
    }
}
