# Foxcult plan

This is the plan and trial record for the first prototype, which hosted stock
Firefox. The [current roadmap](https://github.com/subculture-collective/foxcult/issues/20)
embeds Gecko instead. The bridge extension and helper described under **Control**
have been [removed](https://github.com/subculture-collective/foxcult/issues/30).

Foxcult should feel like an Omarchy application while running stock Firefox and
its add-ons. The first three tests answer one question. Can someone
browse in one Qt 6 window, control real Firefox tabs from QML, and still reach
Firefox’s security prompts and extension controls?

## Agreed scope

- Start with unmodified desktop Firefox on Omarchy, Hyprland and Wayland.
  Consider Zen only after Firefox passes.
- Put a QML tab list, address field, Back, Forward and Reload in one window.
  Firefox owns the tabs, page rendering, history, permissions and add-ons.
- Later, give each [Space](CONTEXT.md) its own Firefox container. Logins are
  separate. History and installed extensions are shared across the profile.
- Defer visual polish, session management, sync, CLI, MCP, packaging and other
  platforms. The prototype needs neither a Firefox fork nor an Omaweb port.

## Proposed design

Test two integrations independently so a working display cannot mask a broken
control path.

**Display.** Run a [Qt Wayland Compositor](https://doc.qt.io/qt-6/qtwaylandcompositor-index.html)
inside the QML application. Launch just the test Firefox instance against its
own Wayland socket. Use [ShellSurfaceItem](https://doc.qt.io/qt-6/qml-qtwayland-compositor-shellsurfaceitem.html)
to show the browser window and handle its popups. Firefox draws the active tab
inside that window. The compositor receives no separate surface for each tab.

**Control.** A small Firefox extension uses the [tabs API](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/tabs)
to observe and control the hosted window. Firefox [starts a native helper](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/runtime/connectNative)
that connects to the running Qt application over a private local socket.
Restrict the helper to the Foxcult extension ID and pair each connection with
its launch. Accept only defined browser commands. No network listener, arbitrary
script execution or page-content access is needed.

Keep Firefox’s toolbar visible for the first tests. Qt can display a whole window,
but cannot extract its address bar or another extension’s popup. Treat a compact
Firefox toolbar as a possible outcome. Never crop away security information or
draw an imitation padlock.

## Milestones and acceptance tests

### 1. Host a usable Firefox window

1. Install or locate stock Firefox. Establish a baseline running directly under
   Hyprland. Use a disposable test profile and synthetic data throughout.
2. Launch a separate test instance inside Qt. Resize and tile the outer window,
   scroll a long page, type in a form, copy and paste, and enter and exit
   fullscreen video. Check focus after every transition.
3. Open a context menu, a file chooser and a site permission prompt. Confirm
   each is visible, positioned correctly and dismissible. Close the host and
   check that only its own browser instance exits.

**Pass when** the main browser stays inside one desktop window, input reaches
the intended target, and no prompt strands the user. Compare Firefox graphics
diagnostics and scrolling with the baseline. Investigate any new software
rendering fallback before continuing.

### 2. Control real tabs from QML

1. Connect the extension and helper. Populate the sidebar from a fresh snapshot
   of the hosted window. Track tabs by Firefox window and tab IDs.
2. Open three tabs, switch and close them from both interfaces, then navigate
   with the address field, Back, Forward and Reload. Test a redirect, a link
   opening a new tab and a tab closing while a command is pending.
3. Disconnect the helper. Disable stale controls, leave Firefox usable and
   rebuild the list from Firefox on reconnect. Exclude unrelated windows.

**Pass when** the tab order, selection, title and current URL agree with Firefox
after each operation. No command reaches the wrong tab. Recovery introduces no
duplicates. The address field must distinguish typing from the loaded address.

### 3. Check whether the interface can replace everyday Firefox controls

- Test uBlock Origin against a controlled request and Bitwarden autofill with
  a test login. Open both add-ons’ own popups and return focus to the page.
- Try a reduced Firefox toolbar. Repeat the add-on tests, inspect the real site
  identity, deny a permission request and dismiss a certificate warning safely.
  Check that fullscreen shows the correct origin and Escape restores the controls.
- Restart with another disposable Firefox profile open. Confirm the test instance stays
  separate and the other profile stays untouched. Document any manual steps
  needed to reload a [temporary extension](https://extensionworkshop.com/documentation/develop/temporary-installation-in-firefox/).

**Decision.** Continue with the smallest Firefox toolbar that passes every test.
If only the full toolbar passes, record the duplicate controls and decide whether
the result is usable before investing in styling. If hosting breaks input,
acceleration or access to trusted prompts, stop the embedded approach and
evaluate a separate Quickshell companion. That fallback changes the product
and does not count as passing the single-window milestone.

### 4. Add Spaces after the first three milestones pass

Map each Space to a [Firefox contextual identity](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/contextualIdentities).
Use its container ID for new tabs. Group tabs by their actual container and
show unassigned tabs separately. If a container disappears, report it instead
of silently opening the site in the default container.

**Pass when** two Spaces stay signed into different test accounts on the same
site across switches and restart. Check that a link opened in a new tab keeps
the originating account, that switching Spaces does not change an existing
tab’s identity, and that both Spaces share history and installed add-ons.

## Evidence and open questions

Record the machine, software versions, reproducible steps, observed results
and failures for each milestone. Use synthetic URLs and accounts in evidence.
Compare direct and hosted runs on the same hardware. Record pass, fail or
untested for each check and explain the decision before advancing.

### Window hosting trial, 2026-12-18

Tested Firefox 162.0.1 from the Omarchy package with Qt 6.12.1, Hyprland
0.57.2 and Omarchy 4.6.1. The [manual check](README.md#check-the-host)
describes the steps. The automated trial used Firefox test preferences in
disposable profiles to suppress first-run prompts. Normal launches retain them.

- **Rendering passed.** Direct and hosted Firefox both reported WebRender and
  Mesa Intel Iris Xe Graphics (ADL GT2) in `about:support`. Qt's default EGL
  path warned about missing `EGL_WL_bind_wayland_display`. Selecting the Linux
  DMA-BUF integration removed that warning on this hardware.
- **Input passed after a fix.** Firefox bound two keyboards on one seat. Qt
  delivered focus and keys to only one. Forwarding to the other binding in the
  same client restored typing without duplicate characters. Seven wheel steps
  scrolled both copies of the test page by 798 CSS pixels.
- **Resizing and shutdown passed.** The hosted viewport changed from
  1261 × 1305 to 1101 × 1305 while retaining the text and scroll position.
  Closing the host stopped its child and removed the session. The separate
  Firefox instance remained open on the original Wayland display.

### Milestone 1 dialog and fullscreen checks, 2026-12-18

Compared the same Firefox and Qt versions in a nested Hyprland session on
the Linux workstation. The virtual output was 1920 × 1080 at scale 1. The checks used
synthetic input, first-run suppression and disposable profiles. Human
inspection on the desktop is still pending.

- **Menus and permissions.** Qt placed a menu beyond the bottom-right edge
  of the tile. Constraining its position kept it visible. Leaving keyboard
  focus on Firefox let **Block** dismiss the location panel even after
  the tile narrowed from 933 to 813 pixels. The test page reported **Denied**.
- **File selection.** The desktop portal opened an unparented tile beside
  Foxcult. The GTK chooser now fills the host tile, follows resizing and
  accepts both Escape and Cancel. With the title bridge included, selecting
  the extension manifest in this chooser loaded the extension. Switching
  tabs changed the outer title and removing the extension reset it.
- **Clipboard.** GTK publishes the same source twice when adding
  `SAVE_TARGETS`. Qt 6.12.1 cancelled that source on the second request.
  The nested clipboard now keeps it alive. After dismissing the menu,
  chooser and location prompt, repeated pastes grew `host` to
  `hosthosthosthost` in the original field. Direct Firefox also accepted
  all three pastes.
- **Fullscreen.** Direct and hosted Firefox each showed `localhost:38651`
  in Firefox’s own fullscreen notice twice. Escape restored the toolbar and
  the 933 × 953 viewport each time. Ctrl+L selected the browser address.
  The local file showed Firefox’s generic document notice.

The prototype must resolve how much Firefox UI must remain visible and
whether recovery is reliable. Before daily use, settle extension signing and
installation, external-link routing between Spaces, and handling of secondary
and private windows.
