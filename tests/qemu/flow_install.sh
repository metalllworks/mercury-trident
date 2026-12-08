#!/bin/bash
# Drives the graphical install from the first screen, with real mouse and keyboard events.
cd "$(dirname "$0")/../.."; O=$PWD/out/run; vc(){ python3 tests/qemu/vmctl.py a "$@"; }
vc click 1770 985 >/dev/null; sleep 5                 # welcome -> network
vc click 1790 893 >/dev/null; sleep 9                 # network -> storage
vc shot "$O/20-storage.png" >/dev/null
