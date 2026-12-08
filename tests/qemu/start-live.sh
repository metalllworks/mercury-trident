#!/bin/bash
# Starts persistent test VM "b": the ISO written to a 4 GB USB stick, plus the primary disk read-only-by-snapshot.
cd "$(dirname "$0")/../.."
CFG='{"mem":"5G","cpus":4,"vga":"hd","fw_cfg":{"testmode":1},"extra":["-virtfs","local,path='$PWD',mount_tag=repo,security_model=none,readonly=on"],"disks":[{"file":"'$PWD'/out/usb4g.img","serial":"USBSTICK4G","bus":"usb-storage","boot":0,"snapshot":true},{"file":"'$PWD'/out/internal-test.img","serial":"INTERNALDISK"}]}'
rm -rf /tmp/vmd-b; nohup python3 tests/qemu/vmd.py b "$CFG" > /tmp/vmd-b.log 2>&1 &
