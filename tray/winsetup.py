"""Installing and removing the Windows app. The one .exe copies itself to a
per-user folder and adds a Start menu shortcut, an optional start-at-login
entry and an entry in Windows' Apps list. No admin rights are needed.
setup_window.py shows these steps; app.py decides when to run them."""
import base64
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path, PureWindowsPath

import install      # the older Python installs, removed so there are never two icons
import system

NAME = "AI Usage Indicator"
VERSION = "4"
PUBLISHER = "saiftherehman"
EXE_NAME = "AI-Usage-Indicator.exe"
APP_KEY = "AIUsageIndicator"        # value name under Run, key name under Uninstall
DEST = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / NAME
EXE = DEST / EXE_NAME
START_MENU = (Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
              / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_KEY}"
NO_WINDOW = 0x08000000              # CREATE_NO_WINDOW: helper commands without a console flash


def is_installed():
    return EXE.is_file()


def running_installed_copy():
    """True when this process is the installed .exe (not a download being run)."""
    try:
        return EXE.is_file() and Path(sys.executable).resolve() == EXE.resolve()
    except OSError:
        return False


def starts_at_login():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, APP_KEY)
        return True
    except OSError:
        return False


def powershell(command):
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                   capture_output=True, timeout=60, creationflags=NO_WINDOW)


def stop_app():
    """Ask the running copy to quit (it watches for this file and removes its
    tray icon cleanly), then stop it if it has not after a few seconds."""
    stop = system.state_dir() / "stop"
    stop.parent.mkdir(parents=True, exist_ok=True)
    stop.touch()
    for _ in range(10):
        time.sleep(0.5)
        if not stop.exists():
            time.sleep(1)
            break
    stop.unlink(missing_ok=True)
    # A one-file .exe runs as two processes (a small launcher and the app);
    # leave this process and its own launcher alone.
    powershell("Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -eq "
               f"{install.ps_quote(EXE)} -and $_.ProcessId -notin @({os.getpid()}, {os.getppid()}) }} | "
               "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")


def remove_python_installs():
    """The versions installed with install.py: the Claude-only one and the
    Python-based one of this app. Their log and state folders go only for the
    Claude-only one; the other shares its folder with this app."""
    for folder, autostart, state, label in (install.OLD, (install.DEST, install.AUTOSTART, install.STATE, install.LABEL)):
        if not folder.exists() and not autostart.exists():
            continue
        install.stop_running(folder / "usage_tray.py", state, label)
        autostart.unlink(missing_ok=True)
        shutil.rmtree(folder, ignore_errors=True)
        if state != system.state_dir():
            shutil.rmtree(state, ignore_errors=True)


def set_start_at_login(on):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, APP_KEY, 0, winreg.REG_SZ, f'"{EXE}"')
        else:
            try:
                winreg.DeleteValue(key, APP_KEY)
            except FileNotFoundError:
                pass


def add_to_apps_list():
    """The entry in Settings > Apps, whose Uninstall runs this .exe --uninstall."""
    import winreg
    values = {
        "DisplayName": NAME, "DisplayVersion": VERSION, "Publisher": PUBLISHER,
        "DisplayIcon": str(EXE), "InstallLocation": str(DEST),
        "UninstallString": f'"{EXE}" --uninstall',
        "URLInfoAbout": "https://github.com/saiftherehman/ai-usage-indicator",
    }
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        for name, value in values.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, EXE.stat().st_size // 1024)


def install_steps(start_at_login):
    """(text, step) pairs, so the window can show each step as it runs."""
    def copy():
        DEST.mkdir(parents=True, exist_ok=True)
        if not running_installed_copy():
            shutil.copy2(sys.executable, EXE)

    return [
        ("Closing the running copy", stop_app if is_installed() else lambda: None),
        ("Removing older versions", remove_python_installs),
        ("Copying the app", copy),
        ("Adding it to the Start menu", lambda: powershell(
            f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({install.ps_quote(START_MENU)}); "
            f"$s.TargetPath = {install.ps_quote(EXE)}; $s.WorkingDirectory = {install.ps_quote(DEST)}; $s.Save()")),
        ("Setting it to start when you sign in" if start_at_login else "Turning off start at sign-in",
         lambda: set_start_at_login(start_at_login)),
        ("Adding it to the Apps list", add_to_apps_list),
    ]


def remove_steps():
    import winreg

    def forget():
        set_start_at_login(False)
        START_MENU.unlink(missing_ok=True)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
        except FileNotFoundError:
            pass

    def delete_files():
        shutil.rmtree(system.state_dir(), ignore_errors=True)       # tray.log and notified.json
        if not is_app_folder(DEST):
            raise RuntimeError(f"Not deleting {DEST}: it is not this app's folder")
        if running_installed_copy():
            # A running .exe cannot delete itself: a short-lived helper tries
            # once a second, for up to a minute, until this window has closed.
            subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                              encoded(delete_later_script(DEST))], creationflags=NO_WINDOW)
        else:
            shutil.rmtree(DEST, ignore_errors=True)

    return [
        ("Closing the app", stop_app),
        ("Removing the shortcuts and the Apps list entry", forget),
        ("Deleting the app, its log and settings", delete_files),
    ]


def is_app_folder(path):
    """Only ever delete a folder named like this app's, inside a Programs folder."""
    path = PureWindowsPath(path)
    return path.name == NAME and path.parent.name == "Programs" and len(path.parts) >= 4


def delete_later_script(path):
    """PowerShell that deletes `path` once nothing holds it open. The path is a
    literal string (quotes doubled), so no shell expands anything in it."""
    literal = "'" + str(path).replace("'", "''") + "'"
    return (f"for ($i = 0; $i -lt 60; $i++) {{ Start-Sleep -Seconds 1; "
            f"Remove-Item -LiteralPath {literal} -Recurse -Force -ErrorAction SilentlyContinue; "
            f"if (-not (Test-Path -LiteralPath {literal})) {{ break }} }}")


def encoded(script):
    """For powershell -EncodedCommand: no command-line quoting to get wrong."""
    return base64.b64encode(script.encode("utf-16-le")).decode()


def launch():
    subprocess.Popen([str(EXE)], cwd=DEST, creationflags=subprocess.DETACHED_PROCESS)
