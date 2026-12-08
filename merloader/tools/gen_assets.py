#!/usr/bin/env python3
"""Bakes Merloader's images and fonts into C. Usage: gen_assets.py <assets/generated> <NotoSans-Regular> <NotoSans-Bold> <out.c>"""
import sys
from PIL import Image, ImageFont, ImageDraw
gen, reg, bold, out = sys.argv[1:5]
ATLAS_PX = 64
def bytes_c(name, data):
    return f"const unsigned char {name}[{len(data)}] = {{" + ",".join(map(str, data)) + "};\n"
o = ['#include "assets.h"\n']
# Background at half resolution: it is a soft blur, so upscaling is invisible and the binary stays small.
bg = Image.open(f"{gen}/background-blur.png").convert("RGB").resize((960, 540), Image.LANCZOS)
o.append(f"const int bg_w=960, bg_h=540;\n"); o.append(bytes_c("bg_rgb", bg.tobytes()))
# The loading frame is Plymouth's first frame (tools/gen_themes.py): the grey trident with its outline, barely filled,
# so the handover to Plymouth (or a late Plymouth on real GPUs) shows the same picture.
def _fit(name, E=230):
    im = Image.open(f"{gen}/{name}").convert("RGBA"); k = E / im.height; im = im.resize((max(1, int(im.width * k)), E), Image.LANCZOS)
    c = Image.new("RGBA", (E, E), (0, 0, 0, 0)); c.paste(im, ((E - im.width) // 2, 0), im); return c
_fill, _line = _fit("trident-fill.png"), _fit("trident-outline.png"); _a = _fill.getchannel("A"); _cut = 230 - round(230 * 5 / 180)
_m = Image.new("L", (230, 230), 0); ImageDraw.Draw(_m).rectangle([0, _cut, 230, 230], fill=255)
em = Image.new("RGBA", (230, 230), (245, 245, 241, 0)); em.putalpha(Image.composite(_a, _a.point(lambda v: v * 56 // 255), _m)); em = Image.alpha_composite(em, _line)
o.append("const int emblem_w=230, emblem_h=230;\n"); o.append(bytes_c("emblem_rgba", em.tobytes()))
for name, path in (("reg", reg), ("bold", bold)):
    f = ImageFont.truetype(path, ATLAS_PX); asc, desc = f.getmetrics(); H = asc + desc
    fake_bold = name == "bold" and reg == bold  # a one-weight font: thicken it the way the OS does
    glyphs, offs, pix = [], 0, bytearray()
    for c in range(32, 127):
        ch = chr(c); adv = int(round(f.getlength(ch)))
        w = max(adv + 4, 1)
        im = Image.new("L", (w, H), 0); ImageDraw.Draw(im).text((2, 0), ch, font=f, fill=255, stroke_width=1 if fake_bold else 0, stroke_fill=255)
        pix += im.tobytes(); glyphs.append((offs, w, adv)); offs += w * H
    o.append(f"const struct glyph font_{name}_glyphs[95] = {{" + ",".join("{%d,%d,%d}" % g for g in glyphs) + "};\n")
    o.append(f"const int font_{name}_h = {H};\n"); o.append(bytes_c(f"font_{name}_pix", bytes(pix)))
open(out, "w").write("".join(o))
