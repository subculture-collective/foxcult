"use strict";

// Foxcult has one window. An extension that asks for another one gets tabs in it.
this.windows = class extends ExtensionAPIPersistent {
  PERSISTENT_EVENTS = {
    onFocusChanged({ fire }) {
      const changed = ({ type }) => fire.async(type === "activate"
        ? windowTracker.getId(windowTracker.topWindow) : WindowBase.WINDOW_ID_NONE);
      windowTracker.addListener("activate", changed);
      windowTracker.addListener("deactivate", changed);
      return {
        unregister() {
          windowTracker.removeListener("activate", changed);
          windowTracker.removeListener("deactivate", changed);
        },
        convert(newFire) {
          fire = newFire;
        },
      };
    },
  };
  getAPI(context) {
    const { windowManager } = context.extension;
    const never = name => new EventManager({
      context, name: `windows.${name}`, register: () => () => {},
    }).api();
    const current = getInfo => windowManager.convert(windowTracker.topWindow, getInfo);
    return {
      windows: {
        onCreated: never("onCreated"),
        onRemoved: never("onRemoved"),
        onFocusChanged: new EventManager({
          context, module: "windows", event: "onFocusChanged", extensionApi: this,
        }).api(),
        async get(id, getInfo) {
          return windowManager.get(id, context).convert(getInfo);
        },
        async getCurrent(getInfo) {
          return current(getInfo);
        },
        async getLastFocused(getInfo) {
          return current(getInfo);
        },
        async getAll(getInfo) {
          const { windowTypes } = getInfo ?? {};
          return !windowTypes || windowTypes.includes("normal") ? [current(getInfo)] : [];
        },
        async create({ cookieStoreId, incognito, tabId, url }) {
          if (incognito || tabId !== null) {
            throw new ExtensionError("Only new, ordinary tabs are supported");
          }
          for (const each of [url].flat()) {
            await createTab(context, { cookieStoreId, url: each });
          }
          return current({ populate: true });
        },
        // Size, position and focus belong to the window manager.
        async update(id) {
          return windowManager.get(id, context).convert();
        },
        async remove() {
          throw new ExtensionError("An extension may not close the window");
        },
      },
    };
  }
};
