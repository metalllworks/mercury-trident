#!/bin/bash
# Renders every design screen under Xvfb into /repo/out/shots.
mkdir -p /repo/out/shots
Xvfb :77 -screen 0 1920x1080x24 >/dev/null 2>&1 & X=$!; sleep 1; export DISPLAY=:77 GTK_THEME=Adwaita:dark NO_AT_BRIDGE=1
for s in "$@"; do n=$(echo "$s" | tr ':' '-'); timeout 25 python3 /repo/tools/shot.py "/repo/out/shots/$n.png" "$s" 2>&1 | grep -vE "Gtk-WARNING|dconf|Adwaita|^$|DeprecationWarning|override_font|PyGTKDeprecation" | tail -4; done
kill $X
