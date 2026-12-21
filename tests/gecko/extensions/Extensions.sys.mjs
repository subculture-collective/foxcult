// Start Gecko's add-on manager and relay commands between it and the Qt host.
// The host sends and receives JSON through the observer service.
const COMMAND = "foxcult:extensions-command";
const EVENT = "foxcult:extensions-event";

const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  AddonManager: "resource://gre/modules/AddonManager.sys.mjs",
  Blocklist: "resource://gre/modules/Blocklist.sys.mjs",
  ExtensionData: "resource://gre/modules/Extension.sys.mjs",
  ExtensionParent: "resource://gre/modules/ExtensionParent.sys.mjs",
  WebNavigationFrames: "resource://gre/modules/WebNavigationFrames.sys.mjs",
});

export const actions = new Map();

export function tell(type, details = {}) {
  Services.obs.notifyObservers(null, EVENT, JSON.stringify({ type, ...details }));
}

export const commands = {
  // A packed, signed add-on is installed for good. A directory lasts until shutdown.
  async install({ path }) {
    const file = Cc["@mozilla.org/file/local;1"].createInstance(Ci.nsIFile);
    file.initWithPath(path);
    let addon;
    if (file.isDirectory()) {
      addon = await lazy.AddonManager.installTemporaryAddon(file);
    } else {
      const install = await lazy.AddonManager.getInstallForFile(file);
      await install.install();
      addon = install.addon;
    }
    tell("installed", { id: addon.id, version: addon.version, active: addon.isActive,
                        signed: addon.signedState });
  },
  async answer({ prompt, accept }) {
    const { answer } = prompts.get(prompt) ?? {};
    prompts.delete(prompt);
    answer?.(accept);
    publish();
  },
  async enable({ id, on }) {
    const addon = await lazy.AddonManager.getAddonByID(id);
    await (on ? addon.enable() : addon.disable());
  },
  async remove({ id }) {
    await (await lazy.AddonManager.getAddonByID(id)).uninstall();
  },
  async action({ id }) {
    await triggerAction(id);
  },
  async closePopup() {
    closePopup();
  },
  async chooseMenu({ entry }) {
    const element = menu.elements[entry];
    element.dispatchEvent(new element.documentGlobal.MouseEvent("command"));
  },
  async closeMenu() {
    closeMenu();
  },
};

// Questions that wait for the host's answer, by number. A notice only needs to be read.
const prompts = new Map();
let lastPrompt = 0;
// The site an add-on came from, when that is not Mozilla's add-on site.
const sites = new WeakMap();

// Send the host all installed add-ons and open questions, one complete list at a time.
let published = Promise.resolve();
function publish() {
  published = published.then(async () => {
    const addons = await lazy.AddonManager.getAddonsByTypes(["extension"]);
    const { PERM_CAN_ENABLE, PERM_CAN_DISABLE, PERM_CAN_UNINSTALL } = lazy.AddonManager;
    tell("addons", {
      addons: addons.filter(addon => !addon.hidden).map(addon => ({
        id: addon.id,
        name: addon.name,
        version: addon.version,
        active: addon.isActive,
        canToggle: !!(addon.permissions & (PERM_CAN_ENABLE | PERM_CAN_DISABLE)),
        canRemove: !!(addon.permissions & PERM_CAN_UNINSTALL),
        problem: addon.blocklistState !== Ci.nsIBlocklistService.STATE_NOT_BLOCKED
          ? "Blocked by Mozilla" : addon.appDisabled ? "Does not work in this version" : "",
      })).sort((a, b) => a.name.localeCompare(b.name)),
      prompts: Array.from(prompts, ([prompt, { answer, ...details }]) => ({ prompt, ...details })),
    });
  }).catch(console.error);
}

function notify(text) {
  prompts.set(++lastPrompt, { kind: "notice", text, accept: "OK" });
  publish();
}

const HEADINGS = {
  install: name => `Add ${name}?`,
  update: name => `Update ${name}? The new version wants more permissions.`,
  optional: name => `Give ${name} more permissions?`,
};

// Gecko writes the list of permissions and the buttons.
function ask(kind, { id, name }, permissions, answer, site = "") {
  let strings;
  try {
    strings = lazy.ExtensionData.formatPermissionStrings({
      type: kind === "install" ? undefined : kind, addon: { name }, permissions });
  } catch (error) {
    answer(false);
    throw error;
  }
  const data = strings.dataCollectionPermissions.msg ?? "";
  if (kind !== "install" && !strings.msgs.length && !data) {
    answer(true); // Gecko has no text for these permissions, and Firefox does not ask either.
    return;
  }
  prompts.set(++lastPrompt, {
    kind, id, site, data, permissions: strings.msgs, answer,
    text: HEADINGS[kind](name),
    accept: strings.acceptText, cancel: strings.cancelText,
  });
  publish();
}

// Answer no to the questions that no longer apply.
function drop(matches) {
  for (const [prompt, details] of prompts) {
    if (matches(details)) {
      prompts.delete(prompt);
      details.answer?.(false);
    }
  }
  publish();
}

function askToInstall(kind, { addon, install, permissions, resolve, reject }) {
  const answer = accept => accept ? resolve() : reject();
  const { id, name } = addon;
  // An older update, or a second click on the same link.
  drop(details => details.kind === kind && details.id === id);
  ask(kind, { id, name }, permissions, answer, sites.get(install));
  // Leaving the site cancels its install. Saying yes after that would install it anyway.
  install.addListener({ onInstallCancelled: () => drop(details => details.answer === answer) });
}

const REASONS = {
  ERROR_NETWORK_FAILURE: "The download failed.",
  ERROR_SIGNEDSTATE_REQUIRED: "Mozilla has not signed it.",
  ERROR_BLOCKLISTED: "Mozilla has blocked it.",
  ERROR_SOFT_BLOCKED: "Mozilla has blocked it.",
  ERROR_INCOMPATIBLE: "It does not work in this version.",
};

// Gecko leaves each of these to the browser around it.
const observers = {
  "webextension-permission-prompt"({ info }) {
    if (info.addon.type === "extension") {
      askToInstall("install", info);
      return;
    }
    info.reject();
    // A page that wants a MIDI device is the one other case. That is a permission, not an add-on.
    if (info.addon.type !== "sitepermission") {
      notify("Foxcult can add extensions, but not themes or languages.");
    }
  },
  // Themes, dictionaries and languages have no permissions.
  "addon-install-confirmation"({ installs }) {
    installs[0].cancel();
    notify("Foxcult can add extensions, but not themes or languages.");
  },
  "webextension-update-permission-prompt"(info) {
    askToInstall("update", info);
  },
  "webextension-optional-permission-prompt"({ id, name, permissions, resolve }) {
    ask("optional", { id, name }, permissions, resolve);
  },
  // The install question names the site, so one question is enough.
  "addon-install-blocked"({ originatingURI, installs, install }) {
    sites.set(installs[0], originatingURI.displayHost);
    install();
  },
  "addon-install-origin-blocked"() {
    notify("The add-on was not added. This page may not install add-ons.");
  },
  "addon-install-failed"({ installs: [{ name, addon, error }] }) {
    const reason = REASONS[lazy.AddonManager.errorToString(error)] ?? "Its file cannot be used.";
    notify(`${name || addon?.name || "The add-on"} was not added. ${reason}`);
  },
};
for (const [topic, observe] of Object.entries(observers)) {
  Services.obs.addObserver(subject => observe(subject.wrappedJSObject), topic);
}

// The add-on entries for the last right click. Firefox's code builds XUL elements, and the host
// draws them and answers with an element's number.
let menu = null;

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

// Does what nsContextMenu.sys.mjs does in Firefox, for add-on entries only.
export class ContextMenuParent extends JSWindowActorParent {
  receiveMessage({ data: { context, selectionInfo, webExtContextData } }) {
    const browser = this.manager.rootFrameLoader?.ownerElement;
    const tab = browser?.documentGlobal.gBrowser?.getTabForBrowser(browser);
    if (!tab?.selected || !this.manager.isCurrentGlobal || !context.shouldDisplay) {
      return;
    }
    closeMenu();
    const popup = browser.ownerDocument.createXULElement("menupopup");
    popup.id = "contentAreaContextMenu";
    menu = { popup, elements: [] };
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
    if (popup.childElementCount) {
      tell("menu", { entries: entriesIn(popup) });
    } else {
      closeMenu();
    }
  }
}

ChromeUtils.registerWindowActor("ContextMenu", {
  parent: { esModuleURI: "chrome://foxcult/content/Extensions.sys.mjs" },
  child: {
    esModuleURI: "resource:///actors/ContextMenuChild.sys.mjs",
    events: { contextmenu: { mozSystemGroup: true } },
  },
  messageManagerGroups: ["browsers"],
  allFrames: true,
});

// Gecko's other ports send this event for a right click themselves.
function sendContextMenu(event) {
  if (event.button === 2 && event.target.matches("browser[embedlite-tab]")) {
    const window = event.target.documentGlobal;
    const { clientX, clientY } = event;
    Services.tm.dispatchToMainThread(() =>
      window.synthesizeMouseEvent("contextmenu", clientX, clientY, { button: 2, clickCount: 1 }));
  }
}

let popup = null;

// With an ID, close the popup only if it belongs to that extension.
export function closePopup(id = popup?.id) {
  if (!popup || popup.id !== id) {
    return;
  }
  const { browser, shield, listening } = popup;
  popup = null;
  listening.abort();
  const { document } = browser.documentGlobal;
  browser.remove();
  shield.remove();
  document.querySelector("browser[embedlite-tab][primary=true]")?.focus();
  tell("popup", { id: "" });
}

export async function triggerAction(id) {
  const action = actions.get(id);
  const url = action?.triggerClickOrPopup(action.activeTab);
  if (url) {
    await openPopup(action.extension, url);
  }
}

// The popup is a second browser above the page, in the extension's own process.
async function openPopup(extension, url) {
  closePopup();
  const window = Services.wm.getMostRecentWindow("embedlite:browser");
  const browser = window.document.createXULElement("browser");
  for (const [name, value] of Object.entries({
    type: "content", disableglobalhistory: "true", messagemanagergroup: "webext-browsers",
    "webextension-view-type": "popup", remote: "true", remoteType: extension.remoteType,
    maychangeremoteness: "true",
    initialBrowsingContextGroupId: extension.policy.browsingContextGroupId,
    // Invisible until the page inside says how large it is.
    style: "opacity: 0; box-sizing: border-box; max-width: 100%; max-height: 100%; " +
           "justify-self: end; align-self: start; background: white; border: 1px solid #56637a",
  })) {
    browser.setAttribute(name, value);
  }
  // A click beside the popup only closes it. The page must not get that click.
  const shield = window.document.createXULElement("box");
  const listening = new window.AbortController();
  popup = { id: extension.id, browser, shield, listening };
  const listen = (target, type, listener) =>
    target.addEventListener(type, listener, { signal: listening.signal, capture: true });
  listen(browser, "pagetitlechanged", () =>
    tell("popup", { id: extension.id, title: browser.contentTitle }));
  listen(browser, "DOMWindowClose", () => closePopup());
  listen(shield, "mousedown", () => closePopup());
  listen(window, "keydown", event => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      closePopup();
    }
  });
  const created = new Promise(resolve =>
    browser.addEventListener("XULFrameLoaderCreated", resolve, { once: true }));
  window.document.getElementById("browser-stack").append(shield, browser);
  tell("popup", { id: extension.id });
  await created;
  if (popup?.browser !== browser) {
    return;
  }
  lazy.ExtensionParent.apiManager.emit("extension-browser-inserted", browser);
  const messages = browser.messageManager;
  messages.addMessageListener("Extension:BrowserResized", ({ data: { width, height } }) => {
    // Two pixels for the border.
    Object.assign(browser.style, { width: `${width + 2}px`, height: `${height + 2}px`, opacity: 1 });
  });
  messages.loadFrameScript("chrome://extensions/content/ext-browser-content.js", false, true);
  messages.sendAsyncMessage("Extension:InitBrowser", {
    allowScriptsToClose: true, stylesheets: [],
    maxWidth: Math.min(800, window.innerWidth - 2), maxHeight: Math.min(600, window.innerHeight - 2),
  });
  browser.fixupAndLoadURIString(url, { triggeringPrincipal: extension.principal });
  browser.focus();
}

Services.obs.addObserver((subject, topic, data) => {
  const command = JSON.parse(data);
  commands[command.command](command).catch(error => {
    console.error(error);
    tell("error", { command: command.command, message: String(error) });
    publish();
  });
}, COMMAND);

// EmbedLite leaves out the folders for native messaging and managed storage.
for (const [name, folder] of [["XREUserNativeManifests", "native-manifests"],
                              ["XRESysNativeManifests", "system-native-manifests"]]) {
  const file = Services.dirsvc.get("ProfD", Ci.nsIFile);
  file.append(folder);
  Services.dirsvc.set(name, file);
}

// Firefox desktop and GeckoView send this from their own startup code. Wait until this module has
// loaded: an update that waited for a restart is installed now, and that imports this module.
Services.tm.dispatchToMainThread(() => {
  Cc["@mozilla.org/addons/integration;1"].getService(Ci.nsIObserver)
    .observe(null, "addons-startup", null);
  lazy.AddonManager.readyPromise.then(() => {
    const gone = ({ id }) => drop(details => details.id === id);
    lazy.AddonManager.addAddonListener({
      onInstalled: publish, onEnabled: publish, onPropertyChanged: publish,
      onDisabled: publish, onUninstalled: gone,
    });
    publish();
    // Gecko's daily download of Mozilla's lists includes blocked add-ons only after this.
    lazy.Blocklist.loadBlocklistAsync();
    // After a restart, background pages wait for these two. ExtensionParent has to be listening.
    lazy.ExtensionParent;
    const window = Services.wm.getMostRecentWindow("embedlite:browser");
    window.addEventListener("mousedown", sendContextMenu, true);
    Services.obs.notifyObservers(window, "browser-delayed-startup-finished");
    Services.obs.notifyObservers(null, "extensions-late-startup");
    tell("ready");
  });
});
