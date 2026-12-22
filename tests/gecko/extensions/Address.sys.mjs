// Turn what the user typed in the address field into a web address: an address as typed, a bare
// host such as example.com or localhost:8000, or a search with the default engine. Gecko's fixup
// decides, as in Firefox. Only http and https come back, so the field never opens or searches
// for javascript:, data: or file: addresses.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
// EmbedLite leaves the search service out of Services, but Gecko's fixup uses this module.
import { SearchService } from "moz-src:///toolkit/components/search/SearchService.sys.mjs";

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
