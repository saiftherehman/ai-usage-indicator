# Usage Indicator for Claude Code

A GNOME Shell extension that shows how much of your Claude Code limits is
left, right in the top bar. I kept opening the usage page in the browser to
see whether a long session would last, so this puts the numbers one click
away.

A small star in the top bar changes colour with what is left of the current
session. Click it and you get the session (5 hour) and weekly limits as two
battery bars, when each one refills, and whether you are on track to last
until then.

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

The menu also has:

- **Session and Weekly**, each with a battery bar, "% left", when it refills,
  and a pace line: "Lasts till then", or "Runs out 1h 20m early" if you keep
  going at the current rate.
- Your plan and account email, read from Claude Code's own files.
- **Refresh now**, **Open usage page in browser**, and **Open Claude in
  terminal** for a quick reconnect.
- A warning when the sign-in will run out within 5 days.

It sends a desktop notification when either limit passes 80%, 95% and 100%,
once per level per limit window.

## What you need

| | |
|---|---|
| Desktop | GNOME Shell 45 to 50 |
| Claude Code | Installed and signed in (`claude auth login`). The indicator uses its login |
| Terminal | `gnome-terminal` or `ptyxis`, only for the sign-in and reconnect buttons |

Tested on Ubuntu 26.04 with GNOME 50 on Wayland. Older GNOME versions in the
list above should work but have not been tried.

## Install

```bash
git clone https://github.com/saiftherehman/claude-usage-indicator.git
cd claude-usage-indicator
./install.sh
```

It copies the extension to `~/.local/share/gnome-shell/extensions/` and turns
it on. On Wayland, log out and back in once; the star then appears on the
right of the top bar. Running `./install.sh` again updates it.

To remove it: `./uninstall.sh`. Your Claude Code login is not touched.

## How it works, and what it reads

Every 5 minutes, and when you open the menu if the numbers are over a
minute old:

1. It reads `~/.claude/.credentials.json`, the login file Claude Code keeps.
   If the login is missing or has run out, it says so and offers the sign-in
   button instead of calling the server.
2. It sends one HTTPS request to `https://api.anthropic.com/api/oauth/usage`
   with that login, and shows the session and weekly numbers it gets back.

The login is only read, never changed, copied or logged, and it is only sent
to `api.anthropic.com`. Nothing else leaves the computer. The plan and email
in the menu come from `~/.claude.json`. Which notifications were already
shown is kept in `~/.cache/claude-usage/notified.json`.

Claude Code renews its short-lived token only while it runs. If you have not
used it for a while, the indicator shows **Open Claude** in the top bar:
click it, choose **Open Claude in terminal**, and close that window once the
numbers are back.

## Troubleshooting

| Top bar shows | What to do |
|---|---|
| **Sign in** | Click it, then **Sign in to Claude**. A terminal opens and starts `claude auth login`; finish the sign-in in the browser it opens |
| **Open Claude** | Click it, then **Open Claude in terminal**. Close the window when the numbers return |
| **Offline** | Nothing. It updates by itself when the connection is back |
| **Not installed** | Install Claude Code, then sign in |
| Grey star, numbers present | The last check is old or the server did not answer. It retries every 5 minutes, or use **Refresh now** |
| Nothing at all after installing | Log out and back in, then check it is on: `gnome-extensions info claude-usage@saiftherehman.github.io` |

Errors from the extension show up in `journalctl --user -b /usr/bin/gnome-shell`.

## Project layout

```text
claude-usage-indicator/
├── claude-usage@saiftherehman.github.io/
│   ├── metadata.json    name, ID and supported GNOME versions
│   ├── extension.js     top-bar star, menu, network check, notifications
│   ├── state.js         the logic with no GNOME parts (states, colours, pace)
│   └── stylesheet.css   menu and battery styling
├── tests/test_state.js  tests for state.js
├── install.sh
├── uninstall.sh
├── CHANGELOG.md
└── LICENSE              MIT
```

## Where to change things

| What | Where |
|---|---|
| Refresh interval | `POLL_SECONDS` in `extension.js` |
| When numbers count as old | `STALE_SECONDS` in `state.js` |
| Notification levels | `NOTIFY_LEVELS` in `state.js` |
| Star colour thresholds | `leftTone` in `state.js` |
| Colours and sizes in the menu | `stylesheet.css` (the battery cell width must match `CELL_WIDTH` in `extension.js`) |

## Tests

```bash
gjs -m tests/test_state.js
```

`gjs` comes with GNOME. The tests cover reading the login file, the server
answers, the colours, the pace guess and the notification levels. The parts
that draw the menu are checked by hand.

## License

[MIT](LICENSE)
