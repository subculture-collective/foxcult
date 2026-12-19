# Qt 6 and Gecko build check

This is a compile test for [#85](https://github.com/subculture-collective/foxcult/issues/85).
It runs separately from Foxcult and CTest. It does not launch a browser, open a
profile or require Firefox desktop.

## Run on x86-64 Arch Linux

Use a path without spaces and allow at least 10 GiB of free space for the
component check. Use a fresh destination for each set of upstream sources.
The preparation script checks the Mozilla archive's SHA-512 digest, fetches
two pinned Git revisions and applies patches inside the new directory.

Sputnik used Qt 6.12.1, Clang and LLD 23.1.5, Rust 1.100.1, Python 3.14,
NASM 3.02 and cbindgen 0.29.4. Besides the normal Foxcult build tools,
provide Git, tar, xz, pkg-config, Qt Positioning, GLib, dconf, NSPR, NSS,
SQLite and the WASI libraries. On Arch the WASI packages are
`wasi-compiler-rt`, `wasi-libc`, `wasi-libc++` and `wasi-libc++abi`.
Clang needs matching WASI runtime files in its resource directory.
The probe assumes libclang is in `/usr/lib`. Set `WASI_SYSROOT` if the
sysroot is outside `/usr/share/wasi-sysroot`.

From the Foxcult checkout, run

```sh
mkdir -p build
release=https://archive.mozilla.org/pub/firefox/releases/153.6.0esr
archive=firefox-153.6.0esr.source.tar.xz
curl -fL "$release/source/$archive" -o "build/$archive"
tests/gecko/prepare.sh build/gecko "build/$archive"
tests/gecko/check.sh build/gecko
```

Repeat just the last command to reuse the build. It defaults to two jobs.
The component check builds the EmbedLite implementation, startup glue,
Qt widgets, EGL code and Linux sandbox library. It compiles QtMozEmbed's
runtime, message pump, surface and session adapters against the exported
Gecko headers. It also links a small executable against the startup libraries
and checks that it rejects a missing engine directory. The upstream surface
unit tests use stub headers and cover a different part of the problem.

## What changes upstream

- Start with [Mozilla ESR 153.6.0](https://archive.mozilla.org/pub/firefox/releases/153.6.0esr/SHA512SUMS).
  Use [EmbedLite](https://github.com/sailfishos/gecko-embedlite/tree/c2ecfe119547012dac5277124237aa50f812a7c2)
  and [QtMozEmbed](https://github.com/sailfishos/qtmozembed/tree/fbd94ace7045888c2842ec49e6f482b33c8643b3)
  at the revisions in `prepare.sh`.
- Apply 82 of 86 Sailfish patches. Skip file-based OpenSearch providers
  (0022), the CORS override (0037), ARM half precision (0070) and Scratchbox
  compiler changes (0071). Select Qt 6 tools and modules. List the Qt system
  headers so Gecko's hidden symbol visibility does not affect Qt declarations.
  Remove the duplicate position type declaration supplied by Qt 6.
- In the pinned QtMozEmbed runtime, `LoadEmbedLite()` runs inside
  `Q_ASSERT_X`. With `QT_NO_DEBUG` the call disappears. Move the call out
  of the assertion, stop on failure and use `nm` to check that the release
  object references the loader.
- Keep the Linux and WebAssembly sandboxes enabled. EmbedLite skips Firefox's
  desktop defaults, so copy the Linux content and socket levels from this
  release's `browser/app/profile/firefox.js`. Checking the preferences and
  building `libmozsandbox.so` cannot establish runtime isolation.
- This test disables WebRTC, accessibility and the updater. There is no
  automatic security update path. For each ESR security release, check the
  new source digest, rebase and review the downstream patches, compare the
  sandbox defaults, then rebuild and repeat the isolation and page tests
  before distributing a runtime.

## What would prove embedding

Link the engine and use a small Qt Quick view to acquire and release Gecko
frames. The existing Qt 5 view uses removed scene graph APIs, including
`QSGSimpleMaterial`. Test a local page with a disposable profile and record
the Wayland surface owner, child processes, sandbox state, resize, typing,
navigation and Back. Keep real accounts out of the test.

Two container logins with shared history, extension UI and APIs for Bitwarden
and uBlock Origin, permission prompts and certificate warnings remain untested.
The exported headers suggest three tests for the next run.

- For Spaces, `NewTab` takes a persistent ID but no container ID. Verify
  cookie isolation and shared history separately.
- For [#28](https://github.com/subculture-collective/foxcult/issues/28),
  `LoadFrameScript` registers across a window, including future tabs.
  `SendAsyncMessage` targets a tab. Test that navigation and revocation
  prevent access to the wrong document before deciding on a signed bridge.
- For [#29](https://github.com/subculture-collective/foxcult/issues/29),
  the tab session reports a single selection. Try two `CreateChromeTabWindow`
  instances and test independent focus and frame delivery. The stock Firefox
  split view result only covers the desktop prototype.
