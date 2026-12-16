# Bakes JetBrains Mono Medium into the overlay's glyph file
# (crates/larp-gpu/src/overlay/jetbrains-mono-medium.alpha): printable ASCII,
# each glyph a 12 x 24 unit cell at 4 texels a unit, baseline 18 units down.
# Usage: python3 bake_font.py JetBrainsMono-Medium.otf jetbrains-mono-medium.alpha
import sys
from PIL import Image, ImageDraw, ImageFont
src, out = sys.argv[1], sys.argv[2]
SUB = 4
W, H = 12 * SUB, 24 * SUB
BASE = 18 * SUB
EM = 19 * SUB
font = ImageFont.truetype(src, EM)
data = bytearray()
for code in range(0x20, 0x7F):
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    adv = font.getlength(chr(code))
    d.text(((W - adv) / 2, BASE), chr(code), fill=255, font=font, anchor="ls")
    data += img.tobytes()
open(out, "wb").write(bytes(data))
