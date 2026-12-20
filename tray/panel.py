"""The battery panel: a small window like the GNOME extension's menu, with
real coloured battery bars. Opened from the tray icon; closes on Esc or when
it loses focus. Built with tkinter, which comes with Python."""
import tkinter as tk

from core import STAR_GUIDE

BG, FG, SUB, HEADER, LINE = "#2b2b2b", "#eeeeee", "#aaaaaa", "#e8a084", "#444444"
TONES = {"green": "#6fd36f", "blue": "#5aa9f0", "yellow": "#f2d84a", "orange": "#f08a30",
         "red": "#ff5a5a", "grey": "#9a9a9a",
         "ok": "#8fd18f", "warn": "#f0b85a", "crit": "#ff6b6b", "dim": "#9a9a9a"}
CELLS, CELL_W, CELL_H, GAP = 10, 16, 14, 2     # same cell count and width as the GNOME bars
WIDTH = 360


class Panel:
    def __init__(self, root):
        self.root = root
        self.win = None
        self.guide_open = False     # "Star colours" stays as the user left it
        font = "Segoe UI" if root.tk.call("tk", "windowingsystem") == "win32" else "TkDefaultFont"
        self.fonts = {"title": (font, 11, "bold"), "big": (font, 12, "bold"),
                      "text": (font, 10), "small": (font, 9)}

    def close(self, _event=None):
        if self.win is not None:
            self.win.destroy()
            self.win = None

    def show(self, view, x, y):
        """view: dict from Tray.panel_view(). x, y: where the click was."""
        self.close()
        w = self.win = tk.Toplevel(self.root, bg=BG, highlightthickness=1, highlightbackground=LINE)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        self.fill(w, view)
        w.update_idletasks()
        # Open next to the tray icon, kept fully on screen.
        h = w.winfo_reqheight()
        sx, sy = w.winfo_screenwidth(), w.winfo_screenheight()
        px = min(max(8, x - WIDTH // 2), sx - WIDTH - 8)
        py = y - h - 12 if y > sy // 2 else y + 12
        w.geometry(f"{WIDTH}x{h}+{px}+{max(8, py)}")
        w.bind("<Escape>", self.close)
        w.bind("<FocusOut>", lambda e: self.root.after(150, self._close_if_unfocused))
        w.focus_force()

    def _close_if_unfocused(self):
        if self.win is not None and self.win.focus_displayof() is None:
            self.close()

    def refresh(self, view):
        """Redraw in place after a check, if the panel is open."""
        if self.win is not None:
            self._redraw(view)

    # ------------------------------------------------------------ drawing

    def fill(self, w, view):
        self._view = view
        f = self.fonts
        top = tk.Frame(w, bg=BG)
        top.pack(fill="x", padx=14, pady=(12, 2))
        tk.Label(top, text="✱  Claude limits", font=f["title"], fg=HEADER, bg=BG).pack(side="left")
        tk.Label(top, text=view["headline"], font=f["small"], fg=SUB, bg=BG).pack(side="right")
        if view["account"]:
            tk.Label(w, text=view["account"], font=f["small"], fg=SUB, bg=BG, anchor="w").pack(fill="x", padx=14)
        if view["todo"]:
            tk.Label(w, text=view["todo"], font=f["small"], fg=TONES["warn"], bg=BG, anchor="w",
                     justify="left", wraplength=WIDTH - 28).pack(fill="x", padx=14, pady=(6, 0))
        for title, info in view["limits"]:
            self.limit(w, title, info)
        if view["signin_note"]:
            tk.Label(w, text=view["signin_note"], font=f["small"], fg=TONES["warn"], bg=BG, anchor="w",
                     justify="left", wraplength=WIDTH - 28).pack(fill="x", padx=14, pady=(8, 0))
        self.guide(w, view["star_tone"])
        tk.Frame(w, bg=LINE, height=1).pack(fill="x", padx=8, pady=(4, 4))
        for label, action in view["actions"]:
            self.button(w, label, action)
        tk.Frame(w, bg=BG, height=6).pack()

    def limit(self, w, title, info):
        f = self.fonts
        box = tk.Frame(w, bg=BG)
        box.pack(fill="x", padx=14, pady=(10, 0))
        row = tk.Frame(box, bg=BG)
        row.pack(fill="x")
        tk.Label(row, text=title, font=f["text"], fg=FG, bg=BG, width=8, anchor="w").pack(side="left")
        if info is None:
            tk.Label(row, text="No data", font=f["text"], fg=SUB, bg=BG).pack(side="right")
            return
        color = TONES[info["tone"]]
        c = tk.Canvas(row, width=CELLS * (CELL_W + GAP) + 6, height=CELL_H + 4, bg=BG, highlightthickness=0)
        c.pack(side="left")
        for i in range(CELLS):
            x0 = 1 + i * (CELL_W + GAP)
            c.create_rectangle(x0, 2, x0 + CELL_W, 2 + CELL_H, outline=color)
            part = min(1, max(0, (info["left"] - i * 10) / 10))
            if part:
                c.create_rectangle(x0 + 1, 3, x0 + 1 + round((CELL_W - 1) * part), 2 + CELL_H, fill=color, width=0)
        nub = 1 + CELLS * (CELL_W + GAP)
        c.create_rectangle(nub, 6, nub + 3, CELL_H - 2, fill=color, width=0)
        tk.Label(row, text=f"{info['left']}% left", font=f["big"], fg=color, bg=BG).pack(side="right")
        sub = tk.Frame(box, bg=BG)
        sub.pack(fill="x")
        tk.Label(sub, text=info["when"], font=f["small"], fg=SUB, bg=BG).pack(side="left")
        tk.Label(sub, text=info["verdict"], font=f["small"], fg=TONES[info["verdict_tone"]], bg=BG).pack(side="right")

    def guide(self, w, now):
        """What each star colour means, collapsed by default; the current one in bold."""
        f = self.fonts
        head = tk.Label(w, text=("\u25be" if self.guide_open else "\u25b8") + "  Star colours", font=f["small"],
                        fg=SUB, bg=BG, anchor="w", padx=14, pady=4, cursor="hand2")
        head.pack(fill="x", pady=(8, 0))
        head.bind("<Button-1>", lambda e: self._toggle_guide())
        if not self.guide_open:
            return
        for tone, text in STAR_GUIDE:
            row = tk.Frame(w, bg=BG)
            row.pack(fill="x", padx=24)
            tk.Label(row, text="\u2731", font=f["text"], fg=TONES[tone], bg=BG).pack(side="left")
            weight = "bold" if tone == now else "normal"
            tk.Label(row, text=text, font=(f["small"][0], f["small"][1], weight),
                     fg=FG if tone == now else SUB, bg=BG).pack(side="left", padx=(6, 0))

    def _toggle_guide(self):
        self.guide_open = not self.guide_open
        if self.win is not None:
            self._redraw(self._view)

    def _redraw(self, view):
        x, y, h = self.win.winfo_x(), self.win.winfo_y(), self.win.winfo_height()
        for child in self.win.winfo_children():
            child.destroy()
        self.fill(self.win, view)
        self.win.update_idletasks()
        new_h = self.win.winfo_reqheight()
        # grow upwards when the panel sits above the tray, so it stays next to the icon
        ny = y + h - new_h if y > self.win.winfo_screenheight() // 2 else y
        self.win.geometry(f"{WIDTH}x{new_h}+{x}+{max(8, ny)}")

    def button(self, w, label, action):
        b = tk.Label(w, text=label, font=self.fonts["text"], fg=FG, bg=BG, anchor="w", padx=14, pady=4, cursor="hand2")
        b.pack(fill="x")
        b.bind("<Enter>", lambda e: b.configure(bg="#3a3a3a"))
        b.bind("<Leave>", lambda e: b.configure(bg=BG))
        b.bind("<Button-1>", lambda e: (self.close(), action()))
