#!/usr/bin/env bash
# Installs (or updates) the extension for the current user and turns it on.
set -euo pipefail
UUID="claude-usage@saiftherehman.github.io"
SRC="$(cd "$(dirname "$0")" && pwd)/$UUID"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$UUID"

command -v gnome-extensions >/dev/null || { echo "gnome-extensions not found: this needs GNOME Shell 45 or newer."; exit 1; }
command -v claude >/dev/null || echo "Note: Claude Code (the 'claude' command) is not installed yet. The indicator will say so until it is."

mkdir -p "$DEST"
cp "$SRC"/metadata.json "$SRC"/extension.js "$SRC"/state.js "$SRC"/stylesheet.css "$DEST/"
echo "Installed to $DEST"

if gnome-extensions enable "$UUID" 2>/dev/null; then
    echo "Turned on."
else
    # GNOME Shell on Wayland only sees new extensions after the next login.
    gsettings set org.gnome.shell enabled-extensions \
        "$(gsettings get org.gnome.shell enabled-extensions | python3 -c "
import ast, sys
ids = ast.literal_eval(sys.stdin.read().replace('@as ', ''))
print(ids if '$UUID' in ids else ids + ['$UUID'])")"
    echo "Turned on. Log out and back in once to see it in the top bar."
fi
