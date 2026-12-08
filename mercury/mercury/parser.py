"""Turns what someone typed into a command plus arguments.
Order: exact phrase, registered alias, canonical prefix, then (only for non-destructive commands) flexible word
order and fuzzy matching. Destructive commands never match fuzzily: spelling variants must be registered explicitly.
Godmode turns all leniency off: the exact command name or an exact alias, nothing else."""
import difflib, re
from .errors import MercuryError, Ambiguous
from .registry import REG, ALIAS
FILLERS = {"please", "my", "the", "a", "an", "me", "kindly", "just", "now", "for", "pls"}
LEAD_INS = ("can you ", "could you ", "would you ", "i want to ", "i need to ", "i'd like to ", "let me ", "help me ", "go ahead and ")
SPELLING = {"gelp": "help", "hlep": "help", "annhilate": "annihilate", "anihilate": "annihilate", "annihalate": "annihilate", "evicerate": "eviscerate", "eviserate": "eviscerate",
            "obliterrate": "obliterate", "oblitterate": "obliterate", "obliterate": "obliterate", "destory": "destroy", "delte": "delete", "deleet": "delete", "terminte": "terminate",
            "instal": "install", "isntall": "install", "uninstal": "uninstall", "shwo": "show", "sho": "show", "opne": "open", "storge": "storage", "proceses": "processes", "processess": "processes",
            "memmory": "memory", "memroy": "memory", "netowrk": "network", "wfi": "wifi", "wi-fi": "wifi", "blutooth": "bluetooth", "bluetoth": "bluetooth", "resart": "restart", "shutdwon": "shutdown", "limitles": "limitless", "godmod": "godmode", "explian": "explain"}
# Plain-language requests that mean a specific command. {0} is the captured argument.
PHRASES = [
    (r"^connect to (?:the |a )?(?:server|computer|machine)(?: at)?(?: ip)? (\S+)$", "ssh to", "{0}"), (r"^show (?:me )?(?:my )?ip(?: address)?$", "show ip address", ""),
    (r"^is (\S+) (?:online|up|reachable|working)\??$", "ping", "{0}"),
    (r"^show (?:my )?storage$", "show drives", ""), (r"^(?:how much )?(?:free )?(?:storage|disk space|space)(?: do i have| is left)?\??$", "disk usage", ""),
    (r"^what(?:'s| is) using (?:my )?(?:ram|memory)\??$", "memory usage", ""), (r"^what(?:'s| is) using (?:my )?cpu\??$", "cpu usage", ""),
    (r"^(?:what(?:'s| is) )?(?:my )?ip(?: address)?\??$", "show ip address", ""),
    (r"^connect to wi-?fi$", "connect to", ""), (r"^connect to wi-?fi (.+)$", "connect to", "{0}"),
    (r"^find my (.+)$", "find file", "{0}"), (r"^where(?: is|'s) (?:my )?(.+?)\??$", "find file", "{0}"),
    (r"^install (?!application\b|package\b|driver\b|mercury update\b|updates$)(.+)$", "install application", "{0}"), (r"^(?:uninstall|remove) (?!application\b|package\b|driver\b|repository\b)(.+)$", "uninstall application", "{0}"),
    (r"^(?:turn|switch) wi-?fi on$", "wifi on", ""), (r"^(?:turn|switch) wi-?fi off$", "wifi off", ""), (r"^(?:turn|switch) bluetooth on$", "bluetooth on", ""), (r"^(?:turn|switch) bluetooth off$", "bluetooth off", ""),
    (r"^turn (?:the )?volume (?:up|down) to (\d+)$", "volume", "{0}"), (r"^set (?:the )?volume to (\d+)$", "volume", "{0}"),
    (r"^(?:turn off|shut down|power off)(?: (?:the|my) computer)?$", "shutdown", ""), (r"^(?:reboot|restart)(?: (?:the|my) computer)?$", "restart computer", ""),
    (r"^what time is it\??$", "show time", ""), (r"^how long has (?:this|my computer) been on\??$", "show uptime", ""), (r"^am i online\??$", "test connection", ""), (r"^is (?:my )?internet working\??$", "test connection", ""),
    (r"^what does (.+) do\??$", "what does", "{0}"), (r"^command meaning (.+)$", "what does", "{0}"), (r"^lock(?: my)?(?: computer| screen)?$", "lock system", ""),
    (r"^empty(?: the| my)? (?:trash|bin|recycle bin)$", "empty recycle bin", ""), (r"^show (?:the |my )?(?:trash|bin|recycle bin)$", "show recycle bin", ""),
]
_names = None
def _index():
    global _names
    if _names is None or len(_names) != len(REG) + len(ALIAS):
        _names = {**{n: n for n in REG}, **ALIAS}
    return _names

def split_words(line):
    """Words with their original spelling, so file names keep their case. Quotes group words."""
    out = []
    for m in re.finditer(r'"([^"]*)"|\'([^\']*)\'|(\S+)', line):
        out.append(m.group(1) if m.group(1) is not None else m.group(2) if m.group(2) is not None else m.group(3))
    return out
def normal(w):
    w = w.lower().rstrip("?!.,") if len(w) > 1 else w.lower()
    return SPELLING.get(w, w)

class Match:
    def __init__(self, cmd, args, note=None): self.cmd, self.args, self.note = cmd, args, note

def _argstr(raw_rest, line):
    return " ".join(raw_rest).strip()

def parse(line, strict=False):
    line = line.strip()
    if not line: return None
    names = _index()
    if strict: return _parse_strict(line, names)
    low = line.lower()
    for li in LEAD_INS:
        if low.startswith(li): line = line[len(li):]; low = line.lower(); break
    # 1. plain-language phrases
    for pat, cmd, tmpl in PHRASES:
        m = re.match(pat, low, re.I)
        if m:
            args = ""
            if m.groups():
                a = re.match(pat, line, re.I)
                args = tmpl.format(*(g for g in a.groups()))
            return Match(REG[cmd], args)
    raw = split_words(line)
    norm = [normal(w) for w in raw]
    # 2. longest registered name at the start, ignoring filler words between its words
    best = _longest_prefix(raw, norm, names)
    if best: return best
    # 3. the same, after removing filler words anywhere near the front
    keep = [i for i, w in enumerate(norm) if w not in FILLERS]
    r2, n2 = [raw[i] for i in keep], [norm[i] for i in keep]
    if r2:
        best = _longest_prefix(r2, n2, names)
        if best: return best
    # 4. flexible word order, for commands that can't destroy anything
    fl = _flexible(r2, n2)
    if fl: return fl
    # 5. a likely typo, again only for non-destructive commands
    return _fuzzy(line, n2)

def _longest_prefix(raw, norm, names):
    for n in range(min(len(norm), 7), 0, -1):
        phrase = " ".join(norm[:n])
        if phrase in names:
            return Match(REG[names[phrase]], " ".join(raw[n:]))
    return None

def _flexible(raw, norm):
    words = set(norm); cands = []
    for name, c in REG.items():
        if c.destructive or c.hidden: continue
        cw = name.split()
        if len(cw) >= 2 and all(w in words for w in cw): cands.append((len(cw), c, cw))
    if not cands: return None
    top = max(x[0] for x in cands); best = [x for x in cands if x[0] == top]
    if len(best) > 1: raise Ambiguous("That could mean a few things. Which one?", [b[1].name for b in best])
    _, c, cw = best[0]; rest = list(zip(raw, norm)); rem = []
    used = list(cw)
    for r, n in rest:
        if n in used: used.remove(n)
        else: rem.append(r)
    return Match(c, " ".join(rem))

def _fuzzy(line, norm):
    text = " ".join(norm)
    safe = [n for n, c in REG.items() if not c.destructive and not c.hidden]
    for n in range(min(len(norm), 5), 0, -1):
        head = " ".join(norm[:n])
        hit = difflib.get_close_matches(head, safe, n=3, cutoff=0.8)
        if not hit: continue
        scored = sorted(((difflib.SequenceMatcher(None, head, h).ratio(), h) for h in hit), reverse=True)
        # One clear winner gets corrected. A close race gets a question, never a guess.
        if len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.04:
            return Match(REG[scored[0][1]], " ".join(split_words(line)[n:]), note=f"I took that as: {scored[0][1]}")
        raise Ambiguous("Did you mean one of these?", [h for _, h in scored])
    # A near-miss of a destructive command is never run. It only gets a question.
    danger = [n for n, c in REG.items() if c.destructive]
    near = difflib.get_close_matches(norm[0] if norm else text, danger, n=3, cutoff=0.75)
    if near: raise MercuryError(f"I don't know \"{norm[0]}\". Because it looks like a command that removes things, I won't guess.", f"type it exactly: {near[0]}", "M301")
    return None

def _parse_strict(line, names):
    raw = split_words(line); low = [w.lower() for w in raw]
    for n in range(min(len(low), 7), 0, -1):
        phrase = " ".join(low[:n])
        if phrase in REG: return Match(REG[phrase], " ".join(raw[n:]))
    return None

def suggestions(text, n=3):
    return difflib.get_close_matches(text.lower(), list(REG), n=n, cutoff=0.45)
