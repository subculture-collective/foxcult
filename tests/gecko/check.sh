#!/usr/bin/env bash
# Compile the native boundary only. This does not produce or start a browser.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
cd -- "${1:?Usage: check.sh PREPARED_DIRECTORY}"
export PROBE=$PWD
export MOZCONFIG="$here/mozconfig" MOZBUILD_STATE_PATH="$PWD/state"
qt_tools=$(qmake6 -query QT_HOST_LIBEXECS)
export PATH="$qt_tools:$PATH"
export WASI_SYSROOT=${WASI_SYSROOT:-/usr/share/wasi-sysroot}
export CARGO_HOME="$PWD/cargo" CARGO_NET_OFFLINE=true
export MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=none MACH_TELEMETRY_NO_SUBMIT=1
export GIT_CEILING_DIRECTORIES="$PWD/runtime"
mkdir -p state cargo
(
    cd runtime/gecko-dev
    ./mach configure
    ./mach build -j"${JOBS:-2}" pre-export export
)
config=obj/config/autoconf.mk
for setting in 'TARGET_CPU = x86_64' 'OS_TARGET = Linux' 'MOZ_EMBEDLITE = 1' \
               'MOZ_WIDGET_TOOLKIT = qt' 'MOZ_GL_PROVIDER = EGL' \
               'MOZ_SANDBOX = 1' 'MOZ_USING_WASM_SANDBOXING = 1'; do
    grep -Fx "$setting" "$config" || { echo "Missing $setting" >&2; exit 1; }
done
grep -F -- '-lQt6Quick' "$config" >/dev/null
(
    cd runtime/gecko-dev
    ./mach build -j"${JOBS:-2}" build/pure_virtual/target security/sandbox/linux/target \
        mozglue/sailfishos/target mobile/sailfishos/target widget/qt/target gfx/gl/target \
        dom/system/qt/target gfx/thebes/gfxQtPlatform.o toolkit/xre/nsNativeAppSupportQt.o \
        xpcom/glue/standalone/target memory/build/target memory/mozalloc/target mfbt/target \
        mozglue/baseprofiler/target mozglue/interposers/target mozglue/misc/target \
        third_party/fmt/target mozglue/build/target
)
test -s obj/dist/bin/libmozsandbox.so
nm -DC obj/dist/bin/libmozsandbox.so | grep -F " T mozilla::SetContentProcessSandbox("
prefs=obj/dist/bin/defaults/pref/embedding.js
grep -Fx 'pref("security.sandbox.content.level", 6);' "$prefs"
grep -Fx 'pref("security.sandbox.socket.process.level", 2);' "$prefs"
test -s obj/dist/include/mozilla/embedlite/EmbedLiteApp.h
flags=$(pkg-config --cflags nspr Qt6Quick)
read -ra includes <<< "$flags"
qt_headers=$(qmake6 -query QT_INSTALL_HEADERS)
qt_version=$(qmake6 -query QT_VERSION)
# QMozRuntime uses Qt's private platform interface to borrow the EGL display.
includes+=("-I$qt_headers/QtGui/$qt_version/QtGui" "-I$qt_headers/QtGui/$qt_version"
           "-I$qt_headers/QtCore/$qt_version")
for unit in qmessagepump runtime/qmozruntime_p backends/embedlite/embedlitesurface_p \
            backends/embedlite/embedlitechromesession_p; do
    clang++ -std=c++20 -fPIC -fno-short-wchar -Iview/src -Iobj/dist/include \
        -include mozilla-config.h -DXPCOM_GLUE=1 -DXPCOM_GLUE_USE_NSPR=1 \
        -DMOZ_GLUE_IN_PROGRAM=1 -DQT_NO_DEBUG "${includes[@]}" \
        -c "view/src/$unit.cpp" -o "${unit##*/}.o"
done
nm -C -u qmozruntime_p.o | grep -F 'LoadEmbedLite('
# Exercise the loader without providing an engine or touching a browser profile.
clang++ -std=c++20 -Iobj/dist/include "$here/loader.cpp" -Lobj/dist/sdk/lib \
    -lmozglue -lxpcomglue -ldl -o loader
status=0
BUILD_GRE_HOME="" ./loader >loader.log || status=$?
test "$status" = 1
grep -Fq "Couldn't find libxul.so" loader.log
echo "Qt 6 adapters compiled. The loader rejected a missing runtime."
