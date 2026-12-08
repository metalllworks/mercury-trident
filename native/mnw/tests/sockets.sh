# Sourced by test.sh: Windows sockets (ws2_32, mswsock, iphlpapi) against servers on the loopback interface.
if "$CC_W" -O2 -mcrtdll=ucrt "$S/sockets.c" -o "$O/sockets.exe" -lws2_32 -liphlpapi -lmswsock; then
  out=$(timeout 120 $M "$O/sockets.exe" 2>&1); rc=$?
  echo "$out" | grep -E '^FAIL|^mnw:' | sed 's/^/  /'
  t "sockets.exe: $(echo "$out" | grep -c '^ok') checks pass" "0" "$rc"
else echo "FAIL  building sockets.exe"; fail=1; fi
[ -f "$S/iocp.sh" ] && . "$S/iocp.sh"
