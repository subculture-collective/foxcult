#!/usr/bin/env python3
"""Drive Foxcult in a private headless Sway: app.py BUILD_DIRECTORY [SCREENSHOT_DIRECTORY [PART]]"""
import asyncio
import base64
from collections import Counter
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, quote, urlparse
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent / "gecko/window"))
import session  # noqa: E402
from session import descendants, keys, near, pixels, status, wait, windows  # noqa: E402

BUILD = Path(sys.argv[1]).resolve()
SHOTS = Path(sys.argv[2]).resolve() if sys.argv[2:] and sys.argv[2] else None
PART = sys.argv[3] if sys.argv[3:] else None
PAGES = {
    "/login": "<script>document.title = 'login ' + document.cookie</script>",
    "/who": "<script>document.title = 'who ' + document.cookie</script>",
    "/size": "<script>document.title = `${innerWidth}x${innerHeight} at ${devicePixelRatio}x`</script>"
             "<body style='margin:0;background:#574177'><div onclick=\"document.title='hit'\" "
             "style='width:200px;height:200px;background:#21564c'></div>",
    # A shop whose sign-in is another site's window: after a click, 1.5 s after one, or on its own.
    "/shop": "<title>shop</title><body style='margin:0;background:#574177'>"
             "<div id=now style='width:200px;height:200px;background:#21564c'></div>"
             "<div id=later style='width:200px;height:200px;background:#805010'></div><script>"
             "let login; function signIn() { "
             "login = open(`http://localhost:${location.port}/sign-in`, 'login', 'width=400,height=300');"
             "login ? login.focus() : document.title = 'blocked' }"
             "now.onclick = signIn; later.onclick = () => setTimeout(signIn, 1500);"
             "if (location.search) setTimeout(signIn, 500);"
             "onmessage = ({ data, origin }) => { login = null; document.title = `${data} ${origin}` };"
             "onkeydown = event => document.title = `shop key ${event.key}`;"
             "setInterval(() => { if (login?.closed) { login = null; document.title = 'canceled' } }, 50)"
             "</script>",
    "/sign-in": "<title>sign in</title><body style='margin:0;background:#204a87'><script>"
                "resizeTo(300, 200); moveTo(0, 0);"
                "onkeydown = event => document.title = `sign-in key ${event.key} ${innerWidth}`;"
                "onclick = () => { opener.postMessage('signed in', '*'); close() }</script>",
    "/link": "<title>link</title><a href=/who target=_blank rel=noopener "
             "style='position:fixed;inset:0;background:#21564c'>open</a>",
    "/leave": "<title>leave</title><body style='background:#574177'>"
              "<script>onbeforeunload = event => event.preventDefault();"
              "onclick = () => document.title = 'clicked'</script>",
    "/shut": "<title>shut</title><body style='background:#574177'>"
             "<script>onclick = () => close()</script>",
    "/frame": "<script>onmessage = event => document.title = 'frame ' + event.data;"
              "document.write(`<iframe src='http://localhost:${location.port}/framed'></iframe>`)"
              "</script>",
    "/framed": "<script>parent.postMessage(document.cookie || 'no login', '*')</script>",
    # Offers a download while something else is in the way.
    "/later": "<title>later</title><body style='background:#574177'>"
              "<script>setTimeout(() => location = '/file', 4000)</script>",
    "/plain": "<title>plain</title><body style='background:#574177'>",
    "/typing": "<title>type</title><body style='background:#574177'><textarea autofocus></textarea>"
               "<script>oninput = event => document.title = `typed ${event.target.value}`</script>",
    "/late": "<title>late</title><script>onkeydown = event => document.title = `late ${event.key}`"
             "</script>",
    "/keys": "<body style='background:#574177'><input autofocus value=old><script>"
             "onkeydown = event => { if (event.key === 'b') document.title = "
             "`${event.ctrlKey} ${event.shiftKey} ${event.keyCode} ${event.target.value}`};"
             "oncontextmenu = event => { event.preventDefault(); document.title = 'own menu' }"
             "</script>",
    "/paste": "<body style='background:#574177'><textarea autofocus>Ünïcode ✓\nzweite Zeile 🦊</textarea>"
              "<script>oninput = event => document.title = "
              "'text ' + event.target.value.replaceAll('\\n', '|')</script>",
    "/addon": "<title>get</title><a href=/addon-1.xpi style='position:fixed;inset:0'>add</a>",
    "/agent": "<script>document.title = navigator.userAgent</script>",
    "/program": "<title>program</title><a href=foxcult-test:link "
                "style='position:fixed;inset:0;background:#574177'>open</a>",
    "/ask": "<title>ask</title><body style='background:#574177'><script>let asked = 0;"
            "onclick = async () => document.title = "
            "`${isSecureContext} ${++asked} ${await Notification.requestPermission()}`</script>",
    "/where": "<title>where</title><body style='background:#574177'><script>"
              "onclick = () => navigator.geolocation.getCurrentPosition("
              "() => document.title = 'location found', error => document.title = "
              "`location ${['', 'refused', 'unknown', 'unknown'][error.code]}`, {timeout: 2000})</script>",
    "/words": "<title>words</title><body style='background:#574177'><p id=one>Fox</p><p id=two>a fox"
              "</p><p id=three style='margin-top:2000px'>foxes</p><script>document.onselectionchange = () => {"
              "const found = getSelection(); if (!found.isCollapsed) document.title = "
              "`${found} in ${found.anchorNode.parentNode.id}` };"
              "onkeydown = event => { if (event.key === 'k') document.title = 'typed k' }</script>",
    "/tall": "<body style='height:3000px'><script>const name = location.search.slice(1);"
             "document.body.style.background = {one: '#574177', two: '#21564c', three: '#7a4b21'}[name];"
             "let typed = ''; const show = () => document.title = `${name} ${scrollY}${typed}`;"
             "onscroll = show; onkeydown = event => { typed = ' ' + event.key; show() };"
             "onclick = () => { typed = ' clicked'; show() }; show()</script>",
    # Fills the screen after a click, and tells the page around it.
    "/fill": "<body style='margin:0;background:#574177'><script>let key = '';"
             "const show = () => { const now = `${document.fullscreenElement ? 'full' : 'small'} "
             "${innerWidth}x${innerHeight}${key}`; document.title = now;"
             "if (parent !== window) parent.postMessage(now, '*') };"
             "onclick = () => setTimeout(() => document.documentElement.requestFullscreen({keyboardLock: 'browser'}),"
             "location.search ? 1500 : 0);"  # Foxcult does not let it keep Escape for itself.
             "onkeydown = event => { key = ' ' + event.key; event.preventDefault(); show();"
             "if (event.key === 'x') document.exitFullscreen();"
             "if (event.key === 'g') navigator.geolocation.getCurrentPosition(() => {});"
             "if (event.key === 'm') location = '/plain' };"
             "onresize = document.onfullscreenchange = show; show()</script>",
    "/fills": "<body style='margin:0;background:#21564c'><script>"
              "onmessage = event => document.title = 'frame ' + event.data;"
              "document.write(`<iframe allowfullscreen style='border:0;width:300px;height:200px' "
              "src='http://localhost:${location.port}/fill'></iframe>`)</script>",
    # A click plays and stops the video, and a key asks to keep the screen on.
    "/watch": "<title>watch</title><body style='background:#574177'><canvas id=canvas></canvas>"
              "<video id=video></video><script>const paint = canvas.getContext('2d'); let x = 0, lock;"
              "setInterval(() => paint.fillRect(x++ % 200, 0, 9, 9), 100);"
              "video.srcObject = canvas.captureStream(10); onclick = async () => {"
              "await (video.paused ? video.play() : video.pause());"
              "document.title = video.paused ? 'paused' : 'playing' };"
              "onkeydown = async () => { if (lock) await lock.release();"
              "lock = lock ? null : await navigator.wakeLock.request('screen');"
              "document.title = lock ? 'locked' : 'released' }</script>",
    "/zoom": "<body style='background:#574177'><script>(onresize = () => document.title = "
             "`${Math.round(devicePixelRatio * 100)} ${innerHeight}`)()</script>",
    "/away": "<title>away</title><body style='background:#574177'><script>"
             "onclick = () => location = 'about:blank'</script>",
    "/writes": "<title>writes</title><body style='background:#574177'><script>onclick = () => open("
               "'about:blank').document.write(\"<title>written</title><body style='background:#21564c'>\")"
               "</script>",
    # A timer shows whether the page's scripts still run.
    "/stuck": "<title>stuck</title><body style='background:#574177'><script>let ticks = 0;"
              "const load = sessionStorage.loads = Number(sessionStorage.loads ?? 0) + 1;"
              "setInterval(() => document.title = `load ${load} tick ${++ticks}`, 300);"
              "onclick = () => { while (true); }</script>",
}
# Its title is its address's query. A key adds itself and the login that the page sees.
PAGES["/note"] = ("<body style='background:#574177'><script>"
                  "const name = document.title = location.search.slice(1);"
                  "onkeydown = event => document.title = `${name} ${event.key} ${document.cookie}`"
                  "</script>")
# One of several pages with the same title. Typing gives it its name, and r takes that back. A click
# opens the next one, which closes once the test says so.
PAGES["/same"] = ("<title>same</title><body style='background:#574177'><script>"
                  "const name = location.search.slice(1);"
                  "onkeydown = ({ key }) => document.title = key === 'r' ? 'same' : name;"
                  "onclick = () => open(`/same?${{ one: 'two', two: 'three' }[name]}`);"
                  "setInterval(async () => (await (await fetch(`/asks?${name}`)).text()) && close(), 200)"
                  "</script>")
# A half of a split view. Its title says what was typed in it, and whether it fills the screen. It
# asks for the location once the test says so.
PAGES["/half"] = (
    "<body style='margin:0'><input id=field style='position:fixed;left:20px;top:150px;width:200px;"
    "height:30px'><input type=file style='position:fixed;left:20px;top:200px'>"
    "<button id=fill style='position:fixed;left:20px;top:300px;width:200px;height:30px' "
    "onclick='document.documentElement.requestFullscreen()'>fill</button><script>"
    "const name = location.search.slice(1);"
    "document.body.style.background = {one: '#574177', two: '#21564c', three: '#7a4b21'}[name];"
    "let answer = ''; const show = () => document.title = [name, field.value, answer,"
    "document.fullscreenElement && 'full'].filter(Boolean).join(' ');"
    "field.oninput = document.onfullscreenchange = show; show();"
    "const wait = setInterval(async () => { if (await (await fetch('/asks?' + name)).text()) {"
    "clearInterval(wait); navigator.geolocation.getCurrentPosition(() => {},"
    "() => { answer = 'refused'; show() }) } }, 200)</script>")
ASKS = set()  # The names of the halves that are to ask for the location, or pages to close.
# What the page's menu is used on, at these places in the window, which has the page from y = 40.
# The page changes its first link and its picture just after a right click.
PAGES["/menu"] = (
    "<title>menu</title><style>body { margin: 0; background: #574177 } body > * { position: fixed; "
    "left: 0; width: 150px; height: 30px; margin: 0; padding: 0; border: 0; background: #21564c }"
    "</style><a id=link href=/who?link style='top:0'>a link</a>"
    "<a href='/private?name=secret.bin' style='top:40px'>private file</a>"
    "<a href='javascript:document.title=\"ran\"' style='top:80px'>script</a>"
    "<a href=mailto:fox@example.com style='top:120px'>mail</a>"
    "<a href='data:text/html,<script>document.title=1</script>' style='top:160px'>data</a>"
    "<input id=field value='old words' style='top:200px' oninput=\"document.title = "
    "'field ' + value\"><input type=password value=hunter2 style='top:240px' "
    "oninput=\"document.title = 'password ' + value.length\">"
    "<input id=empty readonly style='top:280px'>"
    "<div contenteditable style='top:400px'><li style='list-style:none'>plain box</li></div>"
    "<img id=picture style='left:200px;top:0;width:60px;height:60px'>"
    # From another site, whose pixels the page itself may not read.
    "<script>picture.src = `http://localhost:${location.port}/picture.png`;"
    "document.write(`<iframe style='top:320px;height:60px' "
    "src='http://localhost:${location.port}/inner'></iframe>`);"
    "oncontextmenu = () => setTimeout(() => { link.href = '/who?swapped'; "
    "picture.src = '/icon.png' }, 100)</script>")
INNER = (0x7A, 0x4B, 0x21)
PAGES["/inner"] = ("<a id=link style='position:fixed;inset:0;background:#7a4b21'>inner</a>"
                   "<script>link.href = `http://127.0.0.1:${location.port}/who?inner`</script>")
# Links to click with Ctrl, Shift or the middle button held, at these places in the window. The last
# one takes the click for itself, and a click below them clicks twice as if Ctrl was held.
PAGES["/links"] = (
    "<title>links</title><style>body { margin: 0; background: #574177 } a, div { position: fixed; "
    "left: 0; width: 150px; height: 30px; background: #21564c }</style>"
    "<a id=link href=/who?link style='top:0'>a <b>link</b></a>"
    "<a href=/who?blank target=_blank style='top:40px'>another tab</a>"
    "<a href='javascript:document.title=\"ran\"' style='top:80px'>script</a>"
    "<a href=mailto:fox@example.com style='top:120px'>mail</a>"
    "<div contenteditable style='top:160px'><a href=/who?edited style='top:160px'>edited</a></div>"
    "<a href=/who?own style='top:200px' onclick='own(event)' onauxclick='own(event)'>own</a>"
    "<script>document.write(`<iframe style='position:fixed;top:320px;left:0;width:150px;height:60px;"
    "border:0' src='http://localhost:${location.port}/inner'></iframe>`);"
    "const own = event => { event.preventDefault(); document.title = `own ${event.button}` };"
    "const script = () => link.dispatchEvent(new MouseEvent('click', "
    "{ ctrlKey: true, bubbles: true, cancelable: true, composed: true }));"
    "script(); onclick = event => { if (event.target === document.documentElement || "
    "event.target === document.body) { script(); script(); document.title = 'scripted' } }</script>")
# A selection whose text looks like markup.
PAGES["/selected"] = (
    "<title>selected</title><body style='margin:0;background:#574177;font-size:20px'>"
    "<p id=words style='margin:0'>&lt;img src=/pwned&gt; quick brown fox jumps</p>"
    "<script>getSelection().selectAllChildren(words)</script>")
# More text than comes with a right click.
PAGES["/long"] = ("<title>long</title><body style='font-size:20px'><p id=words>" + "fox " * 6000 + "end</p>"
                  "<script>getSelection().selectAllChildren(words)</script>")
# The clicked field goes away while the menu is open, and another one has the focus.
PAGES["/steals"] = (
    "<title>steals</title><body style='background:#574177'><input id=first style='position:fixed;"
    "left:0;top:200px;width:150px;height:30px'><input id=second oninput=\"document.title = 'stolen'\">"
    "<script>oncontextmenu = () => setTimeout(() => { first.remove(); second.focus() }, 500)</script>")
PAGES["/form"] = ("<title>form</title><form method=post action=/result><input name=q value=words></form>"
                  "<script>onclick = () => document.forms[0].submit()</script>")
# Looks like the warning, and tries what could lead on from there.
PAGES["/alike"] = (
    "<title>alike</title><body style='background:#1a1b26'><h1 style='color:#f88787'>This connection is "
    "not secure</h1><script>onclick = async () => { const tries = ["
    "() => document.addCertException(true), () => open('about:certerror?e=nssBadCert&u=https://wrong.test/'),"
    "() => fetch('https://wrong.test/who', {mode: 'no-cors'}), () => new Image().src = 'https://wrong.test/who'];"
    "for (const attempt of tries) try { await attempt() } catch {}"
    "document.title = 'alike pressed' }</script>")
PAGES["/parts"] = ("<title>parts</title><script>fetch('https://own.test/who?part', {mode: 'no-cors'}).then("
                   "() => document.title += ' loaded', () => document.title += ' refused')</script>")
# A script for the browser to keep, and a worker that would answer for the site later.
PAGES["/kept"] = ("<title>kept</title><script src=/kept.js></script><script>"
                  "navigator.serviceWorker.register('/kept.js').then("
                  "() => document.title += ' worker', () => document.title += ' refused')</script>")
PAGES["/moves"] = ("<title>moves</title><body style='background:#574177'><script>"
                   "oncontextmenu = () => setTimeout(() => location = '/plain', 1500)</script>")
for name, icon in (("icon", "icon.png"), ("vector", "icon.svg"), ("huge", "huge.png")):
    PAGES[f"/{name}"] = f"<title>{name}</title><link rel=icon href=/{icon}>"
PAGES["/icon"] += ("<script>onpageshow = event => { if (event.persisted) document.title += ' kept' }"
                   "</script>")
PAGES["/slow"] = "<title>slow</title><img src=/slow.png>"
PAGES["/sound"] = ("<title>sound</title><body style='background:#574177'><script>"
                   "const audio = new AudioContext(), tone = new OscillatorNode(audio); let on;"
                   "tone.connect(new GainNode(audio, {gain: 0.01})).connect(audio.destination);"
                   "tone.start(); onclick = async () => { on = !on;"
                   "await (on ? audio.resume() : audio.suspend());"
                   "document.title = on ? 'playing' : 'quiet' }</script>")


# Every field whose list or picker is the browser's to show, at these places in the window. The
# title says which field changed, its value and the events since the page loaded.
FIELDS = (
    "<style>body { margin: 0; background: #574177; height: 3000px } form, select, input { "
    "position: absolute; margin: 0; box-sizing: border-box } select, input { left: 0; width: 200px; "
    "height: 30px }</style>"
    "<select id=fruit style='top:0'><option>apple<option disabled>banana<option hidden>secret"
    "<optgroup label=Citrus><option>lemon<option selected>lime<option>orange</optgroup><hr>"
    "<optgroup label='<b>Gone</b>' disabled><option>nope</optgroup><option>zebra</select>"
    "<form action=/result method=post><input name=pet id=pet list=pets style='top:60px' "
    "autocomplete=on></form><datalist id=pets><option value=ferret><option value=fox>"
    "<option value=frog label='green frog'><option value=cat></datalist>"
    "<input type=date id=date style='top:120px' value=2026-03-10 min=2026-03-05 max=2026-04-20 step=2>"
    "<input type=time id=time style='top:180px' value=10:30 min=09:00 max=17:00 step=900>"
    "<input type=datetime-local id=both style='top:240px;width:260px' value=2026-03-10T10:30>"
    "<input type=color id=color style='top:300px' value=#336699>"
    "<button style='position:absolute;left:0;top:360px;width:200px;height:30px' "
    "onclick='fruit.showPicker()'>show</button>"
    "<select id=many style='position:absolute;left:0;top:440px;width:200px;height:30px'></select>"
    "<script>for (let i = 1; i <= 100; i++) many.add(new Option(`item ${i}`));"
    "fruit.onmousedown = () => { if (location.search === '?changes') setTimeout(() => "
    "fruit.options[0].remove(), 700);"
    "if (location.search === '?leaves') setTimeout(() => location = '/plain', 700);"
    "if (location.search === '?goes') setTimeout(() => { fruit.remove(); say('removed') }, 700) };"
    "addEventListener('keydown', event => { if (event.target === fruit) log.push(event.key) });"
    "let log = []; const say = text => { document.title = text;"
    "if (parent !== window) parent.postMessage(text, '*') };"
    "for (const type of ['input', 'change']) addEventListener(type, event => {"
    "const field = event.target; log.push(type);"
    "say(`${field.id} ${field.value} ${log.join(' ')}`) }, true);"
    "say('fields')</script>")
PAGES["/fields"] = "<title>fields</title>" + FIELDS
# The same fields in another site's frame, 100 pixels from the left and top of the page.
PAGES["/framed-fields"] = (
    "<title>framing</title><body style='margin:0;background:#21564c'><script>"
    "onmessage = event => document.title = event.data;"
    "document.write(`<iframe style='position:absolute;left:100px;top:100px;width:300px;height:300px;"
    "border:0' src='http://localhost:${location.port}/fields'></iframe>`)</script>")
# Says what each key makes it ask, and what the answer was. It asks on its own once the test says so.
PAGES["/talk"] = (
    "<title>talk</title><body style='margin:0;background:#574177'><script>"
    "const name = location.search.slice(1) || 'talk', say = text => document.title = `${name} ${text}`;"
    "onkeydown = event => { if (event.key === 'a') { alert('<b>A message</b>'); say('alerted') }"
    "if (event.key === 'c') say(`confirm ${confirm('Sure?')}`);"
    "if (event.key === 'p') say(`prompt ${prompt('Name?', 'fox')}`);"
    "if (event.key === 's') { for (let count = 0; count < 9; count++) alert(count); say('stopped') }"
    "if (event.key === 'f') document.documentElement.requestFullscreen();"
    "if (event.key === 'k') say('typed') };"
    "if (location.search) { document.title = name; const wait = setInterval(async () => {"
    "if (await (await fetch('/asks?' + name)).text()) {"
    "clearInterval(wait); say(`confirm ${confirm('Later?')}`) } }, 200) }</script>")
# Holds a frame from another site, which asks.
PAGES["/talker"] = ("<title>talker</title><body style='margin:0;background:#574177'><script>"
                    "document.write(`<iframe src='http://localhost:${location.port}/talk?frame'>"
                    "</iframe>`)</script>")
# A picture from another site that wants a login.
PAGES["/pictures"] = ("<title>pictures</title><body style='background:#574177'><script>"
                      "const picture = new Image(); picture.onerror = () => document.title = 'no picture';"
                      "picture.src = `http://localhost:${location.port}/locked?picture`</script>")
# A page whose three requests want one login.
PAGES["/several"] = ("<title>several</title><body style='background:#574177'><script>"
                     "for (const number of [1, 2, 3]) fetch(`/locked?several${number}`)</script>")
PASSWORD = "open sesame 7"
LOCKED = []  # The address of each request for /locked, and whether it had the right login.


def png(size, color):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + bytes(color) * size) * size)) + chunk(b"IEND", b""))


ICON = (0xC0, 0x30, 0x30)


def mix(under, over, share):
    return tuple(round(a + (b - a) * share) for a, b in zip(under, over))


# The desktop's theme: its background, text and accent colours.
DARK = ((0x14, 0x15, 0x20), (0xF1, 0xF5, 0xFA), (0x7A, 0xA2, 0xF7))
LIGHT = ((0xEF, 0xF1, 0xF5), (0x4C, 0x4F, 0x69), (0x1E, 0x66, 0xF5))
START, TEXT, ACCENT = DARK
FIELD = mix(START, TEXT, 0.05)  # Also a button.
LINE = mix(START, TEXT, 0.25)  # Also the square behind the letter of a site without an icon.
CHOSEN = mix(START, ACCENT, 0.2)
RED = (0xF0, 0x70, 0x80)
GREEN = (0x50, 0xD0, 0x80)


def on_button(color):
    return all(abs(a - b) < 4 for a, b in zip(color, FIELD))


def colors(background, text, accent):
    """A theme as Omarchy writes it."""
    return "".join(f'{name} = "#{bytes(color).hex()}"\n' for name, color in
                   dict(background=background, foreground=text, accent=accent,
                        red=RED, green=GREEN).items())


FILES = {
    # Without its table of contents, which the viewer rebuilds.
    "/fox.pdf": ("application/pdf", b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
                 b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/Parent 2 0 R"
                 b"/MediaBox[0 0 300 200]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>>>endobj\n"
                 b"4 0 obj<</Length 40>>stream\nBT /F 20 Tf 20 100 Td (a quick fox) Tj ET \nendstream "
                 b"endobj\n5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n"
                 b"trailer<</Root 1 0 R>>\n%%EOF"),
    "/icon.png": ("image/png", png(32, ICON)),
    "/picture.png": ("image/png", png(48, (0x12, 0x9A, 0xE0))),
    "/huge.png": ("image/png", png(2100, ICON)),  # Gecko refuses icons above 2048 pixels.
    "/slow.png": ("image/png", png(32, ICON)),
    "/icon.svg": ("image/svg+xml", b"<svg xmlns='http://www.w3.org/2000/svg' width='32' height='32'>"
                                   b"<rect width='32' height='32' fill='#21564c'/></svg>"),
}
PAGES["/flood"] = ("<title>flood</title><body style='background:#574177'><script>"
                   "const link = document.createElement('a'); link.href = '/file?name=flood.bin';"
                   "const timer = setInterval(() => link.click(), 300);"
                   "onclick = event => { if (event.isTrusted && event.target !== link) {"
                   "clearInterval(timer); link.click() } }</script>")
PAGES["/upload"] = ("<title>upload</title><body style='margin:0;background:#574177'>"
                    "<input type=file id=one style='position:fixed;left:0;top:0;width:200px;height:100px'>"
                    "<input type=file id=many multiple "
                    "style='position:fixed;left:0;top:200px;width:200px;height:100px'><script>"
                    "async function send(event) { const files = Array.from(event.target.files);"
                    "for (const file of files) await fetch('/upload?name=' + "
                    "encodeURIComponent(file.name), {method: 'POST', body: file});"
                    "document.title = 'sent ' + files.map(file => file.name).join(' ') }"
                    "for (const input of [one, many]) { input.onchange = send;"
                    "input.oncancel = () => document.title = 'none chosen' }</script>")
# Every byte value, so that a change to any of them shows.
REPORT = bytes(range(256)) * 64
OTHER = REPORT[::-1]
UPLOADS = []  # The name and bytes of each file that a page sent.
ABORTED = threading.Event()  # The browser gave up on the endless file.
FETCHED = []  # Each file that a page needed, with the cookies of its request.
AGENTS = set()
LOGINS = []  # The cookies of each page request.
ASKED = []  # The address, cookies, referrer and Sec-Fetch-Site of each request for /who.
FORMS = []  # What each form sent.
DOWNLOADS = []
REQUESTS = []  # Every page asked for, with its cookies.
TUNNELS = []  # Hosts that Foxcult asked this server, as its proxy, to connect it to.
offered = 1  # The newest version of the test add-on that the update server has.


def addon(version):
    """The test add-on. It names itself in a page's title. Version 3 wants more permissions and
    makes later updates wait for a restart, as uBlock Origin does."""
    files = {
        "manifest.json": json.dumps({
            "manifest_version": 2, "name": "Test <b>add-on</b>", "version": str(version),
            "browser_specific_settings": {"gecko": {"id": "test@foxcult"}},
            "browser_action": {"default_icon": "icon.svg", "default_popup": "popup.html"},
            "permissions": ["nativeMessaging", "contextMenus",
                            *(["downloads"] if version > 2 else [])],
            "optional_permissions": ["webNavigation"],
            "commands": {name: {"suggested_key": {"default": f"Ctrl+Shift+{key}"}, "description": name}
                         for name, key in (("fill", "L"), ("clash", "A"),
                                           ("_execute_sidebar_action", "S"))},
            "background": {"scripts": ["background.js"]},
            "content_scripts": [{"matches": ["http://127.0.0.1/plain"], "js": ["content.js"]}]}),
        "icon.svg": "<svg xmlns='http://www.w3.org/2000/svg' width='32' height='32'>"
                    "<rect width='32' height='32' fill='#2a6fdb'/></svg>",
        # Bitwarden finds the page and talks to it in this way.
        "popup.html": "<!doctype html><body style='margin:0;width:300px;height:200px;"
                      "background:#2a6fdb'><input autofocus><script src=popup.js></script>",
        "popup.js": "addEventListener('keydown', async event => { if (event.key === 'Enter') {"
                    "const {tabs} = await browser.windows.getCurrent({populate: true});"
                    "browser.tabs.sendMessage(tabs.find(tab => tab.active).id,"
                    "document.querySelector('input').value)}})",
        "background.js": "browser.browserAction.setBadgeText({text: '7'});"
                         "browser.browserAction.setBadgeBackgroundColor({color: '#21564c'});"
                         "browser.runtime.onMessage.addListener(() => "
                         "browser.tabs.create({url: 'ask.html'}));"
                         "const tell = async text => browser.tabs.sendMessage("
                         "(await browser.tabs.query({active: true}))[0].id, text);"
                         "browser.commands.onCommand.addListener(tell);"
                         "browser.contextMenus.create({id: 'entry', title: 'Fill <b>this</b>'});"
                         "browser.contextMenus.onClicked.addListener(info => tell(info.menuItemId));"
                         + ("browser.runtime.onUpdateAvailable.addListener(() => {})"
                            if version > 2 else ""),
        "content.js": f"document.title = 'add-on {version}';"
                      "browser.runtime.onMessage.addListener(text => {"
                      "document.title = `typed ${text}`});"
                      "addEventListener('click', () => browser.runtime.sendMessage('ask'))",
        "ask.html": "<title>more</title><body style='background:#574177'><script src=ask.js></script>",
        "ask.js": "onclick = async () => { document.title = 'asked'; document.title = 'granted ' +"
                  "await browser.permissions.request({permissions: ['webNavigation']}) }",
    }
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, text in files.items():
            archive.writestr(zipfile.ZipInfo(name), text)
    return data.getvalue()


class Server(BaseHTTPRequestHandler):
    def send(self, kind, data):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/kept.js":
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript")
            self.send_header("Cache-Control", "max-age=31536000, immutable")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if url.path == "/asks":
            self.send("text/plain", b"yes" if url.query in ASKS else b"")
            return
        if url.path in ("/file", "/private", "/endless"):
            query = parse_qs(url.query)
            if url.path == "/private" and "user=Work" not in (self.headers["Cookie"] or ""):
                self.send_error(403)
                return
            data = OTHER if "other" in query else REPORT
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition",
                             f'attachment; filename="{query.get("name", ["report.pdf"])[0]}"')
            self.send_header("Content-Length", str(10 ** 9 if url.path == "/endless" else len(data)))
            self.end_headers()
            self.wfile.write(data)
            if url.path == "/endless":
                try:
                    while True:
                        time.sleep(0.1)
                        self.wfile.write(data)
                except OSError:
                    ABORTED.set()
            return
        if found := re.fullmatch(r"/addon-(\d)\.xpi", url.path):
            DOWNLOADS.append(url.path)
            self.send("application/x-xpinstall", addon(int(found[1])))
            return
        if url.path == "/updates":
            update = {"version": str(offered), "update_link": f"{site}/addon-{offered}.xpi",
                      "update_hash": "sha256:" + hashlib.sha256(addon(offered)).hexdigest()}
            self.send("application/json", json.dumps(
                {"addons": {"test@foxcult": {"updates": [update]}}}).encode())
            return
        if url.path in FILES or url.path == "/favicon.ico":
            FETCHED.append((url.path, self.headers["Cookie"]))
            if url.path == "/slow.png":
                time.sleep(4)
            if url.path in FILES:
                self.send(*FILES[url.path])
            else:
                self.send_error(404)
            return
        if url.path == "/locked":
            right = self.headers["Authorization"] == "Basic " + base64.b64encode(
                f"fox:{PASSWORD}".encode()).decode()
            LOCKED.append((self.path, right))
            self.send_response(200 if right else 401)
            if not right:
                self.send_header("WWW-Authenticate", 'Basic realm="<b>The den</b>"')
            self.send_header("Content-Type", "text/html")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"<title>signed in</title><body style='background:#574177'>" if right
                             else b"<title>denied</title><body style='background:#574177'>")
            return
        if url.path == "/who":
            ASKED.append((self.path, self.headers["Cookie"], self.headers["Referer"],
                          self.headers["Sec-Fetch-Site"]))
        AGENTS.add(self.headers["User-Agent"])
        LOGINS.append(self.headers["Cookie"])
        REQUESTS.append((self.path, self.headers["Cookie"]))
        if url.path == "/late":
            time.sleep(float(url.query or 1.5))
        if url.path == "/empty":
            self.send_response(204)
            self.end_headers()
            return
        self.send_response(200 if url.path in PAGES else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if url.path != "/icon":  # Gecko keeps this one as it is for Back.
            self.send_header("Cache-Control", "no-store")
        if url.path == "/sound":  # Such a page never shares its tab's browsing context.
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        if user := parse_qs(url.query).get("user"):
            self.send_header("Set-Cookie", f"user={user[0]}; Max-Age=86400")
        self.end_headers()
        with contextlib.suppress(BrokenPipeError):  # A slow page's tab can be gone by now.
            self.wfile.write(f"<!doctype html>{PAGES.get(url.path, '')}".encode())

    def do_POST(self):
        if self.path == "/result":
            FORMS.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send("text/html", b"<title>result</title>" + FORMS[-1])
            return
        name = parse_qs(urlparse(self.path).query)["name"][0]
        UPLOADS.append((name, self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(204)
        self.end_headers()

    def do_CONNECT(self):
        TUNNELS.append(self.path)
        host = self.path.removesuffix(":443")
        if host not in CERTIFICATES:
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        held = HELD.pop(host, None)
        with socket.create_connection(("127.0.0.1", secure.server_port)) as other:
            def answer():
                with contextlib.suppress(OSError):
                    while data := other.recv(65536):
                        if held:
                            held.wait(60)
                        self.connection.sendall(data)
                    self.connection.shutdown(socket.SHUT_WR)
            threading.Thread(target=answer, daemon=True).start()
            with contextlib.suppress(OSError):
                while data := self.connection.recv(65536):
                    other.sendall(data)

    def log_message(self, *_):
        pass


CERTIFICATES = {}  # The certificate of each https site, as a TLS context.
secure = None  # The https server that has them.
HELD = {}  # Sites whose next connection gets no answer until this event.
SECURED = []  # The site, path and cookies of each request that arrived over https.


class SecureServer(Server):
    def do_GET(self):
        host = self.headers["Host"]
        if self.path != "/favicon.ico":
            SECURED.append((host, self.path, self.headers["Cookie"]))
        super().do_GET()

    def end_headers(self):
        if self.headers["Host"] == "strict.test":
            self.send_header("Strict-Transport-Security", "max-age=86400")
        super().end_headers()


def serve_securely(files):
    """Give https sites these certificates. The new server cannot resume the browser's connections to
    the one before, so it has to show them."""
    global secure
    for name, file in files.items():
        CERTIFICATES[name] = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        CERTIFICATES[name].load_cert_chain(file)
    def choose(connection, name, _):
        connection.context = CERTIFICATES[name]
    secure = ThreadingHTTPServer(("127.0.0.1", 0), SecureServer)
    secure.handle_error = lambda *_: None  # The browser breaks off a connection that it refuses.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.sni_callback = choose
    secure.socket = context.wrap_socket(secure.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=secure.serve_forever, daemon=True).start()


def secure_proxy(file):
    """Offer this server's proxy over https too, with this certificate, and return the port."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(file)
    async def copy(reader, writer):
        with contextlib.suppress(OSError):
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
        writer.close()
    async def accept(reader, writer):
        behind, ahead = await asyncio.open_connection("127.0.0.1", server.server_port)
        await asyncio.gather(copy(reader, ahead), copy(behind, writer))
    loop = asyncio.new_event_loop()
    proxy = loop.run_until_complete(asyncio.start_server(accept, "127.0.0.1", 0, ssl=context))
    threading.Thread(target=loop.run_forever, daemon=True).start()
    return proxy.sockets[0].getsockname()[1]


def certificate(folder, name, days=30, issuer=None, authority=False, title=None):
    """Make a certificate for a name, which it signs itself unless it has an issuer. The title is what
    it says instead of the name."""
    file = folder / f"{len(list(folder.iterdir()))}.pem"
    now = time.time()
    begin, end = sorted((now - 86400 * 60 if days < 0 else now - 86400, now + 86400 * days))
    stamp = lambda moment: time.strftime("%Y%m%d%H%M%SZ", time.gmtime(moment))  # noqa: E731
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
                    "ec_paramgen_curve:prime256v1", "-noenc", "-keyout", file, "-out", f"{file}.crt",
                    "-utf8", "-subj", f"/CN={title or name}", "-not_before", stamp(begin), "-not_after", stamp(end),
                    "-addext", f"basicConstraints=critical,CA:{str(authority).upper()}",
                    *([] if authority else ["-addext", f"subjectAltName=DNS:{name}"]),
                    *(["-CA", issuer, "-CAkey", issuer] if issuer else [])],
                   check=True, capture_output=True)
    with file.open("a") as both:
        both.write(Path(f"{file}.crt").read_text())
    return file


def title(text, timeout=30):
    expected = f"{text} — Foxcult" if text else "Foxcult"
    end = time.monotonic() + timeout
    while (names := [window["name"] for window in windows()]) != [expected]:
        if time.monotonic() > end:
            pixels("failed")
            raise SystemExit(f"FAIL title {expected!r}, not {names}\n"
                             f"--- output\n{session.log.read_text()[-3000:]}")
        time.sleep(0.1)


def click(x, y, right=False):
    if right:
        session.pointer.move(x, y)
        for down in (1, 0):
            session.pointer.event(2, "II", 0x111, down)
    else:
        session.pointer.click(x, y)
    time.sleep(0.3)


REFUSED = RED


def refused():
    at = pixels("refused")
    return sum(near(at(x, y), REFUSED) for x in range(480, 636) for y in range(5, 35)) > 20


QUESTION = mix(START, TEXT, 0.1)
YES, NO, REMEMBER, ANSWERS = 550, 458, 353, 68  # Where the question bar has its answers.


def asked(shown=True, timeout=10):
    """Whether the selected tab shows a question above the page."""
    wait(f"question {'shown' if shown else 'gone'}",
         lambda: near(pixels("question")(300, 92), QUESTION) == shown, timeout)


def answer(*choices):
    time.sleep(1.2)  # The yes button ignores clicks at first.
    for choice in choices:
        click(choice, ANSWERS)


def first_tab(scale=1):
    """Wait for the blank tab of a launch without tabs to reopen, or after the last tab closed."""
    title("", 60)
    def shown():
        at = pixels("first-tab")
        return near(at(10, 510), START) and any(
            min(at(x * scale, y * scale)) > 70 for x in range(20, 140) for y in range(62, 76))
    wait("start page", shown, 60)


def page_processes(browser):
    found = set()
    for pid in descendants(browser.pid):
        with contextlib.suppress(FileNotFoundError, ProcessLookupError):
            if b"tab" in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0"):
                found.add(pid)
    return found


def kill_pages(browser):
    for pid in page_processes(browser):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


def titled(pattern):
    return wait(f"title {pattern}", lambda: next(
        (name for name in (w["name"] for w in windows()) if re.fullmatch(pattern, name)), None))


SPACES = ["Work", "Personal", "Unassigned"]  # The sidebar's Spaces, top to bottom.
ESSENTIALS = []  # The names of the Essentials, which take a row above the Spaces.
GROUPS = []  # For each tab group shown, the number of tab rows above it.


def below(y):
    """Where something in the sidebar is, given its place without Essentials."""
    return y + 36 * bool(ESSENTIALS)


def space(name):
    click(700, below(88 + 32 * SPACES.index(name)))


def new_space(name):
    """Create a Space, which opens its first tab."""
    click(784, below(56))  # New Space
    dialog()
    time.sleep(0.3)
    keys(name, "-k", "Return")
    SPACES.insert(-1, name)
    title("")


def edit_space(name):
    """Open the current Space's editor."""
    click(775, below(88 + 32 * SPACES.index(name)))  # Edit
    dialog()
    time.sleep(0.3)


def spaces():
    return json.loads((profile / "session.json").read_text())["spaces"]


def stored(container):
    """The name and colour that Gecko saved for a container, or None."""
    listed = json.loads((profile / ".mozilla/containers.json").read_text())["identities"]
    return next(((entry["name"], entry["color"]) for entry in listed
                 if entry["userContextId"] == container), None)


def lose(container):
    """Lose a container, and let Gecko number containers from the start again, as it does when its
    file is lost."""
    containers = profile / ".mozilla/containers.json"
    listed = json.loads(containers.read_text())
    listed["identities"] = [entry for entry in listed["identities"]
                            if entry["userContextId"] != container]
    listed["lastUserContextId"] = 5
    containers.write_text(json.dumps(listed))


def new_tab():
    keys("-M", "ctrl", "t", "-m", "ctrl")
    title("")


def close_tab():
    keys("-M", "ctrl", "w", "-m", "ctrl")


def undo():
    keys("-M", "ctrl", "-M", "shift", "t", "-m", "shift", "-m", "ctrl")


def tab(number):
    """The middle of one of the current Space's tabs in the sidebar."""
    groups = sum(above <= number for above in GROUPS)
    return 700, below(129 + 32 * len(SPACES) + 48 * number + 32 * groups)


def rows(count):
    """Wait until the current Space has this many tabs, by their titles."""
    def shown():
        at = pixels("rows")
        return [any(min(at(x, tab(i)[1] + y)) > 150 for x in range(632, 660) for y in range(-12, 0))
                for i in range(count + 1)] == [True] * count + [False]
    wait(f"{count} tabs", shown, 10)


def group(number):
    """The middle of the row that names a tab group."""
    return 700, below(121 + 32 * len(SPACES) + 48 * GROUPS[number] + 32 * number)


def tab_menu(number, item):
    """Right-click a tab and choose Duplicate tab (0), Open a copy in (1), Pin or Unpin tab (2),
    Group (3), Show beside current tab (4), Add to Essentials (5), Close tab (6) or Reopen closed
    tab (7)."""
    x, y = tab(number)
    click(x, y, right=True)
    time.sleep(0.5)
    pixels(f"tab-menu-{item}")
    click(x, menu_item(number, item))


def menu_item(number, item):
    """The height of an item in a tab's menu, which moves up if it does not fit below the pointer."""
    return min(tab(number)[1], 286) + 19 + 28 * item


def drag(number, target, meanwhile=lambda: None, start=None, end=None):
    """Drag one of the current Space's tabs onto another."""
    session.pointer.move(*(start or tab(number)))
    session.pointer.event(2, "II", 0x110, 1)
    for x, y in (start or tab(number), end or tab(target)):
        session.pointer.move(x, y + 12)
    meanwhile()
    pixels("drag")
    session.pointer.event(2, "II", 0x110, 0)
    time.sleep(0.5)


def step(key):
    """Move the selected tab up (Prior) or down (Next) one row."""
    keys("-M", "ctrl", "-M", "shift", "-k", key, "-m", "shift", "-m", "ctrl")


def back():
    keys("-M", "alt", "-k", "Left", "-m", "alt")


def go(text):
    keys("-M", "ctrl", "l", "-m", "ctrl")
    keys(text, "-k", "Return")


def visit(path):
    go(site + path)


def plain(expected):
    """Open a page whose title tells which version of the test add-on runs."""
    visit("/plain")
    time.sleep(1.5)
    title(expected)


POPUP = (0x2A, 0x6F, 0xDB)  # Also the colour of the test add-on's icon.


def button(when):
    """The test add-on's button, with its icon and the badge that its background page sets."""
    def shown():
        at = pixels("button")
        return near(at(612, 16), POPUP) and near(at(619, 34), (0x21, 0x56, 0x4C))
    wait(f"button {when}", shown, 10)


def popup_shown():
    return near(pixels("popup")(400, 200), POPUP)


def open_popup():
    click(614, 20)
    wait("popup", popup_shown, 10)


def tool(item):
    """Open the menu and choose Find in page (0), Zoom in (1), Zoom out (2), Reset zoom (3),
    Site permissions (4), Downloads (5), Add-ons (6), Reopen tabs at launch (7), Start page in new
    tabs (8), Suggest from history (9), Keyboard shortcuts (10), Site rules (11), Agent access
    (12) or Commands (13)."""
    click(780, 20)
    time.sleep(0.5)
    pixels("tools")
    click(700, 59 + 28 * item)


def manage():
    keys("-M", "ctrl", "-M", "shift", "a", "-m", "shift", "-m", "ctrl")
    time.sleep(0.5)


def close_window(browser):
    children = descendants(browser.pid)
    session.sway('[app_id="foxcult"] kill')
    wait("shutdown", lambda: browser.poll() is not None)
    assert browser.returncode == 0, (browser.returncode, session.log.read_text()[-3000:])
    # On a busy computer the last ones end a moment after it.
    wait("the end of its children",
         lambda: not [pid for pid in children if Path(f"/proc/{pid}").exists()], 5)


def listening(pids):
    """TCP ports and socket paths on which these processes accept connections."""
    inodes = set()
    for pid in pids:
        for link in Path(f"/proc/{pid}/fd").iterdir():
            try:
                target = os.readlink(link)
            except FileNotFoundError:
                continue
            if target.startswith("socket:["):
                inodes.add(target[8:-1])
    found = []
    for name in ("tcp", "tcp6"):
        for line in Path(f"/proc/net/{name}").read_text().splitlines()[1:]:
            fields = line.split()
            if fields[3] == "0A" and fields[9] in inodes:
                found.append(fields[1])
    for line in Path("/proc/net/unix").read_text().splitlines()[1:]:
        fields = line.split()
        if int(fields[3], 16) & 0x10000 and fields[6] in inodes:
            found.append(" ".join(fields[7:]))
    return found


def tree(folder):
    return {path: (path.stat().st_mtime_ns, path.read_bytes() if path.is_file() else None)
            for path in [folder, *folder.rglob("*")]}


def allow_unsigned():
    """Let the next launch add the unsigned test add-on. It then looks for updates on this server
    twice a minute. This server is also the proxy for other sites, so nothing reaches them."""
    settings = profile / ".mozilla/user.js"
    settings.parent.mkdir(mode=0o700, exist_ok=True)
    settings.write_text(
        'user_pref("xpinstall.signatures.required", false);\n'
        f'user_pref("extensions.update.background.url", "{site}/updates");\n'
        'user_pref("extensions.update.interval", 1);\n'
        'user_pref("app.update.timerMinimumDelay", 1);\n'
        'user_pref("network.proxy.type", 1);\n'
        + "".join(f'user_pref("network.proxy.{kind}", "127.0.0.1");\n'
                  f'user_pref("network.proxy.{kind}_port", {server.server_port});\n'
                  for kind in ("http", "ssl")))


def add_addon():
    visit("/addon")
    title("get")
    click(300, 300)
    def asked():
        at = pixels("add-on")
        return at(170, 260) != at(160, 260)  # The question's left edge.
    wait("add-on question", asked)
    time.sleep(1.2)  # The Add button ignores clicks at first.
    click(498, 328)
    time.sleep(2)
    plain("add-on 1")


def sessions():
    with foxcult() as browser:
        first_tab()
        keys(f"{site}/who", "-k", "Return")
        title("who")
        print("PASS a first launch opens one tab that takes an address straight away")

        # The process that the tab started in goes once the page has its own.
        wait("one page process", lambda: len(page_processes(browser)) == 1)
        processes = [browser.pid, *descendants(browser.pid)]
        programs = {os.readlink(f"/proc/{pid}/exe") for pid in processes}
        assert {Path(program).name for program in programs} == {
            "foxcult-browser", "plugin-container"}, programs
        content = [status(pid) for pid in page_processes(browser)]
        assert content and all(state["Seccomp"] == "2" and state["NoNewPrivs"] == "1"
                               for state in content), content
        found = listening(processes)  # The socket for later launches. No port.
        assert len(found) == 1 and found[0].endswith("/socket"), found
        print("PASS only Foxcult and its engine run, pages are sandboxed and no port is open")

        for name in ("Work", "Personal"):
            space(name)
            title("")
            visit(f"/login?user={name}")
            title(f"login user={name}")
        space("Work")
        title("login user=Work")
        space("Unassigned")
        title("who")
        print("PASS Work, Personal and Unassigned keep separate logins")

        new_space("Third")
        visit("/login?user=Third")
        title("login user=Third")
        space("Work")
        title("login user=Work")
        space("Third")
        title("login user=Third")
        third = spaces()[2]
        assert third["name"] == "Third" and third["container"] > 2, third
        print("PASS a new Space opens its first tab in a container of its own")
        edit_space("Third")
        keys("Renamed")
        click(308, 256)  # Green
        keys("-k", "Return")
        SPACES[SPACES.index("Third")] = "Renamed"
        renamed = {**third, "name": "Renamed", "color": "green"}
        wait("renamed Space", lambda: spaces()[2] == renamed)
        wait("saved container", lambda: stored(third["container"]) == ("Renamed", "green"))
        visit("/who")
        title("who user=Third")
        print("PASS renaming and recolouring a Space keeps its container and logins")

        space("Work")
        visit("/link")
        title("link")
        wait("drawn page", lambda: near(pixels("app")(300, 400), (0x21, 0x56, 0x4C)), 10)
        click(300, 300)
        title("who user=Work")
        new_tab()
        keys(f"{site}/who", "-k", "Return")
        title("who user=Work")
        print("PASS a link to a new tab stays in its Space, and so does Ctrl+T after it")

        visit("/leave")
        title("leave")
        click(300, 300)
        title("clicked")
        close_tab()
        time.sleep(1)
        pixels("leave")
        keys("-k", "Escape")
        time.sleep(1)
        title("clicked")
        close_tab()
        time.sleep(1)
        click(423, 321)
        wait("closed tab", lambda: "clicked — Foxcult" not in [w["name"] for w in windows()])
        title("who user=Work")
        print("PASS a page with unsaved input can keep its tab or let it go")
        new_tab()
        visit("/shut")
        title("shut")
        click(300, 300)
        title("who user=Work")
        print("PASS a closed tab, also one that its page closed, makes way for the one used before it "
              "in its Space")

        # A second Work tab at /who. Only this one can go back.
        new_tab()
        visit("/plain")
        title("plain")
        visit("/who")
        title("who user=Work")
        space("Unassigned")
        title("who")
        space("Work")
        title("who user=Work")
        back()
        title("plain")
        keys("-M", "alt", "-k", "Right", "-m", "alt")
        title("who user=Work")
        space("Unassigned")
        title("who")
        print("PASS a Space opens on the tab last used there, also when two have the same address")

        visit("/who")
        title("who")
        send()
        title("who")
        assert len(windows()) == 1, windows()
        print("PASS a second launch without an address leaves it to the first one")
        space("Personal")
        title("login user=Personal")
        new_tab()  # A blank tab is not saved, so the next launch selects the one used before it.
        close_window(browser)
        print("PASS closing the window stops the engine with status 0")

    saved = json.loads((profile / "session.json").read_text())
    with foxcult() as browser:
        title("login user=Personal", 60)
        # Each Space selects the tab last used there, which loads only now.
        space("Unassigned")
        title("who")
        space("Renamed")
        title("who user=Third")
        space("Work")
        title("who user=Work")
        back()
        title("plain")
        visit("/login?user=Work")
        title("login user=Work")
        space("Personal")
        title("login user=Personal")
        visit("/who")
        title("who user=Personal")
        print("PASS a relaunch reopens the tabs in their Spaces, each on the tab last used there and "
              "with its history")
        def saved_personal():  # Foxcult saves the tabs every 15 seconds.
            tabs = json.loads((profile / "session.json").read_text())["tabs"]
            personal = next(tab for tab in tabs if tab["container"] == 1)
            return personal["history"][personal["index"]]["url"] == f"{site}/who"
        wait("saved tabs", saved_personal)
        killed = json.loads((profile / "session.json").read_text())
        children = descendants(browser.pid)
        browser.kill()
        browser.wait()
        wait("engine gone", lambda: not [pid for pid in children if Path(f"/proc/{pid}").exists()])
    lose(renamed["container"])
    with foxcult() as browser:
        title("who user=Personal", 60)
        print("PASS after Foxcult is killed, nothing of it keeps running and the next launch reopens "
              "the tabs")
        wait("missing Space", lambda: spaces()[2] == {**renamed, "missing": True})
        space("Renamed")
        title("who user=Third")
        keys("-M", "ctrl", "t", "-m", "ctrl")
        time.sleep(1)
        title("who user=Third")
        print("PASS a Space whose container disappeared keeps its tabs but opens no new ones")
        close_tab()
        title("")
        visit("/who")
        title("who")  # Unassigned, because the missing Space gets no new tabs.
        space("Work")
        title("login user=Work")
        LOGINS.clear()
        close_tab()
        title("who user=Work")  # The first tab in the list is the one with the link.
        close_tab()
        title("link")
        close_tab()
        title("")
        visit("/who")
        title("who user=Work")
        assert set(LOGINS) == {"user=Work"}, LOGINS  # No other Space's tab loaded meanwhile.
        print("PASS closing a Space's tabs goes through them as they were used before the relaunch, and "
              "ends with a blank one there")
        tool(7)  # Reopen tabs at launch
        close_window(browser)
    # Only the two tabs that moved on had changed, and their history is the engine's.
    kept = [tab["container"] for tab in saved["tabs"]]
    assert [tab["container"] for tab in killed["tabs"]] == kept
    moved = {len(kept) - 1 - kept[::-1].index(2): ["/plain", "/login?user=Work"],
             kept.index(1): ["/login?user=Personal", "/who"]}
    for number, (old, new) in enumerate(zip(saved["tabs"], killed["tabs"])):
        pages = [entry["url"] for entry in new["history"]], new["index"]
        if number in moved:
            assert pages == ([site + path for path in moved[number]], 1), new
        else:
            assert pages == ([entry["url"] for entry in old["history"]], old["index"]), (old, new)
    after = json.loads((profile / "session.json").read_text())
    assert after["reopen"] is False
    others = [container for container in kept if container not in (2, renamed["container"])]
    assert [tab["container"] for tab in after["tabs"]] == others + [0, 2], after
    assert profile.stat().st_mode & 0o777 == 0o700
    shutil.copytree(profile / ".mozilla", data / "copy")
    with sqlite3.connect(data / "copy/places.sqlite") as database:
        history = {url for url, in database.execute("SELECT url FROM moz_places")}
    assert {f"{site}/login?user=Work", f"{site}/login?user=Personal"} <= history, history
    print("PASS a relaunch keeps both logins and the history")

    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/who")
        title("who user=Work")
        close_tab()
        title("")
        print("PASS with Reopen tabs off, a launch opens one blank tab and keeps the logins")
        new_space("Renamed")
        visit("/who")
        title("who")
        replacement = spaces()[3]
        assert spaces()[2]["missing"] and replacement["container"] > renamed["container"], spaces()
        space("Unassigned")  # It still has only its blank tab.
        title("")
        print("PASS a new Space with a lost Space's name gets a new container, without its logins")
        tool(7)
        time.sleep(0.5)
        tool(7)
        close_window(browser)
    # On and off again. A tick that did not show the saved choice would end the other way round.
    assert json.loads((profile / "session.json").read_text())["reopen"] is False


def arranging():
    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        new_space("Third")
        visit("/login?user=Third")
        title("login user=Third")
        third = spaces()[2]
        close_window(browser)
    lose(third["container"])

    with foxcult() as browser:
        title("login user=Third", 60)
        wait("missing Space", lambda: spaces()[2] == {**third, "missing": True})
        click(770, 88 + 32 * SPACES.index("Third"))  # Repair
        wait("repaired Space", lambda: spaces()[2] == third)
        wait("saved container", lambda: stored(third["container"]) == ("Third", third["color"]))
        new_tab()
        visit("/who")
        title("who user=Third")
        print("PASS repairing a Space gives it back its container, with the logins still there")

        edit_space("Third")
        def ordered(*containers):
            wait("new order", lambda: [entry["container"] for entry in spaces()] == [*containers])
        click(266, 294)  # Move up
        ordered(2, third["container"], 1)
        click(442, 294)  # Archive
        SPACES.remove("Third")
        title("login user=Work")
        assert spaces()[1] == {**third, "archived": True}, spaces()
        assert stored(third["container"]), "the container is gone"
        print("PASS archiving the current Space goes to the tab last used elsewhere and keeps its "
              "container")
        edit_space("Work")
        click(354, 294)  # Move down, past the archived Space too.
        ordered(third["container"], 1, 2)
        click(354, 294)  # It is the last one now.
        keys("-k", "Escape")
        SPACES[:2] = ["Personal", "Work"]
        close_tab()
        title("")
        LOGINS.clear()
        close_window(browser)

    with foxcult() as browser:  # The only saved tabs are in the archived Space.
        first_tab()
        assert not LOGINS, LOGINS
        visit("/who")
        title("who")
        ordered(third["container"], 1, 2)
        print("PASS a relaunch keeps the order of the Spaces and leaves an archived one alone")
        click(700, 88 + 32 * len(SPACES))  # Archived
        time.sleep(0.5)
        pixels("archived")
        click(660, 123 + 32 * len(SPACES))  # Third
        SPACES.insert(0, "Third")
        title("who user=Third")
        wait("restored Space", lambda: spaces()[0] == third)
        space("Work")
        title("")
        visit("/who")
        title("who user=Work")
        space("Third")
        title("who user=Third")
        print("PASS restoring a Space brings back its place, tabs and logins")
        close_window(browser)


def closing():
    with foxcult() as browser:
        first_tab()
        for name in ("Personal", "Work"):
            space(name)
            title("")
            visit(f"/login?user={name}")
            title(f"login user={name}")
            visit("/plain")
            title("plain")
            new_tab()
            visit("/who")
            title(f"who user={name}")
        # Close tabs in both Spaces by turns.
        close_tab()
        title("plain")
        space("Personal")
        title("who user=Personal")
        close_tab()
        title("plain")
        space("Work")
        title("plain")
        close_tab()
        first_tab()
        undo()
        title("plain")  # The tab has its title before the page is there.
        wait("reopened page", lambda: near(pixels("reopened")(300, 300), (0x57, 0x41, 0x77)), 10)
        back()
        title("login user=Work")
        LOGINS.clear()
        undo()
        title("who user=Work")
        wait("reopened page", lambda: LOGINS, 10)
        click(*tab(0))  # The blank tab made way for the first one.
        title("login user=Work")
        click(*tab(1))
        title("who user=Work")
        LOGINS.clear()
        undo()  # Nothing else was closed in Work.
        time.sleep(1.5)
        title("who user=Work")
        assert not LOGINS, LOGINS
        space("Personal")
        title("plain")
        LOGINS.clear()
        undo()
        title("who user=Personal")
        wait("reopened page", lambda: LOGINS, 10)
        time.sleep(1)
        assert LOGINS == ["user=Personal"], LOGINS
        print("PASS Ctrl+Shift+T reopens the tabs closed in this Space only, the last one first, with "
              "its history and loading its page once")

        # Two tabs titled plain. Going back tells them apart.
        new_tab()
        visit("/who")
        title("who user=Personal")
        visit("/plain")
        title("plain")
        tab_menu(2, 0)
        time.sleep(1.5)
        back()
        title("who user=Personal")
        click(*tab(2))
        title("plain")
        print("PASS a duplicate has the same history and Space as its tab, which stays as it was")
        tab_menu(0, 6)
        time.sleep(1)
        title("plain")
        tab_menu(0, 7)
        time.sleep(1.5)
        back()
        title("login user=Personal")
        print("PASS a tab's menu closes that tab without selecting it, and reopens it")

        LOGINS.clear()
        tab_menu(0, 1)
        time.sleep(0.5)
        keys("-k", "Escape")
        keys("-k", "Escape")
        space("Unassigned")
        title("")
        tab_menu(0, 1)  # A blank tab has no address to copy.
        time.sleep(0.5)
        click(500, tab(0)[1] + 44)
        keys("-k", "Escape")
        time.sleep(1)
        title("")
        assert not LOGINS, LOGINS
        space("Personal")
        title("login user=Personal")
        tab_menu(0, 1)
        time.sleep(0.5)
        click(500, tab(0)[1] + 44)  # Work
        title("who user=Work")
        assert LOGINS == ["user=Work"], LOGINS
        space("Personal")
        title("login user=Personal")
        click(*tab(0))
        title("who user=Personal")
        print("PASS a copy of a page in another Space uses that Space's login, and the page stays")
        close_window(browser)
    saved = json.loads((profile / "session.json").read_text())["tabs"]
    pages = [(tab["container"], tab["history"][tab["index"]]["url"].removeprefix(site))
             for tab in saved]
    assert sorted(pages) == sorted([
        (2, "/login?user=Work"), (2, "/who"), (2, "/who"), (1, "/who"), (1, "/plain"), (1, "/who"),
        (1, "/login?user=Personal")]), pages


def ordering():
    def saved(container=2):
        """The current page of each of a Space's saved tabs, and whether it is pinned."""
        return [(tab["history"][tab["index"]]["url"].removeprefix(site), tab["pinned"])
                for tab in json.loads((profile / "session.json").read_text())["tabs"]
                if tab["container"] == container]
    def arranged(*tabs):
        wait(f"tabs {tabs}", lambda: saved() == [*tabs], 20)

    with foxcult() as browser:
        first_tab()
        # Open the tabs of two Spaces by turns.
        space("Personal")
        title("")
        visit("/login?user=Personal")
        title("login user=Personal")
        space("Work")
        title("")
        visit("/plain")
        title("plain")
        space("Personal")
        title("login user=Personal")
        new_tab()
        visit("/who")
        title("who user=Personal")
        space("Work")
        title("plain")
        new_tab()
        visit("/who")
        title("who")
        visit("/plain")  # Going back tells this one from the first.
        title("plain")
        new_tab()
        visit("/link")
        title("link")
        drag(2, 0)
        click(*tab(2))
        title("plain")
        step("Prior")
        click(*tab(1))
        back()
        title("who")
        arranged(("/link", False), ("/who", False), ("/plain", False))
        print("PASS dragging and Ctrl+Shift+PageUp move a tab, also past one with the same title")

        tab_menu(2, 2)  # Pin
        arranged(("/plain", True), ("/link", False), ("/who", False))
        drag(1, 0)
        drag(0, 2)
        click(*tab(0))
        title("plain")
        click(*tab(1))
        title("link")
        click(*tab(2))
        title("who")
        drag(1, 2, meanwhile=close_tab)
        title("link")
        undo()
        title("who")
        arranged(("/plain", True), ("/link", False), ("/who", False))
        print("PASS a pinned tab stays above the others, and dropping a tab on a closed one does "
              "nothing")
        tab_menu(0, 0)  # Duplicate
        arranged(("/plain", True), ("/link", False), ("/who", False), ("/plain", False))
        close_tab()
        title("who")
        tab_menu(0, 6)  # Close
        arranged(("/link", False), ("/who", False))
        undo()
        title("plain")
        undo()
        title("plain")
        arranged(("/plain", True), ("/link", False), ("/who", False), ("/plain", False))
        close_tab()
        title("plain")
        click(*tab(2))
        title("who")
        print("PASS a duplicate of a pinned tab is not pinned, and a reopened one is pinned again")
        close_window(browser)

    with foxcult() as browser:
        title("who", 60)
        arranged(("/plain", True), ("/link", False), ("/who", False))
        click(*tab(0))
        title("plain")
        tab_menu(0, 2)  # Unpin
        drag(0, 2)
        arranged(("/link", False), ("/who", False), ("/plain", False))
        click(*tab(0))
        title("link")
        time.sleep(0.5)
        click(300, 300)
        title("who")
        arranged(("/link", False), ("/who", False), ("/who", False), ("/plain", False))
        click(*tab(3))
        title("plain")
        assert saved(1) == [("/login?user=Personal", False), ("/who", False)], saved(1)
        print("PASS a relaunch keeps the order and the pins, and a link's new tab opens below its own")
        close_window(browser)

    many = json.loads((profile / "session.json").read_text())
    many["tabs"] = [{"container": 2, "index": 0, "used": number, "history": [
        {"url": f"{site}/login?user={number}", "title": ""}]} for number in range(12)]
    (profile / "session.json").write_text(json.dumps(many))
    with foxcult() as browser:
        title("login user=11", 60)
        time.sleep(1)
        click(700, 496 - 48)  # The last row but one.
        title("login user=10")
        click(700, 496)
        title("login user=11")
        print("PASS a long list shows the selected tab and stays where it is when a tab changes")
        # Take the last tab, scroll its row out of view and drop it on the first.
        def scroll():
            session.pointer.wheel(-60)
            time.sleep(1)
            session.pointer.move(*tab(0))
        drag(0, 0, start=(700, 492), meanwhile=scroll)
        arranged(*[(f"/login?user={number}", False) for number in (11, *range(11))])
        click(*tab(1))
        title("login user=0")
        print("PASS a tab can be dragged through a long list with the wheel")
        close_window(browser)


def grouping():
    def saved(container=2):
        """Each of a Space's saved tabs, with the name of its group."""
        session = json.loads((profile / "session.json").read_text())
        names = {group["id"]: group["name"] for group in session["groups"]}
        return [(tab["history"][tab["index"]]["url"].removeprefix(site), names.get(tab["group"], ""))
                for tab in session["tabs"] if tab["container"] == container]
    def groups():
        return [(group["name"], group["container"], group["collapsed"])
                for group in json.loads((profile / "session.json").read_text())["groups"]]
    def arranged(*tabs):
        wait(f"tabs {tabs}", lambda: saved() == [*tabs], 20)
    def group_menu(number, item):
        """Right-click a tab and choose New group (0), No group (1) or a group of the Space (2)."""
        tab_menu(number, 3)
        time.sleep(0.5)
        pixels("group-menu")
        click(500, menu_item(number, 3 + item))
    def choose(number, item):
        """Right-click a group and choose Rename group (0) or Ungroup tabs (1)."""
        x, y = group(number)
        click(x, y, right=True)
        time.sleep(0.5)
        click(x, y + 19 + 28 * item)

    with foxcult() as browser:
        first_tab()
        space("Personal")
        title("")
        visit("/login?user=Personal")
        title("login user=Personal")
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        for path in ("/plain", "/who", "/link"):
            new_tab()
            visit(path)
            title({"/who": "who user=Work"}.get(path, path[1:]))
        click(*tab(2))
        title("who user=Work")
        visit("/plain")  # Going back tells this one from the first.
        title("plain")

        group_menu(2, 0)
        dialog()
        keys("Reading", "-k", "Return")
        dialog(False)
        GROUPS.append(2)
        arranged(("/login?user=Work", ""), ("/plain", ""), ("/plain", "Reading"), ("/link", ""))
        group_menu(1, 2)
        GROUPS[0] = 1
        arranged(("/login?user=Work", ""), ("/plain", "Reading"), ("/plain", "Reading"),
                 ("/link", ""))
        choose(0, 0)
        dialog()
        keys("Later", "-k", "Return")
        dialog(False)
        arranged(("/login?user=Work", ""), ("/plain", "Later"), ("/plain", "Later"), ("/link", ""))
        print("PASS a tab's menu puts it in a new group or in one of its Space, and a group takes "
              "another name")

        LOGINS.clear()
        click(*group(0))
        wait("collapsed group", lambda: groups() == [("Later", 2, True)], 20)
        pixels("collapsed")
        click(*tab(2))  # Below the group and its selected tab.
        title("link")
        click(*tab(1))  # The same tab, now right below the group.
        time.sleep(0.5)
        title("link")
        click(*group(0))
        wait("expanded group", lambda: groups() == [("Later", 2, False)], 20)
        pixels("expanded")
        click(*tab(2))
        title("plain")
        assert not LOGINS, LOGINS
        back()
        title("who user=Work")
        keys("-M", "alt", "-k", "Right", "-m", "alt")
        title("plain")
        print("PASS a collapsed group shows only its selected tab, and its tabs stay loaded")

        drag(3, 2)
        arranged(("/login?user=Work", ""), ("/plain", "Later"), ("/link", "Later"),
                 ("/plain", "Later"))
        drag(0, 0, end=group(0))
        GROUPS[0] = 0
        arranged(("/login?user=Work", "Later"), ("/plain", "Later"), ("/link", "Later"),
                 ("/plain", "Later"))
        click(*tab(0))
        title("login user=Work")
        step("Prior")
        GROUPS[0] = 1
        arranged(("/login?user=Work", ""), ("/plain", "Later"), ("/link", "Later"),
                 ("/plain", "Later"))
        drag(2, 0)
        GROUPS[0] = 2
        arranged(("/link", ""), ("/login?user=Work", ""), ("/plain", "Later"), ("/plain", "Later"))
        click(*group(0))
        wait("collapsed group", lambda: groups() == [("Later", 2, True)], 20)
        drag(0, 0, end=group(0))
        GROUPS[0] = 1
        arranged(("/login?user=Work", ""), ("/plain", "Later"), ("/plain", "Later"), ("/link", ""))
        click(*group(0))
        wait("expanded group", lambda: groups() == [("Later", 2, False)], 20)
        print("PASS dragging and Ctrl+Shift+PageUp move a tab into a group and out of it, and past "
              "a collapsed one")

        tab_menu(1, 2)  # Pin
        GROUPS[0] = 2
        arranged(("/plain", ""), ("/login?user=Work", ""), ("/plain", "Later"), ("/link", ""))
        drag(0, 0, end=group(0))
        drag(0, 2)
        tab_menu(0, 3)  # A pinned tab cannot go in a group.
        keys("-k", "Escape")
        keys("-k", "Escape")
        tab_menu(0, 2)  # Unpin
        space("Personal")
        title("login user=Personal")
        above, GROUPS[:] = GROUPS[:], []
        group_menu(0, 2)  # Where the group of Work would be.
        keys("-k", "Escape")
        keys("-k", "Escape")
        space("Work")
        GROUPS[:] = above
        time.sleep(1.5)
        arranged(("/plain", ""), ("/login?user=Work", ""), ("/plain", "Later"), ("/link", ""))
        assert saved(1) == [("/login?user=Personal", "")], saved(1)
        print("PASS a pinned tab leaves its group and joins none, and a group is offered in its own "
              "Space only")

        tab_menu(0, 6)  # Close it, so that the list does not scroll.
        GROUPS[0] = 1
        group_menu(2, 2)
        click(*tab(2))
        title("link")
        time.sleep(0.5)
        click(300, 300)
        title("who user=Work")
        joined = [("/login?user=Work", ""), ("/plain", "Later"), ("/link", "Later"), ("/who", "Later")]
        arranged(*joined)
        tab_menu(1, 0)  # Duplicate
        title("plain")
        close_tab()
        title("who user=Work")
        undo()  # The reopened tab is in the group only if the duplicate was.
        title("plain")
        arranged(*joined, ("/plain", "Later"))
        close_tab()
        title("who user=Work")
        close_tab()
        title("link")
        group_menu(0, 0)
        dialog()
        keys("Alone", "-k", "Return")
        dialog(False)
        GROUPS[:] = 0, 1
        wait("second group", lambda: groups() == [("Later", 2, False), ("Alone", 2, False)], 20)
        tab_menu(0, 6)  # Close
        GROUPS[:] = 0,
        undo()
        title("login user=Work")
        click(*group(0))
        wait("one group", lambda: groups() == [("Later", 2, True)], 20)
        arranged(("/plain", "Later"), ("/link", "Later"), ("/login?user=Work", ""))
        print("PASS a link's new tab, a duplicate and a reopened tab join the group, and a group "
              "goes away with its last tab")
        kept = saved()
        close_window(browser)

    LOGINS.clear()
    with foxcult() as browser:
        title("login user=Work", 60)
        time.sleep(1.5)
        pixels("relaunched")
        assert (saved(), groups()) == (kept, [("Later", 2, True)]), (saved(), groups())
        step("Prior")  # A collapsed group counts as one row.
        arranged(("/login?user=Work", ""), ("/plain", "Later"), ("/link", "Later"))
        step("Next")
        arranged(("/plain", "Later"), ("/link", "Later"), ("/login?user=Work", ""))
        click(*group(0))
        wait("expanded group", lambda: groups() == [("Later", 2, False)], 20)
        step("Prior")
        arranged(("/plain", "Later"), ("/login?user=Work", "Later"), ("/link", "Later"))
        step("Next")
        arranged(("/plain", "Later"), ("/link", "Later"), ("/login?user=Work", "Later"))
        step("Next")
        arranged(("/plain", "Later"), ("/link", "Later"), ("/login?user=Work", ""))
        drag(1, 3)  # Below the last tab.
        arranged(("/plain", "Later"), ("/login?user=Work", ""), ("/link", ""))
        print("PASS a relaunch keeps the groups, and a tab can leave one at the end of the list")
        choose(0, 1)
        GROUPS.clear()
        arranged(("/plain", ""), ("/login?user=Work", ""), ("/link", ""))
        assert groups() == [], groups()
        assert LOGINS == ["user=Work"], LOGINS
        click(*tab(2))
        title("link")
        click(*tab(0))
        title("plain")
        print("PASS ungrouping leaves the tabs open in their order")
        drag(1, 2, meanwhile=close_tab)
        arranged(("/link", ""), ("/login?user=Work", ""))
        print("PASS a tab that is dragged while another one closes goes where it is dropped")
        close_window(browser)


def send(*arguments, **environment):
    """Launch Foxcult while another launch has the profile. It hands over its address and ends."""
    run = subprocess.run([BUILD / "foxcult", *arguments], env={**session.env, **environment},
                         capture_output=True, timeout=30)
    assert run.returncode == 0, run


def browsers(program=None):
    """The Foxcult processes that use this part's home."""
    program = program or BUILD / "foxcult-browser"
    found = []
    for process in Path("/proc").glob("[0-9]*"):
        try:
            if (os.readlink(process / "exe") == str(program)
                    and f"HOME={session.env['HOME']}\0".encode()
                    in (process / "environ").read_bytes()):
                found.append(int(process.name))
        except OSError:
            pass
    # Without the children that have not become the engine's page process yet.
    return [pid for pid in found if int(status(pid)["PPid"]) not in found]


def asked_for():
    return [(path.removeprefix("/who?n="), cookie) for path, cookie in REQUESTS
            if path.startswith("/who?n=")]


def answers():
    """Whether the picker shows Cancel as ready, with its text in full brightness."""
    at = pixels("picker")
    def ready(top):
        seen = [at(x, y) for x in range(535, 595) for y in range(top, top + 15)]
        return max(map(min, seen)) > 200 and sum(map(on_button, seen)) > len(seen) // 2
    # With two choices or three, below an address of one line or two.
    return any(map(ready, (351, 360, 366, 375)))


def answer_picker(*pressed):
    wait("picker", answers)  # It answers nothing at first.
    keys(*pressed)


def requested(count):
    wait(f"{count} requests", lambda: len(asked_for()) >= count)
    time.sleep(0.5)
    assert len(asked_for()) == count, asked_for()


def sending():
    def heard(message):
        """Connect to the socket directly. Returns the answer, empty once it hangs up."""
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(10)
            client.connect(str(listener))
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                client.sendall(message)
                return client.recv(8)
            return b""

    listener = profile.parent / "socket"
    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        close_window(browser)
    assert not listener.exists()

    with foxcult(f"{site}/who?n=first") as browser:
        wait("socket", listener.is_socket)
        senders = [subprocess.Popen([BUILD / "foxcult", f"{site}/who?n={name}"], env=session.env)
                   for name in ("second", "third")]
        assert [sender.wait(30) for sender in senders] == [0, 0]
        title("login user=Work", 60)
        time.sleep(1)
        assert not asked_for(), asked_for()
        # A child that Gecko is just starting looks like a second one for a moment.
        wait("one browser process", lambda: browsers() == [browser.pid], 10)
        pixels("queued")
        answer_picker("-k", "Return")  # Work, the current Space.
        title("who user=Work")
        requested(1)
        answer_picker("-k", "Down", "-k", "Return")  # Personal.
        title("who")
        requested(2)
        assert asked_for()[0] == ("first", "user=Work"), asked_for()
        assert asked_for()[1][0] in ("second", "third") and asked_for()[1][1] is None, asked_for()
        answer_picker("-k", "Escape")  # Only the one that is showing.
        send(f"{site}/who?n=running")
        time.sleep(1)
        requested(2)
        answer_picker("-k", "Return")
        requested(3)
        assert asked_for()[2] == ("running", None), asked_for()
        print("PASS links sent during a cold start and afterwards each wait for their own Space, "
              "and cancelling drops only one")

        for message in (b"javascript:alert(1)\n\n", b"file:///etc/passwd\n\n", b"nonsense\n\n",
                        f"{site}/who?n=bad\n\nmore".encode(), f"{site}/who?n=bad\n".encode(),
                        f"{site}/who?n=bad two\n\n".encode(), b"a" * 100_000 + b"\n\n", b""):
            assert heard(message) == b"", message[:40]
        slow = [socket.socket(socket.AF_UNIX) for _ in range(20)]
        for client in slow:
            client.connect(str(listener))
            with contextlib.suppress(BrokenPipeError):
                client.sendall(f"{site}/who?n=bad".encode())
        started = time.monotonic()
        # Waits until the slow ones are dropped. Its token is one that no desktop would make.
        send(f"{site}/who?n=after", XDG_ACTIVATION_TOKEN="two words")
        assert time.monotonic() - started < 8
        for client in slow:
            client.settimeout(5)
            with contextlib.suppress(ConnectionResetError):
                assert client.recv(8) == b""
            client.close()
        answer_picker("-k", "Return")
        requested(4)
        assert asked_for()[3][0] == "after", asked_for()
        print("PASS malformed, oversized and slow senders are dropped without any effect")

        other = subprocess.Popen([BUILD / "foxcult", f"{site}/who?n=other"],
                                 env={**session.env, "XDG_DATA_HOME": str(data / "second")},
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait("a second Foxcult", lambda: len(windows()) == 2, 60)
        other.kill()
        other.wait()
        wait("one window", lambda: len(windows()) == 1)
        send()
        time.sleep(1)
        assert len(windows()) == 1 and browsers() == [browser.pid], (windows(), browsers())
        requested(4)
        print("PASS another data directory has its own Foxcult, and a launch without an address "
              "starts nothing")
        browser.kill()
        browser.wait()
    assert listener.is_socket()

    real = data / "real"
    with foxcult() as browser:
        title("who", 60)  # The current Space's tab, saved before the crash.
        send(f"{site}/who?n=recovered")
        answer_picker("-k", "Escape")
        print("PASS a socket left by a crash does not block the next launch")

        listener.rename(real)
        with socket.socket(socket.AF_UNIX) as trap:
            trap.bind(str(data / "trap"))
            trap.listen()
            trap.setblocking(False)
            listener.symlink_to(data / "trap")
            second = subprocess.Popen([BUILD / "foxcult", f"{site}/who?n=link"], env=session.env,
                                      stderr=subprocess.PIPE)
            wait("second window", lambda: len(windows()) == 2)
            pixels("unreachable")
            second.kill()
            assert b"already running" in second.communicate()[1]
            try:
                trap.accept()
                raise SystemExit("FAIL a link in place of the socket was followed")
            except BlockingIOError:
                pass
        print("PASS a link in place of the socket is not followed, and the address is shown")

        # A launch while the window closes starts a Foxcult of its own.
        wait("one window", lambda: len(windows()) == 1)
        session.sway('[app_id="foxcult"] kill')
        next_one = subprocess.Popen([BUILD / "foxcult", f"{site}/who?n=next"], env=session.env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            assert browser.wait(30) == 0
            wait("the next Foxcult", lambda: browsers() == [next_one.pid] and listener.is_socket()
                 and not listener.is_symlink() and len(windows()) == 1, 60)
            title("who", 60)
            answer_picker("-k", "Return")
            wait("its link", lambda: asked_for()[-1][0] == "next")
            assert [name for name, _ in asked_for()].count("next") == 1, asked_for()
            session.sway('[app_id="foxcult"] kill')
            assert next_one.wait(30) == 0
        finally:
            next_one.kill()
    print("PASS a launch while Foxcult closes starts it again with the address")


def interrupting():
    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        space("Personal")
        title("")
        visit("/who")
        title("who")
        send(f"{site}/who?n=typed")
        # Someone typing as the picker appeared. Up would choose Work, which has a login.
        keys("-k", "Up", "-k", "Return", "-s", "300", "-k", "Escape")
        time.sleep(1)
        requested(0)
        answer_picker("-k", "Return")
        requested(1)
        click(784, 56)  # New Space, whose name has the keys.
        time.sleep(0.5)
        send(f"{site}/who?n=dialog")
        time.sleep(1.5)
        pixels("dialog-first")
        keys("name", "-k", "Escape")  # Closes that dialog, not the picker.
        answer_picker("-k", "Return")
        requested(2)
        click(700, 226, right=True)  # A tab's menu.
        send(f"{site}/who?n=menu")
        time.sleep(1.5)
        keys("-k", "Escape")
        answer_picker("-k", "Return")
        requested(3)
        assert [name for name, _ in asked_for()] == ["typed", "dialog", "menu"], asked_for()
        assert asked_for()[0][1] is None, asked_for()
        print("PASS a link that arrives during typing or another dialog is not answered by it")

        visit("/later")
        title("later")
        send(f"{site}/who?n=download")
        time.sleep(5)  # The download's question comes on top of the picker.
        pixels("download-over-picker")
        keys("-k", "Escape")
        answer_picker("-k", "Return")
        requested(4)
        visit("/later")
        title("later")
        click(784, 56)  # New Space
        send(f"{site}/who?n=under")
        time.sleep(5)
        keys("-k", "Escape")  # Only the download, on top of New Space.
        time.sleep(1.5)
        pixels("download-over-dialog")
        keys("-k", "Return")  # To the name, which is still empty.
        time.sleep(1)
        requested(4)
        keys("name", "-k", "Escape")
        answer_picker("-k", "Return")
        requested(5)
        assert [name for name, _ in asked_for()[3:]] == ["download", "under"], asked_for()
        print("PASS a download's question leaves the keys with the picker or dialog under it")

        send(f"{site}/late")
        answer_picker("-k", "Return")
        title("late")
        keys("k")
        title("late k")
        print("PASS a link's page has the keys, also if its site answers late")

        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys(f"{site}/who?n=half")
        send(f"{site}/who?n=dropped")
        answer_picker("-k", "Escape")
        keys("typed", "-k", "Return")
        requested(6)
        assert asked_for()[5][0] == "halftyped", asked_for()
        visit("/plain")
        title("plain")
        ask_to_save("/file")
        click(SAVE_AS, ANSWER)
        chooser()
        replaced((300, NAME), "half")
        send(f"{site}/who?n=dropped")
        answer_picker("-k", "Escape")
        keys("typed", "-k", "Return")
        saved(data / "home/Downloads/halftyped", REPORT)
        requested(6)
        print("PASS a link that arrives leaves a half-typed address or file name as it was")

        label = "a" * 60
        send(f"http://accounts.bank.example.{label}.{label}.evil.localhost/{label}")
        time.sleep(1.5)
        pixels("long")
        keys("-k", "Escape")
        close_window(browser)


def linking():
    with foxcult(f"{site}/who") as browser:
        first_tab()
        time.sleep(1.2)  # The picker answers nothing at first.
        keys("-k", "Return")  # Unassigned, where the blank tab is.
        title("who")
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        close_window(browser)

    def refused(address, reason):
        """Start another Foxcult, which explains itself in a window and leaves the first one alone."""
        second = subprocess.Popen([BUILD / "foxcult", address], env=session.env,
                                  stderr=subprocess.PIPE)
        wait("second window", lambda: len(windows()) == 2)
        pixels("refused")
        second.kill()
        printed = second.communicate()[1]
        assert reason in printed and address.encode() not in printed, printed

    LOGINS.clear()
    with foxcult(f"{site.replace('127.0.0.1', 'bücher.localhost')}/who") as browser:
        title("login user=Work", 60)
        time.sleep(2)
        pixels("link")
        keys("-k", "Escape")
        time.sleep(1)
        title("login user=Work")
        assert LOGINS == ["user=Work"], LOGINS  # The reopened tab.
        print("PASS a link given at launch waits for a Space, and cancelling asks no site for it")
        for address in ("javascript:alert(1)", "file:///etc/passwd", "http:///who", "nonsense"):
            refused(address, b"cannot open this address")
        title("login user=Work")
        assert LOGINS == ["user=Work"], LOGINS
        print("PASS Foxcult refuses other addresses")
        close_window(browser)

    with foxcult(f"{site}/who") as browser:
        title("login user=Work", 60)
        time.sleep(2)
        keys("-k", "Return")  # The current Space.
        title("who user=Work")
        close_tab()
        title("login user=Work")
        close_window(browser)
    lose(2)
    LOGINS.clear()
    with foxcult(f"{site}/who") as browser:
        title("login user=Work", 60)
        wait("missing Space", lambda: spaces()[0]["missing"])
        time.sleep(2)
        pixels("link-missing")
        keys("-k", "Return")  # Personal. Work is not offered.
        title("who")
        assert LOGINS == ["user=Work", None], LOGINS
        close_window(browser)
    tabs = json.loads((profile / "session.json").read_text())["tabs"]
    assert [tab["container"] for tab in tabs] == [0, 2, 1], tabs
    print("PASS a link opens in the chosen Space with its login, and never in one whose container "
          "is missing")


@contextlib.contextmanager
def sound_card():
    """Give the private session a sound card that only a recorder hears. It opens no real one."""
    started = []
    def start(*command):
        started.append(subprocess.Popen(command, env=session.env, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL))
    try:
        start("pipewire")
        wait("pipewire", (session.runtime / "pipewire-0").exists)
        start("wireplumber", "-p", "policy")
        start("pipewire-pulse")
        wait("null sink", lambda: subprocess.run(
            ["pactl", "load-module", "module-null-sink", "sink_name=card"], env=session.env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0)
        yield
    finally:
        for process in reversed(started):
            process.terminate()
            process.wait()


def heard():
    """Whether the private sound card plays anything but silence for a quarter of a second."""
    with subprocess.Popen(["timeout", "10", "parec", "--device=card.monitor", "--raw"], env=session.env,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as recorder:
        sound = recorder.stdout.read(44100)
        recorder.terminate()
    assert len(sound) == 44100, "the sound card records"
    return any(sound)


def showing():
    def shows(number, color):
        """Wait for a tab's icon, or None while it loads."""
        x, y = 620, tab(number)[1]
        def shown():
            at = pixels(f"icon-{number}")
            found = [near(at(x - 6, y - 5), known) for known in (ICON, (0x21, 0x56, 0x4C), LINE)]
            return not any(found) if color is None else near(at(x - 6, y - 5), color)
        wait(f"icon {color} of tab {number}", shown, 10)

    def button(number, muted):
        """The position of a tab's sound button, which is red when muted and else green."""
        at = pixels("sound")
        y = tab(number)[1]
        for x in range(746, 768):
            for dy in range(-12, 13):
                red, green, _ = at(x, y + dy)
                if (red if muted else green) - (green if muted else red) > 60:
                    return x, y + dy

    def sounds(number, muted):
        return wait(f"{'muted' if muted else 'playing'} sound button of tab {number}",
                    lambda: button(number, muted), 10)

    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        shows(0, LINE)
        visit("/icon")
        title("icon")
        shows(0, ICON)
        visit("/who")
        title("who user=Work")
        shows(0, LINE)
        back()
        title("icon kept")
        time.sleep(1)
        shows(0, ICON)
        new_tab()
        visit("/vector")
        title("vector")
        shows(1, (0x21, 0x56, 0x4C))
        shows(0, ICON)
        new_tab()
        visit("/huge")
        title("huge")
        shows(2, LINE)
        assert ("/icon.png", "user=Work") in FETCHED and ("/icon.svg", "user=Work") in FETCHED, FETCHED
        assert {login for _, login in FETCHED[1:]} == {"user=Work"}, FETCHED
        print("PASS a tab shows its page's icon, loaded with its Space's login, or a letter")
        visit("/slow")
        title("slow")
        shows(2, None)
        shows(2, LINE)
        print("PASS a tab shows when its page is still loading")

        with sound_card():
            visit("/sound")
            title("sound")
            click(300, 300)
            title("playing")
            sounds(2, False)
            wait("sound", heard)
            click(*tab(0))
            title("icon kept")
            click(*sounds(2, False))
            sounds(2, True)
            wait("silence", lambda: not heard())
            title("icon kept")
            click(*tab(2))
            title("playing")
            click(300, 300)
            title("quiet")
            click(300, 300)
            title("playing")
            sounds(2, True)
            time.sleep(1)
            assert not heard(), "a muted tab stays silent"
            click(*sounds(2, True))
            sounds(2, False)
            wait("sound", heard)
            click(*sounds(2, False))
            sounds(2, True)
            go(f"{site.replace('127.0.0.1', 'localhost')}/sound")
            title("sound")
            click(300, 300)
            title("playing")
            sounds(2, True)
            time.sleep(1)
            assert not heard(), "a muted tab stays silent on another site"
            click(*tab(0))
            title("icon kept")
            click(*sounds(2, True))
            sounds(2, False)
            wait("sound", heard)
            click(*tab(2))
            title("playing")
            click(300, 300)
            title("quiet")
            wait("no sound button", lambda: not button(2, False))
            print("PASS a tab that plays sound can be muted without selecting it, and stays muted")
        close_window(browser)


def dialog(shown=True):
    """Wait until a dialog is open, which dims the address field a little, or until it is closed."""
    wait("dialog" if shown else "closed dialog",
         lambda: shown == (pixels("dialog")(500, 20) != FIELD), 10)


def essential(number):
    """The middle of an Essential above the Spaces."""
    return 618 + 36 * number, 58


def essentials():
    def looks(*colors):
        def shown():
            at = pixels("essentials")
            return all(near(at(essential(i)[0] - 6, essential(i)[1] - 5), color)
                       for i, color in enumerate(colors))
        wait(f"Essentials {colors}", shown, 10)
    def edit(number, *typed):
        """Open an Essential's editor, where Tab goes from the name to the address, the Space,
        Move left, Move right and Remove."""
        click(*essential(number), right=True)
        dialog()
        pixels("essential-editor")
        keys(*typed)
        time.sleep(0.5)
    def saved():
        return json.loads((profile / "session.json").read_text())
    tabbed = ("-k", "Tab")
    everything = ("-M", "ctrl", "a", "-m", "ctrl")

    with foxcult() as browser:
        first_tab()
        space("Personal")
        title("")
        visit("/login?user=Personal")
        title("login user=Personal")
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        visit("/who")
        title("who user=Work")
        tab_menu(0, 5)
        dialog()
        pixels("new-essential")
        keys("Account", "-k", "Return")
        ESSENTIALS.append("Account")
        looks(LINE)
        LOGINS.clear()
        new_tab()
        click(*essential(0))
        title("who user=Work")
        assert not LOGINS, LOGINS
        space("Personal")
        title("login user=Personal")
        click(*essential(0))
        click(*essential(0))  # Before the tab is there.
        title("who user=Personal")
        assert LOGINS == ["user=Personal"], LOGINS
        click(*essential(0))
        click(*tab(0))
        title("login user=Personal")
        click(*essential(0))
        title("who user=Personal")
        assert LOGINS == ["user=Personal"], LOGINS
        print("PASS an Essential opens one tab in each Space, with that Space's login")

        close_tab()
        title("login user=Personal")
        click(*essential(0))
        title("who user=Personal")
        assert LOGINS == ["user=Personal"] * 2, LOGINS
        close_tab()
        title("login user=Personal")
        undo()
        title("who user=Personal")
        wait("reopened page", lambda: len(LOGINS) == 3, 10)
        click(*tab(0))
        title("login user=Personal")
        LOGINS.clear()
        click(*essential(0))
        title("who user=Personal")
        assert not LOGINS, LOGINS
        print("PASS an Essential opens its tab again after it was closed, or finds the reopened one")

        space("Unassigned")
        title("")
        visit("/icon")
        title("icon")
        tab_menu(0, 5)
        dialog()
        keys("-k", "Return")
        ESSENTIALS.append("icon")
        looks(LINE, ICON)
        edit(1, *tabbed * 3, "-k", "space", "-k", "Escape")  # Move left
        looks(ICON, LINE)
        edit(1, "Plain", *tabbed, *everything, "ftp://example.com", "-k", "Return",
             *everything, f"{site}/plain", "-k", "Return")
        click(*essential(1))
        title("plain")
        click(*essential(0))
        title("icon")
        click(*essential(1))
        title("plain")
        space("Personal")
        title("who user=Personal")
        click(*tab(0))
        title("login user=Personal")
        click(*essential(1))
        title("who user=Personal")
        print("PASS an Essential shows its site's icon, moves and takes another name and address")
        close_window(browser)
    assert [(each["name"], each["url"]) for each in saved()["essentials"]] \
        == [("icon", f"{site}/icon"), ("Plain", f"{site}/plain")], saved()["essentials"]
    names = {each["id"]: each["name"] for each in saved()["essentials"]}
    opened = [(each["container"], each["history"][each["index"]]["url"].removeprefix(site),
               names.get(each["essential"])) for each in saved()["tabs"]]
    assert sorted(opened) == [(0, "/icon", "icon"), (0, "/plain", "Plain"),
                              (1, "/login?user=Personal", None), (1, "/who", "Plain"),
                              (2, "/who", "Plain")], opened

    LOGINS.clear()
    with foxcult() as browser:
        title("who user=Personal", 60)
        looks(ICON, LINE)
        click(*tab(0))
        title("login user=Personal")
        click(*essential(1))
        title("who user=Personal")
        assert LOGINS == ["user=Personal"] * 2, LOGINS
        space("Unassigned")
        title("plain")
        click(*essential(0))
        title("icon")
        print("PASS a relaunch keeps the Essentials and their tabs")
        for left in (1, 0):
            edit(0, *tabbed * 5, "-k", "space")  # Remove
            ESSENTIALS.pop(0)
            wait("removal", lambda: len(saved()["essentials"]) == left)
            title("icon")
        click(*tab(1))
        title("plain")
        close_window(browser)
    assert len(saved()["tabs"]) == 5 and not any(each["essential"] for each in saved()["tabs"])
    print("PASS removing an Essential leaves its tabs open")


def assigning():
    down, tabbed = ("-k", "Down"), ("-k", "Tab")
    # From the name to the Space, and back to the address, where Return saves.
    def choose(number):
        return *tabbed * 2, *down * number, "-M", "shift", *tabbed, "-m", "shift", "-k", "Return"
    def quiet():
        """Nothing loads while an Essential's Space cannot have tabs."""
        dialog()
        time.sleep(1.5)
        pixels("offer")
        assert not LOGINS, LOGINS
    with foxcult() as browser:
        first_tab()
        for name in "Work", "Personal":
            space(name)
            title("")
            visit(f"/login?user={name}")
            title(f"login user={name}")
        visit("/who")
        title("who user=Personal")
        tab_menu(0, 5)
        dialog()
        keys("Fixed", *choose(2))
        ESSENTIALS.append("Fixed")
        space("Work")
        title("login user=Work")
        visit("/who")
        title("who user=Work")
        tab_menu(0, 5)
        dialog()
        keys(f"<img src='{site}/leak'>", "-k", "Return")  # A page's title can be this too.
        ESSENTIALS.append("Follows")
        LOGINS.clear()
        session.pointer.move(650, 400)
        session.pointer.move(*essential(1))
        time.sleep(2)
        assert near(pixels("tooltip")(650, 84), FIELD), "there is no tooltip"
        assert not LOGINS, "a name with markup loaded something"
        space("Unassigned")
        title("")
        click(*essential(0))
        title("who user=Personal")
        assert not LOGINS, LOGINS
        click(*essential(1))
        wait("second tab", lambda: LOGINS == ["user=Personal"])
        space("Unassigned")
        title("")  # Its blank tab is still there.
        click(*essential(0))
        title("who user=Personal")
        click(*tab(1))
        close_tab()
        time.sleep(1)
        close_tab()
        title("")
        LOGINS.clear()
        space("Work")
        title("who user=Work")
        click(*essential(1))
        title("who user=Work")
        assert not LOGINS, LOGINS
        click(*essential(0))
        title("who user=Personal")
        assert LOGINS == ["user=Personal"], LOGINS
        print("PASS an Essential with a Space of its own always opens there, and others beside it "
              "still follow the current Space")

        LOGINS.clear()
        space("Work")
        title("who user=Work")
        click(*essential(0), right=True)
        dialog()
        keys("-k", "Tab", "-k", "Tab", "-k", "Home", "-M", "shift", *tabbed, "-m", "shift", "-k", "Return")
        dialog(False)
        assert not LOGINS, LOGINS
        click(*essential(0))
        wait("tab in Work", lambda: LOGINS == ["user=Work"])
        title("who user=Work")
        space("Personal")
        title("who user=Personal")
        click(*essential(0), right=True)
        dialog()
        keys(*choose(2))
        dialog(False)
        LOGINS.clear()
        space("Work")
        title("who user=Work")
        click(*essential(0))
        title("who user=Personal")
        assert not LOGINS, LOGINS
        print("PASS giving an Essential another Space moves none of its tabs")

        edit_space("Personal")
        click(442, 294)  # Archive
        SPACES.remove("Personal")
        title("who user=Work")
        click(*essential(0))
        quiet()
        keys("-k", "Escape")
        title("who user=Work")
        dialog(False)
        click(*essential(0))
        dialog()
        click(448, 289)  # Open or Repair
        SPACES.insert(1, "Personal")
        title("who user=Personal")
        assert not spaces()[1]["archived"], spaces()
        space("Work")
        title("who user=Work")
        close_window(browser)
    lose(1)
    session_file = profile / "session.json"
    changed = json.loads(session_file.read_text())
    changed["essentials"].append({"id": "gone", "name": "Gone", "url": f"{site}/who", "container": 77})
    session_file.write_text(json.dumps(changed))

    LOGINS.clear()
    with foxcult() as browser:
        title("who user=Work", 60)
        wait("missing Space", lambda: spaces()[1]["missing"])
        wait("Work's own page", lambda: LOGINS == ["user=Work"])
        LOGINS.clear()
        click(*essential(2))  # Its Space is not in the list, so its editor opens.
        quiet()
        keys("-k", "Escape")
        dialog(False)
        click(*essential(0))
        quiet()
        click(448, 289)  # Open or Repair
        title("who user=Personal")  # Also the title that it was saved with.
        wait("Personal's page", lambda: LOGINS == ["user=Personal"])
        assert not spaces()[1]["missing"], spaces()
        print("PASS an Essential whose Space is archived or missing loads nothing until the user "
              "brings the Space back")
        close_window(browser)


def pages():
    for folder in (profile.parent, profile):
        folder.mkdir(mode=0o700)
    allow_unsigned()  # Only for the proxy.
    with foxcult() as browser:
        first_tab()
        visit("/program")
        title("program")
        click(300, 300)
        asked()
        pixels("program")
        answer(NO)
        asked(False)
        click(300, 300)  # A page that was refused is not asked again until it reloads.
        time.sleep(2)
        asked(False, 0.1)
        assert not opened.exists(), opened.read_text()
        keys("-k", "F5")
        time.sleep(1.5)
        click(300, 300)
        asked()
        answer(REMEMBER, YES)
        wait("test handler", opened.exists)
        click(300, 300)
        wait("second link", lambda: opened.read_text() == "foxcult-test:link\n" * 2)
        asked(False, 0.1)
        print("PASS a link to another program names the site and the program, and opens on Open")

        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys(f"{site.replace('127.0.0.1', 'localhost')}/login?user=first", "-k", "Return")
        title("login user=first")
        visit("/frame")
        title("frame no login")
        print("PASS other sites' frames see no login")

        visit("/ask")
        title("ask")
        click(300, 300)
        asked()
        pixels("ask")
        answer(NO)
        title("true 1 default")
        click(300, 300)
        title("true 2 default")
        asked(False, 0.1)
        keys("-k", "F5")
        title("ask")
        click(300, 300)
        asked()
        answer(REMEMBER, YES)
        title("true 1 granted")
        click(300, 300)
        title("true 2 granted")
        asked(False, 0.1)
        visit("/where")
        title("where")
        click(300, 300)
        asked()
        visit("/plain")
        title("plain")
        asked(False)
        visit("/where")
        title("where")
        click(300, 300)
        asked()
        answer(YES)
        titled("location (found|unknown) — Foxcult")
        print("PASS location and notifications wait for an answer, which can be remembered")

        visit("/stuck")
        titled(r"load 1 tick \d+ — Foxcult")
        click(300, 300)
        time.sleep(11)
        click(300, 300)  # Gecko asks once someone tries to use the page.
        asked(timeout=20)
        pixels("stuck")
        answer(NO)
        asked(False)
        asked(timeout=15)  # Still stuck, so it asks again.
        answer(YES)
        asked(False)
        stopped = windows()[0]["name"]
        time.sleep(1)
        assert windows()[0]["name"] == stopped, "the stopped page still runs"
        keys("-k", "F5")
        titled(r"load 2 tick [3-9] — Foxcult")
        print("PASS a stuck page can be stopped, and works again after a reload")

        visit("/agent")
        version = re.search(r"Firefox/(\d+)", next(iter(AGENTS)))[1]
        agent = f"Mozilla/5.0 (X11; Linux x86_64; rv:{version}.0) Gecko/20100101 Firefox/{version}.0"
        title(agent)
        assert AGENTS == {agent}, AGENTS
        print("PASS sites see desktop Firefox")

        go(f"localhost:{server.server_port}/plain")
        title("plain")
        go("foxcult.test/who")  # Through the proxy.
        title("who")
        TUNNELS.clear()
        go("two words")
        # Gecko's default engine for en-US. The proxy turns the search away.
        wait("search", lambda: "www.google.com:443" in TUNNELS)
        title("Problem loading page")
        for text in ("javascript:document.title='ran'", "data:text/html,<title>ran</title>",
                     "file:///etc/hostname"):
            TUNNELS.clear()
            go(text)
            wait(f"refused {text}", refused, 10)
            title("Problem loading page")
            assert "www.google.com:443" not in TUNNELS, text
            keys("-k", "Escape")
        go("foxcult.test/plain?a|b={c}")  # Characters that Gecko leaves unescaped.
        title("plain")
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys("foxcult.test/who", "-k", "Escape")
        keys("-M", "ctrl", "l", "-m", "ctrl", "-k", "Return")
        time.sleep(1.5)
        title("plain")
        # The answer may come before or after the new tab, but never loads in it.
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys("foxcult.test/who", "-k", "Return", "-M", "ctrl", "t", "-m", "ctrl")
        time.sleep(1.5)
        title("")
        close_tab()
        titled("(plain|who) — Foxcult")
        print("PASS the address field opens addresses without a scheme, searches for anything else "
              "and refuses other schemes; Escape and a new tab drop the draft")
        visit("/late")
        wait("request", lambda: REQUESTS[-1][0] == "/late")
        keys("-M", "ctrl", "l", "-m", "ctrl")
        title("late")
        keys(site + "/plain", "-k", "Return")
        title("plain")
        print("PASS a page that arrives after Ctrl+L leaves its address selected to type over")

        # Hold up the process that a new tab starts in. The page gets another one.
        before = page_processes(browser)
        opening = threading.Thread(target=new_tab)
        opening.start()
        end = time.monotonic() + 10
        while not (slow := page_processes(browser) - before) and time.monotonic() < end:
            pass
        assert slow, "the new tab started no process"
        for pid in slow:
            os.kill(pid, signal.SIGSTOP)
        opening.join()
        visit("/plain")
        title("plain")
        for pid in slow:
            os.kill(pid, signal.SIGCONT)
        time.sleep(2)
        title("plain")
        close_tab()
        title("plain")
        print("PASS a page stays when the process that its tab started in turns up late")

        visit("/size")  # A title of its own, so the page has loaded.
        title("600x480 at 1x")
        kill_pages(browser)
        wait("crash notice", lambda: near(pixels("crashed")(300, 100), START), 10)
        click(300, 300)  # Reload
        wait("page again", lambda: near(pixels("reloaded")(300, 100), (0x57, 0x41, 0x77)), 10)
        print("PASS a page whose process stops says so, and Reload brings it back")
        close_window(browser)

    before = tree(data / "share")
    with foxcult("--disposable", scale=2) as browser:
        first_tab(scale=2)
        space("Work")
        title("")
        visit("/size")
        title("600x480 at 2x")
        time.sleep(0.5)
        at = pixels("scaled")
        assert near(at(380, 460), (0x21, 0x56, 0x4C)), at(380, 460)
        assert near(at(420, 500), (0x57, 0x41, 0x77)), at(420, 500)
        click(190, 230)
        title("hit")
        assert list(session.runtime.glob("foxcult-*"))
        close_window(browser)
        assert not list(session.runtime.glob("foxcult-*")), "disposable profile left behind"
    assert tree(data / "share") == before
    print("PASS a disposable run at 2x scale leaves nothing behind")


def suggesting():

    def write(text):
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys(text)
    def offered(count, chosen=None, name="suggestions"):
        """Wait until the list has this many rows, and this one is chosen."""
        def shown():
            at = pixels(name)
            return [next((kind for kind, color in dict(row=START, chosen=CHOSEN).items()
                          if near(at(595, 50 + 44 * i), color)), None) for i in range(count + 1)
                    ] == ["chosen" if i == chosen else "row" for i in range(count)] + [None]
        wait(f"{count} suggestions, {chosen} chosen", shown, 10)
    def typed(text):
        keys("k")
        title(text)
    def loaded():
        return [path for path, _ in REQUESTS if path.startswith("/note")]

    with foxcult() as browser:
        first_tab()
        for name in "Personal", "Work":
            space(name)
            title("")
            visit(f"/login?user={name}")
            title(f"login user={name}")
            visit("/note?quokka")
            title("quokka")
        new_tab()
        visit("/note?quokka-photos")
        title("quokka-photos")
        tab_menu(1, 5)  # Add to Essentials
        dialog()
        keys("Quokka album", "-k", "Return")
        ESSENTIALS.append("Quokka album")
        wait("Essential", lambda: near(pixels("essential")(612, 53), LINE), 10)
        close_tab()
        title("quokka")
        new_tab()
        visit("/note?quokka-facts")
        title("quokka-facts")
        visit("/note?start")
        title("start")

        REQUESTS.clear()
        write("QUOK")
        offered(4)
        keys("-k", "Down")
        offered(4, 0)
        keys("-k", "Return")
        title("quokka")
        offered(0)
        typed("quokka k user=Work")
        click(*tab(1))
        title("start")
        write("quokka note")
        offered(4)
        keys("-k", "Down", "-k", "Down", "-k", "Down", "-k", "Up")
        offered(4, 1)
        keys("-k", "Return")
        title("quokka")
        typed("quokka k user=Personal")
        assert not loaded(), f"a tab loaded again: {REQUESTS}"
        print("PASS the keyboard picks one of two tabs with one title, and goes to its Space")

        space("Work")
        title("start")
        write("quok")
        offered(4)
        keys("-k", "Up")
        offered(4, 3)
        keys("-k", "Return")
        title("quokka-facts")
        typed("quokka-facts k user=Work")
        assert loaded() == ["/note?quokka-facts"], REQUESTS
        write("quok")
        offered(3)
        click(300, 40 + 44 * 2 + 22)
        title("quokka-photos")
        typed("quokka-photos k user=Work")
        print("PASS a page from the history opens in this tab, and an Essential in its own")

        click(*tab(1))
        title("quokka-facts k user=Work")
        REQUESTS.clear()
        write("quok")
        keys("-k", "Down")
        offered(3, 0)
        keys("-k", "Escape")
        offered(0)
        typed("quokka-facts k user=Work")
        write("quok")
        keys("-k", "Down")
        offered(3, 0)
        keys("a")
        offered(0)
        keys("-k", "BackSpace")
        offered(3)
        keys("-k", "Down")
        offered(3, 0)
        keys("-k", "Up")
        offered(3)
        assert not loaded(), REQUESTS
        write(f"{site}/note?quokka")
        offered(3)
        keys("-k", "Down")
        offered(3, 0)
        click(784, tab(0)[1])  # Close the chosen tab.
        offered(3)
        keys("-k", "Return")
        title("quokka")
        assert loaded() == ["/note?quokka"], REQUESTS
        print("PASS nothing opens after Escape, more typing or the end of the chosen tab")

        new_tab()
        write("quok")
        # The start page looks like a row, so find the letter of the first one.
        wait("suggestions", lambda: near(pixels("suggestions")(131, 57), LINE), 10)
        click(300, 62)
        title("quokka")
        rows(2)  # The blank tab made way.
        tool(9)
        pixels("tools")
        write("facts")
        time.sleep(1)
        offered(0)
        keys("-k", "Escape")
        write("quok")
        offered(2)
        keys("-k", "Down")
        offered(2, 0)
        keys("-k", "Escape")
        visit("/note?plain")
        title("plain")
        close_window(browser)
    with foxcult() as browser:
        title("plain")
        write("facts")
        time.sleep(1)
        offered(0)
        keys("-k", "Escape")
        tool(9)
        write("facts")
        offered(1)
        print("PASS the history can be left out, and the choice is kept")
        close_window(browser)


def finding():
    def bar(shown=True):
        wait(f"find bar {'shown' if shown else 'gone'}",
             lambda: near(pixels("find")(300, 480), LINE) == shown, 10)
    def red():
        """Whether the bar says that nothing was found."""
        at = pixels("not-found")
        return any(at(x, y)[0] > at(x, y)[1] + 90 for x in range(270, 380) for y in range(485, 515))

    with foxcult() as browser:
        first_tab()
        visit("/words")
        title("words")
        keys("-M", "ctrl", "f", "-m", "ctrl")
        bar()
        keys("fox")
        title("Fox in one")
        keys("-k", "Return")
        title("fox in two")
        keys("-k", "F3")
        title("fox in three")
        pixels("found")
        keys("-k", "Return")
        title("Fox in one")
        keys("-M", "shift", "-k", "Return", "-m", "shift")
        title("fox in three")
        assert not red()
        keys("es")
        title("foxes in three")
        keys("x")
        wait("not found", red, 10)
        keys("-k", "F5")
        title("words")
        wait("no result for the new page", lambda: not red(), 10)
        bar()
        keys("-k", "Escape")
        bar(False)
        tool(0)
        bar()
        keys("a fox")
        title("a fox in two")
        new_tab()
        bar(False)
        visit("/words")
        title("words")
        keys("-M", "ctrl", "f", "-m", "ctrl")
        bar()
        click(*tab(0))
        bar(False)
        title("a fox in two")
        keys("k")
        title("typed k")  # The page has the focus that the bar had.
        print("PASS Find in page selects each match in turn, says when there is none, and closes "
              "with Escape or a change of tab")

        visit("/fox.pdf")
        title("fox.pdf")
        def marked():
            at = pixels("pdf")
            return any(max(at(x, y)) > min(at(x, y)) + 15 for x in range(60, 540, 5)
                       for y in range(60, 380, 5))  # The page itself is black on white.
        wait("PDF", lambda: near(pixels("pdf")(300, 100), (255, 255, 255)), 20)
        assert not marked()
        keys("-M", "ctrl", "f", "-m", "ctrl")
        keys("fox")
        wait("match in the PDF", marked, 20)
        assert not red()
        keys("zz")
        wait("not found in the PDF", red, 10)
        keys("-k", "Escape")
        print("PASS Find in page searches a PDF")

        other = site.replace("127.0.0.1", "localhost")
        visit("/zoom")
        title("100 480")
        keys("-M", "ctrl", "-k", "equal", "-m", "ctrl")
        title("109 440")  # 110 %, which Gecko rounds.
        tool(1)
        title("120 400")
        tool(2)
        title("109 440")  # 110 %, which Gecko rounds.
        held = subprocess.Popen(["wtype", "-M", "ctrl", "-s", "2500", "-m", "ctrl"], env=session.env)
        time.sleep(0.8)
        session.pointer.move(300, 300)
        session.pointer.wheel(-4)  # 60 pixels, like one step of a real wheel.
        title("120 400")
        held.wait()
        new_tab()
        visit("/zoom")
        title("120 400")
        go(f"{other}/zoom")
        title("100 480")
        visit("/zoom")
        title("120 400")
        visit("/fox.pdf")
        title("fox.pdf")
        edge = lambda x: near(pixels("pdf-zoom")(x, 200), (255, 255, 255))
        wait("PDF without the site's zoom", lambda: edge(54), 20)  # At 120 % it starts at 60.
        assert not edge(35)
        keys("-M", "ctrl", "-k", "equal", "-m", "ctrl")
        wait("larger PDF", lambda: edge(35), 10)
        visit("/zoom")
        title("120 400")
        close_window(browser)
    LOGINS.clear()
    with foxcult() as browser:
        title("120 400", 60)  # Maybe still the saved title.
        wait("page", lambda: LOGINS, 20)
        time.sleep(1.5)
        title("120 400")
        keys("-M", "ctrl", "0", "-m", "ctrl")
        title("100 480")
        close_tab()
        title("100 480")
        print("PASS the zoom belongs to the site, in every tab and after a relaunch")

        visit("/ask")
        title("ask")
        click(300, 300)
        asked()
        answer(REMEMBER, YES)
        title("true 1 granted")
        tool(4)
        dialog()
        time.sleep(0.5)
        pixels("permissions")
        click(558, 279)  # Forget
        time.sleep(0.5)
        pixels("forgotten")
        keys("-k", "Escape")
        dialog(False)
        keys("-k", "F5")
        title("ask")
        click(300, 300)
        asked()
        answer(NO)
        title("true 1 default")
        print("PASS a remembered answer can be forgotten, and the site asks again")
        close_window(browser)


def addons():
    with foxcult() as browser:
        first_tab()
        visit("/addon")
        title("get")
        click(300, 300)
        wait("refusal", lambda: on_button(pixels("unsigned")(470, 274)))  # Its OK button.
        time.sleep(1.2)  # The button ignores clicks at first.
        click(498, 274)
        plain("plain")
        close_window(browser)
    print("PASS an unsigned add-on is refused")

    allow_unsigned()
    with foxcult() as browser:
        title("plain", 60)
        visit("/addon")
        title("get")
        click(300, 300)
        for _ in range(3):  # Typed at the page before, as and after the question appears.
            keys("-k", "space", "-k", "Return")
            time.sleep(0.5)
        pixels("install")
        click(584, 328)
        plain("plain")
        add_addon()
        print("PASS an add-on shows what it can do, and is added only after a click on Add")

        button("after installing")
        open_popup()
        keys("word", "-k", "Return")
        title("typed word")
        assert popup_shown(), "popup closed by typing"
        click(614, 20)
        wait("closed popup", lambda: not popup_shown(), 5)
        print("PASS an add-on's button shows its icon and badge, and opens a popup that takes typing "
              "and reaches the page")
        for close in (lambda: keys("-k", "Escape"),
                      lambda: click(100, 300),  # The page
                      lambda: click(700, 400),  # The sidebar
                      lambda: keys("-M", "ctrl", "l", "-m", "ctrl"),
                      lambda: keys("-M", "ctrl", "t", "-m", "ctrl")):
            open_popup()
            close()
            wait("closed popup", lambda: not popup_shown(), 5)
        title("")
        close_tab()
        plain("add-on 1")
        print("PASS Escape, a click outside and a change of tab or focus close the popup")

        def shows_page(x, y):
            return near(pixels("menu")(x, y), (0x57, 0x41, 0x77))
        click(300, 400, right=True)
        wait("add-on menu", lambda: not shows_page(340, 388), 5)
        keys("-k", "Escape")
        wait("closed menu", lambda: shows_page(340, 388), 5)
        title("add-on 1")
        click(300, 400, right=True)
        time.sleep(0.5)
        click(320, 504)  # The add-on's entry, below the browser's own.
        title("typed entry")
        print("PASS a right click offers the add-on's menu entry, which works")

        plain("add-on 1")
        keys("-M", "ctrl", "-M", "shift", "l", "-m", "shift", "-m", "ctrl")
        title("typed fill")
        manage()
        wait("add-on window", lambda: not shows_page(400, 300), 5)
        keys("-k", "Escape")
        wait("closed add-on window", lambda: shows_page(400, 300), 5)
        title("typed fill")
        print("PASS an add-on's shortcut works, but cannot take over one of Foxcult's")

        visit("/keys")
        time.sleep(1.5)
        keys("-M", "ctrl", "a", "-m", "ctrl", "new", "-M", "ctrl", "b", "-m", "ctrl")
        title("true false 66 new")
        click(300, 400, right=True)
        title("own menu")
        assert shows_page(310, 410), "add-on menu over the page's own"
        plain("add-on 1")
        print("PASS pages get Ctrl with its letter, and can show a menu of their own")

        def clipboard(*command):
            # wl-paste fails while the clipboard is empty.
            return subprocess.run(command, env=session.env, timeout=10,
                                  capture_output=True, text=True).stdout

        def terminal_copies(*arguments):
            # wl-copy stays behind to offer the text, so its output is not read.
            subprocess.run(["wl-copy", *arguments], env=session.env, check=True, timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        visit("/paste")
        time.sleep(1.5)
        keys("-M", "ctrl", "a", "c", "-m", "ctrl")
        wait("copied text", lambda: clipboard("wl-paste", "-n") == "Ünïcode ✓\nzweite Zeile 🦊", 5)
        assert "x-kde-passwordManagerHint" not in clipboard("wl-paste", "-l")
        terminal_copies("from a terminal — ✓\nline two 🦊")
        keys("-M", "ctrl", "a", "v", "-m", "ctrl")
        title("text from a terminal — ✓|line two 🦊")
        keys("-M", "ctrl", "v", "-m", "ctrl")
        title("text from a terminal — ✓|line two 🦊from a terminal — ✓|line two 🦊")
        terminal_copies("--clear")
        keys("-M", "ctrl", "v", "-m", "ctrl", "x")
        title("text from a terminal — ✓|line two 🦊from a terminal — ✓|line two 🦊x")
        assert "line two" not in session.log.read_text(), "clipboard text in the log"
        plain("add-on 1")
        print("PASS text copies both ways with other programs, and an empty clipboard pastes nothing")

        for choice, answer in ((584, "false"), (498, "true")):
            click(300, 300)
            title("more")
            time.sleep(0.5)
            click(300, 300)
            title("asked")
            time.sleep(1.5)
            pixels(f"optional-{answer}")
            click(choice, 300)
            title(f"granted {answer}")
            close_tab()
            title("add-on 1")
        print("PASS an add-on that wants more permissions later gets the user's answer")
        close_window(browser)

    with foxcult() as browser:
        title("", 60)
        button("after a relaunch")
        print("PASS an add-on's background page starts at launch, before any page loads")

        for expected in ("plain", "add-on 1"):
            manage()
            click(537, 69)
            time.sleep(1)
            pixels(f"toggled-{expected}")
            keys("-k", "Escape")
            plain(expected)
        manage()
        click(614, 67)
        time.sleep(0.5)
        pixels("remove")
        click(478, 297)
        time.sleep(2)
        pixels("removed")
        keys("-k", "Escape")
        plain("plain")
        assert not list((profile / ".mozilla/extensions").glob("*")), "add-on left in the profile"
        print("PASS an add-on can be turned off, on again and removed")
        close_window(browser)


def updates():
    global offered
    with foxcult() as browser:
        first_tab()
        close_window(browser)
    allow_unsigned()
    with foxcult() as browser:
        first_tab()
        add_addon()
        offered = 2
        wait("update without questions", lambda: "/addon-2.xpi" in DOWNLOADS, 90)
        time.sleep(3)
        plain("add-on 2")
        offered = 3
        wait("update with questions", lambda: "/addon-3.xpi" in DOWNLOADS, 90)
        time.sleep(3)
        plain("add-on 2")
        manage()
        pixels("updates")
        click(446, 67)
        time.sleep(1.5)
        pixels("update")
        click(498, 318)
        time.sleep(3)
        keys("-k", "Escape")
        plain("add-on 3")
        print("PASS updates install themselves, but wait for an answer if they want more")
        offered = 4
        wait("update for later", lambda: "/addon-4.xpi" in DOWNLOADS, 90)
        time.sleep(3)
        plain("add-on 3")
        close_window(browser)
    with foxcult() as browser:
        titled("add-on [34] — Foxcult")
        plain("add-on 4")
        print("PASS an update that an add-on puts off is installed at the next launch")
        close_window(browser)


ONE, TWO, THREE = (0x57, 0x41, 0x77), (0x21, 0x56, 0x4C), (0x7A, 0x4B, 0x21)


def splitting():
    def panes(left, right, edge=300):
        """Wait until the page area shows these pages, with the divider at this place."""
        def shown():
            at = pixels("panes")
            return near(at(edge - 8, 400), left) and near(at(edge + 8, 400), right) and near(
                at(8, 400), left) and near(at(590, 400), right)
        wait(f"{left} and {right}", shown, 10)
    def scroll(x):
        session.pointer.move(x, 300)
        session.pointer.wheel(4)

    with foxcult() as browser:
        first_tab()
        visit("/tall?one")
        title("one 0")
        for name in "two", "three":
            new_tab()
            visit(f"/tall?{name}")
            title(f"{name} 0")
        click(*tab(0))
        title("one 0")
        LOGINS.clear()
        panes(ONE, ONE)
        tab_menu(1, 4)  # Show beside current tab
        title("two 0")
        panes(ONE, TWO)
        scroll(150)  # The half that is not selected scrolls and stays so.
        time.sleep(0.5)
        title("two 0")
        click(150, 300)
        title("one 60 clicked")
        keys("a")
        title("one 60 a")
        click(450, 300)
        title("two 0 clicked")
        keys("b")
        title("two 0 b")
        panes(ONE, TWO)
        print("PASS two tabs show side by side, and each takes its own clicks, keys and scrolling")

        session.pointer.move(300, 300)
        session.pointer.event(2, "II", 0x110, 1)
        for x in 330, 360, 400:
            session.pointer.move(x, 300)
            time.sleep(0.1)
        session.pointer.event(2, "II", 0x110, 0)
        panes(ONE, TWO, 400)
        click(*tab(2))
        title("three 0")
        panes(THREE, THREE)
        click(*tab(0))
        title("one 60 a")
        panes(ONE, TWO, 400)
        print("PASS the divider moves, and the pair comes back after another tab")

        tab_menu(1, 4)  # End split view
        panes(ONE, ONE)
        click(*tab(1))
        title("two 0 b")
        panes(TWO, TWO)
        tab_menu(0, 4)
        title("one 60 a")
        panes(TWO, ONE)
        assert not LOGINS, LOGINS  # Nothing loaded again.
        print("PASS a pair ends and starts again without a new load or a lost place")

        session.sway('[app_id="foxcult"] resize set 600 520')
        # Sway keeps the window's middle in place.
        wait("one page", lambda: near(pixels("narrow")(108, 400), ONE)
             and near(pixels("narrow")(540, 400), ONE), 10)
        session.sway('[app_id="foxcult"] resize set 800 520')
        panes(TWO, ONE)
        close_tab()
        title("two 0 b")
        panes(TWO, TWO)
        print("PASS a narrow window shows the selected tab, and a closed half leaves the other one")

        tab_menu(1, 4)
        title("three 0")
        panes(TWO, THREE)
        tab_menu(0, 6)  # Close the half that is not selected.
        panes(THREE, THREE)
        title("three 0")
        assert not LOGINS, LOGINS
        close_window(browser)


def halves():
    def both(left=ONE, right=TWO):
        def shown():
            at = pixels("halves")
            return near(at(280, 500), left) and near(at(580, 500), right)
        wait("both halves", shown, 10)
    def selected(name):
        titled(rf"{name} — Foxcult")
    def other():
        keys("-k", "F6")
    def type_at(x, text):
        click(x, FIELD_AT)
        keys(text)

    FIELD_AT = 43 + 165  # The field in a half, and the button that fills the screen.
    FILL_AT = 43 + 315
    BLOCK, CHOOSE, RELOAD_LEFT, RELOAD_RIGHT = (463, 99), (429, 99), (149, 312), (451, 312)
    elsewhere = site.replace("127.0.0.1", "localhost")
    with foxcult() as browser:
        first_tab()
        visit("/half?one")
        selected("one")
        new_tab()
        go(elsewhere + "/half?two")
        selected("two")
        click(*tab(0))
        selected("one")
        tab_menu(1, 4)  # Show beside current tab
        selected("two")
        both()

        type_at(400, "right")
        selected("two right")
        type_at(100, "left")
        selected("one left")
        other()
        selected("two right")
        keys("er")  # The caret is where it was.
        selected("two righter")
        other()
        selected("one left")
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys("-k", "Escape")
        keys("x")
        selected("one leftx")
        session.pointer.move(300, 300)
        session.pointer.event(2, "II", 0x110, 1)
        session.pointer.move(330, 300)
        session.pointer.event(2, "II", 0x110, 0)
        keys("y")  # Resizing keeps the keyboard where it was.
        selected("one leftxy")
        session.pointer.move(330, 300)
        session.pointer.event(2, "II", 0x110, 1)
        session.pointer.move(300, 300)
        session.pointer.event(2, "II", 0x110, 0)
        print("PASS F6 and clicks move between the halves, and typing stays in the one in use")

        other()
        selected("two righter")
        visit("/half?three")
        selected("three")
        back()
        titled("two.* — Foxcult")
        other()
        selected("one leftxy")
        other()
        visit("/half?three")
        selected("three")
        other()
        selected("one leftxy")
        session.pointer.move(450, 450)
        for down in (1, 0):
            session.pointer.event(2, "II", 0x113, down)  # The mouse's back button.
        titled("two.* — Foxcult")
        other()
        selected("one leftxy")
        print("PASS Back goes back in one half, by the keyboard or the mouse over it")

        ASKS.add("two")
        def question(shown):
            def check():
                at = pixels("other-asks")
                return near(at(590, 48), QUESTION) == shown and near(at(290, 48), ONE)
            wait(f"a question {'on' if shown else 'gone from'} the right half", check, 10)
        question(True)
        selected("one leftxy")  # The selection stays until the user takes it there.
        time.sleep(1.2)  # The yes button ignores clicks at first.
        click(*BLOCK)
        titled("two.* refused — Foxcult")
        question(False)
        ASKS.clear()
        print("PASS a half that asks says so on itself, and the answer reaches its tab")

        go(elsewhere + "/half?two")
        selected("two")
        click(400, 43 + 212)  # Browse
        chooser()
        other()
        selected("one leftxy")
        chooser(False)
        question(True)  # It now waits on its own half.
        click(*CHOOSE)
        selected("two")
        chooser()
        keys("-k", "Escape")
        chooser(False)
        question(False)
        print("PASS a half's file chooser waits on it, and comes back with it")

        kill_pages(browser)
        def stopped(*places):
            wait("the notices", lambda: all(
                near(pixels("stopped")(*place), START) for place in places), 10)
        stopped((280, 500), (580, 500))
        click(*RELOAD_LEFT)
        selected("one")
        both(ONE, START)
        click(*RELOAD_RIGHT)
        selected("two")
        both()
        print("PASS each stopped half says so, and reloads")

        def filled(color, name):
            titled(rf"{name}.* full — Foxcult")
            def shown():
                at = pixels("half-filled")
                return all(near(at(*place), color) for place in ((4, 4), (1195, 795), (600, 700)))
            wait("one half on the whole screen", shown, 10)
        def restored(name):
            titled(rf"{name}(?!.*full).* — Foxcult")
            both()
        for x, name, color in (100, "one", ONE), (400, "two", TWO):
            other_name = "two" if name == "one" else "one"
            click(400 if name == "one" else 100, 500)  # Select the other half first.
            selected(f"{other_name}.*")
            click(x, FILL_AT)
            filled(color, name)
            keys("-k", "Escape")
            restored(name)
            keys("-k", "Return")  # The button still has the keyboard.
            filled(color, name)
            keys("-k", "Escape")
            restored(name)
        print("PASS either half fills the screen, and Escape brings back both, with the same one in use")
        close_window(browser)


def filling():
    def filled(names, colors=(ONE, ONE)):
        """Wait until the page has the whole screen, and Foxcult's notice has gone if it was there."""
        title(names)
        def shown():
            at = pixels("filled")
            return all(near(at(*place), colors[0]) for place in ((4, 4), (1195, 4), (4, 795), (1195, 795)))
        wait("the page on the whole screen", shown, 10)
        assert windows()[0]["fullscreen_mode"] == 1
    def back(names):
        """Wait until the window is as it was."""
        title(names)
        def shown():
            at = pixels("back")
            return near(at(768, 8), START) and near(at(300, 300), ONE) and max(at(1000, 700)) == 0
        wait("the window as it was", shown, 10)
        rect = windows()[0]["rect"]
        assert (rect["width"], rect["height"]) == (800, 520), rect

    with foxcult() as browser:
        first_tab()
        visit("/fill")
        title("small 600x480")
        click(300, 300)
        filled("full 1200x800")
        assert not near(pixels("notice")(600, 30), ONE)
        keys("a")
        title("full 1200x800 a")
        wait("the notice to go", lambda: near(pixels("unnoticed")(600, 30), ONE), 10)
        keys("-k", "Escape")
        back("small 600x480 a")  # The page does not even see the key.
        click(300, 300)
        filled("full 1200x800 a")
        keys("x")
        back("small 600x480 x")
        print("PASS a page fills the screen, Foxcult names its site, and Escape or the page ends it")

        click(300, 300)
        filled("full 1200x800 x")
        session.sway('[app_id="foxcult"] fullscreen disable')
        back("small 600x480 x")
        click(300, 300)
        filled("full 1200x800 x")
        keys("g")
        back("small 600x480 g")
        wait("the question", lambda: not near(pixels("asked")(300, 60), ONE), 10)
        click(300, 300)  # Not while a question waits.
        time.sleep(1)
        back("small 600x480 g")
        click(560, 68)
        wait("no question", lambda: near(pixels("answered")(300, 60), ONE), 10)
        click(300, 300)
        filled("full 1200x800 g")
        keys("-M", "ctrl", "f", "-m", "ctrl")
        title("small 600x440 g")
        keys("-k", "Escape")
        back("small 600x480 g")
        print("PASS the desktop, a question and the find bar end it, and a question keeps it away")

        click(300, 300)
        filled("full 1200x800 g")
        keys("m")
        back("plain")
        visit("/fill?late")
        title("small 600x480")
        click(300, 300)
        new_tab()
        time.sleep(2)
        title("")
        close_tab()
        back("small 600x480")
        click(300, 300)
        filled("full 1200x800")
        new_tab()
        close_tab()
        back("small 600x480")
        click(300, 300)
        keys("-M", "ctrl", "l", "-m", "ctrl")
        time.sleep(2)
        back("small 600x480")  # Not while the user types an address.
        keys(site + "/fills", "-k", "Return")
        title("frame small 300x200")
        print("PASS moving on or another tab ends it, and only the page in use can start it")

        click(150, 150)
        filled("frame full 1200x800")
        keys("-k", "Escape")
        title("frame small 300x200")
        new_tab()
        visit("/fill")
        title("small 600x480")
        tab_menu(0, 4)
        title("frame small 300x200")
        click(150, 300)  # In the half that is not selected.
        filled("full 1200x800")
        keys("-k", "Escape")
        title("small 297x477")
        wait("both halves", lambda: near(pixels("halves")(150, 400), ONE)
             and near(pixels("halves")(450, 400), TWO), 10)
        click(150, 300)
        filled("full 1200x800")
        close_tab()
        title("frame small 300x200")
        wait("the controls", lambda: near(pixels("closed")(768, 8), START), 10)
        print("PASS a frame from another site and half of a split view fill the screen, and come back")

        def awake(on):
            wait(f"the screen {'kept on' if on else 'free to go off'}", lambda: windows()[0][
                "idle_inhibitors"]["application"] == ("enabled" if on else "none"), 10)
        visit("/watch")
        title("watch")
        awake(False)
        click(300, 400)
        title("playing")
        awake(True)
        new_tab()
        awake(False)
        close_tab()
        title("playing")
        awake(True)
        click(300, 400)
        title("paused")
        awake(False)
        keys("a")
        title("locked")
        awake(True)
        keys("a")
        title("released")
        awake(False)
        keys("a")
        awake(True)
        visit("/plain")
        awake(False)
        visit("/watch")
        title("watch")
        keys("a")
        awake(True)
        kill_pages(browser)
        awake(False)
        print("PASS the screen stays on while a page that shows plays a video or asks for that")
        close_window(browser)


WRITTEN = (0x21, 0x56, 0x4C)


def starting():
    def choice(number, pinned=False):
        """The middle of an Essential or a pinned tab on the start page."""
        return 80 + 128 * number, 222 if pinned else 118
    def start(essentials, pinned):
        """Wait until the start page shows this many Essentials and pinned tabs."""
        def shown():
            at = pixels(f"start-{essentials}-{pinned}")
            tile = lambda *place: not near(at(place[0] - 57, place[1]), START)  # Beside its text.
            return near(at(10, 510), START) and all(
                tile(*choice(i, row)) == (i < count)
                for row, count in enumerate((essentials, pinned)) for i in range(count + 1))
        wait(f"start page with {essentials} Essentials and {pinned} pinned tabs", shown, 10)

    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/icon")
        title("icon")
        tab_menu(0, 5)
        dialog()
        keys("Anywhere", "-k", "Return")
        ESSENTIALS.append("Anywhere")
        new_tab()
        start(1, 0)
        click(500, 450)
        click(780, 20)
        time.sleep(0.5)
        keys("-k", "Escape")
        keys(site + "/plain", "-k", "Return")  # The address field kept the focus.
        title("plain")
        tab_menu(1, 5)
        dialog()
        # It always opens in Personal, the third choice after the current Space.
        keys("Personal only", "-k", "Tab", "-k", "Tab", "-k", "Down", "-k", "Down", "-M", "shift",
             "-k", "Tab", "-m", "shift", "-k", "Return")
        ESSENTIALS.append("Personal only")
        time.sleep(0.5)
        new_tab()
        visit("/who")
        title("who")
        tab_menu(2, 2)  # Pin
        rows(3)
        new_tab()
        rows(4)
        start(2, 1)
        click(*choice(0, pinned=True))
        title("who")
        rows(3)
        print("PASS a new tab shows the Essentials and pinned tabs, and makes way for the one chosen")

        new_tab()
        start(2, 1)
        click(*choice(0))
        title("icon")
        rows(3)
        new_tab()
        start(2, 1)
        click(*choice(1))
        title("plain")
        rows(1)
        new_tab()
        start(2, 0)
        click(*choice(0))
        title("icon")
        rows(2)
        space("Work")
        title("icon")
        rows(3)
        print("PASS the start page opens each Essential in its Space and hides another Space's pins")

        new_tab()
        visit("/away")
        title("away")
        click(300, 300)
        title("")
        start(2, 1)
        click(*choice(0))
        title("icon")
        rows(4)
        print("PASS a blank tab with a history stays open")

        visit("/writes")
        title("writes")
        click(300, 300)
        title("written")
        wait("written page", lambda: near(pixels("written")(300, 300), WRITTEN), 10)
        close_tab()
        print("PASS the start page does not cover what a page wrote into a blank tab")

        title("writes")
        new_tab()
        start(2, 1)
        tool(8)
        wait("blank page", lambda: not near(pixels("off")(10, 510), START), 10)
        close_window(browser)
    with foxcult() as browser:
        title("writes", 60)
        time.sleep(1)
        new_tab()
        time.sleep(1)
        assert not near(pixels("off")(10, 510), START)
        keys(site + "/plain", "-k", "Return")
        title("plain")
        new_tab()
        tool(8)
        start(2, 1)
        print("PASS new tabs stay blank without the start page, also after a relaunch")
        close_window(browser)


SAVE_AS, SAVE, ANSWER = 392, 478, 314  # The buttons of a download's question.
REPLACE = (347, 309)
ROW, NAME, OPEN = 128, 462, 497  # The chooser's first file, its file name and its buttons.


def asks_to_save():
    wait("download question", lambda: near(pixels("offered")(500, 250), START), 10)


def ask_to_save(name):
    """Ask for a download from a purple page, and wait for the question."""
    go(site + name)
    asks_to_save()
    time.sleep(1.2)  # The Save buttons ignore clicks at first.


def chooser(shown=True):
    wait(f"chooser {'shown' if shown else 'gone'}",
         lambda: on_button(pixels("chooser")(426, OPEN)) == shown, 10)  # Its Cancel button.


def saved(path, data):
    wait(f"saved {path.name}", lambda: path.is_file() and path.read_bytes() == data, 10)


def shortcut(key, shift=False):
    held = ["-M", "ctrl", *(["-M", "shift"] if shift else [])]
    keys(*held, "-k", key, *(["-m", "shift"] if shift else []), "-m", "ctrl")


def replaced(field, text):
    """Type over what a field holds."""
    click(*field)
    shortcut("a")
    keys(text)


def saving():
    home = data / "home"
    folder = home / "Downloads"
    elsewhere = home / "Else #1"  # A space and a mark that means something in an address.
    elsewhere.mkdir()
    temporary = data / "tmp"
    names = lambda: sorted(path.name for path in folder.iterdir())
    # Gecko's own settings updates pass through here too, as zip files.
    waiting = lambda: [path for path in temporary.rglob("*")
                       if path.is_file() and path.suffix != ".zip"]

    def save_as(address, name=None):
        ask_to_save(address)
        click(SAVE_AS, ANSWER)
        chooser()
        replaced((333, 89), f"{elsewhere}\n")
        if name:
            replaced((300, NAME), name)

    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        visit("/plain")
        title("plain")

        ask_to_save("/private")
        assert not folder.exists() or not names(), names()
        pixels("question")
        click(SAVE, ANSWER)
        saved(folder / "report.pdf", REPORT)
        ask_to_save("/file?other=1")
        click(SAVE, ANSWER)
        saved(folder / "report(1).pdf", OTHER)
        assert (folder / "report.pdf").read_bytes() == REPORT and names() == [
            "report(1).pdf", "report.pdf"], names()
        print("PASS downloads with the Space's login are saved to Downloads, and a second file of "
              "the same name gets a free one")

        ask_to_save("/file?name=unwanted.bin")
        keys("-k", "Escape")
        wait("no file left", lambda: not waiting(), 10)
        assert names() == ["report(1).pdf", "report.pdf"], names()
        print("PASS a cancelled download leaves no file")

        visit("/flood")
        asks_to_save()
        keys("-k", "Escape")
        time.sleep(2)
        assert min(pixels("refused")(500, 250)) < 100
        click(300, 400)
        asks_to_save()
        keys("-k", "Escape")
        visit("/plain")
        title("plain")
        time.sleep(0.5)
        assert min(pixels("refused")(500, 250)) < 100
        print("PASS a page whose download was cancelled asks again only after a click")

        save_as("/file", "saved.pdf")
        pixels("save-as")
        click(550, OPEN)
        saved(elsewhere / "saved.pdf", REPORT)
        save_as("/file?other=1", "second.pdf")
        click(550, OPEN)
        saved(elsewhere / "second.pdf", OTHER)
        save_as("/file?other=1", "saved.pdf")
        click(550, OPEN)
        time.sleep(0.5)
        pixels("replace")
        keys("-k", "Escape")  # Keeps the file.
        time.sleep(0.5)
        assert (elsewhere / "saved.pdf").read_bytes() == REPORT
        click(550, OPEN)
        time.sleep(0.5)
        click(*REPLACE)
        saved(elsewhere / "saved.pdf", OTHER)
        save_as("/file", "saved.pdf")
        click(550, OPEN)
        time.sleep(0.5)
        click(*REPLACE)
        saved(elsewhere / "saved.pdf", REPORT)
        assert sorted(path.name for path in elsewhere.iterdir()) == ["saved.pdf", "second.pdf"]
        print("PASS Save as… saves into another folder, and asks before it replaces a file")

        before = tree(home)
        for index, hostile in enumerate(("../../x", ".hidden", "<img src=/pwned>.txt")):
            ask_to_save(f"/file?name={quote(hostile)}")
            pixels(f"hostile-{index}")
            click(SAVE, ANSWER)
            wait("hostile name saved", lambda: len(names()) == 3 + index
                 and all(path.stat().st_size for path in folder.iterdir()), 10)
        added = [name for name in names() if not name.startswith("report")]
        assert len(added) == 3 and not any(
            name.startswith(".") or "/" in name or "<" in name for name in added), added
        assert all((folder / name).read_bytes() == REPORT for name in added)
        outside = [path for path in set(tree(home)) - set(before) if path.parent != folder]
        assert not outside and not any(path == "/pwned" for path, _ in FETCHED), outside
        print("PASS a site chooses no path, hidden file or markup with a name:", ", ".join(added))

        shortcut("y", shift=True)
        time.sleep(0.5)
        pixels("list")
        keys("-k", "Escape")
        tool(5)
        time.sleep(0.5)
        click(598, 97)  # Open folder, of the newest one.
        # The handler is given the folder's path.
        wait("folder opened", lambda: opened.exists() and opened.read_text() == f"{folder}\n", 10)
        keys("-k", "Escape")
        time.sleep(0.5)
        print("PASS the list opens the folder of a finished download")

        kept = names()
        ABORTED.clear()
        ask_to_save("/endless?name=big.bin")
        click(SAVE, ANSWER)
        wait("download running", lambda: any(folder.glob("big.*.part")), 10)
        click(661, 20)  # The downloads button.
        time.sleep(0.5)
        pixels("downloading")
        click(598, 97)  # Cancel
        wait("download cancelled", lambda: ABORTED.is_set() and names() == kept, 10)
        keys("-k", "Escape")
        time.sleep(0.5)
        print("PASS a running download can be cancelled, and leaves nothing")

        ABORTED.clear()
        ask_to_save("/endless?name=big.bin")
        click(SAVE, ANSWER)
        wait("download running", lambda: any(folder.glob("big.*.part")), 10)
        close_window(browser)
        assert names() == kept and not waiting(), (names(), waiting())
        print("PASS closing during a download stops it and leaves no part of it")

    with foxcult() as browser:
        title("plain", 60)  # The restored tab.
        visit("/upload")
        title("upload")

        def choose(y):
            click(30, y)
            chooser()

        def inside(*rows):
            replaced((333, 89), f"{elsewhere}\n")
            time.sleep(0.5)
            for row in rows:
                click(300, ROW + 32 * row)

        choose(50)
        keys("-k", "Escape")
        chooser(False)
        title("none chosen")
        assert not UPLOADS, UPLOADS
        print("PASS a cancelled chooser answers the page with no file")

        choose(50)
        inside(1, 0)  # Without multiple, the second click takes the first one's place.
        pixels("upload")
        click(550, OPEN)
        title("sent saved.pdf")
        assert UPLOADS == [("saved.pdf", REPORT)], [name for name, _ in UPLOADS]
        UPLOADS.clear()
        choose(250)
        inside(0, 1)
        pixels("upload-two")
        click(550, OPEN)
        title("sent saved.pdf second.pdf")
        assert UPLOADS == [("saved.pdf", REPORT), ("second.pdf", OTHER)]
        print("PASS a saved file, or several, can be uploaded after a relaunch")

        visit("/upload")
        title("upload")
        choose(50)
        new_tab()
        chooser(False)
        keys(site + "/words", "-k", "Return")  # The address field kept the focus.
        title("words")
        click(*tab(0))
        chooser()
        visit("/plain")
        chooser(False)
        title("plain")
        visit("/upload")
        title("upload")
        choose(50)
        close_tab()
        chooser(False)
        title("words")
        print("PASS a chooser waits with its tab, and goes when the tab moves on or closes")
        close_window(browser)


MENU_PAGE = (0x57, 0x41, 0x77)


def context(x, y):
    """Right-click in the page, and wait for the menu to cover what is below or above the pointer."""
    points = [(x + dx, y + dy) for dx in (40, 100) for dy in (12, -12)]
    at = pixels("menu")
    before = [at(*point) for point in points]
    click(x, y, right=True)

    def shown():
        at = pixels("menu")
        return any(not near(at(*point), color) for point, color in zip(points, before))
    wait("page menu", shown, 5)


def pick(number):
    """Choose the menu's entry of this number, counting only those that can be chosen."""
    keys(*["-k", "Down"] * number, "-k", "Return")


NO_SIZE = ANSWER - 13  # The buttons of a question about a file of unknown size.


def menus():
    home = data / "home"
    folder = home / "Downloads"

    def clipboard(*command):
        return subprocess.run(command, env=session.env, timeout=10, capture_output=True).stdout

    def copied(text):
        wait(f"clipboard {text!r}", lambda: clipboard("wl-paste", "-n") == text.encode(), 5)

    def terminal_copies(text):
        subprocess.run(["wl-copy", text], env=session.env, check=True, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def fresh():
        """The menu page as it is before any right click."""
        visit("/menu")
        title("menu")
        wait("drawn page", lambda: near(pixels("menu")(500, 500), MENU_PAGE), 10)
        time.sleep(0.3)

    # The search must not leave this computer.
    for own in (profile.parent, profile, profile / ".mozilla"):
        own.mkdir(mode=0o700, parents=True, exist_ok=True)
    (profile / ".mozilla/user.js").write_text('user_pref("network.proxy.type", 1);\n'
                        + "".join(f'user_pref("network.proxy.{kind}", "127.0.0.1");\n'
                                  f'user_pref("network.proxy.{kind}_port", {server.server_port});\n'
                                  for kind in ("http", "ssl")))
    with foxcult() as browser:
        first_tab()
        for name in ("Personal", "Work"):
            space(name)
            title("")
            visit(f"/login?user={name}")
            title(f"login user={name}")
        fresh()
        tab_menu(0, 3)
        time.sleep(0.5)
        click(500, menu_item(0, 3))  # New group
        time.sleep(0.5)
        keys("Reading", "-k", "Return")
        time.sleep(0.5)
        GROUPS.append(0)
        context(20, 50)
        pixels("link-menu")
        ASKED.clear()
        pick(1)  # Open link in new tab
        wait("new tab", lambda: ASKED, 10)
        time.sleep(0.5)
        title("menu")  # The selection stays.
        assert ASKED == [("/who?link", "user=Work", f"{site}/menu", "same-origin")], ASKED
        print("PASS a link opens in a new tab behind, with the Space's login, and the page cannot "
              "swap it once the menu is open")

        fresh()
        context(20, 50)
        ASKED.clear()
        keys("-k", "Down", "-k", "Down", "-k", "Right")  # Open link in
        time.sleep(0.5)
        pixels("spaces-menu")
        keys("-k", "Return")  # Personal, the first of the other Spaces.
        title("who user=Personal")
        assert ASKED == [("/who?link", "user=Personal", None, "same-origin")], ASKED
        print("PASS a link opens in another Space with that Space's login and no referrer")
        space("Work")
        title("menu")

        fresh()
        context(20, 50)
        pick(3)  # Copy link
        copied(f"{site}/who?link")
        context(20, 370)
        pick(3)
        copied(f"{site}/who?inner")
        context(20, 370)
        ASKED.clear()
        pick(1)
        wait("new tab", lambda: ASKED, 10)
        assert ASKED[0][3] == "cross-site", ASKED  # So its site can tell that another one sent it.
        time.sleep(0.5)
        tab_menu(1, 6)  # Close tab
        print("PASS a link's address is copied, also in a frame, and its site learns where it was")

        context(20, 90)
        pick(4)  # Save link…
        asks_to_save()
        pixels("save-link")
        time.sleep(1.2)
        click(SAVE, ANSWER)
        saved(folder / "secret.bin", REPORT)
        print("PASS a link is saved with the Space's login, after the usual question")

        for y, address in ((130, 'javascript:document.title="ran"'), (170, "mailto:fox@example.com")):
            context(20, y)
            pick(1)  # Copy link is the only entry.
            copied(address)
            title("menu")
        context(20, 210)
        pick(1)
        wait("data address", lambda: clipboard("wl-paste", "-n").startswith(b"data:text/html,"), 5)
        title("menu")
        print("PASS javascript:, mailto: and data: links only offer to copy their address")

        fresh()
        context(220, 70)
        pixels("image-menu")
        pick(2)  # Copy image
        wait("copied image", lambda: b"image/png" in clipboard("wl-paste", "-l"), 5)
        image = clipboard("wl-paste", "-t", "image/png")
        assert image[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", image[16:24]) == (48, 48), image[:30]
        print("PASS a picture is copied as an image, as it was at the click")

        fresh()
        context(220, 70)
        pick(3)  # Save image…
        asks_to_save()
        time.sleep(1.2)
        click(SAVE, NO_SIZE)
        saved(folder / "picture.png", FILES["/picture.png"][1])
        fresh()
        context(220, 70)
        FETCHED.clear()
        pick(1)  # Open image in new tab
        click(*tab(1))
        titled(r"picture\.png.*")
        click(*tab(0))
        title("menu")
        print("PASS a picture can be saved and opened in a new tab")

        terminal_copies("pasted")
        field = (60, 250)
        click(*field)
        shortcut("a")
        context(*field)
        pixels("field-menu")
        pick(2)  # Copy, after Cut, since there is nothing to undo.
        copied("old words")
        title("menu")
        context(*field)
        pick(1)  # Cut
        title("field")
        context(*field)
        pixels("field-empty")
        pick(2)  # Paste, after Undo.
        title("field old words")
        context(*field)
        pick(1)  # Undo
        title("field")
        keys("typed")
        title("field typed")
        context(*field)
        pick(5)  # Select all, after Undo, Cut, Copy and Paste.
        keys("x")
        title("field x")
        print("PASS a text field's menu undoes, cuts, copies, pastes and selects all")

        terminal_copies("secret words")
        click(60, 290)
        shortcut("a")
        context(60, 290)
        pixels("password-menu")
        pick(1)  # Paste, as there is no Cut or Copy to choose.
        title("password 12")
        assert clipboard("wl-paste", "-n") == b"secret words"
        click(60, 330)
        context(60, 330)
        pixels("readonly-menu")  # Nothing in it can be chosen.
        keys("-k", "Down", "-k", "Return", "-k", "Escape")
        assert clipboard("wl-paste", "-n") == b"secret words"
        click(100, 455)
        context(100, 455)
        pick(2)  # Select all, after Paste.
        context(100, 455)
        pick(2)  # Copy, after Cut.
        copied("plain box")
        print("PASS a password is never copied, and entries that can do nothing are disabled")

        visit("/steals")
        title("steals")
        time.sleep(0.5)
        click(*field)
        context(*field)
        time.sleep(1)
        pick(1)  # Paste
        time.sleep(1)
        title("steals")
        print("PASS an edit never lands in another field than the clicked one")

        visit("/selected")
        title("selected")
        time.sleep(1)
        context(40, 52)
        pixels("selection-menu")
        pick(1)  # Copy
        copied("<img src=/pwned> quick brown fox jumps")
        assert not any(path == "/pwned" for path, _ in FETCHED), "markup in the menu was loaded"
        visit("/long")
        title("long")
        time.sleep(1)
        context(40, 90)
        pick(1)
        copied("fox " * 6000 + "end")
        visit("/selected")
        title("selected")
        time.sleep(1)
        context(40, 52)
        TUNNELS.clear()
        pick(2)  # Search for
        wait("search", lambda: TUNNELS, 10)
        time.sleep(1)
        pixels("search")
        click(*tab(0))
        title("selected")
        print("PASS a selection of any length is copied, or searched for in a new tab, and markup in "
              "it stays text")

        visit("/moves")
        title("moves")
        time.sleep(0.5)
        context(300, 200)
        title("plain")
        wait("closed menu", lambda: near(pixels("menu")(340, 212), MENU_PAGE), 5)
        print("PASS the menu goes when its page moves on")

        visit("/keys")
        title("")
        time.sleep(1)
        click(300, 400, right=True)
        title("own menu")
        time.sleep(0.5)
        assert near(pixels("menu")(340, 388), MENU_PAGE), "menu over the page's own"
        print("PASS a page that handles the right click keeps its own menu")

        visit("/away")
        title("away")
        visit("/plain")
        title("plain")
        context(300, 200)
        pixels("page-menu")
        pick(1)  # Back
        title("away")
        context(300, 200)
        pick(2)  # Forward, after Back.
        title("plain")
        context(300, 200)
        LOGINS.clear()
        pick(2)  # Reload, after Back.
        wait("reload", lambda: LOGINS, 5)
        LOGINS.clear()
        context(300, 200)
        pick(3)  # Save page
        asks_to_save()
        time.sleep(1.2)
        click(SAVE, NO_SIZE)
        saved(folder / "plain.html", f"<!doctype html>{PAGES['/plain']}".encode())
        assert not LOGINS, "the page was requested again"
        visit("/form")
        title("form")
        click(300, 400)
        title("result")
        time.sleep(1)
        context(300, 400)
        pick(3)
        asks_to_save()
        time.sleep(1.2)
        click(SAVE, NO_SIZE)
        saved(folder / "result.html", b"<title>result</title>q=words")
        assert FORMS == [b"q=words"], FORMS
        visit("/fox.pdf")
        titled(r".*fox\.pdf.*")
        time.sleep(2)
        click(40, 400, right=True)
        time.sleep(1)
        pixels("pdf-menu")
        pick(3)
        asks_to_save()
        time.sleep(1.2)
        click(SAVE, NO_SIZE)
        saved(folder / "fox.pdf", FILES["/fox.pdf"][1])
        print("PASS the menu goes back, forward and reloads, and saves a page, the answer to a form or a "
              "PDF as it shows")

        # Side by side with a second tab.
        visit("/menu")
        title("menu")
        new_tab()
        visit("/menu")
        title("menu")
        tab_menu(0, 4)  # Show beside current tab
        time.sleep(1.5)
        pixels("split")
        for half, left in (("left", 0), ("right", 300)):  # Each time, the other half is selected.
            ASKED.clear()
            context(left + 20, 55)
            pixels(f"split-{half}")
            pick(3)  # Copy link
            copied(f"{site}/who?link")
            terminal_copies("nothing")
        print("PASS the menu works in both halves of a split view")
        close_window(browser)
    saved_tabs = json.loads((profile / "session.json").read_text())
    reading = next(group["id"] for group in saved_tabs["groups"] if group["name"] == "Reading")
    opened = [tab for tab in saved_tabs["tabs"] if tab["history"][tab["index"]]["url"] == f"{site}/who?link"]
    assert sorted((tab["container"] == 2, tab["group"] == reading) for tab in opened) == [
        (False, False), (True, True)], opened
    print("PASS a link's new tab joins the group of the tab it came from")
    # What the search asked for is in its tab's saved address.
    asked_for = [parse_qs(urlparse(tab["history"][tab["index"]]["url"]).query).get("q")
                 for tab in saved_tabs["tabs"]]
    assert ["<img src=/pwned> quick brown fox jumps"] in asked_for, asked_for
    print("PASS the search was for the selected text")
    assert sorted(path.name for path in folder.iterdir()) == ["fox.pdf", "picture.png", "plain.html",
                                                              "result.html", "secret.bin"]


def clicking():
    def held(x, y, *modifiers, button=0x110):
        """Click while a keyboard holds these keys."""
        press = [part for key in modifiers for part in ("-M", key)]
        release = [part for key in modifiers for part in ("-m", key)]
        typing = subprocess.Popen(["wtype", "-s", "300", *press, "-s", "1500", *release, "-s", "300"],
                                  env=session.env)
        time.sleep(0.8)
        session.pointer.move(x, y)
        for down in (1, 0):
            session.pointer.event(2, "II", button, down)
        assert typing.wait(10) == 0

    def opened(*requests):
        wait(f"requests {requests}", lambda: len(ASKED) >= len(requests), 10)
        time.sleep(1)  # For one too many.
        assert ASKED == [*requests], ASKED
        ASKED.clear()

    link = ("/who?link", "user=Work", f"{site}/links", "same-origin")
    blank = ("/who?blank", *link[1:])
    middle = 0x112
    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        visit("/links")
        title("links")
        wait("frame", lambda: near(pixels("links")(100, 400), INNER), 10)
        time.sleep(0.5)
        assert not ASKED, ASKED
        held(20, 50, button=middle)
        opened(link)
        held(20, 50, "ctrl")
        opened(link)
        held(20, 90, "ctrl")
        opened(blank)
        title("links")
        pixels("behind")
        for number in (1, 2, 3):
            click(*tab(number))
            title("who user=Work")
        click(*tab(0))
        title("links")
        print("PASS a middle-click and Ctrl+click open a link in one tab behind, as a click would")

        for modifiers, button in ((["shift"], 0x110), (["ctrl", "shift"], 0x110), (["shift"], middle)):
            held(20, 50, *modifiers, button=button)
            title("who user=Work")
            opened(link)
            close_tab()
            title("links")
        print("PASS with Shift the new tab shows at once")

        held(20, 370, button=middle)
        opened(("/who?inner", "user=Work", site.replace("127.0.0.1", "localhost") + "/", "cross-site"))
        click(300, 300)  # The page's script clicks its first link twice.
        title("scripted")
        opened(link)
        keys("-k", "Tab", "-M", "ctrl", "-k", "Return", "-m", "ctrl")
        opened(link)
        print("PASS links in frames and Ctrl+Enter open tabs too, and a script gets one tab for a click")

        for y in (130, 170, 210):
            held(20, y, "ctrl")
            held(20, y, button=middle)
        title("scripted")
        held(20, 250, button=middle)
        title("own 1")
        held(20, 250, "ctrl")
        title("own 0")
        opened()
        print("PASS a page keeps the clicks that it handles, and script, mail and edited links open nothing")
        close_window(browser)


def installing():
    """Install for one user, start from the desktop entry and opt in to opening links."""
    prefix = data / "installed"
    entry = prefix / "share/applications/foxcult.desktop"
    installed = prefix / "lib/foxcult/foxcult-browser"
    # A desktop with another browser and no default, where a mere candidate could take over.
    system = data / "system/applications"
    system.mkdir(parents=True)
    (data / "config").mkdir(exist_ok=True)  # xdg-mime does not make it.
    (system / "other.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Other\nExec=true %u\n"
        "MimeType=x-scheme-handler/http;x-scheme-handler/https;\n")
    home = {"HOME": str(data / "home"), "XDG_DATA_HOME": str(prefix / "share"),
            "XDG_CONFIG_HOME": str(data / "config"), "TMPDIR": str(data / "tmp")}
    desktop = {**home, "XDG_DATA_DIRS": str(data / "system"), "XDG_CONFIG_DIRS": str(data / "none"),
               "XDG_CURRENT_DESKTOP": ""}

    def run(*command, environment=desktop):
        return subprocess.run(command, env={**os.environ, **environment}, check=True, text=True,
                              stdout=subprocess.PIPE, timeout=60).stdout.strip()

    def handlers():
        return [(run("xdg-mime", "query", "default", f"x-scheme-handler/{scheme}"),
                 run("gio", "mime", f"x-scheme-handler/{scheme}").splitlines()[0])
                for scheme in ("http", "https")]

    def opens_with(name):
        run("xdg-mime", "default", name, "x-scheme-handler/http", "x-scheme-handler/https")
        assert all(listed == name and name in shown for listed, shown in handlers()), handlers()

    before = handlers()
    assert [name for name, _ in before] == ["other.desktop"] * 2, before
    run("cmake", "--install", str(BUILD), "--prefix", str(prefix))
    if shutil.which("desktop-file-validate"):
        run("desktop-file-validate", str(entry))
    assert handlers() == before, handlers()
    print("PASS installing leaves the default browser alone, even where none is set")

    gecko = re.search(r"^FOXCULT_GECKO:\w+=(.+)$", (BUILD / "CMakeCache.txt").read_text(), re.M)[1]
    with session.session(command=["gio", "launch", entry], app_id="foxcult", shots=SHOTS,
                         environment=home):
        try:
            first_tab()
            pid, = browsers(installed)
            mapped = Path(f"/proc/{pid}/maps").read_text()
            assert str(prefix / "lib/foxcult/engine/libxul.so") in mapped, mapped
            assert str(BUILD) not in mapped and str(Path(gecko).resolve()) not in mapped, mapped
            print("PASS the desktop entry starts one installed Foxcult with its own engine")

            run("gio", "launch", str(entry), f"{site}/who?n=entry", environment=session.env)
            answer_picker("-k", "Return")
            title("who")
            requested(1)
            opens_with("foxcult.desktop")
            run("gio", "open", f"{site}/who?n=default",
                environment={**session.env, **desktop})
            answer_picker("-k", "Return")
            requested(2)
            assert [name for name, _ in asked_for()] == ["entry", "default"], asked_for()
            time.sleep(1)  # Neither is asked about again.
            assert len(windows()) == 1 and browsers(installed) == [pid], windows()
            pixels("installed")
            print("PASS a link through the entry, and one opened with the default browser, each "
                  "reach the running Foxcult once")
            opens_with(before[0][0])
            print("PASS opting in can be undone")
            session.sway('[app_id="foxcult"] kill')
            wait("shutdown", lambda: not browsers(installed))
        finally:
            for left in browsers(installed):
                os.kill(left, signal.SIGKILL)


def signing():
    other = site.replace("127.0.0.1", "localhost")
    signed_in = f"signed in {other}"
    SIGN_IN, SHOP = (0x20, 0x4A, 0x87), (0x57, 0x41, 0x77)

    def sign_in():
        click(100, 100)
        title("sign in")
        wait("sign-in page", lambda: near(pixels("sign-in")(300, 300), SIGN_IN), 10)

    def finish():
        click(300, 300)
        title(signed_in)

    def typed(text):
        """The page that the user sees gets the keys."""
        keys("k")
        title(text)

    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        go(f"{other}/login?user=Work")
        title("login user=Work")
        visit("/shop")
        title("shop")
        sign_in()
        assert ("/sign-in", "user=Work") in REQUESTS, "the sign-in is in another Space"
        typed("sign-in key k 600")
        rect = windows()[0]["rect"]
        assert (rect["width"], rect["height"]) == (800, 520), f"a page resized Foxcult: {rect}"
        finish()
        typed("shop key k")
        sign_in()
        shortcut("w")
        title("canceled")
        typed("shop key k")
        print("PASS a sign-in window has its own address, Space and keys, and closing it goes back")

        sign_in()
        shortcut("t")
        title("")
        visit("/size")
        title("600x480 at 1x")
        click(*tab(1))
        title("sign in")
        finish()
        print("PASS a sign-in goes back to its page after a visit to another tab")

        sign_in()
        click(*tab(0))
        title(signed_in)
        click(100, 100)
        title("sign in")
        typed("sign-in key k 600")
        finish()
        print("PASS a second click on Sign in shows the window that is already open")

        click(*tab(1))
        title("600x480 at 1x")
        tab_menu(0, 4)  # Show beside current tab
        wait("split view", lambda: near(pixels("split")(500, 100), (0x21, 0x56, 0x4C)), 10)
        click(100, 450)
        title("600x480 at 1x")
        click(400, 100)
        title("sign in")
        finish()
        wait("split view", lambda: near(pixels("split")(100, 450), SHOP), 10)
        tab_menu(0, 4)  # End split view
        print("PASS a sign-in from the other half of a split view shows, and gives both halves back")

        def behind():
            """A tab that the user went to stays in front, and gets the keys."""
            wait("sign-in behind", lambda: "/sign-in" in [path for path, _ in REQUESTS], 10)
            time.sleep(1)

        REQUESTS.clear()
        click(100, 300)
        click(*tab(1))
        behind()
        title("600x480 at 1x")
        click(*tab(0))
        title(signed_in)
        click(100, 100)
        title("sign in")
        shortcut("w")
        title("canceled")
        REQUESTS.clear()
        click(100, 300)
        space("Personal")
        behind()
        title("")
        space("Work")
        title("canceled")
        click(*tab(1))
        title("sign in")
        shortcut("w")
        title("canceled")
        print("PASS a page behind another tab or Space opens its window behind too")

        def asked(shown=True):
            name = "asked" if shown else "not-asked"
            wait(name, lambda: near(pixels(name)(300, 90), QUESTION) == shown, 10)

        visit("/shop?own")
        title("blocked")
        asked()
        answer(YES)
        title("sign in")
        finish()
        visit("/shop?own")
        title("blocked")
        tab_menu(1, 4)  # Show beside current tab
        title("600x480 at 1x")
        wait("question on the other half", lambda: near(pixels("asked")(290, 48), QUESTION), 10)
        time.sleep(1.2)  # Open ignores clicks at first.
        click(240, 99)
        title("sign in")
        finish()
        tab_menu(0, 4)  # End split view
        visit("/shop?own")
        title("blocked")
        asked()
        answer(REMEMBER, NO)
        asked(False)
        visit("/shop?own")
        title("blocked")
        time.sleep(1)
        asked(False)
        sign_in()  # A click still opens it.
        finish()
        tool(4)
        dialog()
        pixels("permissions")
        print("PASS a window that a page opens on its own waits for the user's answer")
        close_window(browser)


PAGES["/fonts"] = (
    "<button>button</button><p style='font: menu'>menu</p><script>document.title = "
    "['button', 'p'].map(name => getComputedStyle(document.querySelector(name)))"
    ".map((style, at) => style.fontFamily + (at ? ' ' + style.fontSize : '')).join()</script>")


def theming():
    # Qt gives a new palette only to the dialogs and menus that are open.
    for file in ("Browser.qml", "Chooser.qml", "Choices.qml", "PageDialog.qml"):
        for popup in re.findall(r"^ *(?:Dialog|Shortcuts|CommandPalette|\w*Menu) \{\n.*\n.*\n",
                                (Path(__file__).parents[1] / "src" / file).read_text(), re.M):
            assert " palette: " in popup, f"does not follow the theme:\n{popup}"
    # Qt would read & and < in a name as formatting.
    for text in re.findall(r"^ *(?:Button|ItemDelegate|MenuItem) \{\n(?:.*\n){,8}? *text: (.*)",
                           (Path(__file__).parents[1] / "src/Browser.qml").read_text(), re.M):
        assert "ata.name" not in text and "space.name" not in text or "plain(" in text, text

    def change(text):
        """Replace the folder with the theme's files, as Omarchy does."""
        following = theme.parent.with_name("next-theme")
        following.mkdir()
        if text is not None:
            (following / theme.name).write_text(text)
        (following / "qtengine.colors").write_text(next(others))
        shutil.rmtree(theme.parent)
        following.rename(theme.parent)

    def shown(name, background, text, accent):
        def right():
            at = pixels(name)
            return (near(at(700, 510), background) and near(at(500, 20), mix(background, text, 0.05))
                    and near(at(780, tab(0)[1] - 20), mix(background, accent, 0.2))
                    and near(at(400, 484), background))  # The find bar.
        wait(f"{name} theme", right, 10)

    def contrast(at, xs, ys):
        """Between the lightest and the darkest pixel of an area, as WCAG counts it."""
        def light(color):
            parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
                     for v in (part / 255 for part in color)]
            return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
        found = [light(at(x, y)) for x in xs for y in ys]
        return (max(found) + 0.05) / (min(found) + 0.05)

    PAGE = (0x57, 0x41, 0x77)
    TOGGLE, ADDRESS = range(690, 750), range(130, 260)
    def readable(name, *areas):
        at = pixels(name)
        return all(contrast(at, xs, ys) >= 4.5 for xs, ys in areas)

    def controls(name):
        """Whether a tab, the tabs button, the address and a Space can be read."""
        y = tab(0)[1]
        return readable(name, (range(632, 780), range(y - 14, y + 2)), (TOGGLE, range(8, 32)),
                        (ADDRESS, range(8, 32)), (range(610, 700), range(110, 130)))

    def popups(name, background):
        """A menu and a dialog that were closed when the theme changed."""
        click(780, 20)
        def menu():
            return (near(pixels(f"{name}-menu")(790, 230), background)
                    and readable(f"{name}-menu", (range(640, 780), range(190, 210))))
        wait("menu", menu, 10)
        click(700, 59 + 28 * 5)  # Downloads
        def downloads():
            return (near(pixels(f"{name}-dialog")(300, 300), background)
                    and readable(f"{name}-dialog", (range(150, 300), range(60, 100))))
        wait("dialog", downloads, 10)
        keys("-k", "Escape")

    # Omarchy's theme for other Qt programs, qtengine, sets a palette and font too. It changes with
    # the theme, but only if there is a session bus. This one is Foxcult's own and starts no services.
    others = itertools.cycle(f"[Colors:Window]\nBackgroundNormal={color}\nForegroundNormal=0,0,0\n"
                             for color in ("200,0,0", "0,200,0"))
    (data / "qtengine.json").write_text(json.dumps({"theme": {
        "colorScheme": str(theme.with_name("qtengine.colors")), "style": "Fusion", "quickStyle": "Fusion",
        "font": {"family": "Adwaita Sans", "size": 20}}}))
    change(colors(*DARK))
    (data / "bus.conf").write_text(
        f"<busconfig><type>session</type><listen>unix:path={data}/bus</listen>"
        "<policy context='default'><allow send_destination='*'/><allow receive_sender='*'/>"
        "<allow own='*'/></policy></busconfig>")
    with subprocess.Popen(["dbus-daemon", f"--config-file={data}/bus.conf", "--nofork",
                           "--print-address"], stdout=subprocess.PIPE, text=True) as bus:
        try:
            environment = {"DBUS_SESSION_BUS_ADDRESS": bus.stdout.readline().strip(),
                           "QT_QPA_PLATFORMTHEME": "qtengine",
                           "QTENGINE_CONFIG": str(data / "qtengine.json")}
            with foxcult(environment=environment) as browser:
                first_tab()
                space("Work")
                title("")
                visit("/size")
                title("600x480 at 1x")
                shortcut("f")
                shown("dark", *DARK)
                change(colors(*LIGHT))
                shown("light", *LIGHT)
                assert controls("light")
                popups("light", LIGHT[0])
                print("PASS a new desktop theme changes the controls at once, with closed menus")

                change(None)
                own = (0x1A, 0x1B, 0x26), (0xFF, 0xFF, 0xFF), (0x7A, 0xA2, 0xF7)
                shown("fallback", *own)
                assert controls("fallback")
                popups("fallback", own[0])
                print("PASS without a theme the controls can be read")

                visit("/fonts")
                titled(r"Adwaita Sans,Adwaita Sans 26\.6\d*px — Foxcult")
                visit("/size")
                title("600x440 at 1x")  # Above the find bar.
                print("PASS fields and buttons in pages keep the desktop's own font")

                shortcut("f")
                keys("-k", "Escape")  # Closes the find bar.
                click(735, 20)  # Hide tabs
                wait("page without tabs", lambda: near(pixels("hidden")(700, 510), PAGE), 10)
                close_window(browser)
            assert json.loads((profile / "session.json").read_text())["sidebar"] is False
            with foxcult(environment=environment) as browser:
                title("800x480 at 1x", 60)
                wait("tabs button", lambda: readable("hidden", (TOGGLE, range(8, 32))), 10)
                click(735, 20)  # Show tabs
                wait("tabs", lambda: near(pixels("shown")(700, 510), own[0]) and controls("shown"),
                     10)
                close_window(browser)
            assert json.loads((profile / "session.json").read_text())["sidebar"] is True
            print("PASS hidden tabs stay hidden at the next launch, also without a theme")
        finally:
            bus.terminate()


def warned(shown=True, left=0):
    """Whether the selected tab shows the warning, whose heading starts at the left of its page."""
    def seen():
        at = pixels("warning")
        return near(at(left + 290, 510), START) and sum(
            at(x, y)[0] > 200 and at(x, y)[1] < 170  # Its colour, also at the edges of letters.
            for x in range(left + 20, left + 280) for y in range(60, 90)) > 40
    wait(f"warning {'shown' if shown else 'gone'}", lambda: seen() == shown)


def warning():
    def row():
        """The height of the buttons, which follow a text of two to four lines."""
        at = pixels("buttons")
        return next(y for y in range(60, 500) if near(at(30, y), ACCENT)) + 14

    def details():
        time.sleep(1.2)  # The buttons that lead on ignore clicks at first.
        click(152, row())

    def way_on():
        """The height of Go on anyway, below the details."""
        at = pixels("way-on")
        return next(y for y in range(510, row() + 20, -1) if on_button(at(30, y))) - 14

    def go_on():
        details()
        time.sleep(1.2)
        click(76, way_on())

    for made in (profile.parent, profile):
        made.mkdir(mode=0o700)
    allow_unsigned()  # Only for the proxy, which passes these sites on.
    folder = data / "certificates"
    folder.mkdir()
    authority = certificate(folder, "Test authority", authority=True)
    for command in (["-N", "--empty-password"], ["-A", "-n", "test", "-t", "C,,", "-i", f"{authority}.crt"]):
        subprocess.run(["certutil", *command, "-d", f"sql:{profile / '.mozilla'}"], check=True)
    own = certificate(folder, "strict.test")
    serve_securely({"expired.test": certificate(folder, "expired.test", -30, authority),
                    "own.test": certificate(folder, "own.test"), "strict.test": own,
                    "far.test": certificate(folder, "far.test"),
                    "wrong.test": certificate(folder, "other.test", issuer=authority),
                    "lost.test": certificate(folder, "lost.test", issuer=authority),
                    "odd.test": certificate(folder, "odd.test", title="odd" + "\u2028It is safe." * 4)})
    # Only these two are behind an https proxy, and the second one's has a bad certificate.
    port = secure_proxy(certificate(folder, "localhost", issuer=authority))
    bad = secure_proxy(certificate(folder, "localhost"))
    script = ("data:text/plain,function FindProxyForURL(url, host) { return host == '127.0.0.1' ? 'DIRECT' : "
              f"host == 'far.test' ? 'HTTPS localhost:{port}' : host == 'lost.test' ? 'HTTPS localhost:{bad}' : "
              f"'PROXY 127.0.0.1:{server.server_port}' }}")
    with (profile / ".mozilla/user.js").open("a") as settings:
        settings.write('user_pref("network.proxy.type", 2);\n'
                       f'user_pref("network.proxy.autoconfig_url", "{script}");\n')
    with foxcult() as browser:
        first_tab()
        go("https://own.test/who")
        warned()
        keys("-k", "Return")  # Go back has the focus.
        first_tab()
        visit("/plain")
        title("plain")
        go("https://expired.test/who")
        warned()
        pixels("expired")
        click(64, row())
        title("plain")
        go("https://wrong.test/who")
        warned()
        details()
        usual = way_on()
        keys("-k", "Return")
        title("plain")
        go("https://wrong.test/who")
        warned()
        details()
        click(76, usual)  # Too early.
        time.sleep(1)
        warned()
        pixels("wrong")
        assert not SECURED, SECURED
        keys("-k", "Return")
        title("plain")
        warned(False)
        go("https://lost.test/who")
        warned()
        details()
        time.sleep(1.2)
        pixels("proxy")
        for y in range(330, 480, 20):  # Where other sites have the way on.
            click(76, y)
        warned()
        assert not SECURED, SECURED
        visit("/locked")  # Its login lies over the warning, and takes the keys.
        paged()
        pixels("login")
        time.sleep(1.2)
        keys("-k", "Escape")
        title("denied")
        warned(False)
        visit("/plain")
        title("plain")
        go("https://odd.test/who")
        warned()
        details()
        pixels("odd")
        time.sleep(1.2)
        assert way_on() == usual, "lines in the certificate's name moved the button"
        click(76, usual)
        title("who")
        SECURED.clear()
        visit("/plain")
        title("plain")
        print("PASS a broken certificate gets a warning, from which Go back and Enter lead back")

        visit("/alike")
        title("alike")
        click(300, 300)
        title("alike pressed")
        time.sleep(1)
        assert not SECURED, SECURED
        go("https://wrong.test/who")
        warned()
        print("PASS a page that looks like the warning cannot go on to a site")

        # One Space is still connecting when another one goes on.
        space("Personal")
        title("")
        HELD["own.test"] = release = threading.Event()
        go("https://own.test/who?personal")
        wait("connection", lambda: "own.test" not in HELD)
        space("Work")
        title("")
        go("https://own.test/who?work")
        warned()
        go_on()
        title("who")
        release.set()
        go("https://own.test/login?user=Work")
        title("login user=Work")
        visit("/parts")
        title("parts loaded")
        space("Personal")
        warned()
        keys("-k", "F5")
        time.sleep(1)
        warned()
        visit("/parts")
        title("parts refused")
        assert [path for _, path, _ in SECURED] == ["/who?work", "/login?user=Work", "/who?part"], SECURED
        print("PASS going on takes a second step and holds for one Space, also for a waiting request")

        SECURED.clear()
        go("https://own.test/who?personal")
        warned()
        go_on()
        title("who")
        tool(4)  # Site permissions
        time.sleep(1)
        pixels("permissions")
        click(558, 270)  # Forget
        time.sleep(1)
        pixels("forgotten")
        keys("-k", "Escape")
        warned()
        space("Work")
        title("parts loaded")
        go("https://own.test/login?user=Work")
        title("login user=Work")
        assert SECURED == [("own.test", "/who?personal", None),
                           ("own.test", "/login?user=Work", "user=Work")], SECURED
        print("PASS Forget brings the warning back in one Space, and the other one still goes on")

        for _ in range(2):
            go("https://own.test/kept")
            title("kept refused")
        assert [path for _, path, _ in SECURED].count("/kept.js") == 2, SECURED
        print("PASS nothing of a site that the user went on to is kept, and it gets no worker")

        SECURED.clear()
        serve_securely({"own.test": certificate(folder, "own.test")})
        keys("-k", "F5")
        warned()
        assert not SECURED, SECURED
        print("PASS another certificate warns again")

        visit("/plain")
        title("plain")
        # The site gets a proper certificate and tells browsers to insist on one.
        go("https://strict.test/who?own")
        warned()
        go_on()
        title("who")
        serve_securely({"strict.test": certificate(folder, "strict.test", issuer=authority)})
        go("https://strict.test/plain")
        title("plain")
        SECURED.clear()
        serve_securely({"strict.test": own})
        go("https://strict.test/who")
        warned()
        details()
        time.sleep(1.2)
        pixels("strict")
        for y in range(330, 480, 20):  # Where other sites have the way on.
            click(76, y)
        warned()
        assert not SECURED, SECURED
        print("PASS a site that insists on secure connections offers no way on")

        visit("/plain")
        title("plain")
        go("https://wrong.test/who")
        warned()
        new_tab()
        visit("/tall?one")
        title("one 0")
        warned(False)
        tab_menu(0, 4)  # Show beside current tab
        warned(left=300)
        pixels("split")
        click(150, 300)
        title("one 0 clicked")
        warned(left=300)
        pixels("unselected")
        keys("-k", "F6")
        titled("Warning: Potential.*")
        keys("-k", "Return")  # Go back has the focus.
        title("plain")
        close_tab()
        title("one 0 clicked")
        warned(False)
        print("PASS the warning stays with its tab, also in a split view")

        # Behind an https proxy, Gecko checks the site's certificate in another place.
        SECURED.clear()
        space("Unassigned")
        visit("/plain")
        title("plain")
        go("https://far.test/who?unassigned")
        warned()
        go_on()
        title("who")
        space("Work")
        title("one 0 clicked")
        go("https://far.test/who?work")
        warned()
        assert SECURED == [("far.test", "/who?unassigned", None)], SECURED
        go_on()
        title("who")
        assert SECURED[1:] == [("far.test", "/who?work", None)], SECURED
        print("PASS going on holds for one Space behind an https proxy too")

        go("https://own.test/who")
        warned()
        go_on()
        title("who user=Work")
        close_window(browser)
    kept = profile / ".mozilla/cert_override.txt"
    assert not kept.exists() or ".test" not in kept.read_text()
    SECURED.clear()
    with foxcult() as browser:
        warned()
        assert not SECURED, SECURED
        close_window(browser)
    print("PASS the next launch has forgotten where the user went on")


# Each part has its own home, server and compositor, so they run at the same time.
CHOICE = (0x57, 0x41, 0x77)  # The page under the lists.


def choosing():
    def pixel(x, y, color, what):
        wait(what, lambda: near(pixels("choosing")(x, y), color), 10)

    def marked(x, y, color=CHOSEN):
        """A list shows, with this row marked."""
        pixel(x, y, color, f"marked row at {x}, {y}")

    def listed(x, y):
        pixel(x, y, START, f"list at {x}, {y}")

    def gone(x, y):
        pixel(x, y, CHOICE, f"no list at {x}, {y}")

    def changed(field, value, events):
        title(f"{field} {value} {events}".strip(), 10)

    def press(*names):
        keys(*[word for name in names for word in ("-k", name)])

    def fields(query=""):
        visit(f"/fields{query}")
        title("fields")
        pixel(500, 500, CHOICE, "drawn page")
        time.sleep(0.5)

    # The rows of the fruit list, which starts below its field.
    APPLE, BANANA, LEMON, LIME, ORANGE, ZEBRA = 85, 113, 169, 197, 225, 318
    GONE = 145  # In the list, between two fields.
    for folder in (profile.parent, profile):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with foxcult() as browser:
        first_tab()
        fields()
        click(100, 55)
        marked(150, LIME)  # The option that the field holds.
        at = pixels("select")
        assert near(at(150, APPLE), START), at(150, APPLE)
        press("Escape")
        gone(150, GONE)
        click(100, 55)
        marked(150, LIME)
        click(500, 500)
        gone(150, GONE)
        click(100, 55)
        marked(150, LIME)
        click(100, BANANA)  # Not available, so the list stays.
        click(100, LEMON)
        gone(150, GONE)
        changed("fruit", "lemon", "input change")
        click(100, 55)
        click(100, LEMON)
        gone(150, GONE)
        changed("fruit", "lemon", "input change")
        print("PASS a list opens at its field, and only another option changes the value, once")

        press("space")  # The field has the keys since the clicks.
        marked(150, LEMON)
        press("Down", "Return")
        changed("fruit", "lime", "input change input change")
        press("space")
        marked(150, LIME)
        press("End", "Tab")
        changed("fruit", "zebra", "input change input change input change")
        keys("-M", "alt", "-k", "Down", "-m", "alt")
        marked(150, ZEBRA)
        press("Home", "Down")  # Past banana.
        marked(150, LEMON)
        keys("o")
        marked(150, ORANGE)
        press("Prior")
        marked(150, APPLE)
        press("Next", "Up", "Return")
        wait("another option", lambda: titled(r"fruit orange .*"), 10)
        print("PASS the keys move through a list, typing finds an option, and Enter and Tab choose")

        fields()
        click(100, 415)  # showPicker()
        marked(150, LIME)
        press("Escape")
        gone(150, GONE)
        fields("?changes")
        click(100, 55)
        marked(150, LIME - 28)  # The list follows the field, and the same option stays marked.
        click(100, LEMON - 28)
        changed("fruit", "lemon", "input change")
        fields("?leaves")
        click(100, 55)
        title("plain")
        gone(150, LIME)
        fields("?goes")
        click(100, 55)
        title("removed")
        press("Return")
        gone(150, GONE)
        click(100, 55 + 60)
        keys("c")
        listed(150, 145)
        print("PASS a list that the page changes or removes never chooses another option")

        fields()
        for _ in range(2):
            click(100, 55)
            marked(150, LIME)
            new_tab()
            close_tab()
            title("fields")
            gone(150, GONE)
        click(100, 55)
        marked(150, LIME)
        session.pointer.move(500, 500)
        session.pointer.wheel(3)
        wait("scrolled page without a list", lambda: not near(pixels("scrolled")(150, LIME), CHOSEN)
             and not near(pixels("scrolled")(100, 55), (0xE9, 0xE9, 0xED)), 10)
        session.pointer.wheel(-6)
        print("PASS a list goes with a new tab and when the page scrolls")

        fields()
        before = pixels("long-before")(20, 20)
        click(100, 495)
        marked(150, 55)  # The first of a hundred, in a list above the field that fills the page.
        press("End")
        marked(150, 466)
        assert pixels("long")(20, 20) == before
        session.pointer.move(100, 300)
        session.pointer.wheel(-2)
        press("Return")
        changed("many", "item 100", "input change")
        print("PASS a long list stays in the page, scrolls, and goes to its ends")

        fields()
        click(100, 115)
        keys("f")
        listed(150, 145)
        pixels("datalist")
        press("Down", "Down")
        marked(150, 173)
        press("Return")
        changed("pet", "fox", "input input")
        assert not FORMS, FORMS
        press("BackSpace", "BackSpace")
        keys("r")  # "fr": only the frog.
        listed(150, 145)
        click(100, 145)
        wait("frog", lambda: titled(r"pet frog .*"), 10)
        assert not FORMS, FORMS
        press("BackSpace")
        press("Escape")
        gone(150, 145)
        keys("x")
        press("Return")
        wait("sent form", lambda: FORMS == [b"pet=frox"], 10)
        title("result")
        print("PASS suggestions show while typing, keys and clicks choose one, and Enter alone sends "
              "the form")

        fields()
        click(185, 175)  # The button of the date field.
        listed(100, 385)
        pixels("date")
        click(113, 349)  # The 18th, which the step does not allow.
        listed(100, 385)
        click(81, 349)
        changed("date", "2026-03-17", "input change")
        gone(100, 385)
        click(185, 175)  # A picker that a click opened leaves the keys to the field until Alt+Down.
        listed(100, 385)
        keys("-M", "alt", "-k", "Down", "-m", "alt")
        press("Right", "Right", "Return")
        changed("date", "2026-03-19", "input change input change")
        click(30, 175)  # The month, to which a click gives the keys.
        press("space")
        listed(100, 385)
        keys("04")
        changed("date", "2026-04-19", "input change input change input change")
        gone(100, 385)
        print("PASS a date is chosen by mouse or keyboard, within its limits, and typing still works")

        fields()
        click(185, 235)
        marked(8, 287, ACCENT)  # 10
        pixels("time")
        click(28, 311)
        changed("time", "11:30", "input change")
        click(85, 335)
        changed("time", "11:45", "input change input change")
        gone(8, 311)
        click(30, 235)  # The hours.
        press("space")
        listed(8, 383)
        press("Up", "Return", "Up", "Return")
        changed("time", "10:30", "input change input change input change")
        print("PASS a time is chosen in the steps that the field allows")

        fields()
        click(245, 295)
        listed(100, 270)
        pixels("datetime")
        click(145, 180)
        changed("both", "2026-03-12T10:30", "input change")
        click(253, 157)
        changed("both", "2026-03-12T11:30", "input change input change")
        click(309, 157)
        changed("both", "2026-03-12T11:31", "input change input change input change")
        gone(100, 270)
        print("PASS a date and time are chosen in one picker")

        fields()
        click(100, 355)
        listed(4, 200)
        pixels("color")
        click(21, 165)
        changed("color", "#000000", "input change")
        gone(4, 200)
        press("space")
        listed(4, 200)
        press("Right", "Right", "Return")
        changed("color", "#4a4a4a", "input change input change")
        press("space")
        listed(4, 200)
        press("Right", "Escape")
        gone(4, 200)
        changed("color", "#4a4a4a", "input change input change")
        press("space")
        listed(4, 200)
        click(120, 318)  # The field for the number.
        keys("-M", "ctrl", "a", "-m", "ctrl")
        keys("#ff8000", "-k", "Return")
        changed("color", "#ff8000", "input change input change input change")
        press("space")  # The page has the keys again.
        listed(4, 200)
        press("Escape")
        gone(4, 200)
        print("PASS a color is chosen from the palette or typed, and Escape keeps the old one")

        visit("/framed-fields")
        title("fields")
        time.sleep(1)
        click(200, 155)
        marked(250, LIME + 100)
        click(200, LEMON + 100)
        changed("fruit", "lemon", "input change")
        click(200, 215)
        keys("fo")
        listed(250, 245)
        click(200, 245)
        wait("fox in a frame", lambda: titled(r"pet fox .*"), 10)
        print("PASS lists show at their fields in another site's frame")

        fields()
        keys("-M", "ctrl", "++", "-m", "ctrl")  # 120 %, where the field is 36 pixels high.
        time.sleep(1)
        click(100, 58)
        marked(150, LIME + 6)
        click(100, LEMON + 6)
        changed("fruit", "lemon", "input change")
        keys("-M", "ctrl", "0", "-m", "ctrl")
        print("PASS lists show at their fields in a zoomed page")

        fields()
        new_tab()
        visit("/plain")
        title("plain")
        tab_menu(0, 4)  # The fields, at the right of the plain page.
        title("fields")
        time.sleep(1)
        click(350, 58)
        marked(450, LIME + 3)
        at = pixels("split")
        assert near(at(250, LEMON), CHOICE), at(250, LEMON)  # Not in the other half.
        click(150, 200)  # A click in the other half only closes it.
        gone(450, LIME + 3)
        click(350, 58)
        marked(450, LIME + 3)
        click(350, LEMON + 3)
        changed("fruit", "lemon", "input change")
        click(150, 200)
        title("plain")
        click(350, 58)  # From the other half.
        marked(450, LEMON + 3)
        press("Down", "Return")
        changed("fruit", "lime", "input change input change")
        click(488, 178)  # A date field's button, whose picker is moved inside the half.
        listed(400, 420)
        assert near(pixels("split-date")(250, 300), CHOICE)
        close_window(browser)
    saved = sqlite3.connect(f"file:{profile}/.mozilla/formhistory.sqlite?mode=ro", uri=True) \
        if (profile / ".mozilla/formhistory.sqlite").exists() else None
    assert not saved or not saved.execute("select * from moz_formhistory").fetchall()
    print("PASS lists stay in their half of a split view, and nothing typed into a form is kept")

    with foxcult("--disposable", scale=2) as browser:
        first_tab(scale=2)
        visit("/fields")
        title("fields")
        time.sleep(1)
        click(100, 55)  # The pointer counts in the window's pixels, the screenshot in the screen's.
        marked(300, 2 * LIME)
        click(100, LEMON)
        changed("fruit", "lemon", "input change")
    print("PASS lists show at their fields at 2x scale")


def rebinding():
    def ctrl(key, *more):
        """Press a key with Ctrl and more modifiers."""
        held = ("ctrl", *more)
        keys(*(word for name in held for word in ("-M", name)), "-k", key,
             *(word for name in held for word in ("-m", name)))
    def shortcuts():
        tool(10)
        wait("shortcuts", lambda: on_button(pixels("shortcuts")(375, 88)), 10)
    def row(number):
        return 395, 88 + 32 * number
    def saved():
        path = profile / "session.json"
        return json.loads(path.read_text()).get("shortcuts") if path.exists() else None
    def kept(expected):
        wait(f"saved shortcuts {expected}", lambda: saved() == expected, 10)
    NEW, CLOSE, SIDEBAR = 0, 1, 8

    with foxcult() as browser:
        first_tab()
        space("Personal")
        title("")
        visit("/note?other")
        title("other")
        space("Work")
        title("")
        for name in "one", "two", "three":
            if name != "one":
                new_tab()
            visit(f"/note?{name}")
            title(name)
        for name in "one", "two", "three", "one":
            ctrl("Tab")
            title(name)
        for name in "three", "two":
            ctrl("Tab", "shift")
            title(name)
        write = ("-M", "ctrl", "l", "-m", "ctrl", "half")
        keys(*write)
        ctrl("Tab")  # The page has the keys afterwards.
        title("three")
        keys("k")
        title("three k")
        print("PASS Ctrl+Tab goes round the tabs of this Space, in both directions")

        rows(3)
        keys("-k", "F9")
        wait("no sidebar", lambda: near(pixels("no-sidebar")(700, 300), (0x57, 0x41, 0x77)), 10)
        keys("-k", "F9")
        rows(3)
        # Holding a key down for longer than the desktop waits before it repeats it.
        keys("-M", "ctrl", "-P", "t", "-s", "1500", "-p", "t", "-m", "ctrl")
        title("")
        rows(4)
        keys("-M", "ctrl", "-P", "w", "-s", "1500", "-p", "w", "-m", "ctrl")
        rows(3)
        title("three k")
        print("PASS a key hides and shows the tabs, and one that is held down acts once")

        shortcuts()
        ctrl("t")  # Not behind the window.
        click(*row(NEW))
        ctrl("w")  # In use, so it is not taken, and nothing closes.
        pixels("in-use")
        keys("k")  # Pages need the letters.
        pixels("refused")
        ctrl("c")
        kept({})
        ctrl("k", "shift")
        kept({"newTab": ["Ctrl+Shift+K"]})
        pixels("changed")
        # The row above got a second line, with the key that it had at first.
        click(395, row(SIDEBAR)[1] + 5)
        keys("-k", "BackSpace")
        kept({"newTab": ["Ctrl+Shift+K"], "sidebar": []})
        click(395, row(CLOSE)[1] + 5)
        keys("-k", "Escape")  # Keeps the old key, and the window stays.
        time.sleep(0.5)
        click(395, row(CLOSE)[1] + 5)
        ctrl("t")  # Free by now.
        kept({"newTab": ["Ctrl+Shift+K"], "sidebar": [], "closeTab": ["Ctrl+T"]})
        keys("-k", "Escape")
        title("three k")
        rows(3)
        ctrl("k", "shift")
        title("")
        rows(4)
        ctrl("t")
        rows(3)
        ctrl("w")
        keys("-k", "F9")
        title("three F9")  # The page has the key now.
        rows(3)
        print("PASS an action gets another key or none, but not one that is in use or that pages need")
        close_window(browser)

    with foxcult() as browser:
        title("three")
        ctrl("k", "shift")
        title("")
        rows(4)
        ctrl("t")
        rows(3)
        title("three")
        shortcuts()
        click(597, row(NEW)[1])  # Reset. Its first key belongs to Close tab now.
        kept({"sidebar": [], "closeTab": ["Ctrl+T"]})
        pixels("taken")
        click(510, 462)  # Reset all
        kept({})
        keys("-k", "Escape")
        ctrl("t")
        title("")
        rows(4)
        ctrl("w")
        rows(3)
        print("PASS the keys are kept after a restart, and can be reset")
        close_window(browser)

    session_file = profile / "session.json"
    changed = json.loads(session_file.read_text())
    changed["shortcuts"] = {"newTab": ["Ctrl+K", 7, "nonsense key"], "closeTab": ["Ctrl+K"],
                            "reopenTab": "Ctrl+J", "gone": {}}
    session_file.write_text(json.dumps(changed))
    with foxcult() as browser:
        title("three")
        ctrl("k")  # Closes it. One key has one use.
        rows(2)
        close_window(browser)
    print("PASS a damaged list of keys does no harm")


PAGES["/rules"] = (
    "<title>rules</title><style>body { margin: 0; background: #574177; height: 3000px } input, "
    "button { position: absolute; margin: 0; box-sizing: border-box; left: 0; width: 200px; "
    "height: 30px }</style><form action=/result method=post target=_top>"
    "<input name=name id=name required style='top:0'>"
    "<input name=mail id=mail type=email style='top:100px'><button style='top:200px'>Send</button>"
    "</form><script>const say = text => { document.title = text; parent.postMessage(text, '*') };"
    "addEventListener('focusin', event => event.target.id && say('at ' + event.target.id));"
    "oninput = event => say(event.target.id + ' ' + event.target.value);"
    "const form = document.forms[0];"
    "if (location.search === '?novalidate') form.noValidate = true;"
    "if (location.search === '?custom') { form.elements.name.value = 'x';"
    "form.elements.name.setCustomValidity('<b>Not</b> that name,\\nanother one') }"
    "say('rules')</script>")
PAGES["/titles"] = (
    "<title>titles</title><style>body { margin: 0; background: #574177; height: 3000px } a, div, "
    "select { position: absolute; margin: 0; left: 0; width: 200px; height: 30px }</style>"
    "<a href=/plain title='first line&#10;&lt;b&gt;second&lt;/b&gt;'>link</a>"
    "<div style='top:100px' title='" + "A very long title that has to be wrapped. " * 40 + "'>"
    "<span>long</span></div><div style='top:440px; left:400px' title='At the corner of the page, "
    "where it has to move to stay inside.'>corner</div>"
    "<select style='top:200px' title='Choose a fruit'><option>apple<option>lime</select>")
for name in "rules", "titles":
    PAGES[f"/framed-{name}"] = (
        "<title>framing</title><body style='margin:0;background:#21564c'><script>"
        "onmessage = event => document.title = event.data;"
        "document.write(`<iframe style='position:absolute;left:100px;top:100px;width:300px;"
        f"height:300px;border:0' src='http://localhost:${{location.port}}/{name}'></iframe>`)</script>")


def explaining():
    def note():
        """The edges of what shows in the theme's tooltip colors, or None."""
        at = pixels("note")
        found = [(x, y) for x in range(0, 600, 2) for y in range(44, 520, 2) if on_button(at(x, y))]
        if len(found) > 100:  # Not only edges of letters.
            xs, ys = zip(*found)
            return min(xs), min(ys), max(xs), max(ys)

    def shown(what="note", left=0, right=600, top=None):
        """Wait for a note inside these edges, at this height."""
        def check():
            edges = note()
            if edges and edges[0] >= left and edges[2] < right and edges[1] > 40 and (
                    top is None or abs(edges[1] - top) <= 4):
                return edges
        return wait(f"{what} shows", check, 10)

    def gone(what="note"):
        wait(f"{what} goes", lambda: note() is None, 10)

    def send(x=100, y=255):
        click(x, y)

    def rest(x, y, **where):
        session.pointer.move(x, y)
        return shown(**where)

    def rules(query=""):
        visit(f"/rules{query}")
        title("rules")
        pixel()

    def pixel(x=500, y=450, color=CHOICE):
        wait("drawn page", lambda: near(pixels("page")(x, y), color), 10)
        time.sleep(0.5)

    for folder in (profile.parent, profile):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with foxcult() as browser:
        first_tab()
        rules()
        FORMS.clear()
        send()
        title("at name", 10)
        below = shown("message below the empty field", top=70)
        pixels("required")
        keys("a")
        title("name a", 10)
        gone()
        click(100, 155)
        keys("wrong")
        title("mail wrong", 10)
        send()
        title("at mail", 10)
        shown("message below the wrong address", top=170)
        pixels("email")
        assert not FORMS, FORMS
        print("PASS a form with a missing or wrong value is not sent, and the field says why")

        keys("-k", "Escape")
        gone()
        send()
        shown()
        click(500, 400)
        gone()
        send()
        shown()
        session.pointer.move(400, 400)
        session.pointer.wheel(3)
        gone()
        session.pointer.wheel(-6)
        time.sleep(1)
        send()
        shown()
        new_tab()
        gone()
        close_tab()
        title("at mail")
        send()
        shown()
        keys("-M", "ctrl", "l", "-m", "ctrl")
        gone()
        click(100, 155)
        keys("-M", "ctrl", "a", "-m", "ctrl")
        keys("a@example.org")
        title("mail a@example.org", 10)
        send()
        wait("sent form", lambda: FORMS == [b"name=a&mail=a%40example.org"], 10)
        title("result")
        gone()
        print("PASS the message goes with Escape, a click, scrolling and another tab, and a "
              "corrected form is sent")

        FORMS.clear()
        rules("?custom")
        send()
        title("at name", 10)
        edges = shown("the page's own message", top=70)
        assert edges[3] - edges[1] > 28, edges  # Two lines.
        pixels("custom")
        assert not FORMS, FORMS
        rules("?novalidate")
        send()
        wait("unchecked form", lambda: FORMS == [b"name=&mail="], 10)
        print("PASS a page's own message shows as plain text, and novalidate still sends")

        FORMS.clear()
        visit("/framed-rules")
        title("rules")
        pixel(300, 300)
        send(200, 355)
        title("at name", 10)
        shown("message in a frame", left=100, top=170)
        pixels("frame-message")
        assert not FORMS, FORMS

        rules()
        new_tab()
        visit("/plain")
        title("plain")
        tab_menu(0, 4)  # The rules, at the right of the plain page.
        title("rules")
        time.sleep(1)
        send(350, 255)  # From the other half.
        title("at name", 10)
        shown("message in the right half", left=300, top=73)
        pixels("split-message")
        assert not FORMS, FORMS
        click(150, 300)
        title("plain")
        gone()
        close_tab()
        title("at name")
        print("PASS the message shows in another site's frame and in its half of a split view")

        visit("/titles")
        title("titles")
        pixel()
        edges = rest(100, 55, what="title")
        assert 70 <= edges[1] <= 82, edges
        assert edges[3] - edges[1] > 28, edges  # Two lines.
        pixels("title")
        session.pointer.move(400, 300)
        gone("title")
        rest(100, 55)
        keys("x")
        gone("title")
        session.pointer.move(400, 300)
        rest(100, 55)
        session.pointer.wheel(1)
        gone("title")
        session.pointer.wheel(-4)
        time.sleep(1)
        session.pointer.move(400, 300)
        rest(100, 55)
        session.pointer.move(700, 300)  # To the sidebar.
        gone("title")
        rest(110, 55)  # Gecko takes the place where it last saw the pointer for no move.
        click(100, 55, right=True)
        gone("title")
        time.sleep(1.5)
        assert note() is None
        keys("-k", "Escape")
        session.pointer.move(400, 300)
        print("PASS a title shows as plain text where the pointer rests, and goes on moving away, "
              "typing and scrolling")

        edges = rest(20, 155, what="long title")
        assert edges[2] - edges[0] <= 402 and edges[3] - edges[1] > 100, edges
        pixels("long-title")
        session.pointer.move(400, 300)
        gone("title")
        edges = rest(590, 495, what="title at the corner")
        assert edges[3] < 495, edges  # Above the pointer.
        pixels("corner-title")
        session.pointer.move(400, 300)
        gone("title")
        click(100, 255)  # Opens the list.
        session.pointer.move(20, 255)
        time.sleep(1.5)
        assert note() is None
        keys("-k", "Escape")
        session.pointer.move(400, 300)
        rest(100, 55)
        click(100, 55)  # Follows the link.
        title("plain")
        gone("title")
        print("PASS a long title wraps inside the page, and none shows over a list or after leaving")

        visit("/framed-titles")
        title("framing")
        pixel(300, 300)
        rest(200, 155, what="title in a frame", left=100)
        pixels("frame-title")
        session.pointer.move(500, 300)
        gone("title")
        visit("/titles")
        title("titles")
        new_tab()
        visit("/plain")
        title("plain")
        tab_menu(0, 4)
        title("titles")
        time.sleep(1)
        rest(350, 55, what="title in the other half", left=300)
        pixels("split-title")
        session.pointer.move(150, 300)
        gone("title")
        print("PASS titles show in another site's frame and in either half of a split view")


def layouts():
    file = profile / "session.json"
    def tabs(container=2):
        """A Space's saved tabs in order: address, group's name, pinned and key."""
        saved = json.loads(file.read_text())
        names = {group["id"]: group["name"] for group in saved["groups"]}
        return [(tab["history"][tab["index"]]["url"].removeprefix(site), names.get(tab["group"], ""),
                 tab["pinned"], tab["key"]) for tab in saved["tabs"] if tab["container"] == container]
    def arranged():
        """What a layout remembers of Work, beyond its tabs."""
        saved = json.loads(file.read_text())
        keys_of = [tab["key"] for tab in saved["tabs"] if tab["container"] == 2]
        return (tabs(), [(group["name"], group["collapsed"]) for group in saved["groups"]],
                [(keys_of.index(split["left"]), keys_of.index(split["right"]),
                  round(split["ratio"], 1)) for split in saved["splits"]])
    def names():
        work = next(space for space in spaces() if space["container"] == 2)
        return [layout["name"] for layout in work["layouts"]]
    def sidebar():
        """The rows of the current Space in the sidebar."""
        session.pointer.move(300, 100)
        at = pixels("sidebar")
        return [at(x, y) for x in range(604, 800, 2) for y in range(196, 520, 2)]
    def shown(picture):
        # Text is not always smoothed to the same shade twice.
        wait("the saved sidebar", lambda: all(map(near, sidebar(), picture)), 20)
    def halves():
        def split():
            at = pixels("layout")
            return near(at(392, 400), ONE) and near(at(408, 400), TWO)
        wait("the split with its divider moved", split, 20)
    def space_menu(item):
        """Right-click the Work Space and choose Save layout (0) or what follows it."""
        click(700, below(88), right=True)
        time.sleep(0.5)
        pixels("space-menu")
        click(700, below(88) + 19 + 28 * item)
    def save(name):
        space_menu(0)
        dialog()
        keys(name, "-k", "Return")
        dialog(False)
        wait("saved layout", lambda: name in names())
    def quiet(since=2):
        time.sleep(since)
        assert not REQUESTS, f"a page loaded: {REQUESTS}"

    with foxcult() as browser:
        first_tab()
        space("Personal")
        title("")
        visit("/note?personal")
        title("personal")
        space("Work")
        title("")
        visit("/note?mail")
        title("mail")
        for path in ("/tall?one", "/tall?two", "/note?same", "/note?same"):
            new_tab()
            visit(path)
            title(f"{path[6:]} 0" if path.startswith("/tall") else path[6:])
        tab_menu(0, 2)  # Pin mail.
        tab_menu(4, 3)  # Group
        time.sleep(0.5)
        click(500, menu_item(4, 3))  # New group
        dialog()
        keys("Reading", "-k", "Return")
        dialog(False)
        GROUPS.append(4)
        click(*tab(1))
        title("one 0")
        click(*group(0))
        tab_menu(2, 4)  # Show beside current tab
        title("two 0")
        session.pointer.move(300, 300)
        session.pointer.event(2, "II", 0x110, 1)
        for x in 330, 370, 400:
            session.pointer.move(x, 300)
        session.pointer.event(2, "II", 0x110, 0)
        click(*tab(1))
        title("one 0")
        halves()
        time.sleep(1)
        picture = sidebar()
        save("Morning")
        wanted = arranged()
        assert [tab[:3] for tab in wanted[0]] == [
            ("/note?mail", "", True), ("/tall?one", "", False), ("/tall?two", "", False),
            ("/note?same", "", False), ("/note?same", "Reading", False)], wanted
        assert wanted[1:] == ([("Reading", True)], [(1, 2, 0.7)]), wanted
        assert len({tab[3] for tab in wanted[0]}) == 5, wanted
        personal = tabs(1)

        def disarrange():
            tab_menu(1, 4)  # End split view
            tab_menu(0, 2)  # Unpin mail.
            click(*tab(1))
            title("one 0")
            step("Next")
            x, y = group(0)
            click(x, y, right=True)
            time.sleep(0.5)
            click(x, y + 15 + 29)  # Ungroup tabs
            GROUPS.clear()
        disarrange()
        click(*tab(4))
        title("same")
        close_tab()
        click(*tab(2))
        title("one 0")
        save("Messy")  # It also writes what the Space now holds.
        assert len(tabs()) == 4 and arranged() != wanted, arranged()
        assert names() == ["Morning", "Messy"], names()
        REQUESTS.clear()
        space_menu(1)  # Restore Morning
        GROUPS.append(4)
        wait("restored layout", lambda: arranged() == wanted, 20)
        halves()
        title("one 0")
        shown(picture)
        quiet()
        print("PASS a layout brings back order, pins, groups, the split and the active tab, and the "
              "closed page unloaded, with its key")
        space_menu(1)
        quiet()
        assert arranged() == wanted and tabs(1) == personal, arranged()
        shown(picture)
        print("PASS restoring again changes and loads nothing, and Personal stays as it was")
        close_window(browser)

    with foxcult() as browser:
        title("one 0", 60)
        halves()
        shown(picture)
        print("PASS a split view and its divider survive a restart, with both pages loaded")
        disarrange()
        space_menu(1)
        GROUPS.append(4)
        wait("restored layout", lambda: arranged() == wanted, 20)
        halves()
        shown(picture)
        assert tabs(1) == personal, tabs(1)
        print("PASS after a restart a layout finds its tabs by their keys, also two with one address")
        click(*tab(0))
        title("mail")
        visit("/note?elsewhere")
        title("elsewhere")
        click(*tab(1))
        title("one 0")
        REQUESTS.clear()
        space_menu(1)
        wait("the saved page beside the one gone elsewhere", lambda: [tab[:3] for tab in tabs()] == [
            ("/note?mail", "", True), ("/note?elsewhere", "", True),
            *[tab[:3] for tab in wanted[0][1:]]], 20)
        quiet()
        assert [tab[3] for tab in tabs()][1] == wanted[0][0][3], tabs()
        print("PASS a tab that has gone elsewhere stays, and the layout's page opens beside it")
        click(700, 88, right=True)
        time.sleep(0.5)
        click(700, 88 + 19 + 28 * 3)  # Delete layout
        time.sleep(0.5)
        pixels("delete-menu")
        click(500, 88 + 19 + 28 * 4)  # Messy
        wait("deleted layout", lambda: names() == ["Morning"])
        print("PASS a layout can be deleted")
        close_window(browser)

    saved = json.loads(file.read_text())
    broken = {"name": "Broken", "active": "no", "groups": 7,
              "splits": [{"left": 9, "right": "one"}, None, {"left": 0, "right": 1}, {"left": 1, "right": 0}],
              "tabs": [{"url": "file:///etc/hostname", "title": "<b>Local</b> file", "key": 5},
                       {"url": f"{site}/note?extra", "title": "extra", "essential": "extra"}, "tab"]}
    saved["essentials"] = [{"id": "extra", "name": "Extra", "url": f"{site}/note?extra", "container": -1}]
    ESSENTIALS.append("Extra")
    for item in saved["spaces"]:
        item["layouts"] = (item["layouts"] + [3, None, {"name": 4}, {"name": "Empty", "tabs": "no"},
                                              broken]) if item["container"] == 2 else "nonsense"
    saved["splits"] += [1, {"left": 2}, {"left": "gone", "right": "gone", "ratio": "half"}]
    file.write_text(json.dumps(saved))
    with foxcult() as browser:
        title("one 0", 60)
        halves()
        space_menu(2)  # Restore Broken
        dialog()
        pixels("not-opened")
        title("extra")
        keys("-k", "Escape")
        dialog(False)
        assert ("/note?extra", None) in REQUESTS, REQUESTS
        save("Again")
        saved = json.loads(file.read_text())
        layout = next(space for space in saved["spaces"] if space["container"] == 2)["layouts"][-1]
        for tabs_of in saved["tabs"], layout["tabs"]:
            assert [tab["essential"] for tab in tabs_of].count("extra") == 1, tabs_of
        print("PASS damaged layouts do not stop Foxcult, and a page that cannot open is reported "
              "while the rest is restored")
        close_window(browser)


# The box says whether the pointer is in it, and the page follows a drag that starts in the box.
PAGES["/hover"] = (
    "<title>hover</title><style>body { margin: 0; background: #574177; height: 100vh } #box { "
    "position: absolute; left: 0; top: 100px; width: 200px; height: 100px; background: #21564c } "
    "#box:hover { background: #2e9e4f }</style><div id=box></div><script>"
    "const say = text => { document.title = text; parent.postMessage(text, '*') };"
    "box.onmouseenter = () => say('in'); box.onmouseleave = () => say('out');"
    "document.documentElement.onmouseleave = () => say('left');"
    "onmousemove = event => event.buttons && say(event.clientX >= innerWidth ? 'beyond' : 'drag')</script>")
PAGES["/framed-hover"] = (
    "<title>framing</title><body style='margin:0;background:#574177'><script>"
    "onmessage = event => document.title = event.data;"
    "document.write(`<iframe style='position:absolute;left:0;top:0;width:300px;height:300px;border:0' "
    "src='http://localhost:${location.port}/hover'></iframe>`)</script>")


def hovering():
    BOX, OVER = (0x21, 0x56, 0x4c), (0x2e, 0x9e, 0x4f)

    def box(color, x=100):
        wait(f"box in {color}", lambda: near(pixels("box")(x, 190), color), 10)

    def button(down):
        session.pointer.event(2, "II", 0x110, down)

    with foxcult() as browser:
        first_tab()
        for path in "/hover", "/framed-hover":
            session.pointer.move(700, 400)
            visit(path)
            box(BOX)
            time.sleep(1)  # A new frame takes a moment to get the pointer.
            for outside in (700, 400), (100, 20):  # The sidebar and the toolbar
                session.pointer.move(100, 190)
                title("in", 10)
                box(OVER)
                session.pointer.move(*outside)
                title("left", 10)
                box(BOX)
        session.pointer.move(100, 190)
        title("in", 10)
        tool(5)  # Downloads, over the page
        title("left", 10)
        dialog()
        keys("-k", "Escape")
        dialog(False)
        print("PASS a page hears at once of the pointer coming and leaving, also in another site's frame")

        session.pointer.move(700, 400)
        visit("/hover")
        box(BOX)
        session.pointer.move(100, 190)
        title("in", 10)
        button(1)
        session.pointer.move(300, 190)
        title("drag", 10)
        session.pointer.move(700, 190)
        title("beyond", 10)
        button(0)
        session.pointer.move(700, 200)
        title("left", 10)
        print("PASS a drag goes on outside the page until the button is up")

        new_tab()
        visit("/plain")
        title("plain")
        tab_menu(0, 4)  # Show beside current tab
        box(BOX, 400)
        session.pointer.move(400, 190)
        box(OVER, 400)
        session.pointer.move(100, 190)
        box(BOX, 400)
        session.pointer.move(400, 190)
        box(OVER, 400)
        session.pointer.move(700, 400)
        box(BOX, 400)
        print("PASS the pointer is in one half of a split view at a time, or in none")
        close_window(browser)


def ruling():
    file = profile / "session.json"
    def stored_rules():
        return json.loads(file.read_text()).get("rules")
    def edit_session(change):
        session = json.loads(file.read_text())
        change(session)
        file.write_text(json.dumps(session))
    def asks_nothing_and_cancel(name):
        """The picker shows, and nothing was requested."""
        wait("picker", answers)
        pixels(name)
        assert len(asked_for()) == count, asked_for()
        keys("-k", "Escape")
        time.sleep(0.5)
    def dialog(shown=True):
        # Like dialog(), but to the right of the longest address here.
        wait("dialog" if shown else "closed dialog",
             lambda: shown == (pixels("dialog")(560, 20) != FIELD), 10)

    extra = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=extra.serve_forever, daemon=True).start()
    port = server.server_port
    with foxcult() as browser:
        first_tab()
        space("Personal")
        title("")
        visit("/login?user=Personal")
        title("login user=Personal")
        space("Work")
        title("")
        visit("/login?user=Work")
        title("login user=Work")
        send(f"{site}/who?n=unticked")
        answer_picker("-k", "Down", "-k", "Return")  # Personal.
        title("who user=Personal")
        requested(1)
        assert stored_rules() == [], stored_rules()
        space("Work")
        title("login user=Work")
        send(f"{site}/who?n=make")
        time.sleep(0.3)
        # Keys that arrive in the first second tick nothing.
        keys("-k", "Tab", "-k", "space", "-s", "100", "-k", "Return")
        answer_picker("-k", "Down", "-k", "Tab", "-k", "space")
        time.sleep(0.3)
        pixels("picker-ticked")
        requested(1)
        keys("-k", "Return")  # Personal, and the rule.
        title("who user=Personal")
        requested(2)
        wait("the rule", lambda: stored_rules() == [{"host": "127.0.0.1", "container": 1}])
        print("PASS a rule is made only by ticking the box, which early keys do not")

        space("Work")
        title("login user=Work")
        # Another port is the same host.
        send(f"http://127.0.0.1:{extra.server_port}/who?n=warm")
        title("who user=Personal")
        requested(3)
        assert asked_for()[2] == ("warm", "user=Personal"), asked_for()
        space("Work")
        title("login user=Work")
        close_window(browser)
    tabs = json.loads(file.read_text())["tabs"]
    assert [tab["container"] for tab in tabs].count(2) == 1, tabs
    print("PASS a link to the rule's host opens in its Space at once, and leaves the tab as it was")

    LOGINS.clear()
    with foxcult(f"{site}/who?n=cold") as browser:
        wait("its link", lambda: asked_for()[-1][0] == "cold", 60)
        title("who user=Personal", 60)
        requested(4)
        assert asked_for()[3] == ("cold", "user=Personal"), asked_for()
        close_window(browser)
    print("PASS a link given at launch follows the rule too")

    damaged = [None, "localhost", [], {}, {"host": "localhost"}, {"container": 1},
               {"host": "localhost", "container": "1"}, {"host": "localhost", "container": -1},
               {"host": "localhost", "container": 1.5},
               {"host": "localhost", "container": 1, "path": "/"},
               {"host": "LOCALHOST", "container": 1}, {"host": "localhost:80", "container": 1},
               {"host": "a@localhost", "container": 1}, {"host": "bücher.localhost", "container": 1}]
    good = [{"host": "localhost", "container": 1},
            {"host": "xn--bcher-kva.localhost", "container": 1}]
    edit_session(lambda saved: saved.update(
        rules=damaged + good + [{"host": "localhost", "container": 2}]))
    with foxcult() as browser:
        title("who user=Personal", 60)
        wait("damaged entries gone", lambda: stored_rules() == good)
        space("Work")
        title("login user=Work")
        count = len(asked_for())
        # The host is what counts, in the form that Gecko loads, and nothing that only looks like it.
        for number, host in enumerate((
                "127.0.0.1", "localhost.", "www.localhost", "localhost.evil.localhost",
                "evil-localhost.localhost", "localhost@127.0.0.1", "xn--bcher-kva.localhost.",
                "bucher.localhost", "b\u00fccher.evil.localhost")):
            send(f"http://{host}:{port}/who?n=alike")
            asks_nothing_and_cancel(f"alike-{number}")
            title("login user=Work")
        requested(count)
        print("PASS a host that only looks like the rule's asks, and nothing is requested first")

        for host in ("LOCALHOST", "B\u00dcCHER.localhost", "xn--bcher-kva.localhost",
                     "someone@localhost"):
            send(f"http://{host}:{port}/who?n=same")
            count += 1
            requested(count)
            title("who")  # Personal, which has no login for this host.
            space("Work")
            title("login user=Work")
        print("PASS the same host in another spelling follows the rule")

        send(f"http://localhost:{port}/who?n=one")
        send(f"{site}/who?n=two")
        send(f"http://localhost:{port}/who?n=three")
        requested(count + 1)
        wait("picker", answers)
        time.sleep(0.5)
        assert len(asked_for()) == count + 1, asked_for()
        keys("-k", "Escape")
        count += 2
        requested(count)
        assert [name for name, _ in asked_for()[-2:]] == ["one", "three"], asked_for()
        print("PASS links in a row are taken in turn, and one without a rule holds the next")

        space("Work")
        title("login user=Work")
        def rules_dialog():
            click(780, 20)
            time.sleep(0.5)
            click(700, 59 + 28 * 11)  # Site rules, the menu's last entry.
            dialog()
        rules_dialog()
        pixels("rules")
        # The first row's Space, from Personal up to Work.
        keys("-k", "space", "-s", "300", "-k", "Up", "-k", "Return")
        wait("the changed rule", lambda: stored_rules()[0] == {"host": "localhost", "container": 2})
        time.sleep(0.5)
        pixels("rules-changed")
        keys("-k", "Tab", "-k", "space")  # The row kept the keys. Its Remove.
        wait("the removed rule", lambda: stored_rules() == good[1:])
        time.sleep(0.5)
        pixels("rules-removed")
        keys("-k", "Escape")
        dialog(False)
        title("login user=Work")
        send(f"http://localhost:{port}/who?n=removed")
        asks_nothing_and_cancel("removed")
        send(f"http://b\u00fccher.localhost:{port}/who?n=kept")
        count += 1
        requested(count)
        title("who")
        print("PASS a rule can be changed and removed with the keyboard")
        space("Work")
        title("login user=Work")
        close_window(browser)

    ruled = [{"host": "127.0.0.1", "container": 2}, {"host": "localhost", "container": 99}]
    def archive(saved):
        saved["rules"] = ruled
        next(space for space in saved["spaces"] if space["container"] == 2)["archived"] = True
        for saved_tab in saved["tabs"]:
            saved_tab["used"] = saved_tab["used"] + 1000 * (saved_tab["container"] == 1)
    edit_session(archive)
    SPACES.remove("Work")
    with foxcult() as browser:
        titled(r".+ — Foxcult")
        time.sleep(2)
        space("Personal")
        titled(r".+ — Foxcult")
        visit("/login?user=Personal")
        title("login user=Personal")
        count = len(asked_for())
        send(f"http://localhost:{port}/who?n=gone")
        asks_nothing_and_cancel("unknown-space")
        print("PASS a rule whose Space is not known asks")

        send(f"{site}/who?n=archived")
        dialog()
        time.sleep(1)
        pixels("archived")
        assert len(asked_for()) == count, asked_for()
        keys("-k", "Escape")
        asks_nothing_and_cancel("archived-picker")
        title("login user=Personal")
        requested(count)
        assert stored_rules() == ruled, stored_rules()
        send(f"{site}/who?n=restored")
        dialog()
        time.sleep(1)
        keys("-k", "Tab", "-k", "Tab", "-k", "space")  # Open
        count += 1
        requested(count)
        assert asked_for()[-1] == ("restored", "user=Work"), asked_for()
        title("who user=Work")
        SPACES.insert(0, "Work")
        print("PASS a link to an archived Space waits until it is open again, or asks on Cancel")
        space("Personal")
        title("login user=Personal")
        close_window(browser)

    lose(2)
    with foxcult(f"{site}/who?n=missing") as browser:
        title("login user=Personal", 60)
        wait("missing Space", lambda: spaces()[0]["missing"])
        dialog()
        time.sleep(1)
        pixels("missing")
        assert len(asked_for()) == count, asked_for()
        keys("-k", "Escape")
        asks_nothing_and_cancel("missing-picker")
        title("login user=Personal")
        requested(count)
        send(f"{site}/who?n=repaired")
        dialog()
        time.sleep(1)
        keys("-k", "Tab", "-k", "Tab", "-k", "space")  # Repair
        count += 1
        requested(count)
        assert asked_for()[-1] == ("repaired", "user=Work"), asked_for()
        title("who user=Work")
        space("Personal")
        title("login user=Personal")
        close_window(browser)
    print("PASS a link to a missing Space waits for the repair, or asks on Cancel")


def granting():
    control = BUILD / "foxcultctl"
    def listening():
        return (session.runtime / "foxcult/agents").exists()
    def listed(name="foxcultctl", allow=None):
        """What `foxcultctl tabs` prints after these keys answer the question, or its exit code."""
        program = subprocess.Popen([control, "--name", name, "tabs"], env=session.env,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        if allow:
            dialog()
            time.sleep(1.3)
            pixels(f"grant-{name}")
            keys(*allow)
        out, _ = program.communicate(timeout=20)
        dialog(False)
        return [tab["title"] for tab in json.loads(out)["tabs"]] if program.returncode == 0 \
            else program.returncode
    def from_script(program):
        """The same inside a program that already has its answer."""
        program.stdin.write(f"'{control}' tabs 2>/dev/null; echo end $?\n")
        program.stdin.flush()
        lines = []
        while not (line := program.stdout.readline()).startswith("end "):
            assert line, "the script ended"
            lines.append(line)
        return [tab["title"] for tab in json.loads("".join(lines))["tabs"]] if line == "end 0\n" \
            else int(line.split()[1])
    def through_mcp(program):
        """The same from the MCP server, under the program's grant."""
        program.stdin.write("echo $FOXCULT_GRANT\n")
        program.stdin.flush()
        with subprocess.Popen([control, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              env={**session.env, "FOXCULT_GRANT": program.stdout.readline().strip()},
                              text=True) as server:
            server.stdin.write('{"jsonrpc": "2.0", "id": 1, "method": "tools/call", '
                               '"params": {"name": "list_tabs"}}\n')
            server.stdin.flush()
            result = json.loads(server.stdout.readline())["result"]
            server.stdin.close()
        return [tab["title"] for tab in json.loads(result["content"][0]["text"])["tabs"]]
    def shares(shown):
        """Whether the toolbar says that a program sees tabs."""
        wait(f"the sign {'shown' if shown else 'gone'}",
             lambda: shown == any(near(at(x, y), GREEN) for at in [pixels("sign")]
                                 for x in range(600, 680) for y in range(12, 28)), 10)

    with foxcult() as browser:
        first_tab()
        space("Personal")
        title("")
        visit("/note?secret")
        title("secret")
        space("Work")
        title("")
        visit("/note?first")
        title("first")
        new_tab()
        visit("/note?second")
        title("second")
        assert listed() == 4 and not listening()
        tool(12)  # Agent access.
        dialog()
        pixels("access-off")
        keys("-k", "space")
        wait("socket", listening)
        pixels("access-on")
        keys("-k", "Escape")
        dialog(False)
        print("PASS programs cannot ask before the user turns that on")

        shares(False)
        script = subprocess.Popen([control, "--name", "My script", "run", "sh"], env=session.env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True)
        dialog()
        # Keys that were meant for the page answer nothing.
        keys("-k", "Down", "-s", "100", "-k", "Return", "-s", "100", "-k", "Escape")
        time.sleep(1.3)
        dialog()
        pixels("grant-script")
        keys("-k", "Down", "-k", "Return")  # All tabs in Work.
        dialog(False)
        shares(True)
        assert from_script(script) == ["first", "second"]
        assert through_mcp(script) == ["first", "second"]
        space("Personal")
        title("secret")
        assert from_script(script) == ["first", "second"]
        print("PASS the user lets a program see one Space, and it sees no tab of another")

        assert listed("One tab", ["-k", "Return"]) == ["secret"]
        assert listed("Refused", ["-k", "Escape"]) == 3
        assert from_script(script) == ["first", "second"]
        print("PASS another program sees the one tab that it is granted, or nothing if refused")

        # It waits while something else is open, and does not take the keys from it.
        tool(12)
        dialog()
        waits = subprocess.Popen([control, "--name", "Waits", "tabs"], env=session.env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        pixels("access-shared")
        keys("-k", "Tab", "-k", "space")  # Revoke, after the switch.
        time.sleep(0.5)
        assert from_script(script) == 3
        keys("-k", "Escape")
        time.sleep(1.5)
        dialog()
        pixels("grant-waits")
        waits.kill()
        waits.wait()
        dialog(False)
        shares(False)
        script.communicate(timeout=10)
        print("PASS the user revokes a grant, and a question goes when its program does")

        # Typed text stays, and the field gets the keys back.
        keys("-M", "ctrl", "l", "-m", "ctrl", site + "/note?typed")
        assert listed("Typing", ["-k", "Escape"]) == 3
        keys("-k", "Return")
        title("typed")
        script = subprocess.Popen([control, "run", "sh"], env=session.env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        dialog()
        time.sleep(1.3)
        click(432, 404)  # Allow.
        dialog(False)
        assert from_script(script) == ["typed"]
        close_window(browser)
    assert from_script(script) == 4 and not listening()
    script.communicate(timeout=10)
    with foxcult() as browser:
        title("typed", 60)
        wait("socket", listening)
        shares(False)
        assert listed("Again", ["-k", "Return"]) == ["typed"]
        tool(12)
        dialog()
        keys("-k", "space")
        wait("no socket", lambda: not listening())
        keys("-k", "Escape")
        dialog(False)
        assert listed() == 4
        print("PASS the switch is saved and a grant is not, and turning it off ends everything")


def steering():
    control = BUILD / "foxcultctl"
    port = server.server_port
    # What a rule and an Essential give to the Personal Space.
    ruled, pinned = f"http://localhost:{port}/plain", f"http://sub.localhost:{port}/plain"

    def requests():
        return [path for path, _ in REQUESTS]

    class Script:
        """The command line, inside one `foxcultctl run`."""

        def __init__(self, name, *allow):
            self.run = subprocess.Popen([control, "--name", name, "run", "sh"], env=session.env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True)
            allowed(*allow)
            self.run.stdin.write("echo $FOXCULT_GRANT\n")
            self.run.stdin.flush()
            self.env = {**session.env, "FOXCULT_GRANT": self.run.stdout.readline().strip()}

        def send(self, what, *arguments, **more):
            if "document" in more:
                arguments = (*arguments, more["document"])
            return subprocess.Popen([control, what, *map(str, arguments)], env=self.env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

        def reply(self, program):
            """The reply, or the code and message of a refusal."""
            out, err = program.communicate(timeout=40)
            if program.returncode == 0:
                return json.loads(out)
            assert program.returncode == 3 and not out, (program.returncode, out, err)
            return err.strip().splitlines()[-1].removeprefix("foxcultctl: ")

        def __call__(self, what, *arguments, **more):
            return self.reply(self.send(what, *arguments, **more))

        def end(self):
            self.run.communicate(timeout=10)

    class Server:
        """The MCP server, with a grant of its own."""

        def __init__(self, name, *allow):
            self.run = subprocess.Popen([control, "--name", name, "mcp"], env=session.env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            program = self.tool("request_access")
            allowed(*allow)
            assert not json.loads(program.stdout.readline())["result"]["isError"]

        def tool(self, name, **arguments):
            self.run.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                             "params": {"name": name, "arguments": arguments}})
                                 + "\n")
            self.run.stdin.flush()
            return self.run

        def send(self, what, *arguments, **more):
            names = ("url",) if what == "open" else ("tab", "url")
            more.update(zip(names, arguments))
            return self.tool("list_tabs" if what == "tabs" else what + "_tab", **more)

        def reply(self, program):
            result = json.loads(program.stdout.readline())["result"]
            text = result["content"][0]["text"]
            return text if result["isError"] else json.loads(text)

        def __call__(self, what, *arguments, **more):
            return self.reply(self.send(what, *arguments, **more))

        def end(self):
            self.run.communicate(timeout=10)

    def allowed(*answer):
        dialog()
        time.sleep(1.3)
        pixels("grant")
        keys(*answer)
        dialog(False)

    def plain(reply, numbers):
        """A reply without what differs from one run to the next. A new tab's title may not have
        come yet."""
        if isinstance(reply, str):
            return reply
        if "tabs" in reply:
            return [(numbers.get(tab["tab"], "new"), tab["title"], tab["url"], tab["active"])
                    for tab in reply["tabs"]]
        return (numbers.get(reply["tab"], "new"), reply.get("url"), reply.get("active"))

    def steer(call):
        """The same for both ways. Returns what each step answered, and what the server saw."""
        replies, numbers, sessions = [], {}, set()
        start = len(REQUESTS)

        def say(what, *arguments, **more):
            reply = call(what, *arguments, **more)
            if not isinstance(reply, str):
                sessions.add(reply["session"])
            replies.append((what, plain(reply, numbers)))
            return reply

        def fetched(*paths):
            assert requests()[start:] == list(paths), (requests()[start:], paths)

        def code(reply, expected):
            assert isinstance(reply, str) and reply.startswith(expected + ": "), (reply, expected)

        def selected(number, name):
            click(*tab(number))
            title(name)

        seen = []

        def requested(*paths):
            seen.extend(paths)
            fetched(*seen)

        selected(0, "plain")
        first = call("tabs")
        assert [t["title"] for t in first["tabs"]] == ["plain", "plain", "type"], first
        one, two, field = (t["tab"] for t in first["tabs"])
        numbers.update({one: "one", two: "two", field: "field"})
        say("tabs")

        # The user goes on to another tab, and the program still means the one with its number.
        selected(2, "type")
        click(80, 67)  # Into its text box.
        old = first["tabs"][1]["document"]
        reply = say("go", two, f"{site}/plain?gone")
        assert reply["document"] != old and not reply["active"], reply
        requested("/plain?gone")
        title("type")

        # A tab opens behind the one that the user types in, and none of the typing is lost.
        typing = subprocess.Popen(["wtype", "-d", "400", "abcdefghij"], env=session.env)
        time.sleep(0.5)
        new = say("open", f"{site}/plain?open")
        assert typing.poll() is None, "the typing was over before the tab opened"
        assert new["tab"] not in numbers and not new["active"] and new["document"], new
        code(say("focus", one), "busy")
        code(say("close", field), "busy")
        code(say("reload", field), "busy")
        typing.wait(10)
        requested("/plain?open")
        title("typed abcdefghij")

        time.sleep(2.2)
        reply = say("focus", one)
        assert reply["active"] and reply["document"] == first["tabs"][0]["document"], reply
        title("plain")
        selected(2, "typed abcdefghij")

        # An address in the field, which keeps it.
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys("half")
        code(say("focus", one), "busy")
        pixels("busy")
        keys("-k", "Escape", "-s", "300", "-k", "Escape")
        keys("-M", "ctrl", "f", "-m", "ctrl")  # The find field.
        time.sleep(2.2)
        code(say("focus", one), "busy")
        keys("-k", "Escape")
        click(661, 20)  # ⇄, a dialog.
        dialog()
        code(say("focus", one), "busy")
        keys("-k", "Escape")
        dialog(False)

        code(say("go", two, f"{site}/plain?stale", document=old), "stale")
        for what in "back", "forward", "reload":
            code(say(what, two, document=old), "stale")
        time.sleep(1)
        requested()
        now = next(t for t in call("tabs")["tabs"] if t["tab"] == two)
        reply = say("reload", two, document=now["document"])
        assert reply["document"] != now["document"], reply
        requested("/plain?gone")
        reply = say("back", two, document=reply["document"])
        assert reply["url"] == f"{site}/plain?two", reply
        reply = say("forward", two)
        assert reply["url"] == f"{site}/plain?gone", reply
        reply = say("go", two, f"{site}/plain?two")
        requested("/plain?two", "/plain?gone", "/plain?two")  # Back, forward and go.

        # Loads after which the tab keeps its page.
        kept = reply["document"]
        reply = say("go", two, f"{site}/empty")
        assert (reply["url"], reply["document"]) == (f"{site}/plain?two", kept), reply
        reply = say("go", two, f"{site}/file")
        assert (reply["url"], reply["document"]) == (f"{site}/plain?two", kept), reply
        requested("/empty")
        dialog()
        keys("-k", "Escape")
        dialog(False)

        # A place in the same page, and nothing to go back to: no new document, and no request.
        reply = say("go", two, f"{site}/plain?two#there")
        assert (reply["url"], reply["document"]) == (f"{site}/plain?two#there", kept), reply
        reply = say("back", two)
        assert (reply["url"], reply["document"]) == (f"{site}/plain?two", kept), reply
        reply = say("back", new["tab"])
        assert reply["document"] == new["document"], reply
        empty = say("open", f"{site}/empty")
        assert empty["url"] == "about:blank", empty
        requested("/empty")
        say("close", empty["tab"])

        assert say("close", new["tab"])["tab"] == new["tab"]
        code(say("go", new["tab"], f"{site}/plain?closed"), "missing")
        code(say("close", new["tab"]), "missing")
        code(say("focus", 99), "missing")
        elsewhere = [say(what, *arguments, url) for url in (ruled, pinned)
                     for what, arguments in (("open", ()), ("go", (two,)))]
        assert set(elsewhere) == {"refused: Foxcult does not open this address in this Space."}, \
            elsewhere
        code(say("open", "file:///etc/passwd"), "invalid")
        code(say("go", two, "about:config"), "invalid")
        time.sleep(1)
        requested()

        # A page that asks before it is left keeps its question for the user.
        say("go", one, f"{site}/leave")
        requested("/leave")
        say("focus", one)
        title("leave")
        click(300, 300)
        title("clicked")
        for what, arguments in (("go", (f"{site}/plain?one",)), ("reload", ()), ("close", ())):
            code(say(what, one, *arguments), "asks")
            dialog()
            pixels(f"asks-{what}")
            code(say("close", two), "busy")
            code(say("reload", two), "busy")
            keys("-k", "Escape")  # Stay.
            dialog(False)
            title("clicked")
        requested()
        code(say("go", one, f"{site}/plain?one"), "asks")
        dialog()
        time.sleep(0.5)
        click(423, 321)  # Leave.
        title("plain")
        requested("/plain?one")

        # What the user types into a page's own dialog, such as a password, stays there.
        visit("/talk")
        title("talk")
        keys("p")
        paged()
        time.sleep(1.2)  # It takes no answer at first.
        keys("wo")
        time.sleep(2.2)
        code(say("focus", two), "busy")
        code(say("reload", one), "busy")
        keys("lf", "-k", "Return")
        title("talk prompt wolf")
        visit("/plain?one")
        title("plain")
        requested("/talk", "/plain?one")

        assert len(sessions) == 1, sessions
        say("tabs")
        return replies, seen, sessions.pop()

    def revoked(call):
        """A command that waits for a slow page ends with the grant."""
        number = call("tabs")["tabs"][1]["tab"]
        start = len(REQUESTS)
        waits = call.send("go", number, f"{site}/late?20")
        wait("the slow request", lambda: requests()[start:] == ["/late?20"])
        began = time.monotonic()
        click(661, 20)  # ⇄, which opens Agent access.
        dialog()
        keys("-k", "Tab", "-k", "space")
        reply = call.reply(waits)
        assert reply.startswith("ended: You revoked the grant."), reply
        assert time.monotonic() - began < 15
        keys("-k", "Escape")
        dialog(False)

    allow_work = ("-k", "Down", "-k", "Return")  # All tabs in Work.
    with foxcult() as browser:
        first_tab()
        space("Work")
        title("")
        visit("/plain?one")
        title("plain")
        new_tab()
        visit("/plain?two")
        title("plain")
        new_tab()
        visit("/typing")
        title("type")
        tool(12)  # Agent access.
        dialog()
        keys("-k", "space")
        keys("-k", "Escape")
        dialog(False)
        close_window(browser)
    saved = json.loads((profile / "session.json").read_text())
    work, personal = (found["container"] for found in saved["spaces"][:2])
    if saved["spaces"][0]["name"] != "Work":
        work, personal = personal, work
    saved["rules"] = [{"host": "localhost", "container": personal}]
    saved["essentials"] = [{"id": "pinned", "name": "Pinned", "url": pinned, "icon": "",
                            "container": personal}]
    ESSENTIALS.append("Pinned")
    (profile / "session.json").write_text(json.dumps(saved))

    with foxcult() as browser:
        title("type", 60)
        wait("socket", lambda: (session.runtime / "foxcult/agents").exists())
        for number, name in (0, "plain"), (1, "plain"), (2, "type"):
            click(*tab(number))
            title(name)

        def reset():
            click(*tab(2))
            keys("-M", "ctrl", "r", "-m", "ctrl")
            title("type")

        script = Script("Script", *allow_work)
        by_line = steer(script)
        reset()
        agent = Server("Agent", *allow_work)
        by_tool = steer(agent)
        for one, other in zip(by_line[0], by_tool[0]):
            assert one == other, (one, other)
        assert len(by_line[0]) == len(by_tool[0]) and by_line[1] == by_tool[1], (by_line, by_tool)
        assert by_line[2] != by_tool[2]
        print(f"PASS both ways get the same answers, and each caused {len(by_line[1])} requests")

        revoked(script)
        assert script("tabs").startswith("ended: ")
        revoked(agent)
        assert agent("tabs").startswith("ended: ")
        script.end()
        agent.end()
        print("PASS revoking while a page loads answers at once")
        click(*tab(0))
        title("plain")
        close_window(browser)

    def launched():
        """Wait for a launch that reopens a plain tab, and count the requests from then on. A
        restored tab has its title before its page is asked for."""
        title("plain", 60)
        wait("socket", lambda: (session.runtime / "foxcult/agents").exists())
        wait("the reopened page", lambda: len(requests()) > before)
        time.sleep(1)
        return len(REQUESTS)

    # The tabs that are restored have no page yet.
    before = len(REQUESTS)
    with foxcult() as browser:
        start = launched()
        script = Script("Later", *allow_work)
        listed = script("tabs")["tabs"]
        assert "document" in listed[0] and "document" not in listed[1], listed
        second = listed[1]["tab"]
        assert script("reload", second) == \
            "refused: This tab has not loaded since Foxcult started. Focus it first."
        time.sleep(1)
        assert requests()[start:] == [], requests()[start:]
        reply = script("focus", second)
        assert reply["active"] and reply["document"], reply
        title("plain")
        assert len(requests()[start:]) == 1, requests()[start:]
        assert script("reload", second)["document"] != reply["document"]
        assert len(requests()[start:]) == 2
        script.end()
        print("PASS a tab that was not loaded since the launch loads when it is focused")
        close_window(browser)

    lose(work)
    before = len(REQUESTS)
    with foxcult() as browser:
        start = launched()
        script = Script("Lost", "-k", "Return")  # Only the current tab.
        number = script("tabs")["tabs"][0]["tab"]
        missing = "refused: This Space's container is missing."
        for reply in (script("go", number, f"{site}/plain?lost"), script("reload", number),
                      script("back", number), script("focus", number), script("close", number)):
            assert reply == missing, reply
        assert script("open", f"{site}/plain?lost").startswith("refused: A grant for one tab")
        time.sleep(1)
        assert requests()[start:] == [], requests()[start:]
        script.end()
        print("PASS a Space whose container is missing is left as it is")
        close_window(browser)


def palette(shown=True, row=103):
    """Wait for the palette with its first row chosen, or the one at another height."""
    wait(f"palette {'shown' if shown else 'gone'}",
         lambda: near(pixels("palette")(400, row), CHOSEN) == shown, 10)


def commanding():
    def ctrl(key, *more):
        """Press a key with Ctrl and more modifiers."""
        held = ("ctrl", *more)
        keys(*(word for name in held for word in ("-M", name)), "-k", key,
             *(word for name in held for word in ("-m", name)))
    def commands():
        ctrl("p", "shift")
        palette()
    def run(text):
        commands()
        keys(text, "-k", "Return")
        palette(False)
    def shortcuts_file():
        path = profile / "session.json"
        return json.loads(path.read_text()).get("shortcuts") if path.exists() else None

    with foxcult() as browser:
        first_tab()
        space("Personal")
        title("")
        visit("/note?other")
        title("other")
        space("Work")
        title("")
        visit("/note?mail")
        title("mail")
        keys("-k", "F9")  # No sidebar to click a Space in.
        wait("no sidebar", lambda: near(pixels("no-sidebar")(700, 300), (0x57, 0x41, 0x77)), 10)
        run("go per")
        title("other")
        run("WÓ go")  # Any order and case, and without accents.
        title("mail")
        commands()
        keys("nothing like this", "-k", "Return")
        pixels("nothing-found")
        keys("-k", "Escape", "k")  # The page has the keys again.
        title("mail k")
        print("PASS the palette finds a Space by parts of its name and goes there, also without tabs")

        # A half-typed address, with its last three letters selected from the end.
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys(f"{site}/note?abcdef")
        keys("-M", "shift", "-k", "Left", "-k", "Left", "-k", "Left", "-m", "shift")
        commands()
        keys("-k", "Escape")
        palette(False)
        pixels("draft")
        keys("X", "-k", "Return")
        title("abcX")
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys(f"{site}/note?outside")
        keys("-k", "Left", "-k", "Left", "-k", "Left", "-k", "Left")
        commands()
        click(50, 300)  # Outside.
        palette(False)
        keys("Y", "-k", "Return")
        title("outYside")
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys("oth", "-k", "Down")  # The tab in Personal.
        commands()
        keys("-k", "Escape", "-k", "Return")
        title("other")
        print("PASS cancelling gives the address field its draft, cursor, selection and suggestion back")

        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys("half")
        run("go wo")  # Another selection, which leaves the draft behind.
        title("outYside")
        ctrl("f")
        keys("ab")
        commands()
        keys("-k", "Escape", "c")
        pixels("find-field")
        keys("-k", "Escape")  # Closes the find bar, as the field has the keys.
        wait("no find bar", lambda: not near(pixels("no-find")(390, 500), START), 10)
        print("PASS cancelling gives the find field the keys back")

        keys("-k", "F9")
        rows(1)
        commands()
        keys("new tab")
        keys("-P", "Return", "-s", "1500", "-p", "Return")  # Longer than the desktop's repeat.
        title("")
        rows(2)
        commands()
        session.pointer.click(400, 103)  # New tab, twice.
        session.pointer.click(400, 103)
        rows(3)
        time.sleep(0.5)
        rows(3)
        print("PASS a command runs once, also when Enter is held or it is clicked twice")

        close_tab()
        rows(2)
        close_tab()
        title("outYside")
        commands()
        keys("forward", "-k", "Return")
        click(400, 103)
        palette()
        pixels("disabled")
        keys("-k", "Escape")
        title("outYside")
        new_tab()
        visit("/note?again")
        title("again")
        close_tab()
        title("outYside")
        commands()
        keys("reopen", "-k", "Down", "-k", "Down", "-k", "Return")  # Goes round the two found.
        palette(False)
        title("again")
        rows(2)
        close_tab()
        rows(1)
        print("PASS a command that cannot be done says why and does nothing")

        tool(13)  # Commands
        palette()
        keys("-k", "Escape", "k")
        title("outYside k")
        run("keyboard")
        click(395, 77)  # The key of New tab.
        ctrl("k", "shift")
        wait("saved shortcut", lambda: shortcuts_file() == {"newTab": ["Ctrl+Shift+K"]}, 10)
        for _ in range(4):  # Drags the list to its end, where Commands is.
            session.pointer.move(250, 390)
            session.pointer.event(2, "II", 0x110, 1)
            for y in 300, 180, 60:
                session.pointer.move(250, y)
            session.pointer.event(2, "II", 0x110, 0)
            time.sleep(0.3)
        time.sleep(1)  # A click while it still moves only stops it.
        pixels("shortcuts-end")
        click(468, 393)  # The key of Commands, the last one.
        ctrl("o", "shift")
        wait("saved shortcuts", lambda: shortcuts_file() == {
            "newTab": ["Ctrl+Shift+K"], "commands": ["Ctrl+Shift+O"]}, 10)
        keys("-k", "Escape")
        title("outYside k")
        ctrl("o", "shift")
        palette()
        pixels("changed-key")  # New tab shows its new key.
        keys("-k", "Escape")
        ctrl("k", "shift")
        title("")
        rows(2)
        print("PASS a changed key shows in the palette and works, also the palette's own")
        close_tab()
        rows(1)

        space("Personal")
        title("other")
        edit_space("Personal")
        click(442, 294)  # Archive
        SPACES.remove("Personal")
        title("outYside k")
        ctrl("o", "shift")  # Commands' key now.
        palette()
        keys("go pers", "-k", "Return")
        palette()
        pixels("archived")
        keys("-k", "Escape")
        title("outYside k")
        print("PASS an archived Space is listed with its reason")
        close_window(browser)


def seeking():
    second, third = 147, 191  # Rows of tabs, as the first is at 103.
    def find(text):
        keys("-M", "ctrl", "-M", "shift", "f", "-m", "shift", "-m", "ctrl")
        palette()
        keys(text)
    def here(name):
        """Which of the pages with the same title is in front."""
        keys("w")
        title(name)
        keys("r")
        title("same")
    def closes(name, row):
        def look():
            at = pixels(f"closes-{name}")
            return [at(x, y) for x in range(130, 660, 2) for y in range(row, row + 34, 2)]
        before = look()
        ASKS.add(name)
        wait(f"{name} closed", lambda: look() != before, 10)

    with foxcult() as browser:
        first_tab()
        space("Personal")
        title("")
        visit("/note?mail")
        title("mail")
        space("Work")
        title("")
        visit("/same?one")
        title("same")
        rows(1)
        for name, count in ("two", 2), ("three", 3):
            click(300, 300)
            rows(count)
            here(name)
        keys("-k", "F9")
        wait("no sidebar", lambda: near(pixels("no-sidebar")(700, 300), (0x57, 0x41, 0x77)), 10)

        find("same?tw")
        keys("-k", "Return")
        palette(False)
        here("two")
        find("ail")
        keys("-k", "Return")  # In Personal.
        title("mail")
        find("SAME")
        keys("-k", "Down")
        palette(row=second)
        pixels("same-titles")
        keys("-k", "Down")
        palette(row=third)
        keys("-k", "Return")
        palette(False, row=third)
        here("three")
        print("PASS a tab is found by its title or a part of its address, also in another Space")

        find("mail")
        keys("-k", "Escape")
        palette(False)
        here("three")
        keys("-M", "ctrl", "l", "-m", "ctrl")
        keys(f"{site}/note?half")
        find("mail")
        keys("-k", "Escape")
        palette(False)
        keys("way", "-k", "Return")
        title("halfway")
        keys("-M", "alt", "-k", "Left", "-m", "alt")
        title("same")
        keys("-M", "ctrl", "-M", "shift", "p", "-m", "shift", "-m", "ctrl")
        palette()
        keys("find a tab", "-k", "Return")
        time.sleep(0.5)
        palette()
        keys("mail", "-k", "Return")
        title("mail")
        print("PASS canceling stays in the Space and keeps a draft, and the command finds tabs too")

        find("same")
        keys("-k", "Down", "-k", "Down")
        palette(row=third)
        closes("two", second)
        keys("-k", "Return")
        palette(False, row=third)
        here("three")
        find("mail")
        keys("-k", "Return")
        title("mail")
        find("same")
        keys("-k", "Down")
        palette(row=second)
        closes("three", second)
        keys("-k", "Return")
        time.sleep(0.5)
        palette(row=second)
        pixels("closed")
        keys("-k", "Escape", "k")
        title("mail k")
        print("PASS a tab that closes meanwhile stays in the list, and Enter goes to no other")

        find("mail")
        keys("-k", "Return")
        time.sleep(0.5)
        palette()
        pixels("already-there")
        keys("-k", "Escape")
        keys("-k", "F9")
        rows(1)
        space("Work")
        title("same")
        rows(1)
        print("PASS finding tabs opened none")

        space("Personal")
        title("mail k")
        edit_space("Personal")
        click(442, 294)  # Archive
        SPACES.remove("Personal")
        title("same")
        find("mail")
        keys("-k", "Return")
        time.sleep(0.5)
        palette()
        pixels("archived")
        keys("-k", "Escape")
        here("one")
        print("PASS a tab of an archived Space is listed, and Enter leaves it alone")
        close_window(browser)


# Its query says which account may ask for it, or "each" for whoever opens it. Its title is that
# query, the login that the page has, and the keys that reach it.
PAGES["/account"] = ("<script>document.title = `${location.search.slice(1)} ${document.cookie}`;"
                     "onkeydown = event => document.title += ` ${event.key}`</script>")


def login_asked(step, *expected):
    """Since the step before, the server saw exactly these requests: each address as often as it is
    here, with the login that its query names or that is given beside it, and nothing else."""
    wanted = Counter(each if isinstance(each, tuple)
                     else (each, "user=" + each.split("?")[1].split("-")[0]) for each in expected)
    end = time.monotonic() + 60
    while wanted - Counter(REQUESTS) and time.monotonic() < end:
        time.sleep(0.1)
    time.sleep(0.7)  # For a request that should not come.
    assert Counter(REQUESTS) == wanted, f"{step}: the server saw {REQUESTS}, not {sorted(wanted.elements())}"
    # Gecko asks for /favicon.ico by itself, when and as often as it likes, so icons are recorded
    # apart and not counted. Each must still go with one of the two logins. Before the first of
    # them there is none.
    assert step == "two logins" or all(cookie in ("user=Work", "user=Personal")
                                       for _, cookie in FETCHED), f"{step}: {FETCHED}"
    REQUESTS.clear()
    FETCHED.clear()


def account(name):
    return f"/account?{name}"


def shows(name, login=None, typed=""):
    title(f"{name} user={login or name.split('-')[0]}{typed}", 60)


def command(name):
    shortcut("p", True)
    palette()
    keys(name, "-k", "Return")
    palette(False)


def essential_named(name):
    """Open an Essential by its name in the address field."""
    shortcut("l")
    keys(name, "-k", "Down", "-k", "Return")


def toggle_sidebar():
    keys("-k", "F9")
    time.sleep(0.5)


def long_dialog(shown=True):
    # Like dialog(), but to the right of the longest address here.
    wait("dialog" if shown else "closed dialog",
         lambda: shown == (pixels("dialog")(600, 20) != FIELD), 10)


def saved_tabs():
    return sorted((tab["container"], tab["history"][tab["index"]]["url"].removeprefix(site))
                  for tab in json.loads((profile / "session.json").read_text())["tabs"]
                  if tab["history"][tab["index"]]["url"] != "about:blank")


PERSONAL, WORK = ("/login?user=Personal", "user=Personal"), ("/login?user=Work", "user=Work")
SHARED, FIXED = account("each-shared"), account("Work-fixed")


def log_in_twice():
    """Log Personal and Work in, then make the Essential Zebra, which opens in the current Space,
    and Otter, which always opens in Work. The sidebar stays hidden, and Personal is in front."""
    def add_essential(name, path, *space):
        """From a tab of its own, which closes again."""
        new_tab()
        visit(account(f"Personal-{name}"))
        shows(f"Personal-{name}")
        toggle_sidebar()
        tab_menu(1, 5)
        long_dialog()
        keys(name, "-k", "Tab", "-M", "ctrl", "a", "-m", "ctrl", site + path, *space, "-k", "Return")
        long_dialog(False)
        ESSENTIALS.append(name)
        close_tab()
        toggle_sidebar()
        title("login user=Personal")

    first_tab()
    toggle_sidebar()
    for name in "Personal", "Work":
        command(f"go {name}")
        title("")
        visit(f"/login?user={name}")
        title(f"login user={name}")
    # The one request of each account that has no login yet.
    login_asked("two logins", (PERSONAL[0], None), (WORK[0], None))
    command("go Personal")
    title("login user=Personal")
    add_essential("Zebra", SHARED)
    add_essential("Otter", FIXED, "-k", "Tab", "-k", "Down", "-M", "shift", "-k", "Tab", "-m", "shift")
    login_asked("make Essentials", account("Personal-Zebra"), account("Personal-Otter"))


def accounts():
    """Follow the logins of two Spaces through their Essentials, tab search, a layout and a restart."""
    def space_menu(item):
        """Right-click the Work Space and choose Save layout (0) or Restore (1)."""
        click(700, below(88), right=True)
        time.sleep(0.5)
        click(700, below(88) + 19 + 28 * item)
    left, right = account("Work-left"), account("Work-right")

    with foxcult() as browser:
        log_in_twice()
        new_tab()
        essential_named("zebra")
        shows("each-shared", "Personal")
        login_asked("shared Essential in Personal", (SHARED, "user=Personal"))
        command("go Work")
        title("login user=Work")
        new_tab()
        essential_named("zebra")
        shows("each-shared", "Work")
        login_asked("shared Essential in Work", (SHARED, "user=Work"))
        command("go Personal")
        shows("each-shared", "Personal")
        new_tab()
        essential_named("otter")
        shows("Work-fixed")
        login_asked("Work's Essential from Personal", FIXED)
        print("PASS two logins, and each Essential asks with the login of the Space it opens in")

        command("go Personal")
        shows("each-shared", "Personal")
        shortcut("f", True)
        palette()
        keys("Work-fixed", "-k", "Return")
        palette(False)
        shows("Work-fixed")
        shortcut("r")
        login_asked("find a tab in the other Space and reload", FIXED)
        toggle_sidebar()
        rows(3)
        toggle_sidebar()
        print("PASS a tab found from the other Space reloads with its own login, and no tab is added")

        for path in left, right:
            new_tab()
            visit(path)
            shows(path.split("?")[1])
        login_asked("two pages for the split", left, right)
        shortcut("Tab", True)
        shows("Work-left")
        toggle_sidebar()
        tab_menu(4, 4)  # Show beside current tab, which goes to it.
        shows("Work-right")
        keys("-k", "F6")
        shows("Work-left")
        space_menu(0)
        long_dialog()
        keys("Pair", "-k", "Return")
        long_dialog(False)
        close_tab()
        shows("Work-right")
        close_tab()
        rows(3)
        login_asked("save the layout and close the split")
        space_menu(1)
        shows("Work-left")
        login_asked("restore the layout", left, right)
        keys("k")
        shows("Work-left", typed=" k")
        keys("-k", "F6", "j")
        shows("Work-right", typed=" j")
        keys("-k", "F6")
        shows("Work-left", typed=" k")
        toggle_sidebar()
        login_asked("keys in the split")
        print("PASS a restored split asks with its Space's login, and keys go to the half in front")
        close_window(browser)
    before = saved_tabs()
    assert before == sorted([(1, PERSONAL[0]), (1, SHARED), (2, WORK[0]), (2, SHARED), (2, FIXED),
                             (2, left), (2, right)]), before

    with foxcult() as browser:
        shows("Work-left")
        login_asked("restart: the split in front", left, right)
        shortcut("Tab")
        shows("Work-right")
        for name in "login", "each-shared", "Work-fixed":
            shortcut("Tab")
            title(f"{name} user=Work", 60)
        login_asked("restart: the other Work tabs", (WORK[0], "user=Work"), (SHARED, "user=Work"), FIXED)
        command("go Personal")
        shows("each-shared", "Personal")
        shortcut("Tab")
        title("login user=Personal", 60)
        login_asked("restart: the Personal tabs", (SHARED, "user=Personal"), PERSONAL)
        command("go Work")
        shows("Work-fixed")
        close_window(browser)
    assert saved_tabs() == before, saved_tabs()
    print("PASS a restart reopens the same tabs, each with its own login")


def identities():
    """Follow them through links given at launch, and through a Space that loses its container."""
    with foxcult() as browser:
        log_in_twice()
        new_tab()
        essential_named("otter")
        shows("Work-fixed")
        login_asked("Work's Essential from Personal", FIXED)
        close_window(browser)

    with foxcult(site + account("Personal-cold")) as browser:
        shows("Work-fixed")
        wait("picker", answers, 60)
        time.sleep(1)
        login_asked("cold launch, before the answer", FIXED)
        answer_picker("-k", "Down", "-k", "Return")  # Personal.
        shows("Personal-cold")
        login_asked("cold launch, answered", account("Personal-cold"))
        close_window(browser)
    FETCHED.clear()
    with foxcult(site + account("Work-cancelled")) as browser:
        shows("Personal-cold")
        wait("picker", answers, 60)
        login_asked("cold launch to cancel", account("Personal-cold"))
        FETCHED.clear()
        answer_picker("-k", "Escape")
        time.sleep(1.5)
        login_asked("cold launch, cancelled")
        assert not FETCHED, f"cold launch, cancelled: {FETCHED}"
        send(site + account("Work-rule"))
        answer_picker("-k", "Up", "-k", "Tab", "-k", "space")  # Work, and always.
        time.sleep(0.3)
        keys("-k", "Return")
        shows("Work-rule")
        login_asked("make a rule", account("Work-rule"))
        command("go Personal")
        shows("Personal-cold")
        close_window(browser)
    with foxcult(site + account("Work-ruled")) as browser:
        shows("Work-ruled", "Work")
        login_asked("cold launch with a rule", account("Personal-cold"), account("Work-ruled"))
        close_window(browser)
    print("PASS a link at launch asks no site before its Space is chosen, none when cancelled, and "
          "follows a rule at once")

    lose(2)
    before = saved_tabs()
    with foxcult(site + account("Work-stale")) as browser:
        # The front tab is of the missing Space. Gecko still has that container's cookies, so its
        # tabs load with their own login.
        shows("Work-ruled")
        wait("missing Space", lambda: spaces()[0]["missing"])
        long_dialog()  # Repair this Space?
        time.sleep(1)
        login_asked("missing: the front tab and the ruled link", account("Work-ruled"))
        keys("-k", "Escape")
        answer_picker("-k", "Escape")
        time.sleep(1.5)
        login_asked("missing: the link cancelled")
        shortcut("Tab")
        title("login user=Work", 60)
        login_asked("missing: another tab of the Space", (WORK[0], "user=Work"))
        essential_named("zebra")
        long_dialog()
        time.sleep(1.5)
        keys("-k", "Escape")
        long_dialog(False)
        login_asked("missing: the shared Essential")
        command("go Personal")
        shows("Personal-cold")
        login_asked("missing: go to Personal", account("Personal-cold"))
        essential_named("otter")
        long_dialog()
        time.sleep(1.5)
        keys("-k", "Escape")
        long_dialog(False)
        shows("Personal-cold")
        login_asked("missing: Work's Essential")
        print("PASS with a container missing, its tabs keep their own login, and neither its "
              "Essential nor its rule opens anything")

        send(site + account("Work-repaired"))
        long_dialog()
        time.sleep(1)
        keys("-k", "Tab", "-k", "Tab", "-k", "space")  # Repair
        shows("Work-repaired")
        assert not spaces()[0]["missing"], spaces()
        login_asked("repair", account("Work-repaired"))
        command("go Personal")
        shows("Personal-cold")
        essential_named("otter")
        shows("Work-fixed")
        login_asked("repaired: Work's Essential", FIXED)
        new_tab()
        visit(account("Work-new"))
        shows("Work-new")
        login_asked("repaired: a new tab", account("Work-new"))
        close_window(browser)
    assert Counter(saved_tabs()) == Counter(before) + Counter(
        [(2, account("Work-repaired")), (2, account("Work-new"))]), saved_tabs()
    print("PASS Repair brings the Space's own login back")


def paged(shown=True):
    """Whether the selected tab's page, without a split, shows a dialog over it."""
    def check():
        # The left edge of the dialog's border. Behind a blank tab, nothing else gives it away.
        return near(pixels("paged")(90, 280), LINE) == shown
    wait(f"a page's dialog {'shown' if shown else 'gone'}", check, 15)


def dialogs():
    def ask(key):
        keys(key)
        paged()
        time.sleep(1.2)  # A dialog takes no answer at first.
    def answer_key(*pressed):
        time.sleep(1.2)
        keys(*pressed)
    def press(x, y):
        time.sleep(1.2)
        click(x, y)
    def sent(count):
        wait(f"{count} forms", lambda: len(FORMS) == count, 10)
    def beside(shown):
        """Whether the right half of a split view, and only it, shows a dialog."""
        def check():
            at = pixels("beside")
            return near(at(316, 280), START) == shown and not near(at(16, 280), START)
        wait(f"a dialog {'on' if shown else 'gone from'} the right half", check, 15)

    for folder in (profile.parent, profile, profile / ".mozilla"):
        folder.mkdir(mode=0o700)
    # Gecko offers to stop a page from the second of its dialogs on if they follow quickly. Make
    # that not depend on how fast this test is.
    (profile / ".mozilla/user.js").write_text('user_pref("dom.successive_dialog_time_limit", 600);\n')
    # Where the answers are. A page's first dialog has no box to stop more of them.
    OK, CANCEL, BOX = (459, 335), (371, 335), (113, 300)
    SIGN_IN, NO_LOGIN, NO_LOGIN_BOXED, LOGIN_BOX = (459, 374), (371, 374), (371, 390), (113, 357)
    RESEND = (459, 321)
    with foxcult() as browser:
        first_tab()
        visit("/talk")
        title("talk")
        keys("a")
        paged()
        keys("-k", "Return")  # Too soon: this key was meant for the page.
        time.sleep(0.3)
        paged()
        title("talk")
        answer_key("-k", "Return")
        title("talk alerted")
        paged(False)
        ask("c")
        keys("-k", "Escape")
        title("talk confirm false")
        ask("c")
        click(*OK)
        title("talk confirm true")
        ask("c")
        click(*CANCEL)
        title("talk confirm false")
        ask("p")
        keys("wolf", "-k", "Return")  # The default is selected.
        title("talk prompt wolf")
        ask("p")
        keys("-k", "Return")
        title("talk prompt fox")
        ask("p")
        keys("-k", "Escape")
        title("talk prompt null")
        print("PASS alert, confirm and prompt are answered by keyboard and by mouse")

        ask("s")
        keys("-k", "Return")
        time.sleep(1.2)
        paged()  # The next one.
        click(*BOX)
        click(*OK)
        title("talk stopped")
        paged(False)
        keys("c")
        title("talk confirm false")
        print("PASS a page that asks again and again can be stopped")

        close_tab()  # The page stays stopped in its tab, as in Firefox.
        title("")
        visit("/talk?one")
        title("one")
        new_tab()
        visit("/talk?two")
        title("two")
        ASKS.add("one")
        time.sleep(1.5)
        paged(False)
        title("two")
        keys("k")
        title("two typed")
        click(*tab(0))
        paged()
        press(459, 317)
        title("one confirm true")
        print("PASS a tab behind waits with its question, and the tab in front keeps the keys")

        tab_menu(1, 4)  # Show beside current tab
        titled("two typed — Foxcult")
        click(150, 100)
        titled("one confirm true — Foxcult")
        ASKS.add("two")
        beside(True)
        pixels("split-dialog")
        keys("k")  # To the left half, which is in use.
        title("one typed")
        press(550, 317)
        title("two confirm true")
        beside(False)
        print("PASS the other half of a split view asks on its own side and gets its answer")
        tab_menu(1, 4)  # End split view
        close_tab()

        visit("/talk?full")
        title("full")
        keys("f")
        wait("the whole screen", lambda: near(pixels("talk-filled")(900, 600), (0x57, 0x41, 0x77)), 10)
        ASKS.add("full")
        paged()  # In the window again, so the dialog is where it would be there.
        press(*OK)
        title("full confirm true")
        print("PASS a page that fills the screen leaves it for a dialog")

        visit("/talker")
        title("talker")
        ASKS.add("frame")
        paged()
        pixels("frame-dialog")  # It names the frame's own site.
        visit("/plain")
        title("plain")
        paged(False)
        visit("/talk")
        title("talk")
        ask("a")
        keys("-k", "F5")
        paged(False)
        title("talk")
        ask("a")
        kill_pages(browser)
        paged(False)
        click(300, 296)  # Reload, on the notice that the page stopped working.
        # The window has kept the title, and a key pressed before the new page is there is lost.
        wait("page again", lambda: near(pixels("revived")(300, 100), (0x57, 0x41, 0x77)), 10)
        ask("a")
        close_tab()
        title("")
        paged(False)
        label = "a" * 60
        go(site.replace("127.0.0.1", f"accounts.bank.example.{label}.{label}.evil.localhost") + "/talk")
        title("talk")
        ask("a")
        pixels("long-site")  # The end that says whose site it is stays.
        keys("-k", "Return")
        title("talk alerted")
        print("PASS leaving, reloading, closing and a stopped page each end the dialog")

        visit("/plain")
        title("plain")
        visit("/locked")
        paged()
        # The page before is hidden, and the address is that of the new one.
        at = pixels("login")
        assert near(at(20, 500), START)
        # As tall as it is only with the line that says that others may read the password.
        assert near(at(90, 168), LINE)
        keys("-M", "ctrl", "lc", "-m", "ctrl")
        wait("the new address", lambda: subprocess.run(
            ["wl-paste", "-n"], env=session.env, timeout=10, capture_output=True, text=True
            ).stdout == f"{site}/locked", 5)
        keys("-k", "Escape")  # The dialog has the keys again.
        answer_key("-k", "Escape")
        title("denied")
        keys("-k", "F5")
        paged()
        time.sleep(1.2)
        keys("fox", "-k", "Tab", PASSWORD, "-k", "Return")
        title("signed in")
        print("PASS a login asks for the name and password, and Cancel shows the site's own page")

        space("Work")
        title("")
        visit("/locked?work")
        paged()  # The other Space's login is not used here.
        time.sleep(1.2)
        keys("fox", "-k", "Tab", PASSWORD)
        click(*SIGN_IN)
        title("signed in")
        assert [right for path, right in LOCKED if path == "/locked?work"] == [False, True], LOCKED
        space("Personal")
        title("")
        visit("/locked?personal")
        for _ in range(2):
            paged()
            press(*NO_LOGIN)
            title("denied")
            keys("-k", "F5")
        paged()
        press(*LOGIN_BOX)
        click(*NO_LOGIN_BOXED)
        title("denied")
        asked_before = len(LOCKED)
        keys("-k", "F5")
        wait("the reload", lambda: len(LOCKED) > asked_before, 10)
        time.sleep(1.5)
        paged(False)
        title("denied")
        print("PASS two Spaces do not share a login, and a site can be stopped from asking")

        new_tab()  # The other one no longer asks.
        visit("/several")
        paged()
        wait("three requests", lambda: sum(path.startswith("/locked?several") for path, _ in LOCKED) == 3,
             10)
        press(*NO_LOGIN)
        paged(False)  # One dialog for all of them.

        visit("/pictures")
        title("no picture")
        paged(False)
        assert ("/locked?picture", False) in LOCKED, LOCKED
        print("PASS another site's picture cannot ask for a login")

        visit("/form")
        title("form")
        click(300, 300)
        title("result")
        sent(1)
        keys("-k", "F5")
        paged()
        answer_key("-k", "Escape")
        paged(False)
        sent(1)
        keys("-k", "F5")
        paged()
        press(*RESEND)
        sent(2)
        assert FORMS[0] == FORMS[1], FORMS
        print("PASS reloading a form's result asks before it sends the form again")

        visit("/talk")
        title("talk")
        ask("a")
        close_window(browser)
    kept = [path for path in data.rglob("*")
            if path.is_file() and PASSWORD.encode() in path.read_bytes()]
    assert not kept, kept
    print("PASS Foxcult closes with a dialog open, and keeps no password")


PARTS = [sessions, arranging, closing, ordering, grouping, linking, sending, interrupting, showing,
         essentials, assigning, pages, suggesting, finding, addons, updates, saving, starting,
         splitting, halves, filling, menus, clicking, installing, theming, signing, warning, choosing,
         rebinding, explaining, layouts, hovering, ruling, granting, commanding,
         seeking, accounts, identities, steering, dialogs]
if not PART:
    runs = [subprocess.Popen([sys.executable, __file__, BUILD, SHOTS / part.__name__ if SHOTS else "",
                              part.__name__], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            for part in PARTS]
    for part, run in zip(PARTS, runs):
        print(f"--- {part.__name__}\n{run.communicate()[0].decode()}", end="", flush=True)
    raise SystemExit(any(run.returncode for run in runs))

if SHOTS:
    SHOTS.mkdir(parents=True, exist_ok=True)
server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
site = f"http://127.0.0.1:{server.server_port}"

with tempfile.TemporaryDirectory(prefix="foxcult-data-") as scratch:
    data = Path(scratch)
    firefox = data / "home/.mozilla/firefox/test.default"
    firefox.mkdir(parents=True)
    (firefox / "prefs.js").write_text('user_pref("test", 1);\n')
    (firefox.parent / "profiles.ini").write_text("[Profile0]\nPath=test.default\n")
    opened = data / "opened"
    handler = data / "handler"
    handler.write_text(f'#!/bin/sh\necho "$1" >> "{opened}"\n')
    handler.chmod(0o755)
    programs = data / "share/applications"
    programs.mkdir(parents=True)
    (programs / "foxcult-test.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName=Test\nExec={handler} %u\n"
        "MimeType=x-scheme-handler/foxcult-test;inode/directory;\n")
    (programs / "mimeapps.list").write_text(
        "[Default Applications]\nx-scheme-handler/foxcult-test=foxcult-test.desktop\n"
        "inode/directory=foxcult-test.desktop\n")
    untouched = tree(data / "home/.mozilla")
    profile = data / "share/foxcult/profile"
    (data / "tmp").mkdir()
    theme = data / "home/.local/state/omarchy/current/theme/colors.toml"
    theme.parent.mkdir(parents=True)
    theme.write_text(colors(*DARK))

    def foxcult(*arguments, environment={}, **options):
        # Ask for what the launcher must refuse.
        return session.session(*arguments, command=[BUILD / "foxcult"], app_id="foxcult",
                               shots=SHOTS, environment={
                                   "HOME": str(data / "home"), "XDG_DATA_HOME": str(data / "share"),
                                   "MOZ_DISABLE_CONTENT_SANDBOX": "1",
                                   "TMPDIR": str(data / "tmp"), **environment}, **options)

    next(part for part in PARTS if part.__name__ == PART)()
    assert tree(data / "home/.mozilla") == untouched
    print("PASS the Firefox profile in the same home is untouched")
