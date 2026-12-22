"""The battery panel: a small window like the GNOME extension's menu, with
real coloured battery bars. Opened from the tray icon; closes on Esc or when
it loses focus. Tab, Shift+Tab and the arrow keys move between the rows and
buttons, Enter or Space opens them. Built with tkinter, which comes with Python."""
import tkinter as tk

from core import MARK_GUIDE, NONE_FOUND

BG, FG, SUB, HEADER, LINE = "#2b2b2b", "#eeeeee", "#aaaaaa", "#e8a084", "#444444"
FOCUS = HEADER                                  # ring around the item the keyboard is on
TONES = {"green": "#6fd36f", "blue": "#5aa9f0", "yellow": "#f2d84a", "orange": "#f08a30",
         "red": "#ff5a5a", "grey": "#9a9a9a",
         "ok": "#8fd18f", "warn": "#f0b85a", "crit": "#ff6b6b", "dim": "#9a9a9a"}
CELLS, CELL_W, CELL_H, GAP = 10, 16, 14, 2     # same cell count and width as the GNOME bars
WIDTH = 360


class Panel:
    def __init__(self, root):
        self.root = root
        self.win = None
        self.guide_open = False     # "Mark colours" stays as the user left it
        self.open_tool = None       # the tool shown open, as the user left it
        font = "Segoe UI" if root.tk.call("tk", "windowingsystem") == "win32" else "TkDefaultFont"
        self.fonts = {"title": (font, 11, "bold"), "big": (font, 12, "bold"),
                      "text": (font, 10), "small": (font, 9)}

    def close(self, _event=None):
        if self.win is not None:
            self.win.destroy()
            self.win = None

    def show(self, view, x, y):
        """view: dict from Tray.view(). x, y: where the click was."""
        self.close()
        w = self.win = tk.Toplevel(self.root, bg=BG, highlightthickness=1, highlightbackground=LINE)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        self.fill(w, view)
        w.update_idletasks()
        # Open next to the tray icon, kept fully on screen. Which edge sits
        # next to the icon is decided once here, so the panel keeps hugging the
        # taskbar when it grows or shrinks (see _place).
        sx, sy = w.winfo_screenwidth(), w.winfo_screenheight()
        self._px = min(max(8, x - WIDTH // 2), sx - WIDTH - 8)
        self._above = y > sy // 2          # taskbar at the bottom: the panel opens upwards
        self._edge = y - 12 if self._above else y + 12
        self._place(w.winfo_reqheight())
        w.bind("<Escape>", self.close)
        w.bind("<Down>", lambda e: (e.widget.tk_focusNext() or e.widget).focus_set())
        w.bind("<Up>", lambda e: (e.widget.tk_focusPrev() or e.widget).focus_set())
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
        self._keyed = {}
        f = self.fonts
        tk.Label(w, text="AI limits", font=f["title"], fg=HEADER, bg=BG, anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        if view["none"]:
            for text in NONE_FOUND:
                self.text(w, text, SUB)
        ids = [t["id"] for t in view["tools"]]
        if self.open_tool not in ids:
            self.open_tool = ids[0] if ids else None
        for tool in view["tools"]:
            self.tool(w, tool, tool["id"] == self.open_tool)
        self.guide(w, view["tones"])
        tk.Frame(w, bg=LINE, height=1).pack(fill="x", padx=8, pady=(4, 4))
        for label, action in view["actions"]:
            self.button(w, label, action)
        tk.Frame(w, bg=BG, height=6).pack()

    def text(self, w, text, color, pady=(4, 0)):
        tk.Label(w, text=text, font=self.fonts["small"], fg=color, bg=BG, anchor="w",
                 justify="left", wraplength=WIDTH - 28).pack(fill="x", padx=14, pady=pady)

    def tool(self, w, t, is_open):
        """One tool: a row with its mark, name and summary; the open one also
        shows its limits. Clicking a row opens it."""
        f = self.fonts
        tk.Frame(w, bg=LINE, height=1).pack(fill="x", padx=8, pady=(8, 0))
        head = tk.Frame(w, bg=BG, cursor="hand2")
        head.pack(fill="x", padx=14, pady=(6, 0))
        parts = [tk.Label(head, text="\u2731", font=f["big"], fg=TONES[t["tone"]], bg=BG),
                 tk.Label(head, text=f"  {t['name']}", font=f["title"], fg=HEADER, bg=BG),
                 tk.Label(head, text=("\u25be  " if is_open else "\u25b8  ") + t["summary"], font=f["text"],
                          fg=TONES[t["tone"]], bg=BG)]
        parts[0].pack(side="left")
        parts[1].pack(side="left")
        parts[2].pack(side="right")
        for widget in (head, *parts):
            widget.bind("<Button-1>", lambda e, tool_id=t["id"]: self._open(tool_id))
        self._focusable(head, ("tool", t["id"]), lambda: self._open(t["id"]))
        if not is_open:
            return
        if t["account"]:
            self.text(w, t["account"], SUB)
        if t["headline"]:
            self.text(w, f"{t['headline']}. {t['todo']}", TONES["warn"], pady=(6, 0))
        group = None
        for g, title, info in t["limits"]:
            if g and g != group:
                tk.Label(w, text=g, font=(f["small"][0], f["small"][1], "bold"), fg=FG, bg=BG,
                         anchor="w").pack(fill="x", padx=14, pady=(8, 0))
            group = g
            self.limit(w, title, info)
        for line in t["extras"]:
            self.text(w, line, SUB, pady=(8, 0))
        if t["note"]:
            self.text(w, t["note"], TONES["warn"], pady=(8, 0))
        self.text(w, t["status"], SUB, pady=(8, 0))
        for label, action in t["actions"]:
            self.button(w, label, action)

    def _open(self, tool_id):
        self.open_tool = tool_id
        if self.win is not None:
            self._redraw(self._view)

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
        """What each mark colour means, collapsed by default; the ones showing now in bold."""
        f = self.fonts
        head = tk.Label(w, text=("\u25be" if self.guide_open else "\u25b8") + "  Mark colours", font=f["small"],
                        fg=SUB, bg=BG, anchor="w", padx=14, pady=4, cursor="hand2")
        head.pack(fill="x", pady=(8, 0))
        head.bind("<Button-1>", lambda e: self._toggle_guide())
        self._focusable(head, ("guide",), self._toggle_guide)
        if not self.guide_open:
            return
        for tone, text in MARK_GUIDE:
            row = tk.Frame(w, bg=BG)
            row.pack(fill="x", padx=24)
            tk.Label(row, text="\u2731", font=f["text"], fg=TONES[tone], bg=BG).pack(side="left")
            weight = "bold" if tone in now else "normal"
            tk.Label(row, text=text, font=(f["small"][0], f["small"][1], weight),
                     fg=FG if tone in now else SUB, bg=BG).pack(side="left", padx=(6, 0))

    def _toggle_guide(self):
        self.guide_open = not self.guide_open
        if self.win is not None:
            self._redraw(self._view)

    def _place(self, h):
        """Size the panel to h and keep its icon-side edge where it opened."""
        top = self._edge - h if self._above else self._edge
        self.win.geometry(f"{WIDTH}x{h}+{self._px}+{max(8, top)}")

    def _redraw(self, view):
        key = getattr(self.win.focus_get(), "focus_key", None)
        for child in self.win.winfo_children():
            child.destroy()
        self.fill(self.win, view)
        if key in self._keyed:          # keep the keyboard on the same item
            self._keyed[key].focus_set()
        self.win.update_idletasks()
        self._place(self.win.winfo_reqheight())

    def button(self, w, label, action):
        b = tk.Label(w, text=label, font=self.fonts["text"], fg=FG, bg=BG, anchor="w", padx=14, pady=4, cursor="hand2")
        b.pack(fill="x")
        b.bind("<Enter>", lambda e: b.configure(bg="#3a3a3a"))
        b.bind("<Leave>", lambda e: b.configure(bg=BG))
        b.bind("<Button-1>", lambda e: (self.close(), action()))
        self._focusable(b, ("button", label), lambda: (self.close(), action()))

    def _focusable(self, widget, key, action):
        """Let the keyboard reach widget: Tab and the arrows stop on it, Enter
        or Space runs action. key finds it again after a redraw."""
        widget.configure(takefocus=1, highlightthickness=1, highlightbackground=BG, highlightcolor=FOCUS)
        for k in ("<Return>", "<KP_Enter>", "<space>"):
            widget.bind(k, lambda e: action())
        widget.focus_key = key
        self._keyed[key] = widget
