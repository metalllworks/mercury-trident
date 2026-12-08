#!/usr/bin/env python3
"""Draws a launcher icon for each Cinnabar app: its hub glyph in white on a red tile, with the Cinnabar mark in the corner.
Docs, Sheets and Slides use their file colours and file glyphs. Writes web/assets/apps/<page>-<size>.png (needs rsvg-convert)."""
import base64, os, re, subprocess, sys
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); WEB = os.path.join(R, "vendor/quicksilver/cinnabar/web")
OUT = os.path.join(WEB, "assets/apps"); os.makedirs(OUT, exist_ok=True)
src = open(os.path.join(WEB, "lib/cinnabar.js")).read() + open(os.path.join(WEB, "hub.js")).read()
GLYPH = dict(re.findall(r'\b([a-z]+): "(M[^"]+)"', src))
APPS = {"calendar": "calendar", "chat": "chat", "classroom": "school", "contacts": "contact", "forms": "form", "forums": "forum",
        "games": "game", "keep": "note", "mail": "mail", "meet": "video", "play": "play", "tasks": "task"}
FILES = {"docs": ("#e2361f", '<path d="M8 10h8M8 13h8M8 16h5"/>'), "sheets": ("#ff7a1a", '<path d="M7.5 10h9v7h-9zM7.5 13.5h9M12 10v7"/>'),
         "slides": ("#f4a83a", '<rect x="7.5" y="10" width="9" height="6.5" rx="1"/>')}
MARK = base64.b64encode(open(os.path.join(WEB, "assets/mark.png"), "rb").read()).decode()

def svg(page):
    if page in FILES:
        c, inner = FILES[page]; top, bottom = c, c
        art = f'<g transform="translate(64 40) scale(16)" fill="none" stroke="#fff" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h8l5 5v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z" stroke-width="1.1"/><path d="M14 3v5h5" stroke-width="1.1"/>{inner}</g>'
    else:
        top, bottom = "#e2361f", "#7a1408"
        art = f'<g transform="translate(88 80) scale(13.5)" fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="{GLYPH[APPS[page]]}"/></g>'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 512 512">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient></defs>
<rect x="24" y="24" width="464" height="464" rx="104" fill="url(#g)"/><rect x="24" y="24" width="464" height="464" rx="104" fill="none" stroke="#000" stroke-opacity=".18" stroke-width="4"/>
{art}<circle cx="392" cy="392" r="66" fill="#1a0b08" stroke="#fff" stroke-opacity=".25" stroke-width="4"/><image x="340" y="340" width="104" height="104" xlink:href="data:image/png;base64,{MARK}"/></svg>'''

pages = sorted(list(APPS) + list(FILES))
for p in pages:
    s = svg(p)
    for n in (192, 512): subprocess.run(["rsvg-convert", "-w", str(n), "-h", str(n), "-o", os.path.join(OUT, f"{p}-{n}.png")], input=s.encode(), check=True)
assert all(os.path.getsize(os.path.join(OUT, f"{p}-512.png")) > 2000 for p in pages)
print(len(pages), "icons in", OUT)
