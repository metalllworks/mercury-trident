#!/usr/bin/env python3
"""Runs as root through sudo. The only privileged kernel operations Mercury's shell asks for."""
import sys
from mercury import hermes
def main():
    op, *a = sys.argv[1:] or [""]
    try:
        if op == "god-enter": hermes.god_enter(int(a[0]))
        elif op == "god-exit": hermes.god_exit(int(a[0]))
        elif op == "terminate":
            import json; print(json.dumps(hermes.terminate(int(a[0]), int(a[1]))))
        elif op == "protect": hermes.protect(int(a[0]), a[1] == "on")
        else: print("unknown operation", file=sys.stderr); return 2
    except OSError as e:
        print(e.strerror, file=sys.stderr); return e.errno or 1
    return 0
if __name__ == "__main__": sys.exit(main())
