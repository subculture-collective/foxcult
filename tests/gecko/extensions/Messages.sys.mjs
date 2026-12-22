// What Gecko leaves to the browser to show over a page: why it did not send a form, and the title text
// under the pointer. ValidationChild.sys.mjs is the page's part of the first.
import { place } from "chrome://foxcult/content/Choices.sys.mjs";
import { tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { selected } from "chrome://foxcult/content/Menu.sys.mjs";
import { eachBrowser } from "chrome://foxcult/content/Session.sys.mjs";

const tabOf = browser => Number(browser?.getAttribute("embedlite-tab"));

// The frame whose field message shows, or nothing.
let shown = null;

export class ValidationParent extends JSWindowActorParent {
  async receiveMessage({ name, data }) {
    if (name === "Validation:Hide") {
      this.didDestroy();
      return;
    }
    const browser = this.browsingContext.top.embedderElement;
    const tab = tabOf(browser);
    if (!tab) {
      return;
    }
    shown = this;
    // A click in the other half of a split selects its tab, which can take until after this.
    await selected(browser);
    if (shown === this) {
      // Cut where Firefox cuts it.
      const text = data.message.length > 256 ? data.message.slice(0, 255) + "…" : data.message;
      tell("fieldMessage", { tab, text, direction: data.direction, ...place(this, data.rect) });
    }
  }

  didDestroy() {
    if (shown === this) {
      shown = null;
      tell("fieldMessage", { tab: 0 });
    }
  }
}

ChromeUtils.registerWindowActor("Validation", {
  parent: { esModuleURI: "chrome://foxcult/content/Messages.sys.mjs" },
  child: {
    esModuleURI: "chrome://foxcult/content/ValidationChild.sys.mjs",
    events: { MozInvalidForm: {} },
  },
  allFrames: true,
});

// Gecko finds the title in the page, waits for the pointer to rest, and then asks the chrome window's
// XULBrowserWindow to show it, also for frames. These three methods are all that it calls.
const xulBrowserWindow = {
  QueryInterface: ChromeUtils.generateQI(["nsIXULBrowserWindow"]),
  setOverLink() {},
  showTooltip(x, y, title, direction, browser) {
    const tab = tabOf(browser);
    if (tab) {
      const text = title.length > 1024 ? title.slice(0, 1023) + "…" : title;
      tell("tooltip", { tab, text });
    }
  },
  hideTooltip() {
    tell("tooltip", { tab: 0 });
  },
};

// EmbedLite turns titles off, as a phone has no pointer to rest.
Services.prefs.getDefaultBranch("").setBoolPref("browser.chrome.toolbar_tips", true);

eachBrowser(browser => {
  browser.documentGlobal.docShell.treeOwner
    .QueryInterface(Ci.nsIInterfaceRequestor)
    .getInterface(Ci.nsIAppWindow).XULBrowserWindow ??= xulBrowserWindow;
});
