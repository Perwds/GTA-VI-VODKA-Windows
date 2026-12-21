#!/usr/bin/env python3
"""GTA VI launcher and mod manager for larp and VODKA.

Mods are kept in a library (~/Games/gta-launcher/library/<mod name>/), one
folder per mod, laid out the way they go in the game's `mods` folder (for
example `shvi_core.dll`, `plugins/trainer.asi`). Ticking a mod enables it.
On Play, the enabled mods are copied into the chosen version's `mods` folder.
Files the launcher put there last time are removed first; files it did not
put there (logs, files you copied in by hand) are left alone.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import bogdy
import clothes
import fx
import engineup
import getmods
import updates
import options
import pcinfo
import saves
import settings_editor
import together
import updater
import ui

WINDOWS = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WINDOWS else 0  # CREATE_NO_WINDOW

VERSION = "1.11.1"  # Raise it with each release on GitHub (Perwds/GTA-VI-VODKA-Windows).
HOME = Path.home()
ROOT = Path(__file__).resolve().parent
LIBRARY = ROOT / "library"
STATE = ROOT / "launcher.json"
RUN_LOG = ROOT / "last-run.log"
# A save just past the prologue, shipped with the package (More > Skip the prologue).
STARTER_SAVE = (ROOT.parent if sys.platform == "win32" else ROOT) / "starter-save"
REVIVED = ROOT / "revived"  # ReVIved-MP (Play together), downloaded on demand.

if WINDOWS:
    # The Windows package: launcher\ (this folder) beside vodka\, where larp.exe
    # runs the game directly; its cache, saves and logs stay in vodka\.
    VODKA = ROOT.parent / "vodka"
    ENGINES = {
        "VODKA": {
            "script": VODKA / "bin" / "larp.exe",
            "mods": VODKA / "bin" / "mods",
            "log": VODKA / "logs" / "play.log",
            "data": VODKA / "data",
        },
        # A fork of VODKA for AMD Radeon cards, downloaded when first chosen (bogdy.py).
        "VIctory Bogdy (AMD)": {
            "script": ROOT.parent / "engines" / "victory-bogdy" / "victory-amd.exe",
            "mods": ROOT.parent / "engines" / "victory-bogdy" / "mods",
            "log": ROOT.parent / "engines" / "victory-bogdy" / "logs" / "launcher-run.log",
            "data": ROOT.parent / "engines" / "victory-bogdy" / "data",
            "kind": "bogdy",
            "download": True,
        },
    }
else:
    ENGINES = {
        "VODKA": {
            "script": HOME / "Games/vodka/play.sh",
            "mods": HOME / "Games/vodka/bin/mods",
            "log": HOME / ".local/share/vodka-larp/play.log",
            "data": HOME / ".local/share/vodka-larp/data",
        },
        "larp": {
            "script": HOME / "Games/larp/Larp/linux/run.sh",
            "mods": HOME / "Games/larp/Larp/mods",
            "log": HOME / ".local/share/larp/play.log",
            "data": HOME / ".local/share/larp/data",
        },
    }
MANIFEST = ".managed-by-launcher.json"
# Foliage levels: the game's own grass and tree settings in settings.ini.
# "default" hands a setting back to the game.
FOLIAGE = {
    "Full":   {"grass_lod": "default", "tree_quality": "default",
               "shadow_grass_shadows": "default", "tree_tessellation_enabled": "default"},
    "Less":   {"grass_lod": "0.5", "tree_quality": "medium",
               "shadow_grass_shadows": "medium", "tree_tessellation_enabled": "default"},
    "Low":    {"grass_lod": "0.25", "tree_quality": "low",
               "shadow_grass_shadows": "low", "tree_tessellation_enabled": "off"},
}
FOLIAGE_HINT = {
    "Full": "Foliage as the game draws it.",
    "Less": "Grass thins out sooner and trees are a bit simpler.",
    "Low": "Grass only close by, simplest trees, cheapest grass shadows.",
}


UNTESTED_KEYS = {"grass_lod", "tree_quality", "shadow_grass_shadows", "tree_tessellation_enabled"}
# Raised when Optimize picks differently (1.8.0: no frame generation).
TUNE_VERSION = 2

# Keys of settings.ini's [picture] section; the rest are in [untested].
PICTURE_KEYS = {"traffic_density", "crowd_density", "draw_scale", "language", "resolution", "frame_rate",
                "upscaler", "upscaler_mode", "upscaler_sharpening", "upscaler_sharpener", "hud_placement",
                "hud_scale", "exposure", "frame_generation", "frame_generator", "reflex", "antilag2",
                "frame_warp", "texture_detail", "nvapi_cvv", "first_person", "first_person_fov", "scaling_mode",
                "taa", "motion_blur", "motion_blur_limit", "motion_blur_scale", "gamma", "sync_interval",
                "panel_scale", "ray_reconstruction", "display_mode", "hdr", "depth_of_field", "vignette",
                "aim_vignette", "dark_edges", "heat_haze"}


# Errors in the game log and what fixes them, for the "game stopped" message.
KNOWN_ERRORS = [
    ("shader-replace cannot be read",
     "the folder vodka\\bin\\shader-replace is missing. Download the whole package again "
     "(both zips, unzipped into the same place)."),
    ("Shader Model 6.6",
     "the graphics card was refused. Make sure vodka\\bin\\D3D12\\D3D12Core.dll exists (the launcher "
     "downloads it; press PLAY again with internet), then update the graphics driver "
     "(NVIDIA App / AMD Adrenalin) and Windows."),
    ("0x887A0004",
     "Direct3D 12 could not start on this graphics card: update the graphics driver and Windows."),
]


def settings_files(engine):
    """The engine's settings.ini files (one per game ID folder)."""
    return sorted(engine["data"].glob("*/settings.ini"))


def write_settings(path, values):
    """Sets `key = value` lines in settings.ini, keeping its comments."""
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    for key, value in values.items():
        for i, line in enumerate(lines):
            if line.split("=", 1)[0].strip() == key and not line.lstrip().startswith(";"):
                lines[i] = f"{key} = {value}"
                break
        else:
            # An older file without this key: add it to its section ([picture]
            # for the picked settings; the foliage keys are all in [untested]).
            section = "[picture]" if key in PICTURE_KEYS else "[untested]"
            at = next((i for i, l in enumerate(lines) if l.strip().lower() == section), None)
            if at is None:
                lines += ["", section]
                at = len(lines) - 1
            lines.insert(at + 1, f"{key} = {value}")
    new = "\n".join(lines)
    if new != text:
        tmp = path.with_suffix(".ini.tmp")
        tmp.write_text(new, encoding="utf-8")
        tmp.replace(path)
DEFAULTS = {
    "engine": "VODKA",
    "game": "",
    "enabled": {},
    "order": [],
    "no_mods": False,
    "start_on_open": False,
    "foliage": "Full",
}
# Files a mod's archive may carry that are not part of the mod.
SKIP_NAMES = {"readme", "readme.txt", "readme.md", "license", "license.txt", "license.md",
              "changelog.md", "changelog.txt", ".ds_store", "thumbs.db"}


def load_state():
    state = dict(DEFAULTS)
    try:
        state.update(json.loads(STATE.read_text()))
    except (OSError, ValueError):
        pass
    return state


def save_state(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    tmp.replace(STATE)


def mod_files(mod_dir):
    """Paths (relative to the mod folder) of every file in a mod."""
    return sorted(p.relative_to(mod_dir) for p in mod_dir.rglob("*") if p.is_file())


def safe_name(name):
    keep = "".join(c if c.isalnum() or c in " ._-+()" else "_" for c in name).strip(" .")
    return keep or "mod"


def unique_dir(base):
    path, n = base, 2
    while path.exists():
        path = base.with_name(f"{base.name} ({n})")
        n += 1
    return path


def extract_zip(zip_path, dest):
    """Extracts a zip, refusing entries that would land outside `dest`."""
    dest = dest.resolve()
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            target = (dest / info.filename).resolve()
            if target != dest and dest not in target.parents:
                raise ValueError(f"unsafe path in archive: {info.filename}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            # Symlinks in zips are stored with Unix mode bits; skip them.
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def find_mod_root(folder):
    """The folder inside an unpacked archive that maps onto `mods`."""
    for candidate in [folder, *sorted(p for p in folder.rglob("*") if p.is_dir())]:
        if candidate.name.lower() == "mods":
            return candidate
    current = folder
    while True:
        entries = [p for p in current.iterdir() if p.name.lower() not in SKIP_NAMES]
        if len(entries) == 1 and entries[0].is_dir() and entries[0].name.lower() not in ("plugins", "natives"):
            current = entries[0]
        else:
            return current


def place_loose_file(src, mod_dir):
    """Where a lone .dll or .asi goes: .asi plugins under plugins/."""
    sub = "plugins" if src.suffix.lower() == ".asi" else ""
    target = mod_dir / sub / src.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, target)


def stage_one(path, stage, tmp):
    """Lays one .zip, .dll, .asi or folder out in `stage` as it goes in `mods`."""
    path = Path(path)
    suffix = path.suffix.lower()
    if path.is_dir():
        shutil.copytree(find_mod_root(path), stage, dirs_exist_ok=True)
    elif suffix == ".zip":
        unpacked = Path(tempfile.mkdtemp(dir=tmp))
        extract_zip(path, unpacked)
        src_root = find_mod_root(unpacked)
        # A zip of loose .asi files with no folders: put them in plugins/.
        entries = list(src_root.iterdir())
        if entries and all(e.is_file() for e in entries):
            for e in entries:
                if e.suffix.lower() in (".asi", ".dll"):
                    place_loose_file(e, stage)
                elif e.name.lower() not in SKIP_NAMES:
                    shutil.copy2(e, stage / e.name)
        else:
            shutil.copytree(src_root, stage, dirs_exist_ok=True)
    elif suffix in (".dll", ".asi"):
        place_loose_file(path, stage)
    else:
        raise ValueError("Choose a .zip, .dll or .asi file, or a folder.")


def import_mod(paths, name=None, prepared=False):
    """Adds one or more .zip, .dll, .asi files or folders to the library as
    one mod. Returns its name."""
    if isinstance(paths, (str, Path)):
        paths = [paths]
    paths = [Path(p) for p in paths]
    first = paths[0]
    name = safe_name(name or (first.stem if first.is_file() else first.name))
    dest = unique_dir(LIBRARY / name)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        stage = Path(tmp) / "mod"
        stage.mkdir()
        for path in paths:
            if prepared:  # Already laid out as it goes in `mods`.
                shutil.copytree(path, stage, dirs_exist_ok=True)
            else:
                stage_one(path, stage, tmp)
        for p in list(stage.rglob("*")):
            if p.is_file() and p.name.lower() in SKIP_NAMES:
                p.unlink()
        if not mod_files(stage):
            raise ValueError("No mod files found in it.")
        if not any(f.suffix.lower() in (".dll", ".asi") for f in mod_files(stage)):
            raise ValueError("It contains no .dll or .asi file, so it is not a loadable mod.")
        LIBRARY.mkdir(parents=True, exist_ok=True)
        shutil.move(str(stage), dest)
    return dest.name


SETTINGS_EXTS = (".ini", ".cfg", ".json", ".toml", ".yaml", ".yml", ".xml")


def replace_mod_files(name, paths, prepared):
    """Puts a newer version of library mod `name` in place. Files the player
    may have changed (settings: SETTINGS_EXTS) and files only the old version
    has (saved outfits, presets) are kept; the old folder goes to the trash."""
    old = LIBRARY / name
    new_name = import_mod(paths, name + " (new)", prepared)
    new = LIBRARY / new_name
    try:
        for rel in mod_files(old) if old.is_dir() else []:
            p, target = old / rel, new / rel
            if not target.exists() or p.suffix.lower() in SETTINGS_EXTS:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, target)
        if old.is_dir():
            backup = unique_dir(ROOT / "old-mods" / name)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), backup)
            if not App.trash(backup):
                shutil.rmtree(backup, ignore_errors=True)
        shutil.move(str(new), old)
    except Exception:
        if new.exists() and old.exists():
            shutil.rmtree(new, ignore_errors=True)
        raise


def file_stamp(path):
    st = path.stat()
    return [st.st_size, st.st_mtime_ns]


def sync_mods(target, enabled_mods):
    """Makes `target` hold exactly the enabled mods' files (plus unmanaged files).

    A mod's data file (not a .dll or .asi) that changed since it was copied,
    such as a settings file the mod saved in-game, is kept as it is.
    Returns warnings (conflicts, files kept because they were not ours).
    """
    warnings = []
    target.mkdir(parents=True, exist_ok=True)
    manifest_path = target / MANIFEST
    try:
        previous = json.loads(manifest_path.read_text())
    except (OSError, ValueError):
        previous = []
    if isinstance(previous, list):  # Older manifest: names only.
        previous = {rel: None for rel in previous}
    kept = set()
    for rel, stamp in previous.items():
        p = target / rel
        if not (p.is_file() or p.is_symlink()):
            continue
        changed = stamp is not None and p.is_file() and file_stamp(p) != stamp
        if changed and p.suffix.lower() not in (".dll", ".asi"):
            kept.add(rel)
            continue
        p.unlink()
    # Remove folders emptied by that.
    for d in sorted((p for p in target.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
        try:
            d.rmdir()
        except OSError:
            pass
    owner = {}
    placed = {}
    for name in enabled_mods:
        mod_dir = LIBRARY / name
        if not mod_dir.is_dir():
            continue
        for rel in mod_files(mod_dir):
            key = str(rel).lower()
            dst = target / rel
            if str(rel) in kept:
                placed[str(rel)] = previous[str(rel)]  # Still ours; still the changed copy.
                owner[key] = name
                continue
            if key in owner:
                warnings.append(f"{rel}: '{name}' replaces the copy from '{owner[key]}'")
            elif dst.is_file() and rel.suffix.lower() not in (".dll", ".asi"):
                # A data file left from before (a mod's saved settings): keep it.
                placed[str(rel)] = file_stamp(dst)
                owner[key] = name
                continue
            elif dst.exists():
                warnings.append(f"{rel}: already in the mods folder and not managed here; replaced")
            owner[key] = name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(mod_dir / rel, dst)
            placed[str(rel)] = file_stamp(dst)
    # Changed files of mods now off stay, but are no longer ours.
    manifest_path.write_text(json.dumps(placed, indent=1))
    return warnings


def adopt_existing(state):
    """First start: move mods already in larp's mods folder into the library."""
    if LIBRARY.exists():
        return
    LIBRARY.mkdir(parents=True)
    if "larp" not in ENGINES:
        return
    larp_mods = ENGINES["larp"]["mods"]
    if not larp_mods.is_dir() or (larp_mods / MANIFEST).exists():
        return
    files = [p for p in larp_mods.rglob("*") if p.is_file() and p.suffix.lower() not in (".log",)]
    if not any(p.suffix.lower() in (".dll", ".asi") for p in files):
        return
    has_shvi = (larp_mods / "shvi_core.dll").exists()
    name = "ScriptHook VI + Trainer" if has_shvi else "Existing mods"
    dest = LIBRARY / name
    for p in files:
        rel = p.relative_to(larp_mods)
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest / rel)
    (larp_mods / MANIFEST).write_text(json.dumps({str(p.relative_to(larp_mods)): None for p in files}, indent=1))
    state["enabled"][name] = True
    state["order"].append(name)
    save_state(state)


class App:
    def __init__(self, root):
        self.root = root
        self.state = load_state()
        adopt_existing(self.state)
        self.proc = None
        self.server = None
        self.story_share = None
        root.title(f"GTA VI Launcher {VERSION}")
        # Fit the screen: Windows display scaling (125%, 150%) leaves far fewer
        # pixels than 880 on many laptops. The banner gives up height first;
        # the middle scrolls if it still doesn't fit; PLAY stays in view.
        height = max(480, min(940, root.winfo_screenheight() - 90))
        root.geometry(f"640x{height}")
        root.minsize(520, min(560, height))
        ui.apply(root)
        fx.fade_in(root)
        self.banner = fx.Banner(root, "GTA VI", f"VODKA LAUNCHER  ·  v{VERSION}",
                                height=max(120, min(240, height - 700)))
        self.banner.pack(fill="x")
        footer = ttk.Frame(root, padding=(22, 10, 22, 14))
        footer.pack(side="bottom", fill="x")

        self.engine = tk.StringVar(value=self.state.get("engine", "VODKA"))
        self.game = tk.StringVar(value=self.state.get("game", DEFAULTS["game"]))
        self.no_mods = tk.BooleanVar(value=self.state.get("no_mods", False))
        self.mod_updates = {}  # name -> newer release found by "Update mods"

        page = ui.scroll_page(root, padding=(22, 18, 22, 6))

        # Header: title and which version to start.
        head = ttk.Frame(page)
        head.pack(fill="x")
        self.version_text = tk.StringVar(value=f"v{VERSION}")
        self.version_text.trace_add("write", lambda *_: self.banner.set_subtitle(
            "VODKA LAUNCHER  ·  " + self.version_text.get()))
        ttk.Label(head, text="Start with", style="Heading.TLabel").pack(side="left")
        seg = ttk.Frame(head, style="Panel.TFrame", padding=3)
        seg.pack(side="right")
        self.seg_buttons = {}
        installed = [n for n in ENGINES if ENGINES[n]["script"].exists() or ENGINES[n].get("download")] \
            or list(ENGINES)
        if self.engine.get() not in installed:
            self.engine.set(installed[0])
        for name in (installed if len(installed) > 1 else []):
            b = ttk.Button(seg, text=name, command=lambda n=name: self.set_engine(n))
            b.pack(side="left")
            self.seg_buttons[name] = b
        self.paint_engine()

        # Mods: a checklist. Click to turn on or off; right-click for more.
        bar = ttk.Frame(page)
        bar.pack(fill="x", pady=(14, 6))
        ttk.Label(bar, text="Your mods", style="Heading.TLabel").pack(side="left")
        self.count = tk.StringVar()
        ttk.Label(bar, textvariable=self.count, style="Muted.TLabel").pack(side="right")
        box, self.tree = ui.scrolled_tree(page, show="tree", selectmode="browse", height=5)
        box.pack(fill="both", expand=True)
        self.tree.column("#0", width=400)
        self.tree.bind("<ButtonRelease-1>", self.on_click)
        self.tree.bind("<space>", lambda e: self.toggle())
        self.tree.bind("<Button-3>", self.on_right_click)
        self.tree.bind("<Delete>", lambda e: self.remove())
        under = ttk.Frame(page)
        under.pack(fill="x", pady=(6, 0))
        ttk.Label(under, text="Click to turn on or off. Right-click for more.",
                  style="Small.TLabel").pack(side="left")
        ttk.Button(under, text="🗑  Remove", command=self.remove).pack(side="right")
        self.update_btn = ttk.Button(under, text="⟳  Updates", command=self.open_updates)
        self.update_btn.pack(side="right", padx=(0, 8))

        # Foliage (how much grass, how detailed the trees) and the goal for
        # PC tuning share a row; the tools below are four equal buttons, so
        # the page stays 596 px wide whatever the font.
        fol = ttk.Frame(page)
        fol.pack(fill="x", pady=(14, 0))
        ttk.Label(fol, text="Foliage", style="Heading.TLabel").pack(side="left")
        fseg = ttk.Frame(fol, style="Panel.TFrame", padding=3)
        fseg.pack(side="left", padx=(10, 0))
        self.foliage = tk.StringVar(value=self.state.get("foliage", "Full"))
        if self.foliage.get() not in FOLIAGE:
            self.foliage.set("Full")
        self.foliage_buttons = {}
        for name in FOLIAGE:
            b = ttk.Button(fseg, text=name, width=0, command=lambda n=name: self.set_foliage(n))
            b.pack(side="left")
            self.foliage_buttons[name] = b
        self.goal = tk.StringVar(value=self.state.get("goal", "Balanced"))
        if self.goal.get() not in pcinfo.GOALS:
            self.goal.set("Balanced")
        goal_box = ttk.Combobox(fol, textvariable=self.goal, values=list(pcinfo.GOALS), state="readonly", width=11)
        goal_box.pack(side="right")
        goal_box.bind("<<ComboboxSelected>>", lambda e: (self.state.__setitem__("goal", self.goal.get()),
                                                         self.tune(force=True)))
        ttk.Label(fol, text="Aim for", style="Heading.TLabel").pack(side="right", padx=(0, 10))
        self.foliage_hint = ttk.Label(page, style="Small.TLabel", wraplength=580)
        self.foliage_hint.pack(anchor="w", pady=(4, 0))
        self.paint_foliage()
        tools = ttk.Frame(page)
        tools.pack(fill="x", pady=(12, 0))
        for col, (text, cmd) in enumerate((
                ("⚡ Optimize", lambda: self.tune(force=True)),
                ("🎛 All settings", self.open_all_settings),
                ("⚙ Game options", lambda: options.open_window(self)),
                ("👥 Play together", lambda: together.open_window(self, REVIVED)))):
            tools.columnconfigure(col, weight=1, uniform="tools")
            ttk.Button(tools, text=text, width=0, style="Tool.TButton", command=cmd).grid(row=0, column=col, sticky="ew",
                                                           padx=(0 if col == 0 else 6, 0))
        summary = (self.state.get("tuned") or {}).get("summary", "")
        self.tuned_text = tk.StringVar(value=("Set for this PC: " + summary) if summary else
                                       "Optimize checks your graphics card, CPU and RAM and picks the fastest settings.")
        ttk.Label(page, textvariable=self.tuned_text, style="Small.TLabel", wraplength=580).pack(anchor="w", pady=(8, 0))
        self.together_text = tk.StringVar()
        ttk.Label(page, textvariable=self.together_text, style="Small.TLabel", wraplength=580).pack(anchor="w")
        self.paint_together()

        # Bottom: get mods, the rest under More, and Play.
        bottom = ttk.Frame(footer)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="＋  Get mods", command=self.get_mods).pack(side="left")
        more = ttk.Button(bottom, text="More  ▾", command=lambda: self.show_more(more))
        more.pack(side="left", padx=8)
        self.play_btn = ttk.Button(bottom, text="▶   PLAY", style="Play.TButton", command=self.play)
        self.play_pulse = fx.Pulse(root, "Play.TButton")
        self.play_btn.pack(side="right")
        self.status = tk.StringVar(value="")
        ttk.Label(footer, textvariable=self.status, style="Small.TLabel", wraplength=580).pack(anchor="w", pady=(8, 0))

        self.more_menu = tk.Menu(root, tearoff=False)
        self.more_menu.add_command(label="Add mods from Downloads…", command=self.add_from_downloads)
        self.more_menu.add_command(label="Add a mod file…", command=self.add_file)
        self.more_menu.add_command(label="Add a mod folder…", command=self.add_folder)
        self.more_menu.add_separator()
        self.more_menu.add_checkbutton(label="Start without any mods", variable=self.no_mods,
                                       command=self.refresh)
        self.autoplay = tk.BooleanVar(value=self.state.get("start_on_open", False))
        self.more_menu.add_checkbutton(label="Start the game when the launcher opens", variable=self.autoplay,
                                       command=self.remember)
        self.more_menu.add_command(label="Change game folder…", command=self.pick_game)
        self.more_menu.add_separator()
        self.more_menu.add_command(label="Open mods library", command=lambda: self.open_path(LIBRARY))
        self.more_menu.add_command(label="Open game log", command=self.open_log)
        self.more_menu.add_separator()
        self.more_menu.add_command(label="👕  Clothes & hotkeys…", command=self.open_clothes)
        self.more_menu.add_command(label="⏭  Skip the prologue", command=lambda: self.save_actions().skip_prologue())
        self.more_menu.add_command(label="Load a save…", command=lambda: self.save_actions().load_other())
        self.more_menu.add_command(label="Share my save", command=lambda: self.save_actions().share())
        self.more_menu.add_command(label="Go back to a save backup…", command=lambda: self.save_actions().restore())
        self.more_menu.add_separator()
        self.more_menu.add_command(label="Updates and update logs (VODKA, mods)…", command=self.open_updates)
        self.more_menu.add_command(label="Check for launcher updates", command=lambda: self.check_update(manual=True))
        if "VIctory Bogdy (AMD)" in ENGINES:
            self.more_menu.add_command(label="Update VIctory Bogdy (AMD)…", command=self.install_bogdy)
        self.more_menu.add_command(label="Game options…", command=lambda: options.open_window(self))
        self.more_menu.add_command(label="Pick best settings for this PC", command=lambda: self.tune(force=True))

        self.row_menu = tk.Menu(root, tearoff=False)
        self.box_off, self.box_on = ui.check_images(root)

        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.quit)
        root.after(400, self.on_open)

    def on_open(self):
        """Checks this PC, then starts the game at once when asked to; else
        offers new downloads."""
        self.tune()
        self.share_story()
        self.check_update(then=self.after_update_check)

    def after_update_check(self):
        self.auto_updates(then=self.after_auto_updates)

    def after_auto_updates(self):
        if self.autoplay.get() and self.game.get() and not self.game_running():
            self.play()
            self.status.set(self.status.get() + "  (Starts by itself: turn off under More.)")
        else:
            self.check_new_downloads()

    def check_update(self, manual=False, then=None):
        """Looks for a newer release on GitHub; offers it. `then` runs after,
        unless the launcher restarts into the new version."""
        if not manual:
            self.status.set("Checking for updates…")

        def work():
            try:
                found, err = updater.check(VERSION), ""
            except updater.UpdateError as e:
                found, err = None, str(e)
            self.root.after(0, lambda: done(found, err))

        def done(found, err):
            if self.status.get() == "Checking for updates…":
                self.status.set("")
            if found:
                self.version_text.set(f"v{VERSION}  ·  v{found['version']} available")
                notes = found["notes"][:700] + ("…" if len(found["notes"]) > 700 else "")
                if self.game_running():
                    if manual:
                        messagebox.showinfo("Update", f"Version {found['version']} is out. Close the game first, "
                                            "then use More > Check for updates.")
                elif messagebox.askyesno(
                        "Update available",
                        f"Version {found['version']} is out (you have {VERSION}).\n\n"
                        + (notes + "\n\n" if notes else "")
                        + "Update now? Your mods, saves and settings are kept."):
                    self.install_update(found)
                    return
            elif manual:
                if err:
                    messagebox.showerror("Update", err)
                else:
                    messagebox.showinfo("Update", f"You have the newest version ({VERSION}).")
            if then:
                then()

        threading.Thread(target=work, daemon=True).start()

    def install_update(self, found):
        self.status.set(f"Downloading version {found['version']}…")
        self.play_btn.configure(state="disabled")

        def work():
            try:
                n = updater.apply(found, ROOT.parent, ROOT)
                self.root.after(0, lambda: finished(n, ""))
            except updater.UpdateError as e:
                self.root.after(0, lambda: finished(0, str(e)))

        def finished(n, err):
            self.play_btn.configure(state="normal")
            if err:
                self.status.set("The update failed.")
                messagebox.showerror("Update", err)
                return
            messagebox.showinfo("Update", f"Updated to {found['version']} ({n} files). The launcher restarts now.")
            self.remember()
            kw = {"creationflags": 0x00000008 | 0x00000200} if WINDOWS else {"start_new_session": True}
            subprocess.Popen([sys.executable, str(ROOT / "launcher.py")], cwd=str(ROOT), **kw)
            self.root.destroy()

        threading.Thread(target=work, daemon=True).start()

    # ---- state
    def mods(self):
        names = sorted(p.name for p in LIBRARY.iterdir() if p.is_dir()) if LIBRARY.exists() else []
        order = [n for n in self.state.get("order", []) if n in names]
        return order + [n for n in names if n not in order]

    def paint_foliage(self):
        for name, b in self.foliage_buttons.items():
            b.configure(style="SegOn.TButton" if name == self.foliage.get() else "Seg.TButton")
        self.foliage_hint.configure(text=FOLIAGE_HINT[self.foliage.get()])

    def set_foliage(self, name):
        self.foliage.set(name)
        self.state["foliage"] = name
        save_state(self.state)
        self.paint_foliage()
        done = self.apply_foliage()
        if self.game_running():
            self.status.set(f"Foliage: {name}. Saved; it applies at the next start "
                            "(or change it live in F10 → Untested).")
        elif done:
            self.status.set(f"Foliage: {name}.")

    def apply_foliage(self):
        """Writes the foliage level into each settings.ini; False if there is none yet."""
        files = settings_files(ENGINES[self.engine.get()])
        for path in files:
            try:
                write_settings(path, FOLIAGE[self.foliage.get()])
            except OSError as e:
                self.status.set(f"Could not save foliage setting: {e}")
                return False
        return bool(files)

    def tune(self, force=False):
        """Checks this PC and, the first time (or when the PC changed, or when
        asked), picks the settings that run best on it. They are written into
        the game's settings.ini at the next start (as start-up variables if the
        game has not made that file yet), so F10 can still change them."""
        try:
            info = pcinfo.detect()
        except Exception as e:  # A check that fails must not stop the launcher.
            self.status.set(f"Could not check this PC: {e}")
            return self.state.get("tuned") or {}
        fp = pcinfo.fingerprint(info)
        tuned = self.state.get("tuned") or {}
        # TUNE_VERSION: picks made by an older launcher are made again once.
        if force or tuned.get("for") != fp or tuned.get("v") != TUNE_VERSION:
            best = pcinfo.best_settings(info, self.state.get("goal", "Balanced"))
            tuned = {"for": fp, "v": TUNE_VERSION, "pending": True, **best}
            self.state["tuned"] = tuned
            self.state["foliage"] = best["foliage"]
            self.foliage.set(best["foliage"])
            self.paint_foliage()
            save_state(self.state)
            self.write_tuned()
            note = " They apply the next time the game starts." if self.game_running() else ""
            self.status.set("Picked the best settings for this PC." + note)
            if force:
                messagebox.showinfo("Optimize for my PC", best["summary"] + "\n\n"
                                    "You can still change any of it in the game's F10 menu.")
        self.tuned_text.set("Set for this PC: " + tuned.get("summary", ""))
        return tuned

    def save_actions(self):
        engine = ENGINES[self.engine.get()]
        return saves.Actions(self, engine["data"], STARTER_SAVE, HOME / "Downloads",
                             lambda: bool(self.proc and self.proc.poll() is None) or self.game_running())

    def open_all_settings(self):
        files = settings_files(ENGINES[self.engine.get()])
        settings_editor.open_window(self, files[0] if files else None, self.save_all_settings)

    @staticmethod
    def save_all_settings(path, changes):
        write_settings(path, changes)

    def write_tuned(self):
        """Writes the picked settings into settings.ini if it exists yet."""
        tuned = self.state.get("tuned") or {}
        if not tuned.get("pending"):
            return True
        files = settings_files(ENGINES[self.engine.get()])
        try:
            for path in files:
                write_settings(path, tuned["settings"])
        except OSError:
            return False
        self.apply_foliage()
        if files:
            tuned["pending"] = False
            save_state(self.state)
        return bool(files)

    def paint_together(self):
        t = together.settings(self.state)
        self.together_text.set({"off": "",
                                "menyoo": "Play together: story co-op with Menyoo (in the game: F7 > Online).",
                                "host": f"Play together: you host, as {t['name']}.",
                                "join": f"Play together: joining {t['host']} as {t['name']}."}[t["mode"]])

    def remember(self):
        self.state["engine"] = self.engine.get()
        self.state["game"] = self.game.get()
        self.state["no_mods"] = self.no_mods.get()
        if hasattr(self, "autoplay"):
            self.state["start_on_open"] = self.autoplay.get()
            self.state.pop("autoplay", None)  # Old name; ignored since 1.10.1.
        self.state["order"] = self.mods()
        save_state(self.state)

    def refresh(self, select=None):
        self.tree.delete(*self.tree.get_children())
        names = self.mods()
        on_count = 0
        for name in names:
            on = self.state["enabled"].get(name, False)
            on_count += on
            up = self.mod_updates.get(name)
            label = f"   {name}" + (f"   ·   update {up['tag']}" if up else "")
            self.tree.insert("", "end", iid=name, text=label,
                             image=self.box_on if on else self.box_off, tags=() if on else ("muted",))
        if not names:
            self.tree.insert("", "end", iid="__empty__", text="  No mods yet. Press  ＋ Get mods  to find some.",
                             tags=("muted",))
        if select and self.tree.exists(select):
            self.tree.selection_set(select)
            self.tree.see(select)
        self.count.set(f"{on_count} of {len(names)} on" if names else "")
        if self.no_mods.get():
            self.count.set("all off for the next start")
        self.remember()

    def selected(self):
        sel = self.tree.selection()
        return sel[0] if sel and sel[0] != "__empty__" else None

    def set_engine(self, name):
        self.engine.set(name)
        self.paint_engine()
        self.remember()

    def paint_engine(self):
        if not self.seg_buttons:  # One version installed: nothing to switch.
            return
        for name, b in self.seg_buttons.items():
            b.configure(style="SegOn.TButton" if name == self.engine.get() else "Seg.TButton")

    def show_more(self, button):
        self.more_menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def on_click(self, event):
        row = self.tree.identify_row(event.y)
        if row and row != "__empty__":
            self.tree.selection_set(row)
            self.toggle()

    def on_right_click(self, event):
        row = self.tree.identify_row(event.y)
        if not row or row == "__empty__":
            return
        self.tree.selection_set(row)
        on = self.state["enabled"].get(row, False)
        m = self.row_menu
        m.delete(0, "end")
        m.add_command(label="Turn off" if on else "Turn on", command=self.toggle)
        m.add_command(label="Move up", command=lambda: self.move(-1))
        m.add_command(label="Move down", command=lambda: self.move(1))
        source = self.state.get("sources", {}).get(row)
        if source:
            m.add_command(label="Open project page", command=lambda: getmods.webbrowser.open(source))
        m.add_command(label="Show files", command=lambda: self.open_path(LIBRARY / row))
        m.add_separator()
        if getmods.repo_of(source):
            m.add_command(label="Update…", command=lambda: self.update_mod(row))
        m.add_command(label="Replace with a newer file…", command=lambda: self.replace_mod(row))
        m.add_command(label="Remove…", command=self.remove)
        m.tk_popup(event.x_root, event.y_root)

    # ---- actions
    def pick_game(self):
        d = filedialog.askdirectory(initialdir=self.game.get() or str(HOME))
        if d:
            self.game.set(d)
            self.remember()

    def add(self, path, name=None, source=None, prepared=False, version=None):
        if not path:
            return False
        try:
            name = import_mod(path, name, prepared)
        except Exception as e:  # noqa: BLE001 - shown to the user
            messagebox.showerror("Could not add mod", str(e))
            return False
        self.state["enabled"][name] = True
        self.state.setdefault("order", []).append(name)
        if source:
            self.state.setdefault("sources", {})[name] = source
        if version:
            self.state.setdefault("mod_versions", {})[name] = version
        for p in (path if isinstance(path, (list, tuple)) else [path]):
            self.mark_added(Path(p))
        self.status.set(f"Added '{name}'. It loads next time you press Play.")
        self.refresh(select=name)
        return True

    @staticmethod
    def downloads_dir():
        return ROOT / "downloads"

    # ---- mods that appear in ~/Downloads
    @staticmethod
    def file_key(path):
        try:
            st = path.stat()
        except OSError:
            return None
        return f"{path.name}|{st.st_size}"

    def mark_added(self, path):
        key = self.file_key(path)
        if key:
            seen = self.state.setdefault("added_files", [])
            if key not in seen:
                seen.append(key)

    def recent_downloads(self, since):
        folder = HOME / "Downloads"
        if not folder.is_dir():
            return []
        added = set(self.state.get("added_files", []))
        found = []
        for p in folder.iterdir():
            if not p.is_file() or p.suffix.lower() not in (".zip", ".asi", ".dll"):
                continue
            try:
                if p.stat().st_mtime < since:
                    continue
            except OSError:
                continue
            if self.file_key(p) in added or not getmods.looks_like_mod(p):
                continue
            found.append(p)
        return sorted(found, key=lambda p: -p.stat().st_mtime)

    def check_new_downloads(self):
        """On start: offer mods downloaded since the launcher last looked."""
        now = time.time()
        since = self.state.get("downloads_checked")
        self.state["downloads_checked"] = now
        save_state(self.state)
        if since is None:
            return  # First start: only files that arrive from now on.
        files = self.recent_downloads(since)
        if files:
            self.pick_downloads(files, "They appeared in your Downloads folder since you last opened the launcher.")

    def add_from_downloads(self):
        files = self.recent_downloads(time.time() - 30 * 86400)
        if not files:
            messagebox.showinfo("Add from Downloads",
                                "No mod files (.zip, .asi or .dll with a mod in it) from the last 30 days "
                                "that are not added already.")
            return
        self.pick_downloads(files, "Mod files from the last 30 days in your Downloads folder.")

    def pick_downloads(self, files, message):
        dlg, body = ui.dialog(self.root, "Add mods from Downloads")
        ttk.Label(body, text="Add these mods?", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(body, text=message, style="Muted.TLabel", wraplength=440).pack(anchor="w", pady=(2, 12))
        picks = []
        for p in files[:25]:
            var = tk.BooleanVar(value=True)
            when = time.strftime("%b %d", time.localtime(p.stat().st_mtime))
            ttk.Checkbutton(body, variable=var, text=f"{p.name}   ·   {when}").pack(anchor="w")
            picks.append((p, var))
        btns = ttk.Frame(body)
        btns.pack(fill="x", pady=(18, 0))

        def go():
            dlg.destroy()
            for p, var in picks:
                if var.get():
                    self.add(p)
                else:
                    self.mark_added(p)  # Do not ask about it again.
            self.remember()

        ttk.Button(btns, text="Add", style="Accent.TButton", command=go).pack(side="right")
        ttk.Button(btns, text="Not now", command=dlg.destroy).pack(side="right", padx=8)

    def get_mods(self):
        getmods.GetModsWindow(self)

    def add_file(self):
        self.add(filedialog.askopenfilename(
            title="Choose a mod", initialdir=str(HOME / "Downloads"),
            filetypes=[("Mods", "*.zip *.dll *.asi"), ("All files", "*")]))

    def add_folder(self):
        self.add(filedialog.askdirectory(title="Choose a mod folder", initialdir=str(HOME / "Downloads")))

    def toggle(self):
        name = self.selected()
        if name:
            self.state["enabled"][name] = not self.state["enabled"].get(name, False)
            self.refresh(select=name)

    def move(self, step):
        name = self.selected()
        if not name:
            return
        order = self.mods()
        i = order.index(name)
        j = max(0, min(len(order) - 1, i + step))
        order[i], order[j] = order[j], order[i]
        self.state["order"] = order
        self.refresh(select=name)

    def remove(self):
        name = self.selected()
        if not name:
            return
        if not name:
            messagebox.showinfo("Remove mod", "Click a mod in the list first, then press Remove.")
            return
        if not messagebox.askyesno("Remove mod", f"Remove '{name}'?\n\n"
                                   "Its files are moved to the trash, and the next Play takes it out of the game."):
            return
        if not self.trash(LIBRARY / name):
            messagebox.showerror("Remove mod", "Could not move it to the trash.")
            return
        repo = getmods.repo_of(self.state.get("sources", {}).get(name))
        if repo:
            shutil.rmtree(self.downloads_dir() / repo.replace("/", "_"), ignore_errors=True)
        for key in ("enabled", "sources", "mod_versions"):
            self.state.get(key, {}).pop(name, None)
        self.mod_updates.pop(name, None)
        self.status.set(f"Removed '{name}'.")
        self.refresh()

    @staticmethod
    def trash(path):
        """Moves a file or folder to the recycle bin / trash. True when done."""
        try:
            if WINDOWS:
                target = str(path).replace("'", "''")
                kind = "DeleteDirectory" if path.is_dir() else "DeleteFile"
                subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Add-Type -AssemblyName Microsoft.VisualBasic; "
                                f"[Microsoft.VisualBasic.FileIO.FileSystem]::{kind}("
                                f"'{target}', 'OnlyErrorDialogs', 'SendToRecycleBin')"],
                               check=True, creationflags=NO_WINDOW)
            else:
                subprocess.run(["gio", "trash", str(path)], check=True)
        except (OSError, subprocess.CalledProcessError):
            return False
        return True

    # ---- updating mods
    def check_mod_updates(self):
        """Asks GitHub for the newest release of every mod that came from one."""
        sources = self.state.get("sources", {})
        todo = {n: getmods.repo_of(sources.get(n)) for n in self.mods()}
        todo = {n: r for n, r in todo.items() if r}
        if not todo:
            messagebox.showinfo("Update mods", "None of your mods came from a GitHub page, so the launcher can't "
                                "look for newer versions.\n\nTo update one by hand, right-click it and choose "
                                "'Replace with a newer file…'.")
            return
        self.update_btn.configure(state="disabled")
        self.status.set(f"Looking for updates to {len(todo)} mods…")

        def work():
            found, failed = {}, []
            for name, repo in todo.items():
                try:
                    info = getmods.check_update(repo, self.state.get("mod_versions", {}).get(name),
                                                self.downloads_dir() / repo.replace("/", "_"))
                except getmods.GitHubError:
                    failed.append(name)
                    continue
                if info and info["newer"]:
                    found[name] = dict(info, repo=repo)
            self.root.after(0, lambda: done(found, failed))

        def done(found, failed):
            self.update_btn.configure(state="normal")
            self.mod_updates = found
            self.refresh(select=self.selected())
            no_source = [n for n in self.mods() if n not in todo]
            extra = ("\n\nNot checked (no GitHub page): " + ", ".join(no_source)) if no_source else ""
            extra += ("\n\nCould not reach GitHub for: " + ", ".join(failed)) if failed else ""
            if not found:
                self.status.set("All your mods are up to date.")
                messagebox.showinfo("Update mods", f"All {len(todo) - len(failed)} checked mods are up to date."
                                    + extra)
                return
            lines = "\n".join(f"•  {n}: {u['tag']}" + ("" if u["known"] else " (installed version unknown)")
                               for n, u in found.items())
            self.status.set(f"{len(found)} mod update(s) available.")
            if messagebox.askyesno("Update mods", f"Newer versions:\n\n{lines}{extra}\n\nUpdate them now? "
                                   "Your mod settings (.ini, .json and other config files) are kept."):
                self.run_mod_updates(list(found))
        threading.Thread(target=work, daemon=True).start()

    def update_mod(self, name):
        repo = getmods.repo_of(self.state.get("sources", {}).get(name))
        if not repo:
            return
        self.status.set(f"Looking for a newer {name}…")

        def work():
            try:
                info = getmods.check_update(repo, self.state.get("mod_versions", {}).get(name),
                                            self.downloads_dir() / repo.replace("/", "_"))
                self.root.after(0, lambda: done(info, ""))
            except getmods.GitHubError as e:
                self.root.after(0, lambda: done(None, str(e)))

        def done(info, err):
            self.status.set("")
            if err or not info:
                messagebox.showerror("Update mod", err or f"{repo} has no release to update from.")
                return
            if not info["newer"]:
                if not messagebox.askyesno("Update mod", f"{name} is up to date ({info['tag']}).\n\n"
                                           "Download it again anyway?"):
                    return
            self.mod_updates[name] = dict(info, repo=repo)
            self.run_mod_updates([name])
        threading.Thread(target=work, daemon=True).start()

    def run_mod_updates(self, names):
        jobs = [(n, self.mod_updates[n]) for n in names]
        self.update_btn.configure(state="disabled")
        self.play_btn.configure(state="disabled")

        def say(text):
            self.root.after(0, lambda: self.status.set(text))

        def work():
            done_names, errors = [], []
            for name, up in jobs:
                try:
                    self.update_mod_now(name, up, say)
                    done_names.append((name, up))
                except Exception as e:  # noqa: BLE001 - shown to the user
                    errors.append(f"{name}: {e}")
            self.root.after(0, lambda: done(done_names, errors))

        def done(done_names, errors):
            self.update_btn.configure(state="normal")
            self.play_btn.configure(state="normal")
            for name, up in done_names:
                self.state.setdefault("mod_versions", {})[name] = {
                    "tag": up["tag"], "assets": [a["name"] for a in up["assets"]]}
                self.mod_updates.pop(name, None)
            self.refresh(select=self.selected())
            ok = ", ".join(f"{n} {u['tag']}" for n, u in done_names)
            self.status.set(("Updated " + ok + ". " if ok else "") + ("Some updates failed." if errors else ""))
            if errors:
                messagebox.showerror("Update mods", "Not updated:\n\n" + "\n".join(errors)
                                     + ("\n\nUpdated: " + ok if ok else ""))
            elif ok:
                messagebox.showinfo("Update mods", f"Updated {ok}.\n\nThe old files are in the trash "
                                    "if you need them. The new version loads next time you press Play.")
        threading.Thread(target=work, daemon=True).start()

    def update_mod_now(self, name, up, say=lambda text: None):
        """Downloads release `up` (from getmods.check_update, with 'repo')
        of mod `name` and puts it in place. Worker thread; no dialogs."""
        dest = self.downloads_dir() / up["repo"].replace("/", "_")
        paths, _note, prepared = getmods.fetch(up["repo"], up["assets"], dest, lambda t: say(f"{name}: {t}"))
        say(f"Installing {name} {up['tag']}…")
        replace_mod_files(name, paths, prepared is not None)

    # ---- the Updates window and automatic updates
    def vodka_bin(self):
        """VODKA's bin folder (larp.exe, shader-replace), or None."""
        e = ENGINES.get("VODKA")
        return e["mods"].parent if e and e["mods"].parent.is_dir() else None

    @staticmethod
    def has_larp():
        return "larp" in ENGINES and ENGINES["larp"]["script"].exists()

    def open_updates(self, items=None, updated=()):
        updates.UpdatesWindow(self, items, updated)

    def note_updates(self, items):
        """Marks mods with a newer release in the mod list."""
        self.mod_updates = {it["name"]: it["info"] for it in items
                            if it["kind"] == "mod" and it["newer"] and it["info"]}
        self.refresh(select=self.selected())

    def after_updates(self, done):
        """Records what an update installed (main thread)."""
        for it in done:
            if it["kind"] == "mod":
                self.state.setdefault("mod_versions", {})[it["name"]] = {
                    "tag": it["info"]["tag"], "assets": [a["name"] for a in it["info"]["assets"]]}
                self.mod_updates.pop(it["name"], None)
        self.refresh(select=self.selected())
        if done:
            self.status.set("Updated " + ", ".join(f"{it['name']} {it['newest']}" for it in done) + ".")

    def auto_updates(self, then):
        """On open: checks VODKA and the mods (at most every few hours) and,
        with automatic updates on, installs what is newer; then shows what
        changed. `then` always runs after."""
        last = self.state.get("updates_checked", 0)
        if time.time() - last < updates.CHECK_EVERY_S or self.game_running():
            then()
            return
        auto = self.state.get("auto_update", True)
        self.status.set("Checking VODKA and your mods for updates…")

        def say(text):
            self.root.after(0, lambda: self.status.set(text))

        def work():
            try:
                items = updates.collect(self)
            except Exception:  # noqa: BLE001 - a failed check must not stop the launcher
                items = []
            newer = [it for it in items if it["newer"]]
            done, errors = updates.install(self, newer, say) if auto and newer else ([], [])
            self.root.after(0, lambda: finished(items, newer, done, errors))

        def finished(items, newer, done, errors):
            self.state["updates_checked"] = time.time()
            self.status.set("")
            if items:
                self.note_updates(items)
            self.after_updates(done)
            for it in done:
                it["newer"], it["have"] = False, it["newest"]
            if done or errors or (newer and not auto):
                self.open_updates(items, done)
                if errors:
                    messagebox.showerror("Updates", "Not updated:\n\n" + "\n".join(errors))
            elif not newer:
                self.status.set("VODKA and your mods are up to date.")
            then()
        threading.Thread(target=work, daemon=True).start()

    def replace_mod(self, name):
        """Updates a mod by hand from a newer .zip, .dll or .asi file."""
        path = filedialog.askopenfilename(
            title=f"Newer version of {name}", initialdir=str(HOME / "Downloads"),
            filetypes=[("Mod files", "*.zip *.dll *.asi"), ("All files", "*.*")])
        if not path:
            return
        try:
            replace_mod_files(name, [Path(path)], False)
        except Exception as e:  # noqa: BLE001 - shown to the user
            messagebox.showerror("Replace mod", str(e))
            return
        self.state.get("mod_versions", {}).pop(name, None)
        self.mark_added(Path(path))
        self.mod_updates.pop(name, None)
        self.refresh(select=name)
        self.status.set(f"Replaced {name} with {Path(path).name}. Your mod settings were kept.")

    def open_path(self, path):
        if path == LIBRARY:
            path.mkdir(parents=True, exist_ok=True)
        if WINDOWS:
            os.startfile(str(path))
            return
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open_log(self):
        log = ENGINES[self.engine.get()]["log"]
        if log.exists():
            self.open_path(log)
        else:
            self.status.set("No game log yet.")

    @staticmethod
    def game_running():
        try:
            if WINDOWS:
                out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq larp.exe", "/NH"],
                                     capture_output=True, text=True, creationflags=NO_WINDOW).stdout
                return "larp.exe" in out.lower()
            out = subprocess.run(["pgrep", "-f", r"larp\.exe run "], capture_output=True, text=True).stdout
        except OSError:
            return False
        return bool(out.strip())

    def play(self):
        if (self.proc and self.proc.poll() is None) or self.game_running():
            messagebox.showinfo("Play", "The game is already running. Close it first.")
            return
        engine = ENGINES[self.engine.get()]
        if not self.game.get():
            messagebox.showinfo("Play", "First, choose the folder with your game files "
                                "(the one with game_scarlett_master.exe, or the folder above it).")
            self.pick_game()
            if not self.game.get():
                return
        game = Path(self.game.get())
        if engine.get("kind") == "bogdy" and not engine["script"].exists():
            self.install_bogdy(then=self.play)
            return
        if not engine["script"].exists():
            messagebox.showerror("Play", f"{self.engine.get()} is not installed:\n{engine['script']}")
            return
        if not game.exists():
            messagebox.showerror("Play", f"Game folder not found:\n{game}")
            return
        tuned = self.tune()
        written = self.write_tuned()
        self.apply_foliage()
        env = dict(os.environ)
        if tuned.get("pending") and not written:
            # No settings.ini yet (first start): the picked settings for this run.
            env.update(tuned.get("env", {}))
        opt_env, larp_args, game_args = options.env_and_args(self.state)
        env.update(opt_env)
        mode = together.settings(self.state)["mode"]
        revived = mode in ("join", "host")
        menyoo = self.menyoo_mod() if mode == "menyoo" else None
        if mode == "menyoo" and not menyoo:
            return
        if revived:
            why = together.problem(self.state, REVIVED)
            if why:
                messagebox.showinfo("Play together", why)
                together.open_window(self, REVIVED)
                return
            env.update(together.client_env(self.state, REVIVED, engine["mods"]))
            larp_args = ["--console", "series-s"]  # What ReVIved-MP is tested with.
            if mode == "join" and together.settings(self.state)["story"]:
                self.follow_host_story(engine)
        if WINDOWS:
            game_exe = game
            if game.is_dir():
                game_exe = next((c for c in (game / "game_scarlett_master.exe",
                                             game / "game" / "game_scarlett_master.exe") if c.is_file()), None)
            if game_exe is None or not game_exe.is_file():
                messagebox.showerror("Play", f"No game_scarlett_master.exe in:\n{game}")
                return
        else:
            # Opened from the apps menu, PATH can lack ~/.local/bin, where umu-run
            # usually is: without it the start script exits with code 1.
            parts = env.get("PATH", "").split(os.pathsep)
            for extra in (HOME / ".local/bin", Path("/usr/local/bin"), Path("/usr/bin")):
                if str(extra) not in parts and extra.is_dir():
                    parts.insert(0, str(extra))
            env["PATH"] = os.pathsep.join(p for p in parts if p)
        if self.no_mods.get() and mode == "off":
            env["LARP_NO_MODS"] = "1"
            note = "without mods"
        else:
            enabled = [n for n in self.mods() if self.state["enabled"].get(n) and not self.no_mods.get()]
            # ReVIved-MP is placed by Play together itself (Shared world) and only
            # then: a copy added to the library would load beside Menyoo's co-op
            # (two mods moving the same players) and fill mods with its server.
            enabled = [n for n in enabled if "revived" not in n.lower()]
            if menyoo:
                # Menyoo's co-op build only: other Menyoo copies would load twice.
                enabled = [n for n in enabled if "menyoo" not in n.lower()] + [menyoo]
            try:
                warnings = sync_mods(engine["mods"], enabled)
            except OSError as e:
                messagebox.showerror("Play", f"Could not copy mods: {e}")
                return
            if warnings:
                messagebox.showwarning("Mod conflicts", "\n".join(warnings[:20]))
            note = f"with {len(enabled)} mod(s)" if enabled else "with no mods ticked"
        try:
            together.place_client(REVIVED, engine["mods"], revived)
        except OSError as e:
            messagebox.showerror("Play together", f"Could not place the ReVIved-MP client: {e}")
            return
        if mode == "host" and not (self.server and self.server.poll() is None):
            try:
                self.server = together.start_server(self.state, REVIVED)
                time.sleep(0.5)
            except OSError as e:
                messagebox.showerror("Play together", f"Could not start the server: {e}")
                return
            if self.server.poll() is not None:
                messagebox.showerror("Play together", "The server stopped at once (is port 7777 in use?). "
                                     f"See its log in:\n{REVIVED / 'server-logs'}")
                return
        self.share_story()
        if revived:
            note += ", hosting" if mode == "host" else f", joining {together.settings(self.state)['host']}"
        elif menyoo:
            note += ", story co-op: in the game press F7 > Online"
        self.remember()
        self.save_old_log(engine["log"])
        self.play_btn.configure(state="disabled", text="RUNNING"); self.play_pulse.stop()
        if not WINDOWS:
            log = open(RUN_LOG, "w")
            # run.sh keeps what follows the game in its own `--` for larp.exe.
            extra = larp_args + (["--", "--", *game_args] if game_args else [])
            self.proc = subprocess.Popen([str(engine["script"]), str(game), *extra], env=env, stdout=log,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         start_new_session=True)
            self.status.set(f"Starting {self.engine.get()} {note}. The first start can take a few minutes.")
            threading.Thread(target=self.watch, args=(self.proc, log), daemon=True).start()
            return
        if engine.get("kind") == "bogdy":
            # VIctory Bogdy's own start script sets its AMD tuning; the launcher's
            # VODKA switches (LARP_*) don't apply to it.
            root_ = engine["script"].parent
            console = options.current(self.state)["console"]
            cmd = bogdy.command(root_, game_exe.parent, console=console,
                                intro=not options.current(self.state)["skip_intro"])
            engine["log"].parent.mkdir(parents=True, exist_ok=True)
            log = open(engine["log"], "w")
            try:
                self.proc = subprocess.Popen(cmd, cwd=str(root_), stdout=log, stderr=subprocess.STDOUT,
                                             stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            except OSError as e:
                log.close()
                self.status.set(f"Could not start VIctory Bogdy: {e}")
                self.play_btn.configure(state="normal", text="▶   PLAY"); self.play_pulse.start()
                return
            self.status.set(f"Starting VIctory Bogdy {bogdy.installed(root_) or ''} {note}. "
                            "The first start prepares shaders: it can take a while.")
            threading.Thread(target=self.watch, args=(self.proc, log), daemon=True).start()
            return
        # Windows: larp.exe runs the game itself, after the files it needs from
        # Microsoft, NVIDIA or AMD are there (downloaded once).
        exe = engine["script"]
        vodka = exe.parent.parent
        for sub in ("cache", "data", "logs"):
            (vodka / sub).mkdir(parents=True, exist_ok=True)
        env.update({
            "LARP_CACHE_DIR": str(vodka / "cache"),
            "LARP_DATA_DIR": str(vodka / "data"),
            "LARP_DLSS_PATH": str(exe.parent / "dlss"),
            "LARP_FSR_PATH": str(exe.parent / "fsr"),
        })
        # The shader fixes (part 2 of the zip). larp.exe stops if this points
        # at a folder that is not there, so it is set only when it is.
        shader_fix = exe.parent / "shader-replace"
        if shader_fix.is_dir():
            env["LARP_SHADER_REPLACE"] = str(shader_fix)
        else:
            env.pop("LARP_SHADER_REPLACE", None)
            note += " (no shader fixes: vodka\\bin\\shader-replace is missing)"
        if not settings_files(engine):
            env.setdefault("LARP_FRAME_RATE", "60")  # First start; then settings.ini's frame_rate.
        env.setdefault("LARP_PROMPTS", "auto")
        env.setdefault("LARP_PIPELINE_WORKERS", str(min(16, max(4, (os.cpu_count() or 8) // 2))))
        upscaler = (tuned.get("settings") or {}).get("upscaler", "fsr")
        cmd = [str(exe), "run", str(game_exe), "--execute", *larp_args, "--", *game_args]

        def prepare():
            import runtimes
            try:
                runtimes.ensure(exe.parent, upscaler,
                                lambda text: self.root.after(0, lambda: self.status.set(text)))
            except (runtimes.FetchError, OSError) as e:
                err = str(e)
                if "DirectX 12 runtime" in runtimes.missing(exe.parent, upscaler):
                    # Without it the game can't use the graphics card (Shader Model 6.6).
                    def stop():
                        self.status.set("Could not download the DirectX 12 runtime.")
                        self.play_btn.configure(state="normal", text="▶   PLAY"); self.play_pulse.start()
                        messagebox.showerror("Play", "The game needs Microsoft's DirectX 12 runtime "
                                             "(vodka\\bin\\D3D12\\D3D12Core.dll), and downloading it failed:\n\n"
                                             f"{err}\n\nCheck your internet (or antivirus) and press PLAY again.")
                    self.root.after(0, stop)
                    return
                self.root.after(0, lambda: self.status.set(
                    f"{err} The game starts anyway, without it; press PLAY again later to retry."))
            self.root.after(0, lambda: start())

        def start():
            log = open(engine["log"], "w")
            try:
                self.proc = subprocess.Popen(cmd, env=env, cwd=str(vodka), stdout=log,
                                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                             creationflags=NO_WINDOW)
            except OSError as e:
                log.close()
                self.status.set(f"Could not start the game: {e}")
                self.play_btn.configure(state="normal", text="▶   PLAY"); self.play_pulse.start()
                return
            self.status.set(f"Starting VODKA {note}. The first start builds shaders: 5 to 15 minutes.")
            threading.Thread(target=self.watch, args=(self.proc, log), daemon=True).start()

        self.status.set("Getting the game ready…")
        threading.Thread(target=prepare, daemon=True).start()

    @staticmethod
    def save_old_log(log):
        """Keeps the previous game log, which the next start overwrites."""
        if log.exists() and log.stat().st_size > 0:
            keep = log.parent / "old-logs"
            keep.mkdir(exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(log.stat().st_mtime))
            shutil.copy2(log, keep / f"play-{stamp}.log")
            old = sorted(keep.glob("play-*.log"))
            for p in old[:-20]:
                p.unlink()

    def watch(self, proc, log):
        code = proc.wait()
        log.close()
        self.stop_server()
        msg = "Game closed." if code == 0 else f"Game stopped with code {code}. See the game log."
        reason = self.last_error() if code != 0 else ""

        def show():
            self.status.set(msg)
            self.play_btn.configure(state="normal", text="▶   PLAY"); self.play_pulse.start()
            if reason and messagebox.askyesno(
                    "The game stopped", f"The game stopped with code {code}. Its last error:\n\n{reason}\n\n"
                    "Open the game log?"):
                self.open_log()
        self.root.after(0, show)

    def last_error(self):
        """The game log's last error line, without colour codes, for the user."""
        import re
        engine = ENGINES[self.engine.get()]
        paths = [engine["log"], RUN_LOG]
        if engine.get("kind") == "bogdy":
            newest = bogdy.newest_log(engine["script"].parent)
            if newest:
                paths.insert(0, newest)
        for path in paths:
            try:
                lines = path.read_text(errors="replace").splitlines()[-400:]
            except OSError:
                continue
            for line in reversed(lines):
                clean = re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
                if re.search(r"\b(ERROR|Error|error:|panicked|failed)\b", clean) and "streamline" not in clean:
                    for needle, hint in KNOWN_ERRORS:
                        if needle in "\n".join(lines):
                            return clean[-500:] + "\n\nWhat to do: " + hint
                    return clean[-500:]
        return ""

    def menyoo_mod(self):
        """The library's Menyoo DX12 with Online co-op, or None (after saying why)."""
        found = [n for n in self.mods() if "menyoo" in n.lower()]
        def mode_of(n):
            try:
                return (LIBRARY / n / "menyooStuff" / "install_mode.txt").read_text().strip()
            except OSError:
                return ""
        online = [n for n in found if mode_of(n) in ("both", "online")]
        if online:
            try:
                clothes.write_hotkeys(LIBRARY / online[0] / "menyooStuff", clothes.current(self.state))
            except OSError:
                pass
            return online[0]
        messagebox.showinfo("Story co-op", "Story co-op needs Menyoo DX12 with Online (co-op). "
                            + ("Your copy is the trainer-only build. " if found else "")
                            + "Click Get mods, find menyoo-dx12 and install it with its Online zip ticked.")
        return None

    def open_clothes(self):
        found = [n for n in self.mods() if "menyoo" in n.lower()]
        if not found:
            messagebox.showinfo("Clothes & hotkeys", "This uses Menyoo DX12. Click Get mods, find "
                                "menyoo-dx12 and install it first.")
            return
        live = ENGINES[self.engine.get()]["mods"] / "menyooStuff"
        stuff = [LIBRARY / n / "menyooStuff" for n in found] + ([live] if live.is_dir() else [])
        clothes.open_window(self, stuff, HOME / "Downloads", self.open_path)

    def install_bogdy(self, then=None):
        """Downloads (or updates) VIctory Bogdy, with the player's OK first."""
        root_ = ENGINES["VIctory Bogdy (AMD)"]["script"].parent
        have = bogdy.installed(root_)
        if not messagebox.askyesno(
                "VIctory Bogdy (AMD)",
                ("Check for a newer VIctory Bogdy engine and download it?" if have else
                 "VIctory Bogdy is a version of VODKA made for AMD Radeon cards (free software, GPL-3.0, "
                 "by victory-bogdy). It isn't downloaded yet: about 160 MB from git.victorybogdy.com, "
                 "checked against the release's SHA-256 list.\n\nDownload it now?")):
            return
        self.play_btn.configure(state="disabled")

        def work():
            try:
                v = bogdy.install(root_, lambda t: self.root.after(0, lambda: self.status.set(t)))
                self.root.after(0, lambda: done(v, ""))
            except bogdy.BogdyError as e:
                self.root.after(0, lambda: done(None, str(e)))

        def done(version, err):
            self.play_btn.configure(state="normal")
            if err:
                self.status.set("VIctory Bogdy was not installed.")
                messagebox.showerror("VIctory Bogdy (AMD)", err)
                return
            self.status.set(f"VIctory Bogdy {version} is ready.")
            if then:
                then()

        threading.Thread(target=work, daemon=True).start()

    def share_story(self):
        """Host mode: serves this PC's save to joining players' launchers."""
        t = together.settings(self.state)
        if self.story_share and (t["mode"] != "host" or not t["story"]):
            self.story_share.stop()
            self.story_share = None
        if t["mode"] == "host" and t["story"] and not self.story_share:
            try:
                self.story_share = together.StoryShare(ENGINES[self.engine.get()]["data"], t["password"], t["name"])
            except OSError as e:
                self.status.set(f"Could not share your story progress (TCP {together.STORY_PORT}): {e}")

    def follow_host_story(self, engine):
        """Join mode: offers to start from the host's latest save."""
        self.status.set("Asking the host's launcher for its story progress…")
        self.root.update()
        info = together.host_story(self.state)
        if not info:
            self.status.set("Couldn't reach the host's launcher for its story progress; "
                            "starting from your own save.")
            return
        if not info.get("has_save"):
            return
        mine = saves.describe(saves.user_dir(engine["data"]))
        if not messagebox.askyesno("Follow the host's story",
                                   f"Start from {info.get('host') or 'the host'}'s story progress: "
                                   f"{info.get('story')}?\n\nYour own save ({mine}) is backed up first "
                                   "(More > Go back to a save backup)."):
            return
        tmp = engine["data"].parent / ".host-save"
        try:
            src = together.fetch_host_save(self.state, tmp)
            saves.load(src, engine["data"])
            self.status.set(f"Loaded the host's story progress: {info.get('story')}. Pick Continue in the game.")
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            messagebox.showerror("Follow the host's story", f"Could not load the host's save: {e}\n\n"
                                 "Starting from your own save.")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def stop_server(self):
        if self.server and self.server.poll() is None:
            self.server.terminate()
            try:
                self.server.wait(5)
            except subprocess.TimeoutExpired:
                self.server.kill()
        self.server = None

    def quit(self):
        if self.proc and self.proc.poll() is None:
            if not messagebox.askyesno("Quit", "The game is still running. Close the launcher anyway?\n"
                                       "(The game keeps running.)"):
                return
        else:
            self.stop_server()
        if self.story_share:
            self.story_share.stop()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    main()
