"""The setup window of the Windows app: install or update, with a start-at-login
choice, a progress bar and a finish page; or remove. The steps themselves are
in winsetup.py and run on a worker thread so the window stays responsive."""
import ctypes
import queue
import threading
import tkinter as tk
from tkinter import ttk

from PIL import ImageTk

import winsetup
from usage_tray import draw_marks

WIDTH, HEIGHT, PAD = 480, 330, 24


class SetupWindow:
    def __init__(self, mode):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)     # sharp text on scaled screens
        except (AttributeError, OSError):
            pass
        self.root = tk.Tk()
        self.root.title(f"{winsetup.NAME} Setup")
        self.root.resizable(False, False)
        self.icon = ImageTk.PhotoImage(draw_marks(["blue"]).resize((32, 32)))
        self.root.iconphoto(True, self.icon)
        x = (self.root.winfo_screenwidth() - WIDTH) // 2
        y = (self.root.winfo_screenheight() - HEIGHT) // 3
        self.root.geometry(f"{WIDTH}x{HEIGHT}+{x}+{y}")
        style = ttk.Style()
        style.configure("Title.TLabel", font=("Segoe UI", 14, "bold"))
        style.configure("Text.TLabel", font=("Segoe UI", 10))
        style.configure("Small.TLabel", font=("Segoe UI", 9), foreground="#555555")
        self.page = None
        self.events = queue.Queue()
        (self.remove_page if mode == "uninstall" else self.start_page)()
        # Open in front of other windows, then behave like a normal window.
        self.root.attributes("-topmost", True)
        self.root.after(300, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    def new_page(self, title):
        if self.page is not None:
            self.page.destroy()
        self.page = ttk.Frame(self.root, padding=PAD)
        self.page.pack(fill="both", expand=True)
        ttk.Label(self.page, text=title, style="Title.TLabel").pack(anchor="w")
        self.buttons = ttk.Frame(self.page)
        self.buttons.pack(side="bottom", fill="x")
        return self.page

    def text(self, text, style="Text.TLabel", pady=(12, 0)):
        label = ttk.Label(self.page, text=text, style=style, wraplength=WIDTH - 2 * PAD, justify="left")
        label.pack(anchor="w", pady=pady)
        return label

    def button(self, text, command, default=False):
        b = ttk.Button(self.buttons, text=text, command=command, default="active" if default else "normal")
        b.pack(side="right", padx=(8, 0))
        if default:
            b.focus_set()
            self.root.bind("<Return>", lambda e: command())
        return b

    # ------------------------------------------------------------ pages

    def start_page(self):
        update = winsetup.is_installed()
        self.new_page(f"{'Update' if update else 'Install'} {winsetup.NAME}")
        self.text("Shows how much of your Claude Code, Codex, Antigravity, Gemini CLI and Cursor "
                  "limits is left, as an icon next to the clock.")
        self.text("It installs for you only, in your user folder (about 20 MB). "
                  "No administrator rights are needed.", "Small.TLabel")
        if update:
            self.text("It is already installed; this replaces it with this version.", "Small.TLabel")
        self.at_login = tk.BooleanVar(value=winsetup.starts_at_login() if update else True)
        ttk.Checkbutton(self.page, text="Start it when I sign in to Windows",
                        variable=self.at_login).pack(anchor="w", pady=(16, 0))
        self.button("Update" if update else "Install", self.install, default=True)
        self.button("Cancel", self.root.destroy)
        if update:
            ttk.Button(self.buttons, text="Remove...", command=self.remove_page).pack(side="left")

    def remove_page(self):
        self.new_page(f"Remove {winsetup.NAME}")
        self.text("This closes the app and deletes it, its shortcuts, its log and its settings.")
        self.text("The AI tools themselves and their logins are not touched.", "Small.TLabel")
        self.button("Remove", self.remove, default=True)
        self.button("Cancel", self.root.destroy)

    def progress_page(self, title, steps, done):
        self.new_page(title)
        self.status = self.text("Starting...")
        bar = ttk.Progressbar(self.page, maximum=len(steps), length=WIDTH - 2 * PAD)
        bar.pack(anchor="w", pady=(12, 0))
        self.root.protocol("WM_DELETE_WINDOW", lambda: None)     # no closing halfway

        def work():
            for i, (label, step) in enumerate(steps):
                self.events.put(("step", i, label))
                try:
                    step()
                except Exception as e:      # shown to the user; the steps are safe to run again
                    self.events.put(("failed", label, e))
                    return
            self.events.put(("done",))

        def poll():
            while not self.events.empty():
                event = self.events.get()
                if event[0] == "step":
                    bar["value"] = event[1]
                    self.status["text"] = f"{event[2]}..."
                elif event[0] == "failed":
                    self.failed_page(*event[1:])
                    return
                else:
                    bar["value"] = len(steps)
                    done()
                    return
            self.root.after(100, poll)

        threading.Thread(target=work, daemon=True).start()
        poll()

    def failed_page(self, step, error):
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
        self.new_page("Something went wrong")
        self.text(f"This step did not work: {step}.")
        self.text(str(error) or type(error).__name__, "Small.TLabel")
        self.text("Every step is safe to repeat, so running this file again "
                  "usually fixes it.", "Small.TLabel")
        self.button("Close", self.root.destroy, default=True)

    # ------------------------------------------------------------ actions

    def install(self):
        self.progress_page(f"Installing {winsetup.NAME}", winsetup.install_steps(self.at_login.get()), self.finished_page)

    def finished_page(self):
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
        self.new_page("Installed")
        self.text("Its icon appears next to the clock. If you don't see it, click the ^ arrow "
                  "there and drag the icon out next to the clock.")
        self.text(f"Open it again any time from the Start menu: {winsetup.NAME}. "
                  "Remove it in Settings > Apps.", "Small.TLabel")
        self.launch_now = tk.BooleanVar(value=True)
        ttk.Checkbutton(self.page, text="Start it now", variable=self.launch_now).pack(anchor="w", pady=(16, 0))

        def finish():
            if self.launch_now.get():
                winsetup.launch()
            self.root.destroy()
        self.button("Finish", finish, default=True)

    def remove(self):
        def removed():
            self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
            self.new_page("Removed")
            self.text(f"{winsetup.NAME} is no longer on this computer.")
            self.button("Close", self.root.destroy, default=True)
        self.progress_page(f"Removing {winsetup.NAME}", winsetup.remove_steps(), removed)

    def run(self):
        self.root.mainloop()


def run(mode):
    SetupWindow(mode).run()
