#!/usr/bin/env python3
"""The White Screen of Death for failures Hermes survives, and the report screen after a kernel panic.
It shows the real failure, counts down live, and only says files are safe when that's actually known."""
import argparse, datetime, glob, hashlib, json, os, shutil, subprocess, sys
from trident.ui import *
def code_for(s):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; h = 2166136261
    for c in s.encode(): h = ((h ^ c) * 16777619) & 0xffffffff
    out = ""
    for _ in range(6): out += alphabet[h & 31]; h = ((h >> 5) | (h << 27)) & 0xffffffff
    return out
def usb_targets():
    out = []
    try: d = json.loads(subprocess.run(["lsblk", "-J", "-o", "PATH,TRAN,RM,MOUNTPOINTS,TYPE,FSTYPE"], capture_output=True, text=True).stdout)
    except ValueError: return out
    for b in d["blockdevices"]:
        if b.get("tran") == "usb" or b.get("rm"):
            for c in b.get("children") or []:
                if c.get("fstype"): out.append(c)
    return out
class WSOD(Gtk.Window):
    def __init__(self, a):
        super().__init__(); self.a = a; self.W, self.H, self.S = screen_scale(); self.set_default_size(self.W, self.H); self.fullscreen(); self.set_decorated(False); self.set_keep_above(True); self.left = a.seconds; self.err = a.code or code_for(a.exit_code + a.detail)
        o = Gtk.Overlay(); bg = Gtk.DrawingArea(); bg.connect("draw", lambda w, cr: (cr.set_source_rgb(1, 1, 1), cr.paint())[1] and False); o.add(bg); self.f = Gtk.Fixed(); o.add_overlay(self.f); self.add(o); S = self.S
        K = lambda s, sz, **k: text(s, sz, S=S, color="black", **k); self.put(K("Well, this is embarrassing.", 66, bold=True), 38, 58)
        files = {"safe": "Your files are not affected.", "unknown": "Anything that wasn't saved may be lost."}[a.files]
        self.put(K(f"{a.summary} {files}", 33, width=1800), 38, 140); self.put(K(">:(", 205, bold=True), 34, 195)
        self.put(K("What happened:", 42, bold=True), 347, 240); self.put(K(f"Severity: <b>{markup_escape(a.severity)}</b>", 42, markup=True), 347, 303); self.put(K(f"Exit Code: {a.exit_code}", 42), 347, 366); self.put(K(f"Error Code: {self.err}", 42), 347, 429)
        if a.detail: self.put(K(f"Runtime failure: {a.detail}", 26, width=1500), 347, 490)
        self.put(K("What happens now:", 42, bold=True), 40, 560); self.count = K("", 42, width=1700); self.put(self.count, 40, 620); self.put(K("Want to help?", 42, bold=True), 40, 760); self.help = K("Press R to save a bug report to your USB drive and send it to us — this crash is exactly what we need to hear about.", 42, width=1800); self.put(self.help, 40, 820)
        self.connect("key-press-event", self.key); GLib.timeout_add_seconds(1, self.tick); self.render()
    def put(self, w, x, y): self.f.put(w, int(x * self.S), int(y * self.S))
    def render(self):
        m, s = divmod(max(self.left, 0), 60); t = (f"{m} minute{'s' if m != 1 else ''}" if m else "") + (" " if m and s else "") + (f"{s} second{'s' if s != 1 else ''}" if s or not m else "")
        self.count.set_markup(f'<span font_family="Mercury UI" font_size="{int(42 * self.S * pt() * 1024)}" foreground="black">Mercury will restart in {t}. If it can\'t restart, it will boot into Recovery Mode, where you can {markup_escape(self.a.recover)} without losing your files.</span>')
    def tick(self):
        self.left -= 1; self.render()
        if self.left <= 0: subprocess.Popen(self.a.then.split()); Gtk.main_quit(); return False
        return True
    def key(self, w, e):
        if e.keyval in (Gdk.KEY_r, Gdk.KEY_R): self.save_report()
        elif e.keyval == Gdk.KEY_Escape and self.a.dismissable: Gtk.main_quit()
        return True
    def set_help(self, m): self.help.set_markup(f'<span font_family="Mercury UI" font_size="{int(42 * self.S * pt() * 1024)}" foreground="black">{markup_escape(m)}</span>')
    def save_report(self):
        rep = f"Mercury crash report\nTime: {datetime.datetime.now().isoformat()}\nSeverity: {self.a.severity}\nExit code: {self.a.exit_code}\nError code: {self.err}\nDetail: {self.a.detail}\n\n"
        for label, cmd in (("Kernel", "uname -a; cat /proc/hermes/version"), ("Crash record", self.a.log_cmd or "true"), ("Journal (errors)", "journalctl -b -p err -n 200 --no-pager 2>/dev/null"), ("Hardware", "lspci -nn 2>/dev/null")):
            rep += f"--- {label} ---\n" + subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout + "\n"
        name = f"mercury-crash-{self.err}-{datetime.datetime.now():%Y%m%d-%H%M%S}.txt"; ts = usb_targets()
        if not ts:
            fb = os.path.expanduser(f"~/{name}"); 
            try: open(fb, "w").write(rep); self.set_help(f"No USB drive was found, so the report was saved to {fb}. Plug one in and press R to copy it there too.")
            except OSError: self.set_help("No USB drive was found. Plug one in and press R again.")
            return
        for c in ts:
            mp = next((m for m in (c.get("mountpoints") or []) if m), None)
            if not mp:
                r = subprocess.run(["udisksctl", "mount", "-b", c["path"]], capture_output=True, text=True); mm = re.search(r" at (.+?)\.?$", r.stdout.strip()) if r.returncode == 0 else None; mp = mm.group(1) if mm else None
            if mp:
                try: open(os.path.join(mp, name), "w").write(rep); subprocess.run(["sync"]); self.set_help(f"Bug report saved to your USB drive as {name}. Thanks!"); return
                except OSError: continue
        self.set_help("The USB drive couldn't be written to. Try another one and press R again.")
import re
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--severity", default="High — Runtime failure"); ap.add_argument("--exit-code", default="FAILED_RUNTIME"); ap.add_argument("--code"); ap.add_argument("--detail", default=""); ap.add_argument("--summary", default="Mercury hit a problem it couldn't recover from, so it's going to restart safely."); ap.add_argument("--files", choices=("safe", "unknown"), default="unknown"); ap.add_argument("--seconds", type=int, default=120); ap.add_argument("--recover", default="reinstall the Hermes runtime"); ap.add_argument("--then", default="systemctl reboot"); ap.add_argument("--dismissable", action="store_true"); ap.add_argument("--log-cmd")
    a = ap.parse_args(); w = WSOD(a); w.show_all(); Gtk.main()
if __name__ == "__main__": main()
