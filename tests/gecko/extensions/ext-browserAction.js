"use strict";

const { BrowserActionBase } = ChromeUtils.importESModule(
  "resource://gre/modules/ExtensionActions.sys.mjs");

var { IconDetails } = ExtensionParent; // Firefox's menus declare it too.

// Draw an icon here, so that the host never handles an image file from an extension.
const drawnIcons = new DefaultWeakMap(async icons => {
  const { document } = windowTracker.topWindow;
  const create = name => document.createElementNS("http://www.w3.org/1999/xhtml", name);
  const image = create("img");
  for (const { icon } of [IconDetails.getPreferredIcon(icons, null, 32),
                          { icon: IconDetails.DEFAULT_ICON }]) {
    image.src = icon.light ?? icon;
    try {
      await image.decode();
      break;
    } catch {} // Not an image. Draw the general one.
  }
  const canvas = create("canvas");
  canvas.width = canvas.height = 32;
  canvas.getContext("2d").drawImage(image, 0, 0, 32, 32);
  return canvas.toDataURL();
});
const hex = ([red, green, blue, alpha]) =>
  "#" + [alpha, red, green, blue].map(part => part.toString(16).padStart(2, "0")).join("");

// Values an extension set for one tab or window. They are cleared when the tab navigates.
class TabContext extends EventEmitter {
  #data = new WeakMap();
  constructor(defaults) {
    super();
    this.defaults = defaults;
    windowTracker.addListener("progress", this);
    tabTracker.on("tab-activated", this.activated);
  }
  activated = (type, { nativeTab }) => this.emit("tab-select", nativeTab);
  onLocationChange(browser, webProgress, request, uri, flags) {
    if (webProgress.isTopLevel) {
      this.emit("location-change", tabTracker.getTabForBrowser(browser),
                !(flags & Ci.nsIWebProgressListener.LOCATION_CHANGE_SAME_DOCUMENT));
    }
  }
  get(target) {
    if (!this.#data.has(target)) {
      this.#data.set(target, Object.create(this.defaults()));
    }
    return this.#data.get(target);
  }
  clear(target) {
    this.#data.delete(target);
  }
  shutdown() {
    windowTracker.removeListener("progress", this);
    tabTracker.off("tab-activated", this.activated);
  }
}

class BrowserAction extends BrowserActionBase {
  constructor(extension, api) {
    super(new TabContext(() => this.globals), extension);
    this.clicked = tab => api.emit("click", tab);
  }
  get activeTab() {
    return tabTracker.activeTab;
  }
  async updateOnChange() {
    const current = () => this.getContextData(this.activeTab);
    const { icon } = current();
    const drawn = await drawnIcons.get(icon ?? this.defaults.icon);
    const values = current();
    // A newer change tells the host itself.
    if (values.icon !== icon || !actions.has(this.extension.id)) {
      return;
    }
    tellHost("action", {
      id: this.extension.id, title: values.title, enabled: values.enabled, icon: drawn,
      badge: values.badgeText, badgeColor: hex(values.badgeBackgroundColor),
      badgeTextColor: hex(this.getTextColor(values)),
    });
  }
  getTab(id) {
    return tabTracker.getTab(id);
  }
  getWindow(id) {
    return windowTracker.getWindow(id);
  }
  dispatchClick(tab) {
    this.clicked(tab);
  }
  isPanelShownBlockingOpenPopup() {
    return false;
  }
}

this.browserAction = class extends ExtensionAPIPersistent {
  async onManifestEntry() {
    this.action = new BrowserAction(this.extension, this);
    await this.action.loadIconData();
    actions.set(this.extension.id, this.action);
    this.action.updateOnChange();
  }
  onShutdown() {
    this.action.onShutdown();
    actions.delete(this.extension.id);
    closePopup(this.extension.id);
    tellHost("action", { id: this.extension.id }); // The next version may have no button.
  }
  PERSISTENT_EVENTS = {
    onClicked({ fire }) {
      const listener = (type, tab) => fire.sync(this.extension.tabManager.convert(tab));
      this.on("click", listener);
      return {
        unregister: () => this.off("click", listener),
        convert(newFire) {
          fire = newFire;
        },
      };
    },
  };
  getAPI(context) {
    return {
      [context.extension.manifestVersion < 3 ? "browserAction" : "action"]: {
        ...this.action.api(context),
        onClicked: new EventManager({
          context,
          module: "browserAction",
          event: "onClicked",
          inputHandling: true,
          extensionApi: this,
        }).api(),
        onUserSettingsChanged: new EventManager({
          context,
          name: "browserAction.onUserSettingsChanged",
          register: () => () => {},
        }).api(),
        getUserSettings: () => ({}),
        openPopup() {
          throw new ExtensionError("openPopup is not supported");
        },
      },
    };
  }
};
