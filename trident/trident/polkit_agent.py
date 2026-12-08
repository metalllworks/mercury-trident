"""Mercury's permission prompt: when an app needs to change the system, ask the way Windows does.
It names the app and asks for the password. It never shows the command being run."""
import os, pwd, re, subprocess, sys, threading
from trident.ui import *

HELPERS = ("/usr/lib/polkit-1/polkit-agent-helper-1", "/usr/libexec/polkit-agent-helper-1", "/usr/lib/policykit-1/polkit-agent-helper-1")

NAMES = {"trident-settings": "Settings", "trident-store": "App Store", "trident-installer": "App Installer", "trident-taskmanager": "Task Manager",
         "trident-disks": "Disk Utility", "trident-devices": "Device Manager", "trident-recovery": "Recovery Utility", "trident-security": "Security"}


def app_of(details):
    """The app that asked, by its name in the start menu."""
    pid = details.get("polkit.subject-pid")
    for _ in range(6):
        if not pid or not str(pid).isdigit(): break
        try: env = open(f"/proc/{pid}/environ", "rb").read().split(b"\0")
        except OSError: break
        app = next((e[12:].decode() for e in env if e.startswith(b"TRIDENT_APP=")), None)
        if app:
            if app in NAMES: return NAMES[app], app
            try:
                m = re.search(r"^Name=(.+)$", open(f"/usr/share/applications/{app}.desktop").read(), re.M)
                if m: return m.group(1), app
            except OSError: pass
            return app.replace("trident-", "").replace("-", " ").title(), app
        try: pid = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1]
        except (OSError, IndexError): break
    return "Mercury", None


def person(uid):
    try: p = pwd.getpwuid(uid); return p.pw_name, (p.pw_gecos.split(",")[0] or p.pw_name), uid
    except KeyError: return None


class Check:
    """Checks one password with polkit's own setuid helper, which tells polkitd the answer itself."""
    def __init__(self, user, cookie, password, done):
        self.p, self.done = None, done
        helper = next((h for h in HELPERS if os.path.exists(h)), None)
        if not helper: GLib.idle_add(done, False); return
        self.p = subprocess.Popen([helper, user], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        threading.Thread(target=self.talk, args=(cookie, password), daemon=True).start()

    def talk(self, cookie, password):
        ok = False
        try:
            self.p.stdin.write(cookie + "\n"); self.p.stdin.flush()
            for line in self.p.stdout:
                if line.startswith("PAM_PROMPT_ECHO"): self.p.stdin.write(password + "\n"); self.p.stdin.flush()
                elif line.strip() in ("SUCCESS", "FAILURE"): ok = line.strip() == "SUCCESS"; break
        except (OSError, ValueError): pass
        self.p.wait(); GLib.idle_add(self.done, ok)

    def cancel(self):
        if self.p and self.p.poll() is None: self.p.kill()


class Prompt:
    """One request. Polkit waits until finish() is called."""
    def __init__(self, details, cookie, identities, finish):
        from trident import aquatica as AQ
        self.cookie, self.finish, self.session = cookie, finish, None
        users = [u for u in map(person, identities) if u]
        mine = [u for u in users if u[2] == os.getuid()]
        self.ids = mine + [u for u in users if u not in mine]
        name, app = app_of(details)
        AQ.install()
        w = self.w = Gtk.Window(type=Gtk.WindowType.TOPLEVEL); w.set_decorated(False); w.set_keep_above(True); w.set_skip_taskbar_hint(True)
        w.set_type_hint(Gdk.WindowTypeHint.DIALOG); w.set_resizable(False); w.set_position(Gtk.WindowPosition.CENTER); w.set_title("Permission")
        AQ.glass_window(w, radius=20)
        o = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0); o.get_style_context().add_class("aq-panel"); w.add(o)
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); top.set_border_width(22); o.pack_start(top, False, False, 0)
        hd = Gtk.Label(xalign=0); hd.set_markup("<span size='small' foreground='#a9adb7'>Mercury permission</span>"); top.pack_start(hd, False, False, 0)
        q = Gtk.Label(xalign=0, wrap=True); q.set_max_width_chars(44)
        q.set_markup("<span size='x-large' weight='bold'>Do you want to allow this app to make changes to your computer?</span>"); top.pack_start(q, False, False, 6)
        ar = Gtk.Box(spacing=12); ar.set_margin_top(8)
        ic = Gtk.Image.new_from_icon_name(app or "mercury", Gtk.IconSize.DIALOG); ic.set_pixel_size(40)
        if not app or not Gtk.IconTheme.get_default().has_icon(app): ic.set_from_icon_name("preferences-system", Gtk.IconSize.DIALOG); ic.set_pixel_size(40)
        ar.pack_start(ic, False, False, 0); an = Gtk.Label(xalign=0); an.set_markup(f"<span size='large' weight='bold'>{GLib.markup_escape_text(name)}</span>\n<span size='small' foreground='#a9adb7'>Verified publisher: Mercury Project</span>")
        ar.pack_start(an, False, False, 0); top.pack_start(ar, False, False, 0)
        bot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8); bot.set_border_width(22); bot.get_style_context().add_class("perm-bottom"); o.pack_start(bot, False, False, 0)
        self.who = Gtk.Label(xalign=0, wrap=True); self.who.set_max_width_chars(48); bot.pack_start(self.who, False, False, 0)
        self.pick = None
        if len(self.ids) > 1:
            self.pick = Gtk.ComboBoxText()
            for k, (_i, nm, uid) in enumerate(self.ids): self.pick.append(str(k), nm or "Administrator")
            self.pick.set_active(0); self.pick.connect("changed", lambda *_: self.label()); bot.pack_start(self.pick, False, False, 0)
        self.pw = Gtk.Entry(); self.pw.set_visibility(False); self.pw.set_placeholder_text("Password"); self.pw.set_activates_default(True); bot.pack_start(self.pw, False, False, 0)
        self.err = Gtk.Label(xalign=0, wrap=True); self.err.get_style_context().add_class("perm-error"); bot.pack_start(self.err, False, False, 0)
        row = Gtk.Box(spacing=8, homogeneous=True); row.set_margin_top(6); bot.pack_start(row, False, False, 0)
        self.yes = Gtk.Button(label="Yes"); self.yes.get_style_context().add_class("suggested-action"); self.yes.set_can_default(True)
        no = Gtk.Button(label="No"); row.pack_start(self.yes, True, True, 0); row.pack_start(no, True, True, 0); w.set_default(self.yes)
        self.yes.connect("clicked", lambda *_: self.go()); no.connect("clicked", lambda *_: self.done(False))
        w.connect("key-press-event", lambda _w, ev: (self.done(False), True)[1] if ev.keyval == Gdk.KEY_Escape else False)
        w.connect("delete-event", lambda *_: (self.done(False), True)[1])
        css = Gtk.CssProvider(); css.load_from_data(b".perm-bottom { background: rgba(0,0,0,.28); border-top: 1px solid rgba(255,255,255,.08); } .perm-error { color: #ff6961; }")
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, 900)
        self.label(); w.show_all(); self.err.hide(); w.present(); self.pw.grab_focus()

    def current(self): return self.ids[int(self.pick.get_active_id() or 0) if self.pick else 0]

    def label(self):
        _i, nm, uid = self.current()
        self.who.set_text("Enter your password to continue." if uid == os.getuid() else f"Enter the password for {nm or 'an administrator'} to continue.")

    def go(self):
        if self.session: return
        self.yes.set_sensitive(False); self.err.hide()
        self.session = Check(self.current()[0], self.cookie, self.pw.get_text(), self.completed)

    def completed(self, ok):
        self.session = None
        if ok: self.done(True); return
        self.yes.set_sensitive(True); self.pw.set_text(""); self.pw.grab_focus()
        self.err.set_text("That password isn't right. Try again."); self.err.show()

    def done(self, ok):
        if self.finish is None: return
        if self.session: self.session.cancel(); self.session = None
        f, self.finish = self.finish, None; self.w.destroy(); f(ok)


XML = """<node><interface name="org.freedesktop.PolicyKit1.AuthenticationAgent">
<method name="BeginAuthentication"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="a{ss}" direction="in"/><arg type="s" direction="in"/><arg type="a(sa{sv})" direction="in"/></method>
<method name="CancelAuthentication"><arg type="s" direction="in"/></method></interface></node>"""
PATH = "/org/mercury/PermissionPrompt"
open_prompts = {}


def call(bus, inv, method, args):
    # Speaks polkit's D-Bus protocol directly, so it needs no extra libraries on systems that update in place.
    if method == "CancelAuthentication":
        p = open_prompts.get(args[0])
        if p: p.done(False)
        inv.return_value(None); return
    _action, _msg, _icon, details, cookie, idents = args
    ids = [int(d["uid"]) for kind, d in idents if kind == "unix-user" and "uid" in d]
    if not any(map(person, ids)): inv.return_dbus_error("org.freedesktop.PolicyKit1.Error.Failed", "No user to ask for"); return
    def finish(ok):
        open_prompts.pop(cookie, None)
        if ok: inv.return_value(None)
        else: inv.return_dbus_error("org.freedesktop.PolicyKit1.Error.Cancelled", "The request was declined")
    open_prompts[cookie] = Prompt(details, cookie, ids, finish)


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    bus.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], lambda c, s, p, i, m, args, inv: call(c, inv, m, args.unpack()), None, None)
    m = re.search(r"/session-([^/]+)\.scope", open("/proc/self/cgroup").read())
    sid = m.group(1) if m else os.environ.get("XDG_SESSION_ID", "")
    subject = GLib.Variant("(sa{sv})", ("unix-session", {"session-id": GLib.Variant("s", sid)}))
    try:
        bus.call_sync("org.freedesktop.PolicyKit1", "/org/freedesktop/PolicyKit1/Authority", "org.freedesktop.PolicyKit1.Authority", "RegisterAuthenticationAgent",
                      GLib.Variant.new_tuple(subject, GLib.Variant("s", os.environ.get("LANG", "en_US.UTF-8")), GLib.Variant("s", PATH)), None, Gio.DBusCallFlags.NONE, -1, None)
    except GLib.Error as e:
        print(f"permission prompt: {e.message}", file=sys.stderr); sys.exit(1)
    Gtk.main()


if __name__ == "__main__": main()
