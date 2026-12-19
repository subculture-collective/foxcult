# Control Firefox tabs from the sidebar

[Build and launch Foxcult](../README.md#build-and-run) on Linux. The build
places `foxcult-helper` beside `foxcult`. Keep the two binaries together.
Use synthetic pages because the desktop can display and record window titles.

## Startup and manual fallback

These checks use disposable or retained test profiles. The
[`--persistent` option](../README.md#test-a-persistent-profile) skips the
startup debugger and temporary installation.

On each test launch, Foxcult copies the bundled extension into the
private session directory and asks Firefox to install it temporarily.
Look for **Work** and **Personal** in the sidebar and the active tab title
followed by **— Foxcult** in the outer window. Firefox may still show its
first-run screens.

If the sidebar doesn’t appear, leave only the hosted Firefox window open
in that profile. Open `about:debugging#/runtime/this-firefox` in a new tab.
Choose **Reload** if **Foxcult tab title** is listed. Otherwise choose
**Load Temporary Add-on…** and select
[extension/manifest.json](../extension/manifest.json) from this checkout.

To check window selection and removal, follow these steps.

1. Open `data:text/html,<title>Alpha</title>` and
   `data:text/html,<title>Beta</title>` in separate tabs. Switch between them.
   The outer title should follow the selection. Open a second Firefox window
   with a different title and check that the outer title stays put. The
   prototype displays only the first Firefox window. A second Foxcult launch
   provides a separate profile for another isolation check.
2. On the debugging page, choose **Remove** for **Foxcult tab title**.
   The outer title returns to **Foxcult**. Closing Foxcult also discards
   the default profile, extension registration, native manifest and socket.

The extension pins the ID of the sole normal window at installation. If it
cannot identify one unambiguously, it stays idle. Close extra windows and
reload the temporary extension in the hosted window. Once attached, it queries
only that window’s tabs. Closing that window stops updates.

## Permissions and launch binding for review

- For test launches, Foxcult enables Firefox’s browser debugger and remote
  debugging and disables the connection prompt in the test profile. These
  settings persist in a retained test profile. Firefox’s debugger grants
  broad access to the browser. Never use this profile with a public debugger
  endpoint. Foxcult supplies an absolute Unix socket path inside its private
  session directory. It checks the peer UID and Firefox PID, unlinks the
  socket path upon connection, then requests the temporary install and
  disconnects. Firefox keeps the listener open internally until shutdown.
  The pathname is gone and no TCP port is used. If startup times out after
  15 seconds, Foxcult removes the socket and its directory.
- **tabs** lets an extension read sensitive tab metadata, including URLs and
  titles across windows. The extension sends titles, URLs and IDs from the pinned window. It
  requests no site permissions, runs no content scripts and excludes private
  browsing.
- **contextualIdentities** and **cookies** let the extension identify each
  tab's cookie store and create tabs in a specific container. It reads no
  cookie values. **storage** keeps the two container IDs in extension-local
  storage. On first use it finds Work and Personal by name and creates any
  missing names. It subsequently checks the saved IDs, even after a rename.
- **nativeMessaging** lets the extension start registered native programs that
  allow its ID. The host writes `.mozilla/native-messaging-hosts/foxcult.json`
  inside the disposable home. It permits only `title@foxcult.local`. The
  helper checks Firefox's manifest path and extension ID arguments. Anyone
  installing a temporary extension can choose its ID. Load only trusted code.
- The host creates a Unix sequenced-packet socket inside the private session
  directory. It gives the child a fresh 256-bit credential and host PID via
  the environment. The helper checks the socket owner's UID and PID before
  sending anything. The host checks the peer UID, helper executable and direct
  parent PID against the launched Firefox process using Linux peer credentials
  and `/proc`. The first packet must match the launch credential within two
  seconds. Only one helper can publish at a time.
- The helper relays length-prefixed JSON in both directions, capped at
  128 KiB per frame. Larger snapshots disconnect the prototype. The host
  accepts ordered snapshots with one selected tab, unique IDs and titles
  of at most 256 Unicode code points. Invalid input ends the connection.
  Only the authenticated helper receives commands. There is no network listener.

These checks assume trusted binaries and a trusted local account. The browser
and its descendants can inherit the credential. A process able to inspect or
modify this launch is outside the isolation guarantee. A wrapper that forks
Firefox or a broker that launches the helper can break the parent PID check.

## Verification

Run `ctest --test-dir build --output-on-failure`. With Python 3 available,
CTest runs a stand-in Firefox that checks the startup handshake, socket
removal and error handling. Qt Test exercises the real
helper with valid, malformed and oversized messages, wrong launch credentials,
wrong process identities and an unrelated socket client. With Node.js 18+
available at configure time, CTest also exercises window selection and stale
query results against a mock Firefox API.

On 2026-12-18, stock Firefox 162.0.1 and Qt 6.12.1 ran on Omarchy 4.6.1
under headless Sway. A test driver installed the temporary add-on with
Marionette in an isolated network namespace. Sway reported Alpha, Beta and
Alpha on successive selections. Two navigations in a second window left
Alpha unchanged. A concurrent disposable profile kept its own title.
Removing the add-on restored **Foxcult**. A subsequent Hyprland run also
loaded and removed the extension using the hosted GTK file chooser.

## Sidebar check

Open three tabs, including two with the same title and different URLs.
Use **New tab**, click a sidebar row and close a different row with **×**.
Repeat in Firefox, drag a tab to a new position and open a link in a new tab.
After each change compare order, selection and URLs. The extension queries
the whole hosted window after each change and discards superseded replies.
Selection and close commands reference the tab ID even when its position
changes. If the target disappears the extension refreshes the list.

### Collapse and restore

1. Tile the window at 1200 and 720 pixels wide at 100% scale. At each width,
   scroll the [input page](../tests/input.html), type in **Type here** and
   select part of the text. Note **Scroll Y** and **Selection**.
2. Click **Hide tabs** and **Show tabs** twice each. The viewport width
   should switch between 964 and 1200 pixels in the wide tile and between
   540 and 720 in the narrow one. Check that the active Space, tab, text
   and both readouts stay the same. Type a letter without clicking the
   field again. It should replace just the selection.
3. Switch to **Work**, hide the sidebar and press **Ctrl+T**. Type a draft
   address. Show the sidebar and keep typing. Check that the new tab is
   in Work and the draft continues where you left off.
4. Add enough tabs to scroll the list. Scroll to the bottom, hide the
   sidebar and show it again. Check that the same rows are visible and
   **+ New tab** still opens a tab from its fixed position above the list.

## Navigation check

Open a new tab with **+ New tab**, then another with **Ctrl+T**. Both should
stay in the selected Space. Type a URL without clicking the address field.
Only Foxcult’s address field should show the text. Press Enter and check
that the loaded URL stays visible while Firefox’s toolbar stays hidden.
Switch to an empty Space and repeat. On the input test page, click
**Request location** and check that Firefox’s permission panel still appears.

Enter a complete HTTP or HTTPS URL above the Firefox viewport. While you
type, **Editing** marks the draft and the highlighted sidebar row keeps
the loaded URL. Press Escape or switch tabs to discard a draft. Enter sends
a valid address to the selected tab. The host and extension both check the
target. Use Firefox’s own toolbar for local files and internal pages.

Open two pages on one tab, then try **Back**, **Forward** and **Reload**.
Follow a redirect and check the final URL against Firefox. Try switching
tabs with a draft, cancelling a draft and submitting a script URL. None
should navigate. Check site identity and permission prompts in Firefox.

## Recovery check

Disconnect only the helper belonging to the disposable test browser. To
leave time for manual changes, rename the test build’s helper temporarily
before stopping it. **Sidebar offline** should appear and all QML commands
should be unavailable. Create, reorder and close tabs with Firefox’s controls.
Restore the helper at its original path. Every three seconds the extension
tries to start it again, keeping the original window ID. Only a fresh
snapshot enables the controls. Check titles, URLs, selection and order,
then repeat. One click on **New tab** should add exactly one tab.

If you removed the extension, restart Foxcult or load it again manually.


## Spaces check

1. Run `python tests/spaces.py` in a separate terminal. It serves two
   synthetic accounts on loopback and sets a one-day cookie on login.
2. Start `FOXCULT_KEEP_TEST_PROFILE=1 ./build/foxcult`.
   In **Work**, visit `http://localhost:8811/login/work`. In **Personal**,
   visit `http://localhost:8811/login/personal`. Both redirect to
   `http://localhost:8811/who`. Switch back and forth. Follow **New tab**
   on each page and verify that the new tab displays its originating account.
3. Open the same `/who` URL in a fresh **Unassigned** tab. It should report
   **unassigned**. Inspect Firefox history for both login paths and compare
   the extension list from both Spaces.
4. Quit Firefox cleanly. Repeat the same launch and wait for the sidebar.
   Visit `/who` in each Space without logging in again. The accounts should
   still differ.
5. In this disposable profile only, remove the Work container in Firefox.
   **Work · container missing** should appear. Clicking it must leave the
   current tab and tab count unchanged. Even a new container with the same
   name has a different ID. Launch without the profile option to start fresh.
6. Stop the fixture with Ctrl+C. The retained test profile stays in the
   runtime directory until discarded or the desktop session ends.

On 2026-12-18, Firefox 162.0.1 on headless Sway showed Work in container 2
and Personal in container 1. New-tab links kept those IDs. Both synthetic
sessions survived a clean restart and the default tab stayed signed out.
A single Firefox history database contained both login paths. One profile
extension controlled both Spaces. Removing container 2 disabled Work across
a subsequent restart and left Personal signed in. The live trial used an
isolated loopback fixture. The standalone reproduction above also passed
a separate three-client HTTP check.
