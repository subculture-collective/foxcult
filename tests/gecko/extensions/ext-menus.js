"use strict";
/* global menuTracker */
// Firefox's menus. It also watches Firefox's own bookmark, tab and tools menus, which do not exist
// here, so listen only for the page's menu.
Services.scriptloader.loadSubScript("chrome://foxcult/content/firefox-menus.js", this);
Object.assign(menuTracker, {
  register() {
    Services.obs.addObserver(this, "on-build-contextmenu");
  },
  unregister() {
    Services.obs.removeObserver(this, "on-build-contextmenu");
  },
});
