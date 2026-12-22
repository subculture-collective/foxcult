// Lays out two tabs side by side while one of them is selected. The host says which tabs belong
// together. EmbedLite keeps a browser with this attribute drawn while another one is selected.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { eachBrowser } from "chrome://foxcult/content/Session.sys.mjs";

const SPLIT = "embedlite-split";
const tabOf = browser => Number(browser.getAttribute("embedlite-tab"));
let splits = []; // Each { left, right, ratio, gap } with tab IDs.
// The browser in the other half that the user has just clicked, until the host selects its tab.
export let chosen = null;

function arrange() {
  const window = Services.wm.getMostRecentWindow("embedlite:browser");
  const browsers = [...window?.document.querySelectorAll("browser[embedlite-tab]") ?? []];
  const of = tab => browsers.find(browser => tabOf(browser) === tab);
  const selected = browsers.find(browser => browser.hasAttribute("primary"));
  const split = selected && splits.find(({ left, right }) =>
    [left, right].includes(tabOf(selected)) && of(left) && of(right));
  let changed = false;
  for (const browser of browsers) {
    const left = split?.left === tabOf(browser);
    const shown = left || split?.right === tabOf(browser);
    const { ratio, gap } = split ?? {};
    browser.style.marginLeft = shown && !left ? `calc(${ratio * 100}% + ${gap}px)` : "";
    browser.style.marginRight = left ? `calc(${100 - ratio * 100}% + ${gap}px)` : "";
    browser.style.marginTop = shown ? `${gap}px` : "";
    if (browser.hasAttribute(SPLIT) !== shown) {
      browser.toggleAttribute(SPLIT, shown);
      if (!shown && browser !== selected) {
        // It would cover the selected tab until the host answers.
        browser.setAttribute("hidden", "true");
      }
      changed = true;
    }
  }
  if (changed) {
    tell("splitShown"); // The host has EmbedLite show and hide the tabs.
  }
}

commands.split = async command => {
  splits = command.splits;
  arrange();
};

const watching = new WeakSet();
eachBrowser(browser => {
  const stack = browser.parentNode;
  if (stack && !watching.has(stack)) {
    watching.add(stack);
    new stack.documentGlobal.MutationObserver(() => {
      chosen = null;
      arrange();
    }).observe(stack, { attributes: true, attributeFilter: ["primary"], subtree: true });
    // A click in the other half goes to that tab.
    stack.addEventListener("mousedown", ({ target }) => {
      if (target.hasAttribute(SPLIT) && !target.hasAttribute("primary")) {
        chosen = target;
        tell("select", { tab: tabOf(target) });
      }
    }, { capture: true });
  }
});
