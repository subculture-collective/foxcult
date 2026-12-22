// What programs do with the tabs that the user grants them, see the host's src/agents.h. The host
// checks who may do what and sends commands with a number, and each gets one answer with it.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { open } from "chrome://foxcult/content/Links.sys.mjs";
import { clearTimeout, setTimeout } from "resource://gre/modules/Timer.sys.mjs";

const window = () => Services.wm.getMostRecentWindow("embedlite:browser");
const find = tab => window().document.querySelector(`browser[embedlite-tab="${Number(tab)}"]`);
const documentOf = browser => browser?.browsingContext?.currentWindowGlobal?.innerWindowId;
const state = browser => ({
  url: browser.currentURI.spec, title: browser.contentTitle, document: documentOf(browser),
});

// Gecko holds its progress listeners weakly.
const waiting = new Set();

// Resolves when the tab has its next document, or when it is clear that none comes: a download,
// an empty answer or a load that was stopped.
function arrival(browser) {
  const { webProgress } = browser.browsingContext;
  return new Promise(resolve => {
    let later;
    const done = () => {
      clearTimeout(later);
      clearTimeout(limit);
      waiting.delete(listener);
      try {
        webProgress.removeProgressListener(listener);
      } catch {} // The tab is gone.
      resolve();
    };
    const { STATE_STOP, STATE_IS_NETWORK } = Ci.nsIWebProgressListener;
    const listener = {
      QueryInterface: ChromeUtils.generateQI(["nsIWebProgressListener", "nsISupportsWeakReference"]),
      onLocationChange(progress, request, location) {
        if (progress.isTopLevel && location.spec !== "about:blank") {
          done();
        }
      },
      onStateChange(progress, request, flags) {
        if (progress.isTopLevel && flags & STATE_STOP && flags & STATE_IS_NETWORK) {
          // Also the load that a new one replaces stops.
          later = setTimeout(() => webProgress.isLoadingDocument || done(), 200);
        }
      },
    };
    // The host stops waiting much earlier.
    const limit = setTimeout(done, 60000);
    waiting.add(listener);
    webProgress.addProgressListener(listener, Ci.nsIWebProgress.NOTIFY_LOCATION
                                              | Ci.nsIWebProgress.NOTIFY_STATE_NETWORK);
  });
}

const actions = {
  tabs({ tabs }) {
    return { documents: Object.fromEntries(tabs.map(tab => [tab, documentOf(find(tab))])) };
  },

  async open({ url, container }) {
    // As a link without a page behind it, so without a referrer and behind the current tab.
    const browser = open({ browser: { documentGlobal: window() } }, url, { container });
    const tab = Number(browser.getAttribute("embedlite-tab"));
    await arrival(browser);
    return { tab, ...state(browser) };
  },

  // For focus. A tab that was restored gets its page only now.
  async look({ tab, restored }) {
    const browser = find(tab);
    if (restored && browser.currentURI.spec === "about:blank") {
      await arrival(browser);
    }
    return state(browser);
  },

  async navigate({ what, tab, url, document }) {
    const browser = find(tab);
    if (document !== undefined && documentOf(browser) !== document) {
      return { error: "stale" };
    }
    const context = browser.browsingContext;
    if (what === "back" && !browser.canGoBack || what === "forward" && !browser.canGoForward) {
      return state(browser);
    }
    const arrives = arrival(browser);
    if (what === "go") {
      const { userContextId } = context.originAttributes;
      context.loadURI(Services.io.newURI(url), {
        triggeringPrincipal: Services.scriptSecurityManager.createNullPrincipal({ userContextId }),
      });
    } else if (what === "back") {
      context.goBack(undefined, false, true);
    } else if (what === "forward") {
      context.goForward(undefined, false, true);
    } else {
      context.reload(Ci.nsIWebNavigation.LOAD_FLAGS_NONE);
    }
    await arrives;
    return state(browser);
  },
};

commands.agent = async command => {
  const { number, what } = command;
  try {
    const action = actions[what] ?? actions.navigate;
    tell("agent", { number, ...await action(command) });
  } catch (error) {
    console.error(error);
    tell("agent", { number, error: "failed" });
  }
};
