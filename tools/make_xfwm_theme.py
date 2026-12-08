#!/usr/bin/env python3
"""Draws the Trident title bars for xfwm4 (Lightweight mode): grey glass to match the shell, monochrome buttons."""
import os, sys
from PIL import Image, ImageDraw

OUT = sys.argv[1] if len(sys.argv) > 1 else "rootfs/overlay/usr/share/themes/Trident/xfwm4"
H, S = 32, 4  # title bar height; glyph supersampling
BG = {"active": (44, 47, 54), "inactive": (34, 36, 41)}
LINE = {"active": (74, 78, 87), "inactive": (52, 55, 61)}
FG = {"active": (236, 238, 242), "inactive": (140, 144, 152)}
os.makedirs(OUT, exist_ok=True)


def save(name, im): im.save(os.path.join(OUT, name + ".png"))


def bar(state, w=1, h=H):
    im = Image.new("RGBA", (w, h), BG[state] + (255,))
    ImageDraw.Draw(im).line([(0, 0), (w - 1, 0)], fill=LINE[state] + (255,))
    return im


def glyph(kind, state, mode):
    big = Image.new("RGBA", (H * S, H * S), (0, 0, 0, 0)); d = ImageDraw.Draw(big)
    bg = BG[state] + (255,)
    d.rectangle([0, 0, H * S, H * S], fill=bg); d.line([(0, 0), (H * S, 0)], fill=LINE[state] + (255,), width=S)
    if mode in ("prelight", "pressed"):
        c = (70, 74, 83, 255) if mode == "prelight" else (92, 97, 108, 255)
        d.ellipse([5 * S, 5 * S, (H - 5) * S, (H - 5) * S], fill=c)
    fg = FG[state] + (255,); m, a, b = H * S // 2, 11 * S, (H - 11) * S; w = int(1.4 * S)
    if kind == "close": d.line([(a, a), (b, b)], fill=fg, width=w); d.line([(a, b), (b, a)], fill=fg, width=w)
    elif kind == "hide": d.line([(a, m), (b, m)], fill=fg, width=w)
    elif kind == "maximize": d.rectangle([a, a, b, b], outline=fg, width=w)
    elif kind == "maximize-toggled":
        o = 2 * S; d.rectangle([a + o, a, b, b - o], outline=fg, width=w); d.rectangle([a, a + o, b - o, b], fill=bg, outline=fg, width=w)
    return big.resize((H, H), Image.LANCZOS)


for st in ("active", "inactive"):
    for n in range(1, 6): save(f"title-{n}-{st}", bar(st))
    save(f"top-left-{st}", bar(st)); save(f"top-right-{st}", bar(st))
    for p in ("left", "right", "bottom", "bottom-left", "bottom-right"): save(f"{p}-{st}", Image.new("RGBA", (1, 1), LINE[st] + (255,)))
    for k in ("close", "hide", "maximize", "maximize-toggled"):
        save(f"{k}-{st}", glyph(k, st, "normal"))
        if st == "active":
            for mode in ("prelight", "pressed"): save(f"{k}-{mode}", glyph(k, st, mode))
    for k in ("menu", "shade", "stick", "shade-toggled", "stick-toggled"):  # not on the bar, but xfwm4 expects them
        save(f"{k}-{st}", bar(st, H))
        if st == "active":
            for mode in ("prelight", "pressed"): save(f"{k}-{mode}", bar("active", H))
open(os.path.join(OUT, "themerc"), "w").write(
    "button_offset=4\nbutton_spacing=0\nfull_width_title=true\ntitle_horizontal_offset=10\ntitle_vertical_offset_active=0\ntitle_vertical_offset_inactive=0\n"
    "active_text_color=#eceef2\ninactive_text_color=#8c9098\ntitle_shadow_active=false\ntitle_shadow_inactive=false\nshadow_delta_height=0\n")
print("wrote", OUT)
