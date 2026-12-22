// Asks the host where to save each download, and tells it how the downloads are going.
// EmbedLite's own dialog sends a phone-browser message that Foxcult's window does not receive.
import { commands, notify, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { setTimeout } from "resource://gre/modules/Timer.sys.mjs";

const { DownloadPaths } =
  ChromeUtils.importESModule("resource://gre/modules/DownloadPaths.sys.mjs");
const { Downloads } = ChromeUtils.importESModule("resource://gre/modules/Downloads.sys.mjs");
const { FileUtils } = ChromeUtils.importESModule("resource://gre/modules/FileUtils.sys.mjs");
const { NetUtil } = ChromeUtils.importESModule("resource://gre/modules/NetUtil.sys.mjs");

const defaults = Services.prefs.getDefaultBranch("browser.download.");
// Ask about every file. Otherwise Gecko saves or opens some kinds without a question.
defaults.setBoolPref("always_ask_before_handling_new_types", true);
// Gecko would save a PDF from a site without a question, and open it.
defaults.setBoolPref("force_save_internally_handled_attachments", true);
// Until the user answers, the file waits among the temporary files, not in the Downloads folder.
defaults.setBoolPref("start_downloads_in_tmp_dir", true);

// This launch's downloads by number. One that is "asking" waits for the user.
const entries = new Map();
let last = 0;
// Pages whose download the user cancelled. Such a page can only ask again after a click or a key,
// so it cannot hold the window in questions.
const refused = new WeakSet();

function refuse(page) {
  const browser = page.browsingContext?.embedderElement;
  if (!browser || refused.has(page)) {
    return;
  }
  refused.add(page);
  const used = new AbortController();
  for (const type of ["mousedown", "keydown"]) {
    browser.addEventListener(type, () => {
      refused.delete(page);
      used.abort();
    }, { capture: true, signal: used.signal });
  }
}

function publish() {
  tell("downloads", {
    downloads: Array.from(entries, ([id, { name, site, size, folder, path, state, received }]) =>
      ({ id, name, site, size, folder, path, state, received })),
  });
}

function hostOf(uri) {
  try {
    return uri.schemeIs("http") || uri.schemeIs("https") ? uri.displayHostPort : "";
  } catch {
    return "";
  }
}

async function discard(launcher) {
  const { path } = launcher.targetFile;
  launcher.saveDestinationAvailable(null);
  // Gecko forgets this temporary file if it is told just as the last bytes are being written.
  await new Promise(resolve => setTimeout(resolve, 500));
  await IOUtils.remove(path);
}

async function ask(launcher) {
  const page = BrowsingContext.get(launcher.browsingContextId)?.top.currentWindowGlobal;
  if (refused.has(page)) {
    await discard(launcher);
    return;
  }
  // Never a path, whatever the site suggests.
  const name = DownloadPaths.sanitize(launcher.suggestedFileName) || "download";
  // A blob: or data: address has no site of its own, so the page's counts.
  const site = hostOf(launcher.source) || hostOf(page?.documentPrincipal.URI) || "";
  const entry = { launcher, page, name, site, size: launcher.contentLength, state: "asking",
                  folder: "", path: "", received: 0 };
  const id = ++last;
  // The connection can fail while the question is still open.
  launcher.setWebProgressListener({
    QueryInterface: ChromeUtils.generateQI(["nsIWebProgressListener2"]),
    onStatusChange(progress, request, status) {
      if (!Components.isSuccessCode(status)) {
        entry.state = "failed";
        publish();
      }
    },
    onStateChange() {},
    onProgressChange() {},
    onProgressChange64() {},
    onLocationChange() {},
    onSecurityChange() {},
    onContentBlockingEvent() {},
    onRefreshAttempted: () => true,
  });
  entry.folder = await Downloads.getPreferredDownloadsDirectory();
  entries.set(id, entry);
  publish();
}

// Save from the page's menu, as Firefox does: load the address as the page would, with its
// container's cookies and referrer, and ask where to save it like any other download. A page that is
// showing comes from the cache, because its address need not return the same again.
export function save(uri, { principal, cookieJarSettings, referrerInfo, name, document }) {
  Services.scriptSecurityManager.checkLoadURIWithPrincipal(
    principal, uri, Ci.nsIScriptSecurityManager.DISALLOW_SCRIPT);
  const channel = NetUtil.newChannel({
    uri,
    loadingPrincipal: principal,
    contentPolicyType: Ci.nsIContentPolicy.TYPE_SAVEAS_DOWNLOAD,
    securityFlags: Ci.nsILoadInfo.SEC_ALLOW_CROSS_ORIGIN_INHERITS_SEC_CONTEXT,
  });
  channel.loadFlags |= Ci.nsIChannel.LOAD_CALL_CONTENT_SNIFFERS;
  if (name) {
    channel.contentDispositionFilename = name;
  }
  if (channel instanceof Ci.nsIHttpChannel) {
    channel.referrerInfo = referrerInfo;
    channel.QueryInterface(Ci.nsIHttpChannelInternal).forceAllowThirdPartyCookie = true;
    channel.loadInfo.cookieJarSettings = cookieJarSettings;
  }
  if (document) {
    channel.loadFlags |= Ci.nsIRequest.LOAD_FROM_CACHE;
    channel.QueryInterface(Ci.nsICacheInfoChannel).cacheKey = document.cacheKey;
    if (document.postData) {
      channel.QueryInterface(Ci.nsIUploadChannel).setUploadStream(document.postData, "", -1);
      // Never send a form a second time.
      channel.loadFlags |= Ci.nsICachingChannel.LOAD_ONLY_FROM_CACHE;
    }
  }
  let listener;
  channel.asyncOpen({
    onStartRequest(request) {
      if (!Components.isSuccessCode(request.status)) {
        notify("The file could not be saved. The download failed.");
        return;
      }
      // Without a page: the user asked for this one, so an earlier Cancel does not count.
      listener = Cc["@mozilla.org/uriloader/external-helper-app-service;1"]
        .getService(Ci.nsIExternalHelperAppService)
        .createListener(channel.contentType, channel, null, true);
      listener.onStartRequest(request);
    },
    onDataAvailable(...data) {
      listener.onDataAvailable(...data);
    },
    onStopRequest(request, status) {
      listener?.onStopRequest(request, status);
    },
  });
}

// Gecko makes one of these for each download it cannot show in the page.
export class DownloadDialog {
  QueryInterface = ChromeUtils.generateQI(["nsIHelperAppLauncherDialog"]);

  show(launcher) {
    launcher.promptForSaveDestination();
  }

  promptForSaveToFileAsync(launcher) {
    ask(launcher).catch(error => {
      console.error(error);
      launcher.saveDestinationAvailable(null);
    });
  }

  promptForSaveToFile() {
    throw Components.Exception("Not supported", Cr.NS_ERROR_NOT_AVAILABLE);
  }
}

// Without a file, the download goes away.
async function answer(entry, file) {
  const { launcher } = entry;
  entry.launcher = null;
  // From now on Gecko tells the download itself what goes wrong.
  launcher.setWebProgressListener(null);
  if (!file) {
    await discard(launcher);
    return;
  }
  // Only save. Foxcult never opens or runs a file.
  launcher.MIMEInfo.preferredAction = Ci.nsIMIMEInfo.saveToDisk;
  launcher.saveDestinationAvailable(file);
}

// path is what the user chose in the chooser, which asked before replacing a file. Without it the
// file goes to the Downloads folder, under a name that is still free.
commands.saveDownload = async ({ id, path }) => {
  const entry = entries.get(id);
  if (entry?.state !== "asking") {
    return;
  }
  entry.state = "running";
  // Gecko lists the download a moment after it has its place.
  entry.listed = new Promise(resolve => entry.list = resolve);
  try {
    if (!path) {
      await IOUtils.makeDirectory(entry.folder);
    }
    // This reserves the name with an empty file.
    const file = DownloadPaths.createNiceUniqueFile(
      new FileUtils.File(path || PathUtils.join(entry.folder, entry.name)));
    entry.path = file.path;
    // A file that the user chose to replace stays until the new one is complete.
    entry.replace = path && path !== file.path ? path : "";
    entry.name = PathUtils.filename(path || file.path);
    await answer(entry, file);
  } catch (error) {
    console.error(error);
    entry.state = "failed";
    if (entry.launcher) {
      await answer(entry, null);
    }
  }
  publish();
};

commands.cancelDownload = async ({ id }) => {
  const entry = entries.get(id);
  if (entry?.state === "asking") {
    if (entry.page) {
      refuse(entry.page);
    }
    const answered = [];
    for (const [other, waiting] of entries) {
      if (other === id || waiting.state === "asking" && refused.has(waiting.page)) {
        entries.delete(other); // It never started, so there is nothing to list.
        answered.push(answer(waiting, null));
      }
    }
    publish();
    await Promise.all(answered);
    return;
  }
  if (entry?.state === "running" || entry?.state === "cancelled") {
    entry.state = "cancelled";
    publish();
    // Also removes what has arrived.
    await (await entry.listed).finalize(true);
  }
  publish();
};

async function update(download) {
  const entry = Array.from(entries.values()).find(
    entry => entry.path === download.target.path && (!entry.download || entry.download === download));
  if (!entry) {
    return;
  }
  entry.download = download;
  entry.list(download);
  if (entry.state !== "running") {
    return;
  }
  entry.received = download.currentBytes;
  if (download.hasProgress) {
    entry.size = download.totalBytes;
  }
  if (download.succeeded) {
    entry.state = "done";
    if (entry.replace) {
      try {
        await IOUtils.move(entry.path, entry.replace);
        entry.path = entry.replace;
      } catch (error) {
        console.error(error); // The new file keeps its free name.
        entry.name = PathUtils.filename(entry.path);
      }
    }
  } else if (download.error) {
    entry.state = "failed";
  }
  publish();
}

Downloads.getList(Downloads.ALL)
  .then(list => list.addView({ onDownloadAdded: update, onDownloadChanged: update }))
  .catch(console.error);

// Foxcult is closing. Gecko would leave an unfinished download behind: an empty file with its name
// and a part beside it.
commands.removeUnfinished = async () => {
  await Promise.all(Array.from(entries, ([id, entry]) =>
    ["done", "failed"].includes(entry.state) ? null
      : commands.cancelDownload({ id }).catch(console.error)));
  tell("downloadsRemoved", {});
};

Components.manager.QueryInterface(Ci.nsIComponentRegistrar).registerFactory(
  Services.uuid.generateUUID(), "Foxcult DownloadDialog",
  "@mozilla.org/helperapplauncherdialog;1", {
    QueryInterface: ChromeUtils.generateQI(["nsIFactory"]),
    createInstance: iid => new DownloadDialog().QueryInterface(iid),
  });
