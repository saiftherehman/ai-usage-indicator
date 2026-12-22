# Changelog

## 5 (2026-12-22)

- Battery panel: works from the keyboard. Tab, Shift+Tab and the up and
  down arrows move between the tool rows, "Mark colours" and the buttons,
  with a ring around the current one; Enter or Space opens it, Esc closes
  the panel. The keyboard stays on the same item when the panel redraws.

## 4 (2026-12-22)

AI Usage Indicator: more than Claude.

- Renamed from "Usage Indicator for Claude Code". New extension ID
  `ai-usage@saiftherehman.github.io`, app folders `ai-usage-indicator` and
  state folders `ai-usage`. Both installers remove the Claude-only version.
- Shows Codex, Antigravity, Gemini CLI and Cursor beside Claude, each found
  by itself and hidden when not on the computer. Each tool is a provider in
  `providers.js` and `tray/providers.py`. Only Claude is tested with a real
  account; the others are tested against sample answers.
- Codex is asked through `codex app-server`, so Codex keeps its own login.
  No tool's login file is ever written.
- GNOME: one mark per tool in the top bar, with a short tag when there is
  more than one; one menu row per tool that opens to its limits, so the menu
  fits with several tools. Tray app: one icon with up to four marks, one
  menu or panel section per tool.
- The mark follows a tool's shortest limit, so Claude accounts without a
  5 hour limit get a colour from the weekly one instead of staying grey.
- Fixed: on Windows, **Open Claude in terminal** and **Sign in** failed with
  "Windows cannot find 'Claude'" (the window title was not quoted for
  `start`).
- Fixed: the "what to do" text in the GNOME menu was cut off instead of
  wrapping.
- The tray installer now copies every file the app needs (`providers.py`
  was added to its list).
- Windows app: one `AI-Usage-Indicator.exe` (21 MB) with a setup window.
  No Python or admin rights needed; installs per user with a Start menu
  entry, optional start at sign-in and an entry in Settings > Apps for
  removal. Built by GitHub Actions from the public code, with a SHA-256.
- Only one copy of the tray app runs on Windows; starting it again does
  not add a second icon.
- `install.py` removes the old version only after the new one is
  installed, so a failed download no longer leaves no icon at all.
- Helper commands (`codex app-server`, `agy --version`) no longer flash a
  console window on Windows.
- **Open ... in terminal** is always in each tool's menu when the tool is
  installed, not only when it needs a reconnect; it moves up next to the
  warning when a sign-in or reconnect is needed.
- Fixed: the GNOME extension used `St.BoxLayout`'s `orientation`, which
  GNOME 45 to 47 do not have, so it could not build its menu there.
- The tray app now also notifies when a tool is signed out, needs a
  reconnect, is connected again or has a used-up limit refilled, as the
  GNOME version does, and shows how old stale numbers are.
- Notification titles no longer repeat the tool's name ("Signed out of
  Claude", not "Claude: Signed out of Claude").
- "Limit reached" advice is no longer Claude-specific.
- `uninstall.sh` also removes a Claude-only version left for later removal.
- Python 3.11 or newer is needed for `install.py`: 3.9 and 3.10 no longer
  get security fixes, and the Pillow versions pinned for them had known
  vulnerabilities (fixed in Pillow 13, which needs 3.11). The Windows .exe
  needs no Python.
- Every pinned library is checked against the hash PyPI published
  (`--require-hashes`, hashes from `tray/update_hashes.py`), in
  `install.py` and in the Windows build.
- Windows app removal deletes its folder with the path taken literally
  (PowerShell, not `cmd`, which expands `%...%` inside quotes) and only if
  it is the app's own `Programs\AI Usage Indicator` folder.
- A test checks that `providers.js` and `tray/providers.py` describe the
  same tools; unused code removed.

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
