"""Tests for tray/panel.py keyboard use. Needs tkinter and a display, so it is
skipped where either is missing. Run: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tray"))
try:
    import tkinter as tk
    from panel import Panel
    ROOT = tk.Tk()
    ROOT.withdraw()
except Exception:       # no tkinter, or no display to open a window on
    ROOT = None

LIMIT = {"tone": "green", "left": 80, "when": "Resets in 2h", "verdict": "Lasts till then", "verdict_tone": "ok"}


def tool(tool_id, ran):
    return {"id": tool_id, "name": tool_id, "tone": "green", "summary": "80%", "account": "", "headline": "",
            "todo": "", "limits": [("", "Session", LIMIT)], "extras": [], "note": "", "status": "Checked now",
            "actions": [(f"Open {tool_id} in terminal", lambda: ran.append(tool_id))]}


@unittest.skipIf(ROOT is None, "needs tkinter and a display")
class KeyboardTest(unittest.TestCase):
    def setUp(self):
        self.ran = []
        self.view = {"tools": [tool("A", self.ran), tool("B", self.ran)], "none": False, "tones": {"green"},
                     "actions": [("Quit", lambda: self.ran.append("quit"))]}
        self.panel = Panel(ROOT)
        self.panel.show(self.view, 400, 900)
        ROOT.update()

    def tearDown(self):
        self.panel.close()

    def press(self, key):
        self.panel.win.focus_get().event_generate(key)
        ROOT.update()

    def focused(self):
        return getattr(self.panel.win.focus_get(), "focus_key", None)

    def test_down_and_up_walk_the_items_in_order(self):
        order = []
        for _ in range(5):
            self.press("<Down>")
            order.append(self.focused())
        self.assertEqual(order, [("tool", "A"), ("button", "Open A in terminal"), ("tool", "B"),
                                 ("guide",), ("button", "Quit")])
        self.press("<Up>")
        self.assertEqual(self.focused(), ("guide",))

    def test_tab_and_shift_tab_use_the_same_order(self):
        self.press("<Tab>")
        self.press("<Tab>")
        self.assertEqual(self.focused(), ("button", "Open A in terminal"))
        self.press("<Shift-Tab>")
        self.assertEqual(self.focused(), ("tool", "A"))

    def test_enter_opens_a_tool_and_keeps_focus_on_it(self):
        for _ in range(3):
            self.press("<Down>")
        self.press("<Return>")
        self.assertEqual(self.panel.open_tool, "B")
        self.assertEqual(self.focused(), ("tool", "B"))
        self.press("<Down>")
        self.assertEqual(self.focused(), ("button", "Open B in terminal"))

    def test_space_runs_a_button_and_closes_the_panel(self):
        self.press("<Down>")
        self.press("<Down>")
        self.press("<space>")
        self.assertEqual(self.ran, ["A"])
        self.assertIsNone(self.panel.win)

    def test_focus_survives_a_refresh(self):
        self.press("<Down>")
        self.panel.refresh(self.view)
        ROOT.update()
        self.assertEqual(self.focused(), ("tool", "A"))


if __name__ == "__main__":
    unittest.main()
