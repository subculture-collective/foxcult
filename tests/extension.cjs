const assert = require("node:assert/strict")
const fs = require("node:fs")
const vm = require("node:vm")
const { test } = require("node:test")
const { setImmediate: tick } = require("node:timers/promises")

const script = fs.readFileSync(__dirname + "/../extension/title.js", "utf8")

function event() {
    const listeners = new Set()
    return {
        addListener: fn => listeners.add(fn),
        removeListener: fn => listeners.delete(fn),
        emit: (...args) => listeners.forEach(fn => fn(...args))
    }
}

test("ambiguous installation does not start a helper", async () => {
    const windows = { getAll: async () => [{ id: 1 }, { id: 2 }] }
    await vm.runInNewContext(script, { browser: { windows } })
})

test("only the pinned window's latest active title reaches the port", async () => {
    const messages = []
    const port = {
        onDisconnect: event(),
        disconnect: () => port.onDisconnect.emit(),
        postMessage: message => messages.push([...message])
    }
    const windows = { getAll: async () => [{ id: 1 }], onRemoved: event() }
    let selection = [{ windowId: 1, title: "One" }]
    const tabs = {
        onActivated: event(),
        onUpdated: event(),
        query: async filter => {
            assert.deepEqual({ ...filter }, { windowId: 1, active: true })
            return selection
        }
    }
    const runtime = { connectNative: () => port }
    await vm.runInNewContext(script, { browser: { windows, tabs, runtime } })

    let finish
    selection = new Promise(resolve => { finish = resolve })
    tabs.onActivated.emit({ windowId: 1 })
    selection = [{ windowId: 1, title: "Two" }]
    tabs.onActivated.emit({ windowId: 1 })
    await tick()
    finish([{ windowId: 1, title: "Stale" }])
    await tick()

    selection = [{ windowId: 1, title: "Changed\ntitle" }]
    tabs.onUpdated.emit(3, { title: "Changed\ntitle" }, { active: true, windowId: 1 })
    await tick()
    selection = [{ windowId: 1, title: "Unexpected query" }]
    tabs.onActivated.emit({ windowId: 2 })
    tabs.onUpdated.emit(5, { title: "Other" }, { active: true, windowId: 2 })
    tabs.onUpdated.emit(4, { title: "Background" }, { active: false, windowId: 1 })
    await tick()
    windows.onRemoved.emit(1)
    tabs.onActivated.emit({ windowId: 1 })
    await tick()
    assert.deepEqual(messages, [["title", "One"], ["title", "Two"], ["title", "Changed title"]])
})
