#!/usr/bin/env python3
"""Builds the EarCandy and EyeCandy project sites (cinnabr.github.io/earcandy/, /eyecandy/).
They run the pages from the main Cinnabar site on the same origin, so sign-in is shared.
Usage: candy_sites.py <cinnabr.github.io checkout> <output parent dir>"""
import pathlib, shutil, sys

src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
HEAD = """<head>
<base href="/">
<script>
if (!new URLSearchParams(location.search).has("app")) history.replaceState(null, "", location.pathname + "?app" + location.hash);
addEventListener("click", e => {
  const a = e.target.closest && e.target.closest('a[href^="#"]');
  if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
  e.preventDefault(); location.hash = a.getAttribute("href");
}, true);
</script>"""

for name in ("earcandy", "eyecandy"):
    d = out / name; d.mkdir(parents=True, exist_ok=True)
    html = (src / f"{name}.html").read_text()
    assert html.count("<head>") == 1
    (d / "index.html").write_text(html.replace("<head>", HEAD, 1))
    (d / ".nojekyll").touch()
    print(d)
