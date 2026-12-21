#!/usr/bin/env bash
# Turns the extension off and removes it for the current user.
set -euo pipefail
UUID="ai-usage@saiftherehman.github.io"
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$UUID"
gnome-extensions disable "$UUID" 2>/dev/null || true
rm -rf -- "$DEST"
rm -rf -- "${XDG_CACHE_HOME:-$HOME/.cache}/ai-usage"
echo "Removed. The AI tools' own logins are not touched."
