// Opens links in new tabs, for the page's menu and for a click with the middle button, Ctrl or Shift.
const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  BrowserUtils: "resource://gre/modules/BrowserUtils.sys.mjs",
  E10SUtils: "resource://gre/modules/E10SUtils.sys.mjs",
});

export const isWeb = url => /^https?:/i.test(url);
export const referrer = info => lazy.E10SUtils.deserializeReferrerInfo(info);

// The tab of a page or frame, its container, and the principal to open its links with.
export function source(page) {
  const browser = page.rootFrameLoader?.ownerElement;
  const originAttributes = browser?.browsingContext.originAttributes;
  // The PDF viewer has its own principal, which the site's address does not.
  const pdf = page.documentPrincipal.originNoSuffix === "resource://pdf.js";
  return browser && {
    browser, page, pdf,
    container: originAttributes.userContextId,
    principal: pdf ? Services.scriptSecurityManager.createContentPrincipal(
      page.documentURI, originAttributes) : page.documentPrincipal,
  };
}

// Opens an address as a link of the clicked page, so that its server gets the same cookies and
// referrer as after a click on it. A tab in another container is told nothing about the page.
export function open(clicked, url, { principal = clicked.principal, referrerInfo = null,
                                     container = clicked.container, active = false } = {}) {
  if (!isWeb(url)) {
    return;
  }
  const inside = container === clicked.container;
  const { scriptSecurityManager } = Services;
  return clicked.browser.documentGlobal.browserDOMWindow.openURIInFrame(Services.io.newURI(url), {
    QueryInterface: ChromeUtils.generateQI(["nsIOpenURIInFrameParams"]),
    openWindowInfo: null,
    isPrivate: false,
    policyContainer: null,
    openerBrowser: inside ? clicked.browser : null,
    referrerInfo: inside ? referrerInfo : null,
    // The patched EmbedLite opens the tab in this principal's container.
    triggeringPrincipal: principal?.isContentPrincipal
      ? scriptSecurityManager.principalWithOA(principal, { userContextId: container })
      : scriptSecurityManager.createNullPrincipal({ userContextId: container }),
  }, active ? Ci.nsIBrowserDOMWindow.OPEN_NEWTAB_FOREGROUND
            : Ci.nsIBrowserDOMWindow.OPEN_NEWTAB_BACKGROUND, 0, "");
}

// Gecko leaves these clicks to the browser. Its child from Firefox lets a script open one link for
// each real click, and leaves a click alone that the page handled.
export class ClickHandlerParent extends JSWindowActorParent {
  receiveMessage({ data }) {
    const clicked = source(this.manager);
    const where = lazy.BrowserUtils.whereToOpenLink(data);
    if (clicked && where !== "current") {
      // Foxcult has one window, so Shift opens a tab too.
      open(clicked, data.href, { referrerInfo: referrer(data.referrerInfo), active: where !== "tab" });
    }
  }
}

ChromeUtils.registerWindowActor("ClickHandler", {
  parent: { esModuleURI: "chrome://foxcult/content/Links.sys.mjs" },
  child: {
    esModuleURI: "resource:///actors/ClickHandlerChild.sys.mjs",
    events: { chromelinkclick: { capture: true, mozSystemGroup: true } },
  },
  messageManagerGroups: ["browsers"],
  allFrames: true,
});
