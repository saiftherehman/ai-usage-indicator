"""The AI tools the indicator can show, as in providers.js for the GNOME
extension. Each provider says where its tool keeps its login, how to read it,
how to ask for the limits and how to turn the answer into a reading:

    {"plan": ..., "windows": [{"key", "title", "seconds", "used", "resets_at", "group"}], "extras": [text]}

"group" (may be None) names the models a window covers, shown as a sub-heading.

Network, files and processes come in through an `io` object (usage_tray.py),
so every provider can be tested with a fake one. Only Claude has been tested
against a real account (see README, "Provider notes").
"""
import base64
import json
import re
from datetime import datetime, timezone
from pathlib import Path

GOOGLE_API = "https://cloudcode-pa.googleapis.com/v1internal"
ANTIGRAVITY_API = "https://daily-cloudcode-pa.googleapis.com/v1internal"


def parse_json(text):
    """A JSON object from text, or None for anything else."""
    try:
        value = json.loads(text) if text else None
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def jwt_claims(token):
    """The middle part of a JWT, without checking the signature (only used to
    read the plan, email and expiry the tool already trusts)."""
    try:
        part = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (AttributeError, IndexError, ValueError):
        return None


def epoch_iso(secs):
    return datetime.fromtimestamp(secs, timezone.utc).isoformat() if isinstance(secs, (int, float)) else None


def ms_iso(ms):
    return epoch_iso(int(ms) / 1000) if re.fullmatch(r"\d+", str(ms or "")) else None


def window_title(seconds):
    """A short title from a window's length: 5 h is a session, 7 days a week."""
    for target, title in ((5 * 3600, "Session"), (86400, "Day"), (7 * 86400, "Week"), (30 * 86400, "Month")):
        if seconds and abs(seconds - target) / target <= 0.1:
            return title
    return "Limit"


def window(key, title, seconds, used, resets_at, group=None):
    return {"key": key, "title": title, "seconds": seconds, "used": used, "resets_at": resets_at, "group": group}


def google_plan(load):
    load = load or {}
    return (load.get("paidTier") or {}).get("name") or (load.get("currentTier") or {}).get("name")


def google_used(fraction):
    ok = isinstance(fraction, (int, float)) and not isinstance(fraction, bool) and 0 <= fraction <= 1
    return 100 - fraction * 100 if ok else None


def code_assist(io, base, token, headers, load_body, quota_method, project=None):
    """Google's Code Assist API answers with a project first, then the quota for it."""
    h = {**headers, "Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    status, load = io.request("POST", f"{base}:loadCodeAssist", h, load_body)
    if status != 200:
        return status, None
    project_id = (load or {}).get("cloudaicompanionProject") or project
    if not project_id:
        return 0, None
    status, quota = io.request("POST", f"{base}:{quota_method}", h, {"project": project_id})
    return (200, {"load": load, "quota": quota}) if status == 200 else (status, None)


class Provider:
    id = name = ""
    tag = ""               # shown next to the mark when more than one tool is found
    commands = ()          # any of these on PATH means the tool is installed
    signin = ()            # arguments that start a sign-in, after the command
    needs_login = False    # only shown once its login file exists
    install_page = usage_page = None

    def files(self, home, env):
        """Login files by name, read by system.read_login()."""
        return {}

    def login(self, text, now_ms):
        raise NotImplementedError

    def fetch(self, login, io):
        """(HTTP status, data); status 0 for "no answer"."""
        raise NotImplementedError

    def parse(self, data):
        raise NotImplementedError


class Claude(Provider):
    id, name, commands, signin = "claude", "Claude", ("claude",), ("auth", "login")
    tag = "Cl"
    install_page = "https://claude.com/claude-code"
    usage_page = "https://claude.ai/settings/usage"

    def files(self, home, env):
        return {"creds": home / ".claude" / ".credentials.json", "account": home / ".claude.json"}

    def login(self, text, now_ms):
        c = (parse_json(text.get("creds")) or {}).get("claudeAiOauth")
        email = ((parse_json(text.get("account")) or {}).get("oauthAccount") or {}).get("emailAddress")
        if not c or not c.get("accessToken"):
            return {"state": "signin"}
        refresh_until = c.get("refreshTokenExpiresAt")
        if refresh_until and refresh_until < now_ms:
            return {"state": "signin"}
        base = {"plan": c.get("subscriptionType"), "signin_until": refresh_until, "email": email}
        # The short-lived token only gets renewed while Claude Code runs.
        if c.get("expiresAt") and c["expiresAt"] < now_ms:
            return {"state": "reconnect", **base}
        return {"state": "ok", "token": c["accessToken"], **base}

    def fetch(self, login, io):
        return io.request("GET", "https://api.anthropic.com/api/oauth/usage",
                          {"Authorization": f"Bearer {login['token']}", "anthropic-beta": "oauth-2025-04-20"})

    def parse(self, d):
        d = d or {}
        windows = []
        if d.get("five_hour"):
            windows.append(window("five_hour", "Session", 5 * 3600, d["five_hour"]["utilization"], d["five_hour"].get("resets_at")))
        if d.get("seven_day"):
            windows.append(window("seven_day", "Week", 7 * 86400, d["seven_day"]["utilization"], d["seven_day"].get("resets_at")))
        extras = []
        rows = [r for r in (d.get("seven_day_breakdown") or {}).get("rows") or [] if r.get("percent", 0) > 0]
        if rows:
            extras.append("Weekly use by: " + ", ".join(f"{r['display_name']} {r['percent']}%" for r in rows))
        x = d.get("extra_usage") or {}
        if x.get("is_enabled"):
            dp = x.get("decimal_places")
            dp = 2 if dp is None else dp
            limit = f" of {float(x['monthly_limit']):.{dp}f}" if x.get("monthly_limit") is not None else ""
            extras.append(f"Extra usage this month: {float(x.get('used_credits') or 0):.{dp}f}{limit} {x.get('currency') or ''}".strip())
        return {"windows": windows, "extras": extras}


class Codex(Provider):
    """Asked through `codex app-server`, so Codex renews its own login."""
    id, name, commands, signin = "codex", "Codex", ("codex",), ("login",)
    tag = "Cx"
    install_page = "https://learn.chatgpt.com/docs/codex/cli"
    usage_page = "https://chatgpt.com/codex/settings/usage"

    def files(self, home, env):
        return {"auth": Path(env.get("CODEX_HOME") or home / ".codex") / "auth.json"}

    def login(self, text, now_ms):
        tokens = (parse_json(text.get("auth")) or {}).get("tokens") or {}
        if not tokens.get("access_token"):
            return {"state": "signin"}
        claims = jwt_claims(tokens.get("id_token") or "") or {}
        return {"state": "ok", "plan": (claims.get("https://api.openai.com/auth") or {}).get("chatgpt_plan_type"),
                "email": claims.get("email")}

    def fetch(self, login, io):
        result = io.rpc("codex", ["app-server"], "account/rateLimits/read")
        return (200, result) if result else (0, None)

    def parse(self, d):
        d = d or {}
        r = d.get("rateLimits") or {}
        windows = []
        for k in ("primary", "secondary"):
            w = r.get(k)
            if w:
                seconds = w["windowDurationMins"] * 60 if w.get("windowDurationMins") else None
                windows.append(window(k, window_title(seconds), seconds, w.get("usedPercent"), epoch_iso(w.get("resetsAt"))))
        c = r.get("credits") or {}
        extras = [f"Credits left: {int(float(c['balance']))}"] if c.get("hasCredits") and not c.get("unlimited") and "balance" in c else []
        return {"plan": d.get("planType") or r.get("planType"), "windows": windows, "extras": extras}


class Antigravity(Provider):
    id, name, commands = "antigravity", "Antigravity", ("agy",)
    tag = "Ag"
    install_page = "https://antigravity.google/"
    # Where agy keeps its login in Windows Credential Manager (read by system.py).
    credential_targets = ("gemini:antigravity-unified", "gemini:antigravity")

    def files(self, home, env):
        return {"token": home / ".gemini" / "antigravity-cli" / "antigravity-oauth-token"}

    def login(self, text, now_ms):
        j = parse_json(text.get("token")) or {}
        t = j.get("token") if isinstance(j.get("token"), dict) else j
        if not t.get("access_token"):
            return {"state": "signin"}
        email = j.get("id_token_email") or (jwt_claims(j.get("id_token") or "") or {}).get("email")
        try:
            expiry = datetime.fromisoformat(str(t.get("expiry")).replace("Z", "+00:00")).timestamp() * 1000
        except ValueError:
            expiry = None
        if expiry is not None and expiry < now_ms:
            return {"state": "reconnect", "email": email}
        return {"state": "ok", "token": t["access_token"], "email": email, "consumer": j.get("auth_method") == "consumer"}

    def fetch(self, login, io):
        # The quota service leaves out the Gemini group for old clients,
        # so the request names the installed agy version.
        headers = {"User-Agent": f"antigravity/cli/{io.version('agy') or '1.4.0'}"}
        if login.get("consumer"):
            headers["X-Aicode-Account-Track"] = "consumer"
        return code_assist(io, ANTIGRAVITY_API, login["token"], headers,
                           {"metadata": {"ideType": "ANTIGRAVITY"}}, "retrieveUserQuotaSummary")

    def parse(self, d):
        d = d or {}
        windows = []
        for group in (d.get("quota") or {}).get("groups") or []:
            scope = re.sub(r" models$", "", str(group.get("displayName") or "Quota"), flags=re.I)
            for b in group.get("buckets") or []:
                used = google_used(b.get("remainingFraction"))
                if b.get("disabled") or used is None:
                    continue
                seconds = {"5h": 5 * 3600, "weekly": 7 * 86400}.get(b.get("window"))
                windows.append(window(b.get("bucketId") or f"{scope}|{b.get('window')}", window_title(seconds),
                                      seconds, used, b.get("resetTime"), scope))
        # Groups with a 5 h limit first, shortest window first inside each,
        # since the mark follows the first window.
        def length(w):
            return w["seconds"] or float("inf")
        shortest = {g: min(length(w) for w in windows if w["group"] == g) for g in {w["group"] for w in windows}}
        windows.sort(key=lambda w: (shortest[w["group"]], length(w)))
        return {"plan": google_plan(d.get("load")), "windows": windows, "extras": []}


class Gemini(Provider):
    """Only Code Assist Standard and Enterprise accounts can still sign Gemini
    CLI in with Google; an API key has no plan limits to show."""
    id, name, commands, needs_login = "gemini", "Gemini CLI", ("gemini",), True
    tag = "Ge"
    install_page = "https://github.com/google-gemini/gemini-cli"

    def files(self, home, env):
        folder = Path(env.get("GEMINI_CLI_HOME") or home) / ".gemini"
        return {"creds": folder / "oauth_creds.json", "settings": folder / "settings.json"}

    def login(self, text, now_ms):
        kind = (((parse_json(text.get("settings")) or {}).get("security") or {}).get("auth") or {}).get("selectedType")
        if kind and kind != "oauth-personal":
            return {"state": "hidden"}
        c = parse_json(text.get("creds")) or {}
        if not c.get("access_token"):
            return {"state": "signin"}
        email = (jwt_claims(c.get("id_token") or "") or {}).get("email")
        if c.get("expiry_date") and c["expiry_date"] < now_ms:
            return {"state": "reconnect", "email": email}
        return {"state": "ok", "token": c["access_token"], "email": email}

    def fetch(self, login, io):
        project = io.env.get("GOOGLE_CLOUD_PROJECT") or io.env.get("GOOGLE_CLOUD_PROJECT_ID")
        metadata = {"ideType": "IDE_UNSPECIFIED", "platform": "PLATFORM_UNSPECIFIED", "pluginType": "GEMINI"}
        if project:
            metadata["duetProject"] = project
        return code_assist(io, GOOGLE_API, login["token"], {},
                           {"cloudaicompanionProject": project, "metadata": metadata}, "retrieveUserQuota", project)

    def parse(self, d):
        d = d or {}
        windows = [window(b["modelId"], "Day", 86400, google_used(b.get("remainingFraction")), b.get("resetTime"), b["modelId"])
                   for b in (d.get("quota") or {}).get("buckets") or []
                   if b.get("modelId") and google_used(b.get("remainingFraction")) is not None]
        return {"plan": google_plan(d.get("load")), "windows": windows, "extras": []}


class Cursor(Provider):
    """Cursor's CLI login, else the Cursor editor's (system.py reads its database)."""
    id, name, commands, signin = "cursor", "Cursor", ("agent", "cursor-agent"), ("login",)
    tag = "Cu"
    install_page = "https://cursor.com/cli"
    usage_page = "https://cursor.com/dashboard/usage"

    def files(self, home, env):
        return {"auth": Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "cursor" / "auth.json"}

    def login(self, text, now_ms):
        token = (parse_json(text.get("auth")) or {}).get("accessToken") or text.get("ide")
        if not token:
            return {"state": "signin"}
        exp = (jwt_claims(token) or {}).get("exp")
        if exp and exp * 1000 < now_ms:
            return {"state": "reconnect"}
        return {"state": "ok", "token": token}

    def fetch(self, login, io):
        headers = {"Authorization": f"Bearer {login['token']}", "Connect-Protocol-Version": "1",
                   "Content-Type": "application/json"}
        base = "https://api2.cursor.sh/aiserver.v1.DashboardService/"
        status, usage = io.request("POST", base + "GetCurrentPeriodUsage", headers, {})
        if status != 200:
            return status, None
        plan_status, plan = io.request("POST", base + "GetPlanInfo", headers, {})
        return 200, {"usage": usage, "planInfo": (plan or {}).get("planInfo") if plan_status == 200 else None}

    def parse(self, d):
        d = d or {}
        u = d.get("usage") or {}
        p = u.get("planUsage") or {}
        windows = []
        if isinstance(p.get("totalPercentUsed"), (int, float)):
            start, end = (int(u.get(k) or 0) for k in ("billingCycleStart", "billingCycleEnd"))
            windows.append(window("cycle", "Month", (end - start) / 1000 if end > start else None,
                                  p["totalPercentUsed"], ms_iso(u.get("billingCycleEnd"))))
        return {"plan": (d.get("planInfo") or {}).get("planName"), "windows": windows, "extras": []}


PROVIDERS = (Claude(), Codex(), Antigravity(), Gemini(), Cursor())
BY_ID = {p.id: p for p in PROVIDERS}
