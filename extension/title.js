async function start() {
    const windows = await browser.windows.getAll({ windowTypes: ["normal"] })
    if (windows.length !== 1 || windows[0].incognito)
        return

    const windowId = windows[0].id
    const port = browser.runtime.connectNative("omafoxx")
    const tabs = browser.tabs
    // Firefox may still return a closing tab during its removal animation.
    const closing = new Set()
    let revision = 0
    let stopped = false

    async function refresh() {
        const request = ++revision
        const list = await tabs.query({ windowId })
        if (stopped || request !== revision) return
        for (const id of closing)
            if (!list.some(tab => tab.id === id)) closing.delete(id)
        const rows = list.filter(tab => tab.windowId === windowId && !closing.has(tab.id))
            .sort((a, b) => a.index - b.index)
            .map(tab => [
                tab.id,
                Array.from(tab.title || "").slice(0, 256).join("").replace(/[\x00-\x1f\x7f-\x9f]/g, " "),
                tab.url || "",
                tab.active
            ])
        if (rows.filter(row => row[3]).length === 1)
            port.postMessage(["tabs", windowId, rows])
    }

    async function command(message) {
        if (stopped || !Array.isArray(message)) return
        const [action, owner, id, url] = message
        if (message.length !== (action === "navigate" ? 4 : 3)) return
        if (owner !== windowId || !Number.isInteger(id)) return
        try {
            if (action === "create" && id === -1)
                return await tabs.create({ windowId })
            if (!["select", "close", "navigate", "back", "forward", "reload"].includes(action)) return
            const tab = await tabs.get(id)
            if (stopped || tab.windowId !== windowId) return
            if (action === "select") await tabs.update(id, { active: true })
            else if (action === "close") await tabs.remove(id)
            else if (tab.active) {
                if (action === "back") await tabs.goBack(id)
                if (action === "forward") await tabs.goForward(id)
                if (action === "reload") await tabs.reload(id)
                if (action === "navigate" && typeof url === "string") {
                    const target = new URL(url)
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

    function closed(id) {
        if (id === windowId) {
            stop()
            port.disconnect()
        }
    }
    function stop() {
        stopped = true
        for (const [event, fn] of changes) event.removeListener(fn)
        browser.windows.onRemoved.removeListener(closed)
        port.onMessage.removeListener(command)
    }

    port.onDisconnect.addListener(stop)
    port.onMessage.addListener(command)
    for (const [event, fn] of changes) event.addListener(fn)
    browser.windows.onRemoved.addListener(closed)
    await refresh()
}

start()
