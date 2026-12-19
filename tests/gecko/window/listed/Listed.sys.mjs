// For lists.py. Once Gecko has downloaded Mozilla's lists, report whether the one for blocked
// add-ons is among them. With an add-on installed, then add it to the local copy of that list,
// as a later download would.
import { tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { AddonManager } from "resource://gre/modules/AddonManager.sys.mjs";
import { Blocklist } from "resource://gre/modules/Blocklist.sys.mjs";
import { RemoteSettings } from "resource://services-settings/remote-settings.sys.mjs";

const state = key => {
  const at = key.lastIndexOf(":");
  return Blocklist.getAddonBlocklistState({ id: key.slice(0, at), version: key.slice(at + 1) });
};
const report = async step => {
  const [addon] = await AddonManager.getAddonsByTypes(["extension"]);
  tell("listed", { step, id: addon.id, active: addon.isActive });
  return addon;
};

const done = "remote-settings:changes-poll-end";
Services.obs.addObserver(async function downloaded() {
  Services.obs.removeObserver(downloaded, done);
  try {
    // Read this before anything here can start a download.
    const daily = Services.prefs.prefHasUserValue(
      "services.settings.blocklists.addons-bloomfilters.last_check");
    const list = RemoteSettings("addons-bloomfilters");
    const entries = (await list.get()).filter(entry => entry.stash)
      .sort((a, b) => b.stash_time - a.stash_time);
    const key = entries.flatMap(entry => entry.stash.blocked)[0];
    tell("downloaded", { daily, key, blocked: key && await state(key) ===
                         Ci.nsIBlocklistService.STATE_BLOCKED });
    if (!(await AddonManager.getAddonsByTypes(["extension"])).length) {
      return;
    }
    const addon = await report("before");
    await list.db.importChanges(undefined, undefined, [{
      id: "listed", stash_time: Date.now(),
      stash: { blocked: [`${addon.id}:${addon.version}`], unblocked: [] },
    }]);
    await list.emit("sync", { data: {} });
    await report("after");
  } catch (error) {
    tell("error", { message: String(error) });
  }
}, done);
