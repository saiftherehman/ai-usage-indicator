"""Tests for tray/system.py: finding tools, reading logins and the helper-process
calls. Run: python3 -m unittest discover tests"""
import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tray"))
import system  # noqa: E402
from providers import BY_ID  # noqa: E402

# A stand-in for `codex app-server`: answers initialize and one rate-limits read.
FAKE_CODEX = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, sys
    for line in sys.stdin:
        m = json.loads(line)
        if m.get("method") == "initialize":
            print(json.dumps({"id": m["id"], "result": {}}), flush=True)
        elif m.get("method") == "account/rateLimits/read":
            print(json.dumps({"id": m["id"], "result": {"rateLimits": {"primary": {"usedPercent": 5}}}}), flush=True)
    """)


def script(folder, name, text):
    path = Path(folder) / name
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class CommandPathTest(unittest.TestCase):
    def test_found_on_path(self):
        with mock.patch("shutil.which", return_value="/usr/bin/claude"):
            self.assertEqual(system.command_path(BY_ID["claude"]), "/usr/bin/claude")

    def test_default_folder_when_not_on_path(self):
        # Claude Code's Windows installer does not add ~/.local/bin to PATH.
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "claude.exe"
            exe.write_text("")
            with mock.patch("shutil.which", return_value=None), mock.patch.dict(system.DEFAULT_PATHS, {"claude": exe}):
                self.assertEqual(system.command_path(BY_ID["claude"]), str(exe))

    def test_not_installed(self):
        with mock.patch("shutil.which", return_value=None), \
                mock.patch.dict(system.DEFAULT_PATHS, {"claude": Path("/nonexistent/claude")}):
            self.assertIsNone(system.command_path(BY_ID["claude"]))


@unittest.skipIf(system.SYSTEM == "Windows", "uses a shell script as the fake tool")
class ReadLoginTest(unittest.TestCase):
    def test_reads_files_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".codex").mkdir()
            (home / ".codex" / "auth.json").write_text('{"tokens": {}}')
            with mock.patch.object(system, "HOME", home), mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CODEX_HOME", None)
                self.assertEqual(system.read_login(BY_ID["codex"]), {"auth": '{"tokens": {}}'})
                self.assertEqual(system.read_login(BY_ID["antigravity"]), {"token": None})


@unittest.skipIf(system.SYSTEM == "Windows", "uses a shell script as the fake tool")
class IoTest(unittest.TestCase):
    def test_rpc_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            script(tmp, "codex", FAKE_CODEX)
            with mock.patch.dict(os.environ, {"PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"}):
                got = system.Io().rpc("codex", ["app-server"], "account/rateLimits/read")
        self.assertEqual(got, {"rateLimits": {"primary": {"usedPercent": 5}}})

    def test_rpc_silent_tool_times_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            script(tmp, "codex", "#!/bin/sh\nsleep 30\n")
            with mock.patch.dict(os.environ, {"PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"}), \
                    mock.patch.object(system, "PROCESS_TIMEOUT", 1):
                self.assertIsNone(system.Io().rpc("codex", ["app-server"], "account/rateLimits/read"))

    def test_request_https_only(self):
        with self.assertRaises(ValueError):
            system.Io().request("GET", "file:///etc/passwd", {})

    def test_rpc_missing_tool(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(system.Io().rpc("codex", ["app-server"], "x"))

    def test_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            script(tmp, "agy", "#!/bin/sh\necho 'agy version 1.6.0, built today'\n")
            with mock.patch.dict(os.environ, {"PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"}):
                self.assertEqual(system.Io().version("agy"), "1.6.0")


class OpenTerminalTest(unittest.TestCase):
    def test_windows_title_is_quoted(self):
        # Unquoted, `start` takes the title for the program and Windows says it cannot find "Claude".
        with mock.patch.object(system, "SYSTEM", "Windows"), mock.patch("subprocess.Popen") as popen:
            self.assertTrue(system.open_terminal([r"C:\Users\Test User\.local\bin\claude.exe", "auth", "login"], "Claude"))
        self.assertEqual(popen.call_args.args[0],
                         'cmd /c start "Claude" cmd /k "C:\\Users\\Test User\\.local\\bin\\claude.exe" auth login')


class AppModeTest(unittest.TestCase):
    """app.py: a downloaded .exe opens setup, the installed one is the tray app."""

    def mode(self, argv, frozen, installed_copy):
        import app
        calls = []
        fake_setup = mock.Mock(run=lambda m: calls.append(m))
        fake_tray = mock.Mock(main=lambda: calls.append("tray"))
        with mock.patch.object(sys, "argv", argv), mock.patch.object(sys, "frozen", frozen, create=True), \
                mock.patch.object(app.winsetup, "running_installed_copy", return_value=installed_copy), \
                mock.patch.dict(sys.modules, {"setup_window": fake_setup, "usage_tray": fake_tray}):
            app.main()
        return calls

    def test_modes(self):
        self.assertEqual(self.mode(["x.exe"], True, False), ["install"])
        self.assertEqual(self.mode(["x.exe"], True, True), ["tray"])
        self.assertEqual(self.mode(["x.exe", "--uninstall"], True, True), ["uninstall"])
        self.assertEqual(self.mode(["usage_tray.py"], False, False), ["tray"])    # run from source


class WindowsRemoveTest(unittest.TestCase):
    """The Windows app deletes only its own folder, with the path taken literally."""

    def test_only_its_own_folder(self):
        import winsetup
        self.assertTrue(winsetup.is_app_folder(r"C:\Users\a\AppData\Local\Programs\AI Usage Indicator"))
        for other in (r"C:\Users\a\AppData\Local\Programs", r"C:\Users\a\AI Usage Indicator",
                      r"C:\Programs\Other", "/"):
            self.assertFalse(winsetup.is_app_folder(other), other)

    def test_path_is_literal(self):
        import base64
        import winsetup
        tricky = r"C:\Users\a%USERPROFILE%&'b\AppData\Local\Programs\AI Usage Indicator"
        script = winsetup.delete_later_script(tricky)
        self.assertIn(r"-LiteralPath 'C:\Users\a%USERPROFILE%&''b\AppData", script)
        self.assertEqual(base64.b64decode(winsetup.encoded(script)).decode("utf-16-le"), script)


class InstallerTest(unittest.TestCase):
    def test_failed_download_keeps_the_old_version(self):
        import subprocess
        import install
        failing_pip = mock.Mock(side_effect=subprocess.CalledProcessError(1, "pip"))
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(install, "DEST", Path(tmp) / "new"), \
                mock.patch.object(install, "SYSTEM", "Linux"), \
                mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"}), \
                mock.patch.object(install, "stop_running"), mock.patch.object(install, "run", failing_pip), \
                mock.patch.object(install, "remove_old") as remove_old, mock.patch.object(install, "start") as start:
            with self.assertRaises(SystemExit):
                install.install()
        remove_old.assert_not_called()
        start.assert_not_called()

    def test_installer_and_app_use_the_same_state_folder(self):
        # install.py --remove deletes this folder, so it must be the app's one.
        import install
        self.assertEqual(install.STATE, system.state_dir())


if __name__ == "__main__":
    unittest.main()
