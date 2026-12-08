# Sourced by test.sh: I/O completion ports, overlapped results and cancellation.
if "$CC_W" -O2 -mcrtdll=ucrt "$S/iocp.c" -o "$O/iocp.exe" -lws2_32 -lmswsock; then
  out=$(timeout 120 $M "$O/iocp.exe" 2>&1); rc=$?
  echo "$out" | grep -E '^FAIL|^mnw:' | sed 's/^/  /'
  t "iocp.exe: $(echo "$out" | grep -c '^ok') checks pass" "0" "$rc"
else echo "FAIL  building iocp.exe"; fail=1; fi
