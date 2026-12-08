#!/usr/bin/env python3
"""Boots merloader.efi in OVMF and captures its states. Usage: test_merloader.py <esp-dir> <outdir>"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vm import VM
esp, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
vm = VM(os.path.join(out, "vm"), mem="1G", cpus=2, net=False, extra=["-drive", f"file=fat:rw:{esp},format=raw,if=none,id=esp", "-device", "virtio-blk-pci,drive=esp,bootindex=0"])
try:
    time.sleep(6); vm.shot(f"{out}/1-countdown.png")          # countdown running
    time.sleep(1.5); vm.shot(f"{out}/2-countdown-later.png")
    vm.key("down"); time.sleep(0.8); vm.shot(f"{out}/3-text-selected.png")
    time.sleep(3); vm.shot(f"{out}/3b-no-autoboot.png")        # interrupted: must not have booted
    vm.key("down"); time.sleep(0.8); vm.shot(f"{out}/4-hermes-selected.png")
    vm.key("up"); vm.key("up"); time.sleep(0.8)
    vm.move(300, 800); time.sleep(0.8); vm.shot(f"{out}/4b-mouse-hover.png")  # hover selects "text only"
    vm.move(300, 730); time.sleep(0.8)
    vm.key("i"); time.sleep(0.6); vm.shot(f"{out}/5-info.png"); vm.key("spc"); time.sleep(.5)
    vm.key("ret"); time.sleep(0.2); vm.shot(f"{out}/6-fade.png"); time.sleep(0.6); vm.shot(f"{out}/7-loading.png"); time.sleep(3); vm.shot(f"{out}/8-after.png")
finally:
    vm.kill()
