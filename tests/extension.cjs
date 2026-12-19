const assert = require("node:assert/strict")
const fs = require("node:fs")
const vm = require("node:vm")
const { test } = require("node:test")
const { setImmediate: tick } = require("node:timers/promises")

const script = fs.readFileSync(__dirname + "/../extension/title.js", "utf8")

function event() {
    const listeners = new Set()
    return {
        count: () => listeners.size,
        addListener: fn => listeners.add(fn),
        removeListener: fn => listeners.delete(fn),
        emit: (...args) => listeners.forEach(fn => fn(...args))
    }
}

test("ambiguous installation does not start a helper", async () => {
    const windows = { getAll: async () => [{ id: 1 }, { id: 2 }] }
    await vm.runInNewContext(script, { browser: { windows } })
})

const tab = (id, active = false, windowId = 1) =>
    ({ id, active, windowId, title: "Same", url: "https://example.org/" + id, index: id })

async function setup() {
    const calls = [], messages = []
    const ports = [], retries = []
    function connectNative(name) {
        assert.equal(name, "foxcult")
        const port = {
            onMessage: event(), onDisconnect: event(),
            disconnect: () => port.onDisconnect.emit(),
            postMessage: message => messages.push(JSON.parse(JSON.stringify(message)))
        }
        ports.push(port)
        return port
    }
    const windows = {
        getAll: async () => [{ id: 1 }], onRemoved: event(), prefixes: [],
        update: async (id, opts) => windows.prefixes.push([id, opts.titlePreface])
    }
    const tabs = {
        list: [tab(2), tab(1, true), tab(3, false, 2)],
        query: async filter => {
            assert.deepEqual({ ...filter }, { windowId: 1 })
            return tabs.list
        },
        get: async id => tabs.list.find(t => t.id === id),
        create: async opts => calls.push(["create", { ...opts }]),
        update: async (id, opts) => calls.push(["update", id, { ...opts }]),
        goBack: async id => calls.push(["back", id]),
        goForward: async id => calls.push(["forward", id]),
        reload: async id => calls.push(["reload", id]),
        remove: async id => calls.push(["remove", id])
    }
    for (const name of ["Created","Activated","Updated","Moved","Removed","Attached","Detached"])
        tabs["on" + name] = event()
    const identities = [
        { name: "Personal", cookieStoreId: "firefox-container-1" },
        { name: "Work", cookieStoreId: "firefox-container-2" }
    ]
    const contextualIdentities = {
        onRemoved: event(),
        query: async () => identities,
        get: async id => {
            const match = identities.find(item => item.cookieStoreId === id)
            if (!match) throw new Error("deleted")
            return match
        }
    }
    const local = { get: async () => ({}), set: async () => {} }
    const runtime = { connectNative }
    await vm.runInNewContext(script, {
        URL, browser: { windows, tabs, runtime, contextualIdentities, storage: { local } },
        setTimeout: fn => retries.push(fn),
        clearTimeout: () => retries.pop()
    })
    return { tabs, calls, port: ports[0], windows, messages, ports, retries, identities, contextualIdentities }
}

test("ordered snapshots supersede delayed queries and exclude foreign tabs", async () => {
    const { tabs, messages, windows } = await setup()
    assert.deepEqual(messages[0], ["tabs", 1, [
        [1, "Same", "https://example.org/1", true, "Unassigned"],
        [2, "Same", "https://example.org/2", false, "Unassigned"]
    ], []])
    let finish
    tabs.list = new Promise(resolve => { finish = resolve })
    tabs.onActivated.emit({ windowId: 1 })
    tabs.list = [tab(2, true), { ...tab(1), index: 3 }]
    tabs.onMoved.emit(1, { windowId: 1 })
    await tick()
    finish([tab(5, true)])
    tabs.onCreated.emit(tab(3, true, 2))
    tabs.onUpdated.emit(3, { url: "other" }, tab(3, true, 2))
    await tick()
    assert.equal(messages.length, 2)
    assert.deepEqual(messages[1][2].map(t => t[0]), [2, 1])
    windows.onRemoved.emit(1)
    tabs.onActivated.emit({ windowId: 1 })
    await tick()
    assert.equal(messages.length, 2)
})

test("commands target exact tab IDs even if a tab disappears", async () => {
    const { tabs, calls, port, messages } = await setup()
    for (const cmd of [["create",1,-1,"Unassigned"], ["select",1,2], ["close",1,1],
                       ["close",1,3], ["select",2,1], ["unknown",1,2]]) {
        port.onMessage.emit(cmd)
        await tick()
    }
    assert.deepEqual(calls, [
        ["create", { windowId: 1, url: "about:blank" }], ["update", 2, { active: true }], ["remove", 1]
    ])
    let finish
    tabs.get = () => new Promise(resolve => { finish = resolve })
    port.onMessage.emit(["select",1,2])
    tabs.list = [tab(1, true)]
    tabs.onRemoved.emit(2, { windowId: 1 })
    finish(undefined)
    await tick()
    assert.equal(calls.length, 3)
    assert.deepEqual(messages.at(-1)[2], [[1, "Same", "https://example.org/1", true, "Unassigned"]])
})

test("an animated inactive tab close cannot leave a stale row", async () => {
    const { tabs, messages } = await setup()
    tabs.onRemoved.emit(2, { windowId: 1 })
    await tick()
    assert.deepEqual(messages.at(-1)[2].map(row => row[0]), [1])
})

test("navigation is restricted to the active hosted tab and HTTP(S)", async () => {
    const { calls, port } = await setup()
    for (const cmd of [
        ["navigate",1,1,"https://example.org/a"], ["back",1,1], ["forward",1,1], ["reload",1,1],
        ["navigate",1,1,"JavaScript:alert(1)"], ["navigate",1,1,"file:///test"],
        ["navigate",1,2,"https://example.org/b"], ["reload",1,2], ["back",1,99],
        ["reload",1,1,"extra"], ["navigate",2,1,"https://example.org/"]
    ]) {
        port.onMessage.emit(cmd)
        await tick()
    }
    assert.deepEqual(calls, [
        ["update",1,{ url: "https://example.org/a" }], ["back",1], ["forward",1], ["reload",1]
    ])
})

test("reconnect drops pending work and rebuilds one set of listeners", async () => {
    const { tabs, calls, messages, ports, retries, windows } = await setup()
    let resolveTab, resolveList
    tabs.get = () => new Promise(resolve => { resolveTab = resolve })
    ports[0].onMessage.emit(["close",1,1])
    tabs.list = new Promise(resolve => { resolveList = resolve })
    tabs.onMoved.emit(2, { windowId: 1 })

    for (let i = 0; i < 2; i++) {
        ports[i].disconnect()
        assert.equal(tabs.onMoved.count(), 0)
        assert.equal(retries.length, 1)
        tabs.list = [tab(7 + i, true), tab(5, false, 2)]
        await retries.shift()()
        assert.equal(tabs.onMoved.count(), 1)
        assert.equal(messages.length, 2 + i)
        assert.deepEqual(messages.at(-1)[2].map(row => row[0]), [7 + i])
    }
    resolveTab(tab(1, true))
    resolveList([tab(1, true)])
    for (const port of ports) port.onMessage.emit(["create",1,-1,"Unassigned"])
    await tick()
    assert.equal(messages.length, 3)
    assert.deepEqual(calls, [["create", { windowId: 1, url: "about:blank" }]])
    ports.at(-1).disconnect()
    windows.onRemoved.emit(1)
    assert.equal(retries.length, 0)
})

test("Space membership follows cookie stores and removal never falls back", async () => {
    const { calls, tabs, port, messages, identities, contextualIdentities } = await setup()
    tabs.list = [
        { ...tab(1, true), cookieStoreId: "firefox-container-2" },
        { ...tab(2), cookieStoreId: "firefox-container-1" },
        { ...tab(3), cookieStoreId: "firefox-container-4" }
    ]
    tabs.onCreated.emit(tabs.list[2])
    await tick()
    assert.deepEqual(messages.at(-1)[2].map(row => row[4]), ["Work", "Personal", "Unassigned"])
    for (const name of ["Work", "Personal", "Unknown"]) {
        port.onMessage.emit(["create", 1, -1, name])
        await tick()
    }
    assert.deepEqual(calls, [
        ["create", { windowId: 1, url: "about:blank", cookieStoreId: "firefox-container-2" }],
        ["create", { windowId: 1, url: "about:blank", cookieStoreId: "firefox-container-1" }]
    ])
    identities[1] = { name: "Work", cookieStoreId: "firefox-container-8" }
    contextualIdentities.onRemoved.emit({})
    port.onMessage.emit(["create", 1, -1, "Work"])
    await tick()
    assert.deepEqual(messages.at(-1)[3], ["Work"])
    assert.equal(calls.length, 2)
})

test("only the connected window opts into Firefox toolbar auto-hide", async () => {
    const { tabs, windows, port, retries } = await setup()
    tabs.onActivated.emit({ windowId: 1 })
    await tick()
    assert.deepEqual(windows.prefixes, [[1, "Foxcult — "]])
    port.disconnect()
    assert.deepEqual(windows.prefixes.at(-1), [1, ""])
    await retries.shift()()
    assert.deepEqual(windows.prefixes.at(-1), [1, "Foxcult — "])
})
