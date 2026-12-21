"""The indicator's rules with no tray or OS parts, so they can be tested alone.

Same behaviour as state.js in the GNOME extension; tests/test_core.py checks
the same cases as tests/test_state.js.
"""
from datetime import datetime

STALE_SECONDS = 15 * 60        # numbers older than this are shown dimmed
SIGNIN_WARN_DAYS = 5           # warn this long before the sign-in runs out
NOTIFY_LEVELS = (80, 95, 100)  # used-% levels that trigger a notification
MIN_PACE_SECONDS = 10 * 60     # too little history before this to guess a pace

# Short text for the tray tooltip, a headline and a plain "what to do" line;
# {name} is the tool's name.
STATES = {
    "ok":        (None, "Connected", ""),
    "limit":     (None, "Limit reached", "Wait for the reset time below, or use extra usage if it is on."),
    "signin":    ("Sign in", "Signed out of {name}", 'Choose "Sign in to {name}" and finish the sign-in in your browser.'),
    "reconnect": ("Reconnect", "Needs a quick reconnect", 'Choose "Open {name} in terminal". It reconnects in a few seconds, then you can close that window.'),
    "offline":   ("Offline", "No internet connection", "Numbers are from the last check. It updates by itself when the internet is back."),
    "server":    (None, "{name} servers not answering", "Nothing to do. It retries by itself every few minutes."),
    "loading":   ("...", "Checking...", ""),
}

# Shown when none of the supported tools is on this computer.
NONE_FOUND = ("No AI tool found",
              "Install and sign in to Claude Code, Codex, Antigravity, Gemini CLI or Cursor. It shows up here by itself.")


def state_text(state, name):
    panel, headline, todo = STATES.get(state, STATES["loading"])
    return panel, headline.replace("{name}", name), todo.replace("{name}", name)


def is_shown(provider, installed, login_found, login_state):
    """Installed or signed in. Tools marked needs_login (Gemini CLI) only
    show once their login file exists; a "hidden" login never shows."""
    if login_state == "hidden":
        return False
    return login_found if provider.needs_login else installed or login_found


def http_state(status, token_expired):
    if status == 200:
        return "ok"
    if status in (401, 403):
        return "reconnect" if token_expired else "signin"
    return "server"


def js_round(x):
    """Round halves up, like JavaScript's Math.round (Python's round(40.5) is 40)."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def round_used(used):
    return js_round(used) if isinstance(used, (int, float)) and not isinstance(used, bool) else None


def usage_summary(reading):
    """The first window's used %, the highest of all, and the full window that
    refills last (the one actually blocking): (first, worst, (title, resets_at) or None)."""
    windows = [w for w in (reading or {}).get("windows", []) if round_used(w["used"]) is not None]
    first = round_used(windows[0]["used"]) if windows else None
    worst = max([0] + [round_used(w["used"]) for w in windows])
    full = [w for w in windows if round_used(w["used"]) >= 100]
    blocking = max(full, key=lambda w: w["seconds"] or 0) if full else None
    return first, worst, blocking and (blocking["title"], blocking["resets_at"])


def format_duration(secs):
    secs = max(0, int(secs))
    days, secs = divmod(secs, 86400)
    hours, secs = divmod(secs, 3600)
    mins = secs // 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {mins}m"
    return f"{mins}m"


def seconds_until(iso, now_ms):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp() - now_ms / 1000
    except ValueError:
        return None


def left_tone(left):
    """Colour for a given "% left", used for the star and the bars."""
    if left > 75:
        return "green"
    if left > 50:
        return "blue"
    if left > 25:
        return "yellow"
    if left > 0:
        return "orange"
    return "red"


# What each star colour means, as in state.js; the menu and panel show it.
STAR_GUIDE = (
    ("green", "More than 75% of the main limit left"),
    ("blue", "More than 50% left"),
    ("yellow", "More than 25% left"),
    ("orange", "Less than 25% left"),
    ("red", "Signed out, or a limit is used up"),
    ("grey", "Numbers are old, offline, or needs reconnecting"),
)


def star_tone(state, reading, stale):
    """Colour of a tool's mark, from its first window's "% left"."""
    if state == "signin":
        return "red"
    if not reading or stale:
        return "grey"
    first, _, blocking = usage_summary(reading)
    if blocking:
        return "red"
    if first is None:
        return "grey"
    return left_tone(100 - first)


def pace(used_pct, resets_at, window_secs, now_ms):
    """Compare what is left with the time left before the refill.
    verdict: idle (not started), fine (lasts), fast (runs out first), empty."""
    if used_pct is None:
        return None
    used = min(100, max(0, used_pct))
    until = seconds_until(resets_at, now_ms)
    if until is None:
        return {"until": None, "empty_in": None, "verdict": "empty" if used >= 100 else "idle"}
    # Without a known window length there is no pace to work out.
    until = min(window_secs or float("inf"), max(0, until))
    elapsed = window_secs - until if window_secs else 0
    out = {"until": until, "empty_in": None, "verdict": "fine"}
    if used >= 100:
        out["verdict"] = "empty"
    elif used > 0 and elapsed >= MIN_PACE_SECONDS:
        out["empty_in"] = (100 - used) * elapsed / used
        if out["empty_in"] < until:
            out["verdict"] = "fast"
    return out


def new_levels(seen, window, used, resets_at):
    """Notification levels newly crossed; `seen` remembers what was announced."""
    if used is None:
        return []
    key = f"{window}|{resets_at}"
    crossed = [lvl for lvl in NOTIFY_LEVELS if used >= lvl > seen.get(key, 0)]
    if crossed:
        seen[key] = crossed[-1]
    return crossed


def bar(left, cells=10):
    """Text battery for menus that can only show text: ▰▰▰▰▰▰▱▱▱▱"""
    full = js_round(max(0, min(100, left)) / (100 / cells))
    return "▰" * full + "▱" * (cells - full)
