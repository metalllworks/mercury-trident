#!/usr/bin/env python3
"""Terminal: Mercury Herminical by default. Linux commands run with linux: in front, or type linux for a bash session."""
import json, os, sys
from trident.apps.base import *
CONF = os.path.expanduser("~/.config/mercury/terminal.json")
def settings():
    try: return json.load(open(CONF))
    except (OSError, ValueError): return {}
def main():
    ex = sys.argv[sys.argv.index("--exec") + 1:] if "--exec" in sys.argv else None   # one program, for Herminical commands that need a terminal
    w = window("Herminical", 980, 620); t = Term.make(argv=ex or __import__("shlex").split(settings().get("shell", "mercury --herminical --tier terminal")), font=settings().get("font")); t.connect("child-exited", lambda *_: Gtk.main_quit()); w.add(t)
    if not ex and "--run" in sys.argv[1:-1]:   # Spotlight: open with a Mercury command already typed and run
        cmd = sys.argv[sys.argv.index("--run") + 1]; GLib.timeout_add(700, lambda: (t.feed_child((cmd + "\n").encode()), False)[1])
    run(w)
def settings_app():
    """Terminal Settings: real font and shell choices, used by Terminal and cCommander."""
    w = window("Terminal Settings", 560, 240); g = Gtk.Grid(row_spacing=12, column_spacing=12, margin=20); w.add(g); s = settings(); f = Gtk.FontButton(); f.set_font(s.get("font", "Noto Sans Mono 12")); sh_ = Gtk.Entry(); sh_.set_text(s.get("shell", "mercury --herminical --tier terminal"))
    g.attach(Gtk.Label(label="Font", xalign=0), 0, 0, 1, 1); g.attach(f, 1, 0, 1, 1); g.attach(Gtk.Label(label="Terminal language", xalign=0), 0, 1, 1, 1); g.attach(sh_, 1, 1, 1, 1); b = Gtk.Button(label="Save")
    def save(_):
        os.makedirs(os.path.dirname(CONF), exist_ok=True); json.dump({"font": f.get_font(), "shell": sh_.get_text().strip() or "mercury --herminical --tier terminal"}, open(CONF, "w"))
        info(w, "Saved", "New terminal windows will use these settings.")
    b.connect("clicked", save); g.attach(b, 1, 2, 1, 1); run(w)
if __name__ == "__main__": main()
