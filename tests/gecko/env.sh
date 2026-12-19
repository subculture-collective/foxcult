# shellcheck shell=bash disable=SC2034,SC2154
# Sourced from a prepared directory by check.sh and window/build.sh. Expects $here.
export PROBE=$PWD
export MOZCONFIG="$PWD/mozconfig" MOZBUILD_STATE_PATH="$PWD/state"
qt_tools=$(qmake6 -query QT_HOST_LIBEXECS)
export PATH="$qt_tools:$PATH"
export WASI_SYSROOT=${WASI_SYSROOT:-/usr/share/wasi-sysroot}
export CARGO_HOME="$PWD/cargo" CARGO_NET_OFFLINE=true
export MACH_BUILD_PYTHON_NATIVE_PACKAGE_SOURCE=none MACH_TELEMETRY_NO_SUBMIT=1
export GIT_CEILING_DIRECTORIES="$PWD/runtime"
# A changed mozconfig path rebuilds everything, so keep a copy beside the build.
cmp -s "$here/mozconfig" mozconfig || cp "$here/mozconfig" mozconfig
mkdir -p state cargo

flags=$(pkg-config --cflags nspr Qt6Quick)
read -ra includes <<< "$flags"
qt_headers=$(qmake6 -query QT_INSTALL_HEADERS)
qt_version=$(qmake6 -query QT_VERSION)
# QMozRuntime uses Qt's private platform interface to borrow the EGL display.
includes+=("-I$qt_headers/QtGui/$qt_version/QtGui" "-I$qt_headers/QtGui/$qt_version"
           "-I$qt_headers/QtCore/$qt_version")
compile=(clang++ -std=c++20 -fPIC -fno-short-wchar -Iview/src -Iobj/dist/include
         -include mozilla-config.h -DXPCOM_GLUE=1 -DXPCOM_GLUE_USE_NSPR=1
         -DMOZ_GLUE_IN_PROGRAM=1 -DQT_NO_DEBUG "${includes[@]}")
