"use strict";
// Teach Gecko's WebExtension code which of EmbedLite's windows and browsers are tabs.
// Gecko's own adapters live in browser/ and mobile/ and expect those interfaces.

var { actions, closePopup, tell: tellHost, triggerAction } =
  ChromeUtils.importESModule("chrome://foxcult/content/Extensions.sys.mjs");
// Gecko's own scripts define this too, but may load later.
var { ExtensionParent } = ChromeUtils.importESModule("resource://gre/modules/ExtensionParent.sys.mjs");
var { ExtensionError, DefaultWeakMap } = ExtensionUtils;

const PROGRESS = Ci.nsIWebProgress.NOTIFY_STATE_NETWORK | Ci.nsIWebProgress.NOTIFY_LOCATION;
const TABS = "browser[embedlite-tab]";

class NativeTab {
  constructor(browser) {
    this.browser = browser;
    this.id = Number(browser.getAttribute("embedlite-tab")); // Also the host's ID.
  }
  get linkedBrowser() {
    return this.browser;
  }
  get window() {
    return this.browser.documentGlobal;
  }
  get selected() {
    return this.browser.getAttribute("primary") === "true";
  }
  get userContextId() {
    return Number(this.browser.getAttribute("usercontextid")) || 0;
  }
}

const nativeTabs = new DefaultWeakMap(browser => new NativeTab(browser));
const tabsIn = window =>
  Array.from(window.document.querySelectorAll(TABS), browser => nativeTabs.get(browser));

// Forwards progress from one browser to a listener that expects the browser first.
class ProgressForwarder {
  QueryInterface = ChromeUtils.generateQI(["nsIWebProgressListener", "nsISupportsWeakReference"]);
  constructor(browser, listener) {
    this.browser = browser;
    this.listener = listener;
    browser.addProgressListener(this, PROGRESS);
  }
  stop() {
    if (this.browser.isConnected) {
      this.browser.removeProgressListener(this);
    }
  }
  onStateChange(...args) {
    this.listener.onStateChange?.(this.browser, ...args);
  }
  onLocationChange(...args) {
    this.listener.onLocationChange?.(this.browser, ...args);
  }
}

class WindowTracker extends WindowTrackerBase {
  #progress = new DefaultWeakMap(() => new Map()); // window => listener => forwarders

  isBrowserWindow(window) {
    return window.document.documentElement.getAttribute("windowtype") === "embedlite:browser";
  }
  get topWindow() {
    return Services.wm.getMostRecentWindow("embedlite:browser");
  }
  get topNonPBWindow() {
    return this.topWindow;
  }
  addProgressListener(window, listener) {
    tabTracker.watch(window);
    this.#progress.get(window).set(listener, new Map(tabsIn(window).map(
      ({ browser }) => [browser, new ProgressForwarder(browser, listener)])));
  }
  removeProgressListener(window, listener) {
    this.#progress.get(window).get(listener)?.forEach(forwarder => forwarder.stop());
    this.#progress.get(window).delete(listener);
  }
  tabAdded(window, browser) {
    for (const [listener, forwarders] of this.#progress.get(window)) {
      forwarders.set(browser, new ProgressForwarder(browser, listener));
    }
  }
  tabRemoved(window, browser) {
    for (const forwarders of this.#progress.get(window).values()) {
      forwarders.delete(browser);
    }
  }
}

class TabTracker extends TabTrackerBase {
  #watched = new WeakSet();

  init() {
    this.initialized = true;
    windowTracker.addOpenListener(window => this.watch(window));
    for (const window of windowTracker.browserWindows()) {
      this.watch(window);
    }
  }
  watch(window) {
    if (this.#watched.has(window)) {
      return;
    }
    this.#watched.add(window);
    // Firefox's menus look here for a tab.
    window.gBrowser = { getTabForBrowser: browser => this.getTabForBrowser(browser) };
    // Without this an add-on with a shortcut for a sidebar, such as Bitwarden, fails to start.
    window.SidebarController = { updateShortcut() {} };
    const tabs = nodes => Array.from(nodes).filter(node => node.matches?.(TABS));
    new window.MutationObserver(records => {
      for (const { type, target, addedNodes, removedNodes } of records) {
        if (type === "attributes") {
          const nativeTab = nativeTabs.get(target);
          if (target.matches(TABS) && nativeTab.selected) {
            this.emit("tab-activated", { nativeTab });
          }
          continue;
        }
        for (const browser of tabs(addedNodes)) {
          ExtensionParent.apiManager.emit("extension-browser-inserted", browser);
          windowTracker.tabAdded(window, browser);
          this.emit("tab-created", { nativeTab: nativeTabs.get(browser) });
        }
        for (const browser of tabs(removedNodes)) {
          windowTracker.tabRemoved(window, browser);
          this.emit("tab-removed", { nativeTab: nativeTabs.get(browser),
                                     windowId: windowTracker.getId(window) });
        }
      }
    }).observe(window.document.getElementById("browser-stack"),
               { childList: true, subtree: true, attributeFilter: ["primary"] });
  }
  getId(nativeTab) {
    return nativeTab.id;
  }
  getTab(id, missing = undefined) {
    for (const window of windowTracker.browserWindows()) {
      const found = tabsIn(window).find(nativeTab => nativeTab.id === id);
      if (found) {
        return found;
      }
    }
    if (missing !== undefined) {
      return missing;
    }
    throw new ExtensionError(`Invalid tab ID: ${id}`);
  }
  getTabForBrowser(browser) {
    return browser.matches(TABS) && browser.documentGlobal &&
      windowTracker.isBrowserWindow(browser.documentGlobal) ? nativeTabs.get(browser) : null;
  }
  getBrowserData(browser) {
    const window = browser.documentGlobal;
    return {
      tabId: this.getTabForBrowser(browser)?.id ?? -1,
      windowId: window && windowTracker.isBrowserWindow(window) ? windowTracker.getId(window) : -1,
    };
  }
  get activeTab() {
    const window = windowTracker.topWindow;
    return window ? tabsIn(window).find(nativeTab => nativeTab.selected) ?? null : null;
  }
  // The host owns tab creation, so ask it and wait for the new browser. Wait for its first page
  // too, usually about:blank. That load could replace one that starts before it is done.
  async open(details) {
    const created = new Promise(resolve => this.once("tab-created", (_, event) => resolve(event)));
    tellHost("open", details);
    const { nativeTab } = await created;
    this.addTabReadyBlocker(nativeTab);
    await this.awaitTabReady(nativeTab);
    return nativeTab;
  }
}

const windowTracker = new WindowTracker();
const tabTracker = new TabTracker();
tabTracker.on("tab-activated", () => closePopup());

class Tab extends TabBase {
  get browser() { return this.nativeTab.browser; }
  get window() { return this.nativeTab.window; }
  get windowId() { return windowTracker.getId(this.window); }
  get index() { return tabsIn(this.window).indexOf(this.nativeTab); }
  get active() { return this.nativeTab.selected; }
  get highlighted() { return this.active; }
  get status() { return this.browser.webProgress?.isLoadingDocument ? "loading" : "complete"; }
  get cookieStoreId() { return getCookieStoreIdForTab(this, this.nativeTab); }
  get incognito() { return false; }
  get width() { return this.browser.clientWidth; }
  get height() { return this.browser.clientHeight; }
  // Not supported by the test host.
  get _favIconUrl() { return undefined; }
  get openerTabId() { return undefined; }
  get lastAccessed() { return undefined; }
  get attention() { return false; }
  get audible() { return false; }
  get autoDiscardable() { return true; }
  get discarded() { return false; }
  get groupId() { return -1; }
  get hidden() { return false; }
  get isArticle() { return false; }
  get isInReaderMode() { return false; }
  get mutedInfo() { return { muted: false }; }
  get pinned() { return false; }
  get sharingState() { return { screen: undefined, microphone: false, camera: false }; }
  get splitViewId() { return -1; }
  get successorTabId() { return -1; }
}

class Window extends WindowBase {
  get type() { return "normal"; }
  get focused() { return this.window.document.hasFocus(); }
  get isLastFocused() { return this.window === windowTracker.topWindow; }
  get top() { return this.window.screenY; }
  get left() { return this.window.screenX; }
  get width() { return this.window.outerWidth; }
  get height() { return this.window.outerHeight; }
  get incognito() { return false; }
  get alwaysOnTop() { return false; }
  get state() { return "normal"; }
  *getTabs() {
    for (const nativeTab of tabsIn(this.window)) {
      yield this.extension.tabManager.getWrapper(nativeTab);
    }
  }
  get activeTab() {
    return Array.from(this.getTabs()).find(tab => tab.active);
  }
  *getHighlightedTabs() {
    if (this.activeTab) {
      yield this.activeTab;
    }
  }
  getTabAtIndex(index) {
    return Array.from(this.getTabs())[index];
  }
}

class TabManager extends TabManagerBase {
  get(id, missing = undefined) {
    const nativeTab = tabTracker.getTab(id, missing);
    return nativeTab ? this.getWrapper(nativeTab) : missing;
  }
  canAccessTab() {
    return true;
  }
  wrapTab(nativeTab) {
    return new Tab(this.extension, nativeTab, nativeTab.id);
  }
}

class WindowManager extends WindowManagerBase {
  get(id, context) {
    return this.getWrapper(windowTracker.getWindow(id, context));
  }
  *getAll(context) {
    for (const window of windowTracker.browserWindows()) {
      if (this.canAccessWindow(window, context)) {
        yield this.getWrapper(window);
      }
    }
  }
  wrapWindow(window) {
    return new Window(this.extension, window, windowTracker.getId(window));
  }
}

// The only way an extension gets a tab, also when it asks for a window.
async function createTab(context, { active, cookieStoreId, url }) {
  const target = url === null ? "about:blank" : context.uri.resolve(url);
  if (!context.checkLoadURL(target, { dontReportErrors: true })) {
    throw new ExtensionError(`Illegal URL: ${target}`);
  }
  const container = cookieStoreId
    ? getUserContextIdForCookieStoreId(context.extension, cookieStoreId, false) : 0;
  const nativeTab = await tabTracker.open({ active: active !== false, container });
  nativeTab.browser.fixupAndLoadURIString(target, { triggeringPrincipal: context.principal });
  tabTracker.addTabReadyBlocker(nativeTab);
  return nativeTab;
}

Object.assign(global, { createTab, tabTracker, windowTracker });
// Firefox's shortcuts and menus use these.
Object.assign(global, {
  makeWidgetId: ExtensionCommon.makeWidgetId,
  clickModifiersFromEvent: () => [],
  browserActionFor: ({ id }) => ({ triggerAction: () => triggerAction(id) }),
});

extensions.on("startup", (type, extension) => {
  ExtensionCommon.defineLazyGetter(extension, "tabManager", () => new TabManager(extension));
  ExtensionCommon.defineLazyGetter(extension, "windowManager",
                                   () => new WindowManager(extension));
});

global.openOptionsPage = extension =>
  tabTracker.open({ url: extension.optionsPageProperties.page, active: true, container: 0 });
