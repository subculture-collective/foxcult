#!/bin/sh
# Check what the launcher does about a missing, incomplete or rebuilt engine.
set -eu
launcher=$1
test_dir=$(dirname "$launcher")
engine=$test_dir/fake/engine
browser=$test_dir/foxcult-browser
output=$test_dir/output
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
rm -rf "$test_dir/fake" "$browser"

# Expect an explanation in a window that stays open and nothing started.
explains() {
    : > "$output" # Or the first look below may still find the last explanation.
    "$launcher" 2> "$output" &
    pid=$!
    tries=0
    until grep -q 'build.sh' "$output"; do
        tries=$((tries + 1))
        test "$tries" -lt 50
        sleep 0.1
    done
    kill -0 "$pid"
    kill "$pid"
    wait "$pid" || true
    grep -qF "$1" "$output"
    grep -qF 'Firefox is not used or changed' "$output"
}

explains "missing or incomplete: $engine/libxul.so"

mkdir -p "$engine/components" "$engine/chrome/foxcult"
for file in libxul.so greprefs.js components/EmbedLiteJSComponents.manifest \
            chrome/EmbedLiteJSScripts.manifest chrome/EmbedLiteOverrides.manifest \
            chrome/foxcult/foxcult.manifest; do
    : > "$engine/$file"
done
printf '[Build]\nBuildID=20250101000000\n' > "$engine/platform.ini"
explains "missing or incomplete: $engine/plugin-container"
: > "$engine/plugin-container"
explains "cannot run the engine’s page process"
chmod +x "$engine/plugin-container"
explains "built for engine 20260102030405, but found 20250101000000"
printf '[Build]\nBuildID=20260102030405\n' > "$engine/platform.ini"
explains "Part of Foxcult is missing: $browser"

# A complete engine starts the browser with the sandbox on and the arguments intact.
cat > "$browser" <<'BROWSER'
#!/bin/sh
test "$1" = --disposable
test "$GRE_HOME" = "$(dirname "$0")/fake/engine"
test -z "${MOZ_DISABLE_CONTENT_SANDBOX+set}${MOZ_DISABLE_SOCKET_PROCESS_SANDBOX+set}"
exit 42
BROWSER
chmod +x "$browser"
status=0
MOZ_DISABLE_CONTENT_SANDBOX=1 MOZ_DISABLE_SOCKET_PROCESS_SANDBOX=1 "$launcher" --disposable || status=$?
test "$status" = 42

# An installed Foxcult uses the engine beside it, and says how to install it again.
installed=$test_dir/fake/prefix/lib/foxcult
mkdir -p "$installed"
cp "$launcher" "$installed/foxcult"
launcher=$installed/foxcult
explains "missing or incomplete: $installed/engine/libxul.so"
grep -qF "cmake --install" "$output"
