// Turn what the user typed in the address field into a web address: an address as typed, a bare
// host such as example.com or localhost:8000, or a search with the default engine. Gecko's fixup
// decides, as in Firefox. Only http and https come back, so the field never opens or searches
// for javascript:, data: or file: addresses.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
// EmbedLite leaves the search service out of Services, but Gecko's fixup uses this module.
import { SearchService } from "moz-src:///toolkit/components/search/SearchService.sys.mjs";

const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  PlacesUtils: "resource://gre/modules/PlacesUtils.sys.mjs",
});

const { LOAD_FLAGS_ALLOW_THIRD_PARTY_FIXUP, LOAD_FLAGS_FIXUP_SCHEME_TYPOS } = Ci.nsIWebNavigation;

commands.resolveAddress = async ({ tab, text }) => {
  let url = "";
  try {
    // A search needs the engine list, which loads once.
    await SearchService.init();
  } catch (error) {
    console.error(error);
  }
  try {
    // The flags EmbedLite loads with, so a valid address is never sent to the search engine.
    const flags = Services.uriFixup.webNavigationFlagsToFixupFlags(
      text, LOAD_FLAGS_ALLOW_THIRD_PARTY_FIXUP | LOAD_FLAGS_FIXUP_SCHEME_TYPOS);
    const address = Services.uriFixup.getFixupURIInfo(text, flags).preferredURI;
    if (address?.schemeIs("http") || address?.schemeIs("https")) {
      url = address.spec;
    }
  } catch {
    // Neither an address nor a search.
  }
  tell("address", { tab, text, url });
};

// Pages the user went to whose title or address has every word of the text, as in Firefox: those
// they use most come first, but words that begin like the text go before those that only have it.
// The search stays on this computer.
const { MATCH_BOUNDARY, MATCH_ANYWHERE, BEHAVIOR_HISTORY } = Ci.mozIPlacesAutoComplete;
const MOST_PAGES = 8;
const PAGES = `
  SELECT url, title FROM moz_places
  WHERE frecency <> 0
    AND AUTOCOMPLETE_MATCH(:text, url, title, '', visit_count, typed, 0, 0, :match, :behavior, NULL)
  ORDER BY frecency DESC, id DESC
  LIMIT :most`;
// It would log every step otherwise.
Services.prefs.getDefaultBranch("places.").setStringPref("loglevel", "Error");

// A long history can take a second, so newer text ends the search for older text.
let wanted = null; // The newest text that is not searched for yet.
let history = null;
async function pagesWith(text) {
  history = await lazy.PlacesUtils.promiseLargeCacheDBConnection();
  const pages = new Map();
  for (const match of [MATCH_BOUNDARY, MATCH_ANYWHERE]) {
    if (pages.size < MOST_PAGES && wanted === null) {
      const rows = await history.executeCached(
        PAGES, { text, match, behavior: BEHAVIOR_HISTORY, most: MOST_PAGES });
      for (const row of rows) {
        const url = row.getResultByName("url");
        if (/^https?:/.test(url) && !pages.has(url)) {
          pages.set(url, { url, title: row.getResultByName("title") ?? "" });
        }
      }
    }
  }
  return [...pages.values()];
}

let searching = false;
commands.searchHistory = async ({ text }) => {
  wanted = text;
  if (searching) {
    history?.interrupt();
    return;
  }
  searching = true;
  while (wanted !== null) {
    const now = wanted;
    wanted = null;
    let pages = [];
    try {
      pages = await pagesWith(now);
    } catch (error) {
      // The address field works without them.
      if (wanted === null) {
        console.error(error);
      }
    }
    if (wanted === null) {
      tell("historyFound", { text: now, pages });
    }
  }
  searching = false;
};
