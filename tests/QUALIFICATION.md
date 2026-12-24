# Qualification: install, upgrades and real add-ons

Results for [#78](https://github.com/subculture-collective/foxcult/issues/78), and how to repeat
them. Run on 2026-12-22 on the Linux workstation (Dell XPS 15 9520, Intel Iris Xe and an NVIDIA GPU), in a private
headless Sway with a temporary home. Nothing here was checked on the real desktop.

| What | Version |
| --- | --- |
| Foxcult | `main` at `9207b8e` |
| Engine | Gecko ESR 153.6.0, build ID 20261222051850 |
| Qt, Sway, Linux | 6.12.1, 1.12, 7.3.10 |
| uBlock Origin | 1.78.0 |
| Bitwarden | 2026.11.2 |
| Vaultwarden | 1.37.5 (`vaultwarden/server@sha256:4fe17f41…`) |

## Repeat the checks

Build Foxcult as the [README](../README.md#build-and-run) says, then run the checks **one at a time**
from the source folder. Each takes a few minutes at most. They need what `tests/app.py` needs.
`ublock` and `bitwarden` also need the network, and `bitwarden` needs Docker and the
`vaultwarden/server` image.

```sh
for check in install engine daily ublock bitwarden; do
  tests/qualify.py build /var/tmp/foxcult-shots/$check $check
done

# Upgrade from an older commit, and roll back to it. Build it first, against today's engine.
# Not from before #178: the window looked different then, and the check would click beside its buttons.
for old in COMMIT; do
  tests/qualify.py build "" old $old /var/tmp/foxcult-old-$old
  tests/qualify.py build /var/tmp/foxcult-shots/upgrade-$old upgrade /var/tmp/foxcult-old-$old/build
done

for part in showing warning pages filling halves installing; do
  tests/app.py build /var/tmp/foxcult-shots/$part $part
done
ctest --test-dir build --output-on-failure
```

A check prints `PASS` for what it saw, or stops with `FAIL` and the end of the browser's output. The
folder after `build` gets screenshots. Delete `/var/tmp/foxcult-old-*` and `/var/tmp/foxcult-shots`
when you are done.

The add-on checks click at fixed places in a 1200×800 window, on Mozilla's site and in the add-ons'
own pages. A new version of either can move a button. Then look at the last screenshot and correct
the place in [qualify.py](qualify.py).

The temporary home, profile, Vaultwarden container and its certificate are removed at the end of each
check. Downloads of the add-ons stay in the temporary profile. All accounts are made up.

## Results

"After restart" means after closing Foxcult and starting it again with the same profile.

### Install

`qualify.py … install` and `tests/app.py … installing`.

| Check | First start | After restart |
| --- | --- | --- |
| Install into an empty prefix; start from the installed command with the installed engine | pass | — |
| Start from the installed desktop entry; the tab and its login are there | pass | pass |
| Installing leaves the default browser alone, and choosing Foxcult can be undone | pass | untested |
| A Firefox profile in the same home stays byte for byte the same (every `qualify.py` check) | pass | pass |

### App upgrade and rollback

`qualify.py … upgrade`. The older build gets three Spaces with a login each, an Essential, an add-on
and, where it can, a changed shortcut. The add-on is the test add-on of `tests/app.py`, not a real
one. The present build is then installed and started twice, saves a layout and a site rule, and the
older build is started twice on the same profile. These results come from the `qualify.py` of
`3723552`, before #178 changed the look.

The whole project was four days old, so "a few days older" was not possible. `4bb5003` (2026-12-22
06:26) is a build that can both install itself and change shortcuts. `e40b268` (2026-12-21 21:48)
is older than installing, so it ran from its build folder. **Neither ran on an older engine:** each
used today's `libxul` with its own Foxcult modules.

| Check | First start | After restart |
| --- | --- | --- |
| `4bb5003` → present: Spaces, logins, Essential, add-on, changed shortcut | pass | pass |
| `e40b268` → present: Spaces, logins, Essential, add-on | pass | pass |
| Present → `4bb5003`: the same things | pass | pass |
| Present → `e40b268`: the same things | pass | pass |

**What a rollback loses.** An older build drops what it does not know as soon as it saves
`session.json`, so installing the present build again does not bring it back.

- Back to `4bb5003`: saved layouts, site rules and the agent access setting.
- Back to `e40b268`: those, and also tab groups, split pairs, changed shortcuts, the hidden sidebar
  and the settings for the start page and history suggestions.

The tables above show what was kept. The lists come from comparing the keys of `session.json`. The
check did not make a group or a split pair to watch it go. Copy `~/.local/share/foxcult` while
Foxcult is closed if you may want to roll back and forward again.

### Engine update

`qualify.py … engine`. It changes the build ID of the installed engine. The files are otherwise the
same, so this does not show that a profile survives a real Gecko update.

| Check | First start | After restart |
| --- | --- | --- |
| A newer build ID: a window names both IDs and the commands that repair it | pass | untested |
| An older build ID: the same | pass | untested |
| Tabs and logins survive a start on the newer and on the older build ID | pass | untested |
| Back on the engine that Foxcult was built for, they are still there | pass | — |
| Update to a newer ESR 153 | untested | untested |

**Mozilla has newer releases.** On 2026-12-22 `archive.mozilla.org` listed ESR 153.7.0, 153.8.0 and
153.9.0, and Mozilla named 153.9.0 as the current ESR. Foxcult is on 153.6.0, three releases behind.
Nothing newer was built or tested. [#173](https://github.com/subculture-collective/foxcult/issues/173) is the update. [The engine guide](gecko/README.md#release-build-and-security-updates)
says how to update.

### Real add-ons

`qualify.py … ublock` and `… bitwarden`. Both are added with **Add to Firefox** on
addons.mozilla.org, so Gecko checks Mozilla's signature.

| Check | First start | After restart |
| --- | --- | --- |
| uBlock Origin blocks a local page's request by a filter in **My filters** | pass | pass |
| It shows its count on its button | pass | pass |
| Its popup opens and closes with Escape | pass | pass |
| Bitwarden signs in to a self-hosted Vaultwarden | pass | pass (unlocks) |
| It fills a login by the suggestion in its popup | pass | pass |
| It fills by Ctrl+Shift+L | pass | pass |
| It fills from the page's menu | pass | pass |
| Its popup closes with Escape, and the page takes typing again | pass | pass |

Bitwarden locks itself when Foxcult restarts and asks for the master password. The count on the
button was checked by eye in the screenshots; the script checks that the request was blocked.

### Media, graphics, warnings, questions and fullscreen

`qualify.py … daily`, and the named parts of `tests/app.py`.

| Check | First start | After restart |
| --- | --- | --- |
| A playing tab shows **♪**, which mutes and unmutes it (`showing`) | pass | pass |
| A certificate that no one vouches for gets a warning with **Go back** (`warning`) | pass | pass |
| A refused location question tells the page (`halves`) | pass | pass |
| A page fills the screen, and Escape brings it back (`filling`) | pass | pass |
| Gecko draws with WebRender, and WebGL does not fall back to software | pass | pass |
| GPU acceleration in the real Hyprland session | untested | untested |
| Video decoding on the GPU | untested | untested |

In the private session Gecko reports the `WebRender` compositor. A page's WebGL names
`Intel(R) HD Graphics, or similar`, which is Gecko's disguised name for an Intel GPU (software
drawing would say `llvmpipe`). `foxcult-browser` holds `/dev/dri/renderD129`, the Intel GPU here.
So the private session can show that the GPU is used. It says nothing about the real screen, and
Gecko in Foxcult gives no adapter or driver name.

## For a person at the laptop

These need your eyes, speakers or real desktop. All are **untested**. Install first:

```sh
cmake --install build --prefix ~/.local
```

That writes to your home; [Remove](../README.md#remove) undoes it. Use test accounts only.

1. **Launcher.** Press Super+Space, type `Foxcult` and press Enter. Expect one window with its own
   icon in the launcher. Close it and start it again: the tabs come back.
2. **Looks.** Open `https://en.wikipedia.org`. Text should be sharp at your screen's scale, and
   scrolling with the touchpad smooth. Change the Omarchy theme: Foxcult's own parts change at once.
3. **GPU.** With the page open, run
   `ls -l /proc/$(pgrep -n foxcult-browser)/fd | grep /dev/dri`. Expect a `renderD` node, and
   `ls -l /sys/class/drm/renderD*/device/driver` tells which GPU it is. No line means that Foxcult
   draws without one.
4. **Sound.** Play the video at
   `https://commons.wikimedia.org/wiki/File:Big_Buck_Bunny_4K.webm`. Expect sound from your speakers
   and **♪** on the tab. Click it: silence. Click it again: sound.
5. **Fullscreen.** On the same video press its fullscreen button. Expect it on the whole screen with
   the site's name for a moment, no stutter, and Escape to bring the window back where it was. Repeat
   on an external monitor if you use one.
6. **Screen stays on.** Let the video play for longer than your idle timeout without touching
   anything. The screen should not lock. Pause it, and the screen locks as usual.
7. **Certificate and location.** Open `https://expired.badssl.com`: expect the warning. Open
   `https://permission.site`, click **Location** and refuse: the button turns red.
8. **Add-ons on your screen.** Add uBlock Origin and Bitwarden from **☰** → **Add-ons** → **Find
   add-ons**. Both popups should be whole and readable beside their buttons, also in a narrow tiled
   window.
9. **The same after a restart.** Close Foxcult, start it, and repeat 3 to 5 and 8.
