"""Tests for tray/core.py. Same cases as test_state.js, so the tray app and the
GNOME extension follow the same rules. Run: python3 -m unittest discover tests"""
import json
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tray"))
import core  # noqa: E402

NOW = datetime(2026, 1, 10, 12, tzinfo=timezone.utc).timestamp() * 1000


def creds(c):
    return json.dumps({"claudeAiOauth": c})


class CoreTest(unittest.TestCase):
    def test_creds_state(self):
        self.assertEqual(core.creds_state(None, NOW), {"state": "signin"})
        self.assertEqual(core.creds_state("{", NOW), {"state": "signin"})
        self.assertEqual(core.creds_state(creds({}), NOW), {"state": "signin"})
        self.assertEqual(core.creds_state(creds({"accessToken": "t", "refreshTokenExpiresAt": NOW - 1}), NOW),
                         {"state": "signin"})
        self.assertEqual(
            core.creds_state(creds({"accessToken": "t", "expiresAt": NOW - 1,
                                    "refreshTokenExpiresAt": NOW + 1, "subscriptionType": "pro"}), NOW),
            {"state": "reconnect", "plan": "pro", "signin_until": NOW + 1})
        self.assertEqual(
            core.creds_state(creds({"accessToken": "t", "expiresAt": NOW + 1, "subscriptionType": "max"}), NOW),
            {"state": "ok", "token": "t", "plan": "max", "signin_until": None})

    def test_http_state(self):
        self.assertEqual(core.http_state(200, False), "ok")
        self.assertEqual(core.http_state(401, False), "signin")
        self.assertEqual(core.http_state(403, True), "reconnect")
        self.assertEqual(core.http_state(500, False), "server")

    def test_usage_summary(self):
        self.assertEqual(core.usage_summary({"five_hour": {"utilization": 40.4}, "seven_day": {"utilization": 70.6}}),
                         (40, 71, 71, None))
        full = {"five_hour": {"utilization": 100, "resets_at": "a"}, "seven_day": {"utilization": 100, "resets_at": "b"}}
        self.assertEqual(core.usage_summary(full)[3], ("Weekly", "b"))
        self.assertEqual(core.usage_summary(None), (None, None, 0, None))
        self.assertEqual(core.usage_summary({"five_hour": {"utilization": 40.5}})[0], 41)  # like Math.round

    def test_format_duration(self):
        self.assertEqual(core.format_duration(59 * 60), "59m")
        self.assertEqual(core.format_duration(3 * 3600 + 5 * 60), "3h 5m")
        self.assertEqual(core.format_duration(2 * 86400 + 4 * 3600), "2d 4h")
        self.assertEqual(core.format_duration(-5), "0m")

    def test_tones(self):
        self.assertEqual([core.left_tone(x) for x in (100, 75, 51, 26, 1, 0)],
                         ["green", "blue", "blue", "yellow", "orange", "red"])
        self.assertEqual(core.star_tone("signin", None, False), "red")
        self.assertEqual(core.star_tone("ok", {"five_hour": {"utilization": 10}}, True), "grey")
        self.assertEqual(core.star_tone("ok", {"five_hour": {"utilization": 30}}, False), "blue")

    def test_pace(self):
        w = core.WINDOW_SECONDS["five_hour"]
        half = datetime.fromtimestamp(NOW / 1000 + w / 2, timezone.utc).isoformat()
        self.assertEqual(core.pace(40, half, w, NOW)["verdict"], "fine")
        self.assertEqual(core.pace(60, half, w, NOW)["verdict"], "fast")
        self.assertEqual(core.pace(100, half, w, NOW)["verdict"], "empty")
        self.assertEqual(core.pace(0, None, w, NOW)["verdict"], "idle")
        self.assertIsNone(core.pace(None, half, w, NOW))

    def test_new_levels(self):
        seen = {}
        self.assertEqual(core.new_levels(seen, "five_hour", 96, "r1"), [80, 95])
        self.assertEqual(core.new_levels(seen, "five_hour", 97, "r1"), [])
        self.assertEqual(core.new_levels(seen, "five_hour", 100, "r1"), [100])
        self.assertEqual(core.new_levels(seen, "five_hour", 81, "r2"), [80])

    def test_bar(self):
        self.assertEqual(core.bar(100), "▰" * 10)
        self.assertEqual(core.bar(62), "▰" * 6 + "▱" * 4)
        self.assertEqual(core.bar(0), "▱" * 10)
        self.assertEqual(core.bar(25), "▰" * 3 + "▱" * 7)   # 2.5 cells rounds up


class GuideTest(unittest.TestCase):
    def test_star_guide_matches_gnome_extension(self):
        js = (Path(__file__).resolve().parent.parent / "claude-usage@saiftherehman.github.io" / "state.js").read_text()
        block = js[js.index("STAR_GUIDE = ["):js.index("];", js.index("STAR_GUIDE = ["))]
        pairs = tuple(re.findall(r"\['(\w+)', '([^']+)'\]", block))
        self.assertEqual(pairs, core.STAR_GUIDE)


if __name__ == "__main__":
    unittest.main()
