#!/usr/bin/env python3
"""Boots the ISO's kernel and initrd directly with verbose serial output, to debug early boot. Usage: debug_boot.py <iso> <kernel> <initrd> <seconds> [extra cmdline]"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vm import VM
iso, k, rd, secs = sys.argv[1:5]; extra = " ".join(sys.argv[5:])
vm = VM("/tmp/mdbg", mem="4G", cpus=4, vga="hd", net=False, disks=[dict(file=os.path.abspath(iso), bus="usb-storage", serial="MERCURYUSB", snapshot=True)], extra=["-kernel", k, "-initrd", rd, "-append", "console=ttyS0 boot=live components hermes.mode=full loglevel=6 panic=-1 " + extra, "-no-reboot"])
t = time.time()
while time.time() - t < float(secs) and vm.alive(): time.sleep(1)
print(vm.serial_text()[-6000:]); vm.kill()
