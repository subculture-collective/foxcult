import QtQuick
import QtQuick.Shapes
import Foxcult

// A line drawing on a grid of 16 by 16.
Item {
    id: icon
    property string name
    property color color
    readonly property var paths: ({
        back: "M10 3 L5 8 L10 13",
        forward: "M6 3 L11 8 L6 13",
        down: "M3 6 L8 11 L13 6",
        reload: "M13 3 V6.5 H9.5 M13 6.5 A5.3 5.3 0 1 0 13.2 9",
        sidebar: "M2 3 H14 V13 H2 Z M10 3 V13",
        menu: "M2.5 4 H13.5 M2.5 8 H13.5 M2.5 12 H13.5",
        download: "M8 2 V10.5 M4.5 7 L8 10.5 L11.5 7 M2.5 13.5 H13.5",
        agents: "M2.5 5.5 H13 M10 2.5 L13 5.5 L10 8.5 M13.5 11 H3 M6 8 L3 11 L6 14",
        plus: "M8 3 V13 M3 8 H13",
        close: "M4.5 4.5 L11.5 11.5 M11.5 4.5 L4.5 11.5",
        check: "M3 8.5 L6.5 12 L13 4.5",
        sound: "M2.5 6 H5 L8.5 3 V13 L5 10 H2.5 Z M11 5.5 A3.5 3.5 0 0 1 11 10.5",
        muted: "M2.5 6 H5 L8.5 3 V13 L5 10 H2.5 Z M11 6 L14.5 10 M14.5 6 L11 10",
    })
    implicitWidth: Theme.px(16)
    implicitHeight: Theme.px(16)
    Shape {
        width: 16
        height: 16
        scale: icon.width / 16
        transformOrigin: Item.TopLeft
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: icon.color
            strokeWidth: 1.5
            fillColor: "transparent"
            PathSvg { path: icon.paths[icon.name] ?? "" }
        }
    }
}
