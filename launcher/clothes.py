"""Clothes & hotkeys: Menyoo DX12's clothes actions on keys you pick (the
menus for them are deep in the game), a few handy ones, and saved outfits to
share with friends. Writes menyooStuff\\keybinds.ini (a block marked as the
launcher's; the player's own lines stay) and menyooStuff\\Outfits\\*.json.
Ctrl+F7 in the game reloads the keys."""

import re
import shutil
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import ui

BEGIN = "; >>> GTA VI Launcher hotkeys (edit in the launcher: Clothes & hotkeys)"
END = "; <<< GTA VI Launcher hotkeys"

# (id, label, Menyoo action, default key, group)
ACTIONS = [
    ("copy_npc_outfit", "Copy the nearest person's outfit", "label:Copy Nearest NPC Outfit", "CTRL+O", "Clothes"),
    ("random_outfit", "Random outfit", "randomize_wardrobe", "CTRL+SHIFT+O", "Clothes"),
    ("become_npc", "Become the nearest person", "become_nearest_npc", "", "Clothes"),
    ("own_character", "Back to your own character", "restore_original_skin", "CTRL+SHIFT+P", "Clothes"),
    ("clean_player", "Clean dirt and blood off you", "clean_player", "", "Clothes"),
    ("heal", "Heal and refill", "heal", "", "Handy"),
    ("fix_car", "Fix and clean the car", "repair_vehicle", "", "Handy"),
    ("flip_car", "Flip the car upright", "flip_vehicle", "", "Handy"),
    ("tp_waypoint", "Teleport to the map waypoint", "tp_waypoint", "", "Handy"),
    ("clear_wanted", "Clear wanted level", "clear_wanted", "", "Handy"),
]
DEFAULTS = {a[0]: a[3] for a in ACTIONS}
SUGGESTED = ["", "CTRL+O", "CTRL+SHIFT+O", "CTRL+SHIFT+P", "CTRL+H", "CTRL+J", "CTRL+K", "CTRL+L",
             "CTRL+U", "CTRL+Y", "NUMPAD1", "NUMPAD2", "NUMPAD3", "NUMPAD4", "NUMPAD5", "F13", "F14"]
# Keys the game, VODKA or Menyoo already use.
RESERVED = {"F5", "F7", "F8", "F9", "F10", "CTRL+F7", "ALT+F4", "ALT+ENTER"}
KEY = re.compile(r"^((CTRL|ALT|SHIFT)\+)*(F([1-9]|1[0-9]|2[0-4])|NUMPAD[0-9]|NUM[0-9]|[A-Z]|[0-9]|INSERT|DELETE|"
                 r"HOME|END|PGUP|PGDN|PAUSE|SCROLL|SPACE|TAB|NUMPAD_(ADD|SUB|MUL|DIV|DEC))$")


def current(state):
    saved = state.get("menyoo_hotkeys") or {}
    return {k: saved.get(k, d) for k, d in DEFAULTS.items()}


def key_problem(key):
    k = key.strip().upper().replace(" ", "")
    if not k:
        return ""
    if not KEY.match(k):
        return f"{key} isn't a key Menyoo knows (examples: CTRL+O, NUMPAD4, F13)."
    if k in RESERVED:
        return f"{k} is already used by the game, VODKA or Menyoo."
    if k in {"W", "A", "S", "D", "E", "F", "Q", "R", "C", "G", "SPACE", "TAB"}:
        return f"{k} alone is a game control; add CTRL+ or ALT+ to it."
    return ""


def write_hotkeys(stuff, binds):
    """Puts the launcher's block into stuff\\keybinds.ini, replacing an older
    one and dropping the player's own lines that bind the same keys."""
    path = Path(stuff) / "keybinds.ini"
    text = path.read_text(errors="replace") if path.exists() else "[keybinds]\n"
    text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", "", text, flags=re.S)
    # Lines from the launcher's first version (before the block).
    text = re.sub(r"; [^\n]*\(added by the GTA VI Launcher\)\n[^\n]*\n?", "", text)
    ours = {}
    for aid, label, action, _, _ in ACTIONS:
        k = binds.get(aid, "").strip().upper().replace(" ", "")
        if k and not key_problem(k):
            ours[k] = (label, action)
    kept = []
    for line in text.splitlines():
        lhs = line.split("=", 1)[0].strip().upper() if "=" in line and not line.lstrip().startswith((";", "#")) else ""
        if lhs and lhs in ours:
            kept.append("; " + line + "   (key now used by the GTA VI Launcher)")
        else:
            kept.append(line)
    # Labels as comments above each line, for anyone reading the file.
    block = [BEGIN]
    for k, (label, action) in ours.items():
        block += [f"; {label}", f"{k} = {action}"]
    block.append(END)
    out = "\n".join(kept).rstrip("\n") + "\n\n" + "\n".join(block) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(out)


def outfits_dirs(stuff_dirs):
    return [Path(d) / "Outfits" for d in stuff_dirs if d]


def list_outfits(stuff_dirs):
    seen = {}
    for d in outfits_dirs(stuff_dirs):
        for p in sorted(d.glob("*.json")) if d.is_dir() else []:
            seen.setdefault(p.name, p)
    return sorted(seen.values(), key=lambda p: p.name.lower())


def open_window(app, stuff_dirs, downloads, open_path):
    """stuff_dirs: the menyooStuff folders to keep in step (the library's copy
    and the game's mods copy)."""
    stuff_dirs = [Path(d) for d in stuff_dirs if d]
    win, body = ui.dialog(app.root, "Clothes & hotkeys", width=720)
    ttk.Label(body, text="Clothes & hotkeys", style="Title.TLabel").pack(anchor="w")
    ttk.Label(body, style="Small.TLabel", wraplength=680, justify="left", text=(
        "Menyoo's clothes actions on one key each, instead of three menus deep. Stand next to someone "
        "(an NPC, or your co-op friend) and press the copy key. Save, then press Ctrl+F7 in the game to "
        "load the keys (or they load at the next start).")).pack(anchor="w", pady=(2, 10))

    binds = current(app.state)
    vars_ = {}
    grid = ttk.Frame(body)
    grid.pack(fill="x")
    row = 0
    for group in ("Clothes", "Handy"):
        ttk.Label(grid, text=group, style="Heading.TLabel").grid(row=row, column=0, sticky="w", pady=(6, 2))
        row += 1
        for aid, label, _, _, g in ACTIONS:
            if g != group:
                continue
            ttk.Label(grid, text=label).grid(row=row, column=0, sticky="w", pady=2, padx=(0, 16))
            var = tk.StringVar(value=binds[aid])
            ttk.Combobox(grid, textvariable=var, values=SUGGESTED, width=16).grid(row=row, column=1, sticky="w")
            vars_[aid] = var
            row += 1
    problem = tk.StringVar()
    ttk.Label(body, textvariable=problem, style="Warn.TLabel", wraplength=680).pack(anchor="w", pady=(4, 0))

    # Saved outfits.
    ttk.Label(body, text="Saved outfits", style="Heading.TLabel").pack(anchor="w", pady=(12, 2))
    ttk.Label(body, style="Small.TLabel", wraplength=680, justify="left", text=(
        "Outfits you saved in the game (Menyoo > Wardrobe > Save Current Outfit + Body). Share one with a "
        "friend, or add theirs; then wear it from Menyoo's saved outfits.")).pack(anchor="w")
    box = tk.Listbox(body, height=5, bg=ui.PANEL, fg=ui.TEXT, selectbackground=ui.ACCENT,
                     highlightthickness=0, borderwidth=0, activestyle="none")
    box.pack(fill="x", pady=(4, 4))
    outfits = []

    def refresh():
        outfits[:] = list_outfits(stuff_dirs)
        box.delete(0, "end")
        for p in outfits:
            box.insert("end", p.stem)
        if not outfits:
            box.insert("end", "(no saved outfits yet)")

    def share():
        sel = box.curselection()
        if not outfits or not sel:
            messagebox.showinfo("Share outfit", "Pick an outfit first.", parent=win)
            return
        src = outfits[sel[0]]
        Path(downloads).mkdir(parents=True, exist_ok=True)
        dest = Path(downloads) / src.name
        shutil.copy2(src, dest)
        messagebox.showinfo("Share outfit", f"Copied to:\n{dest}\n\nSend it to your friend: they use "
                            "Clothes & hotkeys > Add a friend's outfit.", parent=win)

    def add():
        paths = filedialog.askopenfilenames(parent=win, title="Pick outfit files (.json)",
                                            filetypes=[("Menyoo outfit", "*.json")])
        n = 0
        for p in paths:
            p = Path(p)
            if p.stat().st_size > 2 * 2**20:
                continue
            for d in outfits_dirs(stuff_dirs):
                d.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, d / p.name)
            n += 1
        refresh()
        if n:
            app.status.set(f"Added {n} outfit(s). In the game: Menyoo > Wardrobe > saved outfits.")

    outfit_bar = ttk.Frame(body)
    outfit_bar.pack(fill="x")
    ttk.Button(outfit_bar, text="Share outfit", command=share).pack(side="left")
    ttk.Button(outfit_bar, text="Add a friend's outfit…", command=add).pack(side="left", padx=8)
    folder = outfits_dirs(stuff_dirs)[-1] if stuff_dirs else None
    if folder:
        ttk.Button(outfit_bar, text="Open folder",
                   command=lambda: (folder.mkdir(parents=True, exist_ok=True), open_path(folder))).pack(side="left")
    refresh()

    def save():
        new = {aid: v.get().strip().upper().replace(" ", "") for aid, v in vars_.items()}
        for aid, k in new.items():
            why = key_problem(k)
            if why:
                problem.set(why)
                return
        used = [k for k in new.values() if k]
        dup = {k for k in used if used.count(k) > 1}
        if dup:
            problem.set(f"{', '.join(sorted(dup))} is set for two actions.")
            return
        app.state["menyoo_hotkeys"] = new
        app.remember()
        try:
            for d in stuff_dirs:
                if d.is_dir():
                    write_hotkeys(d, new)
        except OSError as e:
            messagebox.showerror("Clothes & hotkeys", f"Could not save the keys: {e}", parent=win)
            return
        app.status.set("Hotkeys saved. In the game press Ctrl+F7 to load them.")
        win.destroy()

    foot = ttk.Frame(body)
    foot.pack(fill="x", pady=(14, 0))
    ttk.Button(foot, text="Save", style="Accent.TButton", command=save).pack(side="right")
    ttk.Button(foot, text="Cancel", command=win.destroy).pack(side="right", padx=8)
    ttk.Button(foot, text="Default keys", command=lambda: [v.set(DEFAULTS[a]) for a, v in vars_.items()]).pack(side="left")
    return win
