"use strict";

this.tabs = class extends ExtensionAPIPersistent {
  #on(event, convert) {
    return ({ fire }) => {
      const listener = (type, details) => fire.async(...convert(details));
      tabTracker.on(event, listener);
      return {
        unregister: () => tabTracker.off(event, listener),
        convert(newFire) {
          fire = newFire;
        },
      };
    };
  }

  PERSISTENT_EVENTS = {
    onActivated: this.#on("tab-activated", ({ nativeTab }) =>
      [{ tabId: nativeTab.id, windowId: windowTracker.getId(nativeTab.window) }]),
    onCreated: this.#on("tab-created", ({ nativeTab }) =>
      [this.extension.tabManager.convert(nativeTab)]),
    onRemoved: this.#on("tab-removed", ({ nativeTab, windowId }) =>
      [nativeTab.id, { windowId, isWindowClosing: false }]),
    onUpdated({ fire }) {
      const send = (browser, change) => {
        const nativeTab = tabTracker.getTabForBrowser(browser);
        if (!nativeTab) {
          return;
        }
        const tab = this.extension.tabManager.getWrapper(nativeTab);
        if (!tab.hasTabPermission) {
          delete change.url;
          delete change.title;
        }
        if (Object.keys(change).length) {
          fire.async(tab.id, change, tab.convert());
        }
      };
      const status = ({ browser, status, url }) => send(browser, url ? { status, url } : { status });
      const title = ({ target }) => send(target, { title: target.contentTitle });
      windowTracker.addListener("status", status);
      windowTracker.addListener("pagetitlechanged", title);
      return {
        unregister() {
          windowTracker.removeListener("status", status);
          windowTracker.removeListener("pagetitlechanged", title);
        },
        convert(newFire) {
          fire = newFire;
        },
      };
    },
  };

  getAPI(context) {
    const { tabManager } = context.extension;
    const wrapped = id => id === null ? tabManager.getWrapper(tabTracker.activeTab)
                                      : tabManager.get(id);
    const ready = async id => {
      const tab = wrapped(id);
      await tabTracker.awaitTabReady(tab.nativeTab);
      return tab;
    };
    const resolve = url => {
      const resolved = context.uri.resolve(url);
      if (!context.checkLoadURL(resolved, { dontReportErrors: true })) {
        throw new ExtensionError(`Illegal URL: ${resolved}`);
      }
      return resolved;
    };
    const load = (tab, url) => tab.browser.fixupAndLoadURIString(url, {
      triggeringPrincipal: context.principal,
    });
    const event = name => new EventManager({
      context, module: "tabs", event: name, extensionApi: this,
    }).api();
    const never = name => new EventManager({
      context, name: `tabs.${name}`, register: () => () => {},
    }).api();

    return {
      tabs: {
        onActivated: event("onActivated"),
        onCreated: event("onCreated"),
        onRemoved: event("onRemoved"),
        onUpdated: event("onUpdated"),
        onAttached: never("onAttached"),
        onDetached: never("onDetached"),
        onHighlighted: never("onHighlighted"),
        onMoved: never("onMoved"),
        onReplaced: never("onReplaced"),

        async get(id) {
          return tabManager.get(id).convert();
        },
        async getCurrent() {
          return context.tabId > 0 ? tabManager.get(context.tabId).convert() : undefined;
        },
        async query(query) {
          return Array.from(tabManager.query(query, context), tab => tab.convert());
        },
        async create({ active, cookieStoreId, url }) {
          const target = url === null ? "about:blank" : resolve(url);
          const container = cookieStoreId
            ? getUserContextIdForCookieStoreId(context.extension, cookieStoreId, false) : 0;
          const nativeTab = await tabTracker.open({ active: active !== false, container });
          load(nativeTab, target);
          tabTracker.addTabReadyBlocker(nativeTab);
          return tabManager.convert(nativeTab);
        },
        async update(id, { active, url }) {
          const tab = wrapped(id);
          if (url !== null) {
            load(tab, resolve(url));
          }
          if (active) {
            tellHost("select", { tab: tab.id });
          }
          return tab.convert();
        },
        async remove(ids) {
          for (const id of [ids].flat()) {
            tellHost("close", { tab: tabManager.get(id).id });
          }
        },
        async reload(id, options) {
          wrapped(id).browser.reloadWithFlags(
            options?.bypassCache ? Ci.nsIWebNavigation.LOAD_FLAGS_BYPASS_CACHE
                                 : Ci.nsIWebNavigation.LOAD_FLAGS_NONE);
        },
        async goBack(id) {
          wrapped(id).browser.goBack(false);
        },
        async goForward(id) {
          wrapped(id).browser.goForward(false);
        },
        async executeScript(id, details) {
          return (await ready(id)).executeScript(context, details);
        },
        async insertCSS(id, details) {
          return (await ready(id)).insertCSS(context, details);
        },
        async removeCSS(id, details) {
          return (await ready(id)).removeCSS(context, details);
        },
        async detectLanguage(id) {
          return (await (await ready(id)).queryContent("DetectLanguage", {}))[0];
        },
        async captureTab(id, options) {
          const tab = await ready(id);
          return tab.capture(context, tab.browser.fullZoom, options);
        },
        async captureVisibleTab(windowId, options) {
          const tab = await ready(null);
          if (!context.extension.hasPermission("<all_urls>") && !tab.hasActiveTabPermission) {
            throw new ExtensionError("Missing activeTab permission");
          }
          return tab.capture(context, tab.browser.fullZoom, options);
        },
      },
    };
  }
};
