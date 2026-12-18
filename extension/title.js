async function start() {
    // Install before opening secondary windows. Never follow the focused window.
    const windows = await browser.windows.getAll({ windowTypes: ["normal"] })
    if (windows.length !== 1 || windows[0].incognito)
        return

    const windowId = windows[0].id
    const port = browser.runtime.connectNative("omafoxx")
    let revision = 0
    async function refresh() {
        const request = ++revision
        const [tab] = await browser.tabs.query({ windowId, active: true })
        if (request === revision && tab && tab.windowId === windowId) {
            const title = (tab.title || "").slice(0, 512).replace(/[\x00-\x1f\x7f-\x9f]/g, " ")
            port.postMessage(["title", Array.from(title).slice(0, 256).join("")])
        }
    }

    function activated(event) {
        if (event.windowId === windowId)
            refresh()
    }
    function updated(id, change, tab) {
        if (tab.windowId === windowId && tab.active && "title" in change)
            refresh()
    }
    function closed(id) {
        if (id === windowId) {
            stop()
            port.disconnect()
        }
    }
    function stop() {
        ++revision
        browser.tabs.onActivated.removeListener(activated)
        browser.tabs.onUpdated.removeListener(updated)
        browser.windows.onRemoved.removeListener(closed)
    }

    port.onDisconnect.addListener(stop)
    browser.tabs.onActivated.addListener(activated)
    browser.tabs.onUpdated.addListener(updated, { windowId, properties: ["title"] })
    browser.windows.onRemoved.addListener(closed)
    await refresh()
}

start()
