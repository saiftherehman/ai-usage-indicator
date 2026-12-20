# Usage Indicator for Claude Code

Shows how much of your Claude Code limits is left, right in the top bar or
tray. On GNOME it is a Shell extension; on Windows, macOS and other Linux
desktops (KDE, XFCE, Cinnamon, MATE) it is a small tray app. I kept opening
the usage page in the browser to see whether a long session would last, so
this puts the numbers one click away.

A small star changes colour with what is left of the current session. Click
it and you get the session (5 hour) and weekly limits with a battery bar,
when each one refills, and whether you are on track to last until then.

On Windows a left click on the star opens the same panel as on GNOME, with
coloured battery bars. On other Linux desktops the tray menu has **Show
battery panel**. On macOS, and on Linux without `python3-tk`, the tray app
shows the same information as a text menu (`▰▰▰▰▰▱▱▱▱▱`), because tray menus
there can only show text.

**Unofficial.** This is a personal project, not made by or affiliated with
Anthropic. It reads the usage numbers from the same endpoint the Claude
website uses. That endpoint is not documented and can change at any time,
in which case the indicator shows "servers not answering" until it is
updated.

## What it shows

| Star colour | Meaning |
|---|---|
| green | More than 75% of the session left |
| blue | More than 50% left |
| yellow | More than 25% left |
| orange | Less than 25% left |
| red | Signed out, or a limit is used up |
| grey | Numbers are old (over 15 minutes), offline, or it needs a reconnect |

The menu (or the battery panel) shows:

- **Session and Weekly**, each with a battery bar, "% left", when it refills,
  and a pace line: "Lasts till then", or "Runs out 1h 20m early" if you keep
  going at the current rate.
- Your plan and account email, read from Claude Code's own files.
- **Star colours**: the table above, with the current colour in bold.
- **Open Claude in terminal**, **Refresh now** and **Open usage page in
  browser**. The tray app also has **Quit**.
- A warning when the sign-in will run out within 5 days.

It sends a desktop notification when either limit passes 80%, 95% and 100%,
once per level per limit window.

## What you need

Everywhere: **Claude Code**, installed and signed in (`claude auth login`).
The indicator uses its login.

| System | Version | Also needs | Tested |
|---|---|---|---|
| Linux, GNOME | GNOME Shell 45 to 50 | `gnome-terminal` or `ptyxis` for the sign-in button | Yes, Ubuntu 26.04, GNOME 50, Wayland |
| Linux, KDE / XFCE / Cinnamon / MATE | Python 3.9+ with pip | A system tray; `python3-gi` with AppIndicator for the best tray support; `python3-tk` for the battery panel | Tray app run on Ubuntu 26.04 (text menu); these desktops not yet |
| Windows | 10 or 11 | Python 3.9+ from python.org (includes the panel's tkinter) | Yes, Windows 10 2004 with Python 3.14: install, update, start at login, panel, menu, real numbers |
| macOS | 12 or newer | Python 3.9+ (Apple's, or from python.org) | Not yet |

Where the login is read from: `~/.claude/.credentials.json` on Linux and
Windows (a plain JSON file on both), and the Keychain item
`Claude Code-credentials` on macOS (the first time, macOS may ask whether to
allow this).

## Install

First get the code: `git clone https://github.com/saiftherehman/claude-usage-indicator.git`,
or **Code > Download ZIP** on GitHub and unzip it.

**GNOME:**

```bash
cd claude-usage-indicator
./install.sh
```

It copies the extension to `~/.local/share/gnome-shell/extensions/` and turns
it on. On Wayland, log out and back in once; the star then appears on the
right of the top bar. To remove it: `./uninstall.sh`.

**Windows, macOS, other Linux desktops:**

```bash
cd claude-usage-indicator/tray
python3 install.py
```

On Windows type `py install.py`. It copies the app and its two libraries
(pystray and Pillow, pinned versions, prebuilt packages only) into its own
folder, starts it at every login and starts it now. On Windows the star may
first sit behind the `^` arrow next to the clock; drag it out to keep it in
view. To remove it: `python3 install.py --remove`. That stops it and deletes
the app, its libraries, its log and its state; pip keeps no download cache
of it either.

| System | App folder | Started at login by |
|---|---|---|
| Windows | `%LOCALAPPDATA%\claude-usage-indicator` | A shortcut in the Startup folder |
| macOS | `~/Library/Application Support/claude-usage-indicator` | `~/Library/LaunchAgents/io.github.saiftherehman.claude-usage.plist` |
| Linux | `~/.local/share/claude-usage-indicator` | `~/.config/autostart/claude-usage-indicator.desktop` |

Running either installer again updates it in place; the tray installer stops
the running copy first. On GNOME the tray installer refuses and points to the
extension, and the tray app does not start while the extension is on, so you
never get two stars. Your Claude Code login is never touched by installing
or removing.

## How it works, and what it reads

Every 5 minutes (the GNOME version also when you open the menu and the
numbers are over a minute old; the tray app also a minute after a failed
check):

1. It reads the login Claude Code keeps (see above). If the login is missing
   or has run out, it says so and offers the sign-in button instead of
   calling the server.
2. It sends one HTTPS request to `https://api.anthropic.com/api/oauth/usage`
   with that login, and shows the session and weekly numbers it gets back.

The login is only read, never changed, copied or logged, and it is only sent
to `api.anthropic.com`. Nothing else leaves the computer. The plan and email
come from `~/.claude.json`. Which notifications were already shown is kept
in `notified.json`, next to the tray app's log (folders under
Troubleshooting); the GNOME version uses `~/.cache/claude-usage/`.

Claude Code renews its short-lived token only while it runs. If you have not
used it for a while, the indicator asks you to reconnect (**Open Claude** in
the GNOME top bar, a grey star in the tray): open the menu, choose **Open
Claude in terminal**, and close that window once the numbers are back.

## Troubleshooting

| The indicator says | What to do |
|---|---|
| **Sign in** (red star) | Open the menu, then **Sign in to Claude**. A terminal opens and starts `claude auth login`; finish the sign-in in the browser it opens |
| **Open Claude** / needs a reconnect | Open the menu, then **Open Claude in terminal**. Close the window when the numbers return |
| **Offline** | Nothing. It updates by itself when the connection is back |
| **Not installed** | Install Claude Code, then sign in |
| Grey star, numbers present | The last check is old or the server did not answer. It retries by itself, or use **Refresh now** |
| GNOME: nothing at all after installing | Log out and back in, then check it is on: `gnome-extensions info claude-usage@saiftherehman.github.io` |
| Tray app: no star after installing | On Windows look behind the `^` arrow next to the clock. Otherwise check `tray.log` (below) |

Errors from the extension show up in `journalctl --user -b /usr/bin/gnome-shell`.

The tray app writes one line per check to `tray.log` (never the login
itself), capped at 100 KB: `%LOCALAPPDATA%\claude-usage\tray.log` on
Windows, `~/Library/Caches/claude-usage/tray.log` on macOS and
`~/.cache/claude-usage/tray.log` on Linux. After a failed check it retries
within a minute.

On Windows, Claude Code's installer does not add itself to PATH. The tray
app finds it in its default folder (`%USERPROFILE%\.local\bin`) anyway; to
use `claude` in your own terminals, add that folder to your user PATH.

## Project layout

```text
claude-usage-indicator/
├── claude-usage@saiftherehman.github.io/
│   ├── metadata.json    name, ID and supported GNOME versions
│   ├── extension.js     top-bar star, menu, network check, notifications
│   ├── state.js         the logic with no GNOME parts (states, colours, pace)
│   └── stylesheet.css   menu and battery styling
├── tray/                the tray app for Windows, macOS and other Linux desktops
│   ├── usage_tray.py    tray icon, menu, checks, notifications, log
│   ├── panel.py         the battery panel (tkinter)
│   ├── core.py          the same rules as state.js, in Python
│   ├── system.py        per-OS parts: login, terminal, notifications
│   ├── install.py       install, start at login, --remove
│   └── requirements.txt pinned library versions
├── tests/
│   ├── test_state.js    tests for state.js
│   ├── test_core.py     the same cases for core.py
│   └── test_system.py   finding Claude Code
├── install.sh           GNOME extension install
├── uninstall.sh
├── CHANGELOG.md
└── LICENSE              MIT
```

## Where to change things

| What | Where |
|---|---|
| Refresh interval | `POLL_SECONDS` in `extension.js` and `tray/usage_tray.py` |
| When numbers count as old | `STALE_SECONDS` in `state.js` and `tray/core.py` (keep them the same) |
| Notification levels | `NOTIFY_LEVELS` in `state.js` and `tray/core.py` |
| Star colour thresholds | `leftTone` in `state.js` and `left_tone` in `tray/core.py` |
| Retry after a failed check (tray app) | `RETRY_SECONDS` in `tray/usage_tray.py` |
| Colours and sizes, GNOME | `stylesheet.css` (the battery cell width must match `CELL_WIDTH` in `extension.js`) |
| Colours and sizes, tray app | `COLORS` in `tray/usage_tray.py` (the star), `TONES` and `CELL_W` in `tray/panel.py` |

## Tests

```bash
gjs -m tests/test_state.js            # GNOME extension logic
python3 -m unittest discover tests    # tray app logic
```

`gjs` comes with GNOME. `test_state.js` and `test_core.py` check the same
cases (reading the login, server answers, colours, pace, notification
levels, the star colour guide), so the two versions follow the same rules;
`test_system.py` covers finding Claude Code when it is not on PATH. The
parts that draw the menus and the panel are checked by hand, on GNOME and on
Windows.

## License

[MIT](LICENSE)
