# Foxcult

Foxcult is a browser for Wayland that embeds Gecko in a Qt 6 and QML window. It does
not need or change Firefox. The [roadmap](https://github.com/subculture-collective/foxcult/issues/20)
tracks what is left before it can replace a daily browser.

**Do not use it as your everyday browser yet.** [Security updates](tests/gecko/README.md#release-build-and-security-updates)
are a manual rebuild, and nothing warns about phishing or malware sites. Use it with test pages and
test accounts.

## Build and run

Build the engine first. [The engine guide](tests/gecko/README.md) lists its tools and
steps. It takes about 9 GB and half an hour on a fast laptop, and ends with `tests/gecko/window/build.sh build/gecko`.

On Omarchy, Foxcult then needs `base-devel`, `cmake`, `qt6-base`, `qt6-declarative`,
`qt6-wayland` and `wayland-protocols`.

```sh
cmake -S . -B build -DFOXCULT_GECKO="$PWD/build/gecko"
cmake --build build --parallel
./build/foxcult
```

`foxcult` checks the engine and then starts `foxcult-browser`, so keep both programs
together. If the engine is missing or incomplete, or is not the one that Foxcult was built for, a
window says what is wrong and which commands repair it.

## Install

```sh
cmake --install build --prefix ~/.local
```

This puts Foxcult in your launcher, with its own copy of the engine (about 300 MB) in
`~/.local/lib/foxcult`, so it no longer needs the build folder. `~/.local/bin/foxcult` starts it from
a terminal. After a rebuild, close Foxcult and install again.

Or make a package for pacman, which installs Foxcult for everyone in `/usr/lib/foxcult`. Do one or the
other, because an installation in `~/.local` hides the package's:

```sh
mkdir -p build/package
(cd packaging && BUILDDIR=$PWD/../build/package PKGDEST=$PWD/../build makepkg -f)
sudo pacman -U "$(ls -t build/foxcult-*.pkg.tar.zst | head -1)"
```

Build and install it again after a rebuild, and after an update of Qt to another 6.x, whose private
parts Foxcult uses. To pack the build of another folder, set `FOXCULT_BUILD`.
`sudo pacman -R foxcult` removes it.

### Open links with Foxcult

Installing does not change which browser opens links, so Foxcult is not listed where your desktop
offers browsers to choose from. To choose it, first note which browser opens links now. The two lines
of output are usually the same:

```sh
XDG_CURRENT_DESKTOP= xdg-mime query default x-scheme-handler/http
XDG_CURRENT_DESKTOP= xdg-mime query default x-scheme-handler/https
```

Then give both kinds of link to Foxcult:

```sh
XDG_CURRENT_DESKTOP= xdg-mime default foxcult.desktop x-scheme-handler/http x-scheme-handler/https
```

To go back, run the same command with the name you noted, such as `zen.desktop`, in place of
`foxcult.desktop`. If the query printed nothing, delete the two `foxcult.desktop` lines from
`~/.config/mimeapps.list` instead.

Do not use `xdg-settings set default-web-browser`. It also gives HTML files to Foxcult, which cannot
open them.

On Omarchy the commands above also change what Super+Shift+B opens. Keep the empty
`XDG_CURRENT_DESKTOP=`: without it the query answers `omarchy-browser.desktop`, which only passes
links on. `omarchy default browser` cannot choose Foxcult, but it can take you back to a browser it
lists, such as `omarchy default browser zen`. Super+Shift+Alt+B, the private window, does nothing with
Foxcult.

### Remove

Go back to your former browser if you chose Foxcult, close it, then delete what was installed:

```sh
rm -r ~/.local/lib/foxcult ~/.local/bin/foxcult ~/.local/bin/foxcultctl \
  ~/.local/share/applications/foxcult.desktop \
  ~/.local/share/icons/hicolor/scalable/apps/foxcult.svg
```

Your logins, history and tabs stay in `~/.local/share/foxcult`.

## Use

The sidebar on the right lists your Spaces. Each Space has its own Gecko container, so you can be
signed in to one site with a different account in each. Foxcult starts with **Work** and
**Personal**. **Unassigned** holds the tabs that are in no Space's container. Click a Space to go to
the tab you last used there. If it has none, Foxcult opens one there. A link that opens a new tab
stays in its Space. History is shared.

`foxcult https://example.com` starts Foxcult and asks which Space the page belongs in before it loads
anything from the site. Escape cancels. Only `http` and `https` addresses are accepted.

To skip the question for a site, tick **Always open … here** (Tab, then Space) before you choose. Later
links to that host from other programs open in that Space at once. The host has to be the same:
`example.org` does not cover `www.example.org`, any other subdomain or a name that only looks alike,
while `http`, `https` and any port count as the same site. Addresses that you type, links that you
click, redirects and Essentials take no notice of these rules. **Site rules** in the **☰** menu
lists them, where you can pick another Space or remove one. If a rule's Space is archived or its
container is missing, Foxcult asks to open or repair it before it loads anything; Cancel asks where
to open the link instead.

If Foxcult is already running, the same command hands it the address and brings its window to the
front. It asks about one address at a time, in the order they arrived, and Escape drops only the one
showing. It answers only after a second without typing, and waits while another dialog is open.
`foxcult` without an address only brings the window to the front. If the running Foxcult does not
answer, a window says so and shows the address for you to copy.

Only programs running as your user can send an address, through a socket in Foxcult's private data
directory. Sending one can make Foxcult ask you about an `http` or `https` address and come to the
front. A page loads only once you have chosen its Space, or at once if its host has a rule. So any of
your programs can open a page of such a host with the logins that the rule's Space has.

Each tab shows its site's icon, or the first letter of the site if it has none, and a spinner while
the page loads. A tab you have not opened since launch shows the letter. While a tab plays sound it
has a green **♪**. Click that to mute the tab without going to it. The note turns red and stays until
you click it again.

A new tab shows your Essentials and the current Space's pinned tabs, and the address field is ready
for you to type in. Click a site to go to its tab; the new tab closes. Clear **Start page in new
tabs** in the **☰** menu to have blank tabs instead.

When you close a tab, Foxcult goes to the tab you used before it in the same Space. Closing a
Space's last tab leaves a blank one there.

A window that a page opens, such as a sign-in with another site, is a tab too. It is in the page's
Space, and the address field shows whose site it is. When it closes, Foxcult goes back to the page
that opened it, also if you looked at another tab meanwhile. If you have gone to another tab or
Space before the window opens, it opens behind.

Right-click a tab in the sidebar to duplicate or close it, or to reopen the tab you last closed in
the current Space. A duplicate or reopened tab stays in its Space, keeps its Back and Forward
history and loads its page again, without what you had typed there. Foxcult remembers the last 100
closed tabs until you close it, and only `http` and `https` pages.

Drag a tab in the sidebar to move it, or press Ctrl+Shift+PageUp or Ctrl+Shift+PageDown to move the
selected one. **Pin tab** in the menu keeps a tab above the others in its Space and hides its close
button. Pinned tabs move among themselves. The order and the pins are saved with the tabs.

**Group**, in the same menu, puts a tab in a new group or in one that its Space already has. You can
also drag tabs into a group and out of it. Click the group's name to collapse it: only its selected
tab still shows. Right-click the name to rename the group or to ungroup its tabs, which stay open. A
link's new tab joins the group of the tab it came from. Pinned tabs are never in a group, and a group
goes away with its last tab. Groups are saved with the tabs.

**Show beside current tab**, in the same menu, puts that tab at the right of the one you are on. Both
pages stay live. A blue line marks the half you are using: click in the other half, or press F6, to
use that one. Typing, shortcuts and the buttons at the top act on that half, and a mouse's back and
forward buttons on the half under the pointer, which they select. A question from either page, or its
stopped-page notice, shows on that page's own half, and using it selects the half. **Leave this
page?** appears over the half that asks. Either half can fill the screen, and Escape brings both back.
Drag the divider to resize them. The pair shows whenever you select either tab, and **End split
view** in the menu of either one takes it apart. When you close one half, the other takes the whole
width. In a narrow window only the selected tab shows. Pairs are saved with the tabs, so they are
still there at the next launch.

A layout remembers how a Space's tabs are arranged. Right-click the Space in the sidebar, choose
**Save layout…** and give it a name. It keeps the tabs' addresses and titles in order, which are
pinned, their groups and which are collapsed, the split pairs with the place of their dividers, and
the tab you are on. Blank tabs are left out. A Space can have several layouts, and saving under a
name that it already has replaces that one. **Delete layout**, in the same menu, removes one.

**Restore** in that menu goes to the Space and arranges it like that again. The layout's tabs come
first, in its order, and the Space's other tabs follow as they are; a pinned one stays with the
pinned tabs, and one in a layout's group stays in the group. Restoring closes no tab, and other
Spaces are not touched. A page that is still open is used as it is, without loading it again. A page
that is gone opens again and loads when you first select it, without its Back and Forward history. If
a tab has gone to another address since, it stays there and the saved page opens in a new tab, so
you lose nothing that you typed or read. If Foxcult cannot open a page, for example because its
address is not `http` or `https`, it says which one after restoring the rest. Layouts stay with their
Space when you archive or repair it. A Space whose container is missing cannot restore one, and
**Unassigned** has none.

**Add to Essentials**, in the same menu, puts the site's icon in a row above the Spaces. Click the
icon to go to its tab in the current Space, or to open one there with that Space's login. A tab
stays the Essential's own when you browse on in it. Right-click the icon to change its name or
address, move it or remove it. Its tabs stay open. Essentials are kept with the Spaces.

An Essential can also always open in one Space, whichever one you are in. Choose the Space when you
add or change it. A line in the Space's colour marks the icon, and its name says which Space. If
that Space is archived or its container is missing, Foxcult offers to bring it back first and loads
nothing until you agree. Changing the Space moves no open tabs.

**Open a copy in**, in the same menu, opens the tab's address in another Space, with that Space's
logins. Only the address goes along, and your tab stays as it is. A Space whose container is missing
is not offered.

**+**, beside **Spaces**, asks for a name and a colour, makes a container for the Space and opens
its first tab there. **Edit**, beside the current Space, renames or recolours it, moves it up or
down, or archives it. The container stays, and so do the logins.

An archived Space leaves the sidebar, and Foxcult goes to the tab you last used in another one.
Pages that are open in it keep running until you close Foxcult. After that they load only once you
open the Space again: choose it under **Archived**, below the other Spaces. It returns to its place
in the list with its tabs and logins.

If a Space's container disappears, for example because Gecko's `containers.json` in the profile
was lost, the Space shows **Missing:** before its name. Its tabs stay, but Foxcult opens no new
tabs in it until you click **Repair**. That makes the container again with the same number, so
logins still stored for it work again. If the whole file was lost, Gecko has already deleted them. A
Space created later with the same name gets a new container, without the old logins.

Foxcult reopens your tabs at launch, in order and each in its Space, with the selected tab
selected. It also remembers which tab you last used in each Space. Each tab keeps its Back and Forward history and loads when you first select it. Clear
**Reopen tabs at launch** in the **☰** menu to start with one blank tab instead. Your
history and logins stay either way. Only `http` and `https` pages are reopened. Foxcult saves the
tabs every 15 seconds and when you close it, so after a crash the next launch reopens them as they
were at most 15 seconds before.

When a page starts a download, Foxcult shows the file's name, site and size, and asks. **Save** puts
it in your Downloads folder, under a new name such as `report(1).pdf` if that one is taken. **Save
as…** lets you choose the folder and name, and asks before it replaces a file. **Cancel** keeps
nothing, and the page can offer another file only after you click or type in it. The download uses
the login of the Space it came from. The arrow beside the address lists the downloads since Foxcult
started: cancel a running one, or show a finished one in its folder. Foxcult never opens or runs a
downloaded file. Closing Foxcult stops the downloads that are still running and removes their
unfinished files.

A page that wants a file from you shows a list of your files over the page. Click a file, or several
if the page takes several, then **Open**. Type a folder's path at the top to go to it, including a
hidden one. You cannot upload a whole folder or drag files onto a page.

If a page's process stops, the page says so. **Reload** starts it again, without its Back history.

| Action | Shortcut |
| --- | --- |
| Commands | Ctrl+Shift+P |
| Find a tab in any Space | Ctrl+Shift+F |
| New tab in the current Space | Ctrl+T |
| Close the tab | Ctrl+W |
| Reopen the tab last closed in the current Space | Ctrl+Shift+T |
| Next tab, previous tab in the current Space | Ctrl+Tab, Ctrl+Shift+Tab |
| Move the tab up or down | Ctrl+Shift+PageUp, Ctrl+Shift+PageDown |
| Enter an address or a search | Ctrl+L |
| Choose a suggestion below the address field | Down, Up, Enter |
| Return to the page | Escape |
| Use the other half of a split view | F6 |
| Hide or show the tabs | F9 |
| Back, Forward | Alt+Left, Alt+Right |
| Reload | Ctrl+R or F5 |
| Find in page | Ctrl+F |
| Next match, previous match | F3 or Ctrl+G, Shift+F3 or Ctrl+Shift+G |
| Zoom in, zoom out, 100 % | Ctrl++, Ctrl+-, Ctrl+0 |
| Add-ons | Ctrl+Shift+A |
| Downloads | Ctrl+Shift+Y |

To change a shortcut, choose **Keyboard shortcuts** in the menu, click the action's key and press the
new one. Backspace leaves the action without a key, so pages get that key again. Foxcult refuses a key
that another action has, a letter alone, and the keys that text fields need, such as Ctrl+C. **Reset**
gives one action its first key back, and **Reset all** does so for every action. Hyprland takes its own
shortcuts before Foxcult sees them. The keys for suggestions and for returning to the page are fixed.

**Commands**, also the last entry in the menu, lists what these keys do, the menu's settings and
**Go to** each Space. Type parts of a name, choose with Down and Up and press Enter, or click. What
cannot be done now is grey and says why. Escape or a click outside cancels, and you are where you
were, with what you had typed and selected.

**Find a tab** does the same for the open tabs of all Spaces. Type parts of a title or an address. Each
tab shows its Space, and choosing one goes there. If a tab closes while you search, it stays in the
list in grey, so you never end up in another one by mistake.

The button with the current Space's name hides the tabs, which gives the page the full width, also
after you start Foxcult again. The sidebar shows that Space's name in bold. Point at a button without
a name to see what it does.

Foxcult looks like Omarchy's own apps. It takes its colours from Omarchy's theme, and a new theme
changes them at once. Its corners are as round as Hyprland's, and its text has Omarchy's font and the
size from `omarchy display text size`, both as they were when Foxcult started. A colour of the theme
that would be hard to read gets closer to the theme's text colour. Without a theme, or with a broken
one, Foxcult uses dark colours of its own. The Spaces' colours and the pages stay as they are.

The address field opens what you type as an address when it looks like one, such as
`example.com` or `localhost:8000`. Anything else is a search with Gecko's default engine for your
language and region, which is Google for US English. The field opens only `http` and `https`
addresses: `javascript:`, `data:`, `file:` and other schemes show **Not a web address**.

While you type, a list below the field shows open tabs, Essentials and pages from the history whose
name or address has every word you typed. Press Down and Up to choose one and Enter to open it, or
click it. A tab says **Switch to tab** and its Space, and choosing it goes to that tab. An Essential
opens as it does in the sidebar, and a page from the history opens in the tab you are in. Tabs in
archived Spaces are left out. If you choose nothing, Enter opens what you typed, and Escape closes the
list. The list comes from this computer only: Foxcult sends what you type nowhere before you press
Enter. The history has pages from every Space. Clear **Suggest from history** in the **☰**
menu to leave it out.

A page can fill the whole screen after you click or press a key in it, for example with a video's
own button. A notice names the site. Escape always leaves, and the page does not see that key.
Another tab, a question from Foxcult, a page's dialog and moving on to another page end it too. The
screen stays on while a video with sound plays in a tab that you can see, or while such a page asks
for it.

The **☰** button opens a menu with Foxcult's tools and settings.

- **Find in page** opens a bar below the page. It selects the first match as you type and says how
  many there are. Enter goes to the next one, Shift+Enter to the previous one. In a PDF it marks the
  matches without counting them.
- **Zoom in** and **Zoom out** change the size of the page. So does Ctrl with the mouse wheel. Each
  site keeps its zoom, in every Space. A PDF has its own zoom.
- **Site permissions** lists the answers that Foxcult remembers for the site, and whether you went on
  without a valid certificate. **Forget** makes the site ask, or Foxcult warn, again.
- **Downloads** lists the downloads since Foxcult started.
- **Add-ons** opens the [add-on window](#add-ons). A dot on the button means that an add-on's
  update waits for you.

A middle-click or Ctrl+click on a link opens it in a new tab behind the current one. With Shift held
as well, or with Shift+click, the new tab shows at once.

A right click in a page opens a menu for what you clicked.

- On a link: **Open link in new tab** opens it behind the current tab, in the same Space and group.
  **Open link in** opens it in another Space, with that Space's logins. **Copy link** and
  **Save link…** copy its address or save what it points to. Links other than `http` and `https`,
  such as `mailto:`, can only be copied.
- On a picture: open it in a new tab, copy the picture itself to paste in another program, or save it.
- On selected text: copy it, or search for it in a new tab.
- In a text field: undo, cut, copy, paste and select all. A password is never cut or copied.
- Elsewhere: back, forward, reload and **Save page…**. It saves a PDF as it is, and any other page
  as its HTML only, without its pictures and styles.

Saving asks the same question as any other download, and uses the Space's logins. What add-ons offer
for the spot comes below these entries. A page that has its own right-click menu shows that instead.

Ctrl+C and Ctrl+V copy and paste text with other programs, such as a terminal. Pasting pictures or
files into a page does not work yet.

Foxcult shows a warning instead of a page whose secure connection failed. It names the site and the
reason, such as an expired certificate. **Go back** returns to the page before, or to a blank tab.
If you know why it happens, for example on your own server, **Details** has **Go on anyway**. That
counts for this certificate of the site in this Space until you close Foxcult, or until you choose
**Forget** in **Site permissions**, which can also break off running downloads. A site that tells
browsers to accept only secure connections (HSTS) offers no way to go on. Foxcult keeps no copies of
such a site's files. Cookies and other data that it stores stay in the Space.

A page's drop-down lists open at their field, inside the page. Arrows, Page Up, Page Down, Home, End
and typing find an option, Enter or Tab takes it, and Escape keeps the old one. A field that offers
suggestions shows them while you type: Down and Enter take one. These are only the page's own
suggestions: Foxcult does not save form entries to suggest later.

Click the button in a date, time or date-and-time field to get a picker, or click one of its parts and
press Space. A date can be picked with a click or with the arrows and Enter. After a click on the
field's button, press Alt+Down to use the keys in the picker. You can still type in the field. A color
field offers a palette and a field for a hex value such as `#ff8000`. Month and week fields are plain
text fields, as Gecko has no picker for them.

Clicking elsewhere or scrolling closes a list or picker, and so does going to another tab or half.

A form with a required field left empty, or with a value that a field does not accept, is not sent: the
field gets the keyboard and a message beside it says why, until you type, click elsewhere, scroll or
press Escape. Rest the pointer on a link or anything else that has a title to read it.

A page that wants your location, wants to show notifications, wants to open a link in another program
or opens a window without a click asks above the page. The question names the site, and for a link the
program. It waits with its tab until you answer, and goes away when the page moves on. Tick **Remember** to keep the answer
for that site; **Site permissions** in the menu takes it back. Without it, a page you refused is not
asked again until it reloads. Notifications are asked about only after you click or type in the page.
A page whose script has run for 10 seconds offers **Stop page** once you try to use it. That stops
the page's scripts until you reload it.

A page's message, question or text prompt shows over that page, with the site's name first. Enter
accepts and Escape cancels. So does a login that a site asks for over HTTP, which takes a name and
password, and the question before a form is sent again when you reload its result. If a new page
wants a login before it opens, the address field already shows its address. A login at an address
without https says that others may read the password. The dialog waits with its tab: other tabs,
Spaces and the other half of a split view keep working. Closing the tab, reloading it or going
elsewhere removes it. It ignores clicks and Enter or Escape for a moment, so that what you meant for
the page does not answer it. A page that asks again and again can be told to stop, which lasts in
that tab until you close it. Foxcult does not save the passwords of these logins, and each Space
signs in for itself. A picture from another site cannot ask for one.

## Add-ons

Open **Add-ons** in the **☰** menu and choose **Find add-ons** to go to Mozilla's
site. Foxcult shows what an add-on will be able to do and adds it when you click **Add**. Only
extensions that Mozilla has signed can be added, not themes, dictionaries or languages.
Every Space uses the same add-ons.

Add-ons update themselves daily. Some, such as uBlock Origin, wait until Foxcult starts again. An
update that wants more permissions is not installed until you choose **Review update** in the same
window, where you can also turn off or remove an add-on.

Each add-on has its button beside the address, if it comes with one. Click it to open the
add-on's popup. Escape, a click outside and a change of tab close the popup. An add-on that asks
for a new window gets a tab.

An add-on's shortcuts work while the page has the focus, such as Bitwarden's Ctrl+Shift+L to fill a
login. Foxcult's own shortcuts win: Ctrl+Shift+A opens the add-on window unless you change that key.
A right click in a page also shows what add-ons offer for that spot. An add-on with several entries
has them in a submenu under its name.

## Agent access

A script or an AI agent on your computer can use tabs that you choose: it sees their titles and
addresses, and can open, change, focus and close them. It cannot read a page or click in it. This is
off until you turn it on under **Agent access** in the **☰** menu.

```sh
foxcultctl --name "My script" run ./script.sh
```

Foxcult then asks what the program may use: only the current tab, or all tabs of one Space, also ones
you open there later. The question names what started the program. A program chooses its own name, so
do not take that as proof. It learns nothing before you allow it.

`run` asks once for a whole command: until that ends, each `foxcultctl` inside it uses the same answer,
without another question. Outside `run`, every call asks for itself.

| Command | What it does |
|---|---|
| `tabs` | Lists the tabs, each with its number, title, address, document and whether it is in front |
| `open URL` | Opens a tab behind the current one, in the granted Space. Not with access to one tab |
| `go TAB URL` | Loads an address in a tab |
| `back TAB`, `forward TAB`, `reload TAB` | As the buttons do |
| `focus TAB` | Brings a tab to the front. Foxcult's window stays where it is |
| `close TAB` | Closes a tab |

`TAB` is the number from `tabs`. A tab keeps it for as long as the grant lasts, and there is no way to
name a tab by its title or address. `go`, `back`, `forward` and `reload` also take the tab's `document`
number at the end, as in `foxcultctl reload 2 5`, and then do nothing if the tab shows another
document by now. Each answer is JSON with `session`, a random name of the grant, so that numbers of an
old grant are not taken for new ones. One about a tab has its number, title, address, document and
whether it is in front, and one about a closed tab its number. `open`, `go`, `back`, `forward` and
`reload` answer when the new document is there, or when it is clear that none comes, such as for a
download. They do not wait until the page has loaded, so the title can still be empty.

When Foxcult says no, `foxcultctl` prints a code and why, and ends with 3:

| Code | Why |
|---|---|
| `missing` | The grant has no tab with this number, or the tab is closed |
| `invalid` | The address is not `http` or `https` |
| `refused` | You did not allow it. Or a site rule or an Essential gives this site to another Space, the Space is archived or its container is missing, a grant for one tab cannot open others, or the tab has no page since Foxcult started or after a crash |
| `stale` | The tab shows another document by now |
| `asks` | The page asks whether to leave it. The question waits for you |
| `busy` | The command would put another page in front of you while you use Foxcult: a dialog or menu is open, the address or find field has the keys, a page fills the screen, or you typed in a page in the last two seconds. Also while another page asks whether to leave it, and a second `close` at the same time |
| `timeout` | Nothing came in 30 seconds. It may still happen |
| `ended` | The grant is over |

It ends with 2 if it was called wrongly, and with 4 if Foxcult is not running or does not take
questions. In the build folder it is `./build/foxcultctl`.

While a program has tabs, the toolbar shows two arrows. Click them to see which programs those are
and to revoke what you allowed. A grant also ends when the program does, when its one tab closes and
when you close Foxcult. It is never saved.

An AI agent that speaks MCP can use the same without a shell. Register `foxcultctl mcp` with it as a
server that runs on standard input and output, for example:

```json
{ "mcpServers": { "foxcult": { "command": "foxcultctl", "args": ["mcp"] } } }
```

`request_access` asks you the question above and waits for your answer. `list_tabs`, `open_tab`,
`go_tab`, `back_tab`, `forward_tab`, `reload_tab`, `focus_tab` and `close_tab` are the commands, with
the same answers and codes. The grant ends when the client ends the server. A client that gives up on
a slow answer takes the question away again. If the client passes its servers only some environment
variables, pass on `XDG_RUNTIME_DIR`, without which Foxcult is not found. The question shows the name
that the client gives itself, or the one in `foxcultctl --name NAME mcp`.

Programs talk to Foxcult through the socket `$XDG_RUNTIME_DIR/foxcult/agents`, which only your user
can open, and [agents.h](src/agents.h) describes what they say. This keeps apart programs that go
through it. It cannot hold back a program that reads Foxcult's profile from your disk, which any
program of your user can do unless something else confines it.

## Profile

Foxcult keeps logins, history and settings in `$XDG_DATA_HOME/foxcult/profile`, normally
`~/.local/share/foxcult/profile`. The directory must be private to your user. Foxcult
refuses linked paths and a directory with another program’s files. While the profile is in use, a
second launch hands its address to the first. Your Spaces with their layouts, your Essentials, the
shortcuts, your site rules, whether programs may ask for tabs, and the tabs to reopen are saved there
in `session.json`.

`./build/foxcult --disposable` uses a temporary profile and deletes it on exit.

## Test

```sh
ctest --test-dir build --output-on-failure
tests/app.py build [SCREENSHOT_DIRECTORY [PART]]
```

CTest checks the launcher, the colours of the desktop's themes, the profile rules, the handover to a
running Foxcult and which program sees which tabs and may do what with them, all without an engine.
It needs Python 3. `tests/app.py` runs the real browser in a private headless Sway with its own
home, and tests sound with a private PipeWire that has no real sound card. It needs Sway, wtype,
grim, wl-clipboard, PipeWire, WirePlumber, pipewire-pulse, libpulse, qtengine, dbus, xdg-utils,
openssl and nss. It takes about two minutes, because Gecko checks for add-on updates at most twice a
minute. Its forty parts run at the same time: `sessions`, `arranging`, `closing`, `ordering`,
`grouping`, `splitting`, `halves`, `filling`, `linking`, `sending`, `interrupting`, `showing`,
`essentials`, `assigning`, `pages`, `suggesting`, `finding`, `addons`, `updates`, `saving`,
`starting`, `menus`, `clicking`, `installing`, `theming`, `signing`, `warning`, `choosing`,
`rebinding`, `explaining`, `layouts`, `hovering`, `ruling`, `granting`, `commanding`, `seeking`,
`accounts`, `identities`, `steering` and `dialogs`. Name one to run only that part, as in
`tests/app.py build "" pages`. `accounts` and `identities` follow the logins of two Spaces through
Essentials, tab search, a layout, restarts, links at launch and a lost container. After each step
they check that the server saw exactly the expected requests, each with the right login.

[Qualification](tests/QUALIFICATION.md) has the checks of installing, upgrading, real add-ons and
daily use, their last results and what still needs a person at the laptop.

The [first prototype](firefox-host/README.md), which hosted stock Firefox, is kept to
compare against.
