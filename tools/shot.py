#!/usr/bin/env python3
"""Renders a Trident screen under Xvfb and saves it, for comparing against the design references.
   shot.py <out.png> <what> ; what is like oobe:s1_welcome or greeter. Disk data on the storage screen is a fixture."""
import json, os, sys
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib
out, what = sys.argv[1], sys.argv[2]
FIX = [dict(name="sda", path="/dev/sda", size=2000398934016, model="WD2003FZEX", vendor="WDC", serial="WD-1234", wwn="", tran="sata", rota=True, removable=False, pttype="gpt", ptuuid="a", by_id=["/dev/disk/by-id/ata-WD"], mounted=[], blocked=None, free=[dict(start=1000000000000, end=2000398934015, size=1000398934016)],
            parts=[dict(name="sda1", path="/dev/sda1", size=1000000000000, fstype="ntfs", label="Data", uuid="u", parttype="", parttypename="", start=2048, mounted=[], os="Windows", used=None, avail=None, is_esp=False)], fingerprint={}),
       dict(name="sdb", path="/dev/sdb", size=240057409536, model="Burst Elite 240GB", vendor="Patriot", serial="P-99", wwn="", tran="sata", rota=False, removable=False, pttype=None, ptuuid=None, by_id=[], parts=[], mounted=[], blocked=None, free=[], fingerprint={})]
def capture():
    r = Gdk.get_default_root_window(); pb = Gdk.pixbuf_get_from_window(r, 0, 0, r.get_width(), r.get_height()); pb.savev(out, "png", [], []); Gtk.main_quit(); return False
kind, _, step = what.partition(":")
if kind == "oobe":
    from trident import oobe
    oobe.online = lambda: False
    w = oobe.Setup.__new__(oobe.Setup); oobe.Setup.__init__(w, "live"); w.show_all()
    if step == "s3": w.sel_disk, w.sel_mode, w.sel_region = "sda", "free", 1000000000000; w._draw_storage(FIX)
    elif step == "install": w.confirm_entry = type("E", (), {"get_text": lambda s: "X"})(); w.page(dark=True, info=False); w.i_pct = None; oobe.threading.Thread = lambda *a, **k: type("T", (), {"start": lambda s: None})(); w.sel_disk, w.sel_mode, w.sel_region = "sda", "wipe", None; w.start_install("X"); w.t0 -= 180; w._progress(45, "Copying Mercury onto the drive")
    elif step == "summary":
        w.sel_disk, w.sel_mode, w.sel_region = "sdb", "wipe", None; import sys as S; sys.path.insert(0, "/repo/installer"); import mercury_install as I; [d.update(fingerprint=I.fingerprint(d)) for d in FIX]; p = I.make_plan(FIX, "sdb", "wipe", edition="Mercury 1 Ultimate"); w._draw_summary(I.format_plan(p) + "\nTo continue, type exactly: " + p["confirm_text"] + "\n")
    elif step == "s6_apps": oobe.threading.Thread = lambda *a, **k: type("T", (), {"start": lambda s: None})(); w.s6_apps(); w.t0 -= 150; w._apps_progress(45, "Adding the Flathub app catalog")
    elif step == "local": w.offline_check = lambda: True; w.local_account()
    elif step == "info": w.s1_welcome(); [c for c in w.stage.fixed.get_children()]; from trident import ui; w.page(); t = ui.device_info_panel(w.stage, w.S); t(); w.put(w.T("Welcome to your new Mercury device.", 66, bold=True), 46, 858)
    else: getattr(w, step)()
elif kind == "wsod":
    from trident import wsod; import argparse
    a = argparse.Namespace(severity="High — Runtime failure", exit_code="FAILED_RUNTIME_INSTALL", code="Y648MF", detail="", summary="Mercury hit a problem it couldn't recover from, so it's going to restart safely.", files="safe", seconds=120, recover="reinstall the Hermes runtime", then="true", dismissable=False, log_cmd=None); w = wsod.WSOD(a); w.show_all()
elif kind == "greeter":
    gi.require_version("LightDM", "1"); from trident import greeter; w = greeter.Greeter(); w.show_all()
    if step == "info":
        pass
GLib.timeout_add(float(os.environ.get("SHOT_DELAY", 1.2)) * 1000 if False else 1400, capture); Gtk.main()
