#!/usr/bin/env python3
"""Generates the xfwm4 window theme, the Plymouth loading screen and the BIOS GRUB theme. Usage: gen_themes.py <assets> <overlay root>"""
import os, sys
from PIL import Image, ImageDraw, ImageFont
A, R = sys.argv[1], sys.argv[2]; F = "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"; FB = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
wm = f"{R}/usr/share/themes/Trident/xfwm4"; os.makedirs(wm, exist_ok=True); H = 32
open(f"{wm}/themerc", "w").write(f"active_text_color=#ffffff\ninactive_text_color=#8a8a88\ntitle_vertical_offset_active=0\ntitle_vertical_offset_inactive=0\nbutton_offset=4\nbutton_spacing=2\nfull_width_title=true\ntitle_shadow_active=false\ntitle_shadow_inactive=false\nshadow_delta_height=4\nshadow_delta_width=0\nshadow_delta_x=0\nshadow_delta_y=2\nshadow_opacity=55\n")
def solid(name, w, h, col): Image.new("RGB", (w, h), col).save(f"{wm}/{name}.png")
for st, bg, edge in (("active", "#0d0d0d", "#6c6c6a"), ("inactive", "#1a1a1a", "#303030")):
    for i in range(1, 6): solid(f"title-{i}-{st}", 8, H, bg)
    for s, w, h in (("left", 2, 8), ("right", 2, 8), ("bottom", 8, 2), ("bottom-left", 2, 2), ("bottom-right", 2, 2)): solid(f"{s}-{st}", w, h, edge)
    for s in ("top-left", "top-right"): solid(f"{s}-{st}", 2, H, bg)
def glyph(kind, col, bg):
    S = 4; im = Image.new("RGB", (H * S, H * S), bg); d = ImageDraw.Draw(im); c = H * S // 2; r = 6 * S; w = int(1.6 * S)
    if kind == "close": d.line((c - r, c - r, c + r, c + r), fill=col, width=w); d.line((c - r, c + r, c + r, c - r), fill=col, width=w)
    elif kind == "hide": d.line((c - r, c + r // 2, c + r, c + r // 2), fill=col, width=w)
    elif kind == "maximize": d.rectangle((c - r, c - r, c + r, c + r), outline=col, width=w)
    elif kind == "maximize-toggled": d.rectangle((c - r + S * 2, c - r, c + r, c + r - S * 2), outline=col, width=w); d.rectangle((c - r, c - r + S * 2, c + r - S * 2, c + r), fill=bg, outline=col, width=w)
    return im.resize((H, H), Image.LANCZOS)
for k in ("close", "hide", "maximize", "maximize-toggled"):
    for st, bg, col in (("active", "#0d0d0d", "#ffffff"), ("inactive", "#1a1a1a", "#7a7a78"), ("prelight", "#b03030" if k == "close" else "#333333", "#ffffff"), ("pressed", "#7c2020" if k == "close" else "#4a4a4a", "#ffffff")):
        glyph(k, col, bg).save(f"{wm}/{k}-{st}.png")
# Plymouth: the same dark background and emblem as Merloader's last frame, so the handover is seamless
p = f"{R}/usr/share/plymouth/themes/trident"; os.makedirs(p, exist_ok=True)
Image.open(f"{A}/background-dark.png").convert("RGB").save(f"{p}/background.png"); E = 230
Image.new("RGBA", (E, E), (0, 0, 0, 0)).save(f"{p}/emblem.png")   # the loading screen is the trident alone now; the script still places this (empty) layer
# The trident is the progress bar: a grey silhouette that fills with white from the bottom up. 181 frames so it glides.
from PIL import ImageDraw
FR = 180
def _fit(name):
    im = Image.open(f"{A}/{name}").convert("RGBA"); k = E / im.height; im = im.resize((max(1, int(im.width * k)), E), Image.LANCZOS)
    c = Image.new("RGBA", (E, E), (0, 0, 0, 0)); c.paste(im, ((E - im.width) // 2, 0), im); return c
_fill, _line = _fit("trident-fill.png"), _fit("trident-outline.png"); _a = _fill.getchannel("A")
for i in range(FR + 1):
    cut = E - round(E * i / FR); m = Image.new("L", (E, E), 0); ImageDraw.Draw(m).rectangle([0, cut, E, E], fill=255)
    al = Image.composite(_a, _a.point(lambda v: v * 56 // 255), m)   # full white below the fill line, faint grey above it
    fr = Image.new("RGBA", (E, E), (245, 245, 241, 0)); fr.putalpha(al); fr = Image.alpha_composite(fr, _line)
    fr.convert("LA").save(f"{p}/ring-{i:03d}.png", optimize=True)   # greys only: half the size in the initramfs
Image.new("RGBA", (2, 2), (0, 0, 0, 0)).save(f"{p}/head.png")
# Shutting down and restarting, as in the design: one line of text with the trident standing in for the w.
def _line_img(parts, name):
    f = ImageFont.truetype(FB, 44); tri = Image.open(f"{A}/trident-small.png").convert("RGBA"); tri = tri.crop(tri.getbbox()); th = 58; tri = tri.resize((max(1, tri.width * th // tri.height), th), Image.LANCZOS)
    ws = [tri.width + 6 if t is None else int(f.getlength(t)) for t in parts]; im = Image.new("RGBA", (sum(ws) + 8, 80), (0, 0, 0, 0)); d = ImageDraw.Draw(im); x = 4
    for t, w in zip(parts, ws):
        if t is None: im.paste(tri, (x + 3, 12), tri)
        else: d.text((x, 12), t, font=f, fill=(255, 255, 255, 255))
        x += w
    im.save(f"{p}/{name}.png")
_line_img(["Mercury is shutting do", None, "n...."], "shutdown"); _line_img([None, " Mercury is restarting...."], "reboot")
open(f"{p}/trident.plymouth", "w").write("[Plymouth Theme]\nName=Trident\nDescription=Mercury 1 Trident loading screen\nModuleName=script\n\n[script]\nImageDir=/usr/share/plymouth/themes/trident\nScriptFile=/usr/share/plymouth/themes/trident/trident.script\n")
open(f"{p}/trident.script", "w").write('''W = Window.GetWidth(); H = Window.GetHeight();
bg = Image("background.png"); s = bg.Scale(W, H); b = Sprite(s); b.SetZ(-10);
k = W / 1920; e = Image("emblem.png"); es = e.Scale(230 * k, 230 * k); m = Sprite(es); x = W / 2 - es.GetWidth() / 2; y = H / 2 - es.GetHeight() / 2; m.SetPosition(x, y, 1);
for (i = 0; i <= 180; i++) { if (i < 10) n = "00" + i; else if (i < 100) n = "0" + i; else n = "" + i; ring[i] = Image("ring-" + n + ".png").Scale(230 * k, 230 * k); }
hi = Image("head.png"); hs = hi.Scale(hi.GetWidth() * k + 0.5, hi.GetHeight() * k + 0.5); h = Sprite(hs); h.SetZ(3);
cx = W / 2; cy = H / 2; rm = 230 * k * 0.48625;
r = Sprite(ring[5]); r.SetPosition(x, y, 2); shown = 5; real = 0; eased = 0.03;
# Never stops and never jumps: it eases toward systemd's real progress when that is ahead, and otherwise keeps
# creeping toward the end, ever more slowly, so a slow drive or a slow service never looks like a freeze.
fun progress(duration, p) { if (p > global.real) global.real = p; }
Plymouth.SetBootProgressFunction(progress);
fun place() {
  a = global.eased * 6.2831853 - 1.5707963;
  h.SetPosition(cx + rm * Math.Cos(a) - hs.GetWidth() / 2, cy + rm * Math.Sin(a) - hs.GetHeight() / 2, 3);
}
fun tick() {
  step = (0.985 - global.eased) * 0.0009;
  if (global.real > global.eased && (global.real - global.eased) * 0.05 > step) step = (global.real - global.eased) * 0.05;
  if (step > 0.006) step = 0.006;
  global.eased = global.eased + step; if (global.eased > 0.985) global.eased = 0.985;
  f = Math.Int(global.eased * 180); if (f > global.shown) { global.shown = f; r.SetImage(ring[f]); }
  place();
}
# Shutting down / restarting: like Windows, a black screen, a ring of dots chasing each other and one line of text.
mode = Plymouth.GetMode();
if (mode == "shutdown" || mode == "reboot") {
  m.SetOpacity(0); r.SetOpacity(0); h.SetOpacity(0);
  blk = Sprite(Image.Text(" ", 0, 0, 0)); Window.SetBackgroundTopColor(0, 0, 0); Window.SetBackgroundBottomColor(0, 0, 0);
  if (mode == "reboot") ti = Image("reboot.png"); else ti = Image("shutdown.png");
  ti = ti.Scale(ti.GetWidth() * k, ti.GetHeight() * k); tl = Sprite(ti); tl.SetPosition(W / 2 - ti.GetWidth() / 2, H / 2 - ti.GetHeight() / 2, 5);
  frame = 0;
  fun spin() {   # the line breathes gently, so the screen is never frozen-looking
    global.frame++; tl.SetOpacity(0.78 + 0.22 * Math.Cos(global.frame / 28));
  }
  Plymouth.SetRefreshFunction(spin);
} else Plymouth.SetRefreshFunction(tick);   # boot: the trident fills as the system loads (this was never hooked up)
place();
fun quit() { global.eased = 1; r.SetImage(ring[180]); place(); }
Plymouth.SetQuitFunction(quit);
fun msg(text) { }
Plymouth.SetMessageFunction(msg);
# Encrypted drives: the password prompt under the emblem (without this callback it would be invisible).
fun dpass(prompt, bullets) {
  t = ""; for (i = 0; i < bullets; i++) t = t + "•";
  pi = Image.Text(prompt, 0.92, 0.92, 0.92); ps = Sprite(pi); ps.SetPosition(W / 2 - pi.GetWidth() / 2, y + 230 * k + 40, 5);
  bi = Image.Text(t + " ", 1, 1, 1); global.bs = Sprite(bi); global.bs.SetPosition(W / 2 - bi.GetWidth() / 2, y + 230 * k + 80, 5);
  global.ps = ps;
}
Plymouth.SetDisplayPasswordFunction(dpass);
fun dnormal() { global.ps = NULL; global.bs = NULL; }
Plymouth.SetDisplayNormalFunction(dnormal);
''')
# BIOS GRUB theme: Merloader's look, within what GRUB's menu can do (no mouse there)
g = f"{R}/usr/lib/mercury/boot/grub-theme"; os.makedirs(g, exist_ok=True)
Image.open(f"{A}/background-blur.png").convert("RGB").resize((1024, 576)).save(f"{g}/background.png", "PNG")
open(f"{g}/theme.txt", "w").write('''desktop-image: "background.png"
title-text: ""
+ boot_menu { left = 3% top = 62% width = 60% height = 24% item_font = "Noto Sans Regular 24" selected_item_font = "Noto Sans Bold 28" item_color = "#bdbdb9" selected_item_color = "#ffffff" item_height = 34 item_spacing = 4 icon_width = 0 icon_height = 0 item_icon_space = 0 }
+ label { left = 3% top = 88% width = 50% height = 8% text = "Welcome to Mercury" font = "Noto Sans Bold 28" color = "#ffffff" }
+ label { left = 45% top = 90% width = 52% height = 6% id = "__timeout__" text = "Selected option auto boots in %d seconds" align = "right" font = "Noto Sans Regular 24" color = "#ffffff" }
+ rectangle { left = 3% top = 85% width = 37% height = 4 color = "#ffffff" }
''')
