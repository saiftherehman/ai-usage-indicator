"""Install the tray app for this user with Python: copy it, add its libraries,
start it at every login and start it now. macOS and Linux desktops except
GNOME (GNOME uses the extension: ../install.sh). On Windows the .exe from the
releases page (build_exe.py) needs no Python; this works there too.

    python3 install.py           install, or update (stops the running copy first)
    python3 install.py --remove  stop it, stop starting it at login, delete it
                                 and its log and state files
"""
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYSTEM = platform.system()
FILES = ("usage_tray.py", "core.py", "providers.py", "system.py", "panel.py")
NAME = "AI Usage Indicator"
HOME = Path.home()


def places(folder, state, label, title):
    """Where a copy lives: app folder, login autostart entry, log and state
    folder (the same as system.state_dir()), and its macOS label."""
    if SYSTEM == "Windows":
        local = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local"))
        startup = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        return local / folder, startup / f"{title}.lnk", local / state, label
    if SYSTEM == "Darwin":
        return (HOME / "Library" / "Application Support" / folder, HOME / "Library" / "LaunchAgents" / f"{label}.plist",
                HOME / "Library" / "Caches" / state, label)
    return (Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share")) / folder,
            Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "autostart" / f"{folder}.desktop",
            Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache")) / state, label)


DEST, AUTOSTART, STATE, LABEL = places("ai-usage-indicator", "ai-usage", "io.github.saiftherehman.ai-usage", NAME)
# The Claude-only version this replaces; install removes it.
OLD = places("claude-usage-indicator", "claude-usage", "io.github.saiftherehman.claude-usage",
             "Usage Indicator for Claude Code")
PYTHON = Path(sys.executable).with_name("pythonw.exe") if SYSTEM == "Windows" else Path(sys.executable)  # no console window
APP = DEST / "usage_tray.py"


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def add_autostart():
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    if SYSTEM == "Windows":
        run(["powershell", "-NoProfile", "-Command",
             f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({ps_quote(AUTOSTART)}); "
             f"$s.TargetPath = {ps_quote(PYTHON)}; $s.Arguments = '\"' + {ps_quote(APP)} + '\"'; "
             f"$s.WorkingDirectory = {ps_quote(DEST)}; $s.Save()"])
    elif SYSTEM == "Darwin":
        AUTOSTART.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{LABEL}</string>
  <key>ProgramArguments</key><array><string>{PYTHON}</string><string>{APP}</string></array>
  <key>RunAtLoad</key><true/>
</dict></plist>
""", encoding="utf-8")
    else:
        AUTOSTART.write_text(f"""[Desktop Entry]
Type=Application
Name={NAME}
Comment=How much of your AI coding limits is left, in the tray
Exec="{PYTHON}" "{APP}"
X-GNOME-Autostart-enabled=true
""", encoding="utf-8")


def stop_running(app=APP, state=STATE, label=LABEL):
    """Stop a running copy, so its files can be replaced (Windows locks loaded
    libraries) or deleted."""
    if SYSTEM == "Darwin":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"], capture_output=True)
    elif SYSTEM == "Windows":
        # Ask it to quit itself first (see watch_stop in usage_tray.py); a killed
        # process leaves a ghost icon in the notification area.
        stop = state / "stop"
        if app.exists():
            stop.parent.mkdir(parents=True, exist_ok=True)
            stop.touch()
            for _ in range(10):
                time.sleep(0.5)
                if not stop.exists():   # the app removes it when it quits
                    time.sleep(1)
                    break
        stop.unlink(missing_ok=True)
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "
                        f"('*' + {ps_quote(app)} + '*') }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}"],
                       capture_output=True)
    else:
        subprocess.run(["pkill", "-f", str(app)], capture_output=True)


def start():
    if SYSTEM == "Darwin":
        run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(AUTOSTART)])
    else:
        flags = {"creationflags": subprocess.DETACHED_PROCESS} if SYSTEM == "Windows" else {"start_new_session": True}
        subprocess.Popen([str(PYTHON), str(APP)], cwd=DEST, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, **flags)


def install():
    if SYSTEM == "Linux" and "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        sys.exit("This is GNOME: use the GNOME Shell extension instead. In the repo folder run ./install.sh")
    if sys.version_info < (3, 11):
        sys.exit(f"Python 3.11 or newer is needed; this is {platform.python_version()}. "
                 "Older versions no longer get security fixes. Get a current one from python.org.")
    if SYSTEM == "Windows" and not PYTHON.exists():
        sys.exit(f"pythonw.exe not found next to {sys.executable}. Install Python from python.org.")
    stop_running()
    DEST.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(DEST / "lib", ignore_errors=True)   # a clean copy of the pinned versions
    for name in FILES:
        shutil.copy2(HERE / name, DEST / name)
    print("Installing the libraries (pystray, Pillow) into", DEST / "lib")
    # --no-cache-dir: leave no downloaded packages behind in pip's cache.
    # --require-hashes: refuse any file that is not exactly what PyPI published.
    try:
        run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-cache-dir",
             "--only-binary", ":all:", "--require-hashes", "--upgrade", "--target", str(DEST / "lib"),
             "-r", str(HERE / "requirements.txt")])
    except subprocess.CalledProcessError:
        sys.exit("Installing the libraries failed (see pip's message above), usually a dropped download. "
                 "Any earlier version is still in place and running; run this again when the connection is back.")
    # Only now that the new copy is complete, so a failed download never leaves you with neither.
    remove_old()
    add_autostart()
    start()
    print(f"Installed in {DEST}. It starts at every login; its icon should appear in the tray now.")
    if SYSTEM == "Windows":
        print("If you don't see it, click the ^ arrow next to the clock and drag the icon out.")


def remove_old():
    """Stop and delete the Claude-only version, if it is installed."""
    folder, autostart, state, label = OLD
    if not folder.exists() and not autostart.exists():
        return
    stop_running(folder / "usage_tray.py", state, label)
    autostart.unlink(missing_ok=True)
    shutil.rmtree(folder, ignore_errors=True)
    shutil.rmtree(state, ignore_errors=True)
    print("Removed the earlier Claude-only version from", folder)


def remove():
    stop_running()
    if AUTOSTART.exists():
        AUTOSTART.unlink()
    shutil.rmtree(DEST, ignore_errors=True)
    shutil.rmtree(STATE, ignore_errors=True)        # tray.log and notified.json
    print("Removed. The AI tools' own logins are not touched.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--remove"]:
        remove()
    else:
        install()
