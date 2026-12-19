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
PREFS

# Containers for tabs, and what WebExtensions need from the embedder.
cd ..
git apply "$here/containers-and-extensions.patch"
cd gecko-dev

# Q_ASSERT_X drops its expression when Qt assertions are disabled.
cd ../../view
sed -i '/Q_ASSERT_X(LoadEmbedLite(),/c\    if (!LoadEmbedLite())\n        qFatal("Failed to load EmbedLite");' src/runtime/qmozruntime_p.cpp
