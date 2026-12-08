"""Mercury and Quicksilver working as one: the desktop reads the browser's bookmarks, history and open tabs (read-only),
including the tabs on the user's other devices that Quicksilver syncs through Cinnabar, and opens pages in the browser."""
import json, os, sqlite3, subprocess
DATA = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "quicksilver", "data")

def _db():
    p = os.path.join(DATA, "quicksilver.db")
    if not os.path.exists(p): return None
    try: return sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=0.3)   # never blocks or changes the browser's own database
    except sqlite3.Error: return None

def search(q, limit=6):
    """Bookmarks first, then the most visited history matches: [(title, url, kind)]."""
    con = _db(); q = (q or "").strip()
    if not con or not q: return []
    like = f"%{q.replace('%', '').replace('_', '')}%"; out, seen = [], set()
    try:
        rows = [(t, u, "Bookmark") for t, u in con.execute("SELECT title, url FROM bookmarks WHERE kind != 'folder' AND url IS NOT NULL AND (title LIKE ? OR url LIKE ?) LIMIT ?", (like, like, limit))]
        rows += [(t, u, "History") for t, u in con.execute("SELECT title, url FROM history WHERE title LIKE ? OR url LIKE ? GROUP BY url ORDER BY COUNT(*) DESC, MAX(visit_time) DESC LIMIT ?", (like, like, limit))]
    except sqlite3.Error: rows = []
    finally: con.close()
    for t, u, k in rows:
        if u not in seen and u.startswith(("http:", "https:")): seen.add(u); out.append((t or u, u, k))
    return out[:limit]

def handoff():
    """What to continue: this computer's last tab, then the current tab on each of the user's other devices. [(title, url, where)]"""
    out = []
    try:
        with open(os.path.join(DATA, "session.json")) as f: s = json.load(f)
        w = (s.get("windows") or [{}])[0]; tabs = w.get("tabs") or []
        web = lambda t: str(t.get("url", "")).startswith(("http:", "https:"))
        cur = tabs[min(w.get("current", 0), len(tabs) - 1)] if tabs else None
        t = cur if cur and web(cur) else next((t for t in reversed(tabs) if web(t)), None)   # the current page, or the latest web page
        if t: out.append((t.get("title") or t["url"], t["url"], "This computer"))
    except (OSError, ValueError, KeyError, IndexError, TypeError): pass
    try:
        with open(os.path.join(DATA, "remote-tabs.json")) as f: r = json.load(f)
        for d in r.get("devices", [])[:3]:
            wins = d.get("windows") or []
            if wins and wins[0]: t = wins[0][-1]; out.append((t.get("title") or t["url"], t["url"], d.get("name") or "Another device"))
    except (OSError, ValueError, KeyError, IndexError, TypeError): pass
    return [x for x in out if str(x[1]).startswith(("http:", "https:"))]

def open_url(url):
    subprocess.Popen(["quicksilver", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

if __name__ == "__main__":
    import sys
    assert search("") == []
    print(json.dumps({"search": search(sys.argv[1] if len(sys.argv) > 1 else "a"), "handoff": handoff()}, indent=1))
