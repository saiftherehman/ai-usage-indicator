"""The parts that differ per OS: reading Claude Code's login, opening a
terminal, notifications, and where small state files go."""
import json
import os
import platform
import shlex
import shutil
import subprocess
from pathlib import Path

SYSTEM = platform.system()          # "Linux", "Darwin" or "Windows"
HOME = Path.home()
CREDS_FILE = HOME / ".claude" / ".credentials.json"   # Linux and Windows
ACCOUNT_FILE = HOME / ".claude.json"
KEYCHAIN_SERVICE = "Claude Code-credentials"         # macOS keeps the login in the Keychain
GNOME_UUID = "claude-usage@saiftherehman.github.io"

# Claude Code's own installer puts it here, and on Windows does not add the
# folder to PATH, so PATH alone is not enough to find it.
CLAUDE_DEFAULT = HOME / ".local" / "bin" / ("claude.exe" if SYSTEM == "Windows" else "claude")
SIGNIN_ARGS = ["auth", "login"]
RECONNECT_ARGS = []


def read_login():
    """The login Claude Code saved, as JSON text, or None if there is none."""
    if SYSTEM == "Darwin":
        try:
            out = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                                 capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if out.returncode != 0:
            return None
        return out.stdout.strip() or None
    try:
        return CREDS_FILE.read_text(encoding="utf-8")
    except OSError:
        return None


def read_email():
    try:
        return json.loads(ACCOUNT_FILE.read_text(encoding="utf-8")).get("oauthAccount", {}).get("emailAddress")
    except (OSError, ValueError, AttributeError):
        return None


def claude_path():
    """Full path of the claude command, or None if it is not installed."""
    found = shutil.which("claude")
    if found:
        return found
    return str(CLAUDE_DEFAULT) if CLAUDE_DEFAULT.is_file() else None


def state_dir():
    """Folder for the "already notified" file."""
    if SYSTEM == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local"))
    elif SYSTEM == "Darwin":
        base = HOME / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache"))
    return base / "claude-usage"


def gnome_extension_on():
    """True when the GNOME Shell version of this indicator is turned on, so
    the tray app stays out of the way instead of showing a second star."""
    if SYSTEM != "Linux" or "GNOME" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        return False
    try:
        out = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return GNOME_UUID in out.stdout


LINUX_TERMINALS = (
    ["x-terminal-emulator", "-e"], ["konsole", "-e"], ["xfce4-terminal", "-x"],
    ["gnome-terminal", "--"], ["ptyxis", "--"], ["mate-terminal", "-x"],
    ["kitty"], ["alacritty", "-e"], ["xterm", "-e"],
)


def open_terminal(args):
    """Run claude with one of the fixed argument lists above in a new terminal."""
    claude = claude_path()
    if not claude:
        return False
    if SYSTEM == "Windows":
        subprocess.Popen(["cmd", "/c", "start", "Claude", "cmd", "/k", claude, *args])
        return True
    command = shlex.join([claude, *args])
    if SYSTEM == "Darwin":
        subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script "{applescript_text(command)}"',
                          "-e", 'tell application "Terminal" to activate'])
        return True
    for argv in LINUX_TERMINALS:
        if shutil.which(argv[0]):
            subprocess.Popen(argv + ["bash", "-c", f"{command}; echo; read -rp 'Press Enter to close.' _"])
            return True
    return False


def applescript_text(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def notify(icon, title, body):
    """Desktop notification. pystray's own works on Windows; macOS and Linux
    use the system's notification command."""
    try:
        if SYSTEM == "Darwin":
            subprocess.Popen(["osascript", "-e",
                              f'display notification "{applescript_text(body)}" with title "{applescript_text(title)}"'])
        elif SYSTEM == "Linux" and shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "--app-name=Usage Indicator", title, body])
        else:
            icon.notify(body, title)
    except OSError:
        pass
