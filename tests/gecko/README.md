# Gecko in a Qt 6 window

This is the feasibility test for [#85](https://github.com/subculture-collective/foxcult/issues/85).
It does not use Firefox desktop. [Foxcult](../../README.md) links the engine built here.
`check.sh` compiles the parts that join Qt 6 to Gecko. `window/` builds the
whole engine and drives a page in a Qt Quick window.

## Run on x86-64 Arch Linux

Use a path without spaces and allow at least 10 GiB of free space for the
component check, or 15 GiB for the whole engine. Use a fresh destination for each set of upstream sources.
The preparation script checks the Mozilla archive's SHA-512 digest, fetches
two pinned Git revisions and applies patches inside the new directory.

The Linux workstation used Qt 6.12.1, Clang and LLD 23.1.5, Rust 1.100.1, Python 3.14,
NASM 3.02 and cbindgen 0.29.4. Besides the normal Foxcult build tools,
provide Git, tar, xz, pkg-config, Qt Positioning, GLib, dconf, libproxy, NSPR,
NSS and the WASI libraries. On Arch the WASI packages are
`wasi-compiler-rt`, `wasi-libc`, `wasi-libc++` and `wasi-libc++abi`.
Clang needs matching WASI runtime files in its resource directory.
The probe assumes libclang is in `/usr/lib`. Set `WASI_SYSROOT` if the
sysroot is outside `/usr/share/wasi-sysroot`.

From the Foxcult checkout, run

```sh
mkdir -p build
release=https://archive.mozilla.org/pub/firefox/releases/153.6.0esr
archive=firefox-153.6.0esr.source.tar.xz
curl -fL "$release/source/$archive" -o "build/$archive"
tests/gecko/prepare.sh build/gecko "build/$archive"
tests/gecko/check.sh build/gecko
```

Repeat just the last command to reuse the build. It defaults to two jobs.
The component check builds the EmbedLite implementation, startup glue,
Qt widgets, EGL code and Linux sandbox library. It compiles QtMozEmbed's
runtime, message pump, surface and session adapters against the exported
Gecko headers. It also links a small executable against the startup libraries
and checks that it rejects a missing engine directory. The upstream surface
unit tests use stub headers and cover a different part of the problem.

## What changes upstream

- Start with [Mozilla ESR 153.6.0](https://archive.mozilla.org/pub/firefox/releases/153.6.0esr/SHA512SUMS).
  Use [EmbedLite](https://github.com/sailfishos/gecko-embedlite/tree/c2ecfe119547012dac5277124237aa50f812a7c2)
  and [QtMozEmbed](https://github.com/sailfishos/qtmozembed/tree/fbd94ace7045888c2842ec49e6f482b33c8643b3)
  at the revisions in `prepare.sh`.
- Apply 82 of 86 Sailfish patches. Skip file-based OpenSearch providers
  (0022), the CORS override (0037), ARM half precision (0070) and Scratchbox
  compiler changes (0071). Select Qt 6 tools and modules. List the Qt system
  headers so Gecko's hidden symbol visibility does not affect Qt declarations.
  Remove the duplicate position type declaration supplied by Qt 6.
- In the pinned QtMozEmbed runtime, `LoadEmbedLite()` runs inside
  `Q_ASSERT_X`. With `QT_NO_DEBUG` the call disappears. Move the call out
  of the assertion, stop on failure and use `nm` to check that the release
  object references the loader.
- Keep the Linux and WebAssembly sandboxes enabled. EmbedLite skips Firefox's
  desktop defaults, so copy the Linux content and socket levels from this
  release's `browser/app/profile/firefox.js`.
- EmbedLite's defaults suit a phone, so `prepare.sh` changes them as described
  [below](#phone-defaults). It also makes the engine send Firefox desktop's user agent.
  EmbedLite tells sites that it is a phone.
- This test disables WebRTC, accessibility and the updater. There is no
  automatic security update path. For each ESR security release, check the
  new source digest, rebase and review the downstream patches, compare the
  sandbox defaults, then rebuild and repeat the isolation and page tests
  before distributing a runtime.

## Run a page in Qt 6

```sh
JOBS=12 tests/gecko/window/build.sh build/gecko
tests/gecko/window/check.py build/gecko [SCREENSHOT_DIRECTORY]
```

The check needs Sway, wtype and grim. It starts a private headless Sway with a
temporary home and profile, then sends real Wayland mouse and keyboard input.
On the Linux workstation it verified the following on 2026-12-19.

- Gecko draws a local page inside a Qt Quick item, with QML drawn above it.
- The Qt process owns the only Wayland window. Its child processes are the
  engine's `plugin-container`, and no Firefox desktop program runs.
- The content process has a seccomp filter, `no_new_privs` and its own user and
  network namespaces. With `MOZ_DISABLE_CONTENT_SANDBOX=1` this check fails.
- Click to focus, typing, Backspace, resize, wheel scrolling, following a link
  and Back all work. Back restores the text typed in the first page.
- Closing the window stops the engine and its children with exit status 0.

The window is a probe. It has no input method, clipboard, touch, cursor shape,
menu or permission prompt support, and only a 1x output was tested.

## Phone defaults

On 2026-12-19 `embedding.js` was compared with Firefox desktop's `firefox.js`, `all.js` and
`StaticPrefList.yaml` from the same release. `prepare.sh` sets the desktop value for
cookies, containers, tracking protection, certificate checks, add-on signatures and blocking,
downloaded programs, WebGL, caches, connections, media, colors and page layout. These
differences stay.

| Setting | Why it stays |
| --- | --- |
| `gecko.handlerService.disableDefaultProtocolHandlers`, `network.protocol-handler.expose.*` | Foxcult hands such links to the desktop's default program after asking, and has no web services for them, such as webmail for `mailto:`. |
| `extensions.getAddons.cache.enabled` false | Foxcult shows no add-on descriptions or ratings, so it does not fetch them. Firefox does. |
| `extensions.systemAddon.update.enabled` false | Foxcult has no Mozilla system add-ons. |
| Telemetry and search suggestions off | They send data that Foxcult has no use for. |
| `browser.link.open_newwindow.restriction` 0 | Popup windows open as tabs, because Foxcult has one window. |
| `gfx.webrender.enable-subpixel-aa` false | Qt draws the page as an image, so the screen's subpixel layout may not match. |
| `ui.*` colors, `ui.dragThreshold*`, `apz.*` | Theme and touch tuning. They need a look on a real screen. |
| `media.gmp.decoder.enabled` false, camera and WebRTC values | This build has no WebRTC, and DRM is out of scope. |
| `pdfjs.*` editing off | EmbedLite has no controls for it. |

Like Firefox, the build sends TLS early data when it reconnects to a site. On 2026-12-19
`addons.mozilla.org` accepted it, then closed the connection without answering. OpenSSL's client got
the same result, so this is neither Gecko nor Arch's NSS. `www.mozilla.org` and `www.fastly.com`
answered such requests. Zen, based on Firefox 162, asks again, but ESR 153.6 gives up and shows no
error. `retry-unclean-shutdown.patch` is Mozilla's unchanged fix,
[bug 2065319](https://bugzilla.mozilla.org/show_bug.cgi?id=2065319). It also covers servers that
silently drop a connection kept open for reuse.

A new tab starts in one process, and its first page then moves to the process of its site. On a busy
computer the first process can be ready after the page is. Gecko let its empty page replace the real
one, which was lost. `late-process.patch` keeps a process that the tab has already left from doing
that. The mistake is in Gecko itself, not in EmbedLite.

Gecko lets an exception for a site's invalid certificate hold in every container.
`certificate-exceptions.patch` keeps it in the container that it was made in, and also no longer
falls back to one made without a container. Behind an HTTPS proxy, Gecko checked the site's
certificate as if the request had no container, so the patch passes the container on there. No page's
process can add an exception any more; only `Certificates.sys.mjs` does.

`tests/app.py` checks the user agent, separate cookies for embedded sites, the questions
about location, notifications, links to other programs and stuck pages, and what the address
field opens. For a search it acts as the proxy and turns the request away, so nothing reaches the
search engine.

## Mozilla's protection lists

```sh
tests/gecko/window/lists.py build/gecko ADDON.xpi
```

The check needs the internet and a signed add-on, such as uBlock Origin. It takes about a
minute. Run it after each engine update too. Gecko first downloads these lists from Mozilla's
servers about a minute after the first launch, then checks for new ones at least daily while
it runs.

| List | State |
| --- | --- |
| Trackers | Gecko's window starts the download, because EmbedLite does not. Known cryptominers and fingerprinters from other sites are blocked. Other trackers still load, with separate cookies for each site, as in Firefox's Standard mode. |
| Blocked add-ons | `extensions/Extensions.sys.mjs` adds this list to the daily download. An installed add-on that is on it is turned off. |
| Revoked certificates | Gecko downloads these without help. |
| Phishing and malware sites, dangerous downloads | **Missing.** These come from Google and need an API key, which Foxcult does not have. Nothing warns about such a site or file. |

On 2026-12-19 the check passed on the Linux workstation: two real trackers loaded until their list arrived
and were then blocked, while an ordinary host was not. A real entry on the downloaded add-on list
counted as blocked. uBlock Origin was turned off after the check added it to the local copy of
that list. The same trackers were blocked in Foxcult itself, which was tested by hand.

Firefox desktop also hears about new lists through Mozilla's push service. EmbedLite does not
start that service, so a newly blocked add-on can keep running for up to a day.

## Containers and extensions

```sh
tests/gecko/window/features.py build/gecko [UBLOCK_ORIGIN.xpi]
```

The check uses a local web server and a small extension from `window/addon`.
On the Linux workstation it verified the following on 2026-12-19.

- Tabs in two containers and the default one have separate cookies and
  localStorage. Tabs in the same container share them. All of them appear in
  one history database.
- An extension starts without a debugger, blocks a request, runs a content
  script, exchanges messages with it, stores data and sees the tab's container.
  Its process has a seccomp filter.
- Its toolbar button is drawn by QML. The popup is drawn by Gecko above the
  page, takes clicks and finds the page's tab.
- A packed add-on without a signature is refused.
- The signed uBlock Origin 1.77.4 package installs unchanged. It blocks three ad
  hosts that load without it and lets an ordinary host through.

On 2026-12-19 Bitwarden 2026.11.2 was also tried by hand in Foxcult, with a temporary Vaultwarden
server and a made-up account. Its popup signed in, saved a login and filled it into a page, also after
a relaunch. uBlock Origin was turned off for one site from its popup. On 2026-12-21 Bitwarden's
Ctrl+Shift+L and its menu entry each filled the login.

`containers-and-extensions.patch` changes EmbedLite in these ways.

- `NewTab` and `RestoreTabs` take a container ID, and a replaced browser keeps it. Each tab
  reports its container.
- `RestoreTabs` also works after the launch, where it adds tabs after the open ones. The host reopens
  and duplicates tabs with it.
- Selecting a restored tab loads its page once. EmbedLite could restore the tab twice, and the page's
  server then got two requests.
- `SetNextTab` says which tab follows the selected one when it closes, or in which container a blank
  one opens. EmbedLite's own choice can be in another container.
- A module can open a tab through `browserDOMWindow` with a page's principal. The tab gets that
  principal's container, and the page's tab as its opener.
- A window that a page opens becomes a tab, as before, but in the background if the page's own tab is
  not the selected one.
- A browser with the attribute `embedlite-split` stays drawn and takes clicks and the wheel while
  another tab is selected.
- Tabs join the `browsers` message group. Without it Gecko skips content scripts.
- A key press keeps its key code when it also has a character. Pages saw `keyCode` 0.
- Wheel events let Gecko count whole lines, by which it zooms with Ctrl held.
- `prepare.sh` removes the Emacs keys that Gecko uses in text fields when it is built without GTK, so
  Ctrl+A selects everything.
- Child processes report their own process ID. EmbedLite reported 0 for all of
  them, so messages from different processes had the same sender ID.
- EmbedLite starts Gecko's hardware layer after XPCOM, as Firefox does. Before that, nothing released
  the wake lock of a page whose process died, so the screen would have stayed on.
- Each browser element carries the host's tab ID, and the chrome window loads
  modules that the host registers. It also starts the [tracker lists](#mozillas-protection-lists).

`extensions/` is the adapter that Firefox desktop and Android each write for
themselves. It tells Gecko which browsers are tabs and passes toolbar state to
Qt as JSON. It covers `tabs`, `browserAction` and `windows`, which reports one window and opens
tabs in it. `build.sh` adds Firefox desktop's own code for `commands` and `menus`. The sidebar and
container management are missing. So are the permissions that Firefox desktop defines itself, such as
`bookmarks` and `history`.

`Extensions.sys.mjs` also sends the host the installed add-ons and every question about them,
and takes the answers. Foxcult shows these, and `tests/app.py` checks them. The test window
ignores them: anything it is told to install is installed without a question.

`Page.sys.mjs` finds text with Gecko's `FinderParent` and zooms with `fullZoom`. It keeps each site's
zoom in Gecko's content preferences, where Firefox does. EmbedLite's own find message has no match
count, and its zoom changes only the text. In a PDF, the viewer does the searching and the zooming.

`Questions.sys.mjs` sends the host questions from pages and takes the answers. It replaces EmbedLite's permission
prompt and its chooser for links to other programs, which send phone-browser messages that
Foxcult's window does not receive. EmbedLite's prompt also keeps a question nobody answered, and then
never asks that site again until a restart. Foxcult's questions wait with their tab and go away when
the page moves on. As in Firefox, a frame's request is kept for the page around it, notifications
need a click or a key first, and a tab holds at most five questions. The host finds the desktop's default program for a link with GIO and starts it,
because Gecko's Qt port cannot. The module also asks about Gecko's hang reports, which need
`dom.use_watchdog`. **Stop page** blocks the page's scripts until it reloads, as **Stop It** does
in Firefox.

`Dialogs.sys.mjs` shows what a page then waits for. EmbedLite registers its own `Prompt` actor for
`alert()`, `confirm()`, `prompt()` and resending a form, and its own prompt for HTTP logins. Both send
phone-browser messages that Foxcult's window does not receive, so the module replaces them.
`PromptChild.sys.mjs` is the actor's side in the page's process. Gecko decides when a page's dialog
offers to stop further ones. Logins are asked for here and not by Gecko's login manager, so that
nothing is saved. Requests for one site and realm in a tab share a dialog, and after two refusals it
offers to stop asking. Gecko's defaults keep pictures from other sites from asking.

`Downloads.sys.mjs` replaces EmbedLite's download dialog, which saves to the phone's folders
without asking. Gecko writes to a temporary file until the user answers. It forgets that file if a
cancel arrives as the last bytes are written, so the module removes it as well. When Foxcult closes, the
host first has the module cancel the running downloads, because Gecko's own shutdown leaves an
empty file and a partial one behind. `Questions.sys.mjs` also replaces the file picker, so that
a page's request for files waits with its tab in the same way as a question.

`Certificates.sys.mjs` tells the host why a tab's secure connection failed, and the host draws the
warning over the page area. The facts come from the failed request in Gecko's main process, and the
host only answers with a failure's number. Gecko keeps the exceptions, each for one certificate,
port and container and only until it stops. The module adds this:

- What a site under an exception sends must not outlive it, because someone else may be answering.
  The module keeps it out of the cache and lets the site install no service worker. Cookies and other
  data that the site stores do stay in its container.
- Gecko refuses an exception for a site that asked for secure connections only (HSTS), but misses that
  behind a proxy, where the connection has no partition key. The module asks before every request,
  and drops the container's exception for such a site. A page of another site can still use an
  exception made in its container until someone opens the site itself there.
- When an HTTPS proxy fails before it reaches the site, the certificate is the proxy's. The warning
  says so and offers no way to go on.
- A certificate can say anything, so its names stand in quotation marks, without line breaks and
  control characters.
- Gecko's own error page, which lies below the warning, has a button that adds an exception for good.
  The module hides it, and at launch removes what it left. The patch also makes Gecko's main process
  refuse such a request, because it comes from the page's process, which may be compromised.

An exception made in Unassigned also holds for the requests of Gecko and add-ons, which have no
container. Forgetting an exception makes Gecko close every connection, also of other sites and Spaces.

`Menu.sys.mjs` builds the page's right-click menu from the data that Firefox's `ContextMenuChild`
sends with the click, and sends the host what to offer and the add-ons' entries. The addresses and
the selected text stay in the module, so a page cannot change them while the menu is open, and the
host only says which entry was chosen. `MenuChild.sys.mjs` runs in the clicked frame: it asks
Gecko which edit commands a field allows, and keeps the pixels of a clicked picture. EmbedLite's
clipboard takes only text, so a copied picture goes to the host as a PNG, which puts it on the
clipboard. Saving goes through `Downloads.sys.mjs` as Firefox's **Save Link As** does: a request
with the page's principal, container and referrer, handed to Gecko's external helper service, which
asks the same question as for any download. **Save page** takes the page from Gecko's cache, and never
sends a form again.

`Choices.sys.mjs` shows a page's drop-down lists, suggestions and pickers. Gecko's own content code
asks for them, but its popups are XUL, which EmbedLite has no place for, and EmbedLite's date picker
message goes to a phone app. The module replaces the parent half of the `Select`, `AutoComplete`,
`DateTimePicker` and `ColorPicker` actors, tells the host what to show over the page and sends the
choice back in the messages that Gecko's children already understand. `ChoicesChild.sys.mjs` checks
that a chosen option is still the one that was shown, as the page can change its list meanwhile. The
module turns off `browser.formfill.enable`, so suggestions come only from the page's `<datalist>`,
and turns on `dom.forms.html_color_picker.enabled`, which only Nightly sets.

`Messages.sys.mjs` shows why a form was not sent, and title texts. Gecko sends a form with a field
that it does not accept unless a chrome listener cancels `MozInvalidForm`, so `ValidationChild.sys.mjs`
does that in the field's frame, after Firefox's `FormValidationChild`, which is part of Firefox's own
interface and not of this engine. For titles, Gecko's own code finds the text, waits for the pointer to
rest and asks the chrome window's `XULBrowserWindow` to show it, from every frame, so the module sets
one with the three methods of `nsIXULBrowserWindow`. It also turns on `browser.chrome.toolbar_tips`,
which EmbedLite turns off. `src/Notes.qml` draws both inside the page's half.

`Links.sys.mjs` opens links in new tabs, for that menu and for a click with the middle button, Ctrl or
Shift, which Gecko leaves to the browser. Firefox's `ClickHandlerChild` reports such a click unless the
page handled it. It lets a script open one link for each real click. The tab opens through the chrome
window's `browserDOMWindow`, as for a link that opens one itself, so that a site sees which site the
request came from. A link opened in another Space has no referrer.

`Windows.sys.mjs` looks after windows that pages open, such as a sign-in. It tells the host which tab
opened which, so that closing one goes back to its page. When a page focuses a window that it opened
earlier, Gecko would move only the keyboard there, below the page that the user sees. The module stops
that, and the host selects the tab if its page is in front. Gecko blocks a window that a page opens
without a click or a key. The module then asks through `Questions.sys.mjs`, about one window of a page
at a time, and keeps the answer as Gecko's `popup` permission.

`Agents.sys.mjs` does what a program may do with the tabs that it was granted. The host checks the
grant, the tab, the Space and the address, then sends a command with a number, and the module answers
once with that number. It finds the tab's browser by its `embedlite-tab` attribute, so it also works
on a tab that is not in front, which `GeckoView::load`, `back`, `forward` and `reload` cannot. A new
tab opens as a link does in `Links.sys.mjs`, with a null principal and no referrer, and so does a load
in an open one. The answer waits for the tab's next location, or for the load to stop without one.
A document is named by its window's `innerWindowId`, for which the host gives programs numbers of
their own. A restored tab has no browser until it is
selected.

`Address.sys.mjs` resolves what the user types in the address field with Gecko's address fixup
and default search engine, as Firefox's address bar does. EmbedLite leaves the search service
out of `Services`, so the module imports it. Only `http` and `https` results go back to the host,
which loads them only if the tab the user typed in is still selected. While the user types, the same
module searches Gecko's history database for pages, with the matching and ranking of Firefox's
address bar. New text ends a search that still runs. The host adds open tabs and Essentials itself.

`Session.sys.mjs` sends the host each tab's Back and Forward history whenever the tab moves on or
its title changes. EmbedLite keeps that history only for a restored tab that has not loaded yet.
The host saves the tabs in `session.json` in the profile and passes them to `RestoreTabs` at the
next launch. `used` orders the tabs by when each was last selected.

Each saved tab has a `key` that stays its own across launches, as Gecko's tab IDs do not. `splits`
names the pairs that show side by side by those keys, with the left half's part of the width. Gecko
loads a restored tab only when it is selected, not when it shows beside the selected one, so the host
selects the other half for a moment first. Each Space in `spaces` has its `layouts`: their tabs with
`key`, address, title, pin and group, then the groups, the splits by the tabs' places in the layout
and the active tab's place. A layout finds its open tabs by key and address, and then by address
alone. `RestoreTabs` selects one of the tabs that it adds to a running window, so restoring a layout
adds a blank one for that and closes it again.

The host keeps the order of the tabs and which are pinned. Gecko cannot move a tab's browser without
loading its page again. Add-ons therefore see the tabs in Gecko's order until the next launch, and
none of them as pinned.

`Spaces.sys.mjs` makes, renames and repairs the containers behind Spaces with Gecko's
`ContextualIdentityService`, and sends the host the list of containers whenever one changes. The host
keeps which containers are Spaces, in order, in `session.json`. A Space whose container is gone stays
missing until the user repairs it, even if a container with its number appears again. Gecko cannot
make a container with a given number, so the repair adds it to the service's own list. Gecko numbers containers from its own
`containers.json` and starts again from 6 if that file is lost, so the module never lets a new
Space take a number that another Space has used.

`Tabs.sys.mjs` sends the host each tab's icon and whether the tab plays sound, and mutes tabs. The
icon comes from Firefox's own `LinkHandlerChild` and `FaviconLoader`, which `build.sh` adds. They load
it in the page's process and container, so a site's icon never gets another Space's cookies, and they
decode it there. Gecko then draws it as a PNG of 32 by 32 pixels, so Qt never reads an image file from
a site. The host drops the icon when the tab goes to another site, and does not save it. Gecko forgets
that a tab is muted when a page needs a new browser, for example because it sends
`Cross-Origin-Opener-Policy`. The module mutes the tab again as soon as sound starts, so a very short
sound can still be heard.

`Split.sys.mjs` lays out the two halves of a split view. EmbedLite puts every tab's browser in one
stack, so the module gives the two browsers margins that keep them out of each other's half, and
leaves room for the host's divider. The host keeps the pairs. A click in the half that is not
selected makes the module ask the host to select that tab.

`Fullscreen.sys.mjs` lets a page fill the screen. Gecko then puts the tab's browser over everything
else in the chrome window and handles Escape before the page does, and the host makes its own window
fill the screen. Firefox's actors, which `build.sh` adds, take the request through the processes of
the frames around a video from another site. They replace EmbedLite's actor, which does not do that.
`build.sh` changes one call in them, so that a page that leaves gets its size from the host.

`Awake.sys.mjs` tells the host when a page that shows plays a video or holds a screen wake lock. The
host then holds a Wayland idle inhibitor for its window, which the desktop ignores while the window
is hidden.

When a tab's page process stops, EmbedLite marks the tab, and the patch passes that mark on in the
tab list. EmbedLite starts a new process when that tab loads again, but with a new history.

- Gecko grants an add-on's later requests for permissions silently unless
  `extensions.webextOptionalPermissionPrompts` is set. `prepare.sh` sets it.
- Mozilla's update server offers nothing to EmbedLite's application ID, so the update addresses
  contain Firefox's.
- After a restart Gecko starts background pages only once it hears `extensions-late-startup` and
  `browser-delayed-startup-finished`. EmbedLite sends neither, so the adapter does.
- Extensions run in their own process, which reads only the engine's `chrome.manifest`. `build.sh`
  lists the adapter there. Registered from the host, it reaches only the main process, and
  `tabs.sendMessage` fails.
- EmbedLite sends no `contextmenu` event for a right click, and its phone menu would cancel one. The
  adapter sends it, `build.sh` removes the phone menu, and pages can show their own menus.
- Firefox's code fills a XUL menu with the add-ons' entries. The adapter sends that to the host as
  JSON. The host's menu does not change while it is open, so `menus.refresh()` has no effect.
  Entries for tabs, bookmarks and toolbar buttons never appear.
- An add-on with a shortcut for a sidebar, such as Bitwarden, fails to start unless the window has a
  `SidebarController`. The adapter adds an empty one, and the shortcut does nothing.
- Gecko draws each button's icon to a PNG, so Qt never reads an image file from an add-on.
- Foxcult does not offer the optional technical data that Firefox lets an add-on collect unless
  you opt out. It stays off.

On 2026-12-19 this was also tried by hand with Mozilla's servers. **Add to Firefox** installed
Bitwarden, and uBlock Origin 1.75.4 updated itself to 1.77.4 at the next launch.

## Two pages side by side

```sh
tests/gecko/window/panes.py build/gecko [SCREENSHOT_DIRECTORY]
```

Each pane is a second `CreateChromeTabWindow` in the same engine, drawn by its own
Qt Quick item. On the Linux workstation on 2026-12-19 both pages were drawn in one Wayland window,
and clicks, typing, the wheel, resizing and links reached only the intended pane.
Closing the Qt window stopped both. Popups, fullscreen and prompts in a pane are
untested.

### What the live run taught us

- `libxul` takes `mozglue` symbols from the executable. Link all of `mozglue`
  and export it, or a static constructor calls a null pointer while loading.
- Frames arrive as EGL images with the first row at the bottom. Qt acquires them
  on its render thread and returns each one with an EGL fence.
- Gecko refuses to stop frame delivery while a frame is still acquired, despite
  the comment in `EmbedLiteWindow.h`. Release the frame, then stop delivery.
- The content sandbox can read the engine directory but not files it links to
  elsewhere. Install real files. Sailfish's package also adds EmbedLite's
  `components/modules` and `chrome` scripts, which Gecko's build leaves out.
- Arch's SQLite lacks `carray`, so use the bundled copy. The Qt build has no
  GSettings header, so read proxy settings through libproxy.

## Release build and security updates

The engine is built with optimization and link-time optimization for Rust. In that mode
Mozilla's build also runs `check_binary --networking`, which fails if the Rust code could open its own
connections and bypass a proxy. It prints nothing when it passes. On 2026-12-19 it was also run
by hand: it passed on `libgkrust.a` and failed on a library that calls `gethostbyname`.

Nothing updates this engine. For each ESR security release

1. Change the release in the download command above, and the archive digest in `prepare.sh`.
   Take the digest from Mozilla's `SHA512SUMS`.
2. Run `prepare.sh`, `check.sh` and `window/build.sh` with a new directory. A patch that no
   longer applies stops `prepare.sh`.
3. Compare the sandbox levels and the [phone defaults](#phone-defaults) with the new release.
4. Run `check.py`, `panes.py` and `features.py`, build Foxcult against the new directory and
   run `tests/app.py`.

On the Linux workstation (20 threads, 31 GB of memory, `JOBS=12`) a full build took 34 minutes while tests ran
beside it, and the directory took up 9 GB. Changing one C++ file took about a minute.

## Still untested

- For [#28](https://github.com/subculture-collective/foxcult/issues/28),
  `LoadFrameScript` registers across a window, including future tabs.
  `SendAsyncMessage` targets a tab. Test that navigation and revocation
  prevent access to the wrong document before choosing it.
