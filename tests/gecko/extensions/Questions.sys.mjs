// Questions a page puts to the user: a permission, a link to another program, a script that does
// not stop, files to upload. The host shows the selected tab's first question and sends back the
// answer.
// EmbedLite's own prompts send these to a phone browser's window messages and keep a request
// that never gets an answer, which then holds up every later question from that site.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { forgetCertificate, isAccepted } from "chrome://foxcult/content/Certificates.sys.mjs";
import { setTimeout } from "resource://gre/modules/Timer.sys.mjs";

const { FileUtils } = ChromeUtils.importESModule("resource://gre/modules/FileUtils.sys.mjs");

const { ALLOW_ACTION, DENY_ACTION } = Ci.nsIPermissionManager;
// A page cannot pile up more questions than this in its tab.
const MOST = 5;

// By number. Each has its tab, its browser and the replies that wait for its answer.
const questions = new Map();
let last = 0;
// What each tab's page was refused without Remember. Like Firefox, it is not asked again until
// the page moves on.
const refused = new WeakMap();

function publish() {
  tell("questions", {
    questions: Array.from(questions, ([number, { tab, kind, site, url, host, multiple }]) =>
      ({ number, tab, kind, site, url, host, multiple })),
  });
}

// answer is { yes, remember, files }, or nothing when the question went away unanswered.
function forget(number, answer) {
  const question = questions.get(number);
  if (!question) {
    return false;
  }
  questions.delete(number);
  if (answer && !answer.yes && !answer.remember && !["stuck", "file"].includes(question.kind)) {
    refused.get(question.browser)?.add(question.key);
  }
  for (const reply of question.replies) {
    try {
      reply(answer ?? {});
    } catch (error) {
      console.error(error); // Gecko refuses answers for a request whose tab has gone.
    }
  }
  return true;
}

function drop(matches) {
  let dropped = false;
  for (const [number, question] of questions) {
    if (matches(question)) {
      dropped = forget(number) || dropped;
    }
  }
  if (dropped) {
    publish();
  }
}

// A page that moves on takes its questions and refusals with it, and so does a closed tab.
const watching = new WeakMap();
const windows = new WeakSet();
function watch(browser) {
  if (watching.has(browser)) {
    return;
  }
  const window = browser.documentGlobal;
  if (!windows.has(window)) {
    windows.add(window);
    new window.MutationObserver(() => drop(question => !question.browser.isConnected))
      .observe(window.document.documentElement, { childList: true, subtree: true });
  }
  const listener = {
    QueryInterface: ChromeUtils.generateQI(["nsIWebProgressListener", "nsISupportsWeakReference"]),
    onLocationChange(progress, request, location, flags) {
      if (progress.isTopLevel && !(flags & Ci.nsIWebProgressListener.LOCATION_CHANGE_SAME_DOCUMENT)) {
        refused.get(browser).clear();
        drop(question => question.browser === browser);
      }
    },
  };
  watching.set(browser, listener); // The browser only keeps a weak reference.
  refused.set(browser, new Set());
  browser.addProgressListener(listener, Ci.nsIWebProgress.NOTIFY_LOCATION);
}

// reply({ yes, remember, files }) gets the answer. A page that asks the same again waits for the same
// answer. Returns the question's number, or 0 if the answer was no straight away.
export function ask(browser, { kind, site, url = "", host, multiple }, reply) {
  const tab = Number(browser?.getAttribute("embedlite-tab"));
  // Closed tabs and pages that are not tabs, such as an add-on's own, cannot be asked.
  if (!tab || !browser.isConnected) {
    reply({});
    return 0;
  }
  watch(browser);
  const key = `${kind} ${site} ${url.split(":")[0]}`;
  const mine = Array.from(questions).filter(([, question]) => question.browser === browser);
  const same = mine.find(([, question]) => question.kind === kind && question.site === site &&
                                          question.url === url);
  if (same) {
    same[1].replies.push(reply);
    return same[0];
  }
  if (refused.get(browser).has(key) || mine.length >= MOST) {
    reply({});
    return 0;
  }
  questions.set(++last, { kind, site, url, host, multiple, key, tab, browser, replies: [reply] });
  publish();
  return last;
}

commands.answerQuestion = async ({ number, yes, remember, files }) => {
  if (forget(number, { yes: !!yes, remember: !!remember, files })) {
    publish();
  }
};

export function siteOf(principal) {
  try {
    return principal?.isContentPrincipal ? principal.URI.displayHostPort : "";
  } catch {
    return "";
  }
}

const PERMISSIONS = { geolocation: "location", "desktop-notification": "notifications",
                      popup: "window" };

class PermissionPrompt {
  QueryInterface = ChromeUtils.generateQI(["nsIContentPermissionPrompt"]);

  prompt(request) {
    const types = request.types.QueryInterface(Ci.nsIArray);
    const type = types.length === 1 ? types.queryElementAt(0, Ci.nsIContentPermissionType).type : "";
    // A frame asks on behalf of the page around it, which keeps the answer.
    const principal = PERMISSIONS[type] ? request.getDelegatePrincipal(type) : null;
    const site = siteOf(principal);
    // Like Firefox, notifications are asked about only after a click or a key.
    if (!site || request.isRequestDelegatedToUnsafeThirdParty ||
        type === "desktop-notification" && !request.hasValidTransientUserGestureActivation) {
      request.cancel();
      return;
    }
    const known = Services.perms.testExactPermissionFromPrincipal(principal, type);
    if (known === ALLOW_ACTION || known === DENY_ACTION) {
      known === ALLOW_ACTION ? request.allow() : request.cancel();
      return;
    }
    ask(request.element, { kind: PERMISSIONS[type], site }, ({ yes, remember }) => {
      if (remember && !principal.privateBrowsingId) {
        Services.perms.addFromPrincipal(principal, type, yes ? ALLOW_ACTION : DENY_ACTION);
      }
      yes ? request.allow() : request.cancel();
    });
  }
}

// The answers that a tab's site keeps.
const PROGRAM = "open-protocol-handler^";
const remembered = principal => Services.perms.getAllForPrincipal(principal)
  .filter(({ type, capability }) => (PERMISSIONS[type] || type.startsWith(PROGRAM)) &&
                                    (capability === ALLOW_ACTION || capability === DENY_ACTION));

const browserOf = tab => Services.wm.getMostRecentWindow("embedlite:browser")
  .document.querySelector(`browser[embedlite-tab="${Number(tab)}"]`);

function principalOf(tab) {
  const { contentPrincipal, currentURI } = browserOf(tab);
  // An error page has no site of its own, only the address that failed.
  return siteOf(contentPrincipal) ? contentPrincipal : Services.scriptSecurityManager
    .createContentPrincipal(currentURI, contentPrincipal.originAttributes);
}

commands.listAnswers = async ({ tab }) => {
  const principal = principalOf(tab);
  tell("answers", {
    tab, site: siteOf(principal),
    answers: [
      ...isAccepted(principal) ? [{ type: "certificate", kind: "certificate", yes: true }] : [],
      ...remembered(principal).map(({ type, capability }) => ({
        type, kind: PERMISSIONS[type] ?? "program", scheme: type.split("^")[1] ?? "",
        yes: capability === ALLOW_ACTION,
      })),
    ],
  });
};

commands.forgetAnswer = async ({ tab, type }) => {
  const principal = principalOf(tab);
  if (type === "certificate" && isAccepted(principal)) {
    forgetCertificate(principal);
    browserOf(tab).reload(); // The warning comes back.
  }
  for (const permission of remembered(principal)) {
    if (permission.type === type) {
      Services.perms.removePermission(permission);
    }
  }
  await commands.listAnswers({ tab });
};

// Gecko asks this before it hands a link to another program. The host finds and starts the
// program, because Gecko's Qt port cannot.
class ProgramChooser {
  QueryInterface = ChromeUtils.generateQI(["nsIContentDispatchChooser"]);

  async handleURI(handler, uri, principal, context) {
    const site = siteOf(principal);
    if (!site || !context?.topFrameElement) {
      return; // Only pages ask. Nothing else in Foxcult opens these links.
    }
    const permission = PROGRAM + uri.scheme;
    const open = () => tell("launch", { url: uri.spec });
    const known = Services.perms.testExactPermissionFromPrincipal(principal, permission);
    if (known === ALLOW_ACTION || known === DENY_ACTION) {
      if (known === ALLOW_ACTION) {
        open();
      }
      return;
    }
    ask(context.topFrameElement, { kind: "program", site, url: uri.spec }, ({ yes, remember }) => {
      if (remember && !principal.privateBrowsingId) {
        Services.perms.addFromPrincipal(principal, permission, yes ? ALLOW_ACTION : DENY_ACTION);
      }
      if (yes) {
        open();
      }
    });
  }
}

// <input type=file>. Gecko's own picker would open a second window. Only files can be chosen.
class FilePicker {
  QueryInterface = ChromeUtils.generateQI(["nsIFilePicker"]);
  paths = [];

  init(browsingContext, title, mode) {
    this.context = browsingContext.top;
    this.mode = mode;
  }

  // The chooser shows every file.
  appendFilters() {}
  appendFilter() {}
  appendRawFilter() {}

  open(callback) {
    const done = paths => Services.tm.dispatchToMainThread(() => {
      this.paths = paths;
      callback.done(paths.length ? Ci.nsIFilePicker.returnOK : Ci.nsIFilePicker.returnCancel);
    });
    const { modeOpen, modeOpenMultiple } = Ci.nsIFilePicker;
    if (this.mode !== modeOpen && this.mode !== modeOpenMultiple) {
      done([]); // A folder.
      return;
    }
    const multiple = this.mode === modeOpenMultiple;
    const site = siteOf(this.context.currentWindowGlobal?.documentPrincipal);
    ask(this.context.embedderElement, { kind: "file", site, multiple },
        ({ files = [] }) => done(multiple ? files : files.slice(0, 1)));
  }

  get file() {
    return this.paths.length ? new FileUtils.File(this.paths[0]) : null;
  }

  get files() {
    return this.paths.map(path => new FileUtils.File(path)).values();
  }
}

// Each hang Gecko reports, with the number of its question or, while the user waits, a token.
const hangs = new Map();
const WAIT = 10000;

function askAboutHang(report) {
  let browser;
  try {
    browser = report.scriptBrowser;
  } catch {} // The process has gone.
  let site = "";
  try {
    site = browser.currentURI.displayHostPort;
  } catch {} // A page without a host, or no browser.
  if (!browser?.isConnected || !Number(browser.getAttribute("embedlite-tab"))) {
    hangs.delete(report);
    return;
  }
  hangs.set(report, ask(browser, { kind: "stuck", site }, ({ yes: stop }) => {
    if (!hangs.has(report)) {
      return; // The script finished.
    }
    if (stop) {
      hangs.delete(report);
      report.terminateScript();
      return;
    }
    // Gecko reports a hang once. Ask again if the script is still running later.
    const waiting = {};
    hangs.set(report, waiting);
    setTimeout(() => hangs.get(report) === waiting && askAboutHang(report), WAIT);
  }));
}

Services.obs.addObserver(subject => {
  const report = subject.QueryInterface(Ci.nsIHangReport);
  if (!hangs.has(report)) {
    askAboutHang(report);
  }
}, "process-hang-report");

Services.obs.addObserver(subject => {
  const report = subject.QueryInterface(Ci.nsIHangReport);
  const number = hangs.get(report);
  hangs.delete(report);
  if (typeof number === "number" && questions.delete(number)) {
    publish();
  }
}, "clear-hang-report");

// Replace EmbedLite's and Gecko's own components for every request from now on.
const registrar = Components.manager.QueryInterface(Ci.nsIComponentRegistrar);
for (const [contract, Component] of [
  ["@mozilla.org/content-permission/prompt;1", PermissionPrompt],
  ["@mozilla.org/content-dispatch-chooser;1", ProgramChooser],
  ["@mozilla.org/filepicker;1", FilePicker],
]) {
  registrar.registerFactory(Services.uuid.generateUUID(), `Foxcult ${Component.name}`, contract, {
    QueryInterface: ChromeUtils.generateQI(["nsIFactory"]),
    createInstance: iid => new Component().QueryInterface(iid),
  });
}
