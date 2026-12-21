"""AI Usage Indicator: a tray icon for Windows, macOS and Linux desktops other
than GNOME (GNOME has its own extension in this repo).

It finds the AI coding tools on this computer (providers.py) and shows how
much of each one's limits is left. The icon holds one mark per tool, coloured
by its main limit. The menu, and the battery panel (panel.py) where tkinter
is available, show every limit, when it refills and whether it lasts. Each
check is logged to tray.log in the state folder (system.state_dir()).
"""
import json
import logging
import logging.handlers
import queue
import sys
import threading
import time
import urllib.error
import webbrowser
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))   # where install.py puts the libraries
import pystray  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import core  # noqa: E402
import system  # noqa: E402
from providers import PROVIDERS  # noqa: E402

# The battery panel needs tkinter. macOS cannot run it beside the tray icon
# (both must own the main thread), and some Linux systems lack python3-tk;
# both then keep the plain text menu.
try:
    if system.SYSTEM == "Darwin":
        raise ImportError
    import tkinter
    import panel
except ImportError:
    tkinter = panel = None

POLL_SECONDS = 300          # background check every 5 minutes
RETRY_SECONDS = 60          # sooner after a failed check, e.g. no network yet at login
LOG_BYTES = 100_000          # tray.log is capped at this size (one old copy kept)
log = logging.getLogger("ai-usage")

COLORS = {"green": "#6fd36f", "blue": "#5aa9f0", "yellow": "#f2d84a",
          "orange": "#f08a30", "red": "#ff5a5a", "grey": "#8a8a8a"}


def draw_marks(tones):
    """The tray icon: one eight-spoke star per tool, like the GNOME marks.
    One tool fills the icon, two sit side by side, three or four in a 2x2 grid."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    tones = tones or ["grey"]
    if len(tones) == 1:
        cells = [(0, 0, 64)]
    elif len(tones) == 2:
        cells = [(0, 16, 32), (32, 16, 32)]
    else:
        cells = [(0, 0, 32), (32, 0, 32), (0, 32, 32), (32, 32, 32)]
    for tone, (x, y, size) in zip(tones, cells):
        c, r, w = size / 2, size * 0.41, max(4, size // 6)
        for dx, dy in ((0, 1), (1, 0), (0.7, 0.7), (0.7, -0.7)):
            d.line((x + c - dx * r, y + c - dy * r, x + c + dx * r, y + c + dy * r), fill=COLORS[tone], width=w)
    return img


def clock_time(iso):
    try:
        local = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return ""
    return local.strftime("%H:%M" if local.date() == datetime.now().date() else "%a %H:%M")


def limit_info(used, resets_at, seconds, dim):
    """What one limit shows, for both the text menu and the panel. None if no data."""
    if used is None:
        return None
    left = 100 - min(100, used)
    p = core.pace(min(100, used), resets_at, seconds, time.time() * 1000)
    when = ("Not started yet" if p["until"] is None
            else f"Refills in {core.format_duration(p['until'])} ({clock_time(resets_at)})")
    verdict, verdict_tone = {
        "idle": ("full", "ok"), "fine": ("lasts till then", "ok"), "empty": ("empty", "crit"),
        "fast": (f"! runs out {core.format_duration((p['until'] or 0) - (p['empty_in'] or 0))} early", "warn"),
    }[p["verdict"]]
    return {"left": left, "tone": "grey" if dim else core.left_tone(left), "when": when,
            "verdict": verdict, "verdict_tone": "dim" if dim else verdict_tone, "dim": dim}


def limit_lines(title, info):
    """Two text-menu lines for one limit, e.g.
    Session  ▰▰▰▰▰▰▱▱▱▱  62% left
       Refills in 2h 10m (14:30), lasts till then"""
    if info is None:
        return [f"{title}  no data"]
    old = "  (old numbers)" if info["dim"] else ""
    return [f"{title}  {core.bar(info['left'])}  {info['left']}% left{old}",
            f"     {info['when']}, {info['verdict']}"]


class MarkIcon(pystray.Icon):
    """pystray on Windows opens the menu only on a right click. A left click
    opens the battery panel (or the menu, without tkinter), as on GNOME."""
    on_left_click = None

    def _on_notify(self, wparam, lparam):
        if system.SYSTEM == "Windows":
            from pystray._util import win32
            if lparam == win32.WM_LBUTTONUP:
                if self.on_left_click:
                    self.on_left_click()
                    return
                lparam = win32.WM_RBUTTONUP
        super()._on_notify(wparam, lparam)


class Tool:
    """One provider and what the last check found."""

    def __init__(self, provider):
        self.p = provider
        self.state, self.reading, self.login = "loading", None, {}
        self.fetched_at, self.detail, self.shown, self.installed = 0, "", False, False

    def stale(self):
        return bool(self.reading) and (time.time() - self.fetched_at > core.STALE_SECONDS
                                       or self.state in ("offline", "server", "reconnect"))

    def tone(self):
        return core.mark_tone(self.state, self.reading, self.stale())


class Tray:
    def __init__(self):
        self.tools = [Tool(p) for p in PROVIDERS]
        self.io = system.Io()
        self.checked_once = False
        self.notified_file = system.state_dir() / "notified.json"
        try:
            self.notified = json.loads(self.notified_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.notified = {}
        self.wake = threading.Event()
        self.ui = queue.Queue()     # requests for the panel, which lives on the main thread
        self.icon = MarkIcon("ai-usage", draw_marks([]), "AI Usage Indicator", pystray.Menu(self.menu_items))

    # ------------------------------------------------------------ checking

    def check(self, tool):
        """Read the tool's login, ask its server, keep what it said."""
        text = system.read_login(tool.p)
        login_found = next(iter(text.values()), None) is not None or bool(text.get("ide"))
        tool.login = tool.p.login(text, time.time() * 1000)
        tool.installed = bool(system.command_path(tool.p))
        tool.shown = core.is_shown(tool.p, tool.installed, login_found, tool.login["state"])
        tool.detail = ""
        if not tool.shown:
            tool.state, tool.reading = "loading", None
            return
        if tool.login["state"] != "ok":
            tool.state = tool.login["state"]
            if tool.state == "signin":
                tool.reading = None     # never show old numbers once signed out
            log.info("%s: login %s", tool.p.id, tool.state)
            return
        try:
            status, data = tool.p.fetch(tool.login, self.io)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            tool.state = "offline"
            log.info("%s: offline: %s", tool.p.id, getattr(e, "reason", e))
            return
        except ValueError:
            tool.state = "server"
            log.info("%s: server sent something that is not JSON", tool.p.id)
            return
        tool.state = core.http_state(status) if status else "server"
        if tool.state != "ok":
            tool.detail = f"Server answered with code {status}." if status else "No answer."
            log.info("%s: %s (HTTP %s)", tool.p.id, tool.state, status or "none")
            if tool.state == "signin":
                tool.reading = None
            return
        tool.reading = tool.p.parse(data)
        tool.fetched_at = time.time()
        tool.state = "limit" if core.usage_summary(tool.reading)[1] else "ok"
        self.announce(tool)

    def announce(self, tool):
        """Notify once per level (80, 95, 100%) per limit window."""
        changed = False
        for w in tool.reading["windows"]:
            used = core.round_used(w["used"])
            label = " ".join(x for x in (tool.p.name, w.get("group"), w["title"]) if x)
            for level in core.new_levels(self.notified, f"{tool.p.id}:{w['key']}", used, w.get("resets_at")):
                changed = True
                body = (f"Used up. It refills at {clock_time(w.get('resets_at'))}."
                        if level >= 100 else f"{100 - level}% left.")
                system.notify(self.icon, f"{label} limit at {level}%", body)
        if not changed:
            return
        try:
            self.notified = dict(list(self.notified.items())[-40:])   # keep the file tiny
            self.notified_file.parent.mkdir(parents=True, exist_ok=True)
            self.notified_file.write_text(json.dumps(self.notified), encoding="utf-8")
        except OSError:
            pass

    def announce_state(self, tool, before):
        """Notify when a tool gets signed out or needs a reconnect, when it is
        back, and when a used-up limit has refilled; as the GNOME version does."""
        after, name = tool.state, tool.p.name
        if not tool.shown or before == after or before == "loading" and after in ("ok", "limit"):
            return
        if after in ("signin", "reconnect"):
            _, headline, todo = core.state_text(after, name)
            system.notify(self.icon, headline if name in headline else f"{name}: {headline}", todo)
        elif before in ("signin", "reconnect") and after in ("ok", "limit"):
            system.notify(self.icon, f"{name} usage connected again", "Numbers are up to date.")
        elif before == "limit" and after == "ok":
            system.notify(self.icon, f"{name} is available again", "Your usage limit has refilled.")

    def loop(self):
        while True:
            for tool in self.tools:
                before = tool.state
                try:
                    self.check(tool)
                except Exception:   # keep checking even after an unexpected error
                    log.exception("%s: check failed", tool.p.id)
                    tool.state = "server"
                self.announce_state(tool, before)
            self.checked_once = True
            log.info("check done: %s", ", ".join(f"{t.p.id} {t.state}" for t in self.tools if t.shown) or "no tool found")
            self.refresh_view()
            failed = any(t.state in ("offline", "server") for t in self.tools if t.shown)
            self.wake.wait(RETRY_SECONDS if failed else POLL_SECONDS)
            self.wake.clear()

    # ------------------------------------------------------------ view

    def shown(self):
        return [t for t in self.tools if t.shown]

    def refresh_view(self):
        shown = self.shown()
        self.icon.icon = draw_marks([t.tone() for t in shown[:4]])
        parts = []
        for t in shown:
            panel_text = core.state_text(t.state, t.p.name)[0]
            first = core.usage_summary(t.reading)[0]
            parts.append(f"{t.p.name}: {panel_text or (f'{100 - min(100, first)}% left' if first is not None else '...')}")
        self.icon.title = "\n".join(parts) if parts else "AI Usage Indicator: no AI tool found"
        self.icon.update_menu()
        self.ui.put(("refresh",))

    def tool_view(self, t):
        """Everything the menu and the panel show for one tool, worked out once."""
        panel_text, headline, todo = core.state_text(t.state, t.p.name)
        first = core.usage_summary(t.reading)[0]
        dim = t.stale()
        limits = [(w.get("group"), w["title"], limit_info(core.round_used(w["used"]), w.get("resets_at"), w["seconds"], dim))
                  for w in (t.reading or {}).get("windows", [])]
        until = t.login.get("signin_until")
        left = until / 1000 - time.time() if until else None
        note = (f"Sign-in runs out in {core.format_duration(left)}. Open {t.p.name} before then to keep it."
                if left is not None and 0 < left < core.SIGNIN_WARN_DAYS * 86400 else "")
        plan = t.login.get("plan") or (t.reading or {}).get("plan")
        # Signed out: sign in. Otherwise the tool can always be opened in a
        # terminal (it also renews the tool's login), not only when it needs a reconnect.
        actions = []
        if t.state == "signin":
            actions.append((f"Sign in to {t.p.name}", lambda: self.run_fix(t)))
        elif t.installed:
            actions.append((f"Open {t.p.name} in terminal", lambda: self.run_fix(t)))
        if t.p.usage_page:
            actions.append((f"Open {t.p.name} usage page", lambda: webbrowser.open(t.p.usage_page)))
        if t.fetched_at:
            stamp = datetime.fromtimestamp(t.fetched_at).strftime("%H:%M")
            age = core.format_duration(time.time() - t.fetched_at)
            status = f"Last updated at {stamp} ({age} ago)" if dim else f"Updated at {stamp}"
        else:
            status = "Loading..." if t.state == "loading" else "No numbers yet"
        return {"id": t.p.id, "name": t.p.name, "tone": t.tone(),
                "summary": panel_text or (f"{100 - min(100, first)}% left" if first is not None else ""),
                "headline": headline if t.state not in ("ok", "loading") else "",
                "todo": todo if t.state not in ("ok", "loading") else "",
                "account": "  ·  ".join(x for x in (plan and f"{plan[0].upper()}{plan[1:]} plan", t.login.get("email")) if x),
                "limits": limits, "extras": (t.reading or {}).get("extras", []), "note": note,
                "status": status, "actions": actions}

    def view(self):
        tools = [self.tool_view(t) for t in self.shown()]
        return {"tools": tools, "none": not tools and self.checked_once,
                "tones": {v["tone"] for v in tools},
                "actions": [("Refresh now", self.wake.set), ("Quit", self.quit)]}

    def menu_items(self):
        item = pystray.MenuItem
        v = self.view()
        rows = [item("AI limits", None, enabled=False)]
        if v["none"]:
            rows += [item(text, None, enabled=False) for text in core.NONE_FOUND]
        if panel and system.SYSTEM != "Windows":     # Linux trays cannot report clicks
            rows.append(item("Show battery panel", lambda: self.ui.put(("show",))))
        for t in v["tools"]:
            lines = [item(text, None, enabled=False) for text in (t["account"], t["headline"], t["todo"]) if text]
            group = None
            for g, title, info in t["limits"]:
                if g and g != group:
                    lines.append(item(g, None, enabled=False))
                group = g
                lines += [item(line, None, enabled=False) for line in limit_lines(title.ljust(7), info)]
            lines += [item(text, None, enabled=False) for text in (*t["extras"], t["note"], t["status"]) if text]
            lines += [item(label, fn) for label, fn in t["actions"]]
            title = f"{t['name']}: {t['summary']}" if t["summary"] else t["name"]
            if len(v["tools"]) == 1:     # one tool: no need for a submenu
                rows += [pystray.Menu.SEPARATOR, item(title, None, enabled=False), *lines]
            else:
                rows.append(item(title, pystray.Menu(*lines)))
        rows.append(item("Mark colours", pystray.Menu(*[
            item(f"{tone.capitalize()}: {text}" + ("  (now)" if tone in v["tones"] else ""), None, enabled=False)
            for tone, text in core.MARK_GUIDE])))
        rows.append(pystray.Menu.SEPARATOR)
        rows += [item(label, fn) for label, fn in v["actions"]]
        return rows

    def quit(self):
        self.icon.stop()
        self.ui.put(("quit",))

    def run_fix(self, tool):
        command = system.command_path(tool.p)
        if not command:
            webbrowser.open(tool.p.install_page)
            return
        args = list(tool.p.signin) if tool.state == "signin" else []
        if not system.open_terminal([command, *args], tool.p.name):
            webbrowser.open(tool.p.install_page)
        # Check again a little later, once the sign-in or reconnect is done.
        threading.Timer(20, self.wake.set).start()

    def watch_stop(self):
        """The installers (install.py, the Windows setup) ask a running copy to
        quit by creating this file, so the icon is removed properly (a killed
        process leaves a ghost icon on Windows)."""
        stop = system.state_dir() / "stop"
        stop.unlink(missing_ok=True)
        while not stop.exists():
            time.sleep(1)
        stop.unlink(missing_ok=True)
        log.info("stop requested by the installer")
        self.quit()

    def run(self):
        threading.Thread(target=self.loop, daemon=True).start()
        threading.Thread(target=self.watch_stop, daemon=True).start()
        if panel is None:
            self.icon.run()     # must run on the main thread on macOS
            return
        root = tkinter.Tk()
        root.withdraw()
        board = panel.Panel(root)
        self.icon.on_left_click = lambda: self.ui.put(("show",))
        self.icon.run_detached()

        def pump():
            while not self.ui.empty():
                req = self.ui.get()
                if req[0] == "show":
                    board.show(self.view(), *root.winfo_pointerxy())
                elif req[0] == "refresh":
                    board.refresh(self.view())
                elif req[0] == "quit":
                    root.destroy()
                    return
            root.after(100, pump)

        pump()
        root.mainloop()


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
    if not system.first_instance():
        log.info("already running, not starting a second copy")
        return
    Tray().run()


if __name__ == "__main__":
    main()
