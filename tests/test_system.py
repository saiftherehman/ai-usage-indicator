"""Tests for finding Claude Code in tray/system.py. Run: python3 -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tray"))
import system  # noqa: E402


class ClaudePathTest(unittest.TestCase):
    def test_found_on_path(self):
        with mock.patch("shutil.which", return_value="/usr/bin/claude"):
            self.assertEqual(system.claude_path(), "/usr/bin/claude")

    def test_default_folder_when_not_on_path(self):
        # Claude Code's Windows installer does not add ~/.local/bin to PATH.
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "claude.exe"
            exe.write_text("")
            with mock.patch("shutil.which", return_value=None), mock.patch.object(system, "CLAUDE_DEFAULT", exe):
                self.assertEqual(system.claude_path(), str(exe))

    def test_not_installed(self):
        with mock.patch("shutil.which", return_value=None), \
                mock.patch.object(system, "CLAUDE_DEFAULT", Path("/nonexistent/claude")):
            self.assertIsNone(system.claude_path())
            self.assertFalse(system.open_terminal(system.SIGNIN_ARGS))


class InstallerTest(unittest.TestCase):
    def test_installer_and_app_use_the_same_state_folder(self):
        # install.py --remove deletes this folder, so it must be the app's one.
        import install
        self.assertEqual(install.STATE, system.state_dir())


if __name__ == "__main__":
    unittest.main()
