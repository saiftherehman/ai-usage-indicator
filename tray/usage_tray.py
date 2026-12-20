"""Usage Indicator for Claude Code: a tray icon for Windows, macOS and Linux
desktops other than GNOME (GNOME has its own extension in this repo).

The star's colour follows what is left of the current session; its menu
shows the session and weekly limits, when they refill and whether they last.
"""
import json
import logging
import logging.handlers
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))   # where install.py puts the libraries
import pystray  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import core  # noqa: E402
import system  # noqa: E402

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
USAGE_PAGE = "https://claude.ai/settings/usage"
INSTALL_PAGE = "https://claude.com/claude-code"
POLL_SECONDS = 300          # background check every 5 minutes
RETRY_SECONDS = 60          # sooner after a failed check, e.g. no network yet at login
HTTP_TIMEOUT = 20
LOG_BYTES = 100_000          # tray.log is capped at this size (one old copy kept)
log = logging.getLogger("claude-usage")

COLORS = {"green": "#6fd36f", "blue": "#5aa9f0", "yellow": "#f2d84a",
          "orange": "#f08a30", "red": "#ff5a5a", "grey": "#8a8a8a"}


def draw_star(tone):
    """Eight-spoke star, like the GNOME version's top-bar mark."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for x1, y1, x2, y2 in ((32, 6, 32, 58), (6, 32, 58, 32), (13, 13, 51, 51), (13, 51, 51, 13)):
        d.line((x1, y1, x2, y2), fill=COLORS[tone], width=10)
    return img


STARS = {tone: draw_star(tone) for tone in COLORS}


def clock_time(iso):
    try:
        local = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return ""
    return local.strftime("%H:%M" if local.date() == datetime.now().date() else "%a %H:%M")


def limit_lines(title, used, resets_at, window, dim):
    """Two menu lines for one limit, e.g.
    Session  ■■■■■■□□□□  62% left
       Refills in 2h 10m (14:30), lasts till then"""
    if used is None:
        return [f"{title}  no data"]
    left = 100 - min(100, used)
    p = core.pace(used, resets_at, core.WINDOW_SECONDS[window], time.time() * 1000)
    when = ("not started yet" if p["until"] is None
            else f"refills in {core.format_duration(p['until'])} ({clock_time(resets_at)})")
    verdict = {"idle": "full", "fine": "lasts till then", "empty": "empty",
               "fast": f"! runs out {core.format_duration((p['until'] or 0) - (p['empty_in'] or 0))} early",
               }[p["verdict"]]
    old = "  (old numbers)" if dim else ""
    return [f"{title}  {core.bar(left)}  {left}% left{old}", f"     {when[0].upper()}{when[1:]}, {verdict}"]


class StarIcon(pystray.Icon):
    """On Windows pystray opens the menu only on a right click; open it on a
    left click too, as the other systems and the GNOME version do."""

    def _on_notify(self, wparam, lparam):
        if system.SYSTEM == "Windows":
            from pystray._util import win32
            if lparam == win32.WM_LBUTTONUP:
                lparam = win32.WM_RBUTTONUP
        super()._on_notify(wparam, lparam)


class Tray:
    def __init__(self):
        self.state, self.data, self.fetched_at = "loading", None, 0
        self.plan = self.signin_until = None
        self.notified_file = system.state_dir() / "notified.json"
        try:
            self.notified = json.loads(self.notified_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.notified = {}
        self.wake = threading.Event()
        self.icon = StarIcon("claude-usage", STARS["grey"], "Usage Indicator for Claude Code",
                                 pystray.Menu(self.menu_items))

    # ------------------------------------------------------------ checking

    def check(self):
        """Read the login, ask the server, update the icon and menu."""
        if not system.claude_path():
            self.state = "notinstalled"
            return
        login = core.creds_state(system.read_login(), time.time() * 1000)
        self.plan, self.signin_until = login.get("plan"), login.get("signin_until")
        if login["state"] != "ok":
            self.state = login["state"]
            expires = (json.loads(system.read_login() or "{}").get("claudeAiOauth") or {}).get("expiresAt")
            log.info("login %s (token expires in %s s by this clock)", self.state,
                     round(expires / 1000 - time.time()) if expires else "unknown")
            return
        req = urllib.request.Request(USAGE_URL, headers={
            "Authorization": f"Bearer {login['token']}",
            "anthropic-beta": "oauth-2025-04-20",
            "Content-Type": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                self.data = json.loads(resp.read())
            self.fetched_at = time.time()
            self.state = "limit" if core.usage_summary(self.data)[3] else "ok"
            self.announce()
        except urllib.error.HTTPError as e:
            self.state = core.http_state(e.code, False)
            log.info("server answered HTTP %s", e.code)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            self.state = "offline"
            log.info("offline: %s", getattr(e, "reason", e))
        except ValueError:
            self.state = "server"
            log.info("server sent something that is not JSON")

    def announce(self):
        """Notify once per level (80, 95, 100%) per limit window."""
        for key, name in (("five_hour", "Session"), ("seven_day", "Weekly")):
            part = (self.data or {}).get(key)
            if not part:
                continue
            for level in core.new_levels(self.notified, key, core.js_round(part["utilization"]), part.get("resets_at")):
                body = (f"{name} limit used up. It refills at {clock_time(part.get('resets_at'))}."
                        if level >= 100 else f"{name}: {100 - level}% left.")
                system.notify(self.icon, f"{name} limit at {level}%", body)
        try:
            self.notified_file.parent.mkdir(parents=True, exist_ok=True)
            self.notified_file.write_text(json.dumps(self.notified), encoding="utf-8")
        except OSError:
            pass

    def loop(self):
        while True:
            try:
                self.check()
                log.info("check done: %s", self.state)
                self.refresh_view()
            except Exception:   # keep checking even after an unexpected error
                log.exception("check failed")
                self.state = "server"
            failed = self.state in ("offline", "server", "loading")
            self.wake.wait(RETRY_SECONDS if failed else POLL_SECONDS)
            self.wake.clear()

    # ------------------------------------------------------------ view

    def stale(self):
        return bool(self.data) and (time.time() - self.fetched_at > core.STALE_SECONDS
                                    or self.state in ("offline", "server", "reconnect"))

    def refresh_view(self):
        self.icon.icon = STARS[core.star_tone(self.state, self.data, self.stale())]
        panel = core.STATES[self.state][0]
        s_used, w_used, _, _ = core.usage_summary(self.data)
        if panel:
            self.icon.title = f"Claude usage: {panel}"
        elif s_used is not None:
            self.icon.title = f"Session {100 - s_used}% left, weekly {100 - (w_used or 0)}% left"
        self.icon.update_menu()

    def menu_items(self):
        item = pystray.MenuItem
        headline, todo = core.STATES[self.state][1:]
        account = "  ·  ".join(x for x in (self.plan and f"{self.plan} plan", system.read_email()) if x)
        rows = [item(f"Claude limits: {headline}", None, enabled=False)]
        if account:
            rows.append(item(account, None, enabled=False))
        if todo:
            rows.append(item(todo, None, enabled=False))
        action = {"signin": ("Sign in to Claude", lambda: self.run_fix(system.SIGNIN_ARGS)),
                  "reconnect": ("Open Claude in terminal", lambda: self.run_fix(system.RECONNECT_ARGS)),
                  "notinstalled": ("How to install Claude Code", lambda: webbrowser.open(INSTALL_PAGE))}.get(self.state)
        if action:
            rows.append(item(action[0], action[1]))
        if self.data:
            dim = self.stale()
            rows.append(pystray.Menu.SEPARATOR)
            for key, title in (("five_hour", "Session"), ("seven_day", "Weekly ")):
                part = self.data.get(key)
                used = core.js_round(part["utilization"]) if part else None
                rows += [item(line, None, enabled=False)
                         for line in limit_lines(title, used, part and part.get("resets_at"), key, dim)]
        signin_left = self.signin_until / 1000 - time.time() if self.signin_until else None
        if signin_left is not None and 0 < signin_left < core.SIGNIN_WARN_DAYS * 86400:
            rows.append(item(f"Sign-in runs out in {core.format_duration(signin_left)}. "
                             "Open Claude Code before then to keep it.", None, enabled=False))
        rows.append(pystray.Menu.SEPARATOR)
        if self.state not in ("reconnect", "notinstalled"):     # those already show it, or can't
            rows.append(item("Open Claude in terminal", lambda: self.run_fix(system.RECONNECT_ARGS)))
        rows += [item("Refresh now", lambda: self.wake.set()),
                 item("Open usage page in browser", lambda: webbrowser.open(USAGE_PAGE)),
                 item("Quit", lambda: self.icon.stop())]
        return rows

    def run_fix(self, args):
        if not system.open_terminal(args) and args == system.SIGNIN_ARGS:
            webbrowser.open("https://claude.ai/login")
        # Check again a little later, once the sign-in or reconnect is done.
        threading.Timer(20, self.wake.set).start()

    def run(self):
        threading.Thread(target=self.loop, daemon=True).start()
        self.icon.run()     # must run on the main thread on macOS


def setup_log():
    folder = system.state_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(folder / "tray.log", maxBytes=LOG_BYTES,
                                                   backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


def main():
    setup_log()
    if system.gnome_extension_on():
        sys.exit("The GNOME Shell version of this indicator is on; it already shows the usage. Not starting a second one.")
    Tray().run()


if __name__ == "__main__":
    main()
