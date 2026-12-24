import QtQuick
import QtQuick.Templates as T

T.MenuSeparator {
    id: control
    implicitWidth: implicitContentWidth
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    verticalPadding: 4
    contentItem: Rectangle {
        implicitHeight: 1
        color: control.palette.mid
    }
}
