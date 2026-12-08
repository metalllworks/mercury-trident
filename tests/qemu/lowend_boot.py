#!/usr/bin/env python3
"""Boots the ISO from a slow USB stick on a weak PC and screenshots the screen every few seconds.
Usage: systemd-run --user --scope -p CPUQuota=30% python3 tests/qemu/lowend_boot.py <iso> <outdir> [mem] [cpus] [seconds] [MB/s]
CPUQuota throttles the whole VM, so one core runs at roughly a Pentium 4's speed."""
import os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from vm import VM
iso, out = sys.argv[1], sys.argv[2]; mem = sys.argv[3] if len(sys.argv) > 3 else "1G"; cpus = int(sys.argv[4]) if len(sys.argv) > 4 else 1
total = int(sys.argv[5]) if len(sys.argv) > 5 else 300; mbs = float(sys.argv[6]) if len(sys.argv) > 6 else 20
os.makedirs(out, exist_ok=True)
stick = ["-drive", f"if=none,id=stick,format=raw,readonly=on,file={iso},throttling.bps-total={int(mbs * 1e6)}", "-device", "usb-storage,drive=stick,bootindex=0"]
vm = VM(os.path.join(out, "vm"), mem=mem, cpus=cpus, cpu="qemu64", vga="std", net=False, extra=stick)
t0 = time.time(); n = 0
try:
    while time.time() - t0 < total and vm.alive():
        n += 1; vm.shot(os.path.join(out, f"{n:03d}-{int(time.time() - t0):03d}s.png")); time.sleep(4)
finally:
    open(os.path.join(out, "serial.txt"), "w").write(vm.serial_text()); vm.kill()
print("shots", n)
