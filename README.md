# Foxcult

Foxcult is a Qt 6 and QML browser project for Wayland. The
[current roadmap](https://github.com/subculture-collective/foxcult/issues/20)
calls for embedding Gecko directly. The [first engine test](https://github.com/subculture-collective/foxcult/issues/85)
tracks rendering and input without a Firefox desktop executable.
See the [Qt 6 and Gecko build check](tests/gecko/README.md) to try the engine components separately.

The build below still hosts stock Firefox in one Qt window and is kept only to
compare against. Firefox supplies its own tabs and toolbar. The Foxcult sidebar,
Spaces and address field were driven by a bridge extension, which has been
removed because embedded Gecko lets Foxcult control tabs directly
([#30](https://github.com/subculture-collective/foxcult/issues/30)). That code is
in [the last version that had it](https://github.com/subculture-collective/foxcult/tree/96af0a2).

The host opens a local page for testing input, dialogs and fullscreen video.
See the [prototype plan](PLAN.md) and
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

## Test a persistent profile

Run `./build/foxcult --persistent` to keep Firefox preferences, history and
persistent cookies across logouts. Use synthetic accounts until the storage
boundary has been reviewed. Firefox starts at `about:blank`.

Foxcult creates `$XDG_DATA_HOME/foxcult/profile` (normally
`~/.local/share/foxcult/profile`). The Foxcult directory and profile must
be private to your user. The launcher rejects linked paths, an unrecognized
`user.js` and a second launch while the profile is in use. Leave
`FOXCULT_KEEP_TEST_PROFILE` unset when using either command-line option.

Each run still uses a temporary home and Wayland socket.
Files saved under that home disappear on exit. Choose a destination outside
it for downloads you want to keep.

To keep a test profile between launches, run
`FOXCULT_KEEP_TEST_PROFILE=1 ./build/foxcult` each time. It lives in
`$XDG_RUNTIME_DIR/foxcult-test-profile` and can disappear at logout. Use
synthetic accounts only.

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
   Press Escape and confirm Firefox’s toolbar, the tile size and text return.
   Check that Ctrl+L focuses the address bar. Repeat the cycle. The local file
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
