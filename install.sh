#!/usr/bin/env bash
# Installs (or updates) the extension for the current user and turns it on.
set -euo pipefail
UUID="ai-usage@saiftherehman.github.io"
OLD_UUID="claude-usage@saiftherehman.github.io"   # the Claude-only version this replaces
EXT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions"
SRC="$(cd "$(dirname "$0")" && pwd)/$UUID"
DEST="$EXT_DIR/$UUID"
OLD_DEST="$EXT_DIR/$OLD_UUID"

command -v gnome-extensions >/dev/null || { echo "gnome-extensions not found: this needs GNOME Shell 45 or newer."; exit 1; }

# Edit the list of turned-on extensions: add or drop one ID.
enabled_list() {
    gsettings set org.gnome.shell enabled-extensions \
        "$(gsettings get org.gnome.shell enabled-extensions | python3 -c "
import ast, sys
ids = [i for i in ast.literal_eval(sys.stdin.read().replace('@as ', '')) if i != '$2']
print(ids + ['$2'] if '$1' == 'add' else ids)")"
}

old_running() {
    [ -d "$OLD_DEST" ] && gnome-extensions info "$OLD_UUID" 2>/dev/null | grep -q "State: ACTIVE"
}

remove_old() {
    gnome-extensions disable "$OLD_UUID" 2>/dev/null || true
    rm -rf -- "$OLD_DEST" "${XDG_CACHE_HOME:-$HOME/.cache}/claude-usage"
    enabled_list drop "$OLD_UUID"
    echo "Removed the earlier Claude-only version ($OLD_UUID)."
}

# Left over from an earlier run and no longer running: finish removing it.
if [ -d "$OLD_DEST" ] && ! old_running; then
    remove_old
fi

mkdir -p "$DEST"
cp "$SRC"/metadata.json "$SRC"/extension.js "$SRC"/state.js "$SRC"/providers.js "$SRC"/stylesheet.css "$DEST/"
echo "Installed to $DEST"

if gnome-extensions enable "$UUID" 2>/dev/null; then
    echo "Turned on."
    [ -d "$OLD_DEST" ] && remove_old
else
    # GNOME Shell on Wayland only sees new extensions after the next login.
    enabled_list add "$UUID"
    if old_running; then
        # Keep the old indicator in the top bar until then, but mark it so GNOME
        # skips it at the next login. The next ./install.sh run deletes it.
        python3 -c "
import json, sys
p = sys.argv[1]
m = json.load(open(p))
m['shell-version'] = ['0']
json.dump(m, open(p, 'w'), indent=2)" "$OLD_DEST/metadata.json"
        echo "The earlier Claude-only version stays in the top bar until you log out."
    fi
    echo "Turned on. Log out and back in once to see it in the top bar."
fi
