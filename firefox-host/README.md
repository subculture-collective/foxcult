# Stock Firefox host

The first Foxcult prototype, kept to compare against. It shows stock Firefox, with
Firefox’s own tabs and toolbar, inside one Qt window. Foxcult itself embeds Gecko and
does not use this code. See the [prototype plan](../PLAN.md) and the
[original roadmap](https://github.com/subculture-collective/foxcult/issues/1). The last
version with the Foxcult sidebar is [96af0a2](https://github.com/subculture-collective/foxcult/tree/96af0a2).

## Build and run

Besides Foxcult’s build tools, this needs `qt6-wayland`, `wayland` and stock Firefox. From
the repository root, run

```sh
cmake -S . -B build -DFOXCULT_FIREFOX_HOST=ON
cmake --build build --parallel
ctest --test-dir build --output-on-failure
./build/firefox-host/firefox-host
```

The tests use a stand-in for Firefox and a Wayland client that repeats GTK’s clipboard
requests. The host looks for `firefox` on PATH and stops with an error if it is missing.

Each launch creates a temporary home, profile and Wayland socket under `XDG_RUNTIME_DIR`
and removes them on exit. Use test data only. To keep a test profile between launches, set
`FOXCULT_KEEP_TEST_PROFILE=1`. It lives in `$XDG_RUNTIME_DIR/foxcult-test-profile` and can
disappear at logout.

## Check the host

1. Open the same [test page](input.html) directly in a separate Firefox
   profile. From the repository root, run the following in another terminal.

   ```sh
   profile=$(mktemp -d)
   firefox -no-remote -profile "$profile" "file://$PWD/firefox-host/input.html"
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
7. Close the outer host window. The direct Firefox window should still
   accept input. Close that window separately and discard its test profile.

## Prototype limits

The host shows the first browser window and one attached dialog at a time.
The disposable profile uses Firefox’s GTK file chooser because the nested
display cannot give the desktop portal a parent window handle. The chooser
fills the tile. It can access files readable by the user.

The clipboard stays within the hosted browser. The prototype does not share
it with desktop applications or support drag and drop. Secondary browser
windows remain outside the prototype. A temporary profile
does not prevent Firefox from making its usual startup requests.
