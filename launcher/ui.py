"""The launcher's look: one dark theme, shared by every window."""

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

BG = "#14161b"        # window
PANEL = "#1c1f26"     # lists, fields
RAISED = "#262a33"    # buttons
HOVER = "#30353f"
LINE = "#2c313b"
TEXT = "#e9eaee"
MUTED = "#8d93a0"
ACCENT = "#ff5ea8"    # Vice City pink
ACCENT_HOVER = "#ff7dba"
ON_ACCENT = "#1a0d14"
GOOD = "#5fd08a"
BAD = "#ff7a6b"
WARN = "#f2b45a"

FAMILY = "TkDefaultFont"


def pick_family(root):
    available = set(tkfont.families(root))
    for name in ("Adwaita Sans", "Inter", "Segoe UI Variable Text", "Segoe UI", "Cantarell", "Noto Sans", "DejaVu Sans"):
        if name in available:
            return name
    return "TkDefaultFont"


def font(size=11, weight="normal"):
    return (FAMILY, size, weight)


def apply(root):
    global FAMILY
    FAMILY = pick_family(root)
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        f = tkfont.nametofont(name)
        f.configure(family=FAMILY, size=11)
    root.configure(bg=BG)
    root.option_add("*Toplevel.background", BG)
    root.option_add("*Menu.background", PANEL)
    root.option_add("*Menu.foreground", TEXT)
    root.option_add("*Menu.activeBackground", HOVER)
    root.option_add("*Menu.activeForeground", TEXT)
    root.option_add("*Menu.selectColor", ACCENT)
    root.option_add("*Menu.borderWidth", 0)
    root.option_add("*Menu.relief", "flat")
    root.option_add("*Menu.font", font(11))
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", HOVER)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, bordercolor=LINE,
                lightcolor=BG, darkcolor=BG, troughcolor=BG, focuscolor=BG, font=font(11))
    s.configure("TFrame", background=BG)
    s.configure("Panel.TFrame", background=PANEL)
    s.configure("TLabel", background=BG, foreground=TEXT)
    s.configure("Panel.TLabel", background=PANEL)
    s.configure("Title.TLabel", font=font(20, "bold"))
    s.configure("Heading.TLabel", font=font(13, "bold"))
    s.configure("Muted.TLabel", foreground=MUTED)
    s.configure("Small.TLabel", foreground=MUTED, font=font(10))
    s.configure("Warn.TLabel", foreground=WARN, font=font(10))
    s.configure("Bad.TLabel", foreground=BAD, font=font(10))

    s.configure("TButton", background=RAISED, foreground=TEXT, borderwidth=0, padding=(14, 8),
                relief="flat", focusthickness=0)
    s.map("TButton", background=[("disabled", PANEL), ("pressed", HOVER), ("active", HOVER)],
          foreground=[("disabled", MUTED)])
    s.configure("Accent.TButton", background=ACCENT, foreground=ON_ACCENT, font=font(12, "bold"), padding=(26, 10))
    s.map("Accent.TButton", background=[("disabled", RAISED), ("pressed", ACCENT_HOVER), ("active", ACCENT_HOVER)],
          foreground=[("disabled", MUTED)])
    # The PLAY button: Accent's look, its own style so its pulse (fx.Pulse) leaves other buttons alone.
    s.configure("Play.TButton", background=ACCENT, foreground=ON_ACCENT, font=font(13, "bold"), padding=(30, 12))
    s.map("Play.TButton", background=[("disabled", RAISED), ("pressed", ACCENT_HOVER), ("active", "#ffb3d9")],
          foreground=[("disabled", MUTED)])
    s.configure("Link.TButton", background=BG, foreground=ACCENT, padding=(2, 2), font=font(10))
    s.map("Link.TButton", background=[("active", BG)], foreground=[("active", ACCENT_HOVER)])
    s.configure("Seg.TButton", background=PANEL, foreground=MUTED, padding=(16, 6))
    s.map("Seg.TButton", background=[("active", HOVER)])
    s.configure("SegOn.TButton", background=ACCENT, foreground=ON_ACCENT, padding=(16, 6), font=font(11, "bold"))
    s.map("SegOn.TButton", background=[("active", ACCENT_HOVER)])

    s.configure("TEntry", fieldbackground=PANEL, foreground=TEXT, insertcolor=TEXT, borderwidth=1,
                bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=(8, 6))
    s.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
    s.configure("TCombobox", fieldbackground=PANEL, background=RAISED, foreground=TEXT, arrowcolor=TEXT,
                bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=(8, 5))
    s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)],
          selectbackground=[("readonly", PANEL)], selectforeground=[("readonly", TEXT)])
    for kind in ("TCheckbutton", "TRadiobutton"):
        s.configure(kind, background=BG, foreground=TEXT, indicatorbackground=PANEL,
                    indicatorforeground=ACCENT, padding=(2, 3))
        s.map(kind, background=[("active", BG)], indicatorbackground=[("selected", PANEL)])
    s.configure("Panel.TCheckbutton", background=PANEL)
    s.map("Panel.TCheckbutton", background=[("active", PANEL)])

    s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=36,
                borderwidth=0, relief="flat", font=font(11))
    s.map("Treeview", background=[("selected", HOVER)], foreground=[("selected", TEXT)])
    s.configure("Treeview.Heading", background=PANEL, foreground=MUTED, borderwidth=0, relief="flat",
                font=font(10), padding=(6, 6))
    s.map("Treeview.Heading", background=[("active", PANEL)])
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.configure("Vertical.TScrollbar", background=RAISED, troughcolor=PANEL, borderwidth=0, arrowsize=0,
                gripcount=0, relief="flat")
    s.map("Vertical.TScrollbar", background=[("active", HOVER)])


def dialog(parent, title, width=None):
    """A themed, modal Toplevel with its padded body frame."""
    win = tk.Toplevel(parent, bg=BG)
    win.title(title)
    win.transient(parent)
    if width:
        win.geometry(f"{width}x1")
    body = ttk.Frame(win, padding=20)
    body.pack(fill="both", expand=True)
    win.after(10, lambda: (win.geometry(""), win.grab_set()))
    return win, body


def scrolled_tree(parent, **kw):
    box = ttk.Frame(parent, style="Panel.TFrame", padding=(6, 6, 0, 6))
    tree = ttk.Treeview(box, **kw)
    tree.pack(side="left", fill="both", expand=True)
    sb = ttk.Scrollbar(box, orient="vertical", command=tree.yview)
    sb.pack(side="right", fill="y")
    tree.configure(yscrollcommand=sb.set)
    tree.tag_configure("muted", foreground=MUTED)
    tree.tag_configure("good", foreground=GOOD)
    return box, tree


def _box_image(root, on, size=18):
    """A rounded checkbox, drawn pixel by pixel (no image files needed)."""
    img = tk.PhotoImage(master=root, width=size + 4, height=size)
    r = 4
    fill = ACCENT if on else PANEL
    edge = ACCENT if on else "#4a505c"

    def inside(x, y, inset):
        lo, hi = inset, size - 1 - inset
        if not (lo <= x <= hi and lo <= y <= hi):
            return False
        cx = min(max(x, lo + r), hi - r)
        cy = min(max(y, lo + r), hi - r)
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r
    for y in range(size):
        for x in range(size):
            if inside(x, y, 1):
                img.put(fill if inside(x, y, 2) else edge, (x, y))
    if on:  # Check mark.
        pts = [(5, 9), (6, 10), (7, 11), (8, 12), (9, 11), (10, 10), (11, 9), (12, 8), (13, 7)]
        for x, y in pts:
            for dx, dy in ((0, 0), (0, -1), (1, 0)):
                img.put(ON_ACCENT, (x + dx, y + dy))
    return img


def check_images(root):
    return _box_image(root, False), _box_image(root, True)
