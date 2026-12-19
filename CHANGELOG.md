# Changelog

## 4 (unreleased)

- Tray app for Windows, macOS and Linux desktops other than GNOME
  (`tray/`), with its own installer that starts it at login. Same rules as
  the extension, checked by the same test cases.
- On GNOME the tray app and its installer step aside for the extension, so
  there is never a second star.

## 3 (2026-12-19)

- First public release. New extension ID
  `claude-usage@saiftherehman.github.io` and name "Usage Indicator for
  Claude Code".
- Added `install.sh`, `uninstall.sh` and tests for the logic in `state.js`.
- The "no data" placeholder is a plain hyphen, and the "runs out early" line
  starts with a plain "!".

## 1 and 2

- Personal versions used before publishing (extension version 2 from
  2026-11-14). No separate notes were kept.
