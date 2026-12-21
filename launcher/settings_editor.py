"""All of VODKA's settings in one window. settings.ini describes itself: each
key has a comment with its name and what it does, then "Values: ...". This
reads that, so it always matches the installed VODKA, and writes only the
keys that were changed (keeping every comment)."""

import re
import tkinter as tk
from tkinter import messagebox, ttk

import ui

# Keys an older settings.ini has without comments.
FALLBACK = {
    "draw_scale": ("Draw distance scale", "How far the world is drawn in detail.",
                   ["default", "20%", "30%", "40%", "50%", "60%", "70%", "80%", "90%", "100%"]),
    "crowd_density": ("Crowd density", "How many people walk around.",
                      ["default", "0%", "25%", "50%", "75%", "85%", "100%", "125%", "150%"]),
    "traffic_density": ("Traffic density", "How many cars drive around.",
                        ["default", "0%", "25%", "50%", "75%", "85%", "100%", "125%", "150%"]),
}

CATEGORIES = [
    ("Display", r"^(resolution|display_mode|hdr|frame_rate|desired_fps|sync_interval|gamma|exposure|language|"
                r"hud_|panel_scale|nvapi_cvv|first_person|map_msaa)"),
    ("Upscaling & frames", r"^(upscaler|ray_reconstruction|frame_gen|reflex|frame_warp|antilag|scaling_mode|"
                           r"taa|sharpen)"),
    ("Shadows", r"(shadow|^rt_)"),
    ("Lighting & effects", r"(lighting|global_illumination|volumetric|particle|reflection|mirror|ssro|lens|"
                           r"motion_blur|depth_of_field|vignette|dark_edges|heat_haze|timecycle|vrs|bvh|"
                           r"subsurface|deepsurface|alpha_transmission)"),
    ("Water", r"^water"),
    ("Detail & distance", r"(draw_scale|density|distance|lod|imposter|object_detail|small_cull|tree|grass|"
                          r"tessellation|vehicle|people|weapon|decal|pom|hair|fur|damage)"),
    ("Textures & memory", r"(texture|streaming|budget)"),
]


def _values(text):
    text = re.sub(r"\.\s+(Takes|Applies|Restart|LARP_|Needs|At the|Only).*$", "", text.strip())
    text = text.rstrip(".")
    out = []
    for part in text.split(", "):
        part = part.strip()
        m = re.fullmatch(r"(-?\d+) to (-?\d+)", part)
        if m:
            out += [str(n) for n in range(int(m.group(1)), int(m.group(2)) + 1)]
        elif part.startswith("default"):
            out.append("default")
        elif "'" in part or len(part.split()) > 3:
            return None  # Free text (a folder's path): not offered here.
        elif part:
            out.append(part)
    return out


def parse(path):
    """[{key, section, label, about, values, when, value}] in file order."""
    entries, section, comments = [], "", []
    for line in path.read_text(errors="replace").splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section, comments = s[1:-1], []
        elif s.startswith(";"):
            comments.append(s.lstrip("; ").rstrip())
        elif "=" in s:
            key, value = (x.strip() for x in s.split("=", 1))
            label, about, values, when = key.replace("_", " ").capitalize(), "", None, ""
            for c in comments:
                if c.startswith("Values:"):
                    values = _values(c[len("Values:"):])
                    m = re.search(r"(Takes effect [^.]*)", c)
                    when = m.group(1) if m else ""
                elif not about and c:
                    head, _, rest = c.partition(". ")
                    label, about = head.rstrip("."), rest.strip()
            if key in FALLBACK and values is None:
                label, about, values = FALLBACK[key]
            if values and section != "layer":
                if value not in values:
                    values = values + [value]
                entries.append({"key": key, "section": section, "label": label, "about": about,
                                "values": values, "when": when, "value": value})
            comments = []
        elif not s:
            comments = []
    return entries


def category(entry):
    for name, pattern in CATEGORIES:
        if re.search(pattern, entry["key"]):
            return name
    return "Other"


def open_window(app, path, write_settings, on_saved=None):
    if path is None or not path.exists():
        messagebox.showinfo("All settings", "The game makes its settings file on its first start. "
                            "Start the game once, then open this again.")
        return None
    entries = parse(path)
    win, body = ui.dialog(app.root, "All settings")
    ui.fit_size(win, 900, 680)
    ttk.Label(body, text="All settings", style="Title.TLabel").pack(anchor="w")
    ttk.Label(body, style="Small.TLabel", wraplength=840, justify="left", text=(
        "Every graphics and game setting VODKA has, as in the F10 menu. \"default\" keeps the game's own value. "
        "Changes apply the next time the game starts (most also change at once in F10). "
        "Optimize for my PC sets many of these for you.")).pack(anchor="w", pady=(2, 8))

    top = ttk.Frame(body)
    top.pack(fill="x", pady=(0, 6))
    query = tk.StringVar()
    ttk.Label(top, text="Search").pack(side="left")
    search = ttk.Entry(top, textvariable=query, width=30)
    search.pack(side="left", padx=(8, 16))
    changed_text = tk.StringVar(value="")
    ttk.Label(top, textvariable=changed_text, style="Small.TLabel").pack(side="left")

    main = ttk.Frame(body)
    main.pack(fill="both", expand=True)
    cats = ["All"] + [n for n, _ in CATEGORIES] + ["Other"]
    cat = tk.StringVar(value="All")
    side = ttk.Frame(main, style="Panel.TFrame", padding=6)
    side.pack(side="left", fill="y", padx=(0, 10))
    cat_buttons = {}

    canvas = tk.Canvas(main, bg=ui.BG, highlightthickness=0)
    bar = ttk.Scrollbar(main, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    rows = ttk.Frame(canvas)
    rows_id = canvas.create_window((0, 0), window=rows, anchor="nw")
    rows.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfigure(rows_id, width=e.width))

    def wheel(event):
        step = -1 if (getattr(event, "delta", 0) > 0 or getattr(event, "num", 0) == 4) else 1
        canvas.yview_scroll(step * 3, "units")
    for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        win.bind_all(seq, wheel)
    win.bind("<Destroy>", lambda e: [win.unbind_all(s) for s in ("<MouseWheel>", "<Button-4>", "<Button-5>")]
             if e.widget is win else None)

    vars_ = {}
    widgets = []
    for e in entries:
        e["category"] = category(e)
        frame = ttk.Frame(rows, padding=(0, 6, 8, 6))
        ttk.Label(frame, text=e["label"]).grid(row=0, column=0, sticky="w")
        var = tk.StringVar(value=e["value"])
        box = ttk.Combobox(frame, textvariable=var, values=e["values"], state="readonly", width=18)
        box.grid(row=0, column=1, rowspan=2, sticky="e", padx=(12, 0))
        frame.columnconfigure(0, weight=1)
        about = e["about"] + (f" {e['when']}." if e["when"] and "next start" in e["when"] else "")
        if about:
            ttk.Label(frame, text=about, style="Small.TLabel", wraplength=560, justify="left").grid(
                row=1, column=0, sticky="w")
        var.trace_add("write", lambda *_: count())
        vars_[e["key"]] = var
        widgets.append((e, frame))

    def count():
        n = sum(1 for e in entries if vars_[e["key"]].get() != e["value"])
        changed_text.set(f"{n} changed" if n else "")

    def show(*_):
        q = query.get().strip().lower()
        for k, b in cat_buttons.items():
            b.configure(style="SegOn.TButton" if k == cat.get() else "Seg.TButton")
        for e, frame in widgets:
            hit = (cat.get() in ("All", e["category"])
                   and (not q or q in e["label"].lower() or q in e["key"] or q in e["about"].lower()))
            frame.pack(fill="x") if hit else frame.pack_forget()
        canvas.yview_moveto(0)

    for c in cats:
        n = len(entries) if c == "All" else sum(1 for e in entries if e["category"] == c)
        if not n:
            continue
        b = ttk.Button(side, text=f"{c}  ({n})", command=lambda c=c: (cat.set(c), show()))
        b.pack(fill="x", pady=1)
        cat_buttons[c] = b
    query.trace_add("write", show)
    show()

    def save():
        changes = {e["key"]: vars_[e["key"]].get() for e in entries if vars_[e["key"]].get() != e["value"]}
        if changes:
            try:
                write_settings(path, changes)
            except OSError as err:
                messagebox.showerror("All settings", f"Could not save: {err}", parent=win)
                return
        app.status.set(f"Saved {len(changes)} setting(s)." if changes else "No settings changed.")
        if on_saved:
            on_saved(changes)
        win.destroy()

    def reset():
        for e in entries:
            vars_[e["key"]].set("default" if "default" in e["values"] else e["value"])

    foot = ttk.Frame(body)
    foot.pack(fill="x", pady=(10, 0))
    ttk.Button(foot, text="Save", style="Accent.TButton", command=save).pack(side="right")
    ttk.Button(foot, text="Cancel", command=win.destroy).pack(side="right", padx=8)
    ttk.Button(foot, text="All to default", command=reset).pack(side="left")
    search.focus_set()
    return win
