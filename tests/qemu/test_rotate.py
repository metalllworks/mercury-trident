#!/usr/bin/env python3
"""Ctrl+R in Merloader: turns the screen a quarter turn each press, and the choice survives a restart.
Usage: test_rotate.py <esp-dir> <outdir>"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vm import VM
esp, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
vm = VM(os.path.join(out, "vm"), mem="1G", cpus=2, net=False, extra=["-drive", f"file=fat:rw:{esp},format=raw,if=none,id=esp", "-device", "virtio-blk-pci,drive=esp,bootindex=0"])
try:
    time.sleep(6); vm.key("down"); time.sleep(.5); vm.shot(f"{out}/r0.png")
    vm.key("ctrl", "r"); time.sleep(1.2); vm.shot(f"{out}/r1.png")
    vm.key("ctrl", "r"); time.sleep(1.2); vm.shot(f"{out}/r2.png")
    vm.cmd("system_reset"); time.sleep(7); vm.key("down"); time.sleep(.5); vm.shot(f"{out}/r2-after-restart.png")
    vm.rel(-300, 0); time.sleep(.6); vm.shot(f"{out}/r2-mouse.png")
    vm.key("ctrl", "r"); time.sleep(.6); vm.key("ctrl", "r"); time.sleep(1.2); vm.shot(f"{out}/r0-back.png")
finally:
    vm.kill()
