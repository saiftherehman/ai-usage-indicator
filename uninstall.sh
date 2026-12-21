#!/usr/bin/env bash
# Turns the extension off and removes it for the current user, with any
# Claude-only version that install.sh left to be removed later.
set -euo pipefail
EXT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}"
for UUID in ai-usage@saiftherehman.github.io claude-usage@saiftherehman.github.io; do
    gnome-extensions disable "$UUID" 2>/dev/null || true
    rm -rf -- "$EXT_DIR/$UUID"
done
rm -rf -- "$CACHE/ai-usage" "$CACHE/claude-usage"
echo "Removed. The AI tools' own logins are not touched."
