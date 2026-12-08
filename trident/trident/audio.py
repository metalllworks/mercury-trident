"""Sound devices through pipewire-pulse: outputs and inputs as the ports people recognise (Speakers, Headphones, a
monitor's HDMI), the card profiles behind them, and switching that also moves whatever is already playing or recording."""
import json, subprocess

def _pa(*a):
    try: return subprocess.run(["pactl", *a], capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.TimeoutExpired): return None

def _list(kind):
    r = _pa("-f", "json", "list", kind)
    try: return json.loads(r.stdout) if r and r.returncode == 0 else []
    except ValueError: return []

def _default(which):
    r = _pa(f"get-default-{which}"); return r.stdout.strip() if r and r.returncode == 0 else ""

def devices(kind):
    """kind 'sink' or 'source'. One entry per usable port: {id, sink, port, label, default}. Monitors are left out."""
    dflt, res = _default(kind), []
    for d in _list(kind + "s"):
        if kind == "source" and (d.get("monitor_of_sink") not in (None, "", "n/a") or (d.get("properties") or {}).get("device.class") == "monitor"): continue
        desc = d.get("description") or d["name"]; ports = [p for p in d.get("ports") or [] if p.get("availability") != "not available"]
        if not ports: res.append(dict(id=d["name"], sink=d["name"], port=None, label=desc, default=d["name"] == dflt)); continue
        for p in ports:
            res.append(dict(id=f'{d["name"]}#{p["name"]}', sink=d["name"], port=p["name"], label=f'{p.get("description") or p["name"]} — {desc}',
                            default=d["name"] == dflt and d.get("active_port") == p["name"]))
    if res and not any(x["default"] for x in res):
        for x in res:
            if x["sink"] == dflt: x["default"] = True; break
    seen = {}
    for x in res:   # two identical cards would otherwise read the same
        seen[x["label"]] = seen.get(x["label"], 0) + 1
        if seen[x["label"]] > 1: x["label"] += f' ({seen[x["label"]]})'
    return res

def use(kind, dev):
    """Make dev (an entry from devices) the default, select its port and move every running stream onto it."""
    if dev["port"]: _pa(f"set-{kind}-port", dev["sink"], dev["port"])
    _pa(f"set-default-{kind}", dev["sink"])
    streams = "sink-inputs" if kind == "sink" else "source-outputs"
    for s in _list(streams):
        _pa(f"move-{streams[:-1]}", str(s["index"]), dev["sink"])

def volume(kind):
    """(percent, muted) of the default sink or source; None when there is none."""
    n = _default(kind)
    for d in _list(kind + "s"):
        if d["name"] == n:
            v = [int(str(c.get("value_percent", "0%")).rstrip("%")) for c in (d.get("volume") or {}).values()] or [0]
            return max(v), bool(d.get("mute"))
    return None

def set_volume(kind, pct): _pa(f"set-{kind}-volume", f"@DEFAULT_{kind.upper()}@", f"{int(max(0, min(pct, 150)))}%")
def set_mute(kind, on): _pa(f"set-{kind}-mute", f"@DEFAULT_{kind.upper()}@", "1" if on else "0")

def cards():
    """[{name, label, active, profiles: [(name, label)]}] with only the profiles that can work right now."""
    res = []
    for c in _list("cards"):
        pr = c.get("profiles") or {}
        opts = [(n, p.get("description") or n) for n, p in pr.items() if p.get("available", True) and n != "pro-audio"]
        res.append(dict(name=c["name"], label=(c.get("properties") or {}).get("device.description") or c["name"], active=c.get("active_profile"), profiles=opts))
    return res

def set_profile(card, profile): _pa("set-card-profile", card, profile)

if __name__ == "__main__":
    for k in ("sink", "source"):
        for d in devices(k): print(k, "*" if d["default"] else " ", d["label"], "|", d["id"])
    print("volume", volume("sink"), "mic", volume("source"))
    for c in cards(): print("card", c["label"], c["active"], [p[0] for p in c["profiles"]])
