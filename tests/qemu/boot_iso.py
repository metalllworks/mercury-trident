#!/usr/bin/env python3
"""Boots the ISO under UEFI and watches it. Usage: boot_iso.py <iso> <outdir>. Leaves the VM running, controlled through a small file-based command loop."""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vm import VM
from PIL import Image
iso, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
# The ISO goes in as a USB stick, the way it will on a real PC, with changes discarded so the file stays pristine.
extra = [dict(file=os.path.abspath(sys.argv[3]), serial="SECONDARY1")] if len(sys.argv) > 3 else []
vm = VM(os.path.join(out, "vm"), mem="6G", cpus=6, vga="hd", disks=[dict(file=os.path.abspath(iso), bus="usb-storage", serial="MERCURYUSB", snapshot=True, boot=0)] + extra, fw_cfg=dict(testmode=1))
t0 = time.time(); n = 0; last = None
try:
    while time.time() - t0 < 170:
        p = vm.shot(f"{out}/f.png"); im = Image.open(p).resize((64, 36)).convert("L"); sig = list(im.getdata())
        if last is None or sum(abs(a - b) for a, b in zip(sig, last)) > 300:
            n += 1; os.replace(p, f"{out}/s{n:02d}.png"); print(f"{time.time() - t0:5.1f}s screen {n}", flush=True); last = sig
        time.sleep(1.5)
    print("hook ready:", "MERCURY_TESTHOOK_READY" in vm.serial_text())
    print(vm.serial_text()[-800:])
finally: vm.shot(f"{out}/end.png"); vm.kill()
