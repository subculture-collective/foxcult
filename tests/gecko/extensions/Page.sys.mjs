// Find text in a tab's page and zoom it for the host. Like Firefox, a site keeps its zoom.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { eachBrowser } from "chrome://foxcult/content/Session.sys.mjs";
import { getPdfjsActor } from "resource://embedlite-components/EmbedLitePdfjsParent.sys.mjs";

const TABS = "browser[embedlite-tab]";
const ZOOM = "browser.content.full-zoom";
// Firefox's steps. EmbedLite's own are for a phone.
const STEPS = [0.3, 0.5, 0.67, 0.8, 0.9, 1, 1.1, 1.2, 1.33, 1.5, 1.7, 2, 2.4, 3, 4, 5];

const sites = Cc["@mozilla.org/content-pref/service;1"].getService(Ci.nsIContentPrefService2);
const tabOf = browser => Number(browser.getAttribute("embedlite-tab"));
const browsers = () =>
  [...Services.wm.getMostRecentWindow("embedlite:browser").document.querySelectorAll(TABS)];
const browserOf = tab => browsers().find(browser => tabOf(browser) === tab);

function siteOf(browser) {
  const uri = browser.currentURI;
  return uri?.schemeIs("http") || uri?.schemeIs("https") ? uri.host : "";
}

// A lookup that a browser waits for. A later page or change makes it void.
const lookups = new WeakMap();

// 0 is for the PDF viewer, which has its own zoom that does not belong to the site.
function apply(browser, zoom) {
  lookups.delete(browser);
  if (browser.isConnected && browser.browsingContext) {
    browser.fullZoom = zoom || 1;
    tell("zoom", { tab: tabOf(browser), zoom });
  }
}

// Gecko starts another site at 100 %.
function restore(browser) {
  const site = siteOf(browser);
  const pdf = getPdfjsActor(browser.browsingContext);
  if (!site || pdf) {
    apply(browser, pdf ? 0 : 1);
    return;
  }
  const lookup = { zoom: 1 };
  lookups.set(browser, lookup);
  sites.getByDomainAndName(site, ZOOM, null, {
    handleResult: ({ value }) => { lookup.zoom = value; },
    handleCompletion: () => lookups.get(browser) === lookup && apply(browser, lookup.zoom),
    handleError() {},
  });
}

// step is 1 or -1, or 0 for 100 %.
function change(browser, step) {
  const pdf = getPdfjsActor(browser.browsingContext);
  if (pdf) {
    pdf.sendAsyncMessage(!step ? "PDFJS:ZoomReset" : step > 0 ? "PDFJS:ZoomIn" : "PDFJS:ZoomOut");
    return;
  }
  const now = browser.fullZoom;
  const zoom = !step ? 1 : step > 0 ? STEPS.find(value => value > now + 0.005) ?? STEPS.at(-1)
    : STEPS.findLast(value => value < now - 0.005) ?? STEPS[0];
  const site = siteOf(browser);
  if (!site) {
    apply(browser, zoom);
    return;
  }
  if (step) {
    sites.set(site, ZOOM, zoom, null);
  } else {
    sites.removeByDomainAndName(site, ZOOM, null);
  }
  browsers().filter(other => siteOf(other) === site && !getPdfjsActor(other.browsingContext))
    .forEach(other => apply(other, zoom));
}

commands.zoom = async ({ tab, step }) => {
  const browser = browserOf(tab);
  if (browser) {
    change(browser, step);
  }
};

const listening = new WeakSet();
// Gecko mixes up searches that overlap.
let searching = Promise.resolve();
const inTurn = work => searching = searching.catch(() => {}).then(work);

// Selects the next match of the text, or the first one unless again is set.
async function find({ tab, text, again, backwards }) {
  const browser = browserOf(tab);
  if (!browser) {
    return;
  }
  const pdf = getPdfjsActor(browser.browsingContext);
  if (pdf) {
    // The viewer searches by itself. 1 means that there is no match.
    pdf.find({ text, again, backwards }, ({ r }) => tell("found", { tab, text, missing: r === 1 }));
    return;
  }
  const { finder } = browser;
  if (!listening.has(finder)) {
    listening.add(finder);
    let missing;
    finder.addResultListener({
      onFindResult({ searchString, result }) {
        missing = result === Ci.nsITypeAheadFind.FIND_NOTFOUND;
        tell("found", { tab, text: searchString, missing });
      },
      onMatchesCountResult({ searchString, current, total }) {
        if (!missing && total) {
          tell("found", { tab, text: searchString, current, total });
        }
      },
      onHighlightFinished() {}, // Gecko logs an error without it.
    });
  }
  if (!text) {
    finder.removeSelection();
    return;
  }
  await finder.doFind(!!again, { searchString: text, findBackwards: !!backwards, linksOnly: false,
                                 drawOutline: true });
}

commands.find = command => inTurn(() => find(command));

commands.stopFinding = ({ tab }) => inTurn(async () => {
  const browser = browserOf(tab);
  if (browser && !getPdfjsActor(browser.browsingContext)) {
    browser.finder.enableSelection(); // The last match stays selected, as in Firefox.
    browser.finder.onFindbarClose();
  } else {
    await find({ tab, text: "" });
  }
});

const watching = new WeakMap();
function watch(browser) {
  if (watching.has(browser)) {
    return;
  }
  const listener = {
    QueryInterface: ChromeUtils.generateQI(["nsIWebProgressListener", "nsISupportsWeakReference"]),
    onLocationChange(progress, request, location, flags) {
      if (progress.isTopLevel && !(flags & Ci.nsIWebProgressListener.LOCATION_CHANGE_SAME_DOCUMENT)) {
        restore(browser);
      }
    },
  };
  watching.set(browser, listener); // The browser only keeps a weak reference.
  browser.addProgressListener(listener, Ci.nsIWebProgress.NOTIFY_LOCATION);
  // Ctrl and the wheel.
  browser.addEventListener("DoZoomEnlarge", () => change(browser, 1));
  browser.addEventListener("DoZoomReduce", () => change(browser, -1));
  restore(browser); // It may have loaded already.
}

eachBrowser(watch);
