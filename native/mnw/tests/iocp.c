/* I/O completion port checks, built with MinGW and run under mnw (and, to compare, Wine or Windows): packets,
   timeouts, alertable waits, closing a port, a socket echo server driven by one port, notification modes,
   GetOverlappedResult(Ex) and cancellation. Prints "ok name" or "FAIL name: detail"; the exit code is the number of failures. */
#include <winsock2.h>
#include <ws2tcpip.h>
#include <mswsock.h>
#include <windows.h>
#include <stdio.h>
#include <string.h>

static int fails;
static int on_wine(void) { return GetProcAddress(GetModuleHandleA("ntdll.dll"), "wine_get_version") != NULL; }
#define CHECK(name, cond, ...) do { if (cond) printf("ok %s\n", name); else { printf("FAIL %s: ", name); printf(__VA_ARGS__); printf("\n"); fails++; } } while (0)

/* ---------- packets ---------- */

#define NPACKETS 10000
static HANDLE port;
static volatile LONG seen[NPACKETS], extra;
static DWORD WINAPI consumer(void *unused) {
    for (;;) {
        DWORD n; ULONG_PTR key; OVERLAPPED *ov;
        if (!GetQueuedCompletionStatus(port, &n, &key, &ov, 10000)) return 1;
        if (key == (ULONG_PTR)-1) return 0;
        if (key < NPACKETS && n == (DWORD)key * 3 && ov == (OVERLAPPED *)(key + 0x1000)) InterlockedIncrement(&seen[key]);
        else InterlockedIncrement(&extra);
    }
}

static int apc_ran;
static void WINAPI apc(ULONG_PTR p) { apc_ran = (int)p; }

static DWORD WINAPI wait_on_port(void *p) {
    DWORD n; ULONG_PTR key; OVERLAPPED *ov = (OVERLAPPED *)1;
    BOOL ok = GetQueuedCompletionStatus((HANDLE)p, &n, &key, &ov, 5000);
    return ok ? 0 : GetLastError();
}

static void packets(void) {
    port = CreateIoCompletionPort(INVALID_HANDLE_VALUE, NULL, 0, 4);
    CHECK("CreateIoCompletionPort makes a port", port != NULL, "error %lu", GetLastError());
    HANDLE t[4];
    for (int i = 0; i < 4; i++) t[i] = CreateThread(NULL, 0, consumer, NULL, 0, NULL);
    for (int i = 0; i < NPACKETS; i++) PostQueuedCompletionStatus(port, (DWORD)i * 3, (ULONG_PTR)i, (OVERLAPPED *)(ULONG_PTR)(i + 0x1000));
    for (int i = 0; i < 4; i++) PostQueuedCompletionStatus(port, 0, (ULONG_PTR)-1, NULL);
    DWORD w = WaitForMultipleObjects(4, t, TRUE, 20000), rc = 0, code;
    for (int i = 0; i < 4; i++) { GetExitCodeThread(t[i], &code); rc |= code; CloseHandle(t[i]); }
    int once = 1;
    for (int i = 0; i < NPACKETS; i++) if (seen[i] != 1) once = 0;
    CHECK("10,000 packets across 4 threads, each exactly once", w == WAIT_OBJECT_0 && !rc && once && !extra, "wait %lu rc %lu extra %ld", w, rc, extra);

    DWORD n; ULONG_PTR key; OVERLAPPED *ov = (OVERLAPPED *)1;
    DWORD t0 = GetTickCount();
    BOOL ok = GetQueuedCompletionStatus(port, &n, &key, &ov, 150);
    DWORD dt = GetTickCount() - t0;
    CHECK("GetQueuedCompletionStatus times out", !ok && GetLastError() == WAIT_TIMEOUT && ov == NULL && dt >= 100, "ok %d error %lu after %lu ms", ok, GetLastError(), dt);

    for (int i = 0; i < 5; i++) PostQueuedCompletionStatus(port, 10 + i, 100 + i, NULL);
    OVERLAPPED_ENTRY e[8]; ULONG got = 0;
    ok = GetQueuedCompletionStatusEx(port, e, 8, &got, 1000, FALSE);
    CHECK("GetQueuedCompletionStatusEx takes a batch in order", ok && got == 5 && e[0].lpCompletionKey == 100 && e[4].lpCompletionKey == 104 && e[4].dwNumberOfBytesTransferred == 14,
          "ok %d got %lu", ok, got);

    QueueUserAPC(apc, GetCurrentThread(), 7);
    ok = GetQueuedCompletionStatusEx(port, e, 8, &got, 5000, TRUE);
    CHECK("an alertable GetQueuedCompletionStatusEx runs the APC and returns", !ok && GetLastError() == WAIT_IO_COMPLETION && apc_ran == 7, "ok %d error %lu apc %d", ok, GetLastError(), apc_ran);
    CloseHandle(port);

    HANDLE p2 = CreateIoCompletionPort(INVALID_HANDLE_VALUE, NULL, 0, 0);
    HANDLE w2 = CreateThread(NULL, 0, wait_on_port, p2, 0, NULL);
    Sleep(200);
    CloseHandle(p2);
    DWORD code2 = 0;
    CHECK("closing the port wakes its waiter with ERROR_ABANDONED_WAIT_0", WaitForSingleObject(w2, 5000) == WAIT_OBJECT_0 && GetExitCodeThread(w2, &code2) && code2 == ERROR_ABANDONED_WAIT_0,
          "code %lu", code2);
    CloseHandle(w2);
}

/* ---------- sockets ---------- */

static SOCKET listener(unsigned short *port_out) {
    SOCKET s = WSASocketW(AF_INET, SOCK_STREAM, IPPROTO_TCP, NULL, 0, WSA_FLAG_OVERLAPPED);
    struct sockaddr_in a = { 0 }; a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    bind(s, (struct sockaddr *)&a, sizeof a); listen(s, 16);
    int l = sizeof a; getsockname(s, (struct sockaddr *)&a, &l); *port_out = ntohs(a.sin_port);
    return s;
}
static SOCKET client(unsigned short port) {
    SOCKET c = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in a = { 0 }; a.sin_family = AF_INET; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK); a.sin_port = htons(port);
    connect(c, (struct sockaddr *)&a, sizeof a);
    return c;
}
static void pair(SOCKET *server, SOCKET *cl) {
    unsigned short p; SOCKET l = listener(&p);
    *cl = client(p); *server = accept(l, NULL, NULL);
    closesocket(l);
}

/* An echo server run entirely from one completion port */
enum { K_ACCEPT = 1, K_RECV, K_SEND };
struct conn { OVERLAPPED ov; int kind; SOCKET s; char buf[256]; char addrs[2 * (sizeof(struct sockaddr_in6) + 16)]; WSABUF wb; };
static LPFN_ACCEPTEX acceptex;
static unsigned short echo_port;
static volatile LONG echo_ready;
static int post_recv(struct conn *c) {
    DWORD flags = 0; c->kind = K_RECV; memset(&c->ov, 0, sizeof c->ov); c->wb.buf = c->buf; c->wb.len = sizeof c->buf;
    return WSARecv(c->s, &c->wb, 1, NULL, &flags, &c->ov, NULL) == 0 || WSAGetLastError() == WSA_IO_PENDING;
}
static DWORD WINAPI echo_server(void *unused) {
    HANDLE p = CreateIoCompletionPort(INVALID_HANDLE_VALUE, NULL, 0, 1);
    SOCKET l = listener(&echo_port);
    CreateIoCompletionPort((HANDLE)l, p, 0, 0);
    GUID g = WSAID_ACCEPTEX; DWORD n;
    WSAIoctl(l, SIO_GET_EXTENSION_FUNCTION_POINTER, &g, sizeof g, &acceptex, sizeof acceptex, &n, NULL, NULL);
    struct conn c[3];
    for (int i = 0; i < 3; i++) {
        memset(&c[i], 0, sizeof c[i]); c[i].kind = K_ACCEPT; c[i].s = WSASocketW(AF_INET, SOCK_STREAM, IPPROTO_TCP, NULL, 0, WSA_FLAG_OVERLAPPED);
        if (!acceptex(l, c[i].s, c[i].addrs, 0, sizeof(struct sockaddr_in6) + 16, sizeof(struct sockaddr_in6) + 16, &n, &c[i].ov) && WSAGetLastError() != ERROR_IO_PENDING) return 10;
    }
    InterlockedExchange(&echo_ready, 1);
    int open = 3, echoed = 0;
    while (open) {
        OVERLAPPED *ov; ULONG_PTR key;
        BOOL ok = GetQueuedCompletionStatus(p, &n, &key, &ov, 10000);
        if (!ov) return 11;
        struct conn *x = (struct conn *)ov;
        if (!ok) { closesocket(x->s); open--; continue; }
        if (x->kind == K_ACCEPT) {
            setsockopt(x->s, SOL_SOCKET, SO_UPDATE_ACCEPT_CONTEXT, (char *)&l, sizeof l);
            if (!CreateIoCompletionPort((HANDLE)x->s, p, 1, 0) || !post_recv(x)) return 12;
        }
        else if (x->kind == K_RECV) {
            if (!n) { closesocket(x->s); open--; continue; }
            x->kind = K_SEND; x->wb.len = n; memset(&x->ov, 0, sizeof x->ov);
            if (WSASend(x->s, &x->wb, 1, NULL, 0, &x->ov, NULL) && WSAGetLastError() != WSA_IO_PENDING) return 13;
            echoed++;
        }
        else if (!post_recv(x)) return 14;
    }
    closesocket(l); CloseHandle(p);
    return echoed >= 3 ? 0 : 15;
}

static void echo(void) {
    HANDLE t = CreateThread(NULL, 0, echo_server, NULL, 0, NULL);
    for (int i = 0; i < 500 && !echo_ready; i++) Sleep(10);
    SOCKET cl[3]; char want[3][32], got[3][32]; int good = 0;
    for (int i = 0; i < 3; i++) cl[i] = client(echo_port);
    for (int i = 0; i < 3; i++) { sprintf(want[i], "client %d says hi", i); send(cl[i], want[i], (int)strlen(want[i]), 0); }
    for (int i = 0; i < 3; i++) {
        int n = 0, len = (int)strlen(want[i]); memset(got[i], 0, sizeof got[i]);
        while (n < len) { int k = recv(cl[i], got[i] + n, len - n, 0); if (k <= 0) break; n += k; }
        if (n == len && !memcmp(got[i], want[i], len)) good++;
    }
    for (int i = 0; i < 3; i++) closesocket(cl[i]);
    DWORD code = 99;
    CHECK("an echo server driven by one port (AcceptEx, WSARecv, WSASend)", good == 3 && WaitForSingleObject(t, 10000) == WAIT_OBJECT_0 && GetExitCodeThread(t, &code) && code == 0,
          "echoed %d server code %lu", good, code);
    CloseHandle(t);
}

static DWORD WINAPI send_later(void *p) { Sleep(200); send((SOCKET)(UINT_PTR)p, "late", 4, 0); return 0; }

static void results_and_cancel(void) {
    SOCKET s, c; pair(&s, &c);
    HANDLE p = CreateIoCompletionPort((HANDLE)s, NULL, 42, 0);
    CHECK("CreateIoCompletionPort associates a socket", p != NULL, "error %lu", GetLastError());
    HANDLE p2 = CreateIoCompletionPort(INVALID_HANDLE_VALUE, NULL, 0, 0);
    CHECK("a handle can't join a second port", CreateIoCompletionPort((HANDLE)s, p2, 1, 0) == NULL && GetLastError() == ERROR_INVALID_PARAMETER, "error %lu", GetLastError());
    CloseHandle(p2);

    char buf[16]; WSABUF wb = { sizeof buf, buf }; DWORD flags = 0, n = 0; OVERLAPPED ov = { 0 };
    send(c, "ping", 4, 0); Sleep(100);
    int r = WSARecv(s, &wb, 1, &n, &flags, &ov, NULL);
    OVERLAPPED *got = NULL; ULONG_PTR key = 0;
    BOOL ok = GetQueuedCompletionStatus(p, &n, &key, &got, 1000);
    CHECK("an immediate success still posts a packet", (r == 0 || WSAGetLastError() == WSA_IO_PENDING) && ok && got == &ov && key == 42 && n == 4, "r %d ok %d key %lu n %lu", r, ok, (unsigned long)key, n);

    CHECK("SetFileCompletionNotificationModes", SetFileCompletionNotificationModes((HANDLE)s, FILE_SKIP_COMPLETION_PORT_ON_SUCCESS), "error %lu", GetLastError());
    send(c, "pong", 4, 0); Sleep(100);
    memset(&ov, 0, sizeof ov); flags = 0;
    r = WSARecv(s, &wb, 1, &n, &flags, &ov, NULL);
    ok = GetQueuedCompletionStatus(p, &n, &key, &got, 150);
    CHECK("FILE_SKIP_COMPLETION_PORT_ON_SUCCESS: no packet for an immediate success", r == 0 && !ok && GetLastError() == WAIT_TIMEOUT, "r %d ok %d error %lu", r, ok, GetLastError());

    memset(&ov, 0, sizeof ov); flags = 0;
    r = WSARecv(s, &wb, 1, &n, &flags, &ov, NULL);
    CHECK("WSARecv waits on an empty socket", r == SOCKET_ERROR && WSAGetLastError() == WSA_IO_PENDING, "r %d error %d", r, WSAGetLastError());
    DWORD t0 = GetTickCount();
    ok = GetOverlappedResultEx((HANDLE)s, &ov, &n, 150, FALSE);
    CHECK("GetOverlappedResultEx times out", !ok && GetLastError() == WAIT_TIMEOUT && GetTickCount() - t0 >= 100, "ok %d error %lu", ok, GetLastError());
    CHECK("CancelIoEx cancels it", CancelIoEx((HANDLE)s, &ov), "error %lu", GetLastError());
    got = NULL;
    ok = GetQueuedCompletionStatus(p, &n, &key, &got, 1000);
    CHECK("the cancelled operation's packet says ERROR_OPERATION_ABORTED", !ok && got == &ov && GetLastError() == ERROR_OPERATION_ABORTED, "ok %d got %p error %lu", ok, (void *)got, GetLastError());
    CHECK("WSAGetOverlappedResult says WSA_OPERATION_ABORTED", !WSAGetOverlappedResult(s, &ov, &n, FALSE, &flags) && WSAGetLastError() == WSA_OPERATION_ABORTED, "error %d", WSAGetLastError());
    CHECK("CancelIoEx with nothing pending says ERROR_NOT_FOUND", !CancelIoEx((HANDLE)s, NULL) && GetLastError() == ERROR_NOT_FOUND, "error %lu", GetLastError());

    memset(&ov, 0, sizeof ov); flags = 0;
    WSARecv(s, &wb, 1, &n, &flags, &ov, NULL);
    HANDLE t = CreateThread(NULL, 0, send_later, (void *)(UINT_PTR)c, 0, NULL);
    n = 0;
    ok = GetOverlappedResult((HANDLE)s, &ov, &n, TRUE);
    CHECK("GetOverlappedResult waits without an event", ok && n == 4 && !memcmp(buf, "late", 4), "ok %d n %lu error %lu", ok, n, GetLastError());
    WaitForSingleObject(t, 5000); CloseHandle(t);
    GetQueuedCompletionStatus(p, &n, &key, &got, 1000);

    OVERLAPPED eo = { 0 }; HANDLE ev = CreateEventW(NULL, TRUE, FALSE, NULL); eo.hEvent = (HANDLE)((ULONG_PTR)ev | 1);
    send(c, "bit", 3, 0); Sleep(100); flags = 0;
    SetFileCompletionNotificationModes((HANDLE)s, 0);
    WSARecv(s, &wb, 1, &n, &flags, &eo, NULL);
    ok = GetQueuedCompletionStatus(p, &n, &key, &got, 150);
    CHECK("an event with its low bit set gets signalled and no packet is posted", WaitForSingleObject(ev, 1000) == WAIT_OBJECT_0 && !ok && GetLastError() == WAIT_TIMEOUT, "ok %d", ok);
    CloseHandle(ev);

    OVERLAPPED co = { 0 }; co.hEvent = CreateEventW(NULL, TRUE, FALSE, NULL); flags = 0;
    WSARecv(s, &wb, 1, &n, &flags, &co, NULL);
    CHECK("CancelIo cancels this thread's operations", CancelIo((HANDLE)s) && WaitForSingleObject(co.hEvent, 1000) == WAIT_OBJECT_0 && co.Internal == 0xC0000120, "status %lx", (unsigned long)co.Internal);
    GetQueuedCompletionStatus(p, &n, &key, &got, 1000);

    OVERLAPPED last = { 0 }; flags = 0;
    WSARecv(s, &wb, 1, &n, &flags, &last, NULL);
    closesocket(s);
    got = NULL;
    ok = GetQueuedCompletionStatus(p, &n, &key, &got, 1000);
    DWORD err = GetLastError();
    /* Windows documents WSA_OPERATION_ABORTED here; Wine reports its own code */
    CHECK("closesocket ends a pending operation through the port", !ok && got == &last && (err == ERROR_OPERATION_ABORTED || on_wine()), "ok %d got %p/%p error %lu", ok, (void *)got, (void *)&last, err);
    CloseHandle(co.hEvent);
    closesocket(c); CloseHandle(p);
}

int main(void) {
    WSADATA wd; WSAStartup(MAKEWORD(2, 2), &wd);
    packets();
    echo();
    results_and_cancel();
    WSACleanup();
    return fails;
}
