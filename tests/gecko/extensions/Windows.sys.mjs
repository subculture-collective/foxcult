// Windows that pages open, such as a sign-in. Foxcult shows them as tabs. A page knows such a window,
// and the window knows the page, which a link in a new tab does not.
import { tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { isWeb } from "chrome://foxcult/content/Links.sys.mjs";
import { ask, siteOf } from "chrome://foxcult/content/Questions.sys.mjs";
import { eachBrowser } from "chrome://foxcult/content/Session.sys.mjs";

const { ALLOW_ACTION, DENY_ACTION } = Ci.nsIPermissionManager;
const tabOf = browser => Number(browser.getAttribute("embedlite-tab"));

// How many blocked windows of each page were looked at.
const seen = new WeakMap();
// Tabs whose user is being asked about one. Their page cannot pile up more.
const asking = new WeakSet();

// Gecko blocks a window that a page opens without a click or a key.
async function blocked(browser) {
  const blocker = browser.popupAndRedirectBlocker;
  for (const { browsingContext, innerWindowId, popupWindowURISpec: url,
               reportIndex } of await blocker.getBlockedPopups()) {
    const page = browsingContext.currentWindowGlobal;
    if (page?.innerWindowId !== innerWindowId || reportIndex < (seen.get(page) ?? 0)) {
      continue;
    }
    seen.set(page, reportIndex + 1);
    // Like Firefox, a frame's window counts as the page's.
    const principal = browser.contentPrincipal;
    const site = siteOf(principal);
    if (!site || asking.has(browser) ||
        Services.perms.testExactPermissionFromPrincipal(principal, "popup") === DENY_ACTION) {
      continue;
    }
    const host = isWeb(url) ? Services.io.newURI(url).displayHostPort : "";
    asking.add(browser);
    ask(browser, { kind: "window", site, url, host }, ({ yes, remember }) => {
      asking.delete(browser);
      if (remember) {
        Services.perms.addFromPrincipal(principal, "popup", yes ? ALLOW_ACTION : DENY_ACTION);
      }
      if (yes) {
        blocker.unblockPopup(browsingContext, innerWindowId, reportIndex);
      }
    });
  }
}

const watching = new WeakSet();
eachBrowser(browser => {
  if (watching.has(browser)) {
    return;
  }
  watching.add(browser);
  const opener = browser.browsingContext?.opener?.top.embedderElement;
  if (opener) {
    tell("opener", { tab: tabOf(browser), opener: tabOf(opener) });
  }
  // A page wants its window in front again, for example after a second click on "Sign in". Gecko
  // would only move the keyboard there, below the page that the user sees.
  browser.addEventListener("framefocusrequested", event => {
    if (!browser.hasAttribute("primary")) {
      event.preventDefault();
      tell("raise", { tab: tabOf(browser) });
    }
  });
  browser.addEventListener("DOMUpdateBlockedPopups", () => blocked(browser));
});
