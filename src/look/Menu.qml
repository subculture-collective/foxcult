import QtQuick
import QtQuick.Templates as T
import Foxcult

T.Menu {
    id: control
    implicitWidth: Math.max(implicitBackgroundWidth, implicitContentWidth + leftPadding + rightPadding)
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    margins: 0
    padding: 5
    overlap: 2
    delegate: MenuItem {}
    contentItem: ListView {
        implicitHeight: contentHeight
        // As wide as its widest item.
        implicitWidth: {
            let width = 0
            for (let at = 0; at < control.count; ++at)
                width = Math.max(width, control.itemAt(at)?.implicitWidth ?? 0)
            return Math.min(width, 420)
        }
        model: control.contentModel
        interactive: contentHeight + control.topPadding + control.bottomPadding > control.height
        clip: true
        currentIndex: control.currentIndex
        T.ScrollBar.vertical: ScrollBar {}
    }
    background: Rectangle {
        implicitWidth: 200
        radius: Theme.radius
        color: control.palette.window
        border.color: control.palette.mid
    }
    T.Overlay.modal: Rectangle { color: Qt.alpha(control.palette.window, 0.5) }
    T.Overlay.modeless: Item {}
}
