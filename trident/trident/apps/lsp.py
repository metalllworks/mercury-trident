"""Language Server Protocol client for Metallitor: the same servers VS Code uses give completion, go to definition,
errors as you type, rename and formatting. One server per language per project folder; nothing starts unless installed."""
import json, os, shutil, subprocess, threading, urllib.parse
from gi.repository import GLib

# GtkSourceView language id -> (LSP language id, server command)
SERVERS = {"python3": ("python", ["pylsp"]), "python": ("python", ["pylsp"]), "c": ("c", ["clangd"]), "cpp": ("cpp", ["clangd"]), "chdr": ("c", ["clangd"]), "cpphdr": ("cpp", ["clangd"]),
           "rust": ("rust", ["rust-analyzer"]), "go": ("go", ["gopls"]), "js": ("javascript", ["typescript-language-server", "--stdio"]),
           "typescript": ("typescript", ["typescript-language-server", "--stdio"]), "sh": ("shellscript", ["bash-language-server", "start"]),
           "java": ("java", ["jdtls"]), "csharp": ("csharp", ["csharp-ls"]), "lua": ("lua", ["lua-language-server"]), "php": ("php", ["phpactor", "language-server"])}

def uri(path): return "file://" + urllib.parse.quote(os.path.abspath(path))
def path_of(u): return urllib.parse.unquote(urllib.parse.urlparse(u).path)

class Server:
    def __init__(self, cmd, root, on_diag):
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=root)
        self.n = 0; self.wait = {}; self.on_diag = on_diag; self.ready = False; self.queue = []; self.versions = {}
        threading.Thread(target=self.reader, daemon=True).start()
        self.request("initialize", {"processId": os.getpid(), "rootUri": uri(root), "workspaceFolders": [{"uri": uri(root), "name": os.path.basename(root)}],
                                    "capabilities": {"textDocument": {"completion": {"completionItem": {"snippetSupport": False, "documentationFormat": ["plaintext"]}},
                                                                      "publishDiagnostics": {}, "definition": {}, "rename": {}, "formatting": {}, "hover": {"contentFormat": ["plaintext"]},
                                                                      "synchronization": {"didSave": True}}, "workspace": {"workspaceEdit": {"documentChanges": True}}}}, self.inited)
    def inited(self, _):
        self.notify("initialized", {}); self.ready = True
        for m, p in self.queue: self.notify(m, p)
        self.queue = []
    def send(self, msg):
        body = json.dumps(msg).encode()
        try: self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body); self.p.stdin.flush()
        except (OSError, ValueError): pass
    def request(self, method, params, cb):
        self.n += 1; self.wait[self.n] = cb; self.send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params})
    def notify(self, method, params):
        if not self.ready and method != "initialized": self.queue.append((method, params)); return
        self.send({"jsonrpc": "2.0", "method": method, "params": params})
    def reader(self):
        f = self.p.stdout
        while True:
            size = None
            while True:
                line = f.readline()
                if not line: return
                if line in (b"\r\n", b"\n"): break
                if line.lower().startswith(b"content-length:"): size = int(line.split(b":")[1])
            if size is None: continue
            try: msg = json.loads(f.read(size))
            except ValueError: continue
            GLib.idle_add(self.dispatch, msg)
    def dispatch(self, msg):
        if "id" in msg and ("result" in msg or "error" in msg) and msg["id"] in self.wait:
            cb = self.wait.pop(msg["id"]); cb(msg.get("result"))
        elif msg.get("method") == "textDocument/publishDiagnostics": self.on_diag(path_of(msg["params"]["uri"]), msg["params"]["diagnostics"])
        elif "id" in msg and "method" in msg: self.send({"jsonrpc": "2.0", "id": msg["id"], "result": None})   # server asks (e.g. workDoneProgress/create): accept
        return False
    def open(self, path, lang, text):
        self.versions[path] = 1; self.notify("textDocument/didOpen", {"textDocument": {"uri": uri(path), "languageId": lang, "version": 1, "text": text}})
    def change(self, path, text):
        self.versions[path] = self.versions.get(path, 1) + 1
        self.notify("textDocument/didChange", {"textDocument": {"uri": uri(path), "version": self.versions[path]}, "contentChanges": [{"text": text}]})
    def save(self, path): self.notify("textDocument/didSave", {"textDocument": {"uri": uri(path)}})
    def close(self, path): self.notify("textDocument/didClose", {"textDocument": {"uri": uri(path)}})
    def at(self, path, line, col): return {"textDocument": {"uri": uri(path)}, "position": {"line": line, "character": col}}
    def stop(self):
        try: self.request("shutdown", None, lambda _: (self.notify("exit", None), self.p.terminate())); GLib.timeout_add(1500, lambda: (self.p.kill(), False)[1])
        except Exception: self.p.kill()

class Manager:
    """One server per (command, project folder)."""
    def __init__(self, on_diag): self.servers = {}; self.on_diag = on_diag
    def for_lang(self, src_lang_id, root):
        spec = SERVERS.get(src_lang_id or "")
        if not spec or not shutil.which(spec[1][0]): return None, None
        key = (spec[1][0], root)
        if key not in self.servers:
            try: self.servers[key] = Server(spec[1], root, self.on_diag)
            except OSError: return None, None
        return self.servers[key], spec[0]
    def missing(self, src_lang_id):
        spec = SERVERS.get(src_lang_id or ""); return spec[1][0] if spec and not shutil.which(spec[1][0]) else None
    def stop(self):
        for s in self.servers.values(): s.stop()

def apply_edits(buf, edits):
    """TextEdits (LSP ranges) applied bottom-up so earlier ranges stay valid."""
    def it(pos):
        line = min(pos["line"], buf.get_line_count() - 1); i = buf.get_iter_at_line(line)
        i.forward_chars(min(pos["character"], max(0, i.get_chars_in_line() - (0 if line == buf.get_line_count() - 1 else 1)))); return i
    buf.begin_user_action()
    for e in sorted(edits, key=lambda e: (e["range"]["start"]["line"], e["range"]["start"]["character"]), reverse=True):
        a, b = it(e["range"]["start"]), it(e["range"]["end"]); buf.delete(a, b); buf.insert(it(e["range"]["start"]), e["newText"])
    buf.end_user_action()
