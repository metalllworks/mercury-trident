#!/usr/bin/env python3
"""Boots the real Hermes kernel and runs the MSI conformance test, then crashes it on purpose to test the WSOD."""
import sys, os, time, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vm import VM
kern, ird, out = sys.argv[1], sys.argv[2], sys.argv[3]; os.makedirs(out, exist_ok=True)
def boot(name, append):
    return VM(os.path.join(out, name), mem="2G", cpus=4, net=False, vga="std", extra=["-kernel", kern, "-initrd", ird, "-append", "console=ttyS0 " + append, "-no-reboot"])
v = boot("msi", "hermes.mode=kernel panic=-1 quiet"); ok = v.wait_serial("ALL_DONE", 120); t = v.serial_text(); v.kill()
open(os.path.join(out, "msi.log"), "w").write(t); i = t.find("=== boot mode"); print(t[i:] if i >= 0 else t[-2500:])
print("CONFORMANCE_FINISHED", ok)
v = boot("wsod", "hermes.mode=full crashtest panic=20 quiet video=1920x1080")
try:
    ok = v.wait_serial("crashing on purpose", 120); print("crash reached:", ok); time.sleep(4); v.shot(os.path.join(out, "wsod-1.png")); time.sleep(5); v.shot(os.path.join(out, "wsod-2.png"))
    ser = v.serial_text(); print(ser[ser.find("sysrq"):][:600] if "sysrq" in ser else ser[-500:])
finally: v.kill()
