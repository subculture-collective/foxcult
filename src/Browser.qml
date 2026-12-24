import QtCore
import QtQuick
import QtQuick.Controls
import Foxcult
import Foxcult.Look as Look

Window {
    id: host
    readonly property var selected: page.tabs.find(tab => tab.active)
    readonly property real tabId: selected?.id ?? 0
    readonly property string loaded: selected?.url ?? ""
    // For the address field: the page's address, or that of a new page that first wants a login.
    readonly property string place: page.dialogs.find(dialog => dialog.tab === tabId)?.address || loaded
    onPlaceChanged: if (!address.editing) address.reset()
    // Tabs outside every Space's container are Unassigned.
    readonly property var spaces: [...page.spaces, { name: "Unassigned", container: 0 }]
    readonly property var space: spaceOf(selected)
    // Gecko's container colours, from ContextualIdentityService.sys.mjs.
    readonly property var colors: ({ blue: "#37adff", cyan: "#00c79a", green: "#51cd00",
                                     yellow: "#ffcb00", orange: "#ff9f00", red: "#ff613d",
                                     pink: "#ff4bda", purple: "#af51f5", violet: "#764edd",
                                     gray: "#7c7c7d" })
    // The colours of Foxcult's own parts, which Theme makes from the desktop's theme. A new theme
    // changes them at once. Qt gives a new palette only to the dialogs and menus that are open, so
    // each of them takes the window's.
    QtObject {
        id: theme
        readonly property color window: host.palette.window
        readonly property color text: host.palette.windowText
        readonly property color accent: host.palette.highlight
        readonly property color faint: host.palette.placeholderText
        readonly property color line: host.palette.mid
        readonly property color bar: host.palette.alternateBase
        readonly property color selected: Theme.chosen
        readonly property color bad: Theme.bad
        readonly property color good: Theme.good
    }

    // Downloads that the user has answered, newest first.
    readonly property var downloaded: page.downloads.filter(d => d.state !== "asking").reverse()
    // The download whose place the user is choosing with Save as.
    property real saving: 0
    readonly property var savingDownload: page.downloads.find(
        download => download.id === saving && download.state === "asking")

    // The split that is showing. A narrow window shows only the selected tab.
    readonly property bool wide: page.width >= 480
    readonly property var splits: wide && !filled ? page.splits : []
    readonly property var split: splits.find(split => split.left === tabId || split.right === tabId)
    onSplitsChanged: page.commandAddOns({ command: "split", splits: splits.map(
        ({ left, right, ratio }) => ({ left, right, ratio, gap: divider.width / 2 })) })

    // Whether a page fills the window, which then fills the screen. Anything of Foxcult's own that
    // needs the user ends that.
    readonly property bool interrupted: address.activeFocus
        || asking || cover !== null || (selected?.crashed ?? false)
        || [chooser, findBar, leave, question, download, downloads, addOns, answers, linkPicker,
            shortcuts, siteRules, agentRequest, agentAccess, offer, removal, spaceEditor,
            essentialEditor, groupEditor, layoutEditor, layoutReport, commander]
            .some(item => item.visible)
    // Another program has a question, which leaves what the user was typing as it is.
    readonly property bool outsideAsks: linkPicker.visible || agentRequest.visible
    // The question bar is for any question but the one for files, which the chooser asks.
    readonly property bool asking: page.questions.some(
        question => question.tab === tabId && question.kind !== "file")
    // What covers the selected tab's page and has the keyboard instead of it: a dialog of the page, or
    // the warning about its connection.
    readonly property Item cover: (halves.count ? halves.itemAt(pane.second ? 1 : 0) : null)?.cover
                                  ?? null
    onCoverChanged: {
        if (commander.field === page) commander.field = null // It gets the keys instead of the page.
        if (!address.activeFocus && !findText.activeFocus) Qt.callLater(focusPage)
    }
    readonly property bool filled: page.fullscreen.tab === tabId && !interrupted
    readonly property bool refused: interrupted && page.fullscreen.tab !== undefined
    onRefusedChanged: if (refused) Qt.callLater(page.leaveFullscreen)
    property int before: Window.Windowed
    onFilledChanged: {
        if (filled) {
            before = visibility
            visibility = Window.FullScreen
        } else if (visibility === Window.FullScreen) {
            visibility = before
        }
    }
    // The desktop can end it too. It takes a moment to begin, and may not do it at all.
    readonly property bool covers: visibility === Window.FullScreen
        && width >= Screen.width - 1 && height >= Screen.height - 1
    onCoversChanged: if (!covers) Qt.callLater(page.leaveFullscreen)

    title: selected?.title ? selected.title + " — Foxcult" : "Foxcult"
    width: 1100
    height: 760
    visible: true
    color: theme.window

    function spaceOf(tab) {
        return spaces.find(space => space.container === tab?.container) ?? spaces[spaces.length - 1]
    }
    // Whether a dialog or menu has the focus. Tooltips, which are on the overlay too, do not.
    function covered() {
        return Array.from(host.contentItem.Overlay.overlay.children).some(item => item.focus)
    }
    // Not from under a dialog, which Qt gives the focus back when one above it closes.
    function focusPage() {
        if (!covered()) (chooser.visible ? chooser : cover ?? page).forceActiveFocus()
    }
    // A name for a menu or button, where Qt takes & for a key's mark and <b> for bold text.
    function plain(name) { return name.replace(/&/g, "&&").replace(/</g, "<\u2060") }
    function bytes(count) { return Qt.locale().formattedDataSize(count) }
    // A new tab has no address at first. The address field takes the focus straight away only in
    // one that the user asked for. The first one at launch and the one after the only tab closed
    // count as asked for. In a tab that a page opened, such as a sign-in, the page gets the keys.
    property bool opening: true
    // What the user presses in a half is for that half's tab, so it is selected first.
    property var pressed
    function use(tab, action) {
        if (tab === tabId) return action?.()
        pressed = { tab, action }
        page.selectTab(tab)
    }
    function openSpace(container) {
        const tab = page.lastUsed(container)
        if (tab) page.selectTab(tab)
        else openTab(container)
    }
    // Returns whether it opens now, without a question first.
    function openEssential(site) {
        const own = site.container < 0 ? undefined
            : spaces.find(space => space.container === site.container)
        focusPage()
        offer.waiting = ""
        // Its Space is gone from the list, so the user has to choose another one.
        if (site.container >= 0 && !own) essentialEditor.edit(site, 0)
        else if (page.openEssential(site.id, space.container)) return true
        else offer.show(site.id, own ?? space)
        return false
    }
    // Goes to another tab. A new blank one makes way. Not in the tile that was clicked, because it
    // can be gone by then.
    function leaveBlank(open) {
        const { id, url, opened, pinned, essential, canGoBack, canGoForward } = selected
        if (open() && url === "about:blank" && !opened && !pinned && !essential
                && !canGoBack && !canGoForward)
            page.closeTab(id)
    }
    function openTab(container) {
        // A Space whose container disappeared gets no new tabs.
        if (spaces.find(space => space.container === container)?.missing) return
        opening = true
        page.newTab(container)
    }
    function focusNewTab() {
        if (!tabId) return
        if (!outsideAsks && (opening && loaded === ""
                             || loaded === "about:blank" && !selected.opened))
            address.forceActiveFocus()
        opening = false
    }
    function zoom(step) { page.commandAddOns({ command: "zoom", tab: tabId, step }) }
    onTabIdChanged: {
        menu.close()
        offer.waiting = ""
        commander.field = null // It was about the tab before.
        if (address.activeFocus || findText.activeFocus) focusPage()
        findBar.close()
        address.reset()
        if (!tabId) opening = true
        // Let both the tab ID and URL settle before moving focus.
        Qt.callLater(focusNewTab)
        if (pressed?.tab === tabId) pressed.action?.()
        pressed = undefined
    }
    // The page's menu goes when its tab moves on.
    readonly property bool loading: selected?.loading ?? false
    onLoadingChanged: if (loading) {
        menu.close()
        notes.clear()
    }
    onLoadedChanged: {
        menu.close()
        notes.clear()
        if (!address.editing) address.reset()
        Qt.callLater(focusNewTab)
    }

    // What the keyboard can do. The user can change the keys, see Shortcuts.qml. Holding a key down
    // repeats the action, unless it must happen only once. "not" says why it cannot be done now,
    // which the palette shows. Pages get the key then only if it "passes".
    readonly property var actions: [
        { id: "newTab", name: "New tab", keys: ["Ctrl+T"], once: true,
          not: () => space.missing ? missing : "",
          run: () => openTab(space.container) },
        { id: "closeTab", name: "Close tab", keys: ["Ctrl+W"], once: true,
          run: () => page.closeTab(tabId) },
        { id: "reopenTab", name: "Reopen closed tab", keys: ["Ctrl+Shift+T"], once: true,
          not: () => space.missing ? missing
              : page.hasClosed(space.container) ? "" : "No closed tab here",
          run: () => page.reopenTab(space.container) },
        { id: "nextTab", name: "Next tab", keys: ["Ctrl+Tab"], not: () => list.alone(),
          run: () => list.step(1) },
        { id: "previousTab", name: "Previous tab", keys: ["Ctrl+Shift+Tab"], not: () => list.alone(),
          run: () => list.step(-1) },
        { id: "moveUp", name: "Move tab up", keys: ["Ctrl+Shift+PgUp"],
          not: () => list.canStep(-1) ? "" : "Cannot go higher",
          run: () => list.moveSelected(-1) },
        { id: "moveDown", name: "Move tab down", keys: ["Ctrl+Shift+PgDown"],
          not: () => list.canStep(1) ? "" : "Cannot go lower",
          run: () => list.moveSelected(1) },
        { id: "otherHalf", name: "Other half of a split view", keys: ["F6"], once: true,
          passes: true, not: () => split ? "" : "No split view",
          run: () => page.selectTab(split.left === tabId ? split.right : split.left) },
        { id: "sidebar", name: "Hide or show the tabs", keys: ["F9"], once: true,
          run: () => page.sidebar = !page.sidebar },
        { id: "address", name: "Enter an address", keys: ["Ctrl+L"],
          run: () => { address.forceActiveFocus(); address.selectAll() } },
        { id: "back", name: "Back", keys: ["Alt+Left"],
          not: () => selected?.canGoBack ? "" : "No page to go back to",
          run: () => page.back(tabId) },
        { id: "forward", name: "Forward", keys: ["Alt+Right"],
          not: () => selected?.canGoForward ? "" : "No page to go forward to",
          run: () => page.forward(tabId) },
        { id: "reload", name: "Reload", keys: ["Ctrl+R", "F5"], run: () => page.reload(tabId) },
        { id: "find", name: "Find in page", keys: ["Ctrl+F"], run: () => findBar.open() },
        { id: "findNext", name: "Next match", keys: ["F3", "Ctrl+G"], run: () => findBar.next(false) },
        { id: "findPrevious", name: "Previous match", keys: ["Shift+F3", "Ctrl+Shift+G"],
          run: () => findBar.next(true) },
        { id: "zoomIn", name: "Zoom in", keys: ["Ctrl++", "Ctrl+="], run: () => zoom(1) },
        { id: "zoomOut", name: "Zoom out", keys: ["Ctrl+-"], run: () => zoom(-1) },
        { id: "zoomReset", name: "Reset zoom", keys: ["Ctrl+0"], run: () => zoom(0) },
        { id: "downloads", name: "Downloads", keys: ["Ctrl+Shift+Y"], run: () => downloads.open() },
        { id: "addOns", name: "Add-ons", keys: ["Ctrl+Shift+A"], run: () => addOns.open() },
        { id: "findTab", name: "Find a tab", keys: ["Ctrl+Shift+F"], run: () => findTab() },
        { id: "commands", name: "Commands", keys: ["Ctrl+Shift+P"], run: () => findCommand() },
    ]
    readonly property string missing: "Its container is missing"
    function findCommand() { commander.find("Type a command", commands) }
    // The tabs of all Spaces, those of this one first and the current one last. The list stays as it
    // is while the user types: a tab that closes meanwhile turns grey, and no other takes its place.
    function findTab() {
        const others = page.tabs.filter(tab => !tab.active)
        const tabs = [...others.filter(tab => tab.container === space.container),
                      ...others.filter(tab => tab.container !== space.container),
                      ...page.tabs.filter(tab => tab.active)]
        const reason = (id, own) => !page.tabs.some(tab => tab.id === id) ? "Closed"
            : id === tabId ? "You are there" : own.archived ? own.name + " is archived" : ""
        commander.find("Type a part of a title or address", () => tabs.map(tab => {
            const own = spaceOf(tab)
            return { name: tab.title || "New tab", detail: tab.url === "about:blank" ? "" : tab.url,
                     note: own.name, reason: reason(tab.id, own), run: () => page.selectTab(tab.id) }
        }))
    }
    // What the palette lists: the actions, what only the menu has, and the Spaces.
    function commands() {
        const command = (name, run, note = "", reason = "") => ({ name, run, note, reason })
        const choice = (name, property) => command(name, () => page[property] = !page[property],
                                                   page[property] ? "On" : "Off")
        return [
            ...actions.filter(action => action.id !== "commands").map(action => command(
                action.name, action.run, shortcuts.keysOf(action).join(" or "), action.not?.())),
            command("Site permissions",
                    () => page.commandAddOns({ command: "listAnswers", tab: tabId }), "",
                    /^https?:/.test(loaded) ? "" : "Not a web page"),
            command("Keyboard shortcuts", () => shortcuts.open()),
            command("Site rules", () => siteRules.open()),
            command("Agent access", () => agentAccess.open()),
            choice("Reopen tabs at launch", "reopen"),
            choice("Start page in new tabs", "startPage"),
            choice("Suggest from history", "suggestHistory"),
            // A Space without its container can still show the tabs that it has.
            ...spaces.map(({ name, container, archived, missing: lost }) => command(
                "Go to " + name, () => openSpace(container), "",
                container === space.container ? "You are there"
                    : archived ? "Archived" : lost && !page.lastUsed(container) ? missing : "")),
        ]
    }
    Instantiator {
        model: host.actions
        Shortcut {
            required property var modelData
            sequences: shortcuts.keysOf(modelData)
            enabled: !(modelData.passes && modelData.not())
            autoRepeat: !modelData.once
            // Not behind a dialog or menu.
            onActivated: if (!host.covered()) modelData.run()
        }
    }

    Row {
        id: navigation
        width: parent.width
        height: visible ? Theme.px(40) : 0
        visible: !host.filled
        enabled: host.tabId > 0

        component BarButton: Button {
            id: barButton
            property string symbol
            property string hint: Accessible.name
            flat: true
            width: navigation.height
            height: navigation.height
            focusPolicy: Qt.NoFocus
            contentItem: Item {
                Look.Icon {
                    anchors.centerIn: parent
                    name: barButton.symbol
                    color: barButton.highlighted ? Theme.good : barButton.palette.buttonText
                }
            }
            PlainToolTip {
                text: barButton.hint
                visible: barButton.hovered && text !== "" && !host.covered()
            }
        }
        BarButton {
            symbol: "back"
            Accessible.name: "Back"
            enabled: host.selected?.canGoBack ?? false
            onClicked: { host.focusPage(); page.back(host.tabId) }
        }
        BarButton {
            symbol: "forward"
            Accessible.name: "Forward"
            enabled: host.selected?.canGoForward ?? false
            onClicked: { host.focusPage(); page.forward(host.tabId) }
        }
        BarButton {
            symbol: "reload"
            Accessible.name: "Reload"
            onClicked: { host.focusPage(); page.reload(host.tabId) }
        }
        TextField {
            id: address
            width: Math.max(0, navigation.width - 3 * navigation.height - buttons.width - toggle.width - tools.width
                               - (showDownloads.visible ? showDownloads.width : 0)
                               - (showAgents.visible ? showAgents.width : 0))
            anchors.verticalCenter: parent.verticalCenter
            height: navigation.height - 10
            property bool editing: false
            property bool invalid: false
            // The text sent to the engine to resolve, until its answer comes or the user moves on.
            property string pending: ""
            placeholderText: "Search or enter an address"
            function reset() {
                editing = invalid = false
                pending = ""
                text = host.place === "about:blank" ? "" : host.place
                cursorPosition = 0
                // The user is about to type over the old address.
                if (activeFocus) selectAll()
            }
            onTextEdited: {
                editing = true
                invalid = false
                pending = ""
            }
            // A link that arrives leaves half-typed text as it was.
            onActiveFocusChanged: {
                if (activeFocus) { if (!editing) selectAll() }
                else if (!host.outsideAsks && commander.field !== address) reset()
            }
            Keys.onEscapePressed: host.focusPage()
            Keys.onUpPressed: suggestions.step(-1)
            Keys.onDownPressed: suggestions.step(1)
            onAccepted: {
                const chosen = suggestions.rows[suggestions.at]
                if (chosen) return suggestions.open(chosen)
                // Also for an unchanged address, so a change of page does not drop it.
                editing = true
                pending = text.trim()
                invalid = !pending
                if (pending)
                    page.commandAddOns({ command: "resolveAddress", tab: host.tabId, text: pending })
            }
            Connections {
                target: page
                function onAddressResolved(found) {
                    // Another tab, other text or Escape since the user pressed Enter.
                    if (!address.pending || found.text !== address.pending || found.tab !== host.tabId)
                        return
                    address.pending = ""
                    address.invalid = !page.load(host.tabId, found.url)
                    if (!address.invalid) host.focusPage()
                }
            }
            rightPadding: editing ? Theme.px(134) + 10 : 8
            Label {
                anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                visible: address.editing
                text: address.invalid ? "Not a web address" : "Editing"
                color: address.invalid ? theme.bad : theme.faint
            }
        }
        Row {
            id: buttons
            height: navigation.height
            Repeater {
                model: (page.addOns.addons ?? []).filter(addOn => addOn.active)
                Button {
                    id: addOnButton
                    required property var modelData
                    readonly property var look: page.buttons[modelData.id]
                    visible: !!look?.icon
                    enabled: look?.enabled ?? false
                    flat: true
                    down: pressed || page.popup === modelData.id
                    width: navigation.height
                    height: navigation.height
                    focusPolicy: Qt.NoFocus
                    Accessible.name: look?.title ?? ""
                    PlainToolTip {
                        text: addOnButton.Accessible.name
                        visible: addOnButton.hovered && !page.popup
                    }
                    onClicked: {
                        host.focusPage()
                        page.commandAddOns({ command: "action", id: modelData.id })
                    }
                    contentItem: Item {
                        Image {
                            anchors.centerIn: parent
                            width: 16
                            height: 16
                            mipmap: true
                            source: addOnButton.look?.icon ?? ""
                            opacity: addOnButton.enabled ? 1 : 0.4
                        }
                    }
                    Rectangle {
                        visible: badge.text !== ""
                        anchors { right: parent.right; bottom: parent.bottom; margins: 3 }
                        width: Math.min(parent.width - 6, Math.max(height, badge.implicitWidth + 6))
                        height: 14
                        radius: Math.min(3, Theme.radius)
                        color: addOnButton.look?.badgeColor ?? "transparent"
                        Text {
                            id: badge
                            anchors { fill: parent; leftMargin: 3; rightMargin: 3 }
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            text: addOnButton.look?.badge ?? ""
                            textFormat: Text.PlainText
                            color: addOnButton.look?.badgeTextColor ?? "white"
                            font.pixelSize: 10
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }
        BarButton {
            id: showDownloads
            visible: host.downloaded.length > 0
            symbol: "download"
            highlighted: host.downloaded.some(download => download.state === "running")
            Accessible.name: "Downloads"
            onClicked: downloads.open()
        }
        BarButton {
            id: showAgents
            visible: agents.grants.length > 0
            symbol: "agents"
            highlighted: true
            Accessible.name: "Programs that use your tabs"
            onClicked: agentAccess.open()
        }
        // Also says which Space is showing, because the sidebar can be hidden.
        BarButton {
            id: toggle
            width: shownSpace.x + shownSpace.width + 12
            Accessible.name: (page.sidebar ? "Hide" : "Show") + " tabs · " + host.space.name
            hint: page.sidebar ? "Hide tabs" : "Show tabs"
            onClicked: page.sidebar = !page.sidebar
            contentItem: Item {
                Look.Icon {
                    x: 0
                    anchors.verticalCenter: parent.verticalCenter
                    name: "sidebar"
                    color: toggle.palette.buttonText
                }
            }
            Text {
                id: shownSpace
                anchors.verticalCenter: parent.verticalCenter
                x: Theme.px(16) + 20
                width: Math.min(implicitWidth, 160)
                text: host.space.name
                textFormat: Text.PlainText
                color: theme.text
                elide: Text.ElideRight
            }
        }
        BarButton {
            id: tools
            symbol: "menu"
            Accessible.name: "Menu"
            onClicked: toolMenu.popup(tools, 0, height)
            // An add-on's update waits for the user.
            Rectangle {
                visible: addOns.updates.length > 0
                anchors { right: parent.right; top: parent.top; margins: 8 }
                width: 8
                height: 8
                radius: 4
                color: Theme.warning
            }
        }
    }
    Rectangle {
        anchors { left: parent.left; right: parent.right; bottom: navigation.bottom }
        visible: navigation.visible
        height: 1
        color: theme.line
    }

    // Names can come from sites and add-ons. Qt's own tooltip would show markup in them and load
    // the images it names.
    component PlainToolTip: ToolTip {
        id: tip
        palette: parent.palette
        delay: 800
        contentItem: Text {
            text: tip.text
            textFormat: Text.PlainText
            font: tip.font
            color: tip.palette.toolTipText
            elide: Text.ElideRight
        }
    }

    // Above a list.
    component Heading: Label {
        textFormat: Text.PlainText
        color: theme.faint
        font { pixelSize: Theme.small; letterSpacing: 1; capitalization: Font.AllUppercase }
    }

    component SiteIcon: Item {
        id: siteIcon
        property string source
        property string url
        property bool loading: false
        width: 16
        height: 16
        BusyIndicator {
            anchors.fill: parent
            padding: 0
            visible: siteIcon.loading
            palette.dark: theme.text
        }
        Image {
            anchors.fill: parent
            visible: !siteIcon.loading
            source: siteIcon.source
            sourceSize: Qt.size(32, 32)
        }
        // A site without an icon gets its first letter.
        Rectangle {
            anchors.fill: parent
            visible: !siteIcon.loading && !siteIcon.source && letter.text !== ""
            radius: Math.min(3, Theme.radius)
            color: theme.line
            Text {
                id: letter
                anchors.centerIn: parent
                text: (/^https?:\/\/(?:www\.)?([^/])/.exec(siteIcon.url)?.[1] ?? "").toUpperCase()
                textFormat: Text.PlainText
                color: theme.text
                font.pixelSize: Theme.small
            }
        }
    }

    Rectangle {
        id: sidebar
        anchors { top: navigation.bottom; right: parent.right; bottom: parent.bottom }
        visible: page.sidebar && !host.filled
        width: visible ? Math.min(Theme.px(236), host.width * 0.25) : 0
        color: theme.window
        // A row to click that is not one of a list.
        component SideRow: Button {
            id: sideRow
            property string symbol
            width: parent.width
            height: visible ? Theme.px(32) : 0
            flat: true
            focusPolicy: Qt.NoFocus
            contentItem: Item {
                Look.Icon {
                    anchors.verticalCenter: parent.verticalCenter
                    x: -2
                    name: sideRow.symbol
                    color: sideRowText.color
                }
                Label {
                    id: sideRowText
                    anchors { left: parent.left; leftMargin: Theme.px(16) + 6; right: parent.right
                              verticalCenter: parent.verticalCenter }
                    text: sideRow.text
                    color: sideRow.enabled ? theme.faint : sideRow.palette.buttonText
                    elide: Text.ElideRight
                }
            }
        }
        Flow {
            id: essentials
            width: parent.width
            Repeater {
                model: page.essentials
                Button {
                    id: essential
                    required property var modelData
                    readonly property var own: modelData.container < 0 ? undefined
                        : host.spaces.find(space => space.container === modelData.container)
                    width: 36
                    height: 36
                    flat: true
                    // Not checked, which a click would change.
                    down: pressed || host.selected?.essential === modelData.id
                                     && (modelData.container < 0
                                         || modelData.container === host.selected.container)
                    focusPolicy: Qt.NoFocus
                    Accessible.name: modelData.name + (own ? " · " + own.name : "")
                    PlainToolTip {
                        text: essential.Accessible.name
                        visible: essential.hovered
                    }
                    contentItem: Item {
                        SiteIcon {
                            anchors.centerIn: parent
                            source: essential.modelData.icon
                            url: essential.modelData.url
                        }
                    }
                    // The Space that it always opens in.
                    Rectangle {
                        visible: essential.own !== undefined
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                        height: 3
                        color: host.colors[essential.own?.color] ?? "#7c7c7d"
                    }
                    onClicked: host.openEssential(modelData)
                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        onTapped: essentialEditor.edit(essential.modelData, 0)
                    }
                }
            }
        }
        Item {
            id: spacesTitle
            anchors.top: essentials.bottom
            width: parent.width
            height: Theme.px(32)
            Heading {
                anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                text: "Spaces"
            }
            BarButton {
                anchors.right: parent.right
                width: parent.height
                height: parent.height
                symbol: "plus"
                Accessible.name: "New Space"
                onClicked: spaceEditor.edit({ container: 0, name: "", color: "blue" })
            }
        }
        Column {
            id: spaceList
            anchors.top: spacesTitle.bottom
            width: parent.width
            Repeater {
                // Something else, such as an add-on, can select a tab in an archived Space.
                model: host.spaces.filter(space => !space.archived
                                                   || space.container === host.space.container)
                Button {
                    id: spaceButton
                    required property var modelData
                    readonly property bool current: host.space.container === modelData.container
                    width: spaceList.width
                    height: Theme.px(32)
                    text: host.plain(contentItem.text)
                    leftPadding: 12
                    flat: true
                    focusPolicy: Qt.NoFocus
                    contentItem: Label {
                        rightPadding: edit.visible ? edit.width : 0
                        // First, so a long name cannot hide it.
                        text: (spaceButton.modelData.missing ? "Missing: " : "") + spaceButton.modelData.name
                        textFormat: Text.PlainText
                        font.bold: spaceButton.current // Not by its colour alone.
                        elide: Text.ElideRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        color: spaceButton.current || spaceButton.hovered ? theme.bar : "transparent"
                    }
                    onClicked: if (!current) host.openSpace(modelData.container)
                    // Unassigned is no Space, so it has no layouts.
                    TapHandler {
                        acceptedButtons: Qt.RightButton
                        enabled: spaceButton.modelData.container > 0
                        onTapped: spaceMenu.show(spaceButton.modelData.container)
                    }
                    Rectangle {
                        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
                        width: 3
                        color: host.colors[spaceButton.modelData.color] ?? "transparent"
                    }
                    ToolButton {
                        id: edit
                        readonly property bool repairs: spaceButton.modelData.missing ?? false
                        visible: repairs || spaceButton.current && spaceButton.modelData.container > 0
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                        text: repairs ? "Repair" : "Edit"
                        Accessible.name: text + " Space"
                        focusPolicy: Qt.NoFocus
                        onClicked: {
                            if (repairs) page.repairSpace(spaceButton.modelData.container)
                            else spaceEditor.edit(spaceButton.modelData)
                        }
                    }
                }
            }
        }
        SideRow {
            id: archive
            readonly property var hidden: page.spaces.filter(space => space.archived)
            anchors.top: spaceList.bottom
            visible: hidden.length > 0
            symbol: "down"
            text: `Archived · ${hidden.length}`
            onClicked: archivedSpaces.popup(archive, 0, archive.height)
            Menu {
                id: archivedSpaces
                palette: host.palette
                onClosed: host.focusPage()
                Repeater {
                    model: archive.hidden
                    MenuItem {
                        required property var modelData
                        text: host.plain(modelData.name)
                        onTriggered: {
                            host.openSpace(modelData.container)
                            page.archiveSpace(modelData.container, false) // This removes the item.
                        }
                    }
                }
            }
        }
        Rectangle {
            id: ruler
            anchors.top: archive.bottom
            width: parent.width
            height: 1
            color: theme.line
        }
        SideRow {
            id: create
            anchors.top: ruler.bottom
            enabled: !host.space.missing
            symbol: "plus"
            text: enabled ? "New tab" : "Container missing"
            onClicked: host.openTab(host.space.container)
        }
        ListView {
            id: list
            readonly property var tabs: page.tabs.filter(
                tab => host.spaceOf(tab).container === host.space.container)
            // The tabs, with a row above each group. A collapsed group hides all but the selected tab.
            readonly property var rows: {
                const rows = []
                let shown = ""
                for (const tab of tabs) {
                    const group = page.groups.find(group => group.id === tab.group)
                    if (group && group.id !== shown)
                        rows.push({ title: group.name, group: group.id, collapsed: group.collapsed,
                                    count: tabs.filter(tab => tab.group === group.id).length })
                    shown = group?.id ?? ""
                    if (!group?.collapsed || tab.active) rows.push(tab)
                }
                return rows
            }
            // The row being dragged, and the one under the pointer. The rows stay as they are until
            // the drop, so that a page loading elsewhere does not end the drag.
            property int from: -1
            property int to: -1
            property var shown // The selected tab, once it was scrolled into view.
            onRowsChanged: refresh()
            onFromChanged: refresh()
            function refresh() {
                if (from >= 0) return
                const y = contentY
                model = rows // This scrolls to the top.
                forceLayout()
                contentY = Math.max(0, Math.min(y, contentHeight - height))
                const selected = rows.findIndex(tab => tab.active)
                if (selected < 0 || rows[selected].id === shown) return
                shown = rows[selected].id
                positionViewAtIndex(selected, ListView.Contain)
            }
            function heightOf(row) { return Theme.px(row.id ? 48 : 32) }
            // The row after the last one is the end of the list, outside any group.
            function canMove(tab, row = {}) {
                return tab.id !== row.id && !tab.pinned === !row.pinned
            }
            // Puts a tab above a row, or below it if the tab comes from above.
            function move(tab, row = {}, down) {
                if (!canMove(tab, row)) return
                if (!row.id && !row.group) return page.moveTab(tab.id, 0, "")
                const isRow = other => row.id ? other.id === row.id : other.group === row.group
                if (!tabs.some(isRow)) return // Closed meanwhile.
                // Above a group's own row is outside the group, and so is below a collapsed one.
                const inside = row.id || down && !row.collapsed
                const before = !down || !row.id && inside ? tabs.findIndex(isRow)
                    : tabs.length - [...tabs].reverse().findIndex(isRow)
                page.moveTab(tab.id, tabs[before]?.id ?? 0, inside ? row.group : "")
            }
            function drop() {
                move(model[from], model[to], to > from)
                from = -1 // Only now, because the rows change with it.
            }
            // Goes round through the tabs that show, all of this Space.
            function step(by) {
                const tabs = rows.filter(row => row.id)
                const at = tabs.findIndex(tab => tab.active)
                if (at >= 0) page.selectTab(tabs[(at + by + tabs.length) % tabs.length].id)
            }
            function alone() {
                return rows.filter(row => row.id).length < 2 ? "No other tab to go to" : ""
            }
            function canStep(step) {
                const at = rows.findIndex(tab => tab.active)
                if (at < 0 || at + step < 0 || !canMove(rows[at], rows[at + step])) return false
                // Past the last row is the end, where a last tab outside any group already is.
                return at + step < rows.length || !!rows[at].group
            }
            function moveSelected(step) {
                if (!canStep(step)) return
                const at = rows.findIndex(tab => tab.active)
                shown = undefined // Follow it.
                move(rows[at], rows[at + step], step > 0)
            }
            anchors { top: create.bottom; bottom: parent.bottom; left: parent.left; right: parent.right }
            clip: true
            delegate: Rectangle {
                id: row
                required property var modelData
                required property int index
                width: ListView.view.width
                readonly property bool isGroup: !modelData.id
                height: list.heightOf(modelData)
                opacity: list.from === index ? 0.5 : 1
                // The other half of the page area.
                readonly property bool beside: !!host.split && !isGroup
                    && (host.split.left === modelData.id || host.split.right === modelData.id)
                color: modelData.active ? theme.selected
                    : beside || underRows.over === index || close.hovered || sound.hovered
                        ? theme.bar : theme.window
                Look.Icon {
                    id: fold
                    visible: row.isGroup
                    anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                    width: Theme.px(12)
                    height: width
                    name: row.modelData.collapsed ? "forward" : "down"
                    color: theme.faint
                }
                Text {
                    visible: row.isGroup
                    anchors { left: fold.right; right: parent.right; margins: 8
                              verticalCenter: parent.verticalCenter }
                    text: `${row.modelData.title} · ${row.modelData.count}`
                    textFormat: Text.PlainText
                    color: theme.text
                    elide: Text.ElideRight
                }
                // The tabs of a group have a line along the side.
                Rectangle {
                    visible: !!row.modelData.group
                    anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
                    width: 3
                    color: theme.accent
                }
                SiteIcon {
                    id: icon
                    anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
                    visible: !row.isGroup
                    source: row.modelData.icon ?? ""
                    url: row.modelData.url ?? ""
                    loading: row.modelData.loading ?? false
                }
                Column {
                    visible: !row.isGroup
                    anchors { left: icon.right; leftMargin: 8; right: sound.left; verticalCenter: parent.verticalCenter }
                    Text {
                        width: parent.width
                        text: row.modelData.title || "New tab"
                        textFormat: Text.PlainText
                        color: theme.text
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: (row.modelData.pinned ? "Pinned · " : "") + row.modelData.url
                        textFormat: Text.PlainText
                        color: theme.faint
                        font.pixelSize: Theme.small
                        elide: Text.ElideRight
                    }
                }
                Rectangle {
                    visible: list.from >= 0 && Math.min(list.to, list.count - 1) === row.index
                             && list.canMove(list.model[list.from], list.model[list.to])
                    anchors { left: parent.left; right: parent.right }
                    y: list.to > list.from ? parent.height - height : 0
                    height: 3
                    color: theme.accent
                }
                BarButton {
                    id: sound
                    readonly property bool muted: row.modelData.muted ?? false
                    visible: muted || (row.modelData.playing ?? false)
                    width: visible ? 26 : 0
                    height: 26
                    anchors { right: close.left; verticalCenter: parent.verticalCenter }
                    symbol: muted ? "muted" : "sound"
                    palette.buttonText: muted ? theme.bad : theme.good
                    Accessible.name: muted ? "Unmute tab" : "Mute tab"
                    onClicked: page.muteTab(row.modelData.id, !muted)
                }
                BarButton {
                    id: close
                    visible: !row.modelData.pinned && !row.isGroup
                    width: 26
                    height: 26
                    anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
                    symbol: "close"
                    palette.buttonText: hovered ? theme.text : theme.faint
                    Accessible.name: "Close tab"
                    onClicked: page.closeTab(row.modelData.id)
                }
            }
            // One area behind all rows, because a row is made again whenever a tab changes and goes
            // away when it scrolls out of view.
            MouseArea {
                id: underRows
                readonly property int over: containsMouse && list.from < 0 ? rowAt(mouseY) : -1
                hoverEnabled: true
                property var pressedTab
                property string pressedGroup
                property bool collapsed
                property real start: 0
                function rowAt(y) {
                    let at = 0
                    for (; at < list.count; ++at) {
                        y -= list.heightOf(list.model[at])
                        if (y < 0) break
                    }
                    return at
                }
                parent: list.contentItem
                z: -1
                width: list.width
                // The list only estimates its own height while it has not made every row.
                height: (list.model ?? []).reduce((sum, row) => sum + list.heightOf(row), 0)
                acceptedButtons: Qt.LeftButton | Qt.RightButton
                preventStealing: true // Dragging moves a tab. The wheel scrolls.
                onPressed: mouse => {
                    const row = list.model[rowAt(mouse.y)]
                    if (mouse.button === Qt.RightButton) {
                        if (list.from >= 0) return
                        if (row.id) tabMenu.show(row)
                        else groupMenu.show(row)
                        return
                    }
                    pressedTab = row.id
                    pressedGroup = row.id ? "" : row.group
                    collapsed = row.collapsed ?? false
                    start = mouse.y
                }
                onPositionChanged: mouse => {
                    if (list.from < 0 && !pressedGroup && pressedButtons & Qt.LeftButton
                        && Math.abs(mouse.y - start) >= Qt.styleHints.startDragDistance)
                        list.from = list.rows.findIndex(tab => tab.id === pressedTab)
                    list.to = rowAt(mouse.y)
                }
                onReleased: mouse => {
                    if (mouse.button !== Qt.LeftButton) return
                    if (pressedGroup) {
                        page.collapseGroup(pressedGroup, !collapsed)
                        return
                    }
                    if (list.from < 0) {
                        page.selectTab(pressedTab)
                        return
                    }
                    list.to = rowAt(mouse.y)
                    list.drop()
                }
                onCanceled: list.from = -1
            }
        }
        // Not in the rows, which are made again whenever a tab changes.
        Menu {
            id: spaceMenu
            palette: host.palette
            property int container: 0
            readonly property var space: page.spaces.find(space => space.container === container)
            readonly property var layouts: space?.layouts ?? []
            function show(of) {
                container = of
                popup()
            }
            onClosed: if (!layoutEditor.visible) host.focusPage()
            MenuItem {
                text: "Save layout…"
                enabled: page.tabs.some(tab => tab.container === spaceMenu.container
                                               && tab.url !== "about:blank")
                onTriggered: layoutEditor.edit(spaceMenu.container)
            }
            // A Repeater would put these after Delete layout.
            Instantiator {
                model: spaceMenu.layouts
                onObjectAdded: (index, item) => spaceMenu.insertItem(1 + index, item)
                onObjectRemoved: (index, item) => spaceMenu.removeItem(item)
                delegate: MenuItem {
                    required property var modelData
                    text: "Restore " + host.plain(modelData.name)
                    enabled: !spaceMenu.space?.missing
                    onTriggered: page.restoreLayout(spaceMenu.container, modelData.name)
                }
            }
            Menu {
                title: "Delete layout"
                palette: host.palette
                enabled: spaceMenu.layouts.length > 0
                Repeater {
                    model: spaceMenu.layouts
                    MenuItem {
                        required property var modelData
                        text: host.plain(modelData.name)
                        onTriggered: page.deleteLayout(spaceMenu.container, modelData.name)
                    }
                }
            }
        }
        Menu {
            id: groupMenu
            palette: host.palette
            property string group
            property string name
            function show(row) {
                group = row.group
                name = row.title
                popup()
            }
            onClosed: if (!groupEditor.visible) host.focusPage()
            MenuItem {
                text: "Rename group"
                onTriggered: groupEditor.edit(groupMenu.group, groupMenu.name, 0)
            }
            MenuItem {
                text: "Ungroup tabs"
                onTriggered: page.dissolveGroup(groupMenu.group)
            }
        }
        Menu {
            id: tabMenu
            palette: host.palette
            property var tab
            property string url
            property string name
            property bool pinned: false
            property bool essential: false
            property string group
            property bool closed: false
            function show(row) {
                group = row.group
                tab = row.id
                url = row.url
                name = row.title
                essential = row.essential !== ""
                pinned = row.pinned
                closed = page.hasClosed(host.space.container)
                popup()
            }
            onClosed: if (!essentialEditor.visible && !groupEditor.visible) host.focusPage()
            MenuItem {
                text: "Duplicate tab"
                enabled: !host.space.missing
                onTriggered: page.duplicateTab(tabMenu.tab)
            }
            // Only the address goes along: the copy loads it with the other Space's logins.
            Menu {
                title: "Open a copy in"
                palette: host.palette
                enabled: /^https?:/.test(tabMenu.url) && copies.count > 0
                Repeater {
                    id: copies
                    model: host.spaces.filter(space => !space.missing && !space.archived
                                                       && space.container !== host.space.container)
                    MenuItem {
                        required property var modelData
                        text: host.plain(modelData.name)
                        onTriggered: page.newTab(modelData.container, tabMenu.url)
                    }
                }
            }
            MenuItem {
                text: tabMenu.pinned ? "Unpin tab" : "Pin tab"
                onTriggered: page.pinTab(tabMenu.tab, !tabMenu.pinned)
            }
            Menu {
                title: "Group"
                palette: host.palette
                enabled: !tabMenu.pinned
                MenuItem {
                    text: "New group"
                    onTriggered: groupEditor.edit("", "", tabMenu.tab)
                }
                MenuItem {
                    text: "No group"
                    enabled: tabMenu.group !== ""
                    onTriggered: page.groupTab(tabMenu.tab, "")
                }
                Repeater {
                    model: page.groups.filter(group => group.container === host.space.container)
                    MenuItem {
                        required property var modelData
                        text: host.plain(modelData.name)
                        enabled: modelData.id !== tabMenu.group
                        onTriggered: page.groupTab(tabMenu.tab, modelData.id)
                    }
                }
            }
            MenuItem {
                readonly property bool split: page.splits.some(
                    split => split.left === tabMenu.tab || split.right === tabMenu.tab)
                text: split ? "End split view" : "Show beside current tab"
                enabled: split || tabMenu.tab !== host.tabId
                onTriggered: split ? page.endSplit(tabMenu.tab) : page.splitTab(tabMenu.tab)
            }
            MenuItem {
                text: "Add to Essentials"
                enabled: !tabMenu.essential && /^https?:/.test(tabMenu.url)
                onTriggered: essentialEditor.edit({ id: "", name: tabMenu.name, url: tabMenu.url,
                                                    container: -1 }, tabMenu.tab)
            }
            MenuItem {
                text: "Close tab"
                onTriggered: page.closeTab(tabMenu.tab)
            }
            MenuItem {
                text: "Reopen closed tab"
                enabled: tabMenu.closed && !host.space.missing
                onTriggered: page.reopenTab(host.space.container)
            }
        }
    }

    Rectangle {
        anchors { left: sidebar.left; top: sidebar.top; bottom: sidebar.bottom }
        visible: sidebar.visible
        width: 1
        color: theme.line
    }

    Menu {
        id: toolMenu
        palette: host.palette
        readonly property real zoom: host.selected?.zoom ?? 1
        property bool commanding: false
        onClosed: {
            const commands = commanding
            commanding = false
            if (!commands && (findBar.visible || addOns.visible || answers.visible
                              || downloads.visible || shortcuts.visible || siteRules.visible
                              || agentAccess.visible)) return
            if (blankPage.visible) address.forceActiveFocus()
            else host.focusPage()
            // Only now, so that it gives the focus back to the same.
            if (commands) host.findCommand()
        }
        MenuItem {
            text: "Find in page"
            onTriggered: findBar.open()
        }
        MenuItem {
            text: "Zoom in"
            onTriggered: host.zoom(1)
        }
        MenuItem {
            text: "Zoom out"
            onTriggered: host.zoom(-1)
        }
        MenuItem {
            text: toolMenu.zoom ? `Reset zoom (${Math.round(toolMenu.zoom * 100)} %)` : "Reset zoom"
            onTriggered: host.zoom(0)
        }
        MenuItem {
            text: "Site permissions"
            enabled: /^https?:/.test(host.loaded)
            onTriggered: page.commandAddOns({ command: "listAnswers", tab: host.tabId })
        }
        MenuItem {
            text: "Downloads"
            onTriggered: downloads.open()
        }
        MenuItem {
            text: "Add-ons" + (addOns.updates.length ? ` · ${addOns.updates.length} to review` : "")
            onTriggered: addOns.open()
        }
        MenuItem {
            text: "Reopen tabs at launch"
            checkable: true
            checked: page.reopen
            onTriggered: page.reopen = checked
        }
        MenuItem {
            text: "Start page in new tabs"
            checkable: true
            checked: page.startPage
            onTriggered: page.startPage = checked
        }
        MenuItem {
            text: "Suggest from history"
            checkable: true
            checked: page.suggestHistory
            onTriggered: page.suggestHistory = checked
        }
        MenuItem {
            text: "Keyboard shortcuts"
            onTriggered: shortcuts.open()
        }
        MenuItem {
            text: "Site rules"
            onTriggered: siteRules.open()
        }
        MenuItem {
            text: "Agent access"
            onTriggered: agentAccess.open()
        }
        MenuItem {
            text: "Commands"
            onTriggered: toolMenu.commanding = true
        }
    }

    // While an add-on's popup is open, a click outside the page only closes it.
    MouseArea {
        anchors.fill: parent
        visible: page.popup !== ""
        onPressed: page.commandAddOns({ command: "closePopup" })
    }

    GeckoView {
        id: page
        // Something else took the focus, such as the address field or another window.
        readonly property bool popupLeft: popup !== "" && !activeFocus
        onPopupLeftChanged: if (popupLeft) commandAddOns({ command: "closePopup" })
        anchors { left: parent.left; right: sidebar.left; top: navigation.bottom
                  bottom: findBar.visible ? findBar.top : parent.bottom }
        focus: true
        // Qt gives the page the keyboard back when a dialog or menu above it closes.
        onActiveFocusChanged: if (activeFocus && host.cover) Qt.callLater(host.focusPage)
        onSpaceCreated: container => host.openTab(container)
        onAgentDone: reply => agents.done(reply)
        onLeavePromptChanged: "request" in leavePrompt ? leave.open() : leave.close()
        onPageMenu: clicked => menu.show(clicked)
        // While a page's list or picker is open, it may take keys before the page does.
        Keys.priority: Keys.BeforeItem
        Keys.onPressed: event => {
            notes.title = null
            event.accepted = picking.key(event)
        }
        Keys.onReleased: event => event.accepted = picking.release(event)
        PointHandler {
            acceptedButtons: Qt.AllButtons
            onActiveChanged: if (active) picking.keyed = false
        }
    }

    // The part of the page area that one half has, or all of it without a split.
    component Half: Item {
        property bool second
        readonly property real edge: Math.round(page.width * (host.split?.ratio ?? 1))
        readonly property real gap: host.split ? divider.width / 2 : 0
        x: page.x + (second ? edge + gap : 0)
        y: page.y + gap
        width: second ? page.width - edge - gap : edge - gap
        height: page.height - gap
    }

    // The selected tab's part.
    Half {
        id: pane
        second: host.split?.right === host.tabId
    }

    // Marks the selected half.
    Rectangle {
        visible: host.split !== undefined
        anchors { left: page.left; right: page.right; top: page.top }
        height: pane.gap
        color: divider.color
        Rectangle {
            x: pane.x - page.x
            width: pane.width
            height: parent.height
            color: theme.accent
        }
    }

    Rectangle {
        id: divider
        visible: host.split !== undefined
        x: page.x + pane.edge - width / 2
        anchors { top: page.top; bottom: page.bottom }
        width: 6
        color: theme.bar
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.SplitHCursor
            onPositionChanged: mouse =>
                page.resizeSplit(host.tabId, mapToItem(page, mouse.x, 0).x / page.width)
        }
    }

    // A site on the start page.
    component Choice: Button {
        id: choice
        property var site
        property string name
        property string space // The one that it always opens in.
        property color mark: "transparent"
        // Goes to the site, and returns whether it did.
        property var open
        width: Theme.px(120)
        height: Theme.px(64)
        topPadding: 10
        Accessible.name: name + (space ? " · " + space : "")
        PlainToolTip {
            text: choice.Accessible.name
            visible: choice.hovered
        }
        Keys.onReturnPressed: click()
        Keys.onEnterPressed: click()
        onClicked: host.leaveBlank(open)
        contentItem: Column {
            spacing: 6
            SiteIcon {
                anchors.horizontalCenter: parent.horizontalCenter
                source: choice.site.icon ?? ""
                url: choice.site.url ?? ""
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                text: choice.name
                textFormat: Text.PlainText
                color: choice.palette.buttonText
                elide: Text.ElideRight
            }
        }
        Rectangle {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 3
            color: choice.mark
        }
    }

    // What a blank tab shows. The address field has the focus, so there is no second one here.
    Rectangle {
        id: blankPage
        readonly property var pinned: page.tabs.filter(tab => tab.pinned && !tab.active
            && host.spaceOf(tab).container === host.space.container)
        anchors.fill: pane
        // A page can write into a blank tab that it opened.
        visible: page.startPage && host.loaded === "about:blank" && !host.selected?.opened
        color: theme.window
        MouseArea { // Keeps the pointer off the page.
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            hoverEnabled: true
        }
        Flickable {
            anchors { fill: parent; margins: 20 }
            contentHeight: sites.height
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: ScrollBar {}
            Column {
                id: sites
                width: parent.width
                spacing: 12
                Heading {
                    visible: page.essentials.length > 0
                    text: "Essentials"
                }
                Flow {
                    width: parent.width
                    spacing: 8
                    Repeater {
                        model: page.essentials
                        Choice {
                            required property var modelData
                            readonly property var own: modelData.container < 0 ? undefined
                                : host.spaces.find(space => space.container === modelData.container)
                            site: modelData
                            name: modelData.name
                            space: own?.name ?? ""
                            mark: modelData.container < 0 ? "transparent"
                                : host.colors[own?.color] ?? "#7c7c7d"
                            open: () => host.openEssential(modelData)
                        }
                    }
                }
                Heading {
                    width: parent.width
                    visible: blankPage.pinned.length > 0
                    text: "Pinned in " + host.space.name
                    elide: Text.ElideRight
                }
                Flow {
                    width: parent.width
                    spacing: 8
                    Repeater {
                        // Not the tabs themselves, which would be made again whenever a tab changes.
                        model: blankPage.pinned.length
                        Choice {
                            required property int index
                            site: blankPage.pinned[index] ?? ({})
                            name: site.title || site.url || ""
                            open: () => {
                                host.focusPage()
                                page.selectTab(site.id)
                                return true
                            }
                        }
                    }
                }
                Label {
                    width: parent.width
                    visible: !page.essentials.length && !blankPage.pinned.length
                    text: "Your Essentials and the tabs you pin in this Space appear here."
                    wrapMode: Text.Wrap
                    color: theme.faint
                }
            }
        }
    }

    // A page could draw a window like Foxcult's, so say whose page it is.
    Rectangle {
        visible: host.filled && notice.running
        anchors { horizontalCenter: page.horizontalCenter; top: page.top; topMargin: 24 }
        width: Math.min(filler.implicitWidth + 40, page.width - 20)
        height: Theme.px(44)
        radius: Theme.radius
        color: theme.bar
        border.color: theme.line
        // A long name loses its start, so the part that says whose site it is stays.
        Label {
            id: filler
            anchors { fill: parent; margins: 10 }
            text: (page.fullscreen.site ?? "") + " fills the screen. Press Escape to leave."
            textFormat: Text.PlainText
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideLeft
        }
        Timer { id: notice; interval: 5000; running: host.filled }
    }

    // Searches the selected tab's page. The page gets smaller, so the bar never covers a match.
    Rectangle {
        id: findBar
        property real tab: 0 // The tab it searches, or 0 while it is closed.
        property var result: ({})
        function open() {
            tab = host.tabId
            findText.forceActiveFocus()
            findText.selectAll()
        }
        function close() {
            if (!tab) return
            page.commandAddOns({ command: "stopFinding", tab })
            tab = 0
            result = {}
        }
        function find(again, backwards) {
            page.commandAddOns({ command: "find", tab, text: findText.text, again, backwards })
        }
        function next(backwards) {
            if (!tab) open()
            if (findText.text) find(true, backwards)
        }
        readonly property bool loading: host.loading
        onLoadingChanged: if (loading) result = {} // It was about the page before.
        visible: tab > 0
        anchors { left: parent.left; right: sidebar.left; bottom: parent.bottom }
        height: Theme.px(40)
        color: theme.window
        Rectangle { width: parent.width; height: 1; color: theme.line }
        Connections {
            target: page
            function onFound(result) {
                if (result.tab === findBar.tab && result.text === findText.text) findBar.result = result
            }
        }
        TextField {
            id: findText
            anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
            width: Math.min(260, parent.width - matches.width - findButtons.width - 24)
            placeholderText: "Find in page"
            onTextEdited: {
                findBar.result = {}
                findBar.find(false, false)
            }
            Keys.onEscapePressed: {
                findBar.close()
                host.focusPage()
            }
            Keys.onPressed: event => {
                if (event.key !== Qt.Key_Return && event.key !== Qt.Key_Enter) return
                event.accepted = true
                if (text) findBar.find(true, event.modifiers & Qt.ShiftModifier)
            }
        }
        Label {
            id: matches
            anchors { left: findText.right; leftMargin: 8; verticalCenter: parent.verticalCenter }
            width: Theme.px(110)
            // Gecko stops counting at 1000.
            text: !findText.text ? "" : findBar.result.missing ? "Not found"
                : findBar.result.total > 0 ? `${findBar.result.current} of ${findBar.result.total}`
                : findBar.result.total < 0 ? "Over 1000" : ""
            color: findBar.result.missing ? theme.bad : theme.text
        }
        Row {
            id: findButtons
            anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
            spacing: 4
            Button {
                text: "Previous"
                enabled: findText.text !== ""
                focusPolicy: Qt.NoFocus
                onClicked: findBar.find(true, true)
            }
            Button {
                text: "Next"
                enabled: findText.text !== ""
                focusPolicy: Qt.NoFocus
                onClicked: findBar.find(true, false)
            }
            BarButton {
                symbol: "close"
                width: height
                height: Theme.px(28)
                Accessible.name: "Close"
                hint: "" // It would cover the button.
                onClicked: {
                    findBar.close()
                    host.focusPage()
                }
            }
        }
    }

    // A mouse's back and forward buttons are for the half under the pointer.
    MouseArea {
        anchors.fill: page
        acceptedButtons: Qt.BackButton | Qt.ForwardButton
        onPressed: mouse => {
            const split = host.split
            const tab = !split ? host.tabId
                : mouse.x < page.width * split.ratio ? split.left : split.right
            const back = mouse.button === Qt.BackButton
            host.use(tab, () => back ? page.back(tab) : page.forward(tab))
        }
    }

    component Passage: Label {
        width: parent.width
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        maximumLineCount: 6
        elide: Text.ElideRight
    }
    component Act: Button {
        Keys.onReturnPressed: event => { if (!event.isAutoRepeat) click() }
        Keys.onEnterPressed: event => { if (!event.isAutoRepeat) click() }
    }

    // What each half that shows needs from the user, on that half: a stopped page, a warning about
    // its connection, or a question.
    Repeater {
        id: halves
        model: host.split ? 2 : 1
        Half {
            id: half
            required property int index
            second: index === 1
            readonly property var tab: !host.split ? host.selected : page.tabs.find(
                tab => tab.id === (second ? host.split.right : host.split.left))
            readonly property real tabId: tab?.id ?? 0
            readonly property Item cover: pageDialog.number ? pageDialog : unsafe.shown ? unsafe : null

            // Its page process stopped. Gecko starts a new one when the page reloads.
            Rectangle {
                anchors.fill: parent
                visible: half.tab?.crashed ?? false
                color: theme.window
                // Keep the pointer off the stopped page.
                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    onPressed: host.use(half.tabId)
                    onWheel: wheel => wheel.accepted = true
                }
                Column {
                    anchors.centerIn: parent
                    width: parent.width - 20
                    spacing: 12
                    Label {
                        width: parent.width
                        horizontalAlignment: Text.AlignHCenter
                        text: "This page stopped working."
                        wrapMode: Text.Wrap
                        font.pixelSize: Theme.px(18)
                    }
                    Button {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: "Reload"
                        focusPolicy: Qt.NoFocus
                        onClicked: {
                            const tab = half.tabId
                            host.focusPage()
                            host.use(tab, () => page.reload(tab))
                        }
                    }
                }
            }

            // Its secure connection failed. Drawn here, where no page can imitate or press it.
            FocusScope {
                id: unsafe
                readonly property var failure: half.tab?.unsafe
                readonly property int number: failure?.number ?? 0
                readonly property bool shown: number > 0 && !half.tab.crashed
                // The second step, which has the way to go on.
                property bool explained: false
                // A click or key meant for the page before must not lead on to the site.
                onNumberChanged: {
                    explained = false
                    hold.restart()
                    if (activeFocus) goBack.forceActiveFocus()
                }
                anchors.fill: parent
                visible: shown
                Timer { id: hold; interval: 1000; running: true }
                // Also for a warning that appeared while Foxcult was in the background.
                Connections {
                    target: host
                    function onActiveChanged() { if (host.active) hold.restart() }
                }
                Rectangle { anchors.fill: parent; color: theme.window }
                MouseArea { // Keeps the pointer off the page.
                    anchors.fill: parent
                    acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                    hoverEnabled: true
                    onPressed: host.use(half.tabId)
                    onWheel: wheel => wheel.accepted = true
                }
                Flickable {
                    anchors { fill: parent; margins: 24 }
                    contentHeight: explanation.height
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    ScrollBar.vertical: ScrollBar {}
                    Column {
                        id: explanation
                        width: parent.width
                        spacing: 12
                        Passage {
                            text: "This connection is not secure"
                            color: theme.bad
                            font.pixelSize: Theme.px(18)
                        }
                        // A long name loses its start, so the part that says whose site it is stays.
                        Passage {
                            text: unsafe.failure?.site ?? ""
                            font.bold: true
                            wrapMode: Text.NoWrap
                            elide: Text.ElideLeft
                        }
                        Passage { text: unsafe.failure?.reason ?? "" }
                        Passage {
                            text: unsafe.failure?.certificate
                                  ? "Someone could be pretending to be this site, so Foxcult did not open it."
                                  : "Foxcult did not open the site."
                        }
                        Passage {
                            visible: !unsafe.failure?.overridable
                            text: unsafe.failure?.locked
                                  ? "This site accepts only secure connections, so you cannot go on."
                                  : "You cannot go on after this error."
                        }
                        Row {
                            spacing: 8
                            Act {
                                id: goBack
                                focus: true
                                highlighted: true
                                text: "Go back"
                                onClicked: {
                                    const { id: tab, canGoBack } = half.tab, number = unsafe.number
                                    host.use(tab, () => canGoBack ? page.back(tab)
                                        : page.commandAddOns({ command: "leaveFailure", tab, number }))
                                }
                            }
                            Act {
                                visible: !unsafe.explained
                                enabled: !hold.running
                                text: "Details"
                                onClicked: {
                                    hold.restart()
                                    goBack.forceActiveFocus()
                                    unsafe.explained = true
                                    host.use(half.tabId)
                                }
                            }
                        }
                        Column {
                            visible: unsafe.explained
                            width: parent.width
                            spacing: 12
                            Passage {
                                text: (unsafe.failure?.details ?? []).join("\n")
                                color: theme.faint
                                wrapMode: Text.WrapAnywhere
                                maximumLineCount: 12
                            }
                            Passage {
                                visible: unsafe.failure?.overridable ?? false
                                maximumLineCount: 20
                                text: "Go on only if you know why this happens, for example on your own "
                                      + "server. Others could read and change everything you send or see, "
                                      + "also passwords. This counts for this site in "
                                      + `${host.spaceOf(half.tab).name}, until you close Foxcult or `
                                      + "forget it in Site permissions."
                            }
                            Act {
                                visible: unsafe.failure?.overridable ?? false
                                enabled: !hold.running
                                text: "Go on anyway"
                                onClicked: {
                                    const tab = half.tabId, number = unsafe.number
                                    host.use(tab, () => page.commandAddOns({
                                        command: "acceptCertificate", tab, number }))
                                }
                            }
                        }
                    }
                }
            }

            // The tab's page waits for an answer. It does not take the selection from another tab.
            PageDialog {
                id: pageDialog
                anchors.fill: parent
                asked: page.dialogs.find(dialog => dialog.tab === half.tabId)
                onActiveFocusChanged: if (activeFocus) host.use(half.tabId)
                onPressed: host.use(half.tabId)
                onAnswered: command => host.use(half.tabId, () => page.commandAddOns(command))
            }

            // The tab's first question. Others wait with their tabs.
            Rectangle {
                id: ask
                // The chooser asks for the selected tab's files.
                readonly property var asked: page.questions.find(question =>
                    question.tab === half.tabId
                    && (question.kind !== "file" || half.tabId !== host.tabId))
                readonly property int number: asked?.number ?? 0
                readonly property bool file: asked?.kind === "file"
                readonly property var words: ({
                    location: ["wants to know your location.", "Allow", "Block"],
                    notifications: ["wants to show notifications.", "Allow", "Block"],
                    window: [`wants to open ${asked?.host || "a window"}.`, "Open", "Block"],
                    program: [`wants to open a ${(asked?.url ?? "").split(":")[0]}: link with `
                              + `${asked?.program}.`, "Open", "Cancel"],
                    stuck: ["is not responding.", "Stop page", "Wait"],
                    file: [asked?.multiple ? "wants files." : "wants a file.", "Choose…", "Cancel"],
                })[asked?.kind] ?? ["", "", ""]
                // A narrow half has the answers below the question.
                readonly property bool narrow: width < Theme.px(480)
                function answer(yes) {
                    const command = { command: "answerQuestion", number, yes,
                                      remember: remember.visible && remember.checked }
                    // Choosing files waits for the chooser, which the selected tab gets.
                    const choose = file && yes
                    host.focusPage()
                    host.use(half.tabId, () => { if (!choose) page.commandAddOns(command) })
                }
                // A click meant for the page must not answer a question that just appeared.
                onNumberChanged: {
                    remember.checked = false
                    settle.restart()
                }
                visible: number > 0
                width: parent.width
                height: narrow ? Math.min(parent.height, wording.height + choices.height + 16) : Theme.px(56)
                clip: true
                color: theme.bar
                border.color: theme.line
                MouseArea {
                    anchors.fill: parent
                    onPressed: host.use(half.tabId)
                }
                Timer { id: settle; interval: 1000; running: true }
                // Also for a question that appeared while Foxcult was in the background.
                Connections {
                    target: host
                    function onActiveChanged() { if (host.active) settle.restart() }
                }
                Column {
                    id: wording
                    x: 10
                    y: ask.narrow ? 6 : (ask.height - height) / 2
                    width: ask.width - (ask.narrow ? 20 : choices.width + 26)
                    // A long name loses its start, so the part that says whose site it is stays.
                    Label {
                        width: parent.width
                        text: ask.asked?.site || "This page"
                        textFormat: Text.PlainText
                        font.bold: true
                        elide: Text.ElideLeft
                    }
                    Label {
                        width: parent.width
                        text: ask.words[0]
                        textFormat: Text.PlainText
                        wrapMode: ask.narrow ? Text.Wrap : Text.NoWrap
                        // It ends with the name of the site that the window is from.
                        elide: ask.asked?.kind === "window" ? Text.ElideMiddle : Text.ElideRight
                    }
                }
                Flow {
                    id: choices
                    x: ask.narrow ? 8 : ask.width - width - 8
                    y: ask.narrow ? wording.y + wording.height + 4 : (ask.height - height) / 2
                    width: ask.narrow ? ask.width - 12
                        : (remember.visible ? remember.width + 8 : 0) + 2 * Theme.px(96) + 8
                    spacing: ask.narrow ? 4 : 8
                    CheckBox {
                        id: remember
                        visible: !["stuck", "file"].includes(ask.asked?.kind)
                        width: Theme.px(110)
                        text: "Remember"
                        focusPolicy: Qt.NoFocus
                    }
                    Button {
                        width: Theme.px(ask.narrow ? 80 : 96)
                        horizontalPadding: ask.narrow ? 4 : 10
                        text: ask.words[2]
                        focusPolicy: Qt.NoFocus
                        onClicked: ask.answer(false)
                    }
                    Button {
                        width: Theme.px(ask.narrow ? 80 : 96)
                        horizontalPadding: ask.narrow ? 4 : 10
                        enabled: !settle.running
                        text: ask.words[1]
                        focusPolicy: Qt.NoFocus
                        onClicked: ask.answer(true)
                    }
                }
            }
        }
    }

    // A page's form message and title text, inside its own page.
    Half { id: leftHalf }
    Half { id: rightHalf; second: true }
    Notes {
        id: notes
        anchors.fill: parent
        page: page
        first: leftHalf
        second: rightHalf
        tab: host.tabId
        split: host.split
        // Menus, dialogs and the address field take the keyboard from the page.
        quiet: !(page.activeFocus || findText.activeFocus) || picking.open || host.asking
               || host.cover !== null || chooser.visible || blankPage.visible
    }

    // A page's drop-down list or picker, inside its own page.
    Choices {
        id: picking
        anchors.fill: parent
        choice: page.choice
        page: page
        area: pane
        tab: host.tabId
        // Not under a question, a dialog or a warning, whose buttons the list must not hide.
        readonly property bool hidden: host.asking || host.cover !== null
        onHiddenChanged: if (hidden) close()
        onOpenChanged: if (open && hidden) close()
        onCommand: command => page.commandAddOns(command)
    }

    // Files to upload, or the place to save a download in. It covers only the page, so another
    // tab can be chosen meanwhile.
    // What the text in the address field may mean: open tabs, Essentials and pages from the
    // history. None is chosen at first, so Enter goes to what the user typed.
    Rectangle {
        id: suggestions
        // Also under the palette, which gives the field its keys back.
        readonly property string wanted: (address.activeFocus || commander.field === address)
            && address.editing && !address.pending ? bare(address.text.trim()) : ""
        property var found: ({}) // What the history has, and the text it was for.
        property string chosen: "" // By name, because the rows can move.
        readonly property int at: rows.findIndex(row => row.key === chosen)
        readonly property var rows: {
            if (!wanted) return []
            const here = host.space.container
            const open = page.tabs.filter(tab => tab.id !== host.tabId && /^https?:/.test(tab.url)
                && !host.spaceOf(tab).archived && fits(tab.title, tab.url))
            const tabs = [...open.filter(tab => tab.container === here),
                          ...open.filter(tab => tab.container !== here)].slice(0, 4)
            const near = [host.selected, ...tabs]
            // Not one whose tab is in the list already, or is this one.
            const sites = page.essentials.filter(site => fits(site.name, site.url)
                && !near.some(tab => tab.essential === site.id
                                     && (site.container >= 0 || tab.container === here))).slice(0, 2)
            // The answer for the text before does until the next one comes, as far as it fits.
            const pages = (page.suggestHistory && found.pages || []).filter(
                ({ title, url }) => (found.text === wanted || fits(title, url))
                    && !near.some(tab => tab.url === url && tab.container === here)
                    && !sites.some(site => site.url === url))
            return [
                ...tabs.map(tab => ({ key: `tab ${tab.id}`, tab: tab.id, title: tab.title, url: tab.url,
                                      icon: tab.icon,
                                      note: "Switch to tab · " + host.spaceOf(tab).name })),
                ...sites.map(site => ({ key: `site ${site.id}`, site, title: site.name, url: site.url,
                                        icon: site.icon, note: "Essential" })),
                ...pages.map(({ title, url }) => ({ key: `page ${url}`, title, url })),
            ].slice(0, 8)
        }
        onWantedChanged: {
            chosen = ""
            if (wanted && page.suggestHistory)
                page.commandAddOns({ command: "searchHistory", text: wanted })
        }
        // Gecko looks for the words in an address without these, too.
        function bare(address) { return address.replace(/^https?:\/\/(www\.)?/i, "").toLowerCase() }
        function fits(title, url) {
            const text = `${title} ${bare(url)}`.toLowerCase()
            return wanted.split(/\s+/).every(word => text.includes(word))
        }
        // Past the last row nothing is chosen again.
        function step(by) {
            const count = rows.length + 1
            chosen = rows[(at + 1 + by + count) % count - 1]?.key ?? ""
        }
        function open(row) {
            if (row.site) return host.leaveBlank(() => host.openEssential(row.site))
            host.focusPage()
            if (row.tab) host.leaveBlank(() => { page.selectTab(row.tab); return true })
            else page.load(host.tabId, row.url)
        }
        Connections {
            target: page
            function onHistoryFound(result) { suggestions.found = result }
        }
        visible: rows.length > 0
        width: Math.min(page.width, Math.max(480, Math.min(address.width, page.width - address.x)))
        x: Math.min(address.x, page.width - width)
        y: page.y
        height: Math.min(rowList.contentHeight + 2, page.height)
        color: theme.window
        border.color: theme.line
        ListView {
            id: rowList
            anchors { fill: parent; margins: 1 }
            clip: true
            model: suggestions.rows
            currentIndex: suggestions.at
            delegate: Rectangle {
                id: suggestion
                required property var modelData
                required property int index
                width: ListView.view.width
                height: Theme.px(44)
                color: index === suggestions.at ? theme.selected
                    : pointer.containsMouse ? theme.bar : theme.window
                SiteIcon {
                    id: suggestedIcon
                    anchors { left: parent.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    source: suggestion.modelData.icon ?? ""
                    url: suggestion.modelData.url
                }
                Column {
                    anchors { left: suggestedIcon.right; right: note.left; margins: 8
                              verticalCenter: parent.verticalCenter }
                    Text {
                        width: parent.width
                        text: suggestion.modelData.title || suggestion.modelData.url
                        textFormat: Text.PlainText
                        color: theme.text
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: suggestion.modelData.url
                        textFormat: Text.PlainText
                        color: theme.faint
                        font.pixelSize: Theme.small
                        elide: Text.ElideRight
                    }
                }
                Text {
                    id: note
                    anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                    width: Math.min(implicitWidth, parent.width * 0.4)
                    text: suggestion.modelData.note ?? ""
                    textFormat: Text.PlainText
                    color: theme.faint
                    elide: Text.ElideRight
                }
                MouseArea {
                    id: pointer
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: suggestions.open(suggestion.modelData)
                }
            }
        }
    }

    Chooser {
        id: chooser
        readonly property var upload: page.questions.find(
            question => question.tab === host.tabId && question.kind === "file")
        // Which request is showing. Another one starts the chooser afresh.
        readonly property string request: host.savingDownload ? "save " + host.saving
            : upload ? "open " + upload.number : ""
        anchors.fill: pane
        visible: request !== ""
        saves: host.savingDownload !== undefined
        multiple: upload?.multiple ?? false
        title: saves ? "Save as"
            : `${upload?.site || "This page"} wants ${multiple ? "files" : "a file"}.`
        exists: path => page.isFile(path)
        isFolder: path => page.isFolder(path)
        list: path => page.entries(path)
        onRequestChanged: {
            // Later, because Save as's Cancel brings the download's question back.
            if (!request) return Qt.callLater(() => {
                if (!download.visible && !address.activeFocus && !findText.activeFocus) host.focusPage()
            })
            // Not `saves`, which may not have followed the request yet.
            const entry = host.savingDownload
            if (entry) start(entry.folder, entry.name)
            else start(decodeURIComponent(StandardPaths.writableLocation(StandardPaths.HomeLocation)
                                          .toString().replace("file://", "")), "")
        }
        onChosen: paths => {
            if (saves) {
                page.commandAddOns({ command: "saveDownload", id: host.saving, path: paths[0] })
                host.saving = 0
            } else {
                page.commandAddOns({ command: "answerQuestion", number: upload.number,
                                     files: paths })
            }
        }
        // Leaving Save as returns to the download's question.
        onCanceled: {
            if (saves) host.saving = 0
            else page.commandAddOns({ command: "answerQuestion", number: upload.number })
        }
    }

    // A download waits for the user. One at a time, in the order they started.
    Dialog {
        id: download
        palette: host.palette
        readonly property var asked: host.savingDownload ? undefined
            : page.downloads.find(download => download.state === "asking")
        readonly property real number: asked?.id ?? 0
        // Keep the text while the dialog closes.
        property var shown: ({})
        anchors.centerIn: parent
        width: Math.min(Theme.px(420), parent.width - 40)
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        title: "Save this file?"
        // A click meant for the page must not save a file that was just offered.
        onNumberChanged: {
            close()
            if (!number) return
            shown = asked
            wait.restart()
            open()
        }
        onOpened: fileName.forceActiveFocus()
        onRejected: page.commandAddOns({ command: "cancelDownload", id: shown.id })
        // Save as closes it for the chooser, which then has the focus.
        onClosed: if (!chooser.visible) host.focusPage()
        Timer { id: wait; interval: 1000 }
        Column {
            width: parent.width
            spacing: 8
            Label {
                id: fileName
                width: parent.width
                text: download.shown.name ?? ""
                textFormat: Text.PlainText
                // The end of a long name says what kind of file it is.
                elide: Text.ElideMiddle
                font.bold: true
            }
            // A long name loses its start, so the part that says whose site it is stays.
            Label {
                width: parent.width
                text: "From " + (download.shown.site || "this page")
                textFormat: Text.PlainText
                elide: Text.ElideLeft
            }
            Label {
                visible: download.shown.size >= 0
                text: download.shown.size >= 0 ? host.bytes(download.shown.size) : ""
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                enabled: !wait.running
                text: "Save as…"
                DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
                onClicked: host.saving = download.shown.id
            }
            Button {
                enabled: !wait.running
                text: "Save"
                DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
                onClicked: page.commandAddOns({ command: "saveDownload", id: download.shown.id })
            }
        }
    }

    Shortcuts {
        id: shortcuts
        palette: host.palette
        actions: host.actions
        page: page
        onClosed: host.focusPage()
    }

    CommandPalette {
        id: commander
        palette: host.palette
        host: host
    }

    Dialog {
        id: downloads
        palette: host.palette
        anchors.centerIn: parent
        width: Math.min(Theme.px(520), parent.width - 40)
        height: Math.min(420, parent.height - 40)
        modal: true
        focus: true
        title: "Downloads"
        onClosed: host.focusPage()
        ListView {
            anchors.fill: parent
            clip: true
            spacing: 12
            // Not the list itself, which would be made again at every step of a download.
            model: host.downloaded.length
            delegate: Row {
                id: entry
                required property int index
                readonly property var file: host.downloaded[index] ?? ({})
                width: ListView.view.width
                spacing: 8
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - act.width - 8
                    Label {
                        width: parent.width
                        text: entry.file.name ?? ""
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                    }
                    Label {
                        width: parent.width
                        text: entry.file.state === "running"
                              ? host.bytes(entry.file.received)
                                + (entry.file.size > 0 ? " of " + host.bytes(entry.file.size) : "")
                              : ({ done: "Saved", failed: "Failed",
                                   cancelled: "Cancelled" })[entry.file.state] ?? ""
                        textFormat: Text.PlainText
                        font.pixelSize: Theme.small
                        elide: Text.ElideRight
                    }
                }
                Button {
                    id: act
                    width: Theme.px(110)
                    opacity: entry.file.state === "running" || entry.file.state === "done" ? 1 : 0
                    enabled: opacity > 0
                    text: entry.file.state === "done" ? "Open folder" : "Cancel"
                    onClicked: {
                        if (entry.file.state === "done") page.showInFolder(entry.file.path)
                        else page.commandAddOns({ command: "cancelDownload", id: entry.file.id })
                    }
                }
            }
            Label {
                visible: parent.count === 0
                text: "Nothing has been downloaded since Foxcult started."
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Close"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
    }

    // The entries of the page's context menu, the browser's own and those of add-ons.
    component AddOnEntry: MenuItem {
        id: addOnEntry
        contentItem: Label {
            leftPadding: addOnEntry.checkable ? addOnEntry.indicator.width + 6 : 0
            rightPadding: addOnEntry.subMenu ? 20 : 0
            text: addOnEntry.text
            textFormat: Text.PlainText
            // The palette greys the text of a disabled entry.
            color: addOnEntry.palette.windowText
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
    }
    component AddOnMenu: Menu {
        id: addOnMenu
        delegate: AddOnEntry {}
        // Objects without a parent are garbage-collected, and addMenu() does not give them one.
        // An entry has a function to call, or is an add-on's and has its number.
        function fill(entries) {
            for (const { entry, kind, text, enabled, checkable, checked, entries: inner,
                         choose } of entries) {
                if (kind === "menuseparator") {
                    addItem(separators.createObject(addOnMenu.contentItem))
                } else if (kind === "menu") {
                    const child = submenus.createObject(addOnMenu, { title: text, enabled })
                    child.fill(inner)
                    addMenu(child)
                } else {
                    const item = items.createObject(addOnMenu.contentItem,
                        { text, enabled, checkable: !!checkable, checked: !!checked })
                    item.triggered.connect(choose ?? (() => page.commandAddOns({ command: "chooseMenu",
                                                                                  entry })))
                    addItem(item)
                }
            }
        }
    }
    Component { id: items; AddOnEntry {} }
    Component { id: separators; MenuSeparator {} }
    Component { id: submenus; AddOnMenu {} }
    AddOnMenu {
        id: menu
        palette: host.palette
        modal: true
        dim: false
        onClosed: {
            host.focusPage()
            page.commandAddOns({ command: "closeMenu" })
        }
        function show(clicked) {
            if (clicked.tab !== host.tabId) return
            while (count) {
                const child = menuAt(0)
                if (child) removeMenu(child)
                else removeItem(itemAt(0))
            }
            const entries = own(clicked)
            if (entries.length && clicked.entries.length) entries.push({ kind: "menuseparator" })
            fill([...entries, ...clicked.entries])
            popup()
        }
        // The browser's own entries for what was clicked. Menu.sys.mjs keeps the addresses and
        // the text, so these only say what to do with them.
        function own({ menu: number, tab, link, image, field, selection, save }) {
            const item = (text, choose, enabled = true) =>
                ({ kind: "menuitem", text, choose, enabled: !!enabled })
            const act = (action, details = {}) => () => page.commandAddOns(
                Object.assign({ command: "menuAction", menu: number, action }, details))
            const sections = []
            if (link) {
                const others = host.spaces.filter(space => !space.missing && !space.archived
                    && space.container !== host.space.container)
                sections.push([
                    ...link.web ? [item("Open link in new tab", act("openLink"),
                                        !host.space.missing),
                        { kind: "menu", text: "Open link in", enabled: others.length > 0,
                          entries: others.map(({ name, container }) =>
                              item(name, act("openLink", { container, active: true }))) }] : [],
                    item("Copy link", act("copyLink")),
                    ...link.web ? [item("Save link…", act("saveLink"))] : []])
            }
            if (image) sections.push([
                item("Open image in new tab", act("openImage"), image.web && !host.space.missing),
                item("Copy image", act("copyImage"), image.copy),
                item("Save image…", act("saveImage"), image.save)])
            if (field) sections.push([
                ...[["Undo", "undo"], ["Cut", "cut"], ["Copy", "copy"], ["Paste", "paste"],
                    ["Select all", "selectAll"]].map(([text, edit]) =>
                        item(text, act("edit", { edit }), field[edit]))])
            if (selection) {
                const short = selection.length > 24 ? selection.slice(0, 24).trim() + "…" : selection
                sections.push([
                    ...field ? [] : [item("Copy", act("copyText"))],
                    item(`Search for “${short}”`, act("search"), !host.space.missing)])
            }
            if (!sections.length) sections.push([
                item("Back", () => page.back(tab), host.selected?.canGoBack),
                item("Forward", () => page.forward(tab), host.selected?.canGoForward),
                item("Reload", () => page.reload(tab)),
                item("Save page…", act("savePage"), save)])
            // QML's JavaScript has no flatMap().
            return sections.reduce((all, section) => all.length
                ? all.concat({ kind: "menuseparator" }, section) : section, [])
        }
    }

    // The half whose page asks to be left.
    Half {
        id: leaving
        second: host.split?.right === page.leavePrompt.tab
    }

    // A page with unsaved input asks before its tab closes or moves on.
    Dialog {
        id: leave
        palette: host.palette
        // Over its own half, which may be the other one, or else over the window.
        parent: host.split && [host.split.left, host.split.right].includes(page.leavePrompt.tab)
            ? leaving : host.contentItem
        anchors.centerIn: parent
        width: Math.min(Theme.px(420), parent.width - 12)
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        title: "Leave this page?"
        // Two halves can be on the same site, but the name still tells whose text this is.
        readonly property var asking: page.tabs.find(tab => tab.id === page.leavePrompt.tab)
        Column {
            width: parent.width
            spacing: 8
            // A long name loses its start, so the part that says whose site it is stays.
            Label {
                width: parent.width
                text: leave.asking?.url.split(/[\/?#]/)[2] ?? "This page"
                textFormat: Text.PlainText
                font.bold: true
                elide: Text.ElideLeft
            }
            Label {
                width: parent.width
                text: page.leavePrompt.text ?? ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
        }
        footer: DialogButtonBox {
            Button {
                text: page.leavePrompt.stay || "Stay"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                text: page.leavePrompt.leave || "Leave"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
        onAccepted: page.answerLeavePrompt(true)
        onRejected: page.answerLeavePrompt(false)
        onClosed: host.focusPage()
    }

    Dialog {
        id: addOns
        palette: host.palette
        readonly property var prompts: page.addOns.prompts ?? []
        // These wait here until the user looks. Other questions open by themselves.
        readonly property var updates: prompts.filter(prompt => prompt.kind === "update")
        anchors.centerIn: parent
        width: Math.min(Theme.px(520), parent.width - 40)
        height: Math.min(480, parent.height - 40)
        modal: true
        focus: true
        title: "Add-ons"
        onClosed: host.focusPage()
        ListView {
            anchors.fill: parent
            clip: true
            spacing: 12
            model: page.addOns.addons ?? []
            delegate: Row {
                id: addOn
                required property var modelData
                readonly property var update: addOns.updates.find(prompt => prompt.id === modelData.id)
                width: ListView.view.width
                spacing: 8
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - toggleAddOn.width - removeAddOn.width - 16
                           - (review.visible ? review.width + 8 : 0)
                    Label {
                        width: parent.width
                        text: addOn.modelData.name
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                    }
                    Label {
                        width: parent.width
                        text: `${addOn.modelData.version} · `
                              + (addOn.modelData.problem || (addOn.modelData.active ? "On" : "Off"))
                        textFormat: Text.PlainText
                        font.pixelSize: Theme.small
                        elide: Text.ElideRight
                    }
                }
                Button {
                    id: review
                    visible: addOn.update !== undefined
                    text: "Review update"
                    onClicked: question.reviewing = addOn.update.prompt
                }
                Switch {
                    id: toggleAddOn
                    checked: addOn.modelData.active
                    enabled: addOn.modelData.canToggle
                    Accessible.name: "Turn on " + addOn.modelData.name
                    onToggled: page.commandAddOns({ command: "enable", id: addOn.modelData.id, on: checked })
                }
                Button {
                    id: removeAddOn
                    text: "Remove"
                    enabled: addOn.modelData.canRemove
                    onClicked: {
                        removal.addOn = addOn.modelData
                        removal.open()
                    }
                }
            }
            Label {
                visible: parent.count === 0
                text: "No add-ons are installed."
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Find add-ons"
                DialogButtonBox.buttonRole: DialogButtonBox.ActionRole
                onClicked: {
                    addOns.close()
                    page.newTab(host.space.missing ? 0 : host.space.container,
                                "https://addons.mozilla.org/firefox/extensions/")
                }
            }
            Button {
                text: "Close"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
    }

    // Asks for the Space of each address that Foxcult was asked to open, before it is loaded.
    // A rule for its host answers instead.
    Dialog {
        id: linkPicker
        palette: host.palette
        readonly property var choices: host.spaces.filter(
            space => !space.missing && !space.archived)
        // The Space that a rule names for the waiting address, if that Space is still known.
        readonly property var rule: page.rules.find(rule => rule.host === page.linkHost(page.link))
        readonly property var ruled: host.spaces.find(space => space.container === rule?.container)
        // Whether this address has been through the question about its rule's Space.
        property bool offered: false
        // Not over another dialog or menu, whose typing it would take. A rule waits until Gecko has
        // said whether its Space's container is still there.
        readonly property bool due: page.link !== "" && host.tabId > 0 && page.popup === ""
                                    && !visible && !host.covered()
                                    && !(offer.waiting && !offer.essential)
                                    && (!ruled || page.containersKnown)
        // The field that was being typed in, which gets the keys back.
        property Item field
        // Later, so that whatever just closed is gone.
        onDueChanged: if (due) Qt.callLater(respond)
        Connections {
            target: page
            // The next address, which may be due just as the one before it was.
            function onLinkChanged() {
                linkPicker.offered = false
                Qt.callLater(linkPicker.respond)
            }
        }
        function respond() {
            if (!due) return
            if (!ruled || offered) {
                field = host.activeFocusItem instanceof TextInput ? host.activeFocusItem : null
                open()
            } else if (ruled.missing || ruled.archived) {
                offered = true
                offer.show("", ruled)
            } else {
                page.openLink(ruled.container)
                page.dropLink()
            }
        }
        // Also when a dialog above it closes.
        onActiveFocusChanged: if (activeFocus) steady.restart()
        // Someone typing or clicking when this appears must not answer it by accident. So it
        // answers only after a second without keys.
        function choose(container) {
            if (steady.running) return steady.restart()
            if (always.checked) page.setRule(page.linkHost(page.link), container)
            page.openLink(container)
            steady.restart()
            close()
        }
        // Early keys do nothing but start the second again.
        function early(event) {
            if (!steady.running) return
            steady.restart()
            event.accepted = true
        }
        Timer { id: steady; interval: 1000 }
        // Another launch brings the window to the front with its address.
        Connections {
            target: host
            function onActiveChanged() { if (host.active) steady.restart() }
            function onSpaceChanged() { if (steady.running) choice.start() }
        }
        anchors.centerIn: parent
        width: Math.min(Theme.px(420), parent.width - 40)
        modal: true
        focus: true
        closePolicy: steady.running ? Popup.NoAutoClose : Popup.CloseOnEscape
        title: "Open this link in"
        onAboutToShow: always.checked = false
        onOpened: {
            steady.restart()
            choice.start()
            choice.forceActiveFocus()
        }
        onClosed: {
            page.dropLink()
            if (field?.visible) field.forceActiveFocus()
            else host.focusPage()
        }
        Column {
            width: parent.width
            spacing: 12
            Label {
                width: parent.width
                // The host, which the end of a long address or name in front of it could hide.
                text: page.linkHost(page.link)
                textFormat: Text.PlainText
                elide: Text.ElideLeft
                font.bold: true
            }
            Label {
                width: parent.width
                text: page.link
                textFormat: Text.PlainText
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 3
                elide: Text.ElideRight
            }
            ListView {
                id: choice
                width: parent.width
                height: Math.min(contentHeight, 240)
                clip: true
                model: linkPicker.choices
                // On the current Space, also after the choices change.
                onModelChanged: start()
                function start() {
                    currentIndex = Math.max(0, model.findIndex(
                        space => space.container === host.space.container))
                }
                // Early keys do not move the choice either.
                Keys.onPressed: event => linkPicker.early(event)
                KeyNavigation.tab: always
                Keys.onReturnPressed: linkPicker.choose(model[currentIndex].container)
                Keys.onEnterPressed: linkPicker.choose(model[currentIndex].container)
                delegate: ItemDelegate {
                    id: destination
                    required property var modelData
                    width: ListView.view.width
                    text: host.plain(modelData.name)
                    highlighted: ListView.isCurrentItem
                    enabled: !steady.running
                    focusPolicy: Qt.NoFocus
                    onClicked: linkPicker.choose(modelData.container)
                    Rectangle {
                        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
                        width: 3
                        color: host.colors[destination.modelData.color] ?? "transparent"
                    }
                }
            }
            CheckBox {
                id: always
                width: parent.width
                // Not disabled while early, which would take the keys from it.
                opacity: steady.running ? 0.5 : 1
                focusPolicy: Qt.TabFocus
                // Shortened at the left, so that the end of the host shows.
                TextMetrics {
                    id: ruleHost
                    font: always.font
                    text: page.linkHost(page.link)
                    elide: Qt.ElideLeft
                    elideWidth: Math.max(0, always.width - 180)
                }
                text: `Always open ${host.plain(ruleHost.elidedText)} here`
                onToggled: if (steady.running) {
                    checked = !checked
                    steady.restart()
                }
                Keys.onPressed: event => linkPicker.early(event)
                Keys.onReturnPressed: linkPicker.choose(choice.model[choice.currentIndex].container)
                Keys.onEnterPressed: linkPicker.choose(choice.model[choice.currentIndex].container)
                KeyNavigation.backtab: choice
            }
        }
        footer: DialogButtonBox {
            Button {
                enabled: !steady.running
                KeyNavigation.tab: choice
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
    }

    // The rules for links from other programs, which the user can change or remove here.
    Dialog {
        id: siteRules
        palette: host.palette
        anchors.centerIn: parent
        width: Math.min(Theme.px(520), parent.width - 40)
        height: Math.min(420, parent.height - 40)
        modal: true
        focus: true
        title: "Links from other programs"
        onOpened: {
            const first = ruleList.itemAtIndex(0)
            if (first) first.place.forceActiveFocus(Qt.TabFocusReason)
        }
        onClosed: host.focusPage()
        // The rows are made again, so the keys go to the one that took the removed one's place.
        function remove(at) {
            page.removeRule(page.rules[at].host)
            ruleList.forceLayout()
            const next = Math.min(at, ruleList.count - 1)
            if (next < 0) return ruleList.forceActiveFocus()
            ruleList.positionViewAtIndex(next, ListView.Contain)
            ruleList.itemAtIndex(next).place.forceActiveFocus(Qt.TabFocusReason)
        }
        ListView {
            id: ruleList
            anchors.fill: parent
            clip: true
            spacing: 6
            // Not the rules themselves, which would make the rows again at every change.
            model: page.rules.length
            delegate: Row {
                id: ruleRow
                required property int index
                readonly property var rule: page.rules[index] ?? ({})
                // The Spaces that can be chosen, and the rule's own as it is.
                readonly property var options: {
                    const found = host.spaces.filter(space => !space.missing && !space.archived
                                                              || space.container === rule.container)
                    if (!found.some(space => space.container === rule.container))
                        found.push({ name: "A Space that is gone", container: rule.container })
                    return found.map(space => ({
                        name: host.plain(space.name + (space.missing ? " (missing)"
                                                       : space.archived ? " (archived)" : "")),
                        container: space.container }))
                }
                property alias place: rulePlace
                width: ListView.view.width
                spacing: 8
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - rulePlace.width - removeRule.width - 16
                    text: ruleRow.rule.host ?? ""
                    textFormat: Text.PlainText
                    elide: Text.ElideLeft
                }
                ComboBox {
                    id: rulePlace
                    width: Theme.px(180)
                    textRole: "name"
                    displayText: currentText.replace(/&&/g, "&")
                    Accessible.name: `Space for ${ruleRow.rule.host}`
                    model: ruleRow.options
                    function show() {
                        currentIndex = ruleRow.options.findIndex(
                            option => option.container === ruleRow.rule.container)
                    }
                    onModelChanged: show()
                    Component.onCompleted: show()
                    onActivated: index => page.setRule(ruleRow.rule.host,
                                                       ruleRow.options[index].container)
                }
                Button {
                    id: removeRule
                    width: Theme.px(90)
                    text: "Remove"
                    Accessible.name: `Remove the rule for ${ruleRow.rule.host}`
                    onClicked: siteRules.remove(ruleRow.index)
                }
            }
            Label {
                visible: parent.count === 0
                width: ruleList.width
                text: "No site has a rule. To make one, tick “Always open … here” when Foxcult "
                      + "asks where to open a link."
                wrapMode: Text.Wrap
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Close"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
    }

    // Programs that want to use tabs, and those that the user lets use them.
    Agents {
        id: agents
        on: page.agentAccess
        tabs: page.tabs
        spaces: page.spaces
        rules: page.rules
        essentials: page.essentials
        leavePrompt: page.leavePrompt
        // What the user types must not land in another page, and a video keeps the screen.
        onLook: busy = host.covered() || chooser.visible || picking.open || page.popup !== ""
                       || address.activeFocus || findText.activeFocus || page.typing() || host.filled
                       || page.dialogs.some(dialog => dialog.tab === host.tabId)
        onEngineWanted: command => page.commandAddOns(Object.assign({ command: "agent" }, command))
        onFocusWanted: tab => page.selectTab(tab)
        onCloseWanted: tab => page.closeTab(tab)
    }

    // Asks what the first of those programs may use.
    Dialog {
        id: agentRequest
        palette: host.palette
        readonly property var first: agents.requests[0]
        // The program that this is about, and what the user can choose for it.
        property var asking: ({})
        property var options: []
        readonly property bool due: first !== undefined && host.tabId > 0 && page.popup === ""
                                    && !visible && !host.covered()
        property Item field // As in linkPicker.
        onDueChanged: if (due) Qt.callLater(show)
        onFirstChanged: if (visible && first?.number !== asking.number) close()
        function show() {
            if (!due) return
            asking = first
            const { id, container, title, url } = host.selected
            options = [{ name: "Only this tab: " + (title || url), tab: id, container },
                       ...host.spaces.filter(space => !space.missing && !space.archived).map(space => ({
                           name: "All tabs in " + space.name, tab: 0, container: space.container }))]
            field = host.activeFocusItem instanceof TextInput ? host.activeFocusItem : null
            open()
        }
        // Someone typing or clicking when this appears must not answer it by accident.
        function early(event) {
            if (!still.running) return
            still.restart()
            event.accepted = true
        }
        function allow() {
            const { tab, container } = options[scope.currentIndex]
            agents.allow(asking.number, tab, container)
        }
        Timer { id: still; interval: 1000 }
        Connections {
            target: host
            function onActiveChanged() { if (host.active) still.restart() }
        }
        onActiveFocusChanged: if (activeFocus) still.restart()
        anchors.centerIn: parent
        width: Math.min(Theme.px(420), parent.width - 40)
        modal: true
        focus: true
        closePolicy: still.running ? Popup.NoAutoClose : Popup.CloseOnEscape
        title: "Let this program use tabs?"
        onOpened: {
            still.restart()
            scope.currentIndex = 0
            scope.forceActiveFocus()
        }
        onAccepted: allow()
        onClosed: {
            agents.refuse(asking.number) // Unless it has its answer.
            if (field?.visible) field.forceActiveFocus()
            else host.focusPage()
        }
        Column {
            width: parent.width
            spacing: 12
            Label {
                width: parent.width
                text: agentRequest.asking.name ?? ""
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.bold: true
            }
            Label {
                width: parent.width
                text: "Started by " + (agentRequest.asking.startedBy || "an unknown program")
                textFormat: Text.PlainText
                elide: Text.ElideLeft
            }
            Label {
                width: parent.width
                text: "It sees their titles and addresses, and can open, change and close them, "
                      + "until you revoke that or it ends."
                wrapMode: Text.Wrap
            }
            ListView {
                id: scope
                width: parent.width
                height: Math.min(contentHeight, 200)
                clip: true
                model: agentRequest.options
                Keys.onPressed: event => agentRequest.early(event)
                Keys.onReturnPressed: event => { if (!still.running) agentRequest.allow()
                                                 else agentRequest.early(event) }
                Keys.onEnterPressed: event => { if (!still.running) agentRequest.allow()
                                                else agentRequest.early(event) }
                delegate: ItemDelegate {
                    required property int index
                    required property var modelData
                    width: ListView.view.width
                    text: host.plain(modelData.name)
                    highlighted: ListView.isCurrentItem
                    focusPolicy: Qt.NoFocus
                    onClicked: ListView.view.currentIndex = index
                }
            }
        }
        footer: DialogButtonBox {
            Button {
                enabled: !still.running
                text: "Do not allow"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                enabled: !still.running
                text: "Allow"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }

    // Whether programs may ask, and what each one sees now.
    Dialog {
        id: agentAccess
        palette: host.palette
        anchors.centerIn: parent
        width: Math.min(Theme.px(520), parent.width - 40)
        height: Math.min(420, parent.height - 40)
        modal: true
        focus: true
        title: "Agent access"
        onOpened: mayAsk.forceActiveFocus(Qt.TabFocusReason)
        onClosed: host.focusPage()
        Column {
            id: agentSwitch
            width: parent.width
            spacing: 8
            CheckBox {
                id: mayAsk
                width: parent.width
                text: "Programs on this computer may ask for tabs"
                checked: page.agentAccess
                onToggled: page.agentAccess = checked
            }
            Label {
                width: parent.width
                visible: agents.problem !== ""
                text: "This does not work now: " + agents.problem
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
            Label {
                width: parent.width
                text: "Foxcult asks you about each program, such as foxcultctl. It sees nothing before "
                      + "you allow it."
                wrapMode: Text.Wrap
            }
        }
        ListView {
            id: grantList
            anchors { left: parent.left; right: parent.right; top: agentSwitch.bottom; topMargin: 12
                      bottom: parent.bottom }
            clip: true
            spacing: 6
            model: agents.grants
            delegate: Row {
                id: grantRow
                required property var modelData
                readonly property var tab: page.tabs.find(tab => tab.id === modelData.tab)
                width: ListView.view.width
                spacing: 8
                Column {
                    width: parent.width - revoke.width - 8
                    Label {
                        width: parent.width
                        text: grantRow.modelData.name
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        font.bold: true
                    }
                    Label {
                        width: parent.width
                        text: grantRow.tab
                              ? `Uses the tab ${grantRow.tab.title || grantRow.tab.url}`
                              : "Uses all tabs in " + (host.spaces.find(
                                  space => space.container === grantRow.modelData.container)?.name ?? "")
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                    }
                }
                Button {
                    id: revoke
                    width: Theme.px(90)
                    text: "Revoke"
                    Accessible.name: `Revoke what ${grantRow.modelData.name} may use`
                    onClicked: agents.revoke(grantRow.modelData.number)
                }
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Close"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
    }

    // Names a new Space, or changes one. Its container, and so its logins, stay.
    Dialog {
        id: spaceEditor
        palette: host.palette
        property int container: 0
        property string color: ""
        function edit(space) {
            container = space.container
            color = space.color
            spaceName.text = space.name
            open()
        }
        anchors.centerIn: parent
        width: Math.min(Theme.px(360), parent.width - 40)
        modal: true
        focus: true
        title: container ? "Edit Space" : "New Space"
        onOpened: {
            spaceName.forceActiveFocus()
            spaceName.selectAll()
        }
        onClosed: host.focusPage()
        onAccepted: {
            if (container) page.editSpace(container, spaceName.text, color)
            else page.createSpace(spaceName.text, color)
        }
        Column {
            width: parent.width
            spacing: 12
            TextField {
                id: spaceName
                width: parent.width
                placeholderText: "Name"
                maximumLength: 64
                onAccepted: if (save.enabled) spaceEditor.accept()
            }
            Row {
                spacing: 5
                Repeater {
                    model: Object.keys(host.colors)
                    Button {
                        id: swatch
                        required property string modelData
                        width: 28
                        height: 28
                        checkable: true
                        checked: spaceEditor.color === modelData
                        // Tab reaches the colours, and a click leaves the name field focused.
                        focusPolicy: Qt.TabFocus
                        Accessible.name: modelData
                        onClicked: spaceEditor.color = modelData
                        background: Rectangle {
                            radius: 14
                            color: host.colors[swatch.modelData]
                            border.width: swatch.checked || swatch.visualFocus ? 3 : 0
                            border.color: theme.text
                        }
                    }
                }
            }
            // These act at once, also without Save.
            Row {
                visible: spaceEditor.container > 0
                spacing: 6
                Button {
                    text: "Move up"
                    onClicked: page.moveSpace(spaceEditor.container, -1)
                }
                Button {
                    text: "Move down"
                    onClicked: page.moveSpace(spaceEditor.container, 1)
                }
                Button {
                    text: "Archive"
                    onClicked: {
                        spaceEditor.close()
                        page.archiveSpace(spaceEditor.container, true)
                    }
                }
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                id: save
                text: spaceEditor.container ? "Save" : "Create"
                enabled: spaceName.text.trim() !== ""
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }

    Dialog {
        id: essentialEditor
        palette: host.palette
        property string essential
        property var tab // The tab that a new Essential is made from.
        function edit(site, from) {
            essential = site.id
            tab = from
            siteName.text = site.name
            siteAddress.text = site.url
            place.model = [{ name: "Opens in the current Space", container: -1 }, ...host.spaces
                .filter(space => !space.archived || space.container === site.container)
                .map(space => ({ name: "Always opens in " + space.name, container: space.container }))]
            place.currentIndex = Math.max(0, place.indexOfValue(site.container))
            offer.waiting = ""
            open()
        }
        anchors.centerIn: parent
        width: Math.min(Theme.px(360), parent.width - 40)
        modal: true
        focus: true
        title: essential ? "Edit Essential" : "New Essential"
        onOpened: {
            siteName.forceActiveFocus()
            siteName.selectAll()
        }
        onClosed: host.focusPage()
        onAccepted: {
            if (essential)
                page.editEssential(essential, siteName.text, siteAddress.text, place.currentValue)
            else page.addEssential(siteName.text, siteAddress.text, place.currentValue, tab)
        }
        Column {
            width: parent.width
            spacing: 12
            TextField {
                id: siteName
                width: parent.width
                placeholderText: "Name"
                maximumLength: 64
                onAccepted: if (keep.enabled) essentialEditor.accept()
            }
            TextField {
                id: siteAddress
                width: parent.width
                placeholderText: "https://example.com"
                onAccepted: if (keep.enabled) essentialEditor.accept()
            }
            ComboBox {
                id: place
                width: parent.width
                textRole: "name"
                valueRole: "container"
                delegate: ItemDelegate {
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    text: host.plain(modelData.name)
                    font.bold: place.currentIndex === index
                    highlighted: place.highlightedIndex === index
                }
            }
            // These act at once, also without Save.
            Row {
                visible: essentialEditor.essential !== ""
                spacing: 6
                Button {
                    text: "Move left"
                    onClicked: page.moveEssential(essentialEditor.essential, -1)
                }
                Button {
                    text: "Move right"
                    onClicked: page.moveEssential(essentialEditor.essential, 1)
                }
                Button {
                    text: "Remove"
                    onClicked: {
                        essentialEditor.close()
                        page.removeEssential(essentialEditor.essential)
                    }
                }
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                id: keep
                text: essentialEditor.essential ? "Save" : "Add"
                enabled: siteName.text.trim() !== ""
                         && page.webAddress(siteAddress.text.trim()).byteLength > 0
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }

    Dialog {
        id: layoutEditor
        palette: host.palette
        property int container: 0
        readonly property var layouts: page.spaces.find(
            space => space.container === container)?.layouts ?? []
        readonly property bool replaces: layouts.some(
            layout => layout.name === layoutName.text.trim())
        function edit(of) {
            container = of
            layoutName.text = ""
            open()
        }
        anchors.centerIn: parent
        width: Math.min(Theme.px(360), parent.width - 40)
        modal: true
        focus: true
        title: "Save layout"
        onOpened: layoutName.forceActiveFocus()
        onClosed: host.focusPage()
        onAccepted: page.saveLayout(container, layoutName.text)
        TextField {
            id: layoutName
            width: parent.width
            placeholderText: "Name"
            maximumLength: 64
            onAccepted: if (stored.enabled) layoutEditor.accept()
        }
        footer: DialogButtonBox {
            Button {
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                id: stored
                text: layoutEditor.replaces ? "Replace" : "Save"
                enabled: layoutName.text.trim() !== ""
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }

    // What a restored layout could not bring back.
    Dialog {
        id: layoutReport
        palette: host.palette
        property var titles: []
        Connections {
            target: page
            function onPagesNotRestored(titles) {
                layoutReport.titles = titles
                layoutReport.open()
            }
        }
        anchors.centerIn: parent
        width: Math.min(Theme.px(420), parent.width - 40)
        height: Math.min(implicitHeight, parent.height - 40)
        modal: true
        focus: true
        title: "Some pages could not be opened"
        onClosed: host.focusPage()
        ScrollView {
            anchors.fill: parent
            contentWidth: availableWidth
            Label {
                width: parent.width
                // Titles come from sites.
                text: layoutReport.titles.map(title => "• " + title).join("\n")
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Close"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
    }

    Dialog {
        id: groupEditor
        palette: host.palette
        property string group
        property var tab // The first tab of a new group.
        function edit(id, name, from) {
            group = id
            tab = from
            groupName.text = name
            open()
        }
        anchors.centerIn: parent
        width: Math.min(Theme.px(360), parent.width - 40)
        modal: true
        focus: true
        title: group ? "Rename group" : "New group"
        onOpened: {
            groupName.forceActiveFocus()
            groupName.selectAll()
        }
        onClosed: host.focusPage()
        onAccepted: {
            if (group) page.renameGroup(group, groupName.text)
            else page.createGroup(groupName.text, tab)
        }
        TextField {
            id: groupName
            width: parent.width
            placeholderText: "Name"
            maximumLength: 64
            onAccepted: if (named.enabled) groupEditor.accept()
        }
        footer: DialogButtonBox {
            Button {
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                id: named
                text: groupEditor.group ? "Save" : "Create"
                enabled: groupName.text.trim() !== ""
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }

    // What the user told Foxcult to remember for a site.
    Dialog {
        id: answers
        palette: host.palette
        property var site: ({})
        Connections {
            target: page
            function onAnswersListed(site) {
                if (site.tab !== host.tabId) return
                answers.site = site
                answers.open()
            }
        }
        anchors.centerIn: parent
        width: Math.min(Theme.px(420), parent.width - 40)
        modal: true
        focus: true
        title: "Site permissions"
        onClosed: host.focusPage()
        Column {
            width: parent.width
            spacing: 12
            Label {
                width: parent.width
                text: answers.site.answers?.length ? `Foxcult remembers your answers for ${answers.site.site}:`
                    : `Foxcult remembers no answers for ${answers.site.site}.`
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
            Repeater {
                model: answers.site.answers ?? []
                Row {
                    id: answer
                    required property var modelData
                    width: parent.width
                    spacing: 8
                    Label {
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - forget.width - 8
                        text: ({ location: "Know your location", notifications: "Show notifications",
                                 certificate: "Open without a valid certificate",
                                 window: "Open windows without a click" }[answer.modelData.kind]
                               ?? `Open ${answer.modelData.scheme}: links with another program`)
                              + (answer.modelData.yes ? ": allowed" : ": blocked")
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                    }
                    Button {
                        id: forget
                        text: "Forget"
                        onClicked: page.commandAddOns({ command: "forgetAnswer", tab: answers.site.tab,
                                                        type: answer.modelData.type })
                    }
                }
            }
        }
        footer: DialogButtonBox {
            Button {
                text: "Close"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
        }
    }

    // The Space of an Essential, or of a rule for the waiting link, cannot have tabs as it is.
    // Nothing loads until the user changes that.
    Dialog {
        id: offer
        palette: host.palette
        property string essential // Empty for the waiting link.
        property string waiting // What to open once the Space is back: the Essential or the link.
        property var space: ({})
        function show(id, own) {
            essential = id
            space = own
            waiting = ""
            open()
        }
        anchors.centerIn: parent
        width: Math.min(Theme.px(360), parent.width - 40)
        modal: true
        focus: true
        title: space.missing ? "Repair this Space?" : "Open this Space again?"
        onClosed: host.focusPage()
        onAccepted: {
            waiting = essential || "link"
            if (space.missing) page.repairSpace(space.container)
            if (space.archived) page.archiveSpace(space.container, false)
        }
        Connections {
            target: page
            function onSpacesChanged() {
                if (!offer.waiting) return
                const container = offer.space.container
                if (offer.essential) {
                    if (page.openEssential(offer.waiting, container)) offer.waiting = ""
                } else if (page.spaces.some(space => space.container === container
                                                     && !space.missing && !space.archived)) {
                    page.openLink(container)
                    offer.waiting = ""
                    page.dropLink()
                }
            }
        }
        Label {
            width: parent.width
            text: offer.space.missing
                  ? `The site opens in ${offer.space.name}, whose container is missing.`
                  : `The site opens in ${offer.space.name}, which is archived.`
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        footer: DialogButtonBox {
            Button {
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                text: offer.space.missing ? "Repair" : "Open"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
    }

    Dialog {
        id: removal
        palette: host.palette
        property var addOn: ({})
        anchors.centerIn: parent
        width: Math.min(Theme.px(420), parent.width - 40)
        modal: true
        focus: true
        title: "Remove this add-on?"
        Label {
            width: parent.width
            text: `${removal.addOn.name} and everything it saved here will be deleted.`
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        footer: DialogButtonBox {
            Button {
                text: "Cancel"
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                text: "Remove"
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
        onAccepted: page.commandAddOns({ command: "remove", id: addOn.id })
    }

    // An add-on wants to be installed or wants more permissions.
    Dialog {
        id: question
        palette: host.palette
        property int reviewing: 0
        readonly property var prompt: addOns.prompts.find(
            prompt => prompt.kind !== "update" || prompt.prompt === reviewing)
        readonly property int number: prompt?.prompt ?? 0
        // Keep the text while the dialog closes.
        property var shown: ({})
        anchors.centerIn: parent
        width: Math.min(Theme.px(460), parent.width - 40)
        height: Math.min(implicitHeight, parent.height - 40)
        modal: true
        focus: true
        closePolicy: Popup.CloseOnEscape
        // Someone typing or clicking when this appears must not accept it by accident. So the
        // button waits, and the text has the focus. Qt would give it to the accept button.
        onNumberChanged: {
            close()
            if (!number) return
            shown = prompt
            ready.restart()
            open()
        }
        onOpened: scroll.forceActiveFocus()
        Timer { id: ready; interval: 1000 }
        ScrollView {
            id: scroll
            anchors.fill: parent
            contentWidth: availableWidth
            Column {
                width: scroll.availableWidth
                spacing: 10
                component Line: Label {
                    width: parent.width
                    visible: text !== ""
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                }
                Line {
                    text: question.shown.text ?? ""
                    font.bold: true
                }
                Line {
                    text: question.shown.site
                          ? `It comes from ${question.shown.site}. Add it only if you trust that site.` : ""
                }
                Line {
                    text: question.shown.permissions?.length ? "It will be able to:" : ""
                }
                Repeater {
                    model: question.shown.permissions ?? []
                    Line {
                        required property string modelData
                        text: "• " + modelData
                    }
                }
                Line { text: question.shown.data ?? "" }
            }
        }
        footer: DialogButtonBox {
            Button {
                visible: !!question.shown.cancel
                text: question.shown.cancel ?? ""
                DialogButtonBox.buttonRole: DialogButtonBox.RejectRole
            }
            Button {
                enabled: !ready.running
                text: question.shown.accept ?? ""
                DialogButtonBox.buttonRole: DialogButtonBox.AcceptRole
            }
        }
        onAccepted: page.commandAddOns({ command: "answer", prompt: shown.prompt, accept: true })
        onRejected: page.commandAddOns({ command: "answer", prompt: shown.prompt, accept: false })
        onClosed: if (!addOns.visible) host.focusPage()
    }
}
