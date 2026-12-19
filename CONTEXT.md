# Foxcult

Foxcult is a planned Qt/QML application that gives stock Firefox an
Omarchy-style interface. These terms distinguish what the user sees from the
browser state Firefox owns.

## Language

**Host window** means the single Qt window Hyprland manages for Foxcult.
It contains QML controls and displays the hosted Firefox window.

**Hosted window** means the Firefox window running inside the host’s Wayland
compositor. It owns many Firefox tabs and displays the active one.

**Space** means a named group of tabs in Foxcult. Each Space maps to one
Firefox container in the same profile. Switching Spaces changes which tabs
Foxcult presents.

**Container** means the Firefox identity that separates a Space’s site logins.
A container is not an independent browser profile. History and installed
extensions are shared.

## Example

**User** — If I open the same site in Work and Personal, can I stay signed in
to two different accounts?

**Developer** — Yes. Each Space opens the site in its own container. Both
visits can appear in the same history, and the same add-ons are available in
both Spaces.
