#!/usr/bin/env python3
"""Derive clean Mercury assets from the design ZIP. Usage: extract_assets.py <zip-dir> <out-dir>"""
import sys, os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
src, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
L = lambda n: Image.open(os.path.join(src, n)).convert("RGB")
# 1. Every background comes from the owner's clean original, aligned to Homescreen.png (scale 1922x1201, 60px down).
HERE = os.path.dirname(os.path.abspath(__file__))
orig = Image.open(os.path.join(HERE, "../assets/reference/background-original.png")).convert("RGB")
wall = orig.resize((1922, 1201), Image.LANCZOS).crop((0, 60, 1920, 1140))
wall.save(f"{out}/wallpaper.png", optimize=True); wall.save(f"{out}/wallpaper.jpg", quality=93)
# 2. Blurred version for the boot, lock and setup screens, colour-matched to OOBE 7.png.
blur = wall.filter(ImageFilter.GaussianBlur(18))
ref = np.asarray(L("OOBE 7.png"), dtype=np.float32); mask = np.ones(ref.shape[:2], bool)
mask[500:610, 670:1250] = False; mask[980:1050, 870:1050] = False
ba = np.asarray(blur, dtype=np.float32)
gain = ref[mask].mean(axis=0) / ba[mask].mean(axis=0); print("blur colour gain", gain.round(3))
blur = Image.fromarray(np.clip(ba * gain, 0, 255).astype(np.uint8))
blur.save(f"{out}/background-blur.png", optimize=True)
# Dark version: the tint measured from the loading screen.
dark = np.asarray(L("Loading Screen (GUI & Text-Only).png"), dtype=np.float32)
mask = np.ones(dark.shape[:2], bool); mask[400:680, 820:1100] = False
ratio = float(dark[mask].mean() / (np.asarray(blur, dtype=np.float32)[mask].mean() + 1e-6))
print("tint alpha estimate: %.3f" % (1 - ratio))
Image.fromarray((np.asarray(blur, dtype=np.float32) * ratio).astype(np.uint8)).save(f"{out}/background-dark.png", optimize=True)
# 3. Logos from 17.png
s = L("17.png")
def circle_logo(box, name):
    im = s.crop(box).resize((512, 512), Image.LANCZOS).convert("RGBA")
    m = Image.new("L", (2048, 2048), 0); ImageDraw.Draw(m).ellipse((8, 8, 2040, 2040), fill=255)
    im.putalpha(m.resize((512, 512), Image.LANCZOS)); im.save(f"{out}/{name}.png", optimize=True)
circle_logo((31, 107, 245, 321), "logo-ultimate")
circle_logo((31, 353, 245, 567), "logo-pro")
# The owner supplied this exact Home logo; it overrides the crop from 17.png.
Image.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../assets/reference/logo-home-canonical.png")).convert("RGBA").resize((512, 512), Image.LANCZOS).save(f"{out}/logo-home.png", optimize=True)
# bare trident: dark on white -> recover alpha, keep metal gradient
b = s.crop((28, 836, 248, 1080)).convert("RGB")
a = np.asarray(b, dtype=np.float32)
lum = a.mean(axis=2)
alpha = np.clip((250 - lum) / 110.0, 0, 1)
rgb = np.where(alpha[...,None] > 0.02, (a - (1-alpha[...,None])*255) / np.maximum(alpha[...,None], .02), 0)
rgba = np.dstack([np.clip(rgb,0,255), alpha*255]).astype(np.uint8)
t = Image.fromarray(rgba, "RGBA"); t = t.crop(t.getbbox())
t.save(f"{out}/trident-bare.png", optimize=True)
tb = t.copy(); print("trident bbox", tb.size)
# light version for dark panels (matches the Homescreen start button): lift luminance a bit
arr = np.asarray(t, dtype=np.float32).copy(); arr[...,:3] = np.clip(arr[...,:3]*1.35+25, 0, 255)
Image.fromarray(arr.astype(np.uint8), "RGBA").save(f"{out}/trident-light.png", optimize=True)
# 4. Boot emblem as in the loading screen: 75% opaque black disc, gray ring, trident
S = 460
em = Image.new("RGBA", (S*4, S*4), (0,0,0,0)); d = ImageDraw.Draw(em)
d.ellipse((8, 8, S*4-8, S*4-8), fill=(16,16,14,191), outline=(158,158,152,255), width=36)
em = em.resize((S, S), Image.LANCZOS)
tr = t.copy(); h = int(S*0.66); tr = tr.resize((int(tr.width*h/tr.height), h), Image.LANCZOS)
em.alpha_composite(tr, ((S-tr.width)//2, int(S*0.30)))
m = Image.new("L",(S,S),0); ImageDraw.Draw(m).ellipse((2,2,S-2,S-2),fill=255)
em.putalpha(Image.fromarray(np.minimum(np.asarray(em.getchannel("A")), np.asarray(m))))
em.save(f"{out}/emblem.png", optimize=True)
for sz in (16,24,32,48,64,128,256):
    em.resize((sz,sz),Image.LANCZOS).save(f"{out}/mercury-{sz}.png", optimize=True)
print("ok")
