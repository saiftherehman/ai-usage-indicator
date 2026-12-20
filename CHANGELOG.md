# Changelog

## 4 (unreleased)

- Tray app for Windows, macOS and Linux desktops other than GNOME
  (`tray/`), with its own installer that starts it at login. Same rules as
  the extension, checked by the same test cases.
- On GNOME the tray app and its installer step aside for the extension, so
  there is never a second star.
- Battery panel (`tray/panel.py`) like the GNOME menu, with coloured
  batteries and the star colour guide. Windows opens it on a left click;
  other Linux desktops from the menu; macOS keeps a text menu.
- Tested on Windows 10, which found and fixed: Claude Code not on PATH,
  updating over a running copy, ghost tray icons after an update, and the
  missing left-click menu.
- `tray.log` with one line per check; a failed check is retried after a
  minute.
- `install.py --remove` also deletes the log and state folder, and pip
  installs without a download cache, so removing leaves nothing behind.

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
