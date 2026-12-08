"""Mercury's programming layer, shared by both dialects with the same syntax and errors.
Herminical (hCommander) and Development (scripts, IDEs). Any line that isn't a statement is a command.

    set name to "Ada"            let total = 2 + 3 * 4
    if total > 10 then ... else ... end
    while total > 0 do ... end   for each f in (show files) do print f end
    function greet(who) print "hi " + who return 1 end
    set listing to (show files)  print length(listing)
"""
import json, os, re
from .errors import MercuryError
TOK = re.compile(r'''\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|(?P<id>[A-Za-z_]\w*)|(?P<var>\$\w+)|(?P<op>==|!=|<=|>=|\(|\)|\[|\]|,|\+|-|\*|/|%|<|>|=))''')
KEYWORDS = {"let", "set", "to", "if", "then", "else", "elif", "end", "while", "do", "for", "each", "in", "function", "return", "print", "and", "or", "not", "true", "false", "nothing", "break", "continue", "repeat", "times"}
STMT_START = re.compile(r"^(let\s+\w+\s*=|set\s+\w+\s+to\s|if\s|while\s|for\s+each\s|function\s+\w+\s*\(|return\b|print\s|print$|repeat\s+\S+\s+times\b)", re.I)
class Err(MercuryError):
    def __init__(self, m, line=None): super().__init__(m + (f" (line {line})" if line else ""), None, "M600")
class _Ret(Exception):
    def __init__(self, v): self.v = v
class _Brk(Exception): pass
class _Cont(Exception): pass
def is_statement(line): return bool(STMT_START.match(line.strip()))

def tokenize(s, ln):
    i, out = 0, []
    while i < len(s):
        if s[i:].strip() == "": break
        m = TOK.match(s, i)
        if not m: raise Err(f"I can't read this part: {s[i:].strip()[:24]}", ln)
        i = m.end()
        k = m.lastgroup; v = m.group(k)
        if k == "str": v = bytes(v[1:-1], "utf8").decode("unicode_escape")
        elif k == "num": v = float(v) if "." in v else int(v)
        elif k == "var": k, v = "id", v[1:]
        elif k == "id" and v.lower() in KEYWORDS: k, v = "kw", v.lower()
        out.append((k, v))
    return out

class Parser:
    """Line-oriented: a block opener consumes lines until its `end`."""
    def __init__(self, src):
        self.lines = [(n + 1, l.strip()) for n, l in enumerate(_expand_oneliners(src)) if l.strip() and not l.strip().startswith("#")]
        self.i = 0
    def block(self, stop=()):
        out = []
        while self.i < len(self.lines):
            n, l = self.lines[self.i]; w = l.split()[0].lower()
            if w in stop: return out
            self.i += 1; out.append(self.stmt(n, l))
        if stop: raise Err(f"This block is missing its \"{stop[0]}\".", self.lines[-1][0] if self.lines else None)
        return out
    def stmt(self, n, l):
        m = re.match(r"let\s+(\w+)\s*=\s*(.+)$", l, re.I) or re.match(r"set\s+(\w+)\s+to\s+(.+)$", l, re.I)
        if m: return ("set", n, m.group(1), _expr(m.group(2), n))
        m = re.match(r"print(?:\s+(.*))?$", l, re.I)
        if m: return ("print", n, _expr(m.group(1), n) if m.group(1) else ("lit", ""))
        m = re.match(r"if\s+(.+?)\s+then$", l, re.I)
        if m:
            arms = [(_expr(m.group(1), n), self.block(("else", "elif", "end")))]; other = []
            while True:
                nn, s = self.lines[self.i]; self.i += 1; w = s.split()[0].lower()
                if w == "end": break
                if w == "elif":
                    mm = re.match(r"elif\s+(.+?)\s+then$", s, re.I)
                    if not mm: raise Err("elif needs: elif <condition> then", nn)
                    arms.append((_expr(mm.group(1), nn), self.block(("else", "elif", "end"))))
                else: other = self.block(("end",))
            return ("if", n, arms, other)
        m = re.match(r"while\s+(.+?)\s+do$", l, re.I)
        if m:
            b = self.block(("end",)); self.i += 1; return ("while", n, _expr(m.group(1), n), b)
        m = re.match(r"repeat\s+(.+?)\s+times$", l, re.I)
        if m:
            b = self.block(("end",)); self.i += 1; return ("repeat", n, _expr(m.group(1), n), b)
        m = re.match(r"for\s+each\s+(\w+)\s+in\s+(.+?)\s+do$", l, re.I)
        if m:
            b = self.block(("end",)); self.i += 1; return ("for", n, m.group(1), _expr(m.group(2), n), b)
        m = re.match(r"function\s+(\w+)\s*\(([^)]*)\)$", l, re.I)
        if m:
            b = self.block(("end",)); self.i += 1
            return ("func", n, m.group(1), [a.strip() for a in m.group(2).split(",") if a.strip()], b)
        m = re.match(r"return(?:\s+(.*))?$", l, re.I)
        if m: return ("return", n, _expr(m.group(1), n) if m.group(1) else ("lit", None))
        if l.lower() == "break": return ("break", n)
        if l.lower() == "continue": return ("continue", n)
        return ("cmd", n, l)

def _expand_oneliners(src):
    out = []
    for line in src.splitlines():
        s = line.strip()
        # "if x then a else b end" on one line expands to the block form
        m = re.match(r"^(if\s+.+?\s+then)\s+(.+?)(?:\s+else\s+(.+?))?\s+end$", s, re.I)
        if m:
            out.append(m.group(1)); out.append(m.group(2))
            if m.group(3): out.append("else"); out.append(m.group(3))
            out.append("end"); continue
        m = re.match(r"^((?:while\s+.+?\s+do)|(?:for\s+each\s+.+?\s+do)|(?:repeat\s+.+?\s+times))\s+(.+?)\s+end$", s, re.I)
        if m:
            out += [m.group(1), m.group(2), "end"]; continue
        m = re.match(r"^(function\s+\w+\s*\([^)]*\))\s+(.+?)\s+end$", s, re.I)
        if m:
            out += [m.group(1), m.group(2), "end"]; continue
        out.append(line)
    return out

def _expr(text, n):
    toks = tokenize(text, n); p = _E(toks, n, text); v = p.or_()
    if p.i != len(toks): raise Err(f"I don't understand \"{text}\".", n)
    return v
class _E:
    def __init__(self, t, n, text): self.t, self.i, self.n, self.text = t, 0, n, text
    def peek(self): return self.t[self.i] if self.i < len(self.t) else (None, None)
    def take(self): x = self.peek(); self.i += 1; return x
    def eat(self, v):
        if self.peek()[1] == v and self.peek()[0] in ("op", "kw"): self.i += 1; return True
        return False
    def or_(self):
        a = self.and_()
        while self.eat("or"): a = ("bin", "or", a, self.and_())
        return a
    def and_(self):
        a = self.not_()
        while self.eat("and"): a = ("bin", "and", a, self.not_())
        return a
    def not_(self):
        if self.eat("not"): return ("not", self.not_())
        return self.cmp()
    def cmp(self):
        a = self.add()
        while self.peek()[1] in ("==", "!=", "<", ">", "<=", ">=", "=") and self.peek()[0] == "op":
            o = self.take()[1]; a = ("bin", "==" if o == "=" else o, a, self.add())
        return a
    def add(self):
        a = self.mul()
        while self.peek()[1] in ("+", "-") and self.peek()[0] == "op": o = self.take()[1]; a = ("bin", o, a, self.mul())
        return a
    def mul(self):
        a = self.un()
        while self.peek()[1] in ("*", "/", "%") and self.peek()[0] == "op": o = self.take()[1]; a = ("bin", o, a, self.un())
        return a
    def un(self):
        if self.eat("-"): return ("neg", self.un())
        return self.atom()
    def atom(self):
        k, v = self.take()
        if k in ("num", "str"): return ("lit", v)
        if k == "kw" and v in ("true", "false", "nothing"): return ("lit", {"true": True, "false": False, "nothing": None}[v])
        if k == "id":
            if self.eat("("):
                args = []
                if not self.eat(")"):
                    while True:
                        args.append(self.or_())
                        if self.eat(")"): break
                        if not self.eat(","): raise Err("Expected a comma or ) here.", self.n)
                return ("call", v, args)
            e = ("var", v)
            return self.index(e)
        if k == "op" and v == "[":
            items = []
            if not self.eat("]"):
                while True:
                    items.append(self.or_())
                    if self.eat("]"): break
                    if not self.eat(","): raise Err("Expected a comma or ] here.", self.n)
            return ("list", items)
        if k == "op" and v == "(":
            # (show files) runs a command and yields its text; (1 + 2) is arithmetic
            save = self.i; depth = 1; j = self.i; words = []
            while j < len(self.t) and depth:
                if self.t[j][1] == "(" and self.t[j][0] == "op": depth += 1
                elif self.t[j][1] == ")" and self.t[j][0] == "op": depth -= 1
                if depth: words.append(self.t[j])
                j += 1
            if words and words[0][0] in ("id", "kw") and not _is_expr(words):
                self.i = j
                return ("cmdexpr", " ".join(_tok_text(w) for w in words))
            e = self.or_()
            if not self.eat(")"): raise Err("A closing ) is missing.", self.n)
            return self.index(e)
        raise Err(f"I don't understand \"{self.text}\".", self.n)
    def index(self, e):
        while self.eat("["):
            i = self.or_()
            if not self.eat("]"): raise Err("A closing ] is missing.", self.n)
            e = ("index", e, i)
        return e
def _tok_text(w): return f'"{w[1]}"' if w[0] == "str" else str(w[1])
def _is_expr(ws):
    if len(ws) == 1: return True
    return any(w[0] == "op" and w[1] in ("+", "*", "%", "==", "!=", "<", ">", "<=", ">=", "(") for w in ws)

BUILTINS = {
    "length": lambda x: len(x), "number": lambda x: float(x) if "." in str(x) else int(x), "text": lambda x: "" if x is None else str(x),
    "upper": lambda s: str(s).upper(), "lower": lambda s: str(s).lower(), "trim": lambda s: str(s).strip(),
    "lines": lambda s: str(s).splitlines(), "words": lambda s: str(s).split(), "split": lambda s, d=" ": str(s).split(d), "join": lambda x, d=" ": d.join(map(str, x)),
    "contains": lambda a, b: b in a, "replace": lambda s, a, b: str(s).replace(a, b), "range": lambda *a: list(range(*a)), "append": lambda l, v: (l.append(v), l)[1],
    "sum": sum, "min": min, "max": max, "abs": abs, "round": round, "sorted": sorted, "exists": lambda p: os.path.exists(os.path.expanduser(str(p))),
    "read_file": lambda p: open(os.path.expanduser(str(p)), encoding="utf8", errors="replace").read(),
    "write_file": lambda p, t: (open(os.path.expanduser(str(p)), "w", encoding="utf8").write(str(t)), True)[1],
    "env": lambda k, d=None: os.environ.get(str(k), d), "json_parse": json.loads, "json_text": json.dumps,
}
class Interp:
    def __init__(self, m): self.m = m; self.scopes = [m.vars]
    def lookup(self, name):
        for s in reversed(self.scopes):
            if name in s: return s[name]
        if name in os.environ: return os.environ[name]
        raise Err(f"\"{name}\" hasn't been set yet.")
    def ev(self, e):
        k = e[0]
        if k == "lit": return e[1]
        if k == "var": return self.lookup(e[1])
        if k == "neg": return -self.ev(e[1])
        if k == "not": return not self.ev(e[1])
        if k == "list": return [self.ev(x) for x in e[1]]
        if k == "index":
            try: return self.ev(e[1])[self.ev(e[2])]
            except (IndexError, KeyError, TypeError) as x: raise Err(f"That item doesn't exist: {x}")
        if k == "cmdexpr":
            t, rc = self.m.capture_of(self.m.expand(e[1])); return t
        if k == "call": return self.call(e[1], [self.ev(a) for a in e[2]])
        if k == "bin":
            o = e[1]
            if o == "and": return self.ev(e[2]) and self.ev(e[3])
            if o == "or": return self.ev(e[2]) or self.ev(e[3])
            a, b = self.ev(e[2]), self.ev(e[3])
            try:
                if o == "+":
                    if isinstance(a, str) or isinstance(b, str): return _s(a) + _s(b)
                    return a + b
                return {"-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "%": lambda: a % b, "==": lambda: a == b, "!=": lambda: a != b, "<": lambda: a < b, ">": lambda: a > b, "<=": lambda: a <= b, ">=": lambda: a >= b}[o]()
            except ZeroDivisionError: raise Err("You can't divide by zero.")
            except TypeError: raise Err(f"Those can't be combined with {o}: {_s(a)!r} and {_s(b)!r}")
        raise Err("Unknown expression.")
    def call(self, name, args):
        f = self.m.funcs.get(name)
        if f:
            params, body = f
            if len(params) != len(args): raise Err(f"{name} takes {len(params)} value(s), and got {len(args)}.")
            self.scopes.append(dict(zip(params, args)))
            try: self.run(body)
            except _Ret as r: return r.v
            finally: self.scopes.pop()
            return None
        if name in BUILTINS:
            try: return BUILTINS[name](*args)
            except (TypeError, ValueError) as x: raise Err(f"{name} couldn't use those values: {x}")
            except OSError as x: raise Err(f"{name} failed: {x.strerror}")
        raise Err(f"There's no function called {name}.")
    def run(self, body):
        for s in body: self.stmt(s)
    def stmt(self, s):
        k = s[0]
        if k == "set":
            v = self.ev(s[3])
            for sc in reversed(self.scopes[1:]):
                if s[2] in sc: sc[s[2]] = v; return
            self.scopes[-1][s[2]] = v
        elif k == "print": self.m.say(_s(self.ev(s[2])))
        elif k == "cmd":
            line = _interp_vars(s[2], self)
            rc = self.m.run_chain(line)
        elif k == "if":
            for cond, b in s[2]:
                if self.ev(cond): self.run(b); return
            self.run(s[3])
        elif k in ("while", "repeat", "for"):
            if k == "while":
                guard = 0
                while self.ev(s[2]):
                    try: self.run(s[3])
                    except _Brk: break
                    except _Cont: pass
                    guard += 1
                    if guard > 1_000_000: raise Err("This loop ran over a million times, so Mercury stopped it.", s[1])
            else:
                seq = range(int(self.ev(s[2]))) if k == "repeat" else self.ev(s[3])
                if isinstance(seq, str): seq = seq.splitlines()
                for it in seq:
                    if k == "for": self.scopes[-1][s[2]] = it
                    try: self.run(s[-1])
                    except _Brk: break
                    except _Cont: pass
        elif k == "func": self.m.funcs[s[2]] = (s[3], s[4])
        elif k == "return": raise _Ret(self.ev(s[2]))
        elif k == "break": raise _Brk()
        elif k == "continue": raise _Cont()
def _s(v):
    if v is None: return "nothing"
    if v is True: return "true"
    if v is False: return "false"
    return str(v)
def _interp_vars(line, it):
    def rep(m):
        n = m.group(1)
        try: return _s(it.lookup(n))
        except MercuryError: return m.group(0)
    return re.sub(r"\$(\w+)", rep, line)
def parse_source(src):
    return Parser(src).block()
def run_source(m, src):
    Interp(m).run(parse_source(src))
def run_file(m, path):
    with open(path, encoding="utf8") as f: src = f.read()
    run_source(m, src)
def compile_file(path, out=None):
    """Checks a script and writes its parsed form, so errors surface before it ever runs."""
    with open(path, encoding="utf8") as f: tree = parse_source(f.read())
    out = out or os.path.splitext(path)[0] + ".mbc"
    with open(out, "w") as f: json.dump({"mercury_bytecode": 1, "tree": tree}, f)
    return out
def run_compiled(m, path):
    with open(path) as f: d = json.load(f)
    if d.get("mercury_bytecode") != 1: raise MercuryError("That isn't a compiled Mercury file.")
    Interp(m).run([_retuple(s) for s in d["tree"]])
NODE_KINDS = {"lit", "var", "neg", "not", "list", "index", "cmdexpr", "call", "bin", "set", "print", "cmd", "if", "while", "repeat", "for", "func", "return", "break", "continue"}
def _retuple(x):
    if isinstance(x, list):
        if x and isinstance(x[0], str) and x[0] in NODE_KINDS: return tuple(_retuple(i) for i in x)
        return [_retuple(i) for i in x]
    return x
