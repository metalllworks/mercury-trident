#!/usr/bin/env python3
"""What's new: shown once after an update or a fresh install. Picture cards, one per new thing; a card opens what it describes."""
from trident.apps.base import *
try: VER = open("/etc/mercury/version").read().strip() or "1"
except OSError: VER = "1"
PERS = ["trident-settings", "--page", "personalization"]
NEWS = [("1.18", [("Taskbar", "Any edge you like", "Left, right, top or bottom.", "video-display", PERS),
                  ("Herminical", "Just say it", "Try: how much disk space do i have.", "utilities-terminal", ["trident-terminal"]),
                  ("Lock screen", "Tips while it's locked", "Plus locking on its own.", "system-lock-screen", ["trident-settings", "--page", "lockscreen"]),
                  ("Start", "SHOW your desks", "Click SHOW in Start.", "view-grid", None),
                  ("Windows", "Maximize fills the screen", "Full screen in one click.", "view-fullscreen", None),
                  ("Memory", "RAM meter", "Memory in use, Excursion included.", "utilities-system-monitor", None)]),
        ("1.17", [("Easier to read", "Clearer dialog text", "Small text stands out on glass.", "preferences-desktop-accessibility", ["trident-settings", "--page", "accessibility"])]),
        ("1.16", [("Moving wallpapers", "Pause when covered", "Saves power behind full windows.", "media-playback-pause", PERS)]),
        ("1.15", [("Personalization", "Wallpaper preview", "See it before you set it.", "preferences-desktop-wallpaper", PERS)]),
        ("1.13", [("Moving wallpapers", "Video wallpapers", "Pick a video as your wallpaper.", "video-x-generic", PERS),
                  ("Devices", "Device Manager", "Find and fix driver problems.", "computer", "trident-devices"),
                  ("Games", "Full screen stays full", "No bars over full-screen apps.", "applications-games", None),
                  ("Glass", "Bars that adapt", "Darker over bright wallpaper.", "preferences-desktop-theme", PERS)]),
        ("1.9", [("Ask anything", "Assistant extensions", "Answers from Claude or GPT.", "system-search", ["trident-settings", "--page", "assistant"])])]
def vkey(v):
    try: return tuple(int(x) for x in v.split("."))
    except ValueError: return (0,)
def cards(ver, n=6):
    """This version's cards first, then earlier releases' until the grid is full; nothing from a newer release."""
    out = []
    for v, items in sorted(NEWS, key=lambda e: vkey(e[0]), reverse=True):
        if vkey(v) <= vkey(ver) or not any(vkey(x) <= vkey(ver) for x, _ in NEWS): out += [(v, *c) for c in items]
    return out[:n]
def main():
    w = window("What's new", 980, 640); card_css(); v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=26); w.add(scrolled(v, h=False))
    v.pack_start(cls(Gtk.Label(label=f"What's new in Mercury {VER}", xalign=0), "st-title"), False, False, 0); v.pack_start(cls(Gtk.Label(label=f"Public Beta {VER}. Click a card to try it. Every shortcut is under Help > Keyboard shortcuts.", xalign=0), "st-sub"), False, False, 0)
    g = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True); v.pack_start(g, False, False, 0)
    for i, (rel, kicker, title, sub, icon, cmd) in enumerate(cards(VER)): g.attach(hero(f"{rel} · {kicker}", title, sub, icon, "#6e7079", (lambda c=cmd: c and launch(c)), 180, tip=title, w=260), i % 3, i // 3, 1, 1)
    b = cls(Gtk.Button(label="Got it"), "st-get"); b.set_halign(Gtk.Align.END); b.connect("clicked", lambda *_: Gtk.main_quit()); v.pack_start(b, False, False, 6); w.show_all(); Gtk.main()
assert [c[0] for c in cards("1.15")] == ["1.15", "1.13", "1.13", "1.13", "1.13", "1.9"] and cards("1.17")[0][0] == "1.17" and cards("1")[0][0] == "1.18" and cards("1.17")[0][0] == "1.17"
if __name__ == "__main__": main()
