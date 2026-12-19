"use strict";

const { BrowserActionBase } = ChromeUtils.importESModule(
  "resource://gre/modules/ExtensionActions.sys.mjs");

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
  updateOnChange() {
    const tab = this.activeTab;
    const { title, badgeText, enabled } = tab ? this.getContextData(tab) : this.globals;
    tellHost("action", { id: this.extension.id, title, badge: badgeText, enabled });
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
