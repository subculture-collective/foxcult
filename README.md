# Foxcult

Foxcult is a browser for Wayland that embeds Gecko in a Qt 6 and QML window. It does
not need or change Firefox. The [roadmap](https://github.com/subculture-collective/foxcult/issues/20)
tracks what is left before it can replace a daily browser.

**Do not browse the web with it yet.** The engine build is unoptimized and skips a Mozilla
[proxy check](tests/gecko/README.md#before-anyone-browses-with-this-engine), and nothing
updates it. Use it with test pages and test accounts.

## Build and run

Build the engine first. [The engine guide](tests/gecko/README.md) lists its tools and
steps. It needs about 14 GB, and ends with `tests/gecko/window/build.sh build/gecko`.

On Omarchy, Foxcult then needs `base-devel`, `cmake`, `qt6-base`, `qt6-declarative` and
`qt6-wayland`.

```sh
cmake -S . -B build -DFOXCULT_GECKO="$PWD/build/gecko"
cmake --build build --parallel
./build/foxcult
```

`foxcult` checks the engine and then starts `foxcult-browser`, so keep both programs
together. If the engine is missing, incomplete or newer than the Foxcult build, a window
says what is wrong and which commands repair it.

## Use

The sidebar on the right has three Spaces. **Work** and **Personal** each use their own
Gecko container, so you can be signed in to one site with two accounts. **Unassigned**
has neither. Click a Space to show its tabs. If it has none, Foxcult opens one there. A link that
opens a new tab stays in its Space. History is shared.

| Action | Shortcut |
| --- | --- |
| New tab in the current Space | Ctrl+T |
| Close the tab | Ctrl+W |
| Enter an address, starting with `http://` or `https://` | Ctrl+L |
| Return to the page | Escape |
| Back, Forward | Alt+Left, Alt+Right |
| Reload | Ctrl+R or F5 |

**Hide tabs** gives the page the full width.

## Profile

Foxcult keeps logins, history and settings in `$XDG_DATA_HOME/foxcult/profile`, normally
`~/.local/share/foxcult/profile`. The directory must be private to your user. Foxcult
refuses linked paths, a directory with another program’s files, and a second launch while
the profile is in use. Each launch starts with one blank tab.

`./build/foxcult --disposable` uses a temporary profile and deletes it on exit.

## Missing

Permission prompts, certificate warnings, downloads, menus, page fullscreen, add-on management and
restoring tabs are not built or not tested yet. The roadmap has an issue for most of these.

## Test

```sh
ctest --test-dir build --output-on-failure
tests/app.py build [SCREENSHOT_DIRECTORY]
```

CTest checks the launcher and the profile rules without an engine. `tests/app.py` runs the
real browser in a private headless Sway with its own home. It needs Sway, wtype and grim.

The [first prototype](firefox-host/README.md), which hosted stock Firefox, is kept to
compare against.
