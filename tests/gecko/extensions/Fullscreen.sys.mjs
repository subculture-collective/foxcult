// Lets a page fill the screen. Firefox's own actors, which build.sh adds, pass this between a page's
// processes. They expect the two objects below in the window.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { eachBrowser } from "chrome://foxcult/content/Session.sys.mjs";
import { chosen } from "chrome://foxcult/content/Split.sys.mjs";

// EmbedLite leaves out its own actor when the name is taken. That one does not enlarge the frame
// around another site's video.
const ACTOR = "EmbedLiteDOMFullscreen";
export { DOMFullscreenParent as EmbedLiteDOMFullscreenParent }
  from "resource:///actors/DOMFullscreenParent.sys.mjs";
ChromeUtils.registerWindowActor(ACTOR, {
  parent: { esModuleURI: "chrome://foxcult/content/Fullscreen.sys.mjs" },
  child: {
    esModuleURI: "chrome://foxcult/content/FullscreenChild.sys.mjs",
    events: Object.fromEntries(["Request", "Entered", "NewOrigin", "Exit", "Exited"]
      .map(name => [`MozDOMFullscreen:${name}`, {}])),
  },
  messageManagerGroups: ["browsers"],
  allFrames: true,
});

// A page could otherwise ask for Escape itself, and only holding the key down would end it.
Services.prefs.getDefaultBranch("dom.fullscreen.").setBoolPref("keyboard_lock.enabled", false);

const usable = actor =>
  !actor.hasBeenDestroyed() && actor.windowContext && !actor.windowContext.isInBFCache;

// Every process with a document around the asking one has to enlarge its frame first, from the
// outside in. Returns the actor whose turn it is and that frame, or the one that asked and null.
// On the way out the actors may be gone, so take the same way back.
function recipient(actor, leaving) {
  if (leaving) {
    for (let next = actor.nextMsgRecipient; next; next = next[0].nextMsgRecipient) {
      if (usable(next[0])) {
        return next;
      }
    }
  }
  if (actor.hasBeenDestroyed()) {
    return [null, null];
  }
  let child = actor.browsingContext;
  let { parent } = child;
  const process = context => context.currentWindowGlobal?.osPid;
  while (parent && process(child) && process(child) === process(parent)) {
    child = parent;
    parent = child.parent;
  }
  if (parent?.currentWindowGlobal) {
    actor.nextMsgRecipient = [parent.currentWindowGlobal.getActor(ACTOR), child];
    return usable(actor.nextMsgRecipient[0]) ? actor.nextMsgRecipient : [null, null];
  }
  const asked = actor.requestOrigin;
  return asked && usable(asked) ? [asked, null] : [null, null];
}

let observer = null; // Watches whether the tab stays selected.

// Not right away: Gecko calls enterDomFullscreen() while it is still changing.
function leave({ document, setTimeout }) {
  setTimeout(() => document.exitFullscreen().catch(() => {}), 0);
}

function enterDomFullscreen(browser, actor) {
  const window = browser.documentGlobal;
  const { document } = window;
  if (!document.fullscreenElement) {
    actor.requestOrigin = null;
    return;
  }
  const [target, frame] = recipient(actor, false);
  if (!target) {
    leave(window);
    return;
  }
  target.waitingForChildEnterFullscreen = true;
  target.sendAsyncMessage("DOMFullscreen:Entered", { remoteFrameBC: frame });
  if (frame) {
    return; // Gecko calls again once that frame has its new size.
  }
  // The user may have gone to another tab or to the address field since.
  const selected = () => browser.hasAttribute("primary") || browser === chosen;
  if (!selected() || Services.focus.activeWindow !== window) {
    leave(window);
    return;
  }
  document.documentElement.setAttribute("inDOMFullscreen", "true");
  observer?.disconnect();
  observer = new window.MutationObserver(() => selected() || leave(window));
  observer.observe(browser, { attributes: true, attributeFilter: ["primary"] });
  const { URI } = browser.contentPrincipal;
  tell("fullscreen", { tab: Number(browser.getAttribute("embedlite-tab")),
                       site: URI?.asciiHost ? URI.displayHostPort : "This page" });
}

// Returns whether a page still has to answer.
function cleanupDomFullscreen(window, actor) {
  const [target, frame] = recipient(actor, true);
  if (target) {
    target.waitingForChildExitFullscreen = true;
    target.sendAsyncMessage("DOMFullscreen:CleanUp", { remoteFrameBC: frame });
    if (frame) {
      return true;
    }
  }
  window.document.documentElement.removeAttribute("inDOMFullscreen");
  observer?.disconnect();
  tell("fullscreen", {});
  return !!target;
}

eachBrowser(({ documentGlobal: window }) => {
  window.FullScreen ??= {
    enterDomFullscreen,
    cleanupDomFullscreen: actor => cleanupDomFullscreen(window, actor),
  };
  // The host names the site.
  window.PointerlockFsWarning ??= { showFullScreen() {}, close() {} };
});

commands.leaveFullscreen = async () =>
  leave(Services.wm.getMostRecentWindow("embedlite:browser"));
