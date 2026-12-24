import QtQuick
import QtQuick.Templates as T
import QtQuick.Window
import Foxcult

T.ComboBox {
    id: control
    implicitWidth: Math.max(implicitBackgroundWidth, implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: Math.max(implicitBackgroundHeight, implicitContentHeight + topPadding + bottomPadding)
    padding: 4
    leftPadding: 10
    rightPadding: 30
    hoverEnabled: true
    delegate: ItemDelegate {
        required property var model
        required property int index
        width: ListView.view.width
        text: model[control.textRole]
        highlighted: control.highlightedIndex === index
        font.bold: control.currentIndex === index
    }
    indicator: Icon {
        x: control.width - width - 8
        y: (control.height - height) / 2
        name: "down"
        color: control.palette.buttonText
    }
    contentItem: Text { // It has names in it, in which & is no sign for a key.
        text: control.displayText
        textFormat: Text.PlainText
        font: control.font
        color: control.palette.buttonText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    background: Panel {
        implicitWidth: 120
        implicitHeight: Theme.px(28)
        control: control
        pressed: control.down
    }
    popup: T.Popup {
        y: control.height - 1
        width: control.width
        height: Math.min(contentItem.implicitHeight + 2,
                         control.Window.height - topMargin - bottomMargin)
        topMargin: 6
        bottomMargin: 6
        padding: 1
        palette: control.palette
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.delegateModel
            currentIndex: control.highlightedIndex
            highlightMoveDuration: 0
            T.ScrollBar.vertical: ScrollBar {}
        }
        background: Rectangle {
            radius: Theme.radius
            color: control.popup.palette.window
            border.color: control.popup.palette.mid
        }
    }
}
