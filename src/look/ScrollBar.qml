import QtQuick
import QtQuick.Templates as T

T.ScrollBar {
    id: control
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    padding: 2
    minimumSize: orientation === Qt.Horizontal ? height / width : width / height
    visible: policy !== T.ScrollBar.AlwaysOff && size < 1
    hoverEnabled: true
    contentItem: Rectangle {
        implicitWidth: 5
        implicitHeight: 5
        radius: 2.5
        color: control.pressed || control.hovered ? control.palette.placeholderText : control.palette.mid
    }
}
