"""The parts that differ per OS: finding each tool and reading its login,
network and helper-process calls for providers.py, opening a terminal,
notifications, and where small state files go."""
import json
import os
import platform
import queue
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

SYSTEM = platform.system()          # "Linux", "Darwin" or "Windows"
HOME = Path.home()
GNOME_UUID = "ai-usage@saiftherehman.github.io"
HTTP_TIMEOUT = 20
PROCESS_TIMEOUT = 20                # longest wait for `codex app-server` or `agy --version`
# Windows: start helper commands without flashing a console window.
NO_WINDOW = {"creationflags": 0x08000000} if SYSTEM == "Windows" else {}

# Claude Code's own installer puts it here, and on Windows does not add the
# folder to PATH, so PATH alone is not enough to find it.
DEFAULT_PATHS = {"claude": HOME / ".local" / "bin" / ("claude.exe" if SYSTEM == "Windows" else "claude")}
KEYCHAIN_SERVICE = "Claude Code-credentials"         # macOS keeps Claude's login in the Keychain


def command_path(provider):
    """Full path of the tool's command, or None if it is not installed."""
    for name in provider.commands:
        found = shutil.which(name)
        if found:
            return found
        default = DEFAULT_PATHS.get(name)
        if default and default.is_file():
            return str(default)
    return None


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return None


def read_login(provider):
    """The tool's login files as text, by the names providers.py gives them,
    plus the places some tools use instead of a file on some systems."""
    text = {name: read_text(path) for name, path in provider.files(HOME, os.environ).items()}
    if provider.id == "claude" and SYSTEM == "Darwin":
        text["creds"] = keychain(KEYCHAIN_SERVICE)
    elif provider.id == "antigravity" and SYSTEM == "Windows" and not text["token"]:
        text["token"] = next(filter(None, map(windows_credential, provider.credential_targets)), None)
    elif provider.id == "cursor" and not text["auth"]:
        text["ide"] = cursor_editor_token()
    return text


def keychain(service):
    try:
        out = subprocess.run(["security", "find-generic-password", "-s", service, "-w"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def windows_credential(target):
    """The secret of a generic Windows credential as text, or None."""
    import ctypes
    from ctypes import wintypes

    class Credential(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    advapi = ctypes.WinDLL("advapi32")
    found = ctypes.POINTER(Credential)()
    if not advapi.CredReadW(target, 1, 0, ctypes.byref(found)):     # 1 = CRED_TYPE_GENERIC
        return None
    try:
        blob = ctypes.string_at(found.contents.CredentialBlob, found.contents.CredentialBlobSize)
    finally:
        advapi.CredFree(found)
    for encoding in ("utf-8", "utf-16-le"):
        try:
            return blob.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def cursor_editor_token():
    """The Cursor editor's access token from its settings database, opened read-only."""
    if SYSTEM == "Windows":
        base = Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming"))
    elif SYSTEM == "Darwin":
        base = HOME / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))
    db = base / "Cursor" / "User" / "globalStorage" / "state.vscdb"
    if not db.is_file():
        return None
    try:
        con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, timeout=5)
        try:
            row = con.execute("SELECT value FROM ItemTable WHERE key = ?", ("cursorAuth/accessToken",)).fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return row[0] if row and isinstance(row[0], str) and row[0] else None


class Io:
    """What providers.py may use: HTTP requests, one JSON-RPC call to a tool's
    own helper process (Codex), a tool's version, and the environment."""
    env = os.environ

    def __init__(self):
        self._versions = {}

    def request(self, method, url, headers, body=None):
        if not url.startswith("https://"):      # urllib would also open file:// and other schemes
            raise ValueError(f"not an https address: {url}")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, None

    def rpc(self, command, args, method):
        """Start `command args`, say hello, ask one question, stop it. None
        when the tool is missing, does not answer in time or answers with an error."""
        path = shutil.which(command)
        if not path:
            return None
        try:
            # Its own process group, so stopping it also stops anything it started.
            proc = subprocess.Popen([path, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
                                    start_new_session=SYSTEM != "Windows", **NO_WINDOW)
        except OSError:
            return None
        lines = queue.Queue()

        def read_lines():
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)
        threading.Thread(target=read_lines, daemon=True).start()
        deadline = time.monotonic() + PROCESS_TIMEOUT

        def reply(msg_id):
            while (left := deadline - time.monotonic()) > 0:
                try:
                    line = lines.get(timeout=left)
                except queue.Empty:
                    return None
                if line is None:
                    return None
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if isinstance(msg, dict) and msg.get("id") == msg_id:
                    return msg
            return None

        def send(msg):
            proc.stdin.write(json.dumps(msg) + "\n")
            proc.stdin.flush()

        try:
            send({"method": "initialize", "id": 1,
                  "params": {"clientInfo": {"name": "ai_usage_indicator", "title": "AI Usage Indicator", "version": "1"}}})
            if "result" not in (reply(1) or {}):
                return None
            send({"method": "initialized"})
            send({"method": method, "id": 2})
            result = (reply(2) or {}).get("result")
            return result if isinstance(result, dict) else None
        except OSError:
            return None
        finally:
            if SYSTEM == "Windows":
                proc.kill()
            else:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.wait()
            proc.stdin.close()
            proc.stdout.close()

    def version(self, command):
        """A tool's version, read once per run."""
        path = shutil.which(command)
        if not path:
            return None
        if path not in self._versions:
            try:
                out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=PROCESS_TIMEOUT,
                                     **NO_WINDOW).stdout
            except (OSError, subprocess.TimeoutExpired):
                out = ""
            found = re.search(r"\d+\.\d+\.\d+", out)
            self._versions[path] = found.group(0) if found else None
        return self._versions[path]


def state_dir():
    """Folder for the log and the "already notified" file."""
    if SYSTEM == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA", HOME / "AppData" / "Local"))
    elif SYSTEM == "Darwin":
        base = HOME / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache"))
    return base / "ai-usage"


_instance_lock = None


def first_instance():
    """False when another copy is already running (Windows), so a second
    double-click does not add a second icon."""
    global _instance_lock
    if SYSTEM != "Windows":
        return True
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _instance_lock = kernel32.CreateMutexW(None, False, "Local\\AIUsageIndicator")
    return ctypes.get_last_error() != 183      # ERROR_ALREADY_EXISTS


def gnome_extension_on():
    """True when the GNOME Shell version of this indicator is turned on, so
    the tray app stays out of the way instead of showing a second icon."""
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


def open_terminal(argv, title):
    """Run a tool's command (fixed arguments from providers.py) in a new terminal."""
    if SYSTEM == "Windows":
        # `start` reads its first argument as the window title only when it is
        # in double quotes; unquoted, it tries to run a program of that name.
        subprocess.Popen(f'cmd /c start "{title}" cmd /k {subprocess.list2cmdline(argv)}')
        return True
    command = shlex.join(argv)
    if SYSTEM == "Darwin":
        subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script "{applescript_text(command)}"',
                          "-e", 'tell application "Terminal" to activate'])
        return True
    for terminal in LINUX_TERMINALS:
        if shutil.which(terminal[0]):
            subprocess.Popen(terminal + ["bash", "-c", f"{command}; echo; read -rp 'Press Enter to close.' _"])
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
