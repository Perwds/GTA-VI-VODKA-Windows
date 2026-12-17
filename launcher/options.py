"""VODKA's own launch options (as in VODKA's launcher), shown in a window and
turned into the start-up variables and arguments larp.exe reads. An option
left at its default sets nothing, so ~/.config/larp/linux.env still applies."""

import tkinter as tk
from tkinter import ttk

import ui

LANGUAGES = ["auto", "en-US", "en-GB", "es-ES", "es-MX", "fr-FR", "de-DE", "it-IT", "pt-BR",
             "pl-PL", "ru-RU", "ja-JP", "ko-KR", "zh-CN", "zh-TW"]
RESOLUTIONS = ["default", "3840x2160", "3440x1440", "2560x1440", "2560x1080", "1920x1200",
               "1920x1080", "1680x1050", "1600x900", "1280x800", "1280x720"]

# (key, label, hint, default, choices or None for on/off, group)
OPTIONS = [
    ("resolution", "Resolution", "Size of the game window.", "default", RESOLUTIONS, "Display"),
    ("console", "Console profile", "Series X draws more detail; Series S runs faster.",
     "series-s", ["series-s", "series-x"], "Display"),
    ("ultrawide", "Ultrawide", "Lets 21:9 screens fill the picture.", False, None, "Display"),
    ("vsync", "V-Sync", "No tearing, a little more input delay.", False, None, "Display"),
    ("allow_tearing", "Allow tearing", "Lowest delay with V-Sync off.", True, None, "Display"),
    ("skip_intro", "Skip intro videos", "Goes straight to the title screen.", True, None, "Game"),
    ("game_language", "Game language", "Auto uses your PC's language.", "auto", LANGUAGES, "Game"),
    ("weather_fix", "Weather fix", "Works around weather that stays stuck.", False, None, "Game"),
    ("frame_generation", "Frame generation", "Extra in-between frames (RTX 40/50, or FSR). Can freeze and "
     "crash the game after a teleport, so it's off by default.", "off", ["off", "2x", "3x", "4x"], "Performance"),
    ("dlss_preset", "DLSS preset", "K is the default; J softer, L/M sharper (newer cards).",
     "default", ["default", "J", "K", "L", "M"], "Performance"),
    ("async_compute", "Async compute", "Faster on most cards; turn off if it flickers.", True, None, "Performance"),
    ("subrender_workers", "Render threads", "More helps CPUs with many cores.", "8",
     ["2", "4", "6", "8", "12", "16"], "Performance"),
    ("shader_save_wait", "Shader saving when closing", "Seconds the game keeps saving new shaders as it "
     "closes (it stops as soon as they're saved). Longer: fewer rebuilt next start.", "15",
     ["2", "5", "10", "15", "30", "60"], "Performance"),
    ("lazy_pipelines", "Build shaders while playing", "Starts sooner, stutters at first.", False, None, "Performance"),
    ("perf_overlay", "Performance panel (F9)", "FPS and frame times in the corner.", False, None, "Performance"),
    ("hide_pipeline_banner", "Hide shader banner", "Hides the 'building shaders' note.", False, None, "Performance"),
    ("gpu_crash_diagnostics", "GPU crash details", "Logs more when the game crashes. Slower.", False, None, "Performance"),
    ("ds_input", "PlayStation controller", "How a DualSense is read.", "auto", ["auto", "native", "sdl"], "Controller"),
    ("ds_triggers", "Adaptive triggers", "DualSense trigger resistance.", True, None, "Controller"),
    ("ds_trigger_strength", "Trigger strength", "", "strong", ["strong", "medium", "weak", "off"], "Controller"),
    ("ds_haptics", "Haptics", "DualSense rumble.", True, None, "Controller"),
    ("ds_lightbar", "Light bar", "Dynamic follows the game.", "dynamic",
     ["dynamic", "blue", "red", "amber", "magenta", "white", "off"], "Controller"),
]
DEFAULTS = {k: d for k, _, _, d, _, _ in OPTIONS}


def current(state):
    saved = state.get("options") or {}
    return {k: saved.get(k, d) for k, d in DEFAULTS.items()}


def env_and_args(state):
    """(start-up variables, larp.exe arguments before `--`, game arguments)."""
    o = current(state)
    env = {}
    if o["resolution"] != "default":
        env["LARP_RESOLUTION"] = o["resolution"]
    if o["ultrawide"]:
        env["LARP_ULTRAWIDE"] = "1"
    if o["vsync"]:
        env["LARP_VSYNC"] = "1"
    if not o["allow_tearing"]:
        env["LARP_NO_TEARING"] = "1"
    if o["game_language"] != "auto":
        env["LARP_GAME_LANGUAGE"] = o["game_language"]
    if o["weather_fix"]:
        env["LARP_WEATHER_FIX"] = "1"
    if o["dlss_preset"] != "default":
        env["LARP_DLSS_PRESET"] = o["dlss_preset"]
    if not o["async_compute"]:
        env["LARP_ASYNC_COMPUTE"] = "0"
    if o["subrender_workers"] != DEFAULTS["subrender_workers"]:
        env["LARP_SUBRENDER_WORKERS"] = o["subrender_workers"]
    env["LARP_PIPELINE_SAVE_WAIT_S"] = o["shader_save_wait"]
    # Always set: the start scripts would otherwise turn it on (2x on NVIDIA).
    env["LARP_FRAME_GENERATION"] = o["frame_generation"]
    if o["lazy_pipelines"]:
        env["LARP_LAZY_PIPELINES"] = "1"
    env["LARP_PERF_OVERLAY"] = "1" if o["perf_overlay"] else "0"
    if o["hide_pipeline_banner"]:
        env["LARP_HIDE_PIPELINE_BANNER"] = "1"
    if o["gpu_crash_diagnostics"]:
        env["LARP_D3D12_DRED"] = "1"
    if o["ds_input"] == "native":
        env.update(LARP_DUALSENSE="native", LARP_DS_SDL="0")
    elif o["ds_input"] == "sdl":
        env.update(LARP_DUALSENSE="auto", LARP_DS_SDL="1")
    if not o["ds_triggers"]:
        env["LARP_DS_TRIGGERS"] = "0"
    if not o["ds_haptics"]:
        env["LARP_DS_HAPTICS"] = "0"
    if o["ds_trigger_strength"] != "strong":
        env["LARP_DS_TRIGGER_STRENGTH"] = o["ds_trigger_strength"]
    if o["ds_lightbar"] != "dynamic":
        env["LARP_DS_LIGHTBAR"] = o["ds_lightbar"]
    larp_args = ["--console", o["console"]]
    game_args = ["-skipToIIS"] if o["skip_intro"] else []
    return env, larp_args, game_args


def open_window(app):
    """The Game options window. Saves into the launcher's state on Save."""
    win, body = ui.dialog(app.root, "Game options")
    ttk.Label(body, text="Game options", style="Title.TLabel").pack(anchor="w")
    ttk.Label(body, text="VODKA's start-up options. They apply the next time the game starts.",
              style="Small.TLabel").pack(anchor="w", pady=(0, 10))
    values = current(app.state)
    hints = app.root.winfo_screenheight() >= 1000  # A small screen: no room for them.
    vars_ = {}
    cols = ttk.Frame(body)
    cols.pack(fill="both", expand=True)
    groups = {}
    for n, g in enumerate(["Display", "Game", "Performance", "Controller"]):
        frame = ttk.Frame(cols, padding=(0, 0, 24, 0))
        frame.grid(row=0 if g in ("Display", "Performance") else 1, column=0 if g in ("Display", "Game") else 1,
                   sticky="nw", pady=(0, 12))
        ttk.Label(frame, text=g, style="Heading.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        groups[g] = frame
    for key, label, hint, default, choices, group in OPTIONS:
        frame = groups[group]
        row = frame.grid_size()[1]
        if choices is None:
            var = tk.BooleanVar(value=bool(values[key]))
            ttk.Checkbutton(frame, text=label, variable=var).grid(row=row, column=0, columnspan=2, sticky="w", pady=2)
        else:
            var = tk.StringVar(value=str(values[key]))
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=2, padx=(0, 10))
            ttk.Combobox(frame, textvariable=var, values=choices, state="readonly", width=12).grid(
                row=row, column=1, sticky="w", pady=2)
        if hint and hints:
            ttk.Label(frame, text=hint, style="Small.TLabel").grid(row=row + 1, column=0, columnspan=2,
                                                                   sticky="w", pady=(0, 4))
        vars_[key] = var

    def save():
        app.state["options"] = {k: v.get() for k, v in vars_.items()}
        app.remember()
        app.status.set("Game options saved. They apply the next time the game starts.")
        win.destroy()

    def reset():
        for k, v in vars_.items():
            v.set(DEFAULTS[k])

    bar = ttk.Frame(body)
    bar.pack(fill="x", pady=(8, 0))
    ttk.Button(bar, text="Save", style="Accent.TButton", command=save).pack(side="right")
    ttk.Button(bar, text="Cancel", command=win.destroy).pack(side="right", padx=8)
    ttk.Button(bar, text="Reset to defaults", command=reset).pack(side="left")
    return win
