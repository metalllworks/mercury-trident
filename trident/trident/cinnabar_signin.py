"""Signing in to (or creating) a Cinnabar account with Cinnabar's own sign-in page, bundled with Quicksilver.
The page talks to Cinnabar's servers itself; Mercury only learns who signed in (id, username, name), never the password or tokens."""
import json, os
from trident.ui import *
PAGE = "/usr/lib/quicksilver/cinnabar/web/mercury-signin.html"

def view(done, signup=False):
    """A WebView showing the page. done({"id", "username", "name"}) runs once the server accepted the sign-in."""
    os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1"); os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")   # no GL needed: WebKit aborted setup on GPUs without it
    gi.require_version("WebKit2", "4.1"); from gi.repository import WebKit2
    ucm = WebKit2.UserContentManager(); ucm.register_script_message_handler("mercury")
    def got(_m, res):
        try: d = json.loads(res.get_js_value().to_string())
        except (ValueError, GLib.Error): return
        if isinstance(d, dict) and d.get("id"): done({k: str(d.get(k) or "")[:200] for k in ("id", "username", "name")})
    ucm.connect("script-message-received::mercury", got)
    v = WebKit2.WebView(web_context=WebKit2.WebContext.new_ephemeral(), user_content_manager=ucm)   # nothing kept on disk: setup runs before any user exists
    def policy(_v, dec, kind):   # the page stays the page: links and redirects never turn this into a browser
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION and not dec.get_navigation_action().get_request().get_uri().startswith("file://" + PAGE): dec.ignore(); return True
        if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION: dec.ignore(); return True
        return False
    v.connect("decide-policy", policy); v.connect("context-menu", lambda *a: True)
    v.load_uri("file://" + PAGE + ("?up" if signup else "")); return v

def save(d, home=None):
    """Who is signed in, for Settings and Quicksilver (owner-only file, no secrets in it)."""
    from mercury.accounts import save_session
    save_session({"id": d["id"], "name": d.get("name") or d.get("username")}, os.path.join(home, ".config/mercury/cinnabar-session.json") if home else None)
