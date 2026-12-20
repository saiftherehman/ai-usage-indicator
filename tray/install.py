"""Install the tray app for this user: copy it, add its libraries, start it at
every login and start it now. Windows, macOS and Linux desktops except GNOME
(GNOME uses the extension: ../install.sh).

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
FILES = ("usage_tray.py", "core.py", "system.py", "panel.py")
NAME = "Usage Indicator for Claude Code"
LABEL = "io.github.saiftherehman.claude-usage"     # macOS LaunchAgent label
HOME = Path.home()

if SYSTEM == "Windows":
    DEST = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local")) / "claude-usage-indicator"
    PYTHON = Path(sys.executable).with_name("pythonw.exe")     # no console window
    AUTOSTART = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / f"{NAME}.lnk"
elif SYSTEM == "Darwin":
    DEST = HOME / "Library" / "Application Support" / "claude-usage-indicator"
    PYTHON = Path(sys.executable)
    AUTOSTART = HOME / "Library" / "LaunchAgents" / f"{LABEL}.plist"
else:
    DEST = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share")) / "claude-usage-indicator"
    PYTHON = Path(sys.executable)
    AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "autostart" / "claude-usage-indicator.desktop"
APP = DEST / "usage_tray.py"
# Log and notification state; the same folders as system.state_dir().
if SYSTEM == "Windows":
    STATE = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local")) / "claude-usage"
elif SYSTEM == "Darwin":
    STATE = HOME / "Library" / "Caches" / "claude-usage"
else:
    STATE = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache")) / "claude-usage"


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
Comment=Remaining Claude Code session and weekly limits in the tray
Exec="{PYTHON}" "{APP}"
X-GNOME-Autostart-enabled=true
""", encoding="utf-8")


def stop_running():
    """Stop a running copy, so its files can be replaced (Windows locks loaded
    libraries) or deleted."""
    if SYSTEM == "Darwin":
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    elif SYSTEM == "Windows":
        # Ask it to quit itself first (see watch_stop in usage_tray.py); a killed
        # process leaves a ghost icon in the notification area.
        stop = STATE / "stop"
        if APP.exists():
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
                        f"('*' + {ps_quote(APP)} + '*') }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}"],
                       capture_output=True)
    else:
        subprocess.run(["pkill", "-f", str(APP)], capture_output=True)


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
    if sys.version_info < (3, 9):
        sys.exit(f"Python 3.9 or newer is needed; this is {platform.python_version()}.")
    if SYSTEM == "Windows" and not PYTHON.exists():
        sys.exit(f"pythonw.exe not found next to {sys.executable}. Install Python from python.org.")
    stop_running()
    DEST.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(DEST / "lib", ignore_errors=True)   # a clean copy of the pinned versions
    for name in FILES:
        shutil.copy2(HERE / name, DEST / name)
    print("Installing the libraries (pystray, Pillow) into", DEST / "lib")
    # --no-cache-dir: leave no downloaded packages behind in pip's cache
    run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-cache-dir",
         "--only-binary", ":all:", "--upgrade", "--target", str(DEST / "lib"), "-r", str(HERE / "requirements.txt")])
    add_autostart()
    start()
    print(f"Installed in {DEST}. It starts at every login; the star should appear in the tray now.")
    if SYSTEM == "Windows":
        print("If you don't see it, click the ^ arrow next to the clock and drag the star out.")


def remove():
    stop_running()
    if AUTOSTART.exists():
        AUTOSTART.unlink()
    shutil.rmtree(DEST, ignore_errors=True)
    shutil.rmtree(STATE, ignore_errors=True)        # tray.log and notified.json
    print("Removed. Your Claude Code login is not touched.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--remove"]:
        remove()
    else:
        install()
