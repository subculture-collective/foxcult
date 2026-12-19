"use strict";

extensions.registerModules({
  tabs: {
    url: "chrome://foxcult/content/ext-c-tabs.js",
    scopes: ["addon_child"],
    paths: [["tabs"]],
  },
});
