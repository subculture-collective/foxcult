// Tell the host each tab's back and forward history, which it saves so that the next launch can
// reopen the tabs. EmbedLite keeps a tab's history itself only until a restored tab first loads.
import { tell } from "chrome://foxcult/content/Extensions.sys.mjs";

const { NOTIFY_LOCATION, NOTIFY_STATE_WINDOW } = Ci.nsIWebProgress;
const { STATE_STOP, STATE_IS_WINDOW } = Ci.nsIWebProgressListener;
const TABS = "browser[embedlite-tab]";
const watching = new WeakMap();

function report(browser) {
  const tab = Number(browser.getAttribute("embedlite-tab"));
  const history = browser.browsingContext?.sessionHistory;
  if (!tab || !browser.isConnected || !history?.count) {
    return;
  }
  const entries = [];
  for (let index = 0; index < history.count; index++) {
    const { URI, title } = history.getEntryAtIndex(index);
    entries.push({ url: URI.spec, title });
  }
  tell("history", { tab, history: entries, index: history.index });
}

function watch(browser) {
  if (watching.has(browser)) {
    return;
  }
  // Gecko may change the history after it reports the new address, so look once it has.
  const later = () => Services.tm.dispatchToMainThread(() => report(browser));
  const listener = {
    QueryInterface: ChromeUtils.generateQI(["nsIWebProgressListener", "nsISupportsWeakReference"]),
    onLocationChange(progress) {
      if (progress.isTopLevel) {
        later();
      }
    },
    onStateChange(progress, request, flags) {
      if (progress.isTopLevel && flags & STATE_STOP && flags & STATE_IS_WINDOW) {
        later();
      }
    },
  };
  watching.set(browser, listener); // The browser only keeps a weak reference.
  browser.addProgressListener(listener, NOTIFY_LOCATION | NOTIFY_STATE_WINDOW);
  browser.addEventListener("pagetitlechanged", later);
  later(); // It may have loaded already.
}

const callbacks = [watch];
// Calls back for each tab's browser and for every later one, maybe more than once.
export function eachBrowser(callback) {
  callbacks.push(callback);
  Services.wm.getMostRecentWindow("embedlite:browser")?.document.querySelectorAll(TABS)
    .forEach(browser => callback(browser));
}

const windows = new WeakSet();
function start(window) {
  if (!window || windows.has(window)) {
    return;
  }
  windows.add(window);
  const stack = window.document.getElementById("browser-stack");
  const added = browser => callbacks.forEach(callback => callback(browser));
  stack.querySelectorAll(TABS).forEach(added);
  new window.MutationObserver(records => {
    for (const { addedNodes } of records) {
      for (const node of addedNodes) {
        if (node.matches?.(TABS)) {
          added(node);
        }
      }
    }
  }).observe(stack, { childList: true, subtree: true });
}

// The window is still loading when EmbedLite imports this module. Extensions.sys.mjs announces it
// again once add-ons have started.
Services.tm.dispatchToMainThread(() => start(Services.wm.getMostRecentWindow("embedlite:browser")));
Services.obs.addObserver(start, "browser-delayed-startup-finished");
