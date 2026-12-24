import QtQuick
import QtQuick.Controls
import Foxcult

// The drop-down list or picker that a page has open, drawn at its field. It stays inside the page
// area of its tab, so a page cannot draw over Foxcult's own parts. The page keeps the keyboard, and
// key() takes the keys that are for the list.
Item {
    id: root
    required property var choice // GeckoView.choice
    required property Item page
    required property Item area // Where it may be: the page of its tab.
    required property real tab // The selected one.
    signal command(var command)

    property real dismissed: 0 // Gone here before the engine has said so.
    readonly property real number: choice.number ?? 0
    readonly property bool open: number > 0 && number !== dismissed && choice.tab === tab
    readonly property string kind: open ? choice.kind : ""
    readonly property bool list: kind === "select" || kind === "suggest"
    readonly property bool timed: kind === "time" || kind === "datetime-local"
    readonly property bool dated: kind === "date" || kind === "datetime-local"
    // Whether the last thing that the page got was a key. A picker that a key opened takes the
    // arrows, and one that a click opened leaves them to the field until Alt+Down.
    property bool keyed: false
    property bool entered: false
    visible: open
    // The palette's own field has the keys while it is typed in.
    onOpenChanged: if (!open && hex.activeFocus) page.forceActiveFocus()

    function close() {
        if (number === 0 || number === dismissed) return
        dismissed = number
        command({ command: "closeChoice", number })
    }
    function choose(details, done) {
        command(Object.assign({ command: "choose", number, version: choice.version, done }, details))
        if (done) dismissed = number
    }
    // It goes when its tab is left, and when something else takes the keyboard.
    readonly property bool stale: number > 0 && choice.tab !== tab
    readonly property bool away: open && !page.activeFocus && !hex.activeFocus
    onStaleChanged: if (stale) Qt.callLater(close)
    onAwayChanged: if (away) Qt.callLater(close)

    property real shown: 0
    // Later, when everything that follows from the new choice is up to date.
    onChoiceChanged: Qt.callLater(refresh)
    function refresh() {
        const fresh = number !== shown
        shown = number
        if (fresh) pointer = Qt.point(-1, -1)
        if (!open) return
        if (kind === "select") {
            // The same option stays marked when the page changes the list.
            const before = fresh ? "" : rows.model?.[rows.currentIndex]?.text
            rows.model = choice.items
            let at = before ? choice.items.findIndex(item => item.text === before) : -1
            if (at < 0) at = choice.items.findIndex(item => item.index === choice.selected)
            rows.currentIndex = at < 0 ? step(-1, 1) : at
            typed = ""
        } else if (kind === "suggest") {
            rows.model = choice.items
            rows.currentIndex = choice.selected
        } else if (fresh) {
            rows.model = []
            entered = keyed
            if (kind === "color") startColor()
            else startDate()
        }
        if (list) rows.positionViewAtIndex(rows.currentIndex, ListView.Contain)
    }

    // A click elsewhere closes it. It goes no further for a list or a palette, whose field would
    // only open it again. Turning the wheel elsewhere scrolls the page and closes it.
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: mouse => {
            mouse.accepted = root.kind === "select" || root.kind === "color"
            root.close()
        }
        onWheel: wheel => {
            wheel.accepted = false
            root.close()
        }
    }

    // The rows of a list.
    readonly property real row: Theme.px(28)
    FontMetrics { id: metrics }
    readonly property real widest: list ? choice.items.reduce((most, item) => Math.max(most,
        metrics.advanceWidth(item.text ?? "") + (item.inGroup ? 16 : 0)), 0) + 28 : 0

    function enabled(at) {
        const item = rows.model?.[at]
        return item?.kind === "option" && !item.disabled
    }
    // The next option that can be chosen, or this one if there is none that way.
    function step(from, by) {
        for (let at = from + by; at >= 0 && at < (rows.model?.length ?? 0); at += by)
            if (enabled(at)) return at
        return Math.max(0, from)
    }
    // Where the pointer was over a row. A list that opens under it marks nothing until it moves.
    property point pointer: Qt.point(-1, -1)
    function hover(at, position) {
        const moved = pointer.x >= 0 && pointer !== position
        pointer = position
        if (moved && kind === "select") rows.currentIndex = at
    }
    function mark(at) {
        rows.currentIndex = at
        rows.positionViewAtIndex(at, ListView.Contain)
    }
    // Several steps, as far as there are options.
    function jump(by) {
        let at = rows.currentIndex
        for (let left = Math.abs(by); left > 0; --left) at = step(at, Math.sign(by))
        mark(at)
    }
    function pick(at, keyboard) {
        if (!enabled(at)) return
        const item = rows.model[at]
        if (kind === "suggest") choose({ index: at, text: item.text }, true)
        else choose({ index: item.index, keyboard }, true)
    }

    // Typing finds an option by the start of its text. The same letter again goes to the next one.
    property string typed: ""
    Timer { id: typing; interval: 1000; onTriggered: root.typed = "" }
    function find(letter) {
        typed += letter.toLowerCase()
        typing.restart()
        const same = typed === typed[0].repeat(typed.length)
        const start = rows.currentIndex + (same ? 1 : 0)
        const text = same ? typed[0] : typed
        const count = rows.model.length
        for (let i = 0; i < count; ++i) {
            const at = (start + i) % count
            if (enabled(at) && rows.model[at].text.trim().toLowerCase().startsWith(text))
                return mark(at)
        }
    }

    // Returns whether the key was for the list, so that the page does not get it.
    property var held: []
    function key(event) {
        keyed = true
        if (!open || [Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta].includes(event.key))
            return false
        const taken = take(event)
        if (taken) held.push(event.key)
        return taken
    }
    // The release of a key that the list took is not the page's either.
    function release(event) {
        const at = held.indexOf(event.key)
        if (at < 0) return false
        held.splice(at, 1)
        return true
    }
    function take(event) {
        const ctrl = event.modifiers & (Qt.ControlModifier | Qt.MetaModifier)
        const alt = event.modifiers & Qt.AltModifier
        const enter = event.key === Qt.Key_Return || event.key === Qt.Key_Enter
        if (kind === "suggest") return false // Gecko handles these, in the field.
        if (event.key === Qt.Key_Escape) { close(); return true }
        if (ctrl) return false
        if (kind === "select") {
            if (event.key === Qt.Key_F4 || alt && (event.key === Qt.Key_Up || event.key === Qt.Key_Down))
                close()
            else if (alt) return false
            else if (event.key === Qt.Key_Up) mark(step(rows.currentIndex, -1))
            else if (event.key === Qt.Key_Down) mark(step(rows.currentIndex, 1))
            else if (event.key === Qt.Key_Home) mark(step(-1, 1))
            else if (event.key === Qt.Key_End) mark(step(rows.model.length, -1))
            else if (event.key === Qt.Key_PageUp) jump(1 - Math.floor(rows.height / row))
            else if (event.key === Qt.Key_PageDown) jump(Math.floor(rows.height / row) - 1)
            else if (enter || event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab
                     || event.key === Qt.Key_Space && !typed) {
                if (enabled(rows.currentIndex)) pick(rows.currentIndex, true)
                else close()
            } else if (event.text && event.text >= " ") find(event.text)
            return true
        }
        if (!entered) {
            if (alt && event.key === Qt.Key_Down) return entered = true
            close() // Typing goes on in the field.
            return false
        }
        if (alt) return false
        if (kind === "color" ? colorKey(event.key, enter) : dateKey(event.key, enter)) return true
        close()
        return false
    }

    // Date and time. Times are milliseconds, as Gecko gives min, max and step.
    readonly property real hourLength: 3600000
    readonly property real dayLength: 86400000
    property int year: 2000
    property int month: 0 // The one that shows, from 0.
    property var date // { year, month, day } with the month from 0.
    property int hour: 0
    property int minute: 0
    property int column: 0 // Where the arrows are: days, hours or minutes.

    function startDate() {
        const now = new Date()
        let value = choice.detail.value ?? ""
        if (typeof value === "string") {
            const day = value.match(/^(\d{4,})-(\d\d)-(\d\d)/)
            const time = value.match(/(?:^|T)(\d\d):(\d\d)/)
            value = {
                year: day ? Number(day[1]) : undefined, month: day ? Number(day[2]) : undefined,
                day: day ? Number(day[3]) : undefined,
                hour: time ? Number(time[1]) : undefined,
                minute: time ? Number(time[2]) : undefined
            }
        }
        date = { year: value.year ?? now.getFullYear(), month: (value.month ?? now.getMonth() + 1) - 1,
                 day: value.day ?? now.getDate() }
        year = date.year
        month = date.month
        hour = value.hour ?? now.getHours()
        minute = value.minute ?? now.getMinutes()
        column = kind === "time" ? 1 : 0
        Qt.callLater(showTime)
    }
    // The first value from one time to another that min, max and step allow, or null.
    function allowed(from, to) {
        const { min, max, step, stepBase } = choice.detail ?? {}
        const low = min ?? -Infinity
        const high = max ?? Infinity
        // A time field's range can go past midnight.
        const parts = kind === "time" && low > high
            ? [[Math.max(from, low), to], [from, Math.min(to, high)]]
            : [[Math.max(from, low), Math.min(to, high)]]
        for (const [start, end] of parts) {
            const at = step > 0
                ? (stepBase ?? 0) + Math.ceil((start - (stepBase ?? 0)) / step) * step : start
            if (at <= end) return at
        }
        return null
    }
    function midnight(day) { return kind === "time" ? 0 : Date.UTC(day.year, day.month, day.day) }
    function dayAllowed(day) {
        const at = midnight(day)
        return allowed(at, kind === "date" ? at : at + dayLength - 1) !== null
    }
    function minuteAt(h, m) {
        const at = midnight(date) + h * hourLength + m * 60000
        return allowed(at, at + 59999)
    }
    readonly property var hours: timed && date ? Array.from({ length: 24 }, (_, h) => h).filter(h => {
        const at = midnight(date) + h * hourLength
        return allowed(at, at + hourLength - 1) !== null
    }) : []
    readonly property var minutes: timed && date
        ? Array.from({ length: 60 }, (_, m) => m).filter(m => minuteAt(hour, m) !== null) : []

    // Puts what is marked into the field.
    function enter(done) {
        const value = {}
        if (dated) Object.assign(value, { year: date.year, month: date.month + 1, day: date.day })
        if (timed) {
            let at = minuteAt(hour, minute)
            if (at === null) {
                minute = minutes[0] ?? 0
                at = minuteAt(hour, minute)
            }
            if (at === null) return
            const time = ((at % dayLength) + dayLength) % dayLength
            Object.assign(value, { hour, minute, second: Math.floor(time / 1000) % 60,
                                   millisecond: time % 1000 })
        }
        choose({ value }, done)
    }
    function chooseDay(day) {
        if (!dayAllowed(day)) return
        date = day
        if (timed && !hours.includes(hour)) hour = hours[0] ?? 0
        enter(kind === "date")
        Qt.callLater(showTime)
    }
    function moveDay(days) {
        const to = new Date(Date.UTC(date.year, date.month, date.day + days))
        date = { year: to.getUTCFullYear(), month: to.getUTCMonth(), day: to.getUTCDate() }
        year = date.year
        month = date.month
    }
    function turn(months) {
        const to = new Date(Date.UTC(year, month + months, 1))
        year = to.getUTCFullYear()
        month = to.getUTCMonth()
    }
    function showTime() {
        hourList.positionViewAtIndex(hours.indexOf(hour), ListView.Center)
        minuteList.positionViewAtIndex(minutes.indexOf(minute), ListView.Center)
    }
    function next(values, now, by) {
        const at = values.indexOf(now)
        return at < 0 ? values[0] ?? 0 : values[Math.max(0, Math.min(values.length - 1, at + by))]
    }
    function dateKey(key, enterKey) {
        const day = column === 0
        if (day && key === Qt.Key_Left) moveDay(-1)
        else if (day && key === Qt.Key_Right) moveDay(1)
        else if (day && key === Qt.Key_Up) moveDay(-7)
        else if (day && key === Qt.Key_Down) moveDay(7)
        else if (day && key === Qt.Key_Home) moveDay(1 - date.day)
        else if (day && key === Qt.Key_End)
            moveDay(new Date(Date.UTC(date.year, date.month + 1, 0)).getUTCDate() - date.day)
        else if (day && (key === Qt.Key_PageUp || key === Qt.Key_PageDown)) {
            const by = key === Qt.Key_PageUp ? -1 : 1
            const last = new Date(Date.UTC(date.year, date.month + by + 1, 0)).getUTCDate()
            moveDay(Date.UTC(date.year, date.month + by, Math.min(date.day, last))
                    / dayLength - Date.UTC(date.year, date.month, date.day) / dayLength)
        } else if (!day && (key === Qt.Key_Left || key === Qt.Key_Right)) {
            column = Math.max(dated ? 0 : 1, Math.min(2, column + (key === Qt.Key_Left ? -1 : 1)))
        } else if (!day && (key === Qt.Key_Up || key === Qt.Key_Down)) {
            const by = key === Qt.Key_Up ? -1 : 1
            if (column === 1) hour = next(hours, hour, by)
            else minute = next(minutes, minute, by)
            showTime()
        } else if (enterKey || key === Qt.Key_Space) {
            // Day, hour and minute one after the other.
            if (day) {
                if (!dayAllowed(date)) return true
                if (!timed) enter(true)
                else {
                    if (!hours.includes(hour)) hour = hours[0] ?? 0
                    column = 1
                    showTime()
                }
            } else if (column === 1) column = 2
            else enter(true)
        } else return false
        return true
    }

    // Color.
    readonly property var swatches: [
        ...[0, 0.14, 0.29, 0.43, 0.57, 0.71, 0.86, 1].map(light => Qt.hsla(0, 0, light, 1)),
        ...[0.8, 0.65, 0.5, 0.35, 0.2].reduce((all, light) => all.concat(
            [0, 30, 55, 120, 180, 220, 270, 320].map(hue => Qt.hsla(hue / 360, 0.85, light, 1))), [])
    ]
    property int swatch: -1
    property color current: "black"
    function startColor() {
        const { component1, component2, component3 } = choice.detail.value
        current = Qt.rgba(component1, component2, component3, 1)
        swatch = swatches.findIndex(color => color.toString() === current.toString())
        hex.text = current.toString()
    }
    function chooseColor(color) {
        const alpha = choice.detail.value.alpha ?? 1
        choose({ value: { rgb: [color.r, color.g, color.b, alpha] } }, true)
    }
    function colorKey(key, enterKey) {
        const by = key === Qt.Key_Left ? -1 : key === Qt.Key_Right ? 1
            : key === Qt.Key_Up ? -8 : key === Qt.Key_Down ? 8 : 0
        if (by) swatch = swatch < 0 ? 0 : Math.max(0, Math.min(swatches.length - 1, swatch + by))
        else if (enterKey || key === Qt.Key_Space) {
            if (swatch < 0) close()
            else chooseColor(swatches[swatch])
        } else if (key === Qt.Key_Tab) hex.forceActiveFocus()
        else return false
        return true
    }

    // Below its field, or above it if there is more room there.
    Rectangle {
        id: box
        readonly property real start: root.area.x
        readonly property real ceiling: root.area.y
        readonly property real fieldTop: root.page.y + (root.choice.y ?? 0)
        readonly property real fieldBottom: fieldTop + (root.choice.height ?? 0)
        readonly property real wanted: (root.list ? rows.contentHeight : picker.height) + 2
        readonly property real below: ceiling + root.area.height - Math.max(ceiling, fieldBottom)
        readonly property real above: Math.min(ceiling + root.area.height, fieldTop) - ceiling
        readonly property bool up: wanted > below && above > below
        width: Math.min(root.area.width, root.list
            ? Math.max(root.choice.width ?? 0, root.widest)
            : picker.width + 2)
        height: Math.max(0, Math.min(wanted, up ? above : below))
        x: {
            const field = root.page.x + (root.choice.x ?? 0)
            // A right-to-left field's list lines up with its right edge.
            const at = root.choice.direction === "rtl" ? field + (root.choice.width ?? 0) - width : field
            return Math.round(Math.max(start, Math.min(start + root.area.width - width, at)))
        }
        y: Math.round(up ? Math.min(ceiling + root.area.height, fieldTop) - height
                         : Math.max(ceiling, fieldBottom))
        color: palette.window
        border.color: palette.mid
        radius: Math.min(Theme.radius, 4)
        clip: true
        MouseArea { // Keeps the pointer and the wheel off the page.
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
            onWheel: wheel => wheel.accepted = true
        }

        ListView {
            id: rows
            anchors { fill: parent; margins: 1 }
            visible: root.list
            boundsBehavior: Flickable.StopAtBounds
            highlightMoveDuration: 0
            reuseItems: true
            ScrollBar.vertical: ScrollBar {}
            delegate: Rectangle {
                id: entry
                required property var modelData
                required property int index
                readonly property bool marked: ListView.isCurrentItem && root.enabled(index)
                width: ListView.view.width
                height: modelData.kind === "line" ? 9 : root.row
                color: marked ? Theme.chosen : "transparent"
                Rectangle {
                    visible: entry.modelData.kind === "line"
                    anchors.centerIn: parent
                    width: parent.width - 12
                    height: 1
                    color: box.border.color
                }
                // The option that the field holds.
                Rectangle {
                    visible: root.kind === "select" && entry.modelData.index === root.choice.selected
                             && entry.modelData.kind === "option"
                    width: 4
                    height: parent.height
                    color: palette.highlight
                }
                Text {
                    anchors { fill: parent; leftMargin: entry.modelData.inGroup ? 26 : 10; rightMargin: 8 }
                    verticalAlignment: Text.AlignVCenter
                    text: entry.modelData.text ?? ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.bold: entry.modelData.kind === "group"
                    color: palette.text
                    opacity: entry.modelData.disabled ? 0.45 : 1
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: root.enabled(entry.index)
                    hoverEnabled: true
                    onPositionChanged: mouse =>
                        root.hover(entry.index, mapToItem(root, mouse.x, mouse.y))
                    onClicked: root.pick(entry.index, false)
                }
            }
        }

        Flickable {
            anchors { fill: parent; margins: 1 }
            visible: !root.list
            contentWidth: picker.width
            contentHeight: picker.height
            boundsBehavior: Flickable.StopAtBounds
            // Calendar and times side by side, or one below the other where the page is narrow.
            Flow {
                id: picker
                width: Math.min(root.area.width - 2,
                                root.kind === "datetime-local" ? 336 : root.kind === "date" ? 224
                                : root.kind === "time" ? 112 : 208)

                Column {
                    visible: root.dated
                    width: 224
                    Row {
                        width: parent.width
                        Button {
                            width: 32
                            flat: true
                            horizontalPadding: 0
                            text: "‹"
                            focusPolicy: Qt.NoFocus
                            Accessible.name: "Previous month"
                            onClicked: root.turn(-1)
                        }
                        Label {
                            width: parent.width - 64
                            height: 32
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            text: Qt.locale().standaloneMonthName(root.month) + " " + root.year
                            font.bold: true
                        }
                        Button {
                            width: 32
                            flat: true
                            horizontalPadding: 0
                            text: "›"
                            focusPolicy: Qt.NoFocus
                            Accessible.name: "Next month"
                            onClicked: root.turn(1)
                        }
                    }
                    DayOfWeekRow { width: parent.width }
                    MonthGrid {
                        id: days
                        width: parent.width
                        height: 168
                        spacing: 0
                        year: root.year
                        month: root.month
                        delegate: Rectangle {
                            id: cell
                            required property var model
                            readonly property var day: ({ year: model.year, month: model.month, day: model.day })
                            readonly property bool can: root.dated && root.dayAllowed(day)
                            readonly property bool marked: root.date !== undefined
                                && model.day === root.date.day && model.month === root.date.month
                                && model.year === root.date.year
                            color: marked ? palette.highlight : "transparent"
                            border.width: marked && root.entered && root.column === 0 ? 2 : 0
                            border.color: palette.text
                            Text {
                                anchors.centerIn: parent
                                text: cell.model.day
                                color: cell.marked ? palette.highlightedText : palette.text
                                opacity: !cell.can ? 0.3 : cell.model.month === days.month ? 1 : 0.6
                                font.bold: cell.model.today
                            }
                            MouseArea {
                                anchors.fill: parent
                                onClicked: root.chooseDay(cell.day)
                            }
                        }
                    }
                }

                Row {
                    visible: root.timed
                    component Times: ListView {
                        id: times
                        property int marked
                        property bool keys
                        signal picked(int value)
                        width: 56
                        height: 7 * 24
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        delegate: Rectangle {
                            id: time
                            required property int modelData
                            readonly property bool marked: modelData === times.marked
                            width: times.width
                            height: 24
                            color: marked ? palette.highlight : "transparent"
                            border.width: marked && times.keys ? 2 : 0
                            border.color: palette.text
                            Text {
                                anchors.centerIn: parent
                                text: String(time.modelData).padStart(2, "0")
                                color: time.marked ? palette.highlightedText : palette.text
                            }
                            MouseArea {
                                anchors.fill: parent
                                onClicked: times.picked(time.modelData)
                            }
                        }
                    }
                    Times {
                        id: hourList
                        model: root.hours
                        marked: root.hour
                        keys: root.entered && root.column === 1
                        onPicked: value => {
                            root.hour = value
                            root.enter(false)
                        }
                    }
                    Times {
                        id: minuteList
                        model: root.minutes
                        marked: root.minute
                        keys: root.entered && root.column === 2
                        onPicked: value => {
                            root.minute = value
                            root.enter(true)
                        }
                    }
                }

                Column {
                    visible: root.kind === "color"
                    width: 208
                    padding: 8
                    spacing: 8
                    Grid {
                        columns: 8
                        Repeater {
                            model: root.swatches
                            Rectangle {
                                required property color modelData
                                required property int index
                                width: 24
                                height: 24
                                color: modelData
                                border.width: index === root.swatch ? 3 : 1
                                border.color: index === root.swatch ? palette.highlight : palette.base
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: root.chooseColor(parent.color)
                                }
                            }
                        }
                    }
                    Row {
                        spacing: 8
                        Rectangle {
                            width: 32
                            height: hex.height
                            color: root.current
                            border.color: box.border.color
                        }
                        TextField {
                            id: hex
                            width: 152
                            maximumLength: 7
                            Accessible.name: "Color as #rrggbb"
                            onAccepted: {
                                const found = text.trim().match(/^#?([0-9a-f]{6})$/i)
                                if (found) root.chooseColor(Qt.color("#" + found[1]))
                            }
                            Keys.onEscapePressed: root.close()
                        }
                    }
                }
            }
        }
    }
}
