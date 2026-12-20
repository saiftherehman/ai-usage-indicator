"""The indicator's rules with no tray or OS parts, so they can be tested alone.

Same behaviour as state.js in the GNOME extension; tests/test_core.py checks
the same cases as tests/test_state.js.
"""
import json
from datetime import datetime

STALE_SECONDS = 15 * 60        # numbers older than this are shown dimmed
SIGNIN_WARN_DAYS = 5           # warn this long before the sign-in runs out
NOTIFY_LEVELS = (80, 95, 100)  # used-% levels that trigger a notification
WINDOW_SECONDS = {"five_hour": 5 * 3600, "seven_day": 7 * 86400}
MIN_PACE_SECONDS = 10 * 60     # too little history before this to guess a pace

# Short text for the tray tooltip, a headline and a plain "what to do" line.
STATES = {
    "ok":           (None, "Connected", ""),
    "limit":        (None, "Limit reached", "Wait for the reset time below, or use extra usage if it is on."),
    "signin":       ("Sign in", "Signed out of Claude", 'Choose "Sign in to Claude" and finish the sign-in in your browser.'),
    "reconnect":    ("Open Claude", "Needs a quick reconnect", 'Choose "Open Claude in terminal". It reconnects in a few seconds, then you can close that window.'),
    "offline":      ("Offline", "No internet connection", "Numbers are from the last check. It updates by itself when the internet is back."),
    "server":       (None, "Claude servers not answering", "Nothing to do. It retries by itself every few minutes."),
    "notinstalled": ("Not installed", "Claude Code is not installed", "Claude Code needs to be installed on this computer for the indicator to work."),
    "loading":      ("...", "Checking...", ""),
}


def creds_state(text, now_ms):
    """Look at the saved login before calling the server.
    Returns {"state": "ok", "token": ...} or {"state": "signin" | "reconnect", ...}."""
    try:
        c = (json.loads(text) or {}).get("claudeAiOauth") if text else None
    except (ValueError, AttributeError):
        c = None
    if not c or not c.get("accessToken"):
        return {"state": "signin"}
    refresh_until = c.get("refreshTokenExpiresAt")
    if refresh_until and refresh_until < now_ms:
        return {"state": "signin"}
    # The short-lived token only gets renewed while Claude Code runs.
    if c.get("expiresAt") and c["expiresAt"] < now_ms:
        return {"state": "reconnect", "plan": c.get("subscriptionType"), "signin_until": refresh_until}
    return {"state": "ok", "token": c["accessToken"], "plan": c.get("subscriptionType"),
            "signin_until": refresh_until}


def http_state(status, token_expired):
    if status == 200:
        return "ok"
    if status in (401, 403):
        return "reconnect" if token_expired else "signin"
    return "server"


def js_round(x):
    """Round halves up, like JavaScript's Math.round (Python's round(40.5) is 40)."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def usage_summary(data):
    """Used % of session and week, the worst of the two, and which limit is full."""
    data = data or {}
    s, w = data.get("five_hour"), data.get("seven_day")
    s_used = js_round(s["utilization"]) if s else None
    w_used = js_round(w["utilization"]) if w else None
    blocking = None
    if w_used is not None and w_used >= 100:
        blocking = ("Weekly", w.get("resets_at"))
    elif s_used is not None and s_used >= 100:
        blocking = ("Session", s.get("resets_at"))
    return s_used, w_used, max(s_used or 0, w_used or 0), blocking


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
    ("green", "More than 75% of the session left"),
    ("blue", "More than 50% left"),
    ("yellow", "More than 25% left"),
    ("orange", "Less than 25% left"),
    ("red", "Signed out, or a limit is used up"),
    ("grey", "Numbers are old, offline, or needs reconnecting"),
)


def star_tone(state, data, stale):
    if state in ("signin", "notinstalled"):
        return "red"
    if not data or stale:
        return "grey"
    s_used, _, _, blocking = usage_summary(data)
    if blocking:
        return "red"
    if s_used is None:
        return "grey"
    return left_tone(100 - s_used)


def pace(used_pct, resets_at, window_secs, now_ms):
    """Compare what is left with the time left before the refill.
    verdict: idle (not started), fine (lasts), fast (runs out first), empty."""
    if used_pct is None:
        return None
    used = min(100, max(0, used_pct))
    until = seconds_until(resets_at, now_ms)
    if until is None:
        return {"until": None, "empty_in": None, "verdict": "empty" if used >= 100 else "idle"}
    until = min(window_secs, max(0, until))
    elapsed = window_secs - until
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
