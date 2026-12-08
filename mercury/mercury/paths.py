"""Natural-language paths. All of these name the same file:
     home/Documents/Notes.txt            Mercury/home/Documents/Notes.txt
     Notes.txt in Documents in Home      home in the Mercury folder, Documents folder, Notes.txt
   If several files match, the resolver returns them all and the caller asks which one was meant."""
import os, re
from .errors import NotFound, Ambiguous
FILLER = {"the", "my", "folder", "directory", "file", "called", "named", "drive"}
SKIP_DIRS = {".cache", ".git", "node_modules", "__pycache__", ".local/share/Trash", ".var", ".steam"}
SEARCH_LIMIT = 200_000
_LEADING = re.compile(r"^(?:in|inside|within|from|at)\s+", re.I)

def _clean(part):
    """The same words without filler like "the", "my" or "folder". Only used when the literal name doesn't exist,
    so a file really called "My Long Name.txt" still works."""
    words = [w for w in part.strip().strip("\"'").split() if w]
    while len(words) > 1 and words[0].lower() in FILLER: words.pop(0)
    while len(words) > 1 and words[-1].lower() in FILLER: words.pop()
    return " ".join(words)
def _raw(part): return part.strip().strip("\"'")

def to_chain(text):
    """Turns any phrasing into an ordered list of components, outermost first."""
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'": t = t[1:-1]
    if "/" in t and not re.search(r"\s(in|inside|under)\s", t, re.I) and "," not in t:
        return ([os.sep] if t.startswith("/") else []) + [c for c in t.split("/") if c]
    chain = []
    # commas read outermost-first; " in " inside a clause reads innermost-first
    for clause in [c for c in re.split(r"\s*,\s*", t) if c.strip()]:
        parts = [p for p in re.split(r"\s+(?:in|inside|under|within)\s+", clause, flags=re.I) if p.strip()]
        chain.extend(_raw(p) for p in reversed(parts))
    return [c for c in chain if c]

def _root_rewrite(chain, home):
    """Maps Mercury's friendly roots onto the real filesystem. Returns (base, rest) or None."""
    if not chain: return None
    low = [_clean(c).lower() for c in chain]
    if chain[0] == os.sep: return os.sep, chain[1:]
    if low[0] in ("mercury", "mercury:"):
        rest = chain[1:]
        if rest and rest[0].lower() in ("home", "~"): return home, rest[1:]
        return os.sep, rest
    if low[0] in ("~", "home"): return home, chain[1:]
    # "home in the Mercury folder" arrives innermost-first, so Mercury can land second
    if len(low) >= 2 and low[1] == "mercury" and low[0] == "home": return home, chain[2:]
    return None

def _match_child(base, name):
    """Case-insensitive child lookup; an exact match wins. Tolerates a missing extension if it is unique."""
    try: entries = os.listdir(base)
    except OSError: entries = None
    for nm in dict.fromkeys((name, _clean(name))):
        exact = os.path.join(base, nm)
        if os.path.lexists(exact): return [exact]
        if entries is None: continue
        low = nm.lower()
        same = [e for e in entries if e.lower() == low]
        if same: return [os.path.join(base, e) for e in same]
        stem = [e for e in entries if os.path.splitext(e)[0].lower() == low]
        if stem: return [os.path.join(base, e) for e in stem]
    return []

def _walk_chain(base, chain):
    current = [base]
    for comp in chain:
        nxt = []
        for b in current:
            if comp == "..": nxt.append(os.path.dirname(b.rstrip(os.sep)) or os.sep)
            elif comp == ".": nxt.append(b)
            elif os.path.isdir(b): nxt.extend(_match_child(b, comp))
        current = nxt
        if not current: return []
    return current

def mounted_volumes():
    """Mounted volumes by label or mount-point name, including network mounts under gvfs."""
    vols = {}
    try:
        for line in open("/proc/mounts"):
            mp = line.split()[1].replace("\\040", " ")
            if mp.startswith(("/media/", "/mnt/", "/run/media/")): vols[os.path.basename(mp).lower()] = mp
    except OSError: pass
    g = f"/run/user/{os.getuid()}/gvfs"
    if os.path.isdir(g):
        for e in os.listdir(g): vols[e.lower()] = os.path.join(g, e)
    return vols

def search_tree(root, name, limit=SEARCH_LIMIT, exact=True, hidden=True):
    """Finds name beneath root. exact compares the whole name or the name without extension.
    hidden=False skips dot-folders and dot-files (app data, caches), as the start menu wants."""
    out, seen, low = [], 0, name.lower()
    for dp, dns, fns in os.walk(root, onerror=lambda e: None):
        rel = os.path.relpath(dp, root)
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not os.path.join(rel, d).startswith(".local/share/Trash") and (hidden or not d.startswith("."))]
        for n in dns + fns:
            if not hidden and n.startswith("."): continue
            seen += 1
            l = n.lower()
            if (l == low or os.path.splitext(l)[0] == low) if exact else low in l: out.append(os.path.join(dp, n))
        if seen > limit: break
    return out

def candidates(text, cwd=None, home=None):
    home = home or os.path.expanduser("~"); cwd = cwd or os.getcwd(); t = _LEADING.sub("", text.strip())
    if t.startswith("~"): t = home + t[1:]
    chain = to_chain(t)
    if not chain: return []
    r = _root_rewrite(chain, home)
    if r:
        base, rest = r
        return sorted(set(_walk_chain(base, rest)))
    found = _walk_chain(cwd, chain)
    if found: return sorted(set(found))
    if cwd != home:
        found = _walk_chain(home, chain)
        if found: return sorted(set(found))
    vols = mounted_volumes()
    if _clean(chain[0]).lower() in vols:
        return sorted(set(_walk_chain(vols[_clean(chain[0]).lower()], chain[1:])))
    # A bare name or a partial path: look anywhere in the user's files
    hits = search_tree(home, _clean(chain[-1]))
    if len(chain) > 1:
        want = [_clean(c).lower() for c in chain]
        hits = [h for h in hits if _endswith(h, want)]
    return sorted(set(hits))

def _endswith(path, comps):
    parts = [p.lower() for p in path.split(os.sep)]
    it = iter(reversed(parts[:-1]))
    return all(c in it for c in reversed(comps[:-1]))

def resolve(text, cwd=None, home=None):
    """Exactly one existing path, or a clear error. Several matches raise Ambiguous and never pick silently."""
    c = candidates(text, cwd, home)
    if not c: raise NotFound(f"I couldn't find \"{text}\".", f"find file {to_chain(text)[-1] if to_chain(text) else text}")
    if len(c) > 1: raise Ambiguous(f"More than one match for \"{text}\". Which one do you mean?", c)
    return c[0]

def resolve_new(text, cwd=None, home=None):
    """Destination for something that may not exist yet: resolve the parent, keep the last component."""
    home = home or os.path.expanduser("~"); cwd = cwd or os.getcwd(); t = _LEADING.sub("", text.strip())
    if t.startswith("~"): t = home + t[1:]
    chain = to_chain(t)
    if not chain: raise NotFound("Please name the file or folder.")
    existing = candidates(t, cwd, home) if len(chain) > 1 or chain[0] in ("~", "home") else []
    if len(existing) == 1: return existing[0]
    if len(existing) > 1: raise Ambiguous(f"More than one match for \"{text}\". Which one do you mean?", existing)
    r = _root_rewrite(chain, home)
    if r: base, rest = r
    else: base, rest = cwd, chain
    if not rest: return base
    parents = _walk_chain(base, rest[:-1]) if rest[:-1] else [base]
    if not parents and not r and home != cwd: parents = _walk_chain(home, rest[:-1])
    if len(parents) > 1: raise Ambiguous(f"More than one folder matches \"{text}\". Which one do you mean?", parents)
    if parents: return os.path.join(parents[0], rest[-1])
    return os.path.join(base, *rest)  # parents created by the caller when it makes sense
