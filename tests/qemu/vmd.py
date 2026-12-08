#!/usr/bin/env python3
"""A long-running test VM, driven one step at a time with vmctl.py. Usage: vmd.py <name> <json config>"""
import json, os, socket, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vm import VM
name, cfg = sys.argv[1], json.loads(sys.argv[2]); wd = f"/tmp/vmd-{name}"; os.makedirs(wd, exist_ok=True)
vm = VM(wd, **cfg); path = f"/tmp/vmd-{name}.sock"
if os.path.exists(path): os.unlink(path)
s = socket.socket(socket.AF_UNIX); s.bind(path); s.listen(4); print("ready", flush=True)
while vm.alive():
    s.settimeout(2)
    try: c, _ = s.accept()
    except socket.timeout: continue
    with c:
        try:
            req = json.loads(c.makefile().readline()); op, a = req["op"], req.get("args", [])
            if op == "quit": vm.kill(); c.sendall(b'"bye"\n'); break
            r = getattr(vm, op)(*a); c.sendall((json.dumps(r) + "\n").encode())
        except (BrokenPipeError, ConnectionResetError): pass   # the caller went away; keep the VM
        except Exception as e:
            try: c.sendall((json.dumps({"error": traceback.format_exc()[-600:]}) + "\n").encode())
            except OSError: pass
