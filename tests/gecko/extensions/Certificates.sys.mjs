// Explains why a tab's secure connection failed, and lets the user go on to a site whose certificate
// is not valid, in one Space and until Foxcult closes. All of it comes from the failed request in
// Gecko's main process, never from a page's process. Gecko's own error page stays below the warning.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { eachBrowser } from "chrome://foxcult/content/Session.sys.mjs";

const { LOCATION_CHANGE_SAME_DOCUMENT, LOCATION_CHANGE_ERROR_PAGE } = Ci.nsIWebProgressListener;
const { ERROR_UNSET } = Ci.nsITransportSecurityInfo;
const overrides = Cc["@mozilla.org/security/certoverride;1"].getService(Ci.nsICertOverrideService);
const errors = Cc["@mozilla.org/nss_errors_service;1"].getService(Ci.nsINSSErrorsService);
const pins = Cc["@mozilla.org/security/publickeypinningservice;1"]
  .getService(Ci.nsIPublicKeyPinningService);

// Gecko's page has a button of its own that keeps an exception for good. Nothing but this module may
// add one, so also drop those that the button left in the profile.
Services.prefs.getDefaultBranch("security.certerror.").setBoolPref("hideAddException", true);
if (overrides.getOverrides().length) {
  overrides.clearAllOverrides();
}

// Whether a site has an exception in this container. Gecko keeps them, and our patch makes it apply
// one only in the container that it was made in.
const excepted = (uri, { userContextId }) => uri.schemeIs("https") && overrides.getOverrides().some(
  exception => exception.asciiHost === uri.asciiHost && exception.port === uri.port &&
               exception.originAttributes.userContextId === userContextId);

const forget = ({ asciiHost, port }, attributes) =>
  overrides.clearValidityOverride(asciiHost, port, attributes); // Also closes all connections.

// What an exception lets in must not outlive it: whoever answers could be someone else, and the
// browser would go on using their files on the real site. So the cache keeps nothing of it, and the
// site cannot install a worker that answers for it later.
function starting(channel) {
  const { URI: uri, loadInfo } = channel;
  if (!excepted(uri, loadInfo.originAttributes)) {
    return;
  }
  // The site may have come to insist on secure connections. Gecko misses that behind a proxy.
  if (loadInfo.hstsStatus) {
    forget(uri, loadInfo.originAttributes);
    return;
  }
  channel.loadFlags |= Ci.nsIRequest.INHIBIT_CACHING;
  if (loadInfo.internalContentPolicyType === Ci.nsIContentPolicy.TYPE_INTERNAL_SERVICE_WORKER) {
    channel.cancel(Cr.NS_ERROR_DOM_SECURITY_ERR);
  }
}

function errorName(status) {
  try {
    return errors.getErrorName(status);
  } catch {
    return ""; // Not about a secure connection.
  }
}

// Anyone can write anything in a certificate, such as line breaks and a text that says it is safe.
// So its names stay on one line, and quotation marks show where they end.
const plain = text => (text ?? "").replace(/[\p{C}\p{Z}“”]+/gu, " ").trim().slice(0, 64);
const quoted = text => plain(text) ? `“${plain(text)}”` : "not stated";

const day = time => new Date(time / 1000).toLocaleDateString(undefined, { dateStyle: "long" });

function reasonOf(name, host, cert) {
  const clock = ` This computer's date is ${day(Date.now() * 1000)}. If that is wrong, correct it ` +
                "and reload.";
  switch (name) {
    case "SEC_ERROR_EXPIRED_CERTIFICATE":
      return `Its certificate expired on ${day(cert.validity.notAfter)}.${clock}`;
    case "MOZILLA_PKIX_ERROR_NOT_YET_VALID_CERTIFICATE":
      return `Its certificate is not valid before ${day(cert.validity.notBefore)}.${clock}`;
    case "SSL_ERROR_BAD_CERT_DOMAIN":
      return plain(cert.commonName) && plain(cert.commonName) !== host
        ? `Its certificate belongs to another site: ${quoted(cert.commonName)}.`
        : "Its certificate belongs to another site.";
    case "MOZILLA_PKIX_ERROR_SELF_SIGNED_CERT":
      return "It made its certificate itself, so nobody else confirms whose it is.";
    case "SEC_ERROR_UNKNOWN_ISSUER":
      return "Its certificate comes from an issuer that Foxcult does not know.";
    case "SEC_ERROR_REVOKED_CERTIFICATE":
      return "The issuer of its certificate has withdrawn it.";
    case "MOZILLA_PKIX_ERROR_KEY_PINNING_FAILURE":
      return "Its certificate is not one that this site is known to use.";
  }
  return cert ? "Its certificate cannot be trusted."
    : "The two sides could not agree on a secure connection.";
}

let last = 0;
// Each browser's failed page load, until Gecko shows its error page, and the failure it then shows.
const failed = new WeakMap();
const shown = new WeakMap();

function ended(channel) {
  const { status, loadInfo, URI: uri, securityInfo } = channel;
  const browser = loadInfo.targetBrowsingContext?.top.embedderElement;
  if (!browser || loadInfo.externalContentPolicyType !== Ci.nsIContentPolicy.TYPE_DOCUMENT) {
    return;
  }
  failed.delete(browser); // A load that was stopped can have left one.
  const name = Components.isSuccessCode(status) ? "" : errorName(status);
  if (!name || !uri.schemeIs("https")) {
    return;
  }
  const cert = securityInfo?.serverCert;
  // Gecko only refuses an exception for some of these sites, so it must not come to one.
  const locked = loadInfo.hstsStatus || pins.hostHasPins(uri);
  // The certificate is the proxy's if that has not connected to the site yet.
  const { proxyInfo, httpProxyConnectResponseCode } = channel.QueryInterface(Ci.nsIProxiedChannel);
  const proxy = proxyInfo?.type === "https" && httpProxyConnectResponseCode !== 200 ? proxyInfo : null;
  const overridable = !!cert && !locked && !proxy &&
                      securityInfo.overridableErrorCategory !== ERROR_UNSET;
  failed.set(browser, { number: ++last, uri, attributes: loadInfo.originAttributes, name, cert, locked,
                        proxy, overridable });
}

function show(browser, failure) {
  if (!failure && !shown.has(browser)) {
    return;
  }
  failure ? shown.set(browser, failure) : shown.delete(browser);
  const tab = Number(browser.getAttribute("embedlite-tab"));
  if (!failure) {
    tell("unsafe", { tab });
    return;
  }
  const { number, uri, name, cert, locked, proxy, overridable } = failure;
  const reason = reasonOf(name, proxy?.host ?? uri.asciiHost, cert);
  tell("unsafe", { tab, failure: {
    number, site: uri.asciiHostPort, overridable, locked: locked && !proxy, certificate: !!cert,
    reason: proxy ? `Foxcult reaches it through the proxy ${proxy.host}:${proxy.port}, which did not `
                    + `prove who it is. ${reason}` : reason,
    details: [
      ...cert ? [
        `Issued to: ${quoted(cert.commonName || cert.organization)}`,
        `Issued by: ${quoted(cert.issuerCommonName || cert.issuerOrganization)}`,
        `Valid: ${day(cert.validity.notBefore)} to ${day(cert.validity.notAfter)}`,
      ] : [],
      `Error: ${name}`,
    ],
  } });
}

const watching = new WeakMap();
eachBrowser(browser => {
  if (watching.has(browser)) {
    return;
  }
  const listener = {
    QueryInterface: ChromeUtils.generateQI(["nsIWebProgressListener", "nsISupportsWeakReference"]),
    onLocationChange(progress, request, location, flags) {
      if (!progress.isTopLevel || flags & LOCATION_CHANGE_SAME_DOCUMENT) {
        return;
      }
      const failure = failed.get(browser);
      failed.delete(browser);
      show(browser, flags & LOCATION_CHANGE_ERROR_PAGE &&
                    failure?.uri.equalsExceptRef(location) ? failure : null);
    },
  };
  watching.set(browser, listener); // The browser only keeps a weak reference.
  browser.addProgressListener(listener, Ci.nsIWebProgress.NOTIFY_LOCATION);
  // A tab that crashed gets a new browser, which has not failed yet.
  tell("unsafe", { tab: Number(browser.getAttribute("embedlite-tab")) });
});

// The browser of a tab that still shows this failure.
function browserOf({ tab, number }) {
  const browser = Services.wm.getMostRecentWindow("embedlite:browser")
    .document.querySelector(`browser[embedlite-tab="${Number(tab)}"]`);
  return browser && shown.get(browser)?.number === number ? browser : null;
}

commands.acceptCertificate = async command => {
  const browser = browserOf(command);
  const { uri, attributes, cert, overridable } = shown.get(browser) ?? {};
  if (!overridable || !browser.currentURI.equalsExceptRef(uri)) {
    return;
  }
  // Only for this certificate, and Gecko forgets it when it stops.
  overrides.rememberValidityOverride(uri.asciiHost, uri.port, attributes, cert, true);
  browser.reload();
};

// For a failure without a page before it.
commands.leaveFailure = async command => {
  browserOf(command)?.fixupAndLoadURIString("about:blank", {
    loadFlags: Ci.nsIWebNavigation.LOAD_FLAGS_REPLACE_HISTORY,
    triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
  });
};

// Whether the user went on to this principal's site in its Space.
export const isAccepted = ({ URI: uri, originAttributes }) => excepted(uri, originAttributes);
export const forgetCertificate = ({ URI: uri, originAttributes }) => forget(uri, originAttributes);

for (const [topic, observe] of [["http-on-before-connect", starting], ["http-on-stop-request", ended]]) {
  Services.obs.addObserver(subject => observe(subject.QueryInterface(Ci.nsIHttpChannel)), topic);
}
