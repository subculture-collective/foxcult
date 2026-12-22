#!/bin/sh
# Check which profile directories Foxcult accepts.
set -eu
open=$1
sandbox=$(mktemp -d)
trap 'rm -rf "$sandbox"' EXIT
export XDG_DATA_HOME="$sandbox/data" XDG_RUNTIME_DIR="$sandbox/runtime"
mkdir -m700 "$XDG_RUNTIME_DIR"
root=$XDG_DATA_HOME/foxcult
profile=$root/profile

refuses() {
    if output=$("$open"); then exit 1; fi
    case $output in *"$1"*) ;; *) echo "$output"; exit 1 ;; esac
}

test "$("$open")" = "$profile"
test "$(stat -c %a "$profile")" = 700
test "$("$open")" = "$profile"

# Only one process at a time. It takes addresses from the others.
mkfifo "$sandbox/hold"
hold() {
    : > "$sandbox/held"
    "$open" --hold < "$sandbox/hold" > "$sandbox/held" &
    holder=$!
    exec 3> "$sandbox/hold"
    until test -s "$sandbox/held" && test -S "$root/socket"; do sleep 0.02; done
}
release() {
    exec 3>&-
    wait "$holder"
}
got() {
    tries=0
    until grep -qxF "got <$1> <token>" "$sandbox/held"; do
        tries=$((tries + 1))
        test "$tries" -lt 250
        sleep 0.02
    done
}
hold
refuses "already running"
test "$("$open" --send http://one.test/)" = sent
got http://one.test/
test "$("$open" --send '')" = sent
got ''
# A disposable profile and another data directory leave it alone.
"$open" --disposable --send http://other.test/ > /dev/null
XDG_DATA_HOME="$sandbox/second" "$open" --send http://other.test/ > /dev/null
# Nothing but one address and its token is heard.
if "$open" --send 'http://one.test/ two' > "$sandbox/refused"; then exit 1; fi
grep -qF "already running" "$sandbox/refused"
! grep -q 'other.test\|two' "$sandbox/held"

# A sender that gives up takes its address back, however slow the other side is.
kill -STOP "$holder"
if "$open" --send http://slow.test/ > "$sandbox/slow"; then exit 1; fi
grep -qF "already running" "$sandbox/slow"
kill -CONT "$holder"
tries=0
until grep -qxF 'gave up <http://slow.test/>' "$sandbox/held"; do
    tries=$((tries + 1))
    test "$tries" -lt 250
    sleep 0.02
done

# A socket left by a crash is replaced.
kill -KILL "$holder"
wait "$holder" 2> /dev/null || true
exec 3>&-
test -S "$root/socket"
hold
test "$("$open" --send http://again.test/)" = sent
got http://again.test/

# A link in place of the socket is not followed, and the next holder removes only the link.
mv "$root/socket" "$sandbox/real"
ln -s "$sandbox/real" "$root/socket"
if "$open" --send http://link.test/ > /dev/null; then exit 1; fi
! grep -q link.test "$sandbox/held"
release
hold
test ! -L "$root/socket"
test -S "$sandbox/real"
release
test ! -e "$root/socket"

# Another user cannot send, even if the directory is opened to them.
if unshare --map-users=auto --map-groups=auto --setuid 1 --setgid 1 true 2> /dev/null; then
    hold
    chmod 711 "$sandbox" "$XDG_DATA_HOME" "$root"
    chmod 777 "$root/socket"
    answer=$(cd "$root" && unshare --map-users=auto --map-groups=auto --setuid 1 --setgid 1 \
        python3 -c 'import socket
s = socket.socket(socket.AF_UNIX)
s.connect("socket")
try:
    s.sendall(b"http://stranger.test/\n\n")
    print(s.recv(8))
except OSError:
    print(b"")')
    test "$answer" = "b''"
    ! grep -q stranger.test "$sandbox/held"
    chmod 700 "$sandbox" "$XDG_DATA_HOME" "$root"
    release
else
    echo "SKIP another user: no subordinate user IDs"
fi

# A long path to the profile works too.
long=$sandbox/$(printf 'long%.0s' $(seq 40))
(
    export XDG_DATA_HOME="$long"
    root=$long/foxcult
    hold
    test "$("$open" --send http://long.test/)" = sent
    got http://long.test/
    release
)
test "$("$open")" = "$profile"

# A directory that cannot be written is not taken for a running Foxcult.
rm -f "$root/profile.lock"
chmod 500 "$root"
refuses "cannot use"
chmod 700 "$root"

# Files from another program stay untouched. Gecko's own folder is accepted.
echo prefs > "$profile/prefs.js"
refuses "$profile"
test "$(ls -A "$profile")" = prefs.js
mkdir "$profile/.mozilla"
test "$("$open")" = "$profile"

# Nobody else may open it, and no part of the path may be a link.
chmod 755 "$profile"
refuses "$profile"
chmod 700 "$profile"
mv "$profile" "$sandbox/moved"
ln -s "$sandbox/moved" "$profile"
refuses "$profile"
rm "$profile"
mv "$root" "$sandbox/root"
ln -s "$sandbox/root" "$root"
refuses "$root"
mkdir "$sandbox/elsewhere"
ln -s "$sandbox/elsewhere" "$sandbox/alias"
XDG_DATA_HOME="$sandbox/alias/new" refuses "alias/new"
test ! -e "$sandbox/elsewhere/new"
XDG_DATA_HOME=relative refuses relative

# A disposable profile disappears with the process.
used=$("$open" --disposable)
case $used in "$XDG_RUNTIME_DIR"/foxcult-*) ;; *) exit 1 ;; esac
test ! -e "$used"
