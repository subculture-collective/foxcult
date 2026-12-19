const names = ["Work", "Personal"]

// Pin actual store IDs. A replacement with the same name must not inherit
// a Space after the user removes the original container.
async function loadSpaces() {
    const { spaces } = await browser.storage.local.get("spaces")
    if (spaces) return spaces
    const identities = await browser.contextualIdentities.query({})
    const mapping = {}
    for (const name of names) {
        const identity = identities.find(item => item.name === name)
            || await browser.contextualIdentities.create({
                name, color: name === "Work" ? "orange" : "blue",
                icon: name === "Work" ? "briefcase" : "fingerprint"
            })
        mapping[name] = identity.cookieStoreId
    }
    await browser.storage.local.set({ spaces: mapping })
    return mapping
}

async function start() {
    const windows = await browser.windows.getAll({ windowTypes: ["normal"] })
    if (windows.length !== 1 || windows[0].incognito)
        return

    const windowId = windows[0].id
    const spaces = await loadSpaces()
    let retry
    let session
    function connect() {
        session = attach(windowId, spaces, () => {
            retry = setTimeout(connect, 3000)
        })
        return session.ready
    }

    function closed(id) {
        if (id !== windowId) return
        browser.windows.onRemoved.removeListener(closed)
        if (retry) clearTimeout(retry)
        session.close()
    }
    browser.windows.onRemoved.addListener(closed)
    await connect()
}

// Each port owns its listeners, pending commands and snapshot revision.
function attach(windowId, spaces, reconnect) {
    const port = browser.runtime.connectNative("omafoxx")
    const tabs = browser.tabs
    // Firefox may still return a closing tab during its removal animation.
    const closing = new Set()
    let revision = 0
    let stopped = false
    let marked = false

    async function refresh() {
        const request = ++revision
        const [list, identities] = await Promise.all([
            tabs.query({ windowId }), browser.contextualIdentities.query({})
        ])
        if (stopped || request !== revision) return
        const missing = names.filter(name =>
            !identities.some(item => item.cookieStoreId === spaces[name]))
        for (const id of closing)
            if (!list.some(tab => tab.id === id)) closing.delete(id)
        const rows = list.filter(tab => tab.windowId === windowId && !closing.has(tab.id))
            .sort((a, b) => a.index - b.index)
            .map(tab => [
                tab.id,
                Array.from(tab.title || "").slice(0, 256).join("").replace(/[\x00-\x1f\x7f-\x9f]/g, " "),
                tab.url || "",
                tab.active,
                names.find(name => spaces[name] === tab.cookieStoreId) || "Unassigned"
            ])
        if (rows.filter(row => row[3]).length === 1) {
            port.postMessage(["tabs", windowId, rows, missing])
            if (!marked) {
                marked = true
                await browser.windows.update(windowId, { titlePreface: "Omafoxx — " })
            }
        }
    }

    async function command(message) {
        if (stopped || !Array.isArray(message)) return
        const [action, owner, id, value] = message
        if (message.length !== (action === "navigate" || action === "create" ? 4 : 3)) return
        if (owner !== windowId || !Number.isInteger(id)) return
        try {
            if (action === "create" && id === -1) {
                // Omitting the URL makes Firefox select its own address bar.
                const url = "about:blank"
                if (value === "Unassigned") return await tabs.create({ windowId, url })
                if (!names.includes(value)) return
                const cookieStoreId = spaces[value]
                const identity = await browser.contextualIdentities.get(cookieStoreId)
                if (stopped || !cookieStoreId || identity.cookieStoreId !== cookieStoreId) return
                return await tabs.create({ windowId, url, cookieStoreId })
            }
            if (!["select", "close", "navigate", "back", "forward", "reload"].includes(action)) return
            const tab = await tabs.get(id)
            if (stopped || tab.windowId !== windowId) return
            if (action === "select") await tabs.update(id, { active: true })
            else if (action === "close") await tabs.remove(id)
            else if (tab.active) {
                if (action === "back") await tabs.goBack(id)
                if (action === "forward") await tabs.goForward(id)
                if (action === "reload") await tabs.reload(id)
                if (action === "navigate" && typeof value === "string") {
                    const target = new URL(value)
                    if (["https:", "http:"].includes(target.protocol))
                        await tabs.update(id, { url: target.href })
                }
            }
        } catch {
            // A tab may disappear between lookup and action. Never retarget.
            if (!stopped) await refresh()
        }
    }

    const changes = [
        [browser.contextualIdentities.onRemoved, () => windowId],
        [tabs.onCreated, tab => tab.windowId],
        [tabs.onActivated, info => info.windowId],
        [tabs.onUpdated, (_, change, tab) =>
            ("url" in change || "title" in change) && tab.windowId],
        [tabs.onMoved, (_, info) => info.windowId],
        [tabs.onRemoved, (_, info) => info.windowId],
        [tabs.onAttached, (_, info) => info.newWindowId],
        [tabs.onDetached, (_, info) => info.oldWindowId]
    ].map(([event, owner]) => [event, (...args) => {
        if (owner(...args) !== windowId) return
        if (event === tabs.onRemoved) closing.add(args[0])
        refresh()
    }])

    function stop() {
        if (stopped) return
        stopped = true
        for (const [event, fn] of changes) event.removeListener(fn)
        port.onMessage.removeListener(command)
        port.onDisconnect.removeListener(disconnected)
    }
    function disconnected() {
        stop()
        if (marked) browser.windows.update(windowId, { titlePreface: "" })
        reconnect()
    }
    port.onDisconnect.addListener(disconnected)
    port.onMessage.addListener(command)
    for (const [event, fn] of changes) event.addListener(fn)
    return {
        ready: refresh(),
        close() {
            stop()
            port.disconnect()
        }
    }
}

start()
