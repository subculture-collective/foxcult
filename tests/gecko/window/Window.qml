import QtQuick
import GeckoTest

Window {
    width: 800
    height: 520
    visible: true
    color: "#191e26"
    title: view.title

    Text {
        x: 16
        height: 40
        verticalAlignment: Text.AlignVCenter
        color: "#f2f4ff"
        text: (view.canGoBack ? "\u2190   " : "") + view.title
    }
    GeckoView {
        id: view
        anchors.fill: parent
        anchors.topMargin: 40
    }
    // Qt Quick draws this above the page.
    Rectangle {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: 40
        height: 40
        color: "#ff00ff"
    }
    Shortcut {
        sequence: "Alt+Left"
        onActivated: view.back()
    }
}
