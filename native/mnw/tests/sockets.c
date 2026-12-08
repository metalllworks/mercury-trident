/* Windows socket checks, built with MinGW and run under mnw (and, to compare, Wine or Windows). Everything talks to
   servers this program starts itself on the loopback interface. Prints "ok name" or "FAIL name: detail" per check;
   the exit code is the number of failures. */
#include <winsock2.h>
#include <ws2tcpip.h>
#include <mswsock.h>
#include <iphlpapi.h>
#include <windows.h>
#include <stdio.h>
#include <string.h>

static int fails;
#define CHECK(name, cond, ...) do { if (cond) printf("ok %s\n", name); else { printf("FAIL %s: ", name); printf(__VA_ARGS__); printf("\n"); fails++; } } while (0)

static SOCKET listener(int type, unsigned short *port) {
    SOCKET s = socket(AF_INET, type, 0);
    struct sockaddr_in a = { 0 }; a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    bind(s, (struct sockaddr *)&a, sizeof a);
    if (type == SOCK_STREAM) listen(s, 8);
    int l = sizeof a; getsockname(s, (struct sockaddr *)&a, &l);
    *port = ntohs(a.sin_port);
    return s;
}
static struct sockaddr_in loopback(unsigned short port) {
    struct sockaddr_in a = { 0 }; a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK); a.sin_port = htons(port);
    return a;
}

/* echo server: one connection, echoes until the peer closes */
static DWORD WINAPI echo(void *p) {
    SOCKET l = (SOCKET)(UINT_PTR)p, c = accept(l, NULL, NULL);
    static char buf[65536]; int n;
    while ((n = recv(c, buf, sizeof buf, 0)) > 0) send(c, buf, n, 0);
    closesocket(c);
    return 0;
}

static int recv_all(SOCKET s, char *buf, int len) {
    int got = 0;
    while (got < len) { int n = recv(s, buf + got, len - got, 0); if (n <= 0) return got; got += n; }
    return got;
}

static void tcp_echo(void) {
    unsigned short port; SOCKET l = listener(SOCK_STREAM, &port);
    HANDLE t = CreateThread(NULL, 0, echo, (void *)(UINT_PTR)l, 0, NULL);
    SOCKET c = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    struct sockaddr_in a = loopback(port);
    CHECK("tcp connect to 127.0.0.1", connect(c, (struct sockaddr *)&a, sizeof a) == 0, "error %d", WSAGetLastError());
    struct sockaddr_in peer; int pl = sizeof peer;
    CHECK("getpeername names the server", getpeername(c, (struct sockaddr *)&peer, &pl) == 0 && peer.sin_port == htons(port) && pl == sizeof peer, "port %d len %d", ntohs(peer.sin_port), pl);
    int one = 1;
    CHECK("TCP_NODELAY set and read back", setsockopt(c, IPPROTO_TCP, TCP_NODELAY, (char *)&one, sizeof one) == 0 &&
          (one = 0, pl = sizeof one, getsockopt(c, IPPROTO_TCP, TCP_NODELAY, (char *)&one, &pl) == 0) && one, "value %d", one);
    char msg[] = "hello, Mercury", back[64] = { 0 };
    CHECK("send", send(c, msg, sizeof msg, 0) == sizeof msg, "error %d", WSAGetLastError());
    CHECK("echo comes back", recv_all(c, back, sizeof msg) == sizeof msg && !strcmp(back, msg), "got \"%s\"", back);
    static char big[1 << 20], big2[1 << 20];
    for (int i = 0; i < (int)sizeof big; i++) big[i] = (char)(i * 7 + i / 251);
    DWORD sent = 0;
    struct { SOCKET s; char *b; } arg = { c, big };
    (void)arg;
    WSABUF wb = { sizeof big, big };
    int r = WSASend(c, &wb, 1, &sent, 0, NULL, NULL);   /* blocking: returns once all of it is queued, while the echo drains */
    CHECK("a 1 MB blocking WSASend sends everything", r == 0 && sent == sizeof big, "r %d sent %lu err %d", r, sent, WSAGetLastError());
    int got = recv_all(c, big2, sizeof big2);
    CHECK("1 MB comes back intact", got == sizeof big2 && !memcmp(big, big2, sizeof big), "got %d", got);
    u_long avail = 0;
    send(c, "12345", 5, 0); Sleep(100);
    CHECK("FIONREAD counts waiting bytes", ioctlsocket(c, FIONREAD, &avail) == 0 && avail == 5, "avail %lu", avail);
    recv_all(c, back, 5);
    CHECK("shutdown(SD_SEND)", shutdown(c, SD_SEND) == 0, "error %d", WSAGetLastError());
    CHECK("peer close reads as 0", recv(c, back, sizeof back, 0) == 0, "error %d", WSAGetLastError());
    CHECK("send after shutdown fails with WSAESHUTDOWN", send(c, "x", 1, 0) == SOCKET_ERROR && WSAGetLastError() == WSAESHUTDOWN, "error %d", WSAGetLastError());
    closesocket(c);
    WaitForSingleObject(t, 5000); CloseHandle(t);
    closesocket(l);
}

static void timeouts_and_select(void) {
    unsigned short port; SOCKET l = listener(SOCK_STREAM, &port);
    SOCKET c = socket(AF_INET, SOCK_STREAM, 0);
    u_long nb = 1;
    CHECK("FIONBIO turns on non-blocking mode", ioctlsocket(c, FIONBIO, &nb) == 0, "error %d", WSAGetLastError());
    struct sockaddr_in a = loopback(port);
    int r = connect(c, (struct sockaddr *)&a, sizeof a);
    CHECK("non-blocking connect says WSAEWOULDBLOCK", r == SOCKET_ERROR && WSAGetLastError() == WSAEWOULDBLOCK, "r %d error %d", r, WSAGetLastError());
    fd_set w; FD_ZERO(&w); FD_SET(c, &w);
    struct timeval tv = { 5, 0 };
    r = select(0, NULL, &w, NULL, &tv);
    CHECK("select reports the connection writable", r == 1 && FD_ISSET(c, &w), "r %d", r);
    int err = -1, el = sizeof err;
    CHECK("SO_ERROR is 0 after connecting", getsockopt(c, SOL_SOCKET, SO_ERROR, (char *)&err, &el) == 0 && err == 0, "err %d", err);
    char b[8];
    r = recv(c, b, sizeof b, 0);
    CHECK("non-blocking recv with nothing waiting says WSAEWOULDBLOCK", r == SOCKET_ERROR && WSAGetLastError() == WSAEWOULDBLOCK, "r %d error %d", r, WSAGetLastError());
    SOCKET s = accept(l, NULL, NULL);
    fd_set rd; FD_ZERO(&rd); FD_SET(s, &rd);
    tv.tv_sec = 0; tv.tv_usec = 150000;
    DWORD t0 = GetTickCount();
    r = select(0, &rd, NULL, NULL, &tv);
    DWORD dt = GetTickCount() - t0;
    CHECK("select times out with nothing ready", r == 0 && rd.fd_count == 0 && dt >= 100, "r %d after %lu ms", r, dt);
    DWORD ms = 200; int ml = sizeof ms;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (char *)&ms, sizeof ms);
    ms = 0; getsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (char *)&ms, &ml);
    CHECK("SO_RCVTIMEO reads back in milliseconds", ms == 200, "%lu", ms);
    t0 = GetTickCount();
    r = recv(s, b, sizeof b, 0);
    dt = GetTickCount() - t0;
    CHECK("a blocking recv times out with WSAETIMEDOUT", r == SOCKET_ERROR && WSAGetLastError() == WSAETIMEDOUT && dt >= 150, "r %d error %d after %lu ms", r, WSAGetLastError(), dt);
    WSAPOLLFD pf[2] = { { l, POLLRDNORM, 0 }, { c, POLLWRNORM, 0 } };
    r = WSAPoll(pf, 2, 0);
    CHECK("WSAPoll: writable socket, idle listener", r == 1 && pf[1].revents == POLLWRNORM && pf[0].revents == 0, "r %d revents %x %x", r, pf[0].revents, pf[1].revents);
    closesocket(s); closesocket(c);
    closesocket(l);

    /* a refused connection shows up in the exception set, with the reason in SO_ERROR */
    unsigned short dead; SOCKET tmp = listener(SOCK_STREAM, &dead); closesocket(tmp);
    c = socket(AF_INET, SOCK_STREAM, 0); ioctlsocket(c, FIONBIO, &nb);
    a = loopback(dead);
    connect(c, (struct sockaddr *)&a, sizeof a);
    fd_set x; FD_ZERO(&w); FD_SET(c, &w); FD_ZERO(&x); FD_SET(c, &x);
    tv.tv_sec = 5; tv.tv_usec = 0;
    r = select(0, NULL, &w, &x, &tv);
    CHECK("a refused connect lands in the exception set only", r == 1 && FD_ISSET(c, &x) && !FD_ISSET(c, &w), "r %d w %u x %u", r, w.fd_count, x.fd_count);
    err = 0; el = sizeof err; getsockopt(c, SOL_SOCKET, SO_ERROR, (char *)&err, &el);
    CHECK("SO_ERROR says WSAECONNREFUSED", err == WSAECONNREFUSED, "err %d", err);
    closesocket(c);
}

static void udp(void) {
    unsigned short port; SOCKET a = listener(SOCK_DGRAM, &port);
    SOCKET b = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    struct sockaddr_in to = loopback(port), from; int fl = sizeof from;
    CHECK("udp sendto", sendto(b, "datagram", 8, 0, (struct sockaddr *)&to, sizeof to) == 8, "error %d", WSAGetLastError());
    char buf[32] = { 0 };
    int n = recvfrom(a, buf, sizeof buf, 0, (struct sockaddr *)&from, &fl);
    struct sockaddr_in bn; int bl = sizeof bn; getsockname(b, (struct sockaddr *)&bn, &bl);
    CHECK("udp recvfrom gets it, with the sender's address", n == 8 && !memcmp(buf, "datagram", 8) && from.sin_family == AF_INET && from.sin_port == bn.sin_port && fl == sizeof from,
          "n %d port %d/%d", n, ntohs(from.sin_port), ntohs(bn.sin_port));
    sendto(b, "0123456789", 10, 0, (struct sockaddr *)&to, sizeof to);
    n = recv(a, buf, 4, 0);
    CHECK("a datagram larger than the buffer gives WSAEMSGSIZE", n == SOCKET_ERROR && WSAGetLastError() == WSAEMSGSIZE && !memcmp(buf, "0123", 4), "n %d error %d", n, WSAGetLastError());
    int size = 0, sl = sizeof size;
    CHECK("SO_MAX_MSG_SIZE on UDP", getsockopt(a, SOL_SOCKET, SO_MAX_MSG_SIZE, (char *)&size, &sl) == 0 && size > 60000, "size %d error %d", size, WSAGetLastError());
    int type = 0; sl = sizeof type;
    CHECK("SO_TYPE says SOCK_DGRAM", getsockopt(a, SOL_SOCKET, SO_TYPE, (char *)&type, &sl) == 0 && type == SOCK_DGRAM, "type %d", type);
    closesocket(a); closesocket(b);
}

static void names(void) {
    struct addrinfo h = { 0 }, *r = NULL; h.ai_socktype = SOCK_STREAM;
    int e = getaddrinfo("localhost", "80", &h, &r), ok = 0;
    for (struct addrinfo *i = r; i; i = i->ai_next) {
        if (i->ai_family == AF_INET && i->ai_addrlen == sizeof(struct sockaddr_in) && ((struct sockaddr_in *)i->ai_addr)->sin_port == htons(80) &&
            ((struct sockaddr_in *)i->ai_addr)->sin_addr.s_addr == htonl(INADDR_LOOPBACK)) ok = 1;
        if (i->ai_family == AF_INET6 && i->ai_addrlen == sizeof(struct sockaddr_in6) && ((struct sockaddr_in6 *)i->ai_addr)->sin6_port == htons(80)) ok = 1;
        if (i->ai_addr->sa_family != i->ai_family || i->ai_socktype != SOCK_STREAM) { ok = 0; break; }
    }
    CHECK("getaddrinfo(\"localhost\", \"80\")", e == 0 && ok, "error %d", e);
    if (r) freeaddrinfo(r);
    h.ai_flags = AI_NUMERICHOST; h.ai_family = AF_INET6; r = NULL;
    e = getaddrinfo("::1", NULL, &h, &r);
    CHECK("getaddrinfo numeric IPv6 gives family 23", e == 0 && r && r->ai_family == 23 && r->ai_addr->sa_family == 23, "error %d", e);
    if (r) freeaddrinfo(r);
    h.ai_flags = AI_NUMERICHOST; h.ai_family = AF_UNSPEC;
    e = getaddrinfo("not an address", NULL, &h, &r);
    CHECK("getaddrinfo rejects a bad numeric host with WSAHOST_NOT_FOUND", e == WSAHOST_NOT_FOUND, "error %d", e);
    ADDRINFOW hw = { 0 }, *rw = NULL; hw.ai_family = AF_INET; hw.ai_flags = AI_NUMERICHOST;
    e = GetAddrInfoW(L"127.0.0.1", L"443", &hw, &rw);
    CHECK("GetAddrInfoW", e == 0 && rw && ((struct sockaddr_in *)rw->ai_addr)->sin_port == htons(443), "error %d", e);
    if (rw) FreeAddrInfoW(rw);
    struct sockaddr_in a = loopback(80); char host[64], serv[16];
    e = getnameinfo((struct sockaddr *)&a, sizeof a, host, sizeof host, serv, sizeof serv, NI_NUMERICHOST | NI_NUMERICSERV);
    CHECK("getnameinfo numeric", e == 0 && !strcmp(host, "127.0.0.1") && !strcmp(serv, "80"), "error %d host %s serv %s", e, host, serv);
    unsigned char v6[16]; char text[64];
    CHECK("inet_pton / inet_ntop round trip", inet_pton(AF_INET6, "fe80::1:2", v6) == 1 && inet_ntop(AF_INET6, v6, text, sizeof text) && !strcmp(text, "fe80::1:2"), "got %s", text);
    CHECK("inet_pton refuses junk", inet_pton(AF_INET, "1.2.3", v6) == 0, "accepted");
    struct in_addr ia; ia.s_addr = inet_addr("10.1.2.3");
    CHECK("inet_addr / inet_ntoa", ia.s_addr == htonl(0x0A010203) && !strcmp(inet_ntoa(ia), "10.1.2.3") && inet_addr("x") == INADDR_NONE, "%08lx", (unsigned long)ia.s_addr);
    CHECK("htons / ntohl", htons(0x1234) == 0x3412 && ntohl(0x01020304) == 0x04030201, "wrong");
    char hn[256] = "";
    CHECK("gethostname", gethostname(hn, sizeof hn) == 0 && hn[0], "error %d", WSAGetLastError());
    struct hostent *he = gethostbyname("localhost");
    CHECK("gethostbyname(\"localhost\")", he && he->h_addrtype == AF_INET && he->h_length == 4 && he->h_addr_list[0] && (unsigned char)he->h_addr_list[0][0] == 127, "error %d", WSAGetLastError());
    struct sockaddr_in6 s6 = { 0 }; s6.sin6_family = AF_INET6; s6.sin6_port = htons(8080); s6.sin6_addr.s6_addr[15] = 1;
    char as[64]; DWORD al = sizeof as;
    CHECK("WSAAddressToStringA", WSAAddressToStringA((struct sockaddr *)&s6, sizeof s6, NULL, as, &al) == 0 && !strcmp(as, "[::1]:8080"), "got %s error %d", as, WSAGetLastError());
    struct sockaddr_storage ss; int sl = sizeof ss;
    CHECK("WSAStringToAddressA", WSAStringToAddressA("192.168.0.9:53", AF_INET, NULL, (struct sockaddr *)&ss, &sl) == 0 && sl == sizeof(struct sockaddr_in) &&
          ((struct sockaddr_in *)&ss)->sin_port == htons(53) && ((struct sockaddr_in *)&ss)->sin_addr.s_addr == htonl(0xC0A80009), "error %d", WSAGetLastError());
}

static void events(void) {
    unsigned short port; SOCKET l = listener(SOCK_STREAM, &port);
    WSAEVENT le = WSACreateEvent(), ce = WSACreateEvent(), se = WSACreateEvent();
    WSANETWORKEVENTS ne;
    CHECK("WSAEventSelect on the listener", WSAEventSelect(l, le, FD_ACCEPT) == 0, "error %d", WSAGetLastError());
    SOCKET c = socket(AF_INET, SOCK_STREAM, 0);
    WSAEventSelect(c, ce, FD_CONNECT | FD_READ | FD_CLOSE);
    struct sockaddr_in a = loopback(port);
    int r = connect(c, (struct sockaddr *)&a, sizeof a);
    CHECK("connect after WSAEventSelect is non-blocking", r == SOCKET_ERROR && WSAGetLastError() == WSAEWOULDBLOCK, "r %d error %d", r, WSAGetLastError());
    DWORD w = WSAWaitForMultipleEvents(1, &ce, FALSE, 5000, FALSE);
    CHECK("FD_CONNECT arrives", w == WSA_WAIT_EVENT_0 && WSAEnumNetworkEvents(c, ce, &ne) == 0 && (ne.lNetworkEvents & FD_CONNECT) && ne.iErrorCode[FD_CONNECT_BIT] == 0,
          "wait %lu events %lx", w, ne.lNetworkEvents);
    w = WSAWaitForMultipleEvents(1, &le, FALSE, 5000, FALSE);
    CHECK("FD_ACCEPT arrives", w == WSA_WAIT_EVENT_0 && WSAEnumNetworkEvents(l, le, &ne) == 0 && ne.lNetworkEvents == FD_ACCEPT, "wait %lu events %lx", w, ne.lNetworkEvents);
    CHECK("WSAEnumNetworkEvents resets the event", WaitForSingleObject(le, 0) == WAIT_TIMEOUT, "still set");
    SOCKET s = accept(l, NULL, NULL);
    CHECK("accept after FD_ACCEPT", s != INVALID_SOCKET, "error %d", WSAGetLastError());
    WSAEventSelect(s, se, FD_READ | FD_WRITE | FD_CLOSE);
    w = WSAWaitForMultipleEvents(1, &se, FALSE, 5000, FALSE);
    CHECK("FD_WRITE on a fresh connection", w == WSA_WAIT_EVENT_0 && WSAEnumNetworkEvents(s, se, &ne) == 0 && ne.lNetworkEvents == FD_WRITE, "wait %lu events %lx", w, ne.lNetworkEvents);
    send(c, "ping", 4, 0);
    w = WSAWaitForMultipleEvents(1, &se, FALSE, 5000, FALSE);
    CHECK("FD_READ when data arrives", w == WSA_WAIT_EVENT_0 && WSAEnumNetworkEvents(s, se, &ne) == 0 && ne.lNetworkEvents == FD_READ, "wait %lu events %lx", w, ne.lNetworkEvents);
    char b[8];
    CHECK("recv after FD_READ", recv(s, b, sizeof b, 0) == 4, "error %d", WSAGetLastError());
    closesocket(c);
    w = WSAWaitForMultipleEvents(1, &se, FALSE, 5000, FALSE);
    CHECK("FD_CLOSE when the peer closes", w == WSA_WAIT_EVENT_0 && WSAEnumNetworkEvents(s, se, &ne) == 0 && (ne.lNetworkEvents & FD_CLOSE) && ne.iErrorCode[FD_CLOSE_BIT] == 0,
          "wait %lu events %lx", w, ne.lNetworkEvents);
    u_long off = 0;
    CHECK("FIONBIO can't turn blocking back on under WSAEventSelect", ioctlsocket(s, FIONBIO, &off) == SOCKET_ERROR && WSAGetLastError() == WSAEINVAL, "error %d", WSAGetLastError());
    closesocket(s); closesocket(l);
    WSACloseEvent(le); WSACloseEvent(ce); WSACloseEvent(se);
}

static void overlapped(void) {
    unsigned short port; SOCKET l = listener(SOCK_STREAM, &port);
    LPFN_ACCEPTEX acceptex = NULL; LPFN_CONNECTEX connectex = NULL; LPFN_GETACCEPTEXSOCKADDRS addrs = NULL;
    GUID ga = WSAID_ACCEPTEX, gc = WSAID_CONNECTEX, gs = WSAID_GETACCEPTEXSOCKADDRS; DWORD n;
    WSAIoctl(l, SIO_GET_EXTENSION_FUNCTION_POINTER, &ga, sizeof ga, &acceptex, sizeof acceptex, &n, NULL, NULL);
    WSAIoctl(l, SIO_GET_EXTENSION_FUNCTION_POINTER, &gc, sizeof gc, &connectex, sizeof connectex, &n, NULL, NULL);
    WSAIoctl(l, SIO_GET_EXTENSION_FUNCTION_POINTER, &gs, sizeof gs, &addrs, sizeof addrs, &n, NULL, NULL);
    CHECK("WSAIoctl hands out AcceptEx, ConnectEx, GetAcceptExSockaddrs", acceptex && connectex && addrs, "%p %p %p", (void *)acceptex, (void *)connectex, (void *)addrs);
    if (!acceptex || !connectex || !addrs) return;

    SOCKET as = socket(AF_INET, SOCK_STREAM, 0); char abuf[2 * (sizeof(struct sockaddr_in6) + 16)];
    OVERLAPPED ao = { 0 }; ao.hEvent = WSACreateEvent();
    BOOL ok = acceptex(l, as, abuf, 0, sizeof(struct sockaddr_in6) + 16, sizeof(struct sockaddr_in6) + 16, &n, &ao);
    CHECK("AcceptEx waits for a connection", !ok && WSAGetLastError() == ERROR_IO_PENDING, "ok %d error %d", ok, WSAGetLastError());

    SOCKET c = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in any = loopback(0); bind(c, (struct sockaddr *)&any, sizeof any);
    struct sockaddr_in a = loopback(port);
    OVERLAPPED co = { 0 }; co.hEvent = WSACreateEvent();
    ok = connectex(c, (struct sockaddr *)&a, sizeof a, "first", 5, &n, &co);
    CHECK("ConnectEx starts", ok || WSAGetLastError() == ERROR_IO_PENDING, "error %d", WSAGetLastError());
    DWORD flags = 0;
    CHECK("ConnectEx completes and sends its data", WaitForSingleObject(co.hEvent, 5000) == WAIT_OBJECT_0 && WSAGetOverlappedResult(c, &co, &n, FALSE, &flags) && n == 5,
          "n %lu error %d", n, WSAGetLastError());
    setsockopt(c, SOL_SOCKET, SO_UPDATE_CONNECT_CONTEXT, NULL, 0);
    CHECK("AcceptEx completes", WaitForSingleObject(ao.hEvent, 5000) == WAIT_OBJECT_0 && WSAGetOverlappedResult(l, &ao, &n, FALSE, &flags), "error %d", WSAGetLastError());
    CHECK("SO_UPDATE_ACCEPT_CONTEXT", setsockopt(as, SOL_SOCKET, SO_UPDATE_ACCEPT_CONTEXT, (char *)&l, sizeof l) == 0, "error %d", WSAGetLastError());
    struct sockaddr *loc, *rem; int locl, reml;
    addrs(abuf, 0, sizeof(struct sockaddr_in6) + 16, sizeof(struct sockaddr_in6) + 16, &loc, &locl, &rem, &reml);
    struct sockaddr_in cn; int cl = sizeof cn; getsockname(c, (struct sockaddr *)&cn, &cl);
    CHECK("GetAcceptExSockaddrs gives both ends", locl == sizeof(struct sockaddr_in) && ((struct sockaddr_in *)loc)->sin_port == htons(port) &&
          reml == sizeof(struct sockaddr_in) && ((struct sockaddr_in *)rem)->sin_port == cn.sin_port, "local %d remote %d", locl, reml);

    char rb[16] = { 0 }; WSABUF wb = { sizeof rb, rb }; OVERLAPPED ro = { 0 }; ro.hEvent = WSACreateEvent(); flags = 0;
    int r = WSARecv(as, &wb, 1, &n, &flags, &ro, NULL);
    if (r == 0 || WSAGetLastError() == WSA_IO_PENDING) {
        WaitForSingleObject(ro.hEvent, 5000);
        WSAGetOverlappedResult(as, &ro, &n, FALSE, &flags);
    }
    CHECK("overlapped WSARecv gets ConnectEx's data", n == 5 && !memcmp(rb, "first", 5), "n %lu error %d", n, WSAGetLastError());
    memset(rb, 0, sizeof rb); ResetEvent(ro.hEvent); flags = 0; n = 0;
    r = WSARecv(as, &wb, 1, &n, &flags, &ro, NULL);
    CHECK("overlapped WSARecv waits when nothing is there", r == SOCKET_ERROR && WSAGetLastError() == WSA_IO_PENDING, "r %d error %d", r, WSAGetLastError());
    CHECK("WSAGetOverlappedResult says incomplete", !WSAGetOverlappedResult(as, &ro, &n, FALSE, &flags) && WSAGetLastError() == WSA_IO_INCOMPLETE, "error %d", WSAGetLastError());
    send(c, "second", 6, 0);
    CHECK("the pending WSARecv completes", WaitForSingleObject(ro.hEvent, 5000) == WAIT_OBJECT_0 && WSAGetOverlappedResult(as, &ro, &n, TRUE, &flags) && n == 6 && !memcmp(rb, "second", 6),
          "n %lu error %d", n, WSAGetLastError());
    closesocket(c); closesocket(as); closesocket(l);
    WSACloseEvent(ao.hEvent); WSACloseEvent(co.hEvent); WSACloseEvent(ro.hEvent);
}

static void adapters(void) {
    ULONG probe = 0;
    if (GetProcAddress(GetModuleHandleA("ntdll.dll"), "wine_get_version") && GetAdaptersAddresses(AF_UNSPEC, GAA_FLAG_INCLUDE_PREFIX, NULL, NULL, &probe) == ERROR_INVALID_DATA) {
        printf("skip IP Helper checks: Wine's own IP Helper doesn't work here (GetAdaptersAddresses error 13)\n");
        return;
    }
    DWORD lo_index = 0; NET_LUID luid = { 0 };
    CHECK("GetBestInterface for 127.0.0.1", GetBestInterface(htonl(INADDR_LOOPBACK), &lo_index) == 0 && lo_index, "index %lu", lo_index);
    char name[256] = ""; NET_IFINDEX idx = 0; GUID g, g2 = { 0 };
    CHECK("ConvertInterfaceIndexToLuid / LuidToIndex", ConvertInterfaceIndexToLuid(lo_index, &luid) == 0 && luid.Info.IfType == IF_TYPE_SOFTWARE_LOOPBACK &&
          ConvertInterfaceLuidToIndex(&luid, &idx) == 0 && idx == lo_index, "idx %lu type %u", idx, (unsigned)luid.Info.IfType);
    CHECK("ConvertInterfaceLuidToNameA and if_nametoindex agree", ConvertInterfaceLuidToNameA(&luid, name, sizeof name) == 0 && if_nametoindex(name) == lo_index,
          "name %s", name);
    NET_LUID back = { 0 };
    CHECK("ConvertInterfaceNameToLuidA", ConvertInterfaceNameToLuidA(name, &back) == 0 && back.Value == luid.Value, "name %s", name);
    CHECK("ConvertInterfaceLuidToGuid", ConvertInterfaceLuidToGuid(&luid, &g) == 0 && memcmp(&g, &g2, sizeof g), "failed");
    SOCKADDR_INET dst = { 0 }, src; MIB_IPFORWARD_ROW2 row;
    dst.Ipv4.sin_family = AF_INET; dst.Ipv4.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    ULONG r = GetBestRoute2(NULL, 0, NULL, &dst, 0, &row, &src);
    CHECK("GetBestRoute2 for 127.0.0.1", r == 0 && row.InterfaceIndex == lo_index && src.Ipv4.sin_family == AF_INET && src.Ipv4.sin_addr.s_addr == htonl(INADDR_LOOPBACK),
          "r %lu if %lu", r, row.InterfaceIndex);
    MIB_UNICASTIPADDRESS_TABLE *t = NULL; int found = 0;
    r = GetUnicastIpAddressTable(AF_INET, &t);
    for (ULONG i = 0; t && i < t->NumEntries; i++)
        if (t->Table[i].Address.Ipv4.sin_addr.s_addr == htonl(INADDR_LOOPBACK) && t->Table[i].OnLinkPrefixLength == 8 && t->Table[i].InterfaceIndex == lo_index) found = 1;
    CHECK("GetUnicastIpAddressTable has 127.0.0.1/8 on loopback", r == 0 && found, "r %lu", r);
    if (t) FreeMibTable(t);

    ULONG size = 0;
    r = GetAdaptersAddresses(AF_UNSPEC, GAA_FLAG_INCLUDE_PREFIX, NULL, NULL, &size);
    CHECK("GetAdaptersAddresses asks for room", r == ERROR_BUFFER_OVERFLOW && size > sizeof(IP_ADAPTER_ADDRESSES), "r %lu size %lu", r, size);
    IP_ADAPTER_ADDRESSES *aa = malloc(size ? size : 1);
    r = GetAdaptersAddresses(AF_UNSPEC, GAA_FLAG_INCLUDE_PREFIX, NULL, aa, &size);
    IP_ADAPTER_ADDRESSES *lo = NULL; int has127 = 0, prefix8 = 0;
    for (IP_ADAPTER_ADDRESSES *p = r == 0 ? aa : NULL; p; p = p->Next) if (p->IfIndex == lo_index) lo = p;
    for (IP_ADAPTER_UNICAST_ADDRESS *u = lo ? lo->FirstUnicastAddress : NULL; u; u = u->Next)
        if (u->Address.lpSockaddr->sa_family == AF_INET && ((struct sockaddr_in *)u->Address.lpSockaddr)->sin_addr.s_addr == htonl(INADDR_LOOPBACK) && u->OnLinkPrefixLength == 8) has127 = 1;
    for (IP_ADAPTER_PREFIX *x = lo ? lo->FirstPrefix : NULL; x; x = x->Next) if (x->PrefixLength == 8 && x->Address.lpSockaddr->sa_family == AF_INET) prefix8 = 1;
    CHECK("GetAdaptersAddresses lists loopback with 127.0.0.1/8", r == 0 && lo && has127 && lo->IfType == IF_TYPE_SOFTWARE_LOOPBACK && lo->Luid.Value == luid.Value &&
          lo->AdapterName && lo->FriendlyName && lo->Length >= 376, "r %lu", r);
    CHECK("GAA_FLAG_INCLUDE_PREFIX gives the /8 prefix", prefix8, "missing");
    free(aa);
}

static DWORD WINAPI close_later(void *p) { Sleep(200); closesocket((SOCKET)(UINT_PTR)p); return 0; }

int main(void) {
    SOCKET early = socket(AF_INET, SOCK_STREAM, 0);
    CHECK("socket before WSAStartup says WSANOTINITIALISED", early == INVALID_SOCKET && WSAGetLastError() == WSANOTINITIALISED, "error %d", WSAGetLastError());
    WSADATA wd;
    CHECK("WSAStartup 2.2", WSAStartup(MAKEWORD(2, 2), &wd) == 0 && wd.wVersion == MAKEWORD(2, 2) && wd.wHighVersion == MAKEWORD(2, 2), "version %x", wd.wVersion);
    WSASetLastError(1234);
    CHECK("WSASetLastError / WSAGetLastError", WSAGetLastError() == 1234, "%d", WSAGetLastError());
    tcp_echo();
    timeouts_and_select();
    udp();
    names();
    events();
    overlapped();
    adapters();
    unsigned short port; SOCKET l = listener(SOCK_STREAM, &port);
    HANDLE t = CreateThread(NULL, 0, close_later, (void *)(UINT_PTR)l, 0, NULL);
    SOCKET s = accept(l, NULL, NULL);
    CHECK("closesocket from another thread ends a blocked accept", s == INVALID_SOCKET, "accepted");
    WaitForSingleObject(t, 5000); CloseHandle(t);
    CHECK("closesocket on a closed socket says WSAENOTSOCK", closesocket(l) == SOCKET_ERROR && WSAGetLastError() == WSAENOTSOCK, "error %d", WSAGetLastError());
    CHECK("WSACleanup", WSACleanup() == 0, "error %d", WSAGetLastError());
    return fails;
}
