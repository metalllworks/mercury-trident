"""Rebuilds what a person sees across rotated monitors from per-head screendumps: compose3.py out.png h0.png:rot:x:y ..."""
import sys
from PIL import Image
TURN = {"normal": 0, "left": -90, "right": 90, "inverted": 180}
parts = []
for a in sys.argv[2:]:
    f, rot, x, y = a.split(":"); im = Image.open(f).rotate(TURN[rot], expand=True); parts.append((im, int(x), int(y)))
W = max(x + im.width for im, x, y in parts); H = max(y + im.height for im, x, y in parts); c = Image.new("RGB", (W, H), (40, 40, 40))
for im, x, y in parts: c.paste(im, (x, y))
c.thumbnail((2400, 1400)); c.save(sys.argv[1])
