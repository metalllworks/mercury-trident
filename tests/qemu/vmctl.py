#!/usr/bin/env python3
"""vmctl.py <name> <op> [args...]. Numbers become ints. Examples: shot /tmp/a.png, click 100 200, type hello, key ret, sh 'ls /'"""
import json, socket, sys
name, op, *a = sys.argv[1:]
def conv(x):
    try: return int(x)
    except ValueError: return x
s = socket.socket(socket.AF_UNIX); s.settimeout(900); s.connect(f"/tmp/vmd-{name}.sock"); s.sendall((json.dumps(dict(op=op, args=[conv(x) if op != "type" and op != "sh" else x for x in a])) + "\n").encode()); r = json.loads(s.makefile().readline())
if isinstance(r, list) and len(r) == 2 and isinstance(r[0], int): print(r[1], end=""); print(f"[exit {r[0]}]")
elif isinstance(r, dict) and "error" in r: print(r["error"], file=sys.stderr); sys.exit(1)
elif r is not None: print(r)
