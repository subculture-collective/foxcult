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
});

export const actions = new Map();

export function tell(type, details = {}) {
  Services.obs.notifyObservers(null, EVENT, JSON.stringify({ type, ...details }));
}

const commands = {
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
    const action = actions.get(id);
    const url = action?.triggerClickOrPopup(action.activeTab);
    if (url) {
      await openPopup(action.extension, url);
    }
  },
  async closePopup() {
    popup?.remove();
    popup = null;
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

let popup = null;

// The popup is a second browser above the page, in the extension's own process.
async function openPopup(extension, url) {
  commands.closePopup();
  const window = Services.wm.getMostRecentWindow("embedlite:browser");
  const browser = popup = window.document.createXULElement("browser");
  for (const [name, value] of Object.entries({
    type: "content", disableglobalhistory: "true", messagemanagergroup: "webext-browsers",
    "webextension-view-type": "popup", remote: "true", remoteType: extension.remoteType,
    maychangeremoteness: "true",
    initialBrowsingContextGroupId: extension.policy.browsingContextGroupId,
    style: "width: 400px; height: 440px; justify-self: end; align-self: start",
  })) {
    browser.setAttribute(name, value);
  }
  browser.addEventListener("pagetitlechanged", () =>
    tell("popup", { id: extension.id, title: browser.contentTitle }));
  browser.addEventListener("DOMWindowClose", () => commands.closePopup());
  const created = new Promise(resolve =>
    browser.addEventListener("XULFrameLoaderCreated", resolve, { once: true }));
  window.document.getElementById("browser-stack").append(browser);
  await created;
  lazy.ExtensionParent.apiManager.emit("extension-browser-inserted", browser);
  browser.messageManager.loadFrameScript(
    "chrome://extensions/content/ext-browser-content.js", false, true);
  browser.messageManager.sendAsyncMessage("Extension:InitBrowser", {
    allowScriptsToClose: true, fixedWidth: true, maxWidth: 400, maxHeight: 440, stylesheets: [],
  });
  browser.fixupAndLoadURIString(url, { triggeringPrincipal: extension.principal });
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
    tell("ready");
  });
});
