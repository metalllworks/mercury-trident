"""Product keys. Home editions are free; Pro and Ultimate need a 12-character key (shown as XXXX-XXXX-XXXX).

Mercury ships only a slow hash of every valid key (/usr/share/mercury/keys.json, written by tools/mercury-keygen),
so the system can check a key but nothing on it can make one. An Ultimate key also unlocks Pro."""
import hashlib, json, re, urllib.request
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O or 1/I to mistype
RANK = {"home": 0, "pro": 1, "ultimate": 2}
KEYS = "/usr/share/mercury/keys.json"
def normalize(key): return "".join(c for c in key.upper() if c in ALPHABET)
def pretty(key): k = normalize(key); return "-".join(k[i:i + 4] for i in range(0, len(k), 4))
def digest(key): return hashlib.scrypt(normalize(key).encode(), salt=b"mercury-1-product-key", n=2 ** 14, r=8, p=1, dklen=32).hex()
def key_edition(key, path=KEYS):
    """The edition a key unlocks, such as "Pro. For CS", or None if it isn't a real key. The key picks the edition."""
    if len(normalize(key)) != 12: return None
    try: table = json.load(open(path))
    except (OSError, ValueError): return None
    e = table.get(digest(key)) if isinstance(table, dict) else None
    if not isinstance(e, str) and path == KEYS: e = issued_edition(key)   # made by the shop after this copy of Mercury was built
    return {"pro": "Mercury 1 Pro", "ultimate": "Mercury 1 Ultimate"}.get(e, e) if isinstance(e, str) else None
WEB = "/usr/lib/quicksilver/cinnabar/web/lib/cinnabar.js"
EDITIONS = ("Mercury 1 Pro", "Mercury 1 Ultimate", "Pro. but MORE Pro", "Ult. For Pros", "Pro. For CS", "Ult. For CS", "Pro. For Education", "Ult. For Education")
def issued_edition(key, web=WEB):
    """The edition of a key the shop made, asked of the Cinnabar server with the same one-way hash activation sends. None offline."""
    try:
        src = open(web).read(); url = re.search(r'url:\s*"(https://[^"]+)"', src).group(1); anon = re.search(r'key:\s*"([^"]+)"', src).group(1)
        body = json.dumps({"p_code": hashlib.sha256(b"mercury-redeem:" + normalize(key).encode()).hexdigest()}).encode()
        req = urllib.request.Request(url.rstrip("/") + "/rest/v1/rpc/mk_key_edition", body, {"apikey": anon, "Authorization": "Bearer " + anon, "Content-Type": "application/json"})
        e = json.loads(urllib.request.urlopen(req, timeout=10).read())
    except (OSError, ValueError, AttributeError): return None
    return e if e in EDITIONS else None
def _machine():
    for p in ("/sys/class/dmi/id/product_uuid", "/etc/machine-id"):
        try: v = open(p).read().strip()
        except OSError: continue
        if v and set(v.replace("-", "").lower()) not in ({"0"}, {"f"}): return hashlib.sha256(b"mercury-machine:" + v.lower().encode()).hexdigest()
    return None
def redeem(key, web=WEB):
    """(ok, message): binds this key to this PC on the Cinnabar server. A key works on one PC; the same PC can use it again."""
    try:
        src = open(web).read(); url = re.search(r'url:\s*"(https?://[^"]+)"', src).group(1); anon = re.search(r'key:\s*"([^"]+)"', src).group(1)
    except (OSError, AttributeError): return False, "This copy of Mercury can't reach the activation server."
    m = _machine()
    if not m: return False, "This PC has no hardware id to activate against."
    body = json.dumps({"p_code": hashlib.sha256(b"mercury-redeem:" + normalize(key).encode()).hexdigest(), "p_machine": m}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/rest/v1/rpc/mk_redeem", body, {"apikey": anon, "Authorization": "Bearer " + anon, "Content-Type": "application/json"})
    try: r = json.loads(urllib.request.urlopen(req, timeout=15).read())
    except (OSError, ValueError): return False, "Connect to the internet to activate. Each key works on one PC."
    return (True, "Activated.") if r == "ok" else (False, "That key has already been used on another PC.")
def key_tier(key, path=KEYS):
    e = key_edition(key, path); return tier_of(e) if e else None
def check(tier, key, path=KEYS):
    """(ok, message) for installing this tier with this key."""
    if RANK.get(tier, 0) == 0: return True, "Home is free. No key needed."
    k = normalize(key)
    if not k: return False, f"{tier.capitalize()} needs a product key. Home is free."
    if len(k) != 12: return False, f"A key has 12 letters and numbers. This one has {len(k)}."
    got = key_tier(k, path)
    if got is None: return False, "That key isn't valid. Check it for typos."
    if RANK[got] < RANK[tier]: return False, f"That is a {got.capitalize()} key. It can't unlock {tier.capitalize()}."
    return True, f"{got.capitalize()} key accepted."
# What each tier unlocks. Numbers are limits; the rest are features a lower tier doesn't have at all.
PERKS = {"home": dict(model="Lite", excursion=2, desks=3), "pro": dict(model="Normal", excursion=5, desks=6), "ultimate": dict(model="Max", excursion=10, desks=9)}
NEEDS = {"screen_record": "pro", "sandbox": "pro", "sandbox_offline": "ultimate", "instant_replay": "ultimate"}
def tier_of(edition):
    """home, pro or ultimate for an edition name such as "Pro. For CS". (/usr/lib/mercury/tier applies the same rule in sh.)"""
    return "ultimate" if "Ult" in edition else "pro" if "Pro." in edition or edition.endswith(" Pro") or "MORE Pro" in edition else "home"
def tier():
    try: return tier_of(open("/etc/mercury/edition").read().strip())
    except OSError: return "home"
def perk(name): return PERKS[tier()][name]
def has(feature): return RANK[tier()] >= RANK[NEEDS.get(feature, "home")]
if __name__ == "__main__":   # self-check
    import os, tempfile
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "k.json"); json.dump({digest("ABCD-EFGH-JKLM"): "pro", digest("UUUUUUUUUUUU"): "ultimate"}, open(p, "w"))
        assert check("home", "", p)[0] and not check("pro", "", p)[0] and not check("pro", "ABCD", p)[0]
        assert check("pro", "abcd efgh jklm", p)[0] and not check("ultimate", "ABCDEFGHJKLM", p)[0]
        assert check("pro", "UUUUUUUUUUUU", p)[0] and check("ultimate", "UUUU-UUUU-UUUU", p)[0] and not check("pro", "ABCDEFGHJKLN", p)[0]
        assert pretty("abcdefghjklm") == "ABCD-EFGH-JKLM"
        assert [tier_of(e) for e in ("Mercury 1 Home", "Home For Pros", "Mercury 1 Pro", "Pro. but MORE Pro", "Pro. For CS", "Ult. For Pros", "Mercury 1 Ultimate")] == ["home", "home", "pro", "pro", "pro", "ultimate", "ultimate"]
    print("ok")
