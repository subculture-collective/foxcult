# Foxcult

Foxcult is a Qt 6 and QML browser project for Wayland. The
[current roadmap](https://github.com/subculture-collective/foxcult/issues/20)
calls for embedding Gecko directly. The [first engine test](https://github.com/subculture-collective/foxcult/issues/85)
tracks rendering and input without a Firefox desktop executable.
See the [Qt 6 and Gecko build check](tests/gecko/README.md) to try the engine components separately.

The build below still hosts stock Firefox. It opens a local page for testing
input, dialogs and fullscreen video. See the [prototype plan](PLAN.md) and
[original roadmap](https://github.com/subculture-collective/foxcult/issues/1).

## Build and run

On Omarchy, the build uses `base-devel`, `cmake`, `qt6-base`, `qt6-declarative`,
`qt6-wayland` and `wayland`. Use a Wayland session and stock Firefox for the
live check. The automated tests use a stand-in for Firefox and a Wayland
client that repeats GTK’s clipboard requests and checks the pasted bytes.

```sh
cmake -S . -B build
cmake --build build --parallel
ctest --test-dir build --output-on-failure
command -v firefox
firefox --version
./build/foxcult
```

Foxcult looks for `firefox` on PATH. If you unpack Firefox into
`build/firefox/`, run `PATH="$PWD/build/firefox:$PATH" ./build/foxcult`.
A missing executable produces an error. There is no fallback to Zen.

By default, or with `--disposable`, each launch creates a temporary home,
profile and Wayland socket under
`XDG_RUNTIME_DIR`. Firefox may show its first-run screens again. Closing
Foxcult ends the launched instance and removes the session, including anything
saved under that temporary home. Use test data only. The temporary
profile provides no security sandbox of its own.

Foxcult loads its bundled extension automatically in disposable and retained
test profiles. The sidebar and Spaces appear as soon as the
helper connects. If they don’t appear, see the [manual fallback](docs/title-bridge.md#startup-and-manual-fallback).
Rebuild Foxcult after changing the extension.

Use **Hide tabs** at the top right to give Firefox the full window width.
The button shows the active Space even when the sidebar is hidden.
**Show tabs** brings back the sidebar on the right. **Ctrl+T** works in
either layout. Each launch starts with the sidebar open.

Once the sidebar connects, Firefox’s tabs and navigation bar
hide while you browse. Hover just below the QML address field or press
**Ctrl+L** in Firefox to reveal them. Click the page to hide them again.
Firefox also shows its own controls for prompts and while its address
field has focus.

**+ New tab** and **Ctrl+T** open a blank tab in the selected Space and
focus Foxcult’s address field. Enter a complete HTTP or HTTPS URL.
Press **Escape** to return keyboard focus to Firefox.

If the helper disconnects, Firefox’s controls return until it reconnects.
Removing the extension itself can leave auto-hide active in that window.
Use hover or **Ctrl+L** until restart. Foxcult leaves an existing
`chrome/userChrome.css` in a retained profile untouched.

## Test a persistent profile

Run `./build/foxcult --persistent` to keep Firefox preferences, history and
persistent cookies across logouts. Use synthetic accounts until the storage
boundary has been reviewed. Firefox starts at `about:blank` with its own
controls. This mode skips debugger startup and temporary extension loading.
The sidebar and Spaces need a separately installed extension.

Foxcult creates `$XDG_DATA_HOME/foxcult/profile` (normally
`~/.local/share/foxcult/profile`). The Foxcult directory and profile must
be private to your user. The launcher rejects linked paths, an unrecognized
`user.js` and a second launch while the profile is in use. Leave
`FOXCULT_KEEP_TEST_PROFILE` unset when using either command-line option.

Each run still uses a temporary home, sockets and a fresh bridge credential.
Files saved under that home disappear on exit. Choose a destination outside
it for downloads you want to keep.

## Spaces

**Work** and **Personal** use separate Firefox containers. Click a Space to
show its tabs. If it is empty, Foxcult opens a tab in its container. **New
tab** uses the selected Space. Firefox’s own new-tab button follows Firefox
settings. **Unassigned** includes the default store and other containers.
Tabs stay in their original containers. History and extensions are shared.

To test restarts, run `FOXCULT_KEEP_TEST_PROFILE=1 ./build/foxcult` on each
launch. Only this option keeps a test profile in
`$XDG_RUNTIME_DIR/foxcult-test-profile`. Cookies, history and the container
mapping survive closing the browser in the same desktop session. Use
synthetic accounts only. The runtime directory can disappear at logout.
The retained test profile keeps the startup debugging preferences. Use it only
with Foxcult.

See [the account isolation check](docs/title-bridge.md#spaces-check) for the
loopback fixture and missing-container behavior.

## Check the host

1. Open the same [test page](tests/input.html) directly in a separate Firefox
   profile. From the repository root, run the following in another terminal.

   ```sh
   profile=$(mktemp -d)
   firefox -no-remote -profile "$profile" "file://$PWD/tests/input.html"
   ```

2. Tile both windows side by side. Type a short string into each field and
   scroll both pages by the same number of wheel steps. Check for missing or
   duplicate characters and compare the scroll readouts.
3. Resize the split. The reported viewport should follow the available space
   while the typed text stays visible. Open `about:support` in both browsers
   and compare **Graphics → Compositing** and **WebGL 1 Driver Renderer**.
4. In each browser, select the text with Ctrl+A, copy it with Ctrl+C and
   press End. Right-click the field, dismiss the menu with Escape and paste.
   Check that the text appears twice. Also right-click near the lower-right
   corner of the page and check that the entire menu stays inside the tile.
5. Click **Choose file**, resize the split and press Escape. Repeat with
   **Cancel**. Click **Request location**, resize again and click **Block**.
   The page should report **Denied**. After each dismissal, click the end of
   the original field, paste again and type a character. Check that each
   action affects only that field.
6. Click **Fullscreen video**. Look for Firefox’s own fullscreen notice.
   Press Escape and confirm the toolbar, tile size and text return. Check
   that Ctrl+L focuses the address bar. Repeat the cycle. The local file
   shows a generic document notice. For a named origin, serve only the test
   page on loopback, open it in both browsers and compare the hostname and
   port in the notice against the address bar.
7. Close the outer Foxcult window. The direct Firefox window should still
   accept input. Close that window separately and discard its test profile.

## Prototype limits

Foxcult shows the first browser window and one attached dialog at a time.
The disposable profile uses Firefox’s GTK file chooser because the nested
display cannot give the desktop portal a parent window handle. The chooser
fills the tile. It can access files readable by the user.

The clipboard stays within the hosted browser. The prototype does not share
it with desktop applications or support drag and drop. Secondary browser
windows remain outside the prototype. A temporary profile
does not prevent Firefox from making its usual startup requests.
