"""The command registry. Every command carries the six facts `tldr` and `explain` must give."""
from dataclasses import dataclass, field
READS = "Nothing. It only reads information."
@dataclass
class Command:
    name: str; what: str; run: object = None
    changes: str = READS; priv: str = "normal"; reversible: str = "Nothing to undo."; risk: str = "None."
    example: str = ""; tech: str = ""; aliases: tuple = (); group: str = "General"; destructive: bool = False; rank: int = 500
    takes_args: bool = True; hidden: bool = False
    def perm_text(self): return {"normal": "Normal: any user.", "limitless": "Limitless (administrator).", "god": "Godmode."}[self.priv]
REG: dict = {}
ALIAS: dict = {}
def add(c):
    REG[c.name] = c
    for a in c.aliases: ALIAS[a] = c.name
    return c
def C(name, what, run=None, **kw):
    kw.setdefault("example", name); return add(Command(name, what, run, **kw))
def explain_text(c, detail=False):
    s = [f"{c.name}: {c.what}", f"  What it changes: {c.changes}", f"  Permissions: {c.perm_text()}", f"  Can it be undone? {c.reversible}", f"  Risks: {c.risk}", f"  Example: {c.example}"]
    if detail and c.tech: s.append(f"  Technical detail: {c.tech}")
    if detail and c.aliases: s.append("  Also understood as: " + ", ".join(c.aliases))
    return "\n".join(s)
