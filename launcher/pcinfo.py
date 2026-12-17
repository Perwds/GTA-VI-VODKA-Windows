"""Looks at this PC (graphics card, its memory, CPU threads, RAM) and picks the
settings that run VODKA best on it. Works on Linux and on Windows."""

import ctypes
import os
import re
import subprocess
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"
_NO_WINDOW = 0x08000000 if WINDOWS else 0


def _run(cmd, timeout=8):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                             creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout if out.returncode == 0 else ""


def _vendor_of(name):
    n = name.lower()
    if "nvidia" in n or "geforce" in n or "rtx" in n or "gtx" in n:
        return "nvidia"
    if "amd" in n or "radeon" in n or re.search(r"\brx\s*\d", n):
        return "amd"
    if "intel" in n or "arc" in n.split():
        return "intel"
    return "other"


def _nvidia_smi():
    """[(name, vram GB)] from nvidia-smi, if the NVIDIA driver is there."""
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    cards = []
    for line in out.splitlines():
        name, _, mem = line.rpartition(",")
        try:
            cards.append((name.strip(), round(float(mem) / 1024)))
        except ValueError:
            pass
    return cards


def _linux_cards():
    cards = []
    for dev in sorted(Path("/sys/class/drm").glob("card[0-9]*/device")):
        try:
            vendor = (dev / "vendor").read_text().strip()
        except OSError:
            continue
        kind = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}.get(vendor, "other")
        vram = 0
        try:
            vram = round(int((dev / "mem_info_vram_total").read_text()) / 2**30)
        except (OSError, ValueError):
            pass
        name = {"amd": "AMD Radeon", "intel": "Intel graphics", "nvidia": "NVIDIA"}.get(kind, "Graphics card")
        slot = dev.resolve().name
        lspci = _run(["lspci", "-s", slot, "-mm"])
        m = re.findall(r'"([^"]*)"', lspci)
        if len(m) >= 3 and m[2]:
            name = m[2].split("[")[-1].rstrip("]") if "[" in m[2] else m[2]
            if kind == "amd" and "radeon" not in name.lower():
                name = "AMD " + name
        cards.append((name, vram, kind))
    return cards


def _windows_cards():
    script = (
        "$k='HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}';"
        "Get-ChildItem $k -ErrorAction SilentlyContinue | ForEach-Object {"
        " $p = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue;"
        " if ($p.DriverDesc) { $m = $p.'HardwareInformation.qwMemorySize';"
        "  if (-not $m) { $m = $p.'HardwareInformation.MemorySize' };"
        "  if ($m -is [byte[]]) { $m = [BitConverter]::ToUInt32($m, 0) };"
        "  '{0}|{1}' -f $p.DriverDesc, [int64]$m } }")
    out = _run(["powershell", "-NoProfile", "-Command", script], timeout=15)
    cards = []
    for line in out.splitlines():
        name, _, mem = line.strip().rpartition("|")
        if not name:
            continue
        try:
            vram = round(int(mem) / 2**30)
        except ValueError:
            vram = 0
        cards.append((name, vram, _vendor_of(name)))
    return cards


def _ram_gb():
    if WINDOWS:
        class Status(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        s = Status()
        s.dwLength = ctypes.sizeof(Status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)):
            return round(s.ullTotalPhys / 2**30)
        return 0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                return round(int(line.split()[1]) / 2**20)
    except (OSError, ValueError):
        pass
    return 0


def detect():
    """This PC: the strongest graphics card, its memory, CPU threads and RAM."""
    cards = [(n, v, "nvidia") for n, v in _nvidia_smi()]
    cards += _windows_cards() if WINDOWS else _linux_cards()
    # Prefer a real (discrete) card: NVIDIA, then the one with the most memory.
    cards.sort(key=lambda c: (c[2] == "nvidia", c[1]), reverse=True)
    name, vram, vendor = cards[0] if cards else ("Unknown graphics card", 0, "other")
    return {"gpu": name, "vendor": vendor, "vram_gb": vram,
            "threads": os.cpu_count() or 4, "ram_gb": _ram_gb()}


def _gpu_tier(info):
    """3 strong, 2 mid, 1 entry, 0 weak (integrated or very old)."""
    name, vram = info["gpu"].upper(), info["vram_gb"]
    laptop = "LAPTOP" in name or "MOBILE" in name or "MAX-Q" in name
    tier = 0
    if info["vendor"] == "nvidia":
        m = re.search(r"RTX\s*(?:A)?(\d{2})(\d{2})", name)
        if m:
            series, cls = int(m.group(1)), int(m.group(2))
            ti = "TI" in name.split() or " TI" in name or "SUPER" in name
            if cls >= 80 or (cls == 70 and (series >= 40 or ti)):
                tier = 3
            elif cls >= 60:
                tier = 2
            else:
                tier = 1
        elif "GTX" in name and vram >= 6:
            tier = 1
    elif info["vendor"] == "amd":
        m = re.search(r"RX\s*(\d)(\d)(\d)0", name)
        if m:
            gen, cls = int(m.group(1)), int(m.group(2))
            if gen >= 6 and cls >= 8:
                tier = 3
            elif gen >= 6 and cls >= 6 or vram >= 12:
                tier = 2
            elif vram >= 6:
                tier = 1
        elif vram >= 12:
            tier = 2
        elif vram >= 6:
            tier = 1
    elif info["vendor"] == "intel" and "ARC" in name:
        tier = 2 if vram >= 12 else 1
    elif vram >= 8:
        tier = 1
    if laptop and tier > 0:
        tier -= 1
    return tier


GOALS = {"Quality": 1, "Balanced": 0, "Performance": -1, "Max FPS": -2}

# The title's quality levels for each effective tier (0 weakest .. 3 strongest).
# "default" keeps the title's own (its Xbox Series X look).
LEVELS = {
    #                         0           1          2          3
    "directional_shadow_quality": ("low", "medium", "high", "default"),
    "local_shadow_quality": ("low", "low", "medium", "default"),
    "shadow_soft_shadows": ("low", "medium", "high", "default"),
    "global_illumination_quality": ("low", "medium", "high", "default"),
    "lighting_quality": ("medium", "medium", "high", "default"),
    "reflection_quality": ("low", "medium", "high", "default"),
    "mirror_quality": ("low", "low", "medium", "default"),
    "volumetrics_quality": ("low", "low", "medium", "default"),
    "volumetrics_lighting_quality": ("low", "low", "medium", "default"),
    "particle_quality": ("low", "medium", "high", "default"),
    "water_quality": ("low", "medium", "high", "default"),
    "water_simulation_quality": ("low", "medium", "high", "default"),
    "water_lighting_quality": ("low", "medium", "high", "default"),
    "hair_simulation_quality": ("low", "low", "medium", "default"),
    "tessellation": ("low", "medium", "high", "default"),
    "pom_quality": ("low", "medium", "high", "default"),
    "decal_quality": ("low", "medium", "high", "default"),
    "imposter_quality": ("low", "medium", "default", "default"),
    "ssro_sample_count": ("1", "2", "4", "default"),
    "object_detail_distance": ("0.5", "0.75", "1", "default"),
    "vrs_enabled": ("on", "on", "default", "default"),
    "rt_directional_shadows": ("low", "low", "medium", "default"),
    "rt_local_shadows": ("low", "low", "medium", "default"),
    "bvh_quality": ("low", "medium", "high", "default"),
}


def _frame_gen(info, tier):
    """(frame_generation, frame_generator) worth turning on, or ("off", "default").
    DLSS frame generation needs an RTX 40 or 50 card; FSR's works on the rest."""
    name = info["gpu"].upper()
    m = re.search(r"RTX\s*(\d{2})\d{2}", name)
    if info["vendor"] == "nvidia" and m and int(m.group(1)) >= 40:
        return "2x", "dlss"
    if info["vendor"] == "amd" and tier >= 1 and info["vram_gb"] >= 8:
        return "2x", "fsr"
    return "off", "default"


def best_settings(info, goal="Balanced"):
    """settings.ini values, the foliage level, start-up variables for a first
    start (before settings.ini exists) and a one-line summary. `goal` moves
    every choice toward looks (Quality) or speed (Performance, Max FPS)."""
    hw = _gpu_tier(info)
    tier = max(0, min(3, hw + GOALS.get(goal, 0)))
    rtx = info["vendor"] == "nvidia" and "RTX" in info["gpu"].upper()
    vram, ram, threads = info["vram_gb"], info["ram_gb"], info["threads"]
    mode = {3: "quality" if goal == "Quality" and hw >= 3 else "balanced", 2: "performance",
            1: "performance", 0: "ultra performance"}[tier]
    textures = "full" if vram >= 12 else "1 level down" if vram >= 8 else "2 levels down"
    if ram and ram < 16 and textures == "full":
        textures = "1 level down"
    if goal == "Max FPS" and textures == "full" and vram < 16:
        textures = "1 level down"
    draw = {3: "default", 2: "90%", 1: "70%", 0: "50%"}[tier]
    crowd = ("default" if threads >= 12 and tier >= 2 else "75%" if threads >= 8 and tier >= 1 else "50%")
    foliage = {3: "Full", 2: "Less", 1: "Low", 0: "Low"}[tier]
    # Frame generation stays off: turning back on after a teleport it can
    # freeze the card until the game's 30 s watchdog ends the game. It is in
    # Game options for anyone who wants it anyway.
    fg, generator = "off", "default"
    settings = {
        "upscaler": "dlss" if rtx else "fsr",
        "upscaler_mode": mode,
        "texture_detail": textures,
        "reflex": ("boost" if goal == "Max FPS" else "on") if info["vendor"] == "nvidia" else "default",
        "antilag2": "on" if info["vendor"] == "amd" and fg == "off" else "default",
        "frame_rate": "60",
        "frame_generation": fg,
        "frame_generator": generator,
        "draw_scale": draw,
        "crowd_density": crowd,
        "traffic_density": crowd,
        "motion_blur": "default",
    }
    for key, levels in LEVELS.items():
        settings[key] = levels[tier]
    if vram and vram < 8:
        settings["texture_streaming_quality"] = "low"
        settings["hair_gpu_memory_budget"] = "default"
    scale = {"quality": "0.67", "balanced": "0.58", "performance": "0.5", "ultra performance": "0.333"}[mode]
    env = {"LARP_UPSCALER": settings["upscaler"], "LARP_UPSCALER_SCALE": scale, "LARP_FRAME_RATE": "60"}
    if rtx:
        env["LARP_REFLEX"] = settings["reflex"]
    level = ["weak", "entry-level", "mid-range", "strong"][hw]
    looks = ["low", "medium", "high", "full"][tier]
    summary = (f"{info['gpu']} ({vram} GB, {level}), {threads} threads, {ram} GB RAM. Goal {goal}: "
               f"{'DLSS' if rtx else 'FSR'} {mode}"
               + (f" + frame generation {fg}" if fg != "off" else "")
               + f", {looks} effects, "
               f"{'full textures' if textures == 'full' else 'textures ' + textures}, foliage {foliage}")
    return {"settings": settings, "foliage": foliage, "env": env, "summary": summary,
            "tier": tier, "goal": goal}


def fingerprint(info):
    return f"{info['gpu']}|{info['vram_gb']}|{info['threads']}|{info['ram_gb']}"


if __name__ == "__main__":
    i = detect()
    print(i)
    print(best_settings(i)["summary"])
