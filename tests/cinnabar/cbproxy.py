"""Local Cinnabar test server (run: python3 tests/cinnabar/cbproxy.py vendor/quicksilver/cinnabar/web; needs the builder VM's PostgREST on :3000 and public.test_login in db cbl): static web/ + /rest/v1 -> PostgREST on :3000 + a stand-in for Supabase auth (HS256 tokens) + a Realtime broadcast relay (no postgres_changes events)."""
import base64, email, email.policy, hashlib, hmac, http.server, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error
WEB = sys.argv[1]; SECRET = b"local-test-secret-local-test-secret-123"; PORT = int(os.environ.get("CB_PORT", 8770)); ME = "http://127.0.0.1:8770"   # extra ports share the :8770 API and relay
STORE = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../out/cbstorage"))
BUCKETS = {"cinnabar": (10 << 20, ("image/",)), "media": (50 << 20, ("video/", "audio/", "image/"))}
b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def jwt(c): h = b64(b'{"alg":"HS256","typ":"JWT"}') + "." + b64(json.dumps(c).encode()); return h + "." + b64(hmac.new(SECRET, h.encode(), hashlib.sha256).digest())
def claims(t):
    try: h, p, s = t.split("."); assert hmac.compare_digest(s, b64(hmac.new(SECRET, f"{h}.{p}".encode(), hashlib.sha256).digest())); return json.loads(base64.urlsafe_b64decode(p + "=="))
    except Exception: return None
def rest(path, method="GET", body=None, headers=None):
    r = urllib.request.Request("http://127.0.0.1:3000" + path, body, headers or {}, method=method)
    try: x = urllib.request.urlopen(r); return x.status, x.headers, x.read()
    except urllib.error.HTTPError as e: return e.code, e.headers, e.read()
def user(uid, email): return {"id": uid, "aud": "authenticated", "role": "authenticated", "email": email, "user_metadata": {"display_name": email.split("@")[0]}, "app_metadata": {"provider": "email"}, "created_at": "2026-01-01T00:00:00Z"}

import struct, threading
SUBS = {}; LOCK = threading.Lock()
def ws_send(conn, data, op=1):
    b = data.encode() if isinstance(data, str) else data; n = len(b)
    h = bytes([0x80 | op]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n))
    with conn["lock"]:
        try: conn["w"].write(h + b); conn["w"].flush()
        except Exception: conn["dead"] = True
def ws_read(r):
    a, b = r.read(2); op = a & 15; n = b & 127
    if n == 126: n = struct.unpack(">H", r.read(2))[0]
    elif n == 127: n = struct.unpack(">Q", r.read(8))[0]
    m = r.read(4) if b & 128 else b"\0\0\0\0"; d = r.read(n)
    return op, bytes(x ^ m[i % 4] for i, x in enumerate(d))
def fanout(topic, event, payload, skip=None):
    msg = json.dumps([None, None, topic, "broadcast", {"type": "broadcast", "event": event, "payload": payload}])
    with LOCK: targets = [c for c in SUBS.get(topic, ()) if c is not skip and not c.get("dead")]
    for c in targets: ws_send(c, msg)
def user_push(d):
    jl, rl, tl, el, ml, enc = d[1:7]; i = 7; f = []
    for n in (jl, rl, tl, el, ml): f.append(d[i:i + n].decode()); i += n
    return f[0] or None, f[1] or None, f[2], f[3], (json.loads(d[i:]) if enc == 1 else None)
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s, *a, **k): super().__init__(*a, directory=WEB, **k)
    def log_message(s, f, *a):
        if "/rest/" in s.path or "/auth/" in s.path: sys.stderr.write(f"{s.command} {s.path[:110]} -> {a[1] if len(a) > 1 else ''}\n")
    def cors(s):
        s.send_header("Access-Control-Allow-Origin", "*"); s.send_header("Access-Control-Allow-Headers", "*"); s.send_header("Access-Control-Allow-Methods", "*"); s.send_header("Access-Control-Expose-Headers", "*")
    def end_headers(s): s.send_header("Cache-Control", "no-store"); super().end_headers()
    def do_OPTIONS(s): s.send_response(204); s.cors(); s.end_headers()
    def out(s, code, body, ctype="application/json", extra=()):
        s.send_response(code); s.cors(); s.send_header("Content-Type", ctype)
        for k, v in extra: s.send_header(k, v)
        s.send_header("Content-Length", str(len(body))); s.end_headers(); s.wfile.write(body)
    def body(s): n = int(s.headers.get("Content-Length") or 0); return s.rfile.read(n) if n else None
    def proxy(s):
        h = {k: v for k, v in s.headers.items() if k.lower() in ("content-type", "prefer", "accept", "range", "range-unit", "accept-profile", "content-profile")}
        a = (s.headers.get("Authorization") or "")[7:]
        if claims(a): h["Authorization"] = "Bearer " + a
        code, rh, b = rest(s.path[len("/rest/v1"):], s.command, s.body(), h)
        s.out(code, b, rh.get("Content-Type", "application/json"), [(k, v) for k, v in rh.items() if k.lower() in ("content-range", "preference-applied")])
    def storage(s):
        """Supabase Storage stand-in: uploads into the caller's own folder, public reads with Range (video seeking), deletes. Quotas are only checked in SQL (db/test/media_test.sql)."""
        p = urllib.parse.unquote(s.path.split("?")[0][len("/storage/v1/object/"):])
        if s.command == "GET" and p.startswith("public/"):
            f = os.path.normpath(os.path.join(STORE, p[7:]))
            if not f.startswith(STORE + os.sep) or not os.path.isfile(f): return s.out(404, b'{"error":"not_found"}')
            size = os.path.getsize(f); ct = open(f + ".ct").read() if os.path.exists(f + ".ct") else "application/octet-stream"
            a, b = 0, size - 1; m = re.match(r"bytes=(\d*)-(\d*)", s.headers.get("Range") or "")
            if m: a, b = (int(m[1]), int(m[2]) if m[2] else size - 1) if m[1] else (size - int(m[2]), size - 1)
            with open(f, "rb") as fh: fh.seek(a); data = fh.read(b - a + 1)
            return s.out(206 if m else 200, data, ct, [("Accept-Ranges", "bytes")] + ([("Content-Range", f"bytes {a}-{b}/{size}")] if m else []))
        c = claims((s.headers.get("Authorization") or "")[7:])
        if not c: return s.out(403, b'{"error":"Unauthorized","message":"sign in first"}')
        if s.command == "DELETE":
            gone = []
            for name in json.loads(s.body() or b"{}").get("prefixes", []):
                f = os.path.normpath(os.path.join(STORE, p.strip("/"), name))
                if name.split("/")[0] == c["sub"] and f.startswith(STORE + os.sep) and os.path.isfile(f): os.remove(f); gone.append({"name": name})
            return s.out(200, json.dumps(gone).encode())
        if s.command not in ("POST", "PUT"): return s.out(405, b"")
        bucket, _, name = p.partition("/"); limit, kinds = BUCKETS.get(bucket, (0, ()))
        raw = s.body() or b""; ct = s.headers.get("Content-Type", "")
        if ct.startswith("multipart/form-data"):
            msg = email.message_from_bytes(b"Content-Type: " + ct.encode() + b"\r\n\r\n" + raw, policy=email.policy.HTTP)
            part = next((x for x in msg.iter_parts() if x.get_filename() is not None), None)   # FormData gives a Blob a filename
            raw, ct = (part.get_payload(decode=True), part.get_content_type()) if part else (b"", "")
        if not limit or name.split("/")[0] != c["sub"] or ".." in name: return s.out(403, b'{"statusCode":"403","error":"Unauthorized","message":"new row violates row-level security policy"}')
        if len(raw) > limit: return s.out(413, b'{"statusCode":"413","error":"Payload too large","message":"The object exceeded the maximum allowed size"}')
        if not ct.startswith(kinds): return s.out(415, json.dumps({"statusCode": "415", "error": "invalid_mime_type", "message": f"mime type {ct} is not supported"}).encode())
        f = os.path.join(STORE, bucket, name); os.makedirs(os.path.dirname(f), exist_ok=True)
        if os.path.exists(f) and s.command == "POST": return s.out(409, b'{"statusCode":"409","error":"Duplicate","message":"The resource already exists"}')
        open(f, "wb").write(raw); open(f + ".ct", "w").write(ct)
        return s.out(200, json.dumps({"Key": f"{bucket}/{name}", "Id": name}).encode())
    def auth(s):
        p = s.path.split("?")[0]; d = json.loads(s.body() or b"{}") if s.command == "POST" else {}
        if p.endswith("/token"):
            code, _, b = rest("/rpc/test_login", "POST", json.dumps({"p_email": d.get("email", ""), "p_password": d.get("password", "")}).encode(), {"Content-Type": "application/json"})
            uid = json.loads(b) if code == 200 else None
            if not uid: return s.out(400, b'{"error":"invalid_grant","error_description":"Invalid login credentials","msg":"Invalid login credentials","code":"invalid_credentials"}')
            exp = int(time.time()) + 3600; t = jwt({"sub": uid, "role": "authenticated", "aud": "authenticated", "email": d["email"].lower(), "exp": exp})
            return s.out(200, json.dumps({"access_token": t, "token_type": "bearer", "expires_in": 3600, "expires_at": exp, "refresh_token": "local", "user": user(uid, d["email"].lower())}).encode())
        c = claims((s.headers.get("Authorization") or "")[7:])
        if p.endswith("/user"):
            if not c: return s.out(401, b'{"msg":"no session"}')
            if s.command == "PUT": return s.out(200, json.dumps(user(c["sub"], c["email"])).encode())
            return s.out(200, json.dumps(user(c["sub"], c["email"])).encode())
        if p.endswith("/logout"): return s.out(204, b"")
        return s.out(404, b'{"msg":"not in the local stand-in"}')
    def ws(s):
        key = s.headers["Sec-WebSocket-Key"]; acc = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        s.send_response(101); s.send_header("Upgrade", "websocket"); s.send_header("Connection", "Upgrade"); s.send_header("Sec-WebSocket-Accept", acc); http.server.BaseHTTPRequestHandler.end_headers(s); s.wfile.flush()
        me = {"w": s.wfile, "lock": threading.Lock(), "topics": {}}; s.close_connection = True
        reply = lambda j, r, t, resp=None: ws_send(me, json.dumps([j, r, t, "phx_reply", {"status": "ok", "response": resp or {}}]))
        try:
            while not me.get("dead"):
                op, d = ws_read(s.rfile)
                if op == 8: break
                if op == 9: ws_send(me, d, 10); continue
                if op == 2 and d and d[0] == 3:
                    j, r, t, ev, pl = user_push(d); fanout(t, ev, pl, me)
                    if r: reply(j, r, t)
                    continue
                if op != 1: continue
                j, r, t, ev, pl = json.loads(d)
                if ev == "phx_join":
                    pcs = [dict(x, id=k + 1) for k, x in enumerate((pl.get("config") or {}).get("postgres_changes") or [])]
                    with LOCK: SUBS.setdefault(t, []).append(me)
                    reply(j, r, t, {"postgres_changes": pcs}); ws_send(me, json.dumps([j, None, t, "system", {"status": "ok", "message": "Subscribed to PostgreSQL", "extension": "postgres_changes", "channel": t.split(":", 1)[-1]}])) if pcs else None
                elif ev == "phx_leave":
                    with LOCK: SUBS[t] = [c for c in SUBS.get(t, []) if c is not me]
                    reply(j, r, t)
                elif ev == "broadcast": fanout(t, pl.get("event"), pl.get("payload"), me); reply(j, r, t) if r else None
                elif r: reply(j, r, t)
        except Exception: pass
        with LOCK:
            for t in SUBS: SUBS[t] = [c for c in SUBS[t] if c is not me]
    def http_broadcast(s):
        for m in json.loads(s.body() or b"{}").get("messages", []): fanout("realtime:" + m["topic"], m.get("event"), m.get("payload"))
        s.out(202, b"{}")
    def route(s):
        if s.path.startswith("/realtime/v1/websocket") and s.headers.get("Upgrade", "").lower() == "websocket": return s.ws()
        if s.path.startswith("/realtime/v1/api/broadcast"): return s.http_broadcast()
        if s.path.startswith("/rest/v1/"): return s.proxy()
        if s.path.startswith("/auth/v1/"): return s.auth()
        if s.path.startswith("/storage/v1/object/"): return s.storage()
        if s.path.startswith(("/storage/", "/realtime/", "/functions/")): return s.out(404, b'{"msg":"not in the local stand-in"}')
        for f, ct in (("lib/cinnabar.js", "text/javascript"), ("games/play/index.html", "text/html")):   # point the pages at this stand-in
            if s.path.split("?")[0].endswith(f):
                t = open(os.path.join(WEB, f)).read().replace("https://ncjpqruadnkcgaenjemb.supabase.co", ME); return s.out(200, t.encode(), ct)
        return super().do_GET() if s.command == "GET" else s.out(405, b"")
    do_GET = do_POST = do_PATCH = do_DELETE = do_PUT = lambda s: s.route()
http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
