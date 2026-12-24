import QtQuick
import Foxcult

// The words that a page has shown over itself: why it did not send a form, beside the field, and the
// title text under the pointer. Both stay inside their page, so that they cannot draw over Foxcult's
// own parts, and neither takes a key or a click.
Item {
    id: root
    required property Item page
    required property Item first // The whole page area, or its left half.
    required property Item second
    required property real tab // The selected one.
    required property var split // The one that shows, if any.
    // Something of Foxcult's own is over the page, or has the keyboard.
    required property bool quiet

    property var field: null // The message and its field's place.
    property var title: null // The text and where the pointer rested.

    function area(of) { return split?.right === of ? second : first }
    function clear() {
        field = null
        title = null
    }
    function take(note) {
        const shows = !quiet && note.text && !page.questions.some(
            question => question.tab === note.tab && question.kind !== "file")
        if (note.type === "fieldMessage") field = shows && note.tab === tab ? note : null
        else title = shows && pointer.hovered
            && (note.tab === tab || split?.left === note.tab || split?.right === note.tab)
            ? Object.assign({ at: pointer.point.position }, note) : null
    }
    onQuietChanged: if (quiet) clear()
    onTabChanged: clear()
    onSplitChanged: clear()
    onWidthChanged: clear()
    onHeightChanged: clear()
    Connections {
        target: root.page
        function onPageNote(note) { root.take(note) }
        function onQuestionsChanged() { root.clear() }
    }
    HoverHandler {
        id: pointer
        parent: root.page
        onHoveredChanged: if (!hovered) root.title = null
    }

    // A click elsewhere than in the field takes its message, and turning the wheel takes both. The
    // page gets them all the same.
    MouseArea {
        anchors.fill: parent
        visible: root.field !== null || root.title !== null
        acceptedButtons: Qt.AllButtons
        onPressed: mouse => {
            mouse.accepted = false
            root.title = null
            const at = mapToItem(root.page, mouse.x, mouse.y)
            const field = root.field
            if (field && !(at.x >= field.x && at.x < field.x + field.width
                           && at.y >= field.y && at.y < field.y + field.height))
                root.field = null
        }
        onWheel: wheel => {
            wheel.accepted = false
            root.clear()
        }
    }

    component Note: Rectangle {
        id: note
        property string text
        property Item area
        function within(at, size, from, length) {
            return Math.round(Math.max(from, Math.min(from + length - size, at)))
        }
        width: words.width + 12
        height: words.height + 8
        color: root.palette.toolTipBase
        border.color: root.palette.mid
        radius: Math.min(Theme.radius, 4)
        FontMetrics { id: metrics; font: words.font }
        Text {
            id: words
            x: 6
            y: 4
            width: Math.min(implicitWidth, 388, note.area.width - 12)
            maximumLineCount: Math.max(1, Math.floor((note.area.height - 8) / metrics.height))
            wrapMode: Text.Wrap
            elide: Text.ElideRight
            text: note.text
            textFormat: Text.PlainText
            color: root.palette.toolTipText
        }
    }

    // Below its field, or above it if there is no room there.
    Note {
        visible: root.field !== null
        area: root.area(root.field?.tab)
        text: root.field?.text ?? ""
        readonly property real fieldTop: root.page.y + (root.field?.y ?? 0)
        readonly property real fieldBottom: fieldTop + (root.field?.height ?? 0)
        x: {
            const start = root.page.x + (root.field?.x ?? 0)
            // A right-to-left field's message lines up with its right edge.
            const at = root.field?.direction === "rtl" ? start + root.field.width - width : start
            return within(at, width, area.x, area.width)
        }
        y: within(fieldBottom + height > area.y + area.height && fieldTop - height >= area.y
                  ? fieldTop - height : fieldBottom, height, area.y, area.height)
    }

    // Under the pointer, or above it at the bottom.
    Note {
        visible: root.title !== null
        area: root.area(root.title?.tab)
        text: root.title?.text ?? ""
        readonly property point at: root.title?.at ?? Qt.point(0, 0)
        x: within(root.page.x + at.x, width, area.x, area.width)
        y: {
            const pointed = root.page.y + at.y
            const below = pointed + 20
            return within(below + height > area.y + area.height ? pointed - height - 4 : below,
                          height, area.y, area.height)
        }
    }
}
