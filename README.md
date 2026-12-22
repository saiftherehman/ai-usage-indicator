# AI Usage Indicator

Shows how much of your AI coding limits is left, right in the top bar or
tray: Claude Code, Codex, Antigravity, Gemini CLI and Cursor. On GNOME it is
a Shell extension; on Windows, macOS and other Linux desktops (KDE, XFCE,
Cinnamon, MATE) it is a small tray app. I kept opening usage pages in the
browser to see whether a long session would last, so this puts the numbers
one click away.

It finds the tools on the computer by itself. Each tool that is installed or
signed in gets a small mark in the top bar, coloured by what is left of its
main limit; with more than one tool, each mark has a short tag (`Cl`, `Cx`,
`Ag`, `Ge`, `Cu`). Click it and you get each tool's limits with a battery
bar, when each one refills, and whether you are on track to last until then.
Tools that are not on the computer stay hidden.

On Windows a left click on the icon opens the same panel as on GNOME, with
coloured battery bars. Tab or the arrow keys move through it, Enter opens
the current row or button, Esc closes it. On other Linux desktops the tray
menu has **Show battery panel**. On macOS, and on Linux without `python3-tk`, the tray app
shows the same information as a text menu (`▰▰▰▰▰▱▱▱▱▱`), because tray menus
there can only show text. A tray icon is one small square, so the tray app
draws all marks in one icon: one tool fills it, two sit side by side, three
or four share a 2x2 grid.

**Unofficial.** This is a personal project, not made by or affiliated with
Anthropic, OpenAI, Google or Anysphere (Cursor). It reads the numbers from
the same places the tools and their websites use. None of those are
documented and any of them can change at any time; the indicator then shows
"servers not answering" for that tool until it is updated.

## What it shows

| Mark colour | Meaning |
|---|---|
| green | More than 75% of the main limit left |
| blue | More than 50% left |
| yellow | More than 25% left |
| orange | Less than 25% left |
| red | Signed out, or a limit is used up |
| grey | Numbers are old (over 15 minutes), offline, or it needs a reconnect |

The main limit is the shortest one a tool has: the 5 hour session for Claude,
Codex and Antigravity, the day for Gemini CLI, the month for Cursor.

The menu has one row per tool with its mark, name and "% left" (or what it
needs, such as **Reconnect**). Open a row and you get:

- Every limit with a battery bar, "% left", when it refills, and a pace
  line: "Lasts till then", or "Runs out 1h 20m early" at the current rate.
  Antigravity's model groups and Gemini CLI's models get a small heading.
- Plan and account email, from the tool's own files.
- What is wrong and what to do, with **Sign in to ...** or **Open ... in
  terminal** right under it when that is the fix.
- Extra lines a tool gives: Claude's weekly use by product and extra usage,
  Codex's credits.
- **Open ... in terminal** (whenever the tool is installed; opening it also
  renews the tool's login) and **Open ... usage page** where the tool has
  one.

Below the tools: **Mark colours** (the table above, with the colours showing
now in bold) and **Refresh now**. The tray app also has **Quit**.

It sends a desktop notification when a limit passes 80%, 95% and 100%, once
per level per limit window; when a tool gets signed out or needs a
reconnect, and when it is connected again; and when a used-up limit has
refilled.

## What you need

At least one of the tools, installed and signed in with a plan that has
limits. The indicator only reads their logins.

Python is only needed for the tray app on macOS and on Linux desktops other
than GNOME (and on Windows if you choose `install.py` over the .exe). The
Windows .exe has Python built in, and the GNOME extension runs inside GNOME
itself, so neither needs it.

| System | Version | Also needs | Tested |
|---|---|---|---|
| Linux, GNOME | GNOME Shell 45 to 50 | `gnome-terminal` or `ptyxis` for the sign-in button | GNOME 50 on Ubuntu 26.04 (Wayland); 45 to 49 not yet |
| Linux, KDE / XFCE / Cinnamon / MATE | Python 3.11+ with pip | A system tray; `python3-gi` with AppIndicator for the best tray support; `python3-tk` for the battery panel | Tray app run on Ubuntu 26.04 (text menu); these desktops not yet |
| Windows | 10 or 11 | Nothing for the .exe; Python 3.11+ from python.org for `install.py` | Windows 10 2004: the .exe's setup, update, start, single copy and removal; Claude numbers. Windows 11 and other tools not yet |
| macOS | 12 or newer | Python 3.11+ from python.org (Apple's built-in Python is too old) | Not yet |

## Provider notes

Only Claude has been tested with a real account. The other tools are built
from what their own files and servers look like in other people's working
code, mainly [clanker-usage](https://github.com/wakamex/clanker-usage) (MIT),
and from Codex's own app-server documentation. They are tested against
sample answers, not live accounts. If one of them shows wrong numbers or
none, please open an issue.

| Tool | Login read from | Asks | Tested |
|---|---|---|---|
| Claude Code | `~/.claude/.credentials.json` (Linux, Windows); Keychain item `Claude Code-credentials` (macOS) | `api.anthropic.com/api/oauth/usage` | Yes |
| Codex | Nothing directly: it starts `codex app-server` and asks it, so Codex handles its own login. `~/.codex/auth.json` (or `$CODEX_HOME`) only for plan and email | `account/rateLimits/read` | No |
| Antigravity | `~/.gemini/antigravity-cli/antigravity-oauth-token`; on Windows also Credential Manager (`gemini:antigravity-unified`, `gemini:antigravity`) | Google Code Assist `retrieveUserQuotaSummary` | No |
| Gemini CLI | `~/.gemini/oauth_creds.json` (or `$GEMINI_CLI_HOME`) | Google Code Assist `retrieveUserQuota` | No |
| Cursor | `~/.config/cursor/auth.json` (Cursor's CLI); the tray app also reads the Cursor editor's `state.vscdb`, read-only | `api2.cursor.sh` `GetCurrentPeriodUsage` | No |

Things worth knowing:

- **Logins are only read, never changed.** When a tool's short-lived token
  has expired, the indicator does not renew it; it asks you to open the tool
  once (**Open ... in terminal**), and the tool renews its own login. Some
  other usage tools renew tokens and write them back into the tool's files;
  this one does not, so it can never sign a tool out.
- Google's tokens (Antigravity, Gemini CLI) last about an hour, so those two
  show **Reconnect** if their CLI has not run in the last hour. Claude's
  token lasts longer, and Codex renews its own through the app-server.
- **Antigravity** keeps its login in the system keyring when there is one.
  On Linux and macOS the indicator only reads the token file, so an
  Antigravity login kept in the keyring is not found yet.
- **Gemini CLI**: since 2026-06-18 only Gemini Code Assist Standard and
  Enterprise accounts can sign Gemini CLI in with Google; personal, Google
  AI Pro and Ultra accounts moved to Antigravity. Gemini CLI on an API key
  has no plan limits, so it stays hidden. It shows only once
  `oauth_creds.json` exists.
- **Cursor**: the GNOME extension reads only the CLI's login (`agent login`);
  editor-only users need the tray app or the CLI.
- Antigravity's quota service leaves out the Gemini models for old clients,
  so its request names the installed `agy` version, as `agy` itself does.

## Install

**Windows:** download `AI-Usage-Indicator.exe` from the
[latest release](https://github.com/saiftherehman/ai-usage-indicator/releases/latest)
and double-click it. A setup window asks whether to start it when you sign
in, installs it and starts it. No Python and no administrator rights needed;
it installs for your user only.

1. The first time, Windows may show **Windows protected your PC**, because
   the file is not signed with a paid certificate. Click **More info**, then
   **Run anyway**. To check the file is the one built from this code, compare
   `Get-FileHash AI-Usage-Indicator.exe` in PowerShell with the
   `.sha256` file next to it on the release page.
2. Click **Install**, then **Finish**. The icon appears next to the clock;
   if it is not there, click the `^` arrow and drag it out.

| | |
|---|---|
| Download | 21 MB, one file |
| Installed | `%LOCALAPPDATA%\Programs\AI Usage Indicator`, 20 MB. While it runs it also unpacks itself (about 41 MB) into a temporary folder that is removed when it quits |
| Start menu | **AI Usage Indicator**, to start it again after **Quit** |
| Start at sign-in | Optional, in the setup window. Run the file again to change it |
| Update | Download the new version and double-click it; it replaces the old one |
| Remove | **Settings > Apps > AI Usage Indicator > Uninstall**. It deletes the app, its shortcuts, log and settings |

Running it again while it is installed offers **Update** and **Remove...**.
It also removes the older Python-based versions (below), so there is never a
second icon.

**GNOME, macOS, other Linux desktops, or Windows from the code:** first get
the code: `git clone https://github.com/saiftherehman/ai-usage-indicator.git`,
or **Code > Download ZIP** on GitHub and unzip it.

**GNOME:**

```bash
cd ai-usage-indicator
./install.sh
```

It copies the extension to `~/.local/share/gnome-shell/extensions/` and turns
it on. On Wayland, log out and back in once; the marks then appear on the
right of the top bar. To remove it: `./uninstall.sh`.

**macOS, other Linux desktops (and Windows, if you prefer Python):**

```bash
cd ai-usage-indicator/tray
python3 install.py
```

On Windows type `py install.py`. Python 3.11 or newer is needed: older
versions no longer get security fixes, and the image library it uses (Pillow
13) needs 3.11. It copies the app and its two libraries (pystray and Pillow,
pinned versions, prebuilt packages only, each checked against the hash PyPI
published) into its own folder, starts it at every login and starts it now. On Windows the icon may
first sit behind the `^` arrow next to the clock; drag it out to keep it in
view. To remove it: `python3 install.py --remove`. That stops it and deletes
the app, its libraries, its log and its state; pip keeps no download cache
of it either.

| System | App folder | Started at login by |
|---|---|---|
| Windows | `%LOCALAPPDATA%\ai-usage-indicator` | `AI Usage Indicator` shortcut in the Startup folder |
| macOS | `~/Library/Application Support/ai-usage-indicator` | `~/Library/LaunchAgents/io.github.saiftherehman.ai-usage.plist` |
| Linux | `~/.local/share/ai-usage-indicator` | `~/.config/autostart/ai-usage-indicator.desktop` |

Running either installer again updates it in place; the tray installer stops
the running copy first. On GNOME the tray installer refuses and points to the
extension, and the tray app does not start while the extension is on, so you
never get two indicators. The tools' logins are never touched by installing
or removing.

**Updating from "Usage Indicator for Claude Code".** This project used to be
Claude-only, with the extension ID `claude-usage@saiftherehman.github.io`.
Both installers find that version and remove it (files, autostart entry,
log and state), once the new one is in place. On GNOME with Wayland the new
extension only starts after you log out and back in, so `install.sh` leaves
the old one running until then and skips it from the next login; running
`./install.sh` again later deletes its folder. The Windows .exe also removes
both Python-based versions.

## How it works

Every 5 minutes (the GNOME version also when you open the menu and the
numbers are over a minute old, or when a tool rewrites its login file; the
tray app also a minute after a failed check), for each tool:

1. It looks for the tool's command and login file. Neither: the tool stays
   hidden.
2. It reads the login. If it is missing or has run out, it says so and
   offers the sign-in or reconnect button instead of calling a server.
3. It asks the tool's server (or, for Codex, Codex itself) for the limits,
   with that login, and shows what comes back.

Each login is only sent to its own tool's server (table above). Nothing
else leaves the computer. Which notifications were already shown is kept in
`notified.json` in the state folder (`~/.cache/ai-usage/` for the GNOME
version; the tray app's folders are under Troubleshooting).

## Troubleshooting

| The indicator says | What to do |
|---|---|
| **Sign in** (red mark) | Open that tool's row, then **Sign in to ...**. A terminal opens with the tool's sign-in; finish it in the browser it opens |
| **Reconnect** | Open the row, then **Open ... in terminal**. Close the window when the numbers return |
| **Offline** | Nothing. It updates by itself when the connection is back |
| No AI tool found | Install and sign in to one of the tools; it appears by itself |
| Grey mark, numbers present | The last check is old or the server did not answer. It retries by itself, or use **Refresh now** |
| A tool you use is missing | See Provider notes: Gemini CLI on an API key and Antigravity with a keyring login are not shown |
| GNOME: nothing at all after installing | Log out and back in, then check it is on: `gnome-extensions info ai-usage@saiftherehman.github.io` |
| Tray app: no icon after installing | On Windows look behind the `^` arrow next to the clock. Otherwise check `tray.log` (below) |

Errors from the extension show up in `journalctl --user -b /usr/bin/gnome-shell`.

The tray app writes one line per check to `tray.log` (never a login),
capped at 100 KB: `%LOCALAPPDATA%\ai-usage\tray.log` on Windows,
`~/Library/Caches/ai-usage/tray.log` on macOS and `~/.cache/ai-usage/tray.log`
on Linux. After a failed check it retries within a minute.

On Windows, Claude Code's installer does not add itself to PATH. The tray
app finds it in its default folder (`%USERPROFILE%\.local\bin`) anyway; to
use `claude` in your own terminals, add that folder to your user PATH.

## Project layout

```text
ai-usage-indicator/
├── ai-usage@saiftherehman.github.io/
│   ├── metadata.json    name, ID and supported GNOME versions
│   ├── extension.js     top-bar marks, menu, network and process calls, notifications
│   ├── providers.js     each tool: where its login is, how to ask, how to read the answer
│   ├── state.js         the rules with no GNOME parts (states, colours, pace)
│   └── stylesheet.css   menu and battery styling
├── tray/                the tray app for Windows, macOS and other Linux desktops
│   ├── usage_tray.py    tray icon, menu, checks, notifications, log
│   ├── panel.py         the battery panel (tkinter)
│   ├── providers.py     the same tools as providers.js, in Python
│   ├── core.py          the same rules as state.js, in Python
│   ├── system.py        per-OS parts: logins, network, helper processes, terminal, notifications
│   ├── install.py       install with Python, start at login, --remove
│   ├── requirements.txt pinned library versions
│   ├── app.py           the Windows app's entry: setup window, removal or tray app
│   ├── winsetup.py      Windows app install and removal steps
│   ├── setup_window.py  the Windows setup window
│   ├── build_exe.py     builds AI-Usage-Indicator.exe with PyInstaller
│   ├── requirements-build.txt  pinned build tools
│   └── update_hashes.py adds PyPI's file hashes to both requirements files
├── tests/
│   ├── test_state.js    tests for state.js and providers.js
│   ├── test_core.py     the same cases for core.py and providers.py
│   └── test_system.py   finding tools, reading logins, the Codex call, the Windows terminal
├── .github/workflows/windows-app.yml  builds the .exe; attaches it to a release on a version tag
├── install.sh           GNOME extension install
├── uninstall.sh
├── CHANGELOG.md
└── LICENSE              MIT
```

## Where to change things

| What | Where |
|---|---|
| Add or change a tool | `providers.js` and `tray/providers.py` (keep them the same; a test compares them), then the cases in both test files |
| Refresh interval | `POLL_SECONDS` in `extension.js` and `tray/usage_tray.py` |
| When numbers count as old | `STALE_SECONDS` in `state.js` and `tray/core.py` (keep them the same) |
| Notification levels | `NOTIFY_LEVELS` in `state.js` and `tray/core.py` |
| Mark colour thresholds | `leftTone` in `state.js` and `left_tone` in `tray/core.py` |
| Retry after a failed check (tray app) | `RETRY_SECONDS` in `tray/usage_tray.py` |
| Wait for `codex app-server` and `agy --version` | `PROCESS_SECONDS` in `extension.js`, `PROCESS_TIMEOUT` in `tray/system.py` |
| Colours and sizes, GNOME | `stylesheet.css` (the battery cell width must match `CELL_WIDTH` in `extension.js`) |
| Colours and sizes, tray app | `COLORS` in `tray/usage_tray.py` (the marks), `TONES` and `CELL_W` in `tray/panel.py` |

## Building the Windows app

GitHub builds it: **Actions > Windows app > Run workflow** for a test build
(the .exe is on the run's page), or push a version tag (`git tag v4 &&
git push origin v4`) to build it and attach it to that release. To build by
hand on Windows:

```bat
cd tray
py -m pip install --only-binary :all: --require-hashes -r requirements.txt -r requirements-build.txt
py build_exe.py
```

It writes `tray\dist\AI-Usage-Indicator.exe` and its SHA-256. The version
shown in the Apps list is `VERSION` in `tray/winsetup.py`.

To change a library version, edit it in `tray/requirements.txt` or
`tray/requirements-build.txt`, then run `python3 tray/update_hashes.py`: it
writes the hash of every file PyPI published for each pinned version, so pip
refuses anything else.

## Tests

```bash
gjs -m tests/test_state.js            # GNOME extension logic
python3 -m unittest discover tests    # tray app logic
```

`gjs` comes with GNOME. `test_state.js` and `test_core.py` check the same
cases (each tool's login, requests and answers with a fake network; colours,
pace, notification levels, the colour guide), and `test_core.py` also loads
`providers.js` through `gjs` to check that both describe the same tools, so
the two versions follow the same rules. `test_system.py` runs a fake
`codex app-server` to check the JSON-RPC call and its timeout, the Windows
terminal command, the installer order and how the Windows app picks setup or
tray. The menus and the panel are checked by hand, on GNOME (also in a
headless GNOME Shell with sample logins) and on Windows.

## License

[MIT](LICENSE). The per-tool request and answer formats follow
[clanker-usage](https://github.com/wakamex/clanker-usage), MIT licensed,
copyright 2026 Mihai.
