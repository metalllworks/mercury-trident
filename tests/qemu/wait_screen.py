#!/usr/bin/env python3
"""Waits until the VM's screen settles and is no longer dark, then saves it. Usage: wait_screen.py <name> <out.png> [timeout]"""
import json, os, socket, sys, time
from PIL import Image
name, out = sys.argv[1], sys.argv[2]; t0 = time.time(); limit = float(sys.argv[3]) if len(sys.argv) > 3 else 240; last = None; same = 0
def call(op, *a):
    s = socket.socket(socket.AF_UNIX); s.settimeout(60); s.connect(f"/tmp/vmd-{name}.sock"); s.sendall((json.dumps(dict(op=op, args=list(a))) + "\n").encode()); return json.loads(s.makefile().readline())
while time.time() - t0 < limit:
    call("shot", out); im = Image.open(out).convert("L").resize((48, 27)); d = bytes(im.getdata()); m = sum(d) / len(d)
    same = same + 1 if d == last else 0; last = d
    if m > 28 and same >= 2: print(f"settled after {time.time() - t0:.0f}s"); sys.exit(0)
    time.sleep(1.5)
print("timed out"); sys.exit(1)
