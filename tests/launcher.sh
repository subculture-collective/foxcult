#!/bin/sh
# Exercise the real host without a desktop or an installed browser.
set -eu
sandbox=$(mktemp -d)
trap 'rm -rf "$sandbox"' EXIT
export XDG_RUNTIME_DIR="$sandbox"
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
export WAYLAND_DISPLAY=outer-display
export CLIPBOARD_TEST="$2"

cat > "$sandbox/firefox" <<'BROWSER'
#!/bin/sh
set -eu
test "$1" = -no-remote
test "$2" = -profile
if test "$FOXCULT_KEEP_TEST_PROFILE" = 1; then
    test "$3" = "$XDG_RUNTIME_DIR/foxcult-test-profile"
else
    test "$3" = "$HOME/profile"
fi
test -d "$3"
grep -Fq 'user_pref("widget.use-xdg-desktop-portal.file-picker", 0);' "$3/user.js"
grep -Fq 'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);' "$3/user.js"
test -s "$3/chrome/userChrome.css"
test "$XDG_CONFIG_HOME" = "$HOME/config"
test "$XDG_CACHE_HOME" = "$HOME/cache"
test "$GDK_BACKEND" = wayland
test "$WAYLAND_DISPLAY" = "$HOME/wayland"
test -S "$WAYLAND_DISPLAY"
test "$4" = --start-debugger-server
test "$5" = "$HOME/startup/rdp"
test "$6" = "file://$HOME/input.html"
test -s "$HOME/extension/manifest.json"
test -s "$HOME/extension/title.js"
test "$(grep -c 'devtools.debugger.prompt-connection' "$3/user.js")" = 1
test -s "$HOME/input.html"
"$CLIPBOARD_TEST"
echo "$HOME" > "$XDG_RUNTIME_DIR/session"
exit 42
BROWSER
chmod +x "$sandbox/firefox"

run_host() {
    status=0
    binary=$1 expected=$2
    shift 2
    PATH="$sandbox:$PATH" "$binary" "$@" || status=$?
    test "$status" -eq "$expected"
}

export FOXCULT_KEEP_TEST_PROFILE=0
run_host "$1" 42
run_host "$1" 42 --disposable
test -s "$sandbox/session"
test ! -e "$(cat "$sandbox/session")"
profile="$sandbox/foxcult-test-profile"
test ! -e "$profile"

export FOXCULT_KEEP_TEST_PROFILE=1
run_host "$1" 42
echo '/* keep this profile style */' > "$profile/chrome/userChrome.css"
echo '// retained' >> "$profile/user.js"
run_host "$1" 42
grep -q retained "$profile/user.js"
grep -q "keep this profile style" "$profile/chrome/userChrome.css"
mv "$profile" "$sandbox/original"
ln -s "$sandbox/original" "$profile"
run_host "$1" 1
grep -q retained "$profile/user.js"

# Durable runs keep only Firefox data across simulated desktop logouts.
export FOXCULT_KEEP_TEST_PROFILE=0
export XDG_DATA_HOME="$sandbox/data"
export XDG_RUNTIME_DIR="$sandbox/login-one"
export EXPECTED_PROFILE="$XDG_DATA_HOME/foxcult/profile"
mkdir -m700 "$XDG_RUNTIME_DIR"
cat > "$sandbox/firefox" <<'BROWSER'
#!/bin/sh
set -eu
echo invoked >> "$XDG_RUNTIME_DIR/launches"
test "$1" = -no-remote
test "$2" = -profile
test "$3" = "$EXPECTED_PROFILE"
test "$#" = 4
test "$4" = about:blank
test "$(stat -c %a "$3")" = 700
test "$(stat -c %u "$3")" = "$(id -u)"
if grep -q 'devtools\.' "$3/user.js"; then exit 2; fi
test ! -e "$HOME/startup"
test ! -e "$HOME/extension"
test -S "$HOME/title"
test -S "$HOME/wayland"
test -n "$FOXCULT_KEY"
echo "$HOME" > "$XDG_RUNTIME_DIR/session"
echo launch >> "$3/history-test"
if test -n "${HOLD:-}"; then
    touch "$HOLD"
    while test -e "$HOLD"; do sleep 0.02; done
fi
exit 42
BROWSER
profile="$EXPECTED_PROFILE"
run_host "$1" 42 --persistent
test ! -e "$(cat "$XDG_RUNTIME_DIR/session")"
rm -r "$XDG_RUNTIME_DIR"
export XDG_RUNTIME_DIR="$sandbox/login-two"
mkdir -m700 "$XDG_RUNTIME_DIR"
echo '// retained' >> "$profile/user.js"
HOLD="$sandbox/ready" run_host "$1" 42 --persistent &
first=$!
while ! test -e "$sandbox/ready"; do kill -0 "$first"; sleep 0.02; done
run_host "$1" 1 --persistent
rm "$sandbox/ready"
wait "$first"
test "$(wc -l < "$profile/history-test")" = 2
grep -q retained "$profile/user.js"

# Never adopt another Firefox profile, follow symlinks or mix test and durable modes.
FOXCULT_KEEP_TEST_PROFILE=1 run_host "$1" 1 --persistent
run_host "$1" 1 --persistent --disposable
run_host "$1" 1 --persistent --profile "$sandbox/original"
XDG_DATA_HOME="$XDG_RUNTIME_DIR" run_host "$1" 1 --persistent
XDG_DATA_HOME=relative run_host "$1" 1 --persistent
mkdir "$sandbox/elsewhere"
ln -s "$sandbox/elsewhere" "$sandbox/alias"
XDG_DATA_HOME="$sandbox/alias/new" run_host "$1" 1 --persistent
test ! -e "$sandbox/elsewhere/new"
chmod 755 "$profile"
run_host "$1" 1 --persistent
chmod 700 "$profile"
mv "$profile/user.js" "$sandbox/real-prefs"
ln -s "$sandbox/real-prefs" "$profile/user.js"
run_host "$1" 1 --persistent
rm "$profile/user.js"
echo '// unrelated' > "$profile/user.js"
run_host "$1" 1 --persistent
grep -qx '// unrelated' "$profile/user.js"
mv "$sandbox/real-prefs" "$profile/user.js"
mv "$profile" "$sandbox/real-profile"
ln -s "$sandbox/real-profile" "$profile"
run_host "$1" 1 --persistent
rm "$profile"
mv "$sandbox/real-profile" "$profile"
mv "$XDG_DATA_HOME/foxcult" "$sandbox/moved"
ln -s "$sandbox/moved" "$XDG_DATA_HOME/foxcult"
run_host "$1" 1 --persistent
test "$(wc -l < "$profile/history-test")" = 2
test "$(wc -l < "$XDG_RUNTIME_DIR/launches")" = 1
