#!/usr/bin/env bash
# Build the whole engine, copy it into one directory and compile the Qt 6 test window.
set -euo pipefail
window=$(cd "$(dirname "$0")" && pwd -P)
here=${window%/*}
cd -- "${1:?Usage: build.sh PREPARED_DIRECTORY}"
# shellcheck source=tests/gecko/env.sh
. "$here/env.sh"
(
    cd runtime/gecko-dev
    ./mach build -j"${JOBS:-2}"
)

# The build directory links into the source tree, which the content sandbox rightly
# cannot read. Use real files, and add the scripts that Sailfish's package installs.
rm -rf engine
cp -RL --reflink=auto obj/dist/bin engine
cp -R runtime/embedding/embedlite/components/modules/. engine/components/
cp -R runtime/embedding/embedlite/chrome/. engine/chrome/
# EmbedLite's phone menu cancels every right click.
sed -i '/ContextMenuHandler\.js/d' engine/chrome/embedlite/content/embedhelper.js
# The extension adapter reuses Gecko's schemas, its messaging from the Android port, and its
# shortcuts and menus from Firefox desktop.
cp -R "$here/extensions" engine/chrome/foxcult
cp runtime/gecko-dev/mobile/shared/components/extensions/{ext-c-tabs.js,schemas/tabs.json} \
    runtime/gecko-dev/browser/components/extensions/schemas/{windows,commands,menus,menus_child}.json \
    runtime/gecko-dev/browser/components/extensions/{parent/ext-commands,child/ext-menus-child}.js \
    engine/chrome/foxcult/
cp runtime/gecko-dev/browser/components/extensions/parent/ext-menus.js \
    engine/chrome/foxcult/firefox-menus.js
cp runtime/gecko-dev/browser/components/extensions/child/ext-menus.js \
    engine/chrome/foxcult/ext-c-menus.js
cp runtime/gecko-dev/browser/actors/{ClickHandlerChild,ContextMenuChild,LinkHandlerChild}.sys.mjs engine/actors/
# A page that leaves the screen gets its size from the host, which may show the find bar by then.
sed 's/exitFullscreen()/exitFullscreen(true)/' \
    runtime/gecko-dev/browser/actors/DOMFullscreenChild.sys.mjs \
    > engine/actors/DOMFullscreenChild.sys.mjs
# Without the telemetry that only Firefox defines.
sed '/Glean\./d' runtime/gecko-dev/browser/modules/FaviconLoader.sys.mjs \
    > engine/modules/FaviconLoader.sys.mjs
sed '/Glean\./d' runtime/gecko-dev/browser/actors/DOMFullscreenParent.sys.mjs \
    > engine/actors/DOMFullscreenParent.sys.mjs
# Extensions run in their own process, which reads only this manifest.
echo 'manifest chrome/foxcult/foxcult.manifest' >> engine/chrome.manifest
soname=$(readelf -d engine/libxul.so | sed -n 's/.*(SONAME).*\[\(.*\)\].*/\1/p')
ln -sf libxul.so "engine/${soname:?libxul has no SONAME}"

mkdir -p window
moc "$window/main.cpp" -o window/main.moc
moc view/src/qmessagepump.h -o window/moc_qmessagepump.cpp
objects=()
for source in "$window/main.cpp" window/moc_qmessagepump.cpp \
              view/src/{qmessagepump,EmbedQtKeyUtils,runtime/qmozruntime_p}.cpp; do
    object=window/$(basename "$source" .cpp).o
    "${compile[@]}" -Iwindow "-I$window/../../../src" "-DWINDOW_QML=\"$window/Window.qml\"" -c "$source" -o "$object"
    objects+=("$object")
done
# libxul resolves mozglue from the executable, so link all of it and export it.
read -ra libraries <<< "$(pkg-config --libs nspr Qt6Quick egl)"
clang++ "${objects[@]}" -rdynamic -Lobj/dist/sdk/lib -Lengine "-Wl,-rpath,$PWD/engine" \
    -Wl,--whole-archive -lmozglue -Wl,--no-whole-archive -lxul -lxpcomglue -ldl \
    "${libraries[@]}" -o window/gecko-window
