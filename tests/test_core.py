"""Tests for tray/core.py and tray/providers.py. Same cases as test_state.js, so
the tray app and the GNOME extension follow the same rules.
Run: python3 -m unittest discover tests"""
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tray"))
import core  # noqa: E402
from providers import BY_ID, PROVIDERS, jwt_claims, window_title  # noqa: E402

NOW = datetime(2026, 1, 10, 12, tzinfo=timezone.utc).timestamp() * 1000


def jwt(claims):
    """An unsigned JWT holding these claims, as the tools save them."""
    return "x." + base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=") + ".y"


class FakeIo:
    """A fake network: answers each request with the next canned reply and records what was asked."""

    def __init__(self, replies=(), rpc=None, version=None):
        self.replies, self.asked, self.env = list(replies), [], {}
        self._rpc, self._version = rpc, version

    def request(self, method, url, headers, body=None):
        self.asked.append(f"{method} {url}")
        return self.replies.pop(0)

    def rpc(self, command, args, method):
        return self._rpc(command, args, method) if self._rpc else None

    def version(self, command):
        return self._version


def reading(*used):
    return {"windows": [{"key": f"w{i}", "title": f"W{i}", "seconds": (i + 1) * 100, "used": u, "resets_at": f"r{i}"}
                        for i, u in enumerate(used)]}


class CoreTest(unittest.TestCase):
    def test_http_state(self):
        self.assertEqual(core.http_state(200), "ok")
        self.assertEqual(core.http_state(401), "signin")
        self.assertEqual(core.http_state(403), "signin")
        self.assertEqual(core.http_state(500), "server")

    def test_usage_summary(self):
        self.assertEqual(core.usage_summary(reading(40.4, 70.6)), (40, None))
        self.assertEqual(core.usage_summary(reading(100, 100))[1], ("W1", "r1"))
        self.assertEqual(core.usage_summary(reading(40.5))[0], 41)    # like Math.round
        self.assertEqual(core.usage_summary(None), (None, None))

    def test_state_text_and_shown(self):
        self.assertEqual(core.state_text("signin", "Codex")[1], "Signed out of Codex")
        self.assertTrue(core.is_shown(BY_ID["claude"], True, False, "signin"))
        self.assertFalse(core.is_shown(BY_ID["claude"], False, False, "signin"))
        self.assertFalse(core.is_shown(BY_ID["gemini"], True, False, "signin"))
        self.assertTrue(core.is_shown(BY_ID["gemini"], True, True, "ok"))
        self.assertFalse(core.is_shown(BY_ID["gemini"], True, True, "hidden"))

    def test_format_duration(self):
        self.assertEqual(core.format_duration(59 * 60), "59m")
        self.assertEqual(core.format_duration(3 * 3600 + 5 * 60), "3h 5m")
        self.assertEqual(core.format_duration(2 * 86400 + 4 * 3600), "2d 4h")
        self.assertEqual(core.format_duration(-5), "0m")

    def test_tones(self):
        self.assertEqual([core.left_tone(x) for x in (100, 75, 51, 26, 1, 0)],
                         ["green", "blue", "blue", "yellow", "orange", "red"])
        self.assertEqual(core.mark_tone("signin", None, False), "red")
        self.assertEqual(core.mark_tone("ok", reading(10), True), "grey")
        self.assertEqual(core.mark_tone("ok", reading(30, 90), False), "blue")
        self.assertEqual(core.mark_tone("ok", reading(30, 100), False), "red")

    def test_pace(self):
        w = 5 * 3600
        half = datetime.fromtimestamp(NOW / 1000 + w / 2, timezone.utc).isoformat()
        self.assertEqual(core.pace(40, half, w, NOW)["verdict"], "fine")
        self.assertEqual(core.pace(60, half, w, NOW)["verdict"], "fast")
        self.assertEqual(core.pace(100, half, w, NOW)["verdict"], "empty")
        self.assertEqual(core.pace(0, None, w, NOW)["verdict"], "idle")
        self.assertIsNone(core.pace(None, half, w, NOW))
        self.assertEqual(core.pace(60, half, None, NOW)["verdict"], "fine")

    def test_new_levels(self):
        seen = {}
        self.assertEqual(core.new_levels(seen, "claude:five_hour", 96, "r1"), [80, 95])
        self.assertEqual(core.new_levels(seen, "claude:five_hour", 97, "r1"), [])
        self.assertEqual(core.new_levels(seen, "claude:five_hour", 100, "r1"), [100])
        self.assertEqual(core.new_levels(seen, "claude:five_hour", 81, "r2"), [80])

    def test_bar(self):
        self.assertEqual(core.bar(100), "▰" * 10)
        self.assertEqual(core.bar(62), "▰" * 6 + "▱" * 4)
        self.assertEqual(core.bar(0), "▱" * 10)
        self.assertEqual(core.bar(25), "▰" * 3 + "▱" * 7)   # 2.5 cells rounds up


class ProviderTest(unittest.TestCase):
    def test_helpers(self):
        self.assertEqual(jwt_claims(jwt({"email": "a@b.c"})), {"email": "a@b.c"})
        self.assertIsNone(jwt_claims("nope"))
        self.assertEqual([window_title(s) for s in (18000, 86400, 604800, 2592000, 123, None)],
                         ["Session", "Day", "Week", "Month", "Limit", "Limit"])

    def test_claude(self):
        p = BY_ID["claude"]

        def creds(c):
            return {"creds": json.dumps({"claudeAiOauth": c}),
                    "account": json.dumps({"oauthAccount": {"emailAddress": "me@example.com"}})}
        self.assertEqual(p.login({}, NOW), {"state": "signin"})
        self.assertEqual(p.login({"creds": "{"}, NOW), {"state": "signin"})
        self.assertEqual(p.login({"creds": "[]"}, NOW), {"state": "signin"})
        self.assertEqual(p.login(creds({"accessToken": "t", "refreshTokenExpiresAt": NOW - 1}), NOW), {"state": "signin"})
        self.assertEqual(
            p.login(creds({"accessToken": "t", "expiresAt": NOW - 1, "refreshTokenExpiresAt": NOW + 1, "subscriptionType": "pro"}), NOW),
            {"state": "reconnect", "plan": "pro", "signin_until": NOW + 1, "email": "me@example.com"})
        self.assertEqual(p.login(creds({"accessToken": "t", "expiresAt": NOW + 1, "subscriptionType": "max"}), NOW),
                         {"state": "ok", "token": "t", "plan": "max", "signin_until": None, "email": "me@example.com"})
        self.assertEqual(p.parse({
            "five_hour": {"utilization": 8, "resets_at": "a"}, "seven_day": {"utilization": 1, "resets_at": "b"},
            "seven_day_breakdown": {"rows": [{"display_name": "Claude Code", "percent": 90}, {"display_name": "Chat", "percent": 0}]},
            "extra_usage": {"is_enabled": True, "used_credits": 1.5, "monthly_limit": 20, "currency": "USD"},
        }), {"windows": [
            {"key": "five_hour", "title": "Session", "seconds": 18000, "used": 8, "resets_at": "a", "group": None},
            {"key": "seven_day", "title": "Week", "seconds": 604800, "used": 1, "resets_at": "b", "group": None},
        ], "extras": ["Weekly use by: Claude Code 90%", "Extra usage this month: 1.50 of 20.00 USD"]})
        self.assertEqual([w["title"] for w in p.parse({"seven_day": {"utilization": 5, "resets_at": "b"}})["windows"]], ["Week"])

    def test_codex(self):
        p = BY_ID["codex"]
        id_token = jwt({"email": "me@example.com", "https://api.openai.com/auth": {"chatgpt_plan_type": "plus"}})
        self.assertEqual(p.login({"auth": json.dumps({"OPENAI_API_KEY": "k", "tokens": None})}, NOW), {"state": "signin"})
        self.assertEqual(p.login({"auth": json.dumps({"tokens": {"access_token": "t", "id_token": id_token}})}, NOW),
                         {"state": "ok", "plan": "plus", "email": "me@example.com"})
        r = p.parse({"planType": "plus", "rateLimits": {
            "primary": {"usedPercent": 12, "windowDurationMins": 300, "resetsAt": 1767960000},
            "secondary": {"usedPercent": 40, "windowDurationMins": 10080, "resetsAt": 1768400000},
            "credits": {"hasCredits": True, "unlimited": False, "balance": "250.75"}}})
        self.assertEqual(r["plan"], "plus")
        self.assertEqual([(w["title"], w["seconds"], w["used"]) for w in r["windows"]], [("Session", 18000, 12), ("Week", 604800, 40)])
        self.assertEqual(datetime.fromisoformat(r["windows"][0]["resets_at"]), datetime(2026, 1, 9, 12, tzinfo=timezone.utc))
        self.assertEqual(r["extras"], ["Credits left: 250"])
        io = FakeIo(rpc=lambda c, a, m: {"rateLimits": {}} if (c, m) == ("codex", "account/rateLimits/read") else None)
        self.assertEqual(p.fetch({}, io), (200, {"rateLimits": {}}))
        self.assertEqual(p.fetch({}, FakeIo())[0], 0)

    def test_antigravity(self):
        p = BY_ID["antigravity"]

        def token(expiry, **extra):
            return {"token": json.dumps({"token": {"access_token": "t", "expiry": expiry}, **extra})}
        self.assertEqual(p.login({}, NOW), {"state": "signin"})
        self.assertEqual(p.login(token("2026-01-10T11:00:00Z", id_token_email="me@example.com"), NOW),
                         {"state": "reconnect", "email": "me@example.com"})
        self.assertEqual(p.login(token("2026-01-10T13:00:00Z", auth_method="consumer"), NOW),
                         {"state": "ok", "token": "t", "email": None, "consumer": True})
        io = FakeIo([(200, {"cloudaicompanionProject": "p1", "paidTier": {"name": "Google AI Pro"}}),
                     (200, {"groups": [
                         {"displayName": "Gemini Models", "buckets": [
                             {"bucketId": "gemini-weekly", "window": "weekly", "remainingFraction": 0.75, "resetTime": "w"},
                             {"bucketId": "gemini-5h", "window": "5h", "remainingFraction": 1, "disabled": True}]},
                         {"displayName": "Claude and GPT models", "buckets": [
                             {"bucketId": "3p-weekly", "window": "weekly", "remainingFraction": 0.5, "resetTime": "w2"},
                             {"bucketId": "3p-5h", "window": "5h", "remainingFraction": 0.9, "resetTime": "s2"}]}]})],
                    version="1.6.0")
        status, data = p.fetch({"token": "t", "consumer": True}, io)
        self.assertEqual(io.asked, ["POST https://daily-cloudcode-pa.googleapis.com/v1internal:loadCodeAssist",
                                    "POST https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"])
        r = p.parse(data)
        self.assertEqual(r["plan"], "Google AI Pro")
        self.assertEqual([(w["group"], w["title"], round(w["used"])) for w in r["windows"]],
                         [("Claude and GPT", "Session", 10), ("Claude and GPT", "Week", 50), ("Gemini", "Week", 25)])
        self.assertEqual(p.fetch({"token": "t"}, FakeIo([(401, None)]))[0], 401)

    def test_gemini(self):
        p = BY_ID["gemini"]
        settings = json.dumps({"security": {"auth": {"selectedType": "gemini-api-key"}}})
        self.assertEqual(p.login({"settings": settings}, NOW), {"state": "hidden"})
        self.assertEqual(p.login({"creds": json.dumps({"access_token": "t", "expiry_date": NOW - 1})}, NOW),
                         {"state": "reconnect", "email": None})
        self.assertEqual(p.login({"creds": json.dumps({"access_token": "t", "expiry_date": NOW + 1})}, NOW),
                         {"state": "ok", "token": "t", "email": None})
        self.assertEqual(p.parse({"load": {"currentTier": {"name": "Standard"}}, "quota": {"buckets": [
            {"modelId": "gemini-3.5-pro", "remainingFraction": 0.5, "resetTime": "r"}, {"modelId": "x"}, {"remainingFraction": 1}]}}),
            {"plan": "Standard", "windows": [{"key": "gemini-3.5-pro", "title": "Day", "seconds": 86400,
                                              "used": 50, "resets_at": "r", "group": "gemini-3.5-pro"}], "extras": []})
        self.assertEqual(p.fetch({"token": "t"}, FakeIo([(200, {})]))[0], 0)

    def test_cursor(self):
        p = BY_ID["cursor"]
        self.assertEqual(p.login({}, NOW), {"state": "signin"})
        self.assertEqual(p.login({"auth": json.dumps({"accessToken": jwt({"exp": NOW / 1000 - 1})})}, NOW), {"state": "reconnect"})
        self.assertEqual(p.login({"ide": jwt({"exp": NOW / 1000 + 60})}, NOW)["state"], "ok")
        io = FakeIo([(200, {"billingCycleStart": "1767225600000", "billingCycleEnd": "1769904000000",
                            "planUsage": {"totalPercentUsed": 42.5}}),
                     (200, {"planInfo": {"planName": "Pro"}})])
        r = p.parse(p.fetch({"token": "t"}, io)[1])
        self.assertEqual(r["plan"], "Pro")
        self.assertEqual([(w["title"], w["seconds"], w["used"]) for w in r["windows"]], [("Month", 2678400, 42.5)])
        self.assertEqual(datetime.fromisoformat(r["windows"][0]["resets_at"]), datetime(2026, 2, 1, tzinfo=timezone.utc))


@unittest.skipUnless(shutil.which("gjs"), "needs gjs (comes with GNOME) to read providers.js")
class ProviderParityTest(unittest.TestCase):
    """providers.js and providers.py describe the same tools the same way."""

    def test_same_tools(self):
        ext = Path(__file__).resolve().parent.parent / "ai-usage@saiftherehman.github.io" / "providers.js"
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(f"import {{PROVIDERS}} from '{ext.as_uri()}';\n"
                    "print(JSON.stringify(PROVIDERS.map(p => [p.id, p.name, p.tag, p.commands, p.signin,"
                    " !!p.needsLogin, p.installPage, p.usagePage])));\n")
        try:
            out = subprocess.run(["gjs", "-m", f.name], capture_output=True, text=True, timeout=30, check=True).stdout
        finally:
            Path(f.name).unlink()
        js = json.loads(out)
        py = [[p.id, p.name, p.tag, list(p.commands), list(p.signin), p.needs_login, p.install_page, p.usage_page]
              for p in PROVIDERS]
        self.assertEqual(js, py)


class GuideTest(unittest.TestCase):
    def test_mark_guide_matches_gnome_extension(self):
        js = (Path(__file__).resolve().parent.parent / "ai-usage@saiftherehman.github.io" / "state.js").read_text()
        block = js[js.index("MARK_GUIDE = ["):js.index("];", js.index("MARK_GUIDE = ["))]
        pairs = tuple(re.findall(r"\['(\w+)', '([^']+)'\]", block))
        self.assertEqual(pairs, core.MARK_GUIDE)


if __name__ == "__main__":
    unittest.main()
