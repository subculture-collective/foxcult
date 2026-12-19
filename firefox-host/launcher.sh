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
test "$XDG_CONFIG_HOME" = "$HOME/config"
test "$XDG_CACHE_HOME" = "$HOME/cache"
test "$GDK_BACKEND" = wayland
test "$WAYLAND_DISPLAY" = "$HOME/wayland"
test -S "$WAYLAND_DISPLAY"
test "$#" = 4
test "$4" = "file://$HOME/input.html"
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
run_host "$1" 1 --persistent
test -s "$sandbox/session"
test ! -e "$(cat "$sandbox/session")"
profile="$sandbox/foxcult-test-profile"
test ! -e "$profile"

export FOXCULT_KEEP_TEST_PROFILE=1
run_host "$1" 42
echo '// retained' >> "$profile/user.js"
run_host "$1" 42
grep -q retained "$profile/user.js"
mv "$profile" "$sandbox/original"
ln -s "$sandbox/original" "$profile"
run_host "$1" 1
grep -q retained "$profile/user.js"
