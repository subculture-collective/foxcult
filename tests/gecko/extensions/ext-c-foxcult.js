"use strict";

extensions.registerModules({
  menusInternal: {
    url: "chrome://foxcult/content/ext-c-menus.js",
    scopes: ["addon_child"],
    paths: [["contextMenus"], ["menus"]],
  },
  menusChild: {
    url: "chrome://foxcult/content/ext-menus-child.js",
    scopes: ["addon_child"],
    paths: [["menus"]],
  },
  tabs: {
    url: "chrome://foxcult/content/ext-c-tabs.js",
    scopes: ["addon_child"],
    paths: [["tabs"]],
  },
});
