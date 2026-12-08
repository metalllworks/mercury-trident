#!/usr/bin/env python3
"""hCommander: a mirror of the kernel. A real Mercury Herminical terminal beside live panels read straight from Hermes.
Nothing here is simulated: the panels read /proc/hermes and the kernel, and the prompt runs real commands."""
import os, re
from trident.apps.base import *
from mercury import hermes
PANELS = [("Hermes", lambda: hermes.proc_read("version", "Hermes isn't running on this kernel.\n") + "\n" + hermes.proc_read("stats")), ("Interface", lambda: hermes.proc_read("interface", "Not available.")), ("Modules", lambda: out("lsmod | head -60")), ("Protected", lambda: hermes.proc_read("protected", "Not available.")), ("Kernel log", lambda: out("dmesg --color=never 2>&1 | tail -40")), ("Memory", lambda: out("free -h; grep -E 'Slab|PageTables|VmallocUsed' /proc/meminfo")), ("Devices", lambda: out("lspci -k 2>/dev/null | grep -E '^[0-9a-f]|driver in use' | head -60"))]
def main():
    w = window("hCommander", 1320, 820); p = Gtk.Paned(); w.add(p); v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); st = Gtk.Label(xalign=0, margin=8); v.pack_start(st, False, False, 0)
    t = Term.make(argv=["mercury", "--herminical", "--tier", "hcommander"]); t.connect("child-exited", lambda *_: Gtk.main_quit()); v.pack_start(t, True, True, 0); p.pack1(v, True, False)
    nb = Gtk.Notebook(); nb.set_scrollable(True); views = []
    for n, fn in PANELS:
        tv = Gtk.TextView(); tv.set_monospace(True); tv.set_editable(False); tv.set_left_margin(8); nb.append_page(scrolled(tv), Gtk.Label(label=n)); views.append((tv, fn))
    p.pack2(nb, False, False); p.set_position(800)
    def refresh():
        def rd(): return [fn() for _, fn in views]
        def show(rs):
            for (tv, _), r in zip(views, rs):
                b = tv.get_buffer()
                if b.get_text(b.get_start_iter(), b.get_end_iter(), False) != r: b.set_text(r)
        run_async(rd, show)
        try: st.set_text(f"Hermes {hermes.version()['version']}  |  boot mode {hermes.boot_mode()}  |  privilege here: {hermes.privilege()}")
        except OSError: st.set_text("This session isn't running on Hermes.")
        return True
    refresh(); GLib.timeout_add_seconds(3, refresh); run(w); 
if __name__ == "__main__": main()
