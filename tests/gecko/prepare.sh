#!/usr/bin/env bash
# Prepare a disposable source tree. Never patch the caller's checkout.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
dest=${1:?Usage: prepare.sh NEW_DIRECTORY FIREFOX_SOURCE_TAR_XZ}
archive=$(realpath "${2:?Missing Mozilla source archive}")
sha512=3e9f1f8e7c14d1994f4896702a50b46c1a3c7c7b696a080112f5ab3fdf0fcdd41ade4e81f9abafe2d3824cf1dfb16b5c09e5eaec12a05a733906f1483395565d
printf '%s  %s\n' "$sha512" "$archive" | sha512sum -c -
mkdir -- "$dest"
cd -- "$dest"
checkout() {
    git init -q "$1"
    git -C "$1" fetch -q --depth=1 "https://github.com/sailfishos/$2.git" "$3"
    git -C "$1" checkout -q --detach "$3"
}
checkout runtime gecko-embedlite c2ecfe119547012dac5277124237aa50f812a7c2
checkout view qtmozembed fbd94ace7045888c2842ec49e6f482b33c8643b3

export GIT_CEILING_DIRECTORIES="$PWD/runtime"
cd runtime/gecko-dev
tar -xJf "$archive" --strip-components=1 --no-same-owner
for patch in ../rpm/0*.patch; do
    # Skip file search providers, the CORS override, ARM and Scratchbox changes.
    case ${patch##*/} in
        0022-*|0037-*|0070-*|0071-*) continue ;;
    esac
    git apply --whitespace=nowarn "$patch"
done
sed -i -e 's/"Qt5\([A-Za-z]*\)"/"Qt6\1"/g' \
       -e 's/"moc-qt5"/"moc-qt6"/g' -e 's/"rcc-qt5"/"rcc-qt6"/g' toolkit/moz.configure
# Qt 6 already declares the position metatype.
sed -i '/^Q_DECLARE_METATYPE(QGeoPositionInfo)$/d' dom/system/qt/QTMLocationProvider.cpp
cp "$here/app-system-headers.mozbuild" mobile/sailfishos/
# EmbedLite does not load desktop Firefox's Linux sandbox defaults.
cat >> mobile/sailfishos/embedding.js <<'PREFS'

pref("security.sandbox.content.level", 6);
pref("security.sandbox.socket.process.level", 2);
// Keep extension code out of the process that owns the window.
pref("extensions.webextensions.remote", true);
// Firefox desktop requires signed add-ons in its own defaults. EmbedLite does not.
pref("xpinstall.signatures.required", true);
pref("extensions.langpacks.signatures.required", true);
// EmbedLite's defaults suit phones. Lay pages out at the window's width, at their own
// text size, and report touch support only with a touch screen.
pref("dom.meta-viewport.enabled", false);
pref("font.size.inflation.minTwips", 0);
pref("dom.w3c_touch_events.enabled", 2);
// The rest of this file undoes other phone choices. README.md lists what stays and why.
// Security and privacy, as in Firefox desktop.
pref("network.cookie.cookieBehavior", 5);
pref("network.cookie.cookieBehavior.pbmode", 5);
pref("privacy.userContext.enabled", true);
pref("privacy.trackingprotection.fingerprinting.enabled", true);
pref("privacy.trackingprotection.cryptomining.enabled", true);
pref("privacy.trackingprotection.harmfuladdon.enabled", true);
pref("security.OCSP.enabled", 1);
pref("security.external_protocol_requires_permission", true);
pref("network.protocol-handler.warn-external-default", true);
pref("security.allow_parent_unrestricted_js_loads", false);
pref("extensions.blocklist.enabled", true);
pref("extensions.experiments.enabled", false);
// Ask before an add-on gets more permissions. Without this Gecko grants them silently.
pref("extensions.webextOptionalPermissionPrompts", true);
pref("extensions.dataCollectionPermissions.enabled", true);
// Check an add-on's signature before asking about the site it came from.
pref("extensions.postDownloadThirdPartyPrompt", true);
// Update add-ons daily. These are Firefox's addresses with its application ID filled in,
// because Mozilla offers nothing to EmbedLite's own ID.
pref("extensions.update.enabled", true);
pref("extensions.update.url", "https://versioncheck.addons.mozilla.org/update/VersionCheck.php?reqVersion=%REQ_VERSION%&id=%ITEM_ID%&version=%ITEM_VERSION%&maxAppVersion=%ITEM_MAXAPPVERSION%&status=%ITEM_STATUS%&appID=%7Bec8030f7-c20a-464f-9b0e-13a3a9e97384%7D&appVersion=%APP_VERSION%&appOS=%APP_OS%&appABI=%APP_ABI%&locale=%APP_LOCALE%&currentAppVersion=%CURRENT_APP_VERSION%&updateType=%UPDATE_TYPE%&compatMode=%COMPATIBILITY_MODE%");
pref("extensions.update.background.url", "https://versioncheck-bg.addons.mozilla.org/update/VersionCheck.php?reqVersion=%REQ_VERSION%&id=%ITEM_ID%&version=%ITEM_VERSION%&maxAppVersion=%ITEM_MAXAPPVERSION%&status=%ITEM_STATUS%&appID=%7Bec8030f7-c20a-464f-9b0e-13a3a9e97384%7D&appVersion=%APP_VERSION%&appOS=%APP_OS%&appABI=%APP_ABI%&locale=%APP_LOCALE%&currentAppVersion=%CURRENT_APP_VERSION%&updateType=%UPDATE_TYPE%&compatMode=%COMPATIBILITY_MODE%");
// Foxcult shows no add-on descriptions or ratings, so do not fetch them.
pref("extensions.getAddons.cache.enabled", false);
pref("browser.download.skipConfirmLaunchExecutable", false);
pref("webgl.force-enabled", false);
pref("dom.disable_window_flip", true);
pref("dom.storage.enable_unsupported_legacy_implementation", false);
pref("browser.dom.window.dump.enabled", false);
// A desktop's memory, disk, network and screen.
pref("browser.cache.disk.capacity", 256000);
pref("browser.cache.disk.max_entry_size", 51200);
pref("browser.cache.memory.capacity", -1);
pref("image.cache.size", 20971520);
pref("network.http.max-connections", 900);
pref("network.http.max-persistent-connections-per-proxy", 32);
pref("network.buffer.cache.size", 32768);
pref("media.cache_size", 512000);
pref("media.cache_resume_threshold", 30);
pref("media.cache_readahead_limit", 60);
pref("media.video-queue.default-size", 10);
pref("javascript.options.gc_on_memory_pressure", true);
pref("gfx.color_management.mode", 2);
pref("webgl.msaa-samples", 4);
pref("layout.reflow.synthMouseMove", true);
pref("layout.spellcheckDefault", 1);
pref("dom.w3c_touch_events.legacy_apis.enabled", false);
pref("formhelper.autozoom", false);
// Offer to stop a page whose script runs for 10 seconds, as Firefox desktop does. EmbedLite turns off
// the watchdog that notices it, as B2G did.
pref("dom.use_watchdog", true);
pref("dom.max_script_run_time", 10);
// A PDF reports what a search in it found, as other pages do.
pref("embedlite.pdfjs.integratedFind", true);
PREFS

# EmbedLite tells sites that it is a phone. Send the same user agent as Firefox desktop.
sed -i -e 's/ || defined(MOZ_EMBEDLITE)$//' -e '/^#elif defined(MOZ_EMBEDLITE)$/,+1d' \
    netwerk/protocol/http/nsHttpHandler.cpp

# Without GTK, Gecko's text fields use Emacs keys, where Ctrl+A goes to the start of the line and
# Ctrl+H deletes a letter. Drop the letters, and let Ctrl+A select everything as in Firefox.
sed -i -e 's/u"a", *u"control", *u"cmd_beginLine"/u"a", u"accel", u"cmd_selectAll"/' \
    -e '/nullptr, *u"[a-z]", *u"control",/d' dom/events/ShortcutKeyDefinitions.cpp

# Mozilla bug 2065319: retry a request when the server closes the connection without answering.
# addons.mozilla.org does that after TLS early data. Remove this once the ESR has the fix.
git apply "$here/retry-unclean-shutdown.patch"

# A page moves to its site's own process while the tab's first one may still be starting. When that
# one is ready, it must not take the tab back.
git apply "$here/late-process.patch"

# The user can go on to a site whose certificate is not valid. That must hold only in the container
# they did it in, but Gecko ignores containers here, and loses them behind an HTTPS proxy.
git apply "$here/certificate-exceptions.patch"

# Containers for tabs, and what WebExtensions need from the embedder.
cd ..
git apply "$here/containers-and-extensions.patch"
# Questions about add-ons and error pages name the browser.
find embedding/embedlite/chrome -type f -exec sed -i 's/Sailfish Browser/Foxcult/g' {} +
cd gecko-dev

# Q_ASSERT_X drops its expression when Qt assertions are disabled.
cd ../../view
sed -i '/Q_ASSERT_X(LoadEmbedLite(),/c\    if (!LoadEmbedLite())\n        qFatal("Failed to load EmbedLite");' src/runtime/qmozruntime_p.cpp
