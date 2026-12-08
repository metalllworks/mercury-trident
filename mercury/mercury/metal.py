"""Mercury Metal: Mercury's coding language. Herminical's rules (one statement per line, plain words, every block
closes with `end`, errors in plain English) with what HTML, CSS, JavaScript, Node.js, C, C++, C# and Java are used for.

    let name = "Ada"                 let age as number = 36            typed when you want it
    let pet = {"name": "Rex"}        print pet.name                     maps and lists
    if age > 30 then ... else ... end      while ... do ... end      for each x in list do ... end
    function add(a, b) return a + b end
    class Dog
        has name, sound = "woof"
        function speak() print my name + " says " + my sound end
    end
    let rex = new Dog("Rex")         rex.speak()
    try ... catch problem ... print problem ... end          fail "something went wrong"
    use "helpers.metal"
    page "Hello"                     a web page that opens as an app window
        style "button" "background: orange"
        heading "Hi there"
        input name "Your name"
        button "Greet" does greet
        text "" called answer
    end
    function greet() put "Hello " + field("name") into answer end
    serve on 8080                    a web server
        when get "/" respond "<h1>Hi</h1>" end
    end
metal file.metal | metal build file.metal (one runnable file) | metal check file.metal"""
import html as _html, json, os, re, sys, threading, time, random, urllib.request, urllib.parse

TOK = re.compile(r'''\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(?P<id>[A-Za-z_]\w*)|(?P<op>==|!=|<=|>=|\(|\)|\[|\]|\{|\}|,|\+|-|\*|/|%|<|>|=|\.|:))''')
KEYWORDS = {"and", "or", "not", "true", "false", "nothing", "new", "my"}
TYPES = {"number": (int, float), "text": (str,), "list": (list,), "map": (dict,), "truth": (bool,), "any": (object,)}

class MetalError(Exception):
    def __init__(self, msg, line=None): super().__init__(msg); self.msg, self.line = msg, line
    def __str__(self): return self.msg + (f" (line {self.line})" if self.line else "")
class _Ret(Exception):
    def __init__(self, v): self.v = v
class _Brk(Exception): pass
class _Cont(Exception): pass

def tokenize(s, ln):
    i, out = 0, []
    while i < len(s):
        if not s[i:].strip(): break
        m = TOK.match(s, i)
        if not m: raise MetalError(f"I can't read this part: {s[i:].strip()[:24]}", ln)
        i = m.end(); k = m.lastgroup; v = m.group(k)
        if k == "str": v = bytes(v[1:-1], "utf8").decode("unicode_escape")
        elif k == "num": v = float(v) if "." in v else int(v)
        elif k == "id" and v.lower() in KEYWORDS: k, v = "kw", v.lower()
        out.append((k, v))
    return out

# ── parsing ──────────────────────────────────────────────────────────────
class Parser:
    def __init__(self, src):
        self.lines = []
        for n, l in enumerate(src.splitlines()):
            l = re.sub(r'''\s+#.*$''', "", l) if '"' not in l and "'" not in l else l
            if l.strip() and not l.strip().startswith("#"): self.lines.extend((n + 1, x) for x in _oneliner(l.strip()))
        self.i = 0
    def block(self, stop=("end",)):
        out = []
        while self.i < len(self.lines):
            n, l = self.lines[self.i]; w = l.split()[0].lower()
            if w in stop: return out
            self.i += 1; out.append(self.stmt(n, l))
        if stop != (): raise MetalError(f'A block is missing its "end".', self.lines[-1][0] if self.lines else None)
        return out
    def closing(self): self.i += 1
    def stmt(self, n, l):
        R = lambda p: re.match(p + r"$", l, re.I)
        if m := R(r"let\s+(\w+)\s+as\s+(\w+)\s*=\s*(.+)"):
            if m.group(2).lower() not in TYPES: raise MetalError(f"{m.group(2)} isn't a type. Use one of: {', '.join(TYPES)}.", n)
            return ("let", n, m.group(1), m.group(2).lower(), expr(m.group(3), n))
        if m := R(r"let\s+(\w+)\s*=\s*(.+)"): return ("let", n, m.group(1), None, expr(m.group(2), n))
        if m := R(r"set\s+(.+?)\s+to\s+(.+)"): return ("set", n, expr(m.group(1), n), expr(m.group(2), n))
        if m := R(r"print(?:\s+(.*))?"): return ("print", n, expr(m.group(1), n) if m.group(1) else ("lit", ""))
        if m := R(r"if\s+(.+?)\s+then"):
            arms = [(expr(m.group(1), n), self.block(("else", "elif", "end")))]; other = []
            while True:
                nn, s = self.lines[self.i]; self.i += 1; w = s.split()[0].lower()
                if w == "end": break
                if w == "elif":
                    mm = re.match(r"elif\s+(.+?)\s+then$", s, re.I)
                    if not mm: raise MetalError("elif needs: elif <condition> then", nn)
                    arms.append((expr(mm.group(1), nn), self.block(("else", "elif", "end"))))
                else: other = self.block(("end",))
            return ("if", n, arms, other)
        if m := R(r"while\s+(.+?)\s+do"): b = self.block(); self.closing(); return ("while", n, expr(m.group(1), n), b)
        if m := R(r"repeat\s+(.+?)\s+times"): b = self.block(); self.closing(); return ("repeat", n, expr(m.group(1), n), b)
        if m := R(r"for\s+each\s+(\w+)\s+in\s+(.+?)\s+do"): b = self.block(); self.closing(); return ("for", n, m.group(1), expr(m.group(2), n), b)
        if m := R(r"function\s+(\w+)\s*\(([^)]*)\)"):
            b = self.block(); self.closing(); return ("func", n, m.group(1), [a.strip() for a in m.group(2).split(",") if a.strip()], b)
        if m := R(r"class\s+(\w+)(?:\s+is\s+(\w+))?"):
            fields, methods = [], []
            while self.i < len(self.lines):
                nn, s = self.lines[self.i]
                if s.lower() == "end": self.i += 1; return ("class", n, m.group(1), m.group(2), fields, methods)
                self.i += 1
                if mm := re.match(r"has\s+(.+)$", s, re.I):
                    for part in _split_top(mm.group(1)):
                        k, _, d = part.partition("="); fields.append((k.strip(), expr(d, nn) if d.strip() else ("lit", None)))
                elif s.lower().startswith("function"): methods.append(self.stmt(nn, s))
                else: raise MetalError("Inside a class, use has ... for values and function ... for what it does.", nn)
            raise MetalError(f'class {m.group(1)} is missing its "end".', n)
        if R(r"try"):
            body = self.block(("catch", "end")); nn, s = self.lines[self.i]; self.i += 1; name, handler = "problem", []
            if s.lower().startswith("catch"):
                name = (s.split() + ["problem"])[1]; handler = self.block(); self.closing()
            return ("try", n, body, name, handler)
        if m := R(r"fail(?:\s+(.+))?"): return ("fail", n, expr(m.group(1), n) if m.group(1) else ("lit", "Something went wrong."))
        if m := R(r"return(?:\s+(.*))?"): return ("return", n, expr(m.group(1), n) if m.group(1) else ("lit", None))
        if m := R(r'use\s+(?:"([^"]+)"|(\w+))(?:\s+as\s+(\w+))?'): return ("use", n, m.group(1) or m.group(2), m.group(3), bool(m.group(2)))
        if m := R(r"\$\s*(.+)"): return ("sh", n, m.group(1))   # $ ls -la: a shell command, output shown, $name filled in
        if m := R(r"exit(?:\s+(.+))?"): return ("exit", n, expr(m.group(1), n) if m.group(1) else ("lit", 0))
        if m := R(r"wait\s+(.+?)\s+seconds?"): return ("wait", n, expr(m.group(1), n))
        if m := R(r"popup\s+(.+)"): return ("popup", n, expr(m.group(1), n))
        if m := R(r"put\s+(.+)\s+into\s+(\w+)"): return ("put", n, expr(m.group(1), n), m.group(2))
        if m := R(r"respond\s+(.+)"): return ("respond", n, expr(m.group(1), n))
        if m := R(r"page\s+(.+?)(?:\s+on\s+(\d+))?(\s+publicly)?"): return ("page", n, expr(m.group(1), n), self.page_items(), int(m.group(2)) if m.group(2) else 0, bool(m.group(3)))
        if m := R(r"serve\s+on\s+(.+?)(\s+publicly)?"):
            routes = []; public = bool(m.group(2))
            while self.i < len(self.lines):
                nn, s = self.lines[self.i]; self.i += 1
                if s.lower() == "end": return ("serve", n, expr(m.group(1), n), routes, public)
                st = re.match(r'files\s+"([^"]*)"\s+from\s+"([^"]*)"$', s, re.I)   # files "/static" from "public": a folder served as-is
                if st: routes.append(("FILES", st.group(1), st.group(2))); continue
                mm = re.match(r'when\s+(get|post|put|delete)\s+"([^"]*)"$', s, re.I)
                if not mm: raise MetalError('Inside serve, write: when get "/path" or files "/url" from "folder"', nn)
                routes.append((mm.group(1).upper(), mm.group(2), self.block())); self.closing()
            raise MetalError('serve is missing its "end".', n)
        if l.lower() == "break": return ("break", n)
        if l.lower() == "continue": return ("continue", n)
        if re.match(r"^(my\s+)?[A-Za-z_][\w.]*\s*(\(.*\)|\[.*\])?(\.\w+\s*\(.*\))*$", l) and "(" in l:
            return ("expr", n, expr(l, n))
        raise MetalError(f"I don't know how to do \"{l[:40]}\".", n)
    def page_items(self):
        items = []
        while self.i < len(self.lines):
            n, s = self.lines[self.i]; self.i += 1
            if s.lower() == "end": return items
            m = re.match(r'(\w+)\s*(.*?)(?:\s+called\s+(\w+))?(?:\s+does\s+(\w+))?$', s, re.I)
            kind = m.group(1).lower()
            if kind not in ("heading", "subheading", "text", "button", "input", "image", "link", "list", "style", "line", "box", "row"):
                raise MetalError(f"{kind} isn't something a page can show. Try heading, text, button, input, image, link, list or style.", n)
            if kind == "input":
                mm = re.match(r'(\w+)\s*(.*)$', m.group(2)); items.append(("input", n, mm.group(1), expr(mm.group(2), n) if mm.group(2) else ("lit", ""), None)); continue
            args = [expr(a, n) for a in _split_top(m.group(2))] if m.group(2) else []
            items.append((kind, n, m.group(3), args, m.group(4)))
        raise MetalError('page is missing its "end".', self.lines[-1][0])

def _split_top(s):
    out, depth, cur, q = [], 0, "", None
    for ch in s:
        if q: cur += ch; q = None if ch == q else q; continue
        if ch in "\"'": q = ch
        elif ch in "([{": depth += 1
        elif ch in ")]}": depth -= 1
        if ch in ", " and depth == 0 and ch == "," : out.append(cur.strip()); cur = ""; continue
        cur += ch
    if cur.strip(): out.append(cur.strip())
    if len(out) == 1 and re.match(r'^"[^"]*"\s+"', out[0]):   # style "button" "color: red": two strings side by side
        out = re.findall(r'"(?:[^"\\]|\\.)*"', out[0])
    return out

def _oneliner(s):
    for pat in (r"^((?:while\s+.+?\s+do)|(?:for\s+each\s+.+?\s+do)|(?:repeat\s+.+?\s+times)|(?:function\s+\w+\s*\([^)]*\)))\s+(.+?)\s+end$",
                r'^(when\s+(?:get|post|put|delete)\s+"[^"]*")\s+(.+?)\s+end$'):
        if m := re.match(pat, s, re.I): return [m.group(1), m.group(2), "end"]
    if m := re.match(r"^(if\s+.+?\s+then)\s+(.+?)(?:\s+else\s+(.+?))?\s+end$", s, re.I):
        return [m.group(1), m.group(2)] + (["else", m.group(3)] if m.group(3) else []) + ["end"]
    return [s]

def expr(text, n):
    toks = tokenize(text, n); p = _E(toks, n, text); v = p.or_()
    if p.i != len(toks): raise MetalError(f"I don't understand \"{text}\".", n)
    return v
class _E:
    def __init__(self, t, n, text): self.t, self.i, self.n, self.text = t, 0, n, text
    def peek(self): return self.t[self.i] if self.i < len(self.t) else (None, None)
    def take(self): x = self.peek(); self.i += 1; return x
    def eat(self, v):
        if self.peek()[1] == v and self.peek()[0] in ("op", "kw"): self.i += 1; return True
        return False
    def need(self, v, what):
        if not self.eat(v): raise MetalError(f"{what} is missing here.", self.n)
    def or_(self):
        a = self.and_()
        while self.eat("or"): a = ("bin", "or", a, self.and_())
        return a
    def and_(self):
        a = self.not_()
        while self.eat("and"): a = ("bin", "and", a, self.not_())
        return a
    def not_(self): return ("not", self.not_()) if self.eat("not") else self.cmp()
    def cmp(self):
        a = self.add()
        while self.peek()[0] == "op" and self.peek()[1] in ("==", "!=", "<", ">", "<=", ">=", "="):
            o = self.take()[1]; a = ("bin", "==" if o == "=" else o, a, self.add())
        return a
    def add(self):
        a = self.mul()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-"): o = self.take()[1]; a = ("bin", o, a, self.mul())
        return a
    def mul(self):
        a = self.un()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%"): o = self.take()[1]; a = ("bin", o, a, self.un())
        return a
    def un(self): return ("neg", self.un()) if self.eat("-") else self.post(self.atom())
    def args(self):
        out = []
        if self.eat(")"): return out
        while True:
            out.append(self.or_())
            if self.eat(")"): return out
            self.need(",", "A comma or )")
    def atom(self):
        k, v = self.take()
        if k in ("num", "str"): return ("lit", v)
        if k == "kw" and v in ("true", "false", "nothing"): return ("lit", {"true": True, "false": False, "nothing": None}[v])
        if k == "kw" and v == "my":
            kk, name = self.take()
            if kk != "id": raise MetalError("my needs a name after it, like my name.", self.n)
            return ("attr", ("var", "__my__"), name)
        if k == "kw" and v == "new":
            kk, name = self.take(); self.need("(", "A ( after the class name"); return ("new", name, self.args())
        if k == "id": return ("call", v, self.args()) if self.eat("(") else ("var", v)
        if k == "op" and v == "[":
            items = []
            if not self.eat("]"):
                while True:
                    items.append(self.or_())
                    if self.eat("]"): break
                    self.need(",", "A comma or ]")
            return ("list", items)
        if k == "op" and v == "{":
            pairs = []
            if not self.eat("}"):
                while True:
                    kk, kv = self.take()
                    key = ("lit", kv) if kk in ("str", "id", "num") else None
                    if not key: raise MetalError("A map key goes here, like \"name\".", self.n)
                    self.need(":", "A : after the key"); pairs.append((key, self.or_()))
                    if self.eat("}"): break
                    self.need(",", "A comma or }")
            return ("map", pairs)
        if k == "op" and v == "(":
            e = self.or_(); self.need(")", "A closing )"); return e
        raise MetalError(f"I don't understand \"{self.text}\".", self.n)
    def post(self, e):
        while True:
            if self.eat("["): i = self.or_(); self.need("]", "A closing ]"); e = ("index", e, i)
            elif self.eat("."):
                kk, name = self.take()
                if kk not in ("id", "kw"): raise MetalError("A name goes after the dot.", self.n)
                e = ("mcall", e, name, self.args()) if self.eat("(") else ("attr", e, name)
            else: return e

# ── running ──────────────────────────────────────────────────────────────
LOADED = {}
class Module:
    """A file used with `as`, or a built-in module: name.function(...) and name.value."""
    def __init__(self, name, src): self.name, self.src = name, src
    def get(self, k):
        if isinstance(self.src, dict):
            if k in self.src: return self.src[k]
        else:
            if k in self.src.globals: return self.src.globals[k]
            if k in self.src.funcs: return ("funcref", k)
        raise MetalError(f"{self.name} has no {k}.")
    def call(self, k, args):
        if isinstance(self.src, dict):
            f = self.src.get(k)
            if not callable(f): raise MetalError(f"{self.name} has no function called {k}.")
            try: return f(*args)
            except (TypeError, ValueError) as x: raise MetalError(f"{self.name}.{k} couldn't use those values: {x}")
            except OSError as x: raise MetalError(f"{self.name}.{k} failed: {getattr(x, 'strerror', None) or x}")
        if k in self.src.classes: return self.src.ev(("new", k, [("lit", a) for a in args]))
        if k not in self.src.funcs: raise MetalError(f"{self.name} has no function called {k}.")
        return self.src.invoke(k, *self.src.funcs[k], args)
    def __repr__(self): return f"module {self.name}"
import math as _math, base64 as _b64, hashlib as _hash
STDLIB = {
    "math": {"pi": _math.pi, "sqrt": _math.sqrt, "power": pow, "floor": _math.floor, "ceil": _math.ceil, "sin": _math.sin, "cos": _math.cos, "tan": _math.tan, "log": _math.log, "random": random.random, "between": random.randint, "pick": random.choice, "shuffle": lambda l: random.sample(l, len(l))},
    "text": {"pad": lambda s, n, c=" ": _s(s).ljust(int(n), c), "repeat": lambda s, n: _s(s) * int(n), "title": lambda s: _s(s).title(), "reverse": lambda s: _s(s)[::-1], "base64": lambda s: _b64.b64encode(_s(s).encode()).decode(),
             "unbase64": lambda s: _b64.b64decode(_s(s)).decode("utf8", "replace"), "sha256": lambda s: _hash.sha256(_s(s).encode()).hexdigest(), "matches": lambda s, p: bool(re.search(p, _s(s))), "find_all": lambda s, p: re.findall(p, _s(s)),
             "html_safe": lambda s: _html.escape(_s(s))},
    "files": {"read": lambda p: open(os.path.expanduser(p), encoding="utf8").read(), "write": lambda p, t: (open(os.path.expanduser(p), "w", encoding="utf8").write(_s(t)), True)[1],
              "append": lambda p, t: (open(os.path.expanduser(p), "a", encoding="utf8").write(_s(t)), True)[1], "list": lambda p=".": sorted(os.listdir(os.path.expanduser(p))), "exists": lambda p: os.path.exists(os.path.expanduser(p)),
              "size": lambda p: os.path.getsize(os.path.expanduser(p)), "is_folder": lambda p: os.path.isdir(os.path.expanduser(p)), "make_folder": lambda p: (os.makedirs(os.path.expanduser(p), exist_ok=True), True)[1],
              "delete": lambda p: (os.remove(os.path.expanduser(p)), True)[1], "name": os.path.basename, "folder": os.path.dirname, "join": lambda *a: os.path.join(*map(_s, a))},
    "json": {"text": lambda v, pretty=False: json.dumps(v, indent=2 if pretty else None), "parse": json.loads},
    "time": {"now": lambda: time.strftime("%Y-%m-%d %H:%M:%S"), "today": lambda: time.strftime("%Y-%m-%d"), "clock": lambda: time.strftime("%H:%M"), "stamp": time.time, "sleep": time.sleep, "format": lambda f="%c": time.strftime(f)},
    "web": {"get": lambda u: _fetch(u), "post": lambda u, d: _fetch(u, d), "encode": lambda s: urllib.parse.quote(_s(s)), "decode": lambda s: urllib.parse.unquote(_s(s))},
    "system": {"run": lambda c: BUILTINS["shell"](c), "args": lambda: list(sys.argv[2:]), "env": lambda k, d=None: os.environ.get(_s(k), d), "user": lambda: os.environ.get("USER", ""), "cpu_count": os.cpu_count,
               "platform": lambda: sys.platform, "here": os.getcwd, "cd": lambda p: (os.chdir(os.path.expanduser(_s(p))), os.getcwd())[1], "exit": lambda c=0: (_ for _ in ()).throw(SystemExit(int(c)))},
}
class Obj:
    def __init__(self, cls): self.cls = cls; self.fields = {}
    def __repr__(self): return f"{self.cls['name']}(" + ", ".join(f"{k}: {_s(v)}" for k, v in self.fields.items()) + ")"

def _s(v):
    if v is None: return "nothing"
    if v is True: return "true"
    if v is False: return "false"
    if isinstance(v, float) and v.is_integer(): return str(int(v))
    if isinstance(v, list): return "[" + ", ".join(_q(x) for x in v) + "]"
    if isinstance(v, dict): return "{" + ", ".join(f"{_q(k)}: {_q(x)}" for k, x in v.items()) + "}"
    return str(v)
def _q(v): return f'"{v}"' if isinstance(v, str) else _s(v)

def _fetch(url, data=None):
    req = urllib.request.Request(str(url), data=json.dumps(data).encode() if data is not None else None, headers={"User-Agent": "Mercury-Metal/1", **({"Content-Type": "application/json"} if data is not None else {})})
    with urllib.request.urlopen(req, timeout=30) as r: body = r.read().decode("utf8", "replace")
    try: return json.loads(body)
    except ValueError: return body
METHODS = {   # value.method(...) for built-in kinds
    str: {"upper": str.upper, "lower": str.lower, "trim": str.strip, "split": lambda s, d=None: s.split(d), "replace": str.replace, "contains": lambda s, x: x in s,
          "starts": str.startswith, "ends": str.endswith, "length": len, "lines": str.splitlines, "number": lambda s: float(s) if "." in s else int(s), "find": str.find},
    list: {"add": lambda l, v: (l.append(v), l)[1], "remove": lambda l, v: (l.remove(v), l)[1], "length": len, "contains": lambda l, v: v in l, "join": lambda l, d=" ": d.join(map(_s, l)),
           "sorted": sorted, "reversed": lambda l: l[::-1], "first": lambda l: l[0] if l else None, "last": lambda l: l[-1] if l else None, "pop": lambda l: l.pop(), "index": lambda l, v: l.index(v)},
    dict: {"keys": lambda d: list(d), "values": lambda d: list(d.values()), "has": lambda d, k: k in d, "get": lambda d, k, x=None: d.get(k, x), "remove": lambda d, k: (d.pop(k, None), d)[1], "length": len},
}
def _prompt(q=""):
    try: return input(_s(q) + " ")
    except EOFError: return None
def _read_line():
    l = sys.stdin.readline()
    return None if l == "" else l.rstrip("\n")
BUILTINS = {
    "length": len, "text": _s, "number": lambda x: float(x) if "." in str(x) else int(x), "upper": lambda s: str(s).upper(), "lower": lambda s: str(s).lower(),
    "range": lambda *a: list(range(*a)), "sum": sum, "min": min, "max": max, "abs": abs, "round": round, "sorted": sorted, "random": lambda a=0, b=1: random.randint(a, b),
    "now": lambda: time.strftime("%Y-%m-%d %H:%M:%S"), "time": time.time, "read_file": lambda p: open(os.path.expanduser(p), encoding="utf8").read(),
    "write_file": lambda p, t: (open(os.path.expanduser(p), "w", encoding="utf8").write(_s(t)), True)[1], "exists": lambda p: os.path.exists(os.path.expanduser(p)),
    "files": lambda p=".": sorted(os.listdir(os.path.expanduser(p))), "json": lambda v: json.dumps(v), "parse_json": json.loads, "fetch": _fetch, "send": _fetch,
    "prompt": lambda q="": _prompt(q), "env": lambda k, d=None: os.environ.get(k, d), "type": lambda v: next((t for t, c in TYPES.items() if t != "any" and isinstance(v, c) and not (t == "number" and isinstance(v, bool))), "object" if isinstance(v, Obj) else "nothing"),
    "run": lambda cmd: __import__("subprocess").run(str(cmd), shell=True, capture_output=True, text=True).stdout,
    "shell": lambda cmd, inp=None: (lambda r: {"output": r.stdout, "errors": r.stderr, "code": r.returncode, "ok": r.returncode == 0})(__import__("subprocess").run(str(cmd), shell=True, capture_output=True, text=True, input=None if inp is None else _s(inp))),
    "read_line": _read_line, "read_all": lambda: sys.stdin.read(),
    "cd": lambda p: (os.chdir(os.path.expanduser(_s(p))), os.getcwd())[1], "here": os.getcwd, "home": lambda: os.path.expanduser("~"),
    "set_env": lambda k, v: (os.environ.__setitem__(_s(k), _s(v)), True)[1], "which": lambda c: __import__("shutil").which(_s(c)),
    "make_folder": lambda p: (os.makedirs(os.path.expanduser(_s(p)), exist_ok=True), True)[1], "delete_file": lambda p: (os.remove(os.path.expanduser(_s(p))), True)[1],
    "append_file": lambda p, t: (open(os.path.expanduser(_s(p)), "a", encoding="utf8").write(_s(t)), True)[1], "is_folder": lambda p: os.path.isdir(os.path.expanduser(_s(p))),
}

class Interp:
    def __init__(self, path=None, out=print):
        self.globals = {"args": list(sys.argv[2:]) if path and len(sys.argv) > 1 and os.path.abspath(sys.argv[1]) == os.path.abspath(path) else [], "last_code": 0}; self.scopes = [self.globals]; self.types = [{}]; self.funcs = {}; self.classes = {}; self.out = out; self.path = path; self.ui = None; self.used = set()
    def lookup(self, name):
        for sc in reversed(self.scopes):
            if name in sc: return sc[name]
        if name in self.funcs: return ("funcref", name)
        raise MetalError(f'"{name}" hasn\'t been made yet. Use let {name} = ... first.')
    def check(self, name, v, scope_i=-1):
        t = self.types[scope_i].get(name)
        if t and t != "any" and (not isinstance(v, TYPES[t]) or (t == "number" and isinstance(v, bool))): raise MetalError(f"{name} holds a {t}, so it can't be set to {_q(v)}.")
    def ev(self, e):
        k = e[0]
        if k == "lit": return e[1]
        if k == "var": return self.lookup(e[1])
        if k == "neg": return -self.ev(e[1])
        if k == "not": return not self.ev(e[1])
        if k == "list": return [self.ev(x) for x in e[1]]
        if k == "map": return {self.ev(a): self.ev(b) for a, b in e[1]}
        if k == "index":
            c, i = self.ev(e[1]), self.ev(e[2])
            try: return c[i]
            except (IndexError, KeyError, TypeError): raise MetalError(f"{_q(i)} isn't in {_s(c)[:60]}.")
        if k == "attr":
            o = self.ev(e[1])
            if isinstance(o, Module): return o.get(e[2])
            if isinstance(o, Obj):
                if e[2] in o.fields: return o.fields[e[2]]
                raise MetalError(f"A {o.cls['name']} has no {e[2]}.")
            if isinstance(o, dict):
                if e[2] in o: return o[e[2]]
                raise MetalError(f'That map has no "{e[2]}".')
            if e[2] in METHODS.get(type(o), {}): return METHODS[type(o)][e[2]](o)
            raise MetalError(f"{_s(o)[:30]} has no {e[2]}.")
        if k == "mcall":
            o = self.ev(e[1]); args = [self.ev(a) for a in e[3]]
            if isinstance(o, Obj):
                m = self.method(o.cls, e[2])
                if not m: raise MetalError(f"A {o.cls['name']} can't {e[2]}.")
                return self.invoke(e[2], m[0], m[1], args, o)
            if isinstance(o, Module): return o.call(e[2], args)
            if isinstance(o, dict) and callable(o.get(e[2])): return o[e[2]](*args)
            if isinstance(o, list) and e[2] in ("map", "filter", "each", "find", "count"):
                f = args[0] if args else None
                if e[2] == "map": return [self.call_value(f, [x]) for x in o]
                if e[2] == "filter": return [x for x in o if self.call_value(f, [x])]
                if e[2] == "find": return next((x for x in o if self.call_value(f, [x])), None)
                if e[2] == "count": return sum(1 for x in o if self.call_value(f, [x]))
                for x in o: self.call_value(f, [x])
                return None
            fn = METHODS.get(type(o), {}).get(e[2])
            if not fn: raise MetalError(f"{e[2]} doesn't work on {_s(type(o).__name__)} values.")
            try: return fn(o, *args)
            except (TypeError, ValueError) as x: raise MetalError(f"{e[2]} couldn't use those values: {x}")
        if k == "new":
            cls = self.classes.get(e[1])
            if not cls: raise MetalError(f"There's no class called {e[1]}.")
            o = Obj(cls); args = [self.ev(a) for a in e[2]]; fields = self.all_fields(cls)
            for name, default in fields: o.fields[name] = self.ev(default)
            start = self.method(cls, "start")
            if start: self.invoke("start", start[0], start[1], args, o)
            else:
                if len(args) > len(fields): raise MetalError(f"{e[1]} has {len(fields)} values, and got {len(args)}.")
                for (name, _), v in zip(fields, args): o.fields[name] = v
            return o
        if k == "call": return self.call(e[1], [self.ev(a) for a in e[2]])
        if k == "bin":
            o = e[1]
            if o == "and": return self.ev(e[2]) and self.ev(e[3])
            if o == "or": return self.ev(e[2]) or self.ev(e[3])
            a, b = self.ev(e[2]), self.ev(e[3])
            try:
                if o == "+" and (isinstance(a, str) or isinstance(b, str)): return _s(a) + _s(b)
                return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "%": lambda: a % b, "==": lambda: a == b, "!=": lambda: a != b,
                        "<": lambda: a < b, ">": lambda: a > b, "<=": lambda: a <= b, ">=": lambda: a >= b}[o]()
            except ZeroDivisionError: raise MetalError("You can't divide by zero.")
            except TypeError: raise MetalError(f"{_q(a)} and {_q(b)} can't be combined with {o}.")
        raise MetalError("Unknown expression.")
    def all_fields(self, cls):
        base = self.classes.get(cls["parent"]) if cls["parent"] else None
        own = dict(cls["fields"]); out = [f for f in (self.all_fields(base) if base else []) if f[0] not in own]
        return out + cls["fields"]
    def method(self, cls, name):
        while cls:
            if name in cls["methods"]: return cls["methods"][name]
            cls = self.classes.get(cls["parent"]) if cls["parent"] else None
        return None
    def invoke(self, name, params, body, args, me=None):
        if len(params) != len(args): raise MetalError(f"{name} takes {len(params)} value(s), and got {len(args)}.")
        sc = dict(zip(params, args))
        if me is not None: sc["__my__"] = me
        self.scopes.append(sc); self.types.append({})
        try: self.run(body)
        except _Ret as r: return r.v
        finally: self.scopes.pop(); self.types.pop()
    def call_value(self, f, args):
        if isinstance(f, tuple) and f and f[0] == "funcref": return self.call(f[1], args)
        if callable(f): return f(*args)
        raise MetalError(f"{_s(f)[:30]} isn't a function.")
    def call(self, name, args):
        if name in self.funcs: return self.invoke(name, *self.funcs[name], args)
        for sc in reversed(self.scopes):
            if name in sc and (callable(sc[name]) or (isinstance(sc[name], tuple) and sc[name][:1] == ("funcref",))): return self.call_value(sc[name], args)
        if name == "field" and self.ui is not None: return self.ui["fields"].get(_s(args[0]), "")
        if name in BUILTINS:
            try: return BUILTINS[name](*args)
            except (TypeError, ValueError) as x: raise MetalError(f"{name} couldn't use those values: {x}")
            except OSError as x: raise MetalError(f"{name} failed: {getattr(x, 'strerror', None) or x}")
        if name in self.classes: return self.ev(("new", name, [("lit", a) for a in args]))
        raise MetalError(f"There's no function called {name}.")
    def assign(self, target, v):
        k = target[0]
        if k == "var":
            for i in range(len(self.scopes) - 1, -1, -1):
                if target[1] in self.scopes[i]: self.check(target[1], v, i); self.scopes[i][target[1]] = v; return
            raise MetalError(f'"{target[1]}" hasn\'t been made yet. Use let {target[1]} = ... first.')
        if k == "attr":
            o = self.ev(target[1])
            if isinstance(o, Obj): o.fields[target[2]] = v; return
            if isinstance(o, dict): o[target[2]] = v; return
        if k == "index":
            c = self.ev(target[1])
            try: c[self.ev(target[2])] = v; return
            except (IndexError, TypeError): raise MetalError("That spot doesn't exist.")
        raise MetalError("Only a name, a.field or list[i] can be set.")
    def run(self, body):
        for s in body: self.stmt(s)
    def run_program(self, tree):
        """Functions and classes anywhere in a file can be used from its first line."""
        for st in tree:
            if st[0] in ("func", "class"): self.stmt(st)
        for st in tree:
            if st[0] not in ("func", "class"): self.stmt(st)
    def stmt(self, s):
        k, n = s[0], s[1]
        try: self._stmt(s)
        except MetalError as x:
            if x.line is None: x.line = n
            raise
        except RecursionError: raise MetalError("A function kept calling itself and never stopped.", n)
    def _stmt(self, s):
        k = s[0]
        if k == "let":
            v = self.ev(s[4]); self.scopes[-1][s[2]] = v
            if s[3]: self.types[-1][s[2]] = s[3]; self.check(s[2], v)
        elif k == "set": self.assign(s[2], self.ev(s[3]))
        elif k == "print": self.out(_s(self.ev(s[2])))
        elif k == "expr": self.ev(s[2])
        elif k == "if":
            for cond, b in s[2]:
                if self.ev(cond): return self.run(b)
            self.run(s[3])
        elif k == "while":
            guard = 0
            while self.ev(s[2]):
                try: self.run(s[3])
                except _Brk: break
                except _Cont: pass
                guard += 1
                if guard > 10_000_000: raise MetalError("This loop ran ten million times, so it was stopped.")
        elif k in ("repeat", "for"):
            seq = range(int(self.ev(s[2]))) if k == "repeat" else self.ev(s[3])
            if isinstance(seq, dict): seq = list(seq)
            for it in seq:
                if k == "for": self.scopes[-1][s[2]] = it
                try: self.run(s[-1])
                except _Brk: break
                except _Cont: pass
        elif k == "func": self.funcs[s[2]] = (s[3], s[4])
        elif k == "class":
            if s[3] and s[3] not in self.classes: raise MetalError(f"There's no class called {s[3]} to build on.")
            self.classes[s[2]] = {"name": s[2], "parent": s[3], "fields": s[4], "methods": {m[2]: (m[3], m[4]) for m in s[5]}}
        elif k == "try":
            try: self.run(s[2])
            except MetalError as x: self.scopes[-1][s[3]] = x.msg; self.run(s[4])
        elif k == "fail": raise MetalError(_s(self.ev(s[2])))
        elif k == "return": raise _Ret(self.ev(s[2]))
        elif k == "break": raise _Brk()
        elif k == "continue": raise _Cont()
        elif k == "use":
            what, alias, builtin = s[2], s[3], s[4]
            if builtin:
                if what not in STDLIB: raise MetalError(f"There's no built-in module called {what}. There are: {', '.join(sorted(STDLIB))}.")
                self.globals[alias or what] = Module(what, STDLIB[what]); return
            p = os.path.join(os.path.dirname(os.path.abspath(self.path or ".")), what)
            if not p.endswith(".metal") and not os.path.exists(p) and os.path.exists(p + ".metal"): p += ".metal"
            if alias:   # use "shapes.metal" as shapes: its own world, reached as shapes.thing
                if p not in LOADED:
                    try: src = open(p, encoding="utf8").read()
                    except OSError: raise MetalError(f"{what} couldn't be opened.")
                    sub = Interp(p, self.out); LOADED[p] = sub; sub.run_program(parse(src))
                self.globals[alias] = Module(alias, LOADED[p]); return
            if p not in self.used:
                self.used.add(p)
                try: src = open(p, encoding="utf8").read()
                except OSError: raise MetalError(f"{what} couldn't be opened.")
                self.run_program(parse(src))
        elif k == "sh":
            line = re.sub(r"\$(\w+)", lambda m: _s(self.lookup(m.group(1))) if any(m.group(1) in sc for sc in self.scopes) else m.group(0), s[2])
            import subprocess
            sys.stdout.flush(); r = subprocess.run(line, shell=True); self.globals["last_code"] = r.returncode
        elif k == "exit": raise SystemExit(int(self.ev(s[2]) or 0))
        elif k == "wait": time.sleep(float(self.ev(s[2])))
        elif k == "popup":
            if self.ui is not None: self.ui["ops"].append(["popup", _s(self.ev(s[2]))])
            else: self.out(_s(self.ev(s[2])))
        elif k == "put":
            v = self.ev(s[2])
            if self.ui is None: raise MetalError("put ... into ... changes a page, so it only works inside a page's function.")
            self.ui["ops"].append(["put", s[3], v if isinstance(v, list) else _s(v)])
        elif k == "respond":
            if self.ui is None or "respond" not in self.ui: raise MetalError("respond only works inside serve ... when.")
            self.ui["respond"] = self.ev(s[2]); raise _Ret(None)
        elif k == "page": run_page(self, _s(self.ev(s[2])), s[3], s[4], s[5])
        elif k == "serve": run_server(self, int(self.ev(s[2])), s[3], s[4])

# ── pages: HTML, CSS and JavaScript from Mercury Metal, with functions running in Metal ──
PAGE_CSS = """*{box-sizing:border-box}body{margin:0;padding:32px;font:16px system-ui,sans-serif;background:#131418;color:#ececf1}
h1{font-size:34px;margin:0 0 16px}h2{font-size:22px;margin:24px 0 10px;color:#ffb27a}p{line-height:1.5;margin:8px 0}
button{background:#ff7a2f;color:#fff;border:0;border-radius:10px;padding:10px 18px;font:inherit;font-weight:600;cursor:pointer;margin:6px 6px 6px 0}button:hover{filter:brightness(1.1)}
input{background:#1f2128;color:inherit;border:1px solid #33363f;border-radius:10px;padding:10px 12px;font:inherit;margin:6px 6px 6px 0;min-width:240px}
a{color:#ff9a5c}img{max-width:100%;border-radius:12px}ul{padding-left:20px}hr{border:0;border-top:1px solid #2b2d35;margin:20px 0}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.box{background:#1b1d23;border:1px solid #2a2c34;border-radius:14px;padding:18px;margin:12px 0}
#metal-pop{position:fixed;right:20px;bottom:20px;background:#ff7a2f;color:#fff;padding:12px 18px;border-radius:12px;display:none;box-shadow:0 8px 30px #0008}"""
PAGE_JS = """async function metal(fn){const f={};document.querySelectorAll('input[name]').forEach(i=>f[i.name]=i.value);
const r=await fetch('/__metal',{method:'POST',body:JSON.stringify({fn,fields:f})});const ops=await r.json();
for(const o of ops){if(o[0]=='popup'){const p=document.getElementById('metal-pop');p.textContent=o[1];p.style.display='block';clearTimeout(p.t);p.t=setTimeout(()=>p.style.display='none',3000)}
else if(o[0]=='put'){const e=document.getElementById(o[1]);if(!e)continue;if(Array.isArray(o[2])){e.innerHTML='';for(const x of o[2]){const li=document.createElement('li');li.textContent=x;e.appendChild(li)}}else if(e.tagName=='INPUT')e.value=o[2];else e.textContent=o[2]}
else if(o[0]=='error'){alert(o[1])}}}"""
def build_page(it, title, items):
    esc = lambda v: _html.escape(_s(v)); css, body = [PAGE_CSS], []
    for kind, n, called, args, does in items:
        a = [it.ev(x) for x in args] if kind != "input" else None
        idattr = f' id="{called}"' if called else ""; click = f' onclick="metal(\'{does}\')"' if does else ""
        if kind == "style": css.append(f"{_s(a[0])}{{{_s(a[1]) if len(a) > 1 else ''}}}")
        elif kind == "heading": body.append(f"<h1{idattr}{click}>{esc(a[0] if a else '')}</h1>")
        elif kind == "subheading": body.append(f"<h2{idattr}{click}>{esc(a[0] if a else '')}</h2>")
        elif kind == "text": body.append(f"<p{idattr}{click}>{esc(a[0] if a else '')}</p>")
        elif kind == "button": body.append(f"<button{idattr}{click}>{esc(a[0] if a else 'OK')}</button>")
        elif kind == "input": body.append(f'<input name="{called}" id="{called}" placeholder="{esc(it.ev(args))}">')
        elif kind == "image": body.append(f'<img{idattr} src="{esc(a[0])}" alt="">')
        elif kind == "link": body.append(f'<a{idattr} href="{esc(a[1] if len(a) > 1 else a[0])}">{esc(a[0])}</a>')
        elif kind == "list": body.append(f"<ul{idattr}>" + "".join(f"<li>{esc(x)}</li>" for x in (a[0] if a and isinstance(a[0], list) else a)) + "</ul>")
        elif kind == "line": body.append("<hr>")
        elif kind in ("box", "row"): body.append(f'<div class="{kind}"{idattr}>' + " ".join(esc(x) for x in a) + "</div>")
    return f"<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{esc(title)}</title><style>{''.join(css)}</style><script>{PAGE_JS}</script></head><body>{''.join(body)}<div id=metal-pop></div></body></html>"
def run_page(it, title, items, port=0, public=False):
    from http.server import HTTPServer, BaseHTTPRequestHandler
    page = build_page(it, title, items)
    if os.environ.get("METAL_PAGE_OUT"): open(os.environ["METAL_PAGE_OUT"], "w").write(page); return
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self): self.reply(200, page.encode(), "text/html; charset=utf-8")
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"); it.ui = {"fields": data.get("fields", {}), "ops": []}
            try: it.call(str(data.get("fn")), [])
            except MetalError as x: it.ui["ops"].append(["error", str(x)])
            ops = it.ui["ops"]; it.ui = None; self.reply(200, json.dumps(ops).encode(), "application/json")
        def reply(self, code, body, ctype): self.send_response(code); self.send_header("Content-Type", ctype); self.end_headers(); self.wfile.write(body)
    srv = HTTPServer(("0.0.0.0" if public else "127.0.0.1", port), H); url = f"http://127.0.0.1:{srv.server_port}/"
    if public: it.out(f"Also reachable from other devices on port {srv.server_port}.")
    import shutil, subprocess
    opener = ["quicksilver", "--app", title, url] if shutil.which("quicksilver") else ["xdg-open", url]
    try: subprocess.Popen(opener, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError: pass
    it.out(f"{title} is open at {url} (Ctrl+C to stop)")
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
def _route_match(pattern, path):
    """'/user/:id' matches '/user/7' giving {'id': '7'}; a trailing * matches the rest."""
    if pattern.endswith("*"): return {} if path.startswith(pattern[:-1]) else None
    a, b = pattern.strip("/").split("/"), path.strip("/").split("/")
    if len(a) != len(b): return None
    params = {}
    for x, y in zip(a, b):
        if x.startswith(":"): params[x[1:]] = urllib.parse.unquote(y)
        elif x != y: return None
    return params
def run_server(it, port, routes, public=False):
    from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
    lock = threading.Lock()
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def handle_any(self, method):
            u = urllib.parse.urlparse(self.path); body = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)).decode("utf8", "replace")
            try: body = json.loads(body)
            except ValueError: pass
            req = {"method": method, "path": u.path, "query": {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}, "body": body, "headers": dict(self.headers)}
            for m, path, block in routes:
                if m == "FILES" and method == "GET" and u.path.startswith(path.rstrip("/") + "/"):
                    root = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(it.path or ".")), block))
                    f = os.path.realpath(os.path.join(root, urllib.parse.unquote(u.path[len(path.rstrip("/")) + 1:]) or "index.html"))
                    if os.path.isdir(f): f = os.path.join(f, "index.html")
                    if not f.startswith(root + os.sep) or not os.path.isfile(f): continue   # nothing outside the folder, ever
                    import mimetypes
                    self.send_response(200); self.send_header("Content-Type", mimetypes.guess_type(f)[0] or "application/octet-stream"); self.end_headers(); self.wfile.write(open(f, "rb").read()); return
                params = _route_match(path, u.path) if m == method else None
                if params is not None:
                    req["params"] = params
                    with lock:
                        it.ui = {"respond": None, "fields": req["query"], "ops": []}; it.scopes.append({"request": req}); it.types.append({})
                        try: it.run(block); code = 200
                        except _Ret: code = 200
                        except MetalError as x: it.ui["respond"] = f"Error: {x}"; code = 500
                        finally: it.scopes.pop(); it.types.pop()
                        out = it.ui["respond"]; it.ui = None
                    if isinstance(out, (dict, list)): data, ct = json.dumps(out).encode(), "application/json"
                    else: t = _s(out); data, ct = t.encode(), "text/html; charset=utf-8" if t.lstrip().startswith("<") else "text/plain; charset=utf-8"
                    self.send_response(code); self.send_header("Content-Type", ct); self.end_headers(); self.wfile.write(data); return
            self.send_response(404); self.end_headers(); self.wfile.write(b"Not found")
        do_GET = lambda self: self.handle_any("GET"); do_POST = lambda self: self.handle_any("POST"); do_PUT = lambda self: self.handle_any("PUT"); do_DELETE = lambda self: self.handle_any("DELETE")
    srv = ThreadingHTTPServer(("0.0.0.0" if public or os.environ.get("METAL_PUBLIC") else "127.0.0.1", port), H)
    if public: it.out(f"Reachable from other devices on port {port}. On Mercury, allow it once with: sudo ufw allow {port}/tcp")
    it.out(f"Serving on http://127.0.0.1:{port}/ (Ctrl+C to stop)")
    if os.environ.get("METAL_SERVE_ONCE"): threading.Thread(target=srv.serve_forever, daemon=True).start(); it.server = srv; return
    try: srv.serve_forever()
    except KeyboardInterrupt: pass

# ── entry points ─────────────────────────────────────────────────────────
def parse(src): return Parser(src).block(())
def check(src):
    """[(line, message)] without running anything: used by Metallitor to underline mistakes as you type."""
    try: parse(src); return []
    except MetalError as x: return [(x.line or 1, x.msg)]
def run_file(path, out=print):
    it = Interp(path, out); it.run_program(parse(open(path, encoding="utf8").read())); return it
def build(path, dest=None):
    """One file that runs anywhere Python 3 is: the language and the program together."""
    import zipapp, tempfile, shutil
    src = open(path, encoding="utf8").read(); parse(src)
    dest = dest or os.path.splitext(path)[0]
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(__file__, os.path.join(d, "metal.py"))
        for extra in re.findall(r'^\s*use\s+"([^"]+)"', src, re.M): shutil.copy(os.path.join(os.path.dirname(os.path.abspath(path)), extra), os.path.join(d, extra))
        open(os.path.join(d, "__main__.py"), "w").write(f"import sys, metal\nSRC = {src!r}\ntry: metal.Interp({os.path.basename(path)!r}).run_program(metal.parse(SRC))\nexcept metal.MetalError as e: sys.exit(f'Error: {{e}}')\n")
        zipapp.create_archive(d, dest, interpreter="/usr/bin/env python3")
    os.chmod(dest, 0o755); return dest
OPENERS = re.compile(r"^(if\s.+\sthen|while\s.+\sdo|for\s+each\s.+\sdo|repeat\s.+\stimes|function\s+\w+\s*\(.*\)|class\s+\w+.*|try|page\s.+|serve\s+on\s.+|when\s+(get|post|put|delete)\s.+)$", re.I)
def _tidy(line):
    """Spacing outside strings: one space between words, a space after commas, around = and comparison signs."""
    out, i, q = [], 0, None
    parts = re.split(r'("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')', line)
    for k, part in enumerate(parts):
        if k % 2: out.append(part); continue
        if part.lstrip().startswith("#") or "#" in part:   # comments keep their own spacing
            code, _, com = part.partition("#"); part = code; tail = "#" + com
        else: tail = ""
        part = re.sub(r"\s*,\s*", ", ", part); part = re.sub(r"\s*(==|!=|<=|>=)\s*", r" \1 ", part)
        part = re.sub(r"(?<![=!<>])\s*=\s*(?!=)", " = ", part)
        part = re.sub(r"(?<![<>=!])\s*([<>])\s*(?!=)", r" \1 ", part)
        part = re.sub(r"(?<=[\w)\]])\s*([+*/%-])\s*", r" \1 ", part)
        if k: part = re.sub(r"^\s*([+*/%-])\s*", r" \1 ", part)
        if k + 1 < len(parts) and part.strip() and re.search(r"[+*/%,=<>-]\s*$", part): part = part.rstrip() + " "
        part = re.sub(r" {2,}", " ", part)
        out.append(part + tail)
    return "".join(out).strip()
def format_source(src):
    """metal format: the same program, laid out the one standard way (4-space blocks, tidy spacing, one blank line at most)."""
    out, depth, blank = [], 0, 0
    for raw in src.splitlines():
        line = raw.strip()
        if not line: blank += 1; continue
        if out and blank: out.append("")
        blank = 0
        if line.startswith("#"): out.append("    " * depth + line); continue
        word = line.split()[0].lower()
        one = len(_oneliner(line)) > 1
        if word in ("end",) or (word in ("else", "elif", "catch") and not one): depth = max(0, depth - 1)
        text = line if word == "$" or line.startswith("$") or word in ("style",) else _tidy(line)
        out.append("    " * depth + text)
        if not one and (OPENERS.match(line) or word in ("else", "elif", "catch")): depth += 1
    return "\n".join(out) + "\n"
def repl():
    """metal on its own: type Metal a line at a time. Blocks wait for their end."""
    it = Interp(os.path.join(os.getcwd(), "repl.metal")); buf = []
    print("Mercury Metal. Type code, or help, or exit.")
    while True:
        try: line = input("... " if buf else "metal> ")
        except (EOFError, KeyboardInterrupt): print(); return 0
        if not buf and line.strip() == "help": print(__doc__); continue
        if not buf and line.strip() in ("exit", "quit"): return 0
        buf.append(line); src = "\n".join(buf)
        try: tree = parse(src)
        except MetalError as x:
            if "missing its" in x.msg: continue
            print(f"Error: {x}"); buf = []; continue
        buf = []
        try:
            if len(tree) == 1 and tree[0][0] == "expr": v = it.ev(tree[0][2]); v is not None and print(_s(v))
            else: it.run(tree)
        except MetalError as x: print(f"Error: {x}")
        except SystemExit: return 0
def main(argv=sys.argv[1:]):
    if not argv: return repl()
    try:
        if argv[0] == "build": print(f"Built {build(argv[1], argv[2] if len(argv) > 2 else None)}"); return 0
        if argv[0] == "format":
            for f in argv[1:]:
                src = open(f, encoding="utf8").read(); new = format_source(src)
                if new != src: open(f, "w", encoding="utf8").write(new); print(f"Tidied {f}")
            return 0
        if argv[0] == "check":
            errs = check(open(argv[1], encoding="utf8").read())
            for ln, msg in errs: print(f"{argv[1]}:{ln}: {msg}")
            return 1 if errs else 0
        run_file(argv[0]); return 0
    except MetalError as e: print(f"Error: {e}", file=sys.stderr); return 1
    except OSError as e: print(f"Error: {e.strerror or e}: {getattr(e, 'filename', '')}", file=sys.stderr); return 1
    except KeyboardInterrupt: return 130
if __name__ == "__main__": sys.exit(main())
