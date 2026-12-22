// The page's right-click menu. The host draws it: the everyday entries for what was clicked, then
// the ones that add-ons offer. What the menu acts on stays here, as it was at the click, so a page
// cannot swap it afterwards.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { save } from "chrome://foxcult/content/Downloads.sys.mjs";
// EmbedLite leaves the search service out of Services, but Gecko's fixup uses this module.
import { SearchService } from "moz-src:///toolkit/components/search/SearchService.sys.mjs";

const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  E10SUtils: "resource://gre/modules/E10SUtils.sys.mjs",
  WebNavigationFrames: "resource://gre/modules/WebNavigationFrames.sys.mjs",
});

// The last right click. Firefox's code builds XUL elements for the add-ons, and the host answers
// with an element's number.
let menu = null;
let last = 0;

function closeMenu() {
  menu?.popup.dispatchEvent(new menu.popup.documentGlobal.Event("popuphidden"));
}

const entriesIn = popup => Array.from(popup.children, element => ({
  entry: menu.elements.push(element) - 1,
  kind: element.localName, // menuitem, menu or menuseparator
  text: element.getAttribute("label"),
  enabled: !element.hasAttribute("disabled"),
  checkable: element.hasAttribute("type"),
  checked: element.hasAttribute("checked"),
  entries: element.localName === "menu" ? entriesIn(element.firstElementChild) : [],
}));

// A right click in the other half of a split selects its tab, which can take until after this.
function selected(browser) {
  if (!browser?.hasAttribute("embedlite-split") || browser.hasAttribute("primary")) {
    return null;
  }
  return new Promise(resolve => {
    const observer = new browser.documentGlobal.MutationObserver(() => {
      observer.disconnect();
      resolve();
    });
    observer.observe(browser, { attributeFilter: ["primary"] });
  });
}

const isWeb = url => /^https?:/i.test(url);
const copy = text => Cc["@mozilla.org/widget/clipboardhelper;1"]
  .getService(Ci.nsIClipboardHelper).copyString(text);

// Does what nsContextMenu.sys.mjs does in Firefox.
export class ContextMenuParent extends JSWindowActorParent {
  async receiveMessage({ data }) {
    const { context, selectionInfo, webExtContextData } = data;
    const browser = this.manager.rootFrameLoader?.ownerElement;
    const tab = browser?.documentGlobal.gBrowser?.getTabForBrowser(browser);
    await selected(browser);
    if (!tab?.selected || !this.manager.isCurrentGlobal || !context.shouldDisplay) {
      return;
    }
    closeMenu();
    const popup = browser.ownerDocument.createXULElement("menupopup");
    popup.id = "contentAreaContextMenu";
    const { originAttributes } = browser.browsingContext;
    const pdf = this.manager.documentPrincipal.originNoSuffix === "resource://pdf.js";
    const clicked = menu = {
      id: ++last, popup, elements: [], data, browser,
      page: this.manager,
      tab: Number(browser.getAttribute("embedlite-tab")),
      container: originAttributes.userContextId,
      // The PDF viewer has its own principal, which the site's address does not.
      pdf,
      principal: pdf ? Services.scriptSecurityManager.createContentPrincipal(
        this.manager.documentURI, originAttributes) : this.manager.documentPrincipal,
      cookieJarSettings: this.manager.cookieJarSettings,
      // What Save page saves: a PDF that is showing, or else the tab's page.
      shown: pdf ? this.browsingContext.currentURI : browser.currentURI,
    };
    const subject = {
      ...context,
      menu: popup, tab, webExtContextData,
      isTextSelected: !!selectionInfo.text,
      selectionText: selectionInfo.fullText,
      srcUrl: context.originalMediaURL || context.mediaURL,
      frameId: lazy.WebNavigationFrames.getFrameId(this.browsingContext),
      frameUrl: this.browsingContext.currentURI.spec,
      pageUrl: browser.currentURI.spec,
      linkText: context.linkTextStr,
      linkUrl: context.linkURL,
      linkURI: URL.canParse(context.linkURL) ? Services.io.newURI(context.linkURL) : null,
    };
    subject.wrappedJSObject = subject;
    Services.obs.notifyObservers(subject, "on-build-contextmenu");
    if (popup.firstElementChild?.localName === "menuseparator") {
      popup.firstElementChild.remove(); // It would divide them from the browser's own entries.
    }

    const field = context.onTextInput || context.onEditable;
    const image = context.onImage && !!context.mediaURL;
    let can = {};
    if (field || image) {
      can = await this.manager.getActor("FoxcultMenu").sendQuery("Look", {
        target: context.targetIdentifier, field, image: image && context.onCompletedImage,
      });
      if (menu !== clicked) {
        return; // Another click since.
      }
    }
    // Gecko enables paste in a read-only field too.
    if (!context.onEditable) {
      can.undo = can.cut = can.paste = false;
    }
    // A password is never copied.
    if (context.onPassword) {
      can.copy = can.cut = false;
    }
    const selection = (selectionInfo.fullText ?? "").replace(/\s+/g, " ").trim();
    tell("menu", {
      menu: clicked.id, tab: clicked.tab,
      link: context.onLink ? { web: isWeb(context.linkURL) } : null,
      image: image ? {
        web: isWeb(context.mediaURL),
        save: /^(https?|data|blob):/i.test(context.mediaURL),
        copy: !!can.image,
      } : null,
      field: field ? can : null,
      selection: context.onPassword ? "" : selection,
      save: isWeb(clicked.shown.spec),
      entries: entriesIn(popup),
    });
  }
}

ChromeUtils.registerWindowActor("ContextMenu", {
  parent: { esModuleURI: "chrome://foxcult/content/Menu.sys.mjs" },
  child: {
    esModuleURI: "resource:///actors/ContextMenuChild.sys.mjs",
    events: { contextmenu: { mozSystemGroup: true } },
  },
  messageManagerGroups: ["browsers"],
  allFrames: true,
});

ChromeUtils.registerWindowActor("FoxcultMenu", {
  child: { esModuleURI: "chrome://foxcult/content/MenuChild.sys.mjs" },
  messageManagerGroups: ["browsers"],
  allFrames: true,
});

commands.chooseMenu = async ({ entry }) => {
  const element = menu.elements[entry];
  element.dispatchEvent(new element.documentGlobal.MouseEvent("command"));
};

commands.closeMenu = async () => closeMenu();

// Opens an address as a link of the clicked page, so that its server gets the same cookies and
// referrer as after a click on it. A tab in another container is told nothing about the page.
function open(clicked, url, { principal = clicked.principal, referrerInfo = null,
                              container = clicked.container, active = false } = {}) {
  if (!isWeb(url)) {
    return;
  }
  const inside = container === clicked.container;
  const { scriptSecurityManager } = Services;
  clicked.browser.documentGlobal.browserDOMWindow.openURIInFrame(Services.io.newURI(url), {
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

const referrer = info => lazy.E10SUtils.deserializeReferrerInfo(info);
const inFrame = (clicked, name, data = {}) =>
  clicked.page.getActor("FoxcultMenu").sendQuery(name, data);

const actions = {
  // In another Space the new tab shows, as with "Open a copy in" in a tab's menu.
  openLink: (clicked, { container, active }) => open(clicked, clicked.data.context.linkURL, {
    referrerInfo: referrer(clicked.data.linkReferrerInfo), container, active,
  }),
  copyLink: clicked => copy(clicked.data.context.linkURL),
  saveLink(clicked) {
    const { context, linkReferrerInfo } = clicked.data;
    if (isWeb(context.linkURL)) {
      save(Services.io.newURI(context.linkURL), {
        ...clicked, name: context.linkDownload,
        referrerInfo: referrer(linkReferrerInfo),
      });
    }
  },
  openImage: clicked => open(clicked, clicked.data.context.mediaURL, {
    referrerInfo: referrer(clicked.data.referrerInfo),
  }),
  async copyImage(clicked) {
    const data = await inFrame(clicked, "Image");
    if (data) {
      tell("copyImage", { data });
    }
  },
  saveImage(clicked) {
    save(Services.io.newURI(clicked.data.context.mediaURL), {
      ...clicked, referrerInfo: referrer(clicked.data.referrerInfo),
    });
  },
  // In the frame, because the text that came with the click is cut off at 16,384 characters.
  copyText: clicked => inFrame(clicked, "Edit", { edit: "copy" }),
  async search(clicked) {
    // The engine that the address field uses.
    await SearchService.init();
    const text = clicked.data.selectionInfo.fullText.replace(/\s+/g, " ").trim();
    open(clicked, Services.uriFixup.keywordToURI(text).preferredURI.spec, {
      principal: null, active: true,
    });
  },
  edit: (clicked, { edit }) => inFrame(clicked, "Edit", {
    target: clicked.data.context.targetIdentifier, edit,
  }),
  async savePage(clicked) {
    const { shown, pdf, browser } = clicked;
    const document = pdf ? null : await new Promise((resolve, reject) =>
      browser.frameLoader.startPersistence(null, { onDocumentReady: resolve, onError: reject }));
    save(shown, {
      ...clicked, document,
      principal: Services.scriptSecurityManager.createContentPrincipal(
        shown, browser.browsingContext.originAttributes),
      referrerInfo: referrer(clicked.data.referrerInfo),
    });
  },
};

commands.menuAction = async ({ menu: id, action, ...details }) => {
  if (menu?.id === id) {
    await actions[action](menu, details);
  }
};
