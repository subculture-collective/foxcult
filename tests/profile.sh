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

# Only one process at a time.
mkfifo "$sandbox/hold"
"$open" --hold < "$sandbox/hold" > "$sandbox/held" &
exec 3> "$sandbox/hold"
until test -s "$sandbox/held"; do sleep 0.02; done
refuses "already running"
exec 3>&-
wait
test "$("$open")" = "$profile"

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
