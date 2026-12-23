// What a page shows and then waits for: alert(), confirm(), prompt(), whether to send a form again,
// and HTTP logins. The host shows a tab's first dialog over it and sends back the answer.
// EmbedLite's own prompts send phone-browser messages that Foxcult's window does not receive, so
// that the page waits for ever.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { siteOf } from "chrome://foxcult/content/Questions.sys.mjs";

// Longer text from a site is cut.
const TEXT = 10000;
const REALM = 150;
// After this many refused logins from one site, the tab offers to stop asking.
const LOGINS = 2;

// By number. Each has its tab, its browser and the replies that wait for its answer.
const dialogs = new Map();
let last = 0;
// For each browser, how many logins from each site the user refused, or Infinity once stopped.
const refusals = new WeakMap();

function publish() {
  tell("dialogs", {
    dialogs: Array.from(dialogs, ([number, { tab, look }]) => ({ number, tab, ...look })),
  });
}

// answer is what the user chose, or nothing when the dialog went away unanswered.
function close(number, answer) {
  const dialog = dialogs.get(number);
  if (!dialog) {
    return false;
  }
  dialogs.delete(number);
  dialog.replies.forEach((reply, index) => reply(answer, index === 0));
  return true;
}

function drop(matches) {
  let dropped = false;
  for (const [number, dialog] of dialogs) {
    if (matches(dialog)) {
      dropped = close(number) || dropped;
    }
  }
  if (dropped) {
    publish();
  }
}

// A page that moves on takes its dialogs with it, and so does a closed tab.
const watching = new WeakMap();
const windows = new WeakSet();
function watch(browser) {
  if (watching.has(browser)) {
    return;
  }
  const window = browser.documentGlobal;
  if (!windows.has(window)) {
    windows.add(window);
    new window.MutationObserver(() => drop(dialog => !dialog.browser.isConnected))
      .observe(window.document.documentElement, { childList: true, subtree: true });
  }
  const listener = {
    QueryInterface: ChromeUtils.generateQI(["nsIWebProgressListener", "nsISupportsWeakReference"]),
    onLocationChange(progress, request, location, flags) {
      if (progress.isTopLevel && !(flags & Ci.nsIWebProgressListener.LOCATION_CHANGE_SAME_DOCUMENT)) {
        drop(dialog => dialog.browser === browser);
      }
    },
  };
  watching.set(browser, listener); // The browser only keeps a weak reference.
  browser.addProgressListener(listener, Ci.nsIWebProgress.NOTIFY_LOCATION);
}

// look is what the host shows, and reply(answer, first) gets the answer. Those with the same key in
// a tab share one dialog. Returns the dialog's number, or 0 if nothing can show it: closed tabs and
// pages that are not tabs, such as an add-on's own, get no answer straight away.
function show(browser, look, reply, { actor, key } = {}) {
  const tab = Number(browser?.getAttribute("embedlite-tab"));
  if (!tab || !browser.isConnected) {
    reply();
    return 0;
  }
  watch(browser);
  for (const [number, dialog] of dialogs) {
    if (key && dialog.browser === browser && dialog.key === key) {
      dialog.replies.push(reply);
      return number;
    }
  }
  dialogs.set(++last, { tab, browser, look, replies: [reply], actor, key });
  publish();
  return last;
}

export class PromptParent extends JSWindowActorParent {
  receiveMessage({ data: args }) {
    const kind = { __proto__: null, alert: "alert", alertCheck: "alert", confirm: "confirm",
                   confirmCheck: "confirm", confirmEx: "confirm", prompt: "prompt" }[args.promptType];
    // Other kinds do not come from pages.
    if (!kind) {
      return { ok: false, buttonNumClicked: 1 };
    }
    const principal = this.manager.documentPrincipal;
    const look = {
      kind,
      // A sandboxed frame has no site of its own, but was made by one.
      site: siteOf(principal) || siteOf(principal?.precursorPrincipal),
      // confirmEx is Gecko asking, such as before it sends a form again, not the page.
      own: args.promptType === "confirmEx",
      text: String(args.text ?? "").slice(0, TEXT),
      value: String(args.value ?? "").slice(0, TEXT),
      // Gecko offers to stop a page that asks again and again.
      check: String(args.checkLabel ?? ""),
      accept: args.button0Label ?? "",
    };
    return new Promise(resolve => show(this.browsingContext.top.embedderElement, look, answer => {
      resolve({
        ok: !!answer?.yes,
        buttonNumClicked: answer?.yes ? 0 : 1,
        value: answer?.value ?? "",
        checked: !!answer?.checked,
      });
    }, { actor: this }));
  }

  // The frame or its process has gone.
  didDestroy() {
    drop(dialog => dialog.actor === this);
  }
}

// The site that wants a login, with its scheme unless it is the page's own over https.
function loginSite(channel, browser) {
  const { URI: uri } = channel;
  const page = channel.loadInfo.isTopLevelLoad ? uri : browser.currentURI;
  const host = uri.displayHostPort;
  return uri.schemeIs("https") && uri.prePath === page.prePath ? host : `${uri.scheme}://${host}`;
}

// The address of a new page that wants a login before it comes. The host shows it and hides the page
// before, which would otherwise seem to ask.
function arriving({ URI: uri, loadInfo }) {
  return loadInfo.isTopLevelLoad ? uri.mutate().setUserPass("").finalize().spec : "";
}

// Gecko asks this for every HTTP login. Nothing is saved, and the password goes to Gecko alone.
class LoginPrompt {
  QueryInterface = ChromeUtils.generateQI(["nsIAuthPrompt2"]);

  asyncPromptAuth(channel, callback, context, level, authInfo) {
    let number = 0;
    let reply;
    let done = false;
    const cancel = userCanceled => {
      if (!done) {
        done = true;
        callback.onAuthCancelled(context, userCanceled);
      }
    };
    const browser = channel.loadInfo.browsingContext?.top.embedderElement;
    const proxy = !!(authInfo.flags & Ci.nsIAuthInformation.AUTH_PROXY);
    const info = proxy && channel.QueryInterface(Ci.nsIProxiedChannel).proxyInfo;
    const { scheme, hostPort } = channel.URI; // Not prePath, which has the address's own login too.
    const from = proxy ? `${info.host}:${info.port}` : `${scheme}://${hostPort}`;
    const refused = browser && (refusals.get(browser) ?? refusals.set(browser, new Map()).get(browser));
    // Gecko expects the answer after this returns.
    Services.tm.dispatchToMainThread(() => {
      if (done || !browser || refused.get(from) === Infinity) {
        cancel(true);
        return;
      }
      const look = {
        kind: "login",
        site: proxy ? from : loginSite(channel, browser),
        address: proxy ? "" : arriving(channel),
        proxy,
        exposed: proxy ? info.type !== "https" : !channel.URI.schemeIs("https"),
        text: authInfo.realm.slice(0, REALM),
        value: authInfo.username,
        check: refused.get(from) >= LOGINS ? "Do not ask again in this tab" : "",
      };
      reply = (answer, first) => {
        if (!answer?.yes) {
          if (answer && first) {
            refused.set(from, answer.checked ? Infinity : (refused.get(from) ?? 0) + 1);
          }
          cancel(!!answer);
          return;
        }
        refused.delete(from);
        done = true;
        let name = answer.value;
        const slash = name.indexOf("\\");
        if (authInfo.flags & Ci.nsIAuthInformation.NEED_DOMAIN && slash >= 0) {
          authInfo.domain = name.slice(0, slash);
          name = name.slice(slash + 1);
        }
        authInfo.username = name;
        authInfo.password = answer.password;
        callback.onAuthAvailable(context, authInfo);
      };
      // Several requests of a page, such as for its pictures, wait for one login.
      number = show(browser, look, reply, { key: `${from} ${authInfo.realm}` });
    });
    return {
      QueryInterface: ChromeUtils.generateQI(["nsICancelable"]),
      cancel() {
        const replies = dialogs.get(number)?.replies;
        if (replies) {
          replies.splice(replies.indexOf(reply), 1);
          if (!replies.length) {
            dialogs.delete(number);
            publish();
          }
        }
        cancel(false);
      },
    };
  }

  // Only old callers, not pages, wait for a login this way.
  promptAuth() {
    return false;
  }
}

commands.answerDialog = async ({ number, yes, value, password, checked }) => {
  if (close(number, { yes: !!yes, value, password, checked: !!checked })) {
    publish();
  }
};

ChromeUtils.unregisterWindowActor("Prompt"); // EmbedLite's.
ChromeUtils.registerWindowActor("Prompt", {
  parent: { esModuleURI: "chrome://foxcult/content/Dialogs.sys.mjs" },
  child: { esModuleURI: "chrome://foxcult/content/PromptChild.sys.mjs" },
  allFrames: true,
});

const factory = {
  QueryInterface: ChromeUtils.generateQI(["nsIPromptFactory"]),
  getPrompt: (window, iid) => new LoginPrompt().QueryInterface(iid),
};
Components.manager.QueryInterface(Ci.nsIComponentRegistrar).registerFactory(
  Services.uuid.generateUUID(), "Foxcult logins", "@mozilla.org/passwordmanager/authpromptfactory;1", {
    QueryInterface: ChromeUtils.generateQI(["nsIFactory"]),
    createInstance: iid => factory.QueryInterface(iid),
  });
