#!/bin/bash
# Starts persistent test VM "a": the installed system on secondary.img beside the untouched primary.img.
cd "$(dirname "$0")/../.."
# SND=1 adds an HD Audio card whose output is recorded to out/xfer/snd.wav.
[ -n "$SND" ] && SNDX=',"-audiodev","wav,id=snd,path='$PWD'/out/xfer/snd.wav","-device","intel-hda","-device","hda-duplex,audiodev=snd"'
CFG='{"mem":"'${MEM:-6G}'","cpus":'${CPUS:-6}',"cpu":"'${CPU:-host}'","vga":"'${VGA:-hd}'","fw_cfg":{"testmode":1},"extra":["-virtfs","local,path='$PWD',mount_tag=repo,security_model=none,readonly=on","-virtfs","local,path='$PWD'/out/xfer,mount_tag=xfer,security_model=none"'"$SNDX"'],"disks":[{"file":"'$PWD'/out/primary.img","serial":"PRIMARYDISK1"},{"file":"'$PWD'/out/secondary.img","serial":"SECONDARY22","boot":0}]}'
rm -rf /tmp/vmd-a; nohup python3 tests/qemu/vmd.py a "$CFG" > /tmp/vmd-a.log 2>&1 &
