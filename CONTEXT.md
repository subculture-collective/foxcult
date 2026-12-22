# Foxcult

Foxcult is a planned Qt/QML browser for Omarchy that embeds Gecko. These terms
distinguish what the user sees from the browser state the engine owns.

## Language

**Host window** means the single Qt window Hyprland manages for Foxcult.
It contains QML controls and displays pages.

**Hosted window** means the Firefox window running inside the comparison
prototype’s Wayland compositor. Embedded Gecko has no such window.

**Space** means a named group of tabs in Foxcult. Each Space maps to one
container in the same profile. Switching Spaces changes which tabs
Foxcult presents.

**Container** means the Gecko identity that separates a Space’s site logins.
A container is not an independent browser profile. History and installed
extensions are shared.

**Grant** means what the user lets one program see: a single tab, or all tabs of
one Space. It ends with that program and is never saved.

## Example

**User** — If I open the same site in Work and Personal, can I stay signed in
to two different accounts?

**Developer** — Yes. Each Space opens the site in its own container. Both
visits can appear in the same history, and the same add-ons are available in
both Spaces.
