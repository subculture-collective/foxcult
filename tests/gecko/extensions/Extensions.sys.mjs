// Start Gecko's add-on manager and relay commands between it and the Qt host.
// The host sends and receives JSON through the observer service.
const COMMAND = "foxcult:extensions-command";
const EVENT = "foxcult:extensions-event";

const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  AddonManager: "resource://gre/modules/AddonManager.sys.mjs",
  Blocklist: "resource://gre/modules/Blocklist.sys.mjs",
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
  });
}, COMMAND);

// EmbedLite leaves out the folders for native messaging and managed storage.
for (const [name, folder] of [["XREUserNativeManifests", "native-manifests"],
                              ["XRESysNativeManifests", "system-native-manifests"]]) {
  const file = Services.dirsvc.get("ProfD", Ci.nsIFile);
  file.append(folder);
  Services.dirsvc.set(name, file);
}

// Firefox desktop and GeckoView send this from their own startup code.
Cc["@mozilla.org/addons/integration;1"].getService(Ci.nsIObserver)
  .observe(null, "addons-startup", null);
lazy.AddonManager.readyPromise.then(() => {
  // Gecko's daily download of Mozilla's lists includes blocked add-ons only after this.
  lazy.Blocklist.loadBlocklistAsync();
  tell("ready");
});
