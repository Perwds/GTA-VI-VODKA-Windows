"""The launcher's motion: a pixel-art city skyline at night by FabinhoSC
(CC0; its water drifting, the tower light blinking), a soft
pulse on the PLAY button, and a fade-in. Plain Tk canvas work, about 30 frames
a second, paused while the window is minimized."""

import math
import random
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import ui

FPS_MS = 33


def _mix(a, b, t):
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _rgb(hexcolor):
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


ASSETS = Path(__file__).resolve().parent / "assets"


class Banner(tk.Canvas):
    """A city skyline at night: FabinhoSC's "Skyline background" pixel art
    (CC0, see assets/CREDITS.txt), drawn at 2x. The skyline sits in the
    middle, the sky, the far buildings and the water reach to the edges, the
    water drifts slowly and the tower's antenna light blinks."""

    SPEED = 5.0  # the water, pixels a second
    ANTENNA = (292, 2)  # its tip in the 2x picture

    def __init__(self, parent, title="GTA VI", subtitle="", height=288):
        super().__init__(parent, height=height, bg="#0a0418", highlightthickness=0, borderwidth=0)
        self.title, self.subtitle = title, subtitle
        self.t = 0.0
        self.w, self.h = 560, height
        self.running = True
        self.water = []  # Filled by _layout; the first tick can come before it.
        self.y0 = 0
        try:
            self.img = {n: tk.PhotoImage(file=str(ASSETS / f"city_{n}.png"), master=self)
                        for n in ("sky", "back", "water", "front")}
        except (tk.TclError, OSError):
            self.img = {}
        self.bind("<Configure>", self._layout)
        self.after(50, self._tick)

    def _layout(self, event=None):
        if event:
            self.w, self.h = max(event.width, 200), max(event.height, 80)
        self.delete("all")
        self.water = []
        if self.img:
            # Shorter than the picture: keep its bottom (skyline and water).
            self.y0 = min(0, self.h - self.img["sky"].height())
            tw = self.img["sky"].width()
            self.x0 = (self.w - tw) // 2  # The skyline's left edge: the other layers line up with it.
            first = -((self.x0 + tw - 1) // tw)
            count = (self.w - self.x0) // tw + 2 - first
            for name in ("sky", "back"):
                for i in range(first, first + count):
                    self.create_image(self.x0 + i * tw, self.y0, image=self.img[name], anchor="nw")
            self.water = [self.create_image(0, self.y0, image=self.img["water"], anchor="nw")
                          for _ in range(count + 1)]
            self.create_image(self.x0, self.y0, image=self.img["front"], anchor="nw")
            ax, ay = self.ANTENNA
            ay += self.y0
            self.light = self.create_rectangle(self.x0 + ax - 2, ay - 2, self.x0 + ax + 4, ay + 4,
                                               fill="#ff2a6d", outline="")
        fam = ui.FAMILY or "TkDefaultFont"
        tx, ty = 24, 36
        for dx, col in ((2, "#120624"), (0, "#ffe9f4")):
            self.create_text(tx + dx, ty + dx, text=self.title, anchor="w", fill=col,
                             font=(fam, 30, "bold italic"))
        self.create_text(tx + 3, ty + 33, text=self.subtitle, anchor="w", fill="#120624",
                         font=(fam, 11, "bold"), tags="subtitle_shadow")
        self.create_text(tx + 2, ty + 32, text=self.subtitle, anchor="w", fill="#ffd3ea",
                         font=(fam, 11, "bold"), tags="subtitle")
        self._frame()

    def set_subtitle(self, text):
        self.subtitle = text
        self.itemconfigure("subtitle", text=text)
        self.itemconfigure("subtitle_shadow", text=text)

    def _tick(self):
        try:
            if not self.winfo_exists():
                return
            visible = self.winfo_toplevel().state() != "iconic"
        except tk.TclError:
            return
        if visible and self.running and self.img:
            self.t += FPS_MS / 1000
            self._frame()
        self.after(FPS_MS, self._tick)

    def _frame(self):
        if not self.img or not self.water:
            return
        tw = self.img["water"].width()
        off = (self.t * self.SPEED) % tw
        start = self.x0 - ((self.x0 + tw - 1) // tw + 1) * tw
        for i, item in enumerate(self.water):
            self.coords(item, round(start + i * tw + off), self.y0)
        # The antenna light: on for 0.6 s, off for 0.9 s.
        self.itemconfigure(self.light, state="normal" if (self.t % 1.5) < 0.6 else "hidden")


class Pulse:
    """Breathes a ttk style's background between two colours (the PLAY button)."""

    def __init__(self, root, style_name, a=ui.ACCENT, b="#ff9fd0", period=2.4):
        self.root, self.name = root, style_name
        self.a, self.b, self.period = _rgb(a), _rgb(b), period
        self.t, self.on = 0.0, True
        self.style = ttk.Style(root)
        root.after(100, self._tick)

    def _tick(self):
        try:
            iconic = self.root.state() == "iconic"
        except tk.TclError:
            return
        if self.on and not iconic:
            self.t += 0.05
            v = 0.5 - 0.5 * math.cos(self.t * math.tau / self.period)
            self.style.configure(self.name, background=_mix(self.a, self.b, v))
        self.root.after(50, self._tick)

    def stop(self):
        self.on = False
        self.style.configure(self.name, background=ui.ACCENT)

    def start(self):
        self.on = True


def fade_in(root, ms=260):
    """Fades the window in where the system supports window opacity."""
    try:
        root.attributes("-alpha", 0.0)
    except tk.TclError:
        return
    steps = 13

    def step(i=1):
        try:
            root.attributes("-alpha", min(1.0, i / steps))
        except tk.TclError:
            return
        if i < steps:
            root.after(ms // steps, step, i + 1)
    root.after(30, step)
