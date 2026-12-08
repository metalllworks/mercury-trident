"""Herminical's questions on the desktop, for commands run without a terminal (the herminical MCP tool).
  python3 -m trident.ask [--password] "<question>"   prints the answer and exits 0; closed or cancelled exits 1.
Only a real keyboard and mouse can answer: input injected through XTest (xdotool, mercury-control) is ignored,
so a program can't answer a question it caused."""
import os, sys
from trident.ui import *

def real(ev):
    d = ev.get_source_device()
    return d is not None and "XTEST" not in (d.get_name() or "").upper()

def ask(question, password=False):
    from trident import aquatica as AQ
    AQ.install(); yn = question.rstrip().endswith("(yes/no)"); res = {"a": None}
    if yn: question = question.rstrip()[:-len("(yes/no)")].rstrip()
    w = Gtk.Window(type=Gtk.WindowType.TOPLEVEL); w.set_decorated(False); w.set_keep_above(True); w.set_skip_taskbar_hint(True); w.set_urgency_hint(True)
    w.set_type_hint(Gdk.WindowTypeHint.DIALOG); w.set_resizable(False); w.set_position(Gtk.WindowPosition.CENTER); w.set_title("Herminical")
    AQ.glass_window(w, radius=20)
    p = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); p.get_style_context().add_class("aq-panel"); w.add(p)
    o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); o.set_border_width(22); p.pack_start(o, True, True, 0)
    hd = Gtk.Label(xalign=0); hd.set_markup("<span size='small' foreground='#a9adb7'>Herminical needs your answer</span>"); o.pack_start(hd, False, False, 0)
    q = Gtk.Label(label=question, xalign=0, wrap=True); q.set_max_width_chars(48); q.get_style_context().add_class("ask-q"); o.pack_start(q, False, False, 6)
    ctx = os.environ.get("MERCURY_ASK_CONTEXT")
    if ctx:
        c = Gtk.Label(xalign=0, wrap=True); c.set_max_width_chars(56); c.set_selectable(False)
        c.set_markup(f"<span size='small' foreground='#a9adb7'>Asked while running: {GLib.markup_escape_text(ctx[:300])}</span>"); o.pack_start(c, False, False, 0)
    e = None
    if not yn:
        e = Gtk.Entry(); e.set_visibility(not password); e.set_activates_default(True); e.set_placeholder_text("Password" if password else "Your answer"); o.pack_start(e, False, False, 6)
    row = Gtk.Box(spacing=8, homogeneous=True); row.set_margin_top(8); o.pack_start(row, False, False, 0)
    ok = Gtk.Button(label="Yes" if yn else "OK"); ok.get_style_context().add_class("suggested-action"); no = Gtk.Button(label="No" if yn else "Cancel")
    row.pack_start(ok, True, True, 0); row.pack_start(no, True, True, 0)
    def done(a): res["a"] = a; Gtk.main_quit()
    ok.connect("clicked", lambda *_: done("yes" if yn else e.get_text())); no.connect("clicked", lambda *_: done(None))
    if not yn: ok.set_can_default(True); w.set_default(ok)
    for wid in (ok, no) + ((e,) if e else ()):
        wid.connect("event", lambda _w, ev: not real(ev) if ev.type in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.KEY_PRESS, Gdk.EventType.KEY_RELEASE) else False)
    def key(_w, ev):
        if not real(ev): return True
        if ev.keyval == Gdk.KEY_Escape: done(None); return True
        return False
    w.connect("key-press-event", key); w.connect("key-release-event", lambda _w, ev: not real(ev)); w.connect("delete-event", lambda *_: (done(None), True)[1])
    css = Gtk.CssProvider(); css.load_from_data(b".ask-q { font-size: 17px; font-weight: bold; }"); Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 900)
    w.show_all(); w.present(); (e or no).grab_focus()   # No has focus, so a stray Enter never says yes
    Gtk.main(); return res["a"]

def main():
    a = sys.argv[1:]; pw = "--password" in a; a = [x for x in a if x != "--password"]
    if not a: sys.exit("usage: python3 -m trident.ask [--password] <question>")
    r = ask(a[0].replace("[sudo] ", "").strip() if pw else a[0], pw)
    if r is None: sys.exit(1)
    print(r)

if __name__ == "__main__": main()
