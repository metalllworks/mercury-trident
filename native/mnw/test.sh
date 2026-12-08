#!/bin/sh
# Runs real Windows programs (Wine's own command-line tools, which are genuine x86-64 Windows .exe files) on mnw
# and compares what they do with what they do under Wine.
W=${WINE_DLLS:-/usr/lib/x86_64-linux-gnu/wine/x86_64-windows}
M=$(realpath "${MNW:-./mnw}")
[ -f "$W/hostname.exe" ] || { echo "skipped: no Windows programs at $W"; exit 0; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fail=0
t() { name=$1 want=$2 got=$3
  if [ "$got" = "$want" ]; then echo "pass  $name"; else echo "FAIL  $name"; printf '  want: %s\n  got:  %s\n' "$want" "$got"; fail=1; fi; }
wp() { printf 'Z:%s' "$1" | tr / '\\'; }

t "hostname prints the computer name" "$(hostname | tr a-z A-Z)" "$($M "$W/hostname.exe" | tr -d '\r')"
t "hostname refuses to set the name" "1" "$(LANG=C $M "$W/hostname.exe" /x >/dev/null 2>&1; echo $?)"
t "hostname speaks the user's language" "Erreur" "$(LANG=fr_FR.UTF-8 $M "$W/hostname.exe" /x 2>&1 | head -1 | cut -c1-6)"
t "find filters standard input" "banana" "$(printf 'apple\r\nbanana\r\ncherry\r\n' | $M "$W/find.exe" an | tr -d '\r')"
printf 'one\r\ntwo\r\nthree\r\n' > "$T/a.txt"; printf 'one\r\nTWO\r\nthree\r\n' > "$T/b.txt"
t "find searches a file" "two" "$($M "$W/find.exe" two "$(wp "$T/a.txt")" | tr -d '\r' | tail -1)"
t "fc finds the difference" "1" "$($M "$W/fc.exe" "$(wp "$T/a.txt")" "$(wp "$T/b.txt")" >/dev/null; echo $?)"
t "fc /c ignores case" "FC: no differences encountered" "$($M "$W/fc.exe" /c "$(wp "$T/a.txt")" "$(wp "$T/b.txt")" | tr -d '\r' | grep FC)"
t "fc reports a missing file" "2" "$($M "$W/fc.exe" "$(wp "$T/a.txt")" 'Z:\nope.txt' >/dev/null 2>&1; echo $?)"
t "--check counts imports" "20 of 20 imported functions are implemented by Mercury." "$($M --check "$W/hostname.exe" | tail -1)"
t "a missing function is named, not crashed on" "120" "$($M "$W/notepad.exe" >/dev/null 2>&1; echo $?)"
cp "$T/a.txt" "$T/c.txt"; head -c 300000 /dev/urandom > "$T/d.bin"; mkdir "$T/x"
( cd "$T" && $M "$W/cabarc.exe" n out.cab a.txt d.bin >/dev/null 2>&1 )
t "cabarc builds a cabinet with cabinet.dll and zlib1.dll" "yes" "$([ -s "$T/out.cab" ] && echo yes)"
t "cabarc lists the cabinet" "2" "$( cd "$T" && $M "$W/cabarc.exe" l out.cab 2>/dev/null | tr -d '\r' | grep -cxE 'a\.txt|d\.bin')"
( cd "$T/x" && $M "$W/cabarc.exe" x ../out.cab >/dev/null 2>&1 )
t "cabarc extracts what it packed" "same" "$(cmp -s "$T/d.bin" "$T/x/d.bin" && cmp -s "$T/a.txt" "$T/x/a.txt" && echo same)"
t "a DLL loads at run time" 'it returns "1.3.1"' "$(MNW_DLL_PATH=$W $M --load ZLIB1.DLL zlibVersion --call-string | tail -1)"
t "an export is found by ordinal" "zlibVersion" "$($M --load "$W/zlib1.dll" '#89' >/dev/null 2>&1 && echo zlibVersion)"
# Windows programs built here from tests/*.c, when a MinGW compiler is around (MNW_CC).
CC_W=${MNW_CC:-$HOME/.cache/mnw-mingw/cc}
if [ -x "$CC_W" ] || command -v "$CC_W" >/dev/null 2>&1; then
  O=$(dirname "$0")/tests/out; mkdir -p "$O"; S=$(dirname "$0")/tests
  "$CC_W" -O2 -mcrtdll=ucrt "$S/threads.c" -o "$O/threads.exe" -lsynchronization &&
  "$CC_W" -O2 -shared -nostdlib -e entry "$S/quiet_dll.c" -o "$O/quiet.dll" -Wl,--out-implib,"$O/libquiet.a" -lkernel32 &&
  "$CC_W" -O2 -mcrtdll=ucrt -shared "$S/attach_dll.c" -o "$O/attach.dll" -Wl,--out-implib,"$O/libattach.a" &&
  "$CC_W" -O2 -mcrtdll=ucrt "$S/attach.c" -o "$O/attach.exe" -L"$O" -lattach -lquiet &&
  "$CC_W" -O2 -mcrtdll=ucrt "$S/files.c" -o "$O/files.exe" &&
  "$CC_W" -O2 -mcrtdll=ucrt "$S/exceptions.c" -o "$O/exceptions.exe" &&
  "${CC_W%cc}c++" -O2 -mcrtdll=ucrt -shared "$S/cxx_dll.cpp" -o "$O/cxx_dll.dll" -Wl,--out-implib,"$O/libcxx_dll.a" -static-libgcc -static-libstdc++ &&
  "${CC_W%cc}c++" -O2 -mcrtdll=ucrt "$S/cxx.cpp" -o "$O/cxx.exe" -L"$O" -lcxx_dll -static-libgcc -static-libstdc++ || { echo "FAIL  building the Windows test programs"; fail=1; }
  [ -f "$S/sockets.sh" ] && { . "$S/sockets.sh"; }
  for p in threads attach files exceptions cxx; do
    out=$(timeout 120 $M "$O/$p.exe" 2>&1); rc=$?
    echo "$out" | grep '^FAIL' | sed 's/^/  /'
    t "$p.exe: $(echo "$out" | grep -c '^ok') checks pass" "0" "$rc"
  done
  out=$(timeout 60 $M "$O/exceptions.exe" filter 2>&1); rc=$?
  echo "$out" | grep '^FAIL' | sed 's/^/  /'
  t "an exception nothing handles reaches the unhandled filter, then ends the program" "2 1" "$(echo "$out" | grep -c '^ok') $rc"
else echo "skipped: no MinGW compiler for the thread tests (set MNW_CC)"; fi
exit $fail
