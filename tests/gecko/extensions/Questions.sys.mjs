// Questions a page puts to the user: a permission, a link to another program, a script that does
// not stop. The host shows the selected tab's first question and sends back the answer.
// EmbedLite's own prompts send these to a phone browser's window messages and keep a request
// that never gets an answer, which then holds up every later question from that site.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { setTimeout } from "resource://gre/modules/Timer.sys.mjs";

const { ALLOW_ACTION, DENY_ACTION } = Ci.nsIPermissionManager;

// By number. Each has its tab, its browser and the answers that wait for it.
const questions = new Map();
let last = 0;

function publish() {
  for (const [number, question] of questions) {
    if (!question.browser.isConnected) {
      forget(number, false); // Its tab has closed.
    }
  }
  tell("questions", {
    questions: Array.from(questions, ([number, { tab, kind, site, url }]) =>
      ({ number, tab, kind, site, url })),
  });
}

function forget(number, ...answer) {
  const question = questions.get(number);
  questions.delete(number);
  question?.answers.forEach(reply => reply(...answer));
}

// A page that moves on takes its questions with it, unanswered.
const watching = new WeakMap();
function watch(browser) {
  if (watching.has(browser)) {
    return;
  }
  const listener = {
    QueryInterface: ChromeUtils.generateQI(["nsIWebProgressListener", "nsISupportsWeakReference"]),
    onLocationChange(progress, request, location, flags) {
      if (progress.isTopLevel && !(flags & Ci.nsIWebProgressListener.LOCATION_CHANGE_SAME_DOCUMENT)) {
        drop(question => question.browser === browser);
      }
    },
  };
  watching.set(browser, listener); // The browser only keeps a weak reference.
  browser.addProgressListener(listener, Ci.nsIWebProgress.NOTIFY_LOCATION);
}

function drop(matches) {
  for (const [number, question] of questions) {
    if (matches(question)) {
      forget(number, false);
    }
  }
  publish();
}

// reply(yes, remember) gets the answer. A page that asks the same again waits for the same answer.
function ask(browser, { url = "", ...details }, reply) {
  details.url = url;
  const tab = Number(browser?.getAttribute("embedlite-tab"));
  if (!tab || !browser.isConnected) {
    reply(false);
    return 0;
  }
  for (const [number, question] of questions) {
    if (question.browser === browser && ["kind", "site", "url"].every(
      key => question[key] === details[key])) {
      question.answers.push(reply);
      return number;
    }
  }
  watch(browser);
  questions.set(++last, { ...details, tab, browser, answers: [reply] });
  publish();
  return last;
}

commands.answerQuestion = async ({ number, yes, remember }) => {
  forget(number, !!yes, !!remember);
  publish();
};

function siteOf(uri) {
  try {
    return uri.displayHostPort;
  } catch {
    return "";
  }
}

const PERMISSIONS = { geolocation: "location", "desktop-notification": "notifications" };

class PermissionPrompt {
  QueryInterface = ChromeUtils.generateQI(["nsIContentPermissionPrompt"]);

  prompt(request) {
    const types = request.types.QueryInterface(Ci.nsIArray);
    const type = types.length === 1 ? types.queryElementAt(0, Ci.nsIContentPermissionType).type : "";
    const { principal } = request;
    const site = principal.isContentPrincipal ? siteOf(principal.URI) : "";
    if (!PERMISSIONS[type] || !site) {
      request.cancel();
      return;
    }
    const known = Services.perms.testExactPermissionFromPrincipal(principal, type);
    if (known === ALLOW_ACTION || known === DENY_ACTION) {
      known === ALLOW_ACTION ? request.allow() : request.cancel();
      return;
    }
    ask(request.element, { kind: PERMISSIONS[type], site }, (yes, remember) => {
      if (remember && !principal.privateBrowsingId) {
        Services.perms.addFromPrincipal(principal, type, yes ? ALLOW_ACTION : DENY_ACTION);
      }
      yes ? request.allow() : request.cancel();
    });
  }
}

// Gecko asks this before it hands a link to another program. The host finds and starts the
// program, because Gecko's Qt port cannot.
class ProgramChooser {
  QueryInterface = ChromeUtils.generateQI(["nsIContentDispatchChooser"]);

  async handleURI(handler, uri, principal, context) {
    const site = principal?.isContentPrincipal ? siteOf(principal.URI) : "";
    if (!site || !context?.topFrameElement) {
      return; // Only pages ask. Nothing else in Foxcult opens these links.
    }
    const permission = `open-protocol-handler^${uri.scheme}`;
    const open = () => tell("launch", { url: uri.spec });
    const known = Services.perms.testExactPermissionFromPrincipal(principal, permission);
    if (known === ALLOW_ACTION || known === DENY_ACTION) {
      if (known === ALLOW_ACTION) {
        open();
      }
      return;
    }
    ask(context.topFrameElement, { kind: "program", site, url: uri.spec }, (yes, remember) => {
      if (remember && !principal.privateBrowsingId) {
        Services.perms.addFromPrincipal(principal, permission, yes ? ALLOW_ACTION : DENY_ACTION);
      }
      if (yes) {
        open();
      }
    });
  }
}

// Each hang Gecko reports, and its question while one is shown.
const hangs = new Map();
const WAIT = 10000;

function askAboutHang(report) {
  const browser = report.scriptBrowser;
  if (!browser?.isConnected) {
    hangs.delete(report);
    return;
  }
  hangs.set(report, ask(browser, { kind: "stuck", site: siteOf(browser.currentURI) }, stop => {
    if (!hangs.has(report)) {
      return; // The script finished.
    }
    if (stop) {
      hangs.delete(report);
      report.terminateScript();
      return;
    }
    // Gecko reports a hang once. Ask again if the script is still running later.
    report.userCanceled();
    hangs.set(report, 0);
    setTimeout(() => hangs.get(report) === 0 && askAboutHang(report), WAIT);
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
  if (number) {
    questions.delete(number);
    publish();
  }
}, "clear-hang-report");

// Replace EmbedLite's components for every request from now on.
const registrar = Components.manager.QueryInterface(Ci.nsIComponentRegistrar);
for (const [contract, Component] of [
  ["@mozilla.org/content-permission/prompt;1", PermissionPrompt],
  ["@mozilla.org/content-dispatch-chooser;1", ProgramChooser],
]) {
  registrar.registerFactory(Services.uuid.generateUUID(), `Foxcult ${Component.name}`, contract, {
    QueryInterface: ChromeUtils.generateQI(["nsIFactory"]),
    createInstance: iid => new Component().QueryInterface(iid),
  });
}
