/* ws2_32.dll and mswsock.dll on Mercury: Windows sockets on Mercury's own sockets.

   A SOCKET is a Windows handle (H_FILE) around a Mercury socket, so CloseHandle and the handle table work on it.
   Every socket is non-blocking underneath; Windows' blocking mode, SO_RCVTIMEO and SO_SNDTIMEO are kept here and
   carried out by waiting in poll(), which also lets closesocket wake a thread blocked on the same socket.
   WSAEventSelect and overlapped operations are driven by one monitor thread (epoll), which signals the program's
   event objects through Mercury's kernel32 and queues completion routines to the issuing thread as APCs. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/epoll.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/uio.h>
#include <sys/un.h>
#include <netinet/tcp.h>
#include <linux/sockios.h>
#include "ws2.h"
#include "k32io.h"

struct wsabuf { uint32_t len; char *buf; };

/* ---------- errors ---------- */

int ws2_fail(int err) { mnw_set_last_error((DWORD)err); return SOCKET_ERROR; }

int ws2_errno(int e) {
    switch (e) {
    case 0: return 0;
    case EINTR: return WSAEINTR;
    case EBADF: case ENOTSOCK: return WSAENOTSOCK;
    case EACCES: case EPERM: return WSAEACCES;
    case EFAULT: return WSAEFAULT;
    case EINVAL: return WSAEINVAL;
    case EMFILE: case ENFILE: return WSAEMFILE;
    case EAGAIN: return WSAEWOULDBLOCK;
    case EINPROGRESS: return WSAEINPROGRESS;
    case EALREADY: return WSAEALREADY;
    case EDESTADDRREQ: return WSAEDESTADDRREQ;
    case EMSGSIZE: return WSAEMSGSIZE;
    case EPROTOTYPE: return WSAEPROTOTYPE;
    case ENOPROTOOPT: return WSAENOPROTOOPT;
    case EPROTONOSUPPORT: return WSAEPROTONOSUPPORT;
    case ESOCKTNOSUPPORT: return WSAESOCKTNOSUPPORT;
    case EOPNOTSUPP: return WSAEOPNOTSUPP;
    case EPFNOSUPPORT: return WSAEPFNOSUPPORT;
    case EAFNOSUPPORT: return WSAEAFNOSUPPORT;
    case EADDRINUSE: return WSAEADDRINUSE;
    case EADDRNOTAVAIL: return WSAEADDRNOTAVAIL;
    case ENETDOWN: return WSAENETDOWN;
    case ENETUNREACH: return WSAENETUNREACH;
    case ENETRESET: return WSAENETRESET;
    case ECONNABORTED: return WSAECONNABORTED;
    case ECONNRESET: case EPIPE: return WSAECONNRESET;
    case ENOBUFS: case ENOMEM: return WSAENOBUFS;
    case EISCONN: return WSAEISCONN;
    case ENOTCONN: return WSAENOTCONN;
    case ESHUTDOWN: return WSAESHUTDOWN;
    case ETOOMANYREFS: return WSAETOOMANYREFS;
    case ETIMEDOUT: return WSAETIMEDOUT;
    case ECONNREFUSED: return WSAECONNREFUSED;
    case ELOOP: return WSAELOOP;
    case ENAMETOOLONG: return WSAENAMETOOLONG;
    case EHOSTDOWN: return WSAEHOSTDOWN;
    case EHOSTUNREACH: return WSAEHOSTUNREACH;
    case ENOTEMPTY: return WSAENOTEMPTY;
    case ENOENT: return WSAEADDRNOTAVAIL;   /* an AF_UNIX path that isn't there */
    default: return WSAEINVAL;
    }
}

/* Overlapped results are NT status codes in OVERLAPPED.Internal, as on Windows. */
static const struct { uint32_t st; int err; } STATUS[] = {
    { 0, 0 }, { 0xC0000120, 995 /* WSA_OPERATION_ABORTED */ }, { 0xC000020D, WSAECONNRESET }, { 0xC0000236, WSAECONNREFUSED },
    { 0xC0000241, WSAECONNABORTED }, { 0xC00000B5, WSAETIMEDOUT }, { 0xC000023C, WSAENETUNREACH }, { 0xC000023D, WSAEHOSTUNREACH },
    { 0x80000005, WSAEMSGSIZE }, { 0xC0000140, WSAENOTCONN }, { 0xC000020A, WSAEADDRINUSE }, { 0xC000009A, WSAENOBUFS },
    { 0xC000000D, WSAEINVAL }, { 0xC000020B, WSAEADDRNOTAVAIL }, { 0xC0000022, WSAEACCES }, { 0xC000013B, WSAESHUTDOWN },
};
static uint32_t status_of(int err) {
    for (size_t i = 0; i < sizeof STATUS / sizeof *STATUS; i++) if (STATUS[i].err == err) return STATUS[i].st;
    return 0xC0000001;   /* STATUS_UNSUCCESSFUL */
}
static int err_of(uint32_t st) {
    for (size_t i = 0; i < sizeof STATUS / sizeof *STATUS; i++) if (STATUS[i].st == st) return STATUS[i].err;
    return WSAEINVAL;
}

/* ---------- addresses ---------- */

int ws2_family_in(int f) { return f == WAF_INET6 ? AF_INET6 : f == WAF_INET ? AF_INET : f == WAF_UNIX ? AF_UNIX : f == WAF_UNSPEC ? AF_UNSPEC : -1; }
int ws2_family_out(int f) { return f == AF_INET6 ? WAF_INET6 : f == AF_INET ? WAF_INET : f == AF_UNIX ? WAF_UNIX : f == AF_UNSPEC ? WAF_UNSPEC : -1; }

int ws2_sa_in(const void *w, int wlen, struct sockaddr_storage *u, socklen_t *ulen) {
    if (!w || wlen < 2) return WSAEFAULT;
    memset(u, 0, sizeof *u);
    int f = ws2_family_in(*(const uint16_t *)w);
    if (f == AF_INET) { if (wlen < 16) return WSAEFAULT; memcpy(u, w, 16); *ulen = 16; }
    else if (f == AF_INET6) { if (wlen < 24) return WSAEFAULT; memcpy(u, w, wlen < 28 ? 24 : 28); *ulen = 28; }
    else if (f == AF_UNIX) {
        if (wlen > (int)sizeof(struct sockaddr_un)) wlen = sizeof(struct sockaddr_un);
        memcpy(u, w, (size_t)wlen); *ulen = (socklen_t)wlen;
    }
    else if (f == AF_UNSPEC) { *ulen = (socklen_t)(wlen < 16 ? wlen : 16); }
    else return WSAEAFNOSUPPORT;
    u->ss_family = (sa_family_t)f;
    return 0;
}

size_t ws2_sa_wlen(const struct sockaddr *u) {
    return u->sa_family == AF_INET6 ? 28 : u->sa_family == AF_INET ? 16 : u->sa_family == AF_UNIX ? sizeof(struct sockaddr_un) : 16;
}

int ws2_sa_out(const struct sockaddr *u, socklen_t ulen, void *w, int *wlen) {
    if (!w || !wlen) return WSAEFAULT;
    size_t need = u->sa_family == AF_UNIX ? ulen : ws2_sa_wlen(u);
    if (*wlen < 0 || (size_t)*wlen < need) return WSAEFAULT;
    memcpy(w, u, need < ulen ? need : ulen);
    if (need > ulen) memset((char *)w + ulen, 0, need - ulen);
    *(uint16_t *)w = (uint16_t)ws2_family_out(u->sa_family);
    *wlen = (int)need;
    return 0;
}

/* ---------- Mercury's kernel32, for event objects, threads and APCs ---------- */

void *ws2_k32(const char *name) { return mnw_lookup("kernel32.dll", name); }
static HANDLE (WINAPI *k_CreateEventW)(void *, BOOL, BOOL, const WCHAR *);
static BOOL (WINAPI *k_SetEvent)(HANDLE), (WINAPI *k_ResetEvent)(HANDLE), (WINAPI *k_CloseHandle)(HANDLE);
static DWORD (WINAPI *k_WaitForMultipleObjectsEx)(DWORD, const HANDLE *, BOOL, DWORD, BOOL);
static BOOL (WINAPI *k_DuplicateHandle)(HANDLE, HANDLE, HANDLE, HANDLE *, DWORD, BOOL, DWORD);
static pthread_once_t k32_once = PTHREAD_ONCE_INIT;
static void k32_load(void) {
    k_CreateEventW = ws2_k32("CreateEventW"); k_SetEvent = ws2_k32("SetEvent"); k_ResetEvent = ws2_k32("ResetEvent");
    k_CloseHandle = ws2_k32("CloseHandle"); k_WaitForMultipleObjectsEx = ws2_k32("WaitForMultipleObjectsEx");
    k_DuplicateHandle = ws2_k32("DuplicateHandle");
}
static void k32(void) { pthread_once(&k32_once, k32_load); }

/* ---------- startup ---------- */

static int startups;
int ws2_need_startup(void) { if (__atomic_load_n(&startups, __ATOMIC_ACQUIRE) > 0) return 0; ws2_fail(WSANOTINITIALISED); return -1; }

static int WINAPI WSAStartup(uint16_t want, uint8_t *data) {
    if (!data) return WSAEFAULT;
    if ((want & 0xFF) < 1) return WSAVERNOTSUPPORTED;
    uint16_t v = (want & 0xFF) > 2 || ((want & 0xFF) == 2 && (want >> 8) > 2) ? 0x0202 : want;
    memset(data, 0, 408);
    *(uint16_t *)data = v; *(uint16_t *)(data + 2) = 0x0202;
    strcpy((char *)data + 16, "WinSock 2.0");
    strcpy((char *)data + 273, "Running");
    __atomic_add_fetch(&startups, 1, __ATOMIC_ACQ_REL);
    return 0;
}
static int WINAPI WSACleanup(void) {
    int n = __atomic_load_n(&startups, __ATOMIC_ACQUIRE);
    while (n > 0 && !__atomic_compare_exchange_n(&startups, &n, n - 1, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {}
    return n > 0 ? 0 : ws2_fail(WSANOTINITIALISED);
}
static int WINAPI WSAGetLastError(void) { return (int)mnw_get_last_error(); }
static void WINAPI WSASetLastError(int e) { mnw_set_last_error((DWORD)e); }

/* ---------- sockets ---------- */

#define FD_READ 1
#define FD_WRITE 2
#define FD_OOB 4
#define FD_ACCEPT 8
#define FD_CONNECT 16
#define FD_CLOSE 32
#define FD_ALL 63
enum { ST_NEW, ST_CONNECTING, ST_CONNECTED, ST_LISTENING };
struct op;
struct sk {
    int fd, family, type, protocol;
    int nonblock, state, shut_rd, shut_wr, exclusive, udp_noreset, so_error, waiters;
    uint32_t rcvtimeo, sndtimeo;           /* ms; 0 waits for ever */
    int64_t connected_at;
    HANDLE event; uint32_t mask, armed, pending; int errors[10];
    int close_deferred, dead;              /* FD_CLOSE waits for unread data; nothing more to report */
    uint32_t watching;                     /* what epoll is asked for, 0 when not registered */
    struct op *ops;
};
#define NSK 1024
static struct sk socks[NSK];
static pthread_mutex_t lk = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t done_cv = PTHREAD_COND_INITIALIZER;
static void lock(void) { pthread_mutex_lock(&lk); }
static void unlock(void) { pthread_mutex_unlock(&lk); }

static int64_t mono_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000LL + t.tv_nsec / 1000000; }

static void sk_init(struct sk *k, int fd, int family, int type, int protocol) {
    memset(k, 0, sizeof *k);
    k->fd = fd; k->family = family; k->type = type; k->protocol = protocol;
}

static size_t sk_index(SOCKET s) { return (size_t)(s / 4 - 1); }

/* The socket behind a SOCKET, or NULL with WSAENOTSOCK. A socket handle this file didn't make (DuplicateHandle) is
   adopted on first use. */
static struct sk *sk_get(SOCKET s) {
    struct mnw_handle *e = s && s % 4 == 0 && sk_index(s) < NSK ? mnw_handle_get((HANDLE)s) : NULL;
    if (!e || e->kind != H_FILE) { ws2_fail(WSAENOTSOCK); return NULL; }
    struct sk *k = &socks[sk_index(s)];
    if (k->fd == e->fd) return k;
    struct stat st;
    if (fstat(e->fd, &st) || !S_ISSOCK(st.st_mode)) { ws2_fail(WSAENOTSOCK); return NULL; }
    int dom = 0, type = 0, proto = 0; socklen_t l = sizeof(int);
    getsockopt(e->fd, SOL_SOCKET, SO_DOMAIN, &dom, &l); l = sizeof(int);
    getsockopt(e->fd, SOL_SOCKET, SO_TYPE, &type, &l); l = sizeof(int);
    getsockopt(e->fd, SOL_SOCKET, SO_PROTOCOL, &proto, &l);
    lock();
    if (k->fd != e->fd) {
        sk_init(k, e->fd, dom, type, proto);
        int fl = fcntl(e->fd, F_GETFL);
        k->nonblock = fl >= 0 && (fl & O_NONBLOCK);
        fcntl(e->fd, F_SETFL, fl | O_NONBLOCK);
        int acc = 0; l = sizeof acc; struct sockaddr_storage ss; socklen_t sl = sizeof ss;
        if (!getsockopt(e->fd, SOL_SOCKET, SO_ACCEPTCONN, &acc, &l) && acc) k->state = ST_LISTENING;
        else if (!getpeername(e->fd, (struct sockaddr *)&ss, &sl)) { k->state = ST_CONNECTED; k->connected_at = mono_ms(); }
    }
    unlock();
    return k;
}

static SOCKET sk_new(int fd, int family, int type, int protocol) {
    HANDLE h = mnw_handle_new(H_FILE, fd, 0);
    if (h == INVALID_HANDLE || sk_index((SOCKET)h) >= NSK) {
        if (h != INVALID_HANDLE) mnw_handle_close(h); else close(fd);
        ws2_fail(WSAEMFILE); return INVALID_SOCKET;
    }
    struct sk *k = &socks[sk_index((SOCKET)h)];
    lock(); sk_init(k, fd, family, type, protocol); unlock();
    return (SOCKET)h;
}

/* Waits for the socket to become ready; 0, or WSAETIMEDOUT, or WSAEINTR when it was closed meanwhile. */
static int sk_block(struct sk *k, int fd, short ev, uint32_t ms) {
    int64_t deadline = ms ? mono_ms() + ms : 0;
    __atomic_add_fetch(&k->waiters, 1, __ATOMIC_ACQ_REL);
    int r;
    for (;;) {
        int wait = -1;
        if (deadline) { int64_t left = deadline - mono_ms(); wait = left > 0 ? (int)left : 0; }
        struct pollfd p = { fd, ev, 0 };
        int n = poll(&p, 1, wait);
        if (k->fd != fd) { r = WSAEINTR; break; }
        if (n < 0 && errno == EINTR) continue;
        if (n == 0) { r = WSAETIMEDOUT; break; }
        r = 0; break;
    }
    __atomic_sub_fetch(&k->waiters, 1, __ATOMIC_ACQ_REL);
    return r;
}

static SOCKET make_socket(int af, int type, int protocol) {
    if (ws2_need_startup()) return INVALID_SOCKET;
    int f = ws2_family_in(af);
    if (f < 0 || f == AF_UNSPEC) { ws2_fail(WSAEAFNOSUPPORT); return INVALID_SOCKET; }
    if (type < 1 || type > 5) { ws2_fail(WSAESOCKTNOSUPPORT); return INVALID_SOCKET; }
    int fd = socket(f, type | SOCK_CLOEXEC | SOCK_NONBLOCK, protocol);
    if (fd < 0) { ws2_fail(ws2_errno(errno)); return INVALID_SOCKET; }
    int one = 1;
    if (f == AF_INET6) setsockopt(fd, IPPROTO_IPV6, IPV6_V6ONLY, &one, sizeof one);   /* Windows' default */
    return sk_new(fd, f, type, protocol);
}
static SOCKET WINAPI ws_socket(int af, int type, int protocol) { return make_socket(af, type, protocol); }

/* WSAPROTOCOL_INFO: the address family, socket type and protocol sit at the same place in the A and W forms */
static SOCKET wsa_socket(int af, int type, int protocol, const uint8_t *info, unsigned g, DWORD flags) {
    if (info) {
        if (af == -1) af = *(const int *)(info + 76);
        if (type == -1) type = *(const int *)(info + 88);
        if (protocol == -1) protocol = *(const int *)(info + 92);
    }
    if (g) { ws2_fail(WSAEINVAL); return INVALID_SOCKET; }   /* socket groups are reserved on Windows too */
    return make_socket(af, type, protocol);
}
static SOCKET WINAPI WSASocketW(int af, int type, int protocol, void *info, unsigned g, DWORD flags) { return wsa_socket(af, type, protocol, info, g, flags); }
static SOCKET WINAPI WSASocketA(int af, int type, int protocol, void *info, unsigned g, DWORD flags) { return wsa_socket(af, type, protocol, info, g, flags); }

/* ---------- WSAEventSelect and overlapped operations: the monitor ---------- */

enum { OP_RECV, OP_SEND, OP_ACCEPT, OP_CONNECT };
struct op {
    struct op *next;
    int kind, stage, flags;
    SOCKET h; struct ovl *ov; io_routine cr; HANDLE thread;
    struct msghdr msg; struct iovec *iov; size_t done;
    struct sockaddr_storage addr;                 /* recvfrom's source or sendto's destination */
    void *from; int *fromlen;
    struct sk *acc; char *buf; DWORD rlen, llen, plen;   /* AcceptEx */
    char *ctl;
};

static int ep = -1;
static pthread_once_t mon_once = PTHREAD_ONCE_INIT;
static SOCKET sk_handle(struct sk *k) { return (SOCKET)((size_t)(k - socks) + 1) * 4; }
static int bit_index(uint32_t b) { return __builtin_ctz(b); }

static void record(struct sk *k, uint32_t bit, int err) {   /* lock held */
    k->pending |= bit; k->armed &= ~bit; k->errors[bit_index(bit)] = err;
    if (k->event) k_SetEvent(k->event);
}

static uint32_t wanted(struct sk *k) {   /* lock held */
    uint32_t e = 0, m = k->event ? k->mask & k->armed : 0;
    if (k->event && k->mask && !k->dead && !k->close_deferred) {
        if (k->state == ST_LISTENING) { if (m & FD_ACCEPT) e |= EPOLLIN; }
        else if (k->state == ST_CONNECTING) e |= EPOLLOUT;
        else if (k->type != SOCK_STREAM || k->state == ST_CONNECTED) {
            if (m & FD_READ) e |= EPOLLIN;
            if (m & FD_OOB) e |= EPOLLPRI;
            if (m & FD_WRITE) e |= EPOLLOUT;
            if (k->type == SOCK_STREAM && (m & FD_CLOSE)) e |= EPOLLRDHUP;
        }
    }
    for (struct op *o = k->ops; o; o = o->next) e |= o->kind == OP_RECV || o->kind == OP_ACCEPT ? EPOLLIN : EPOLLOUT;
    return e;
}

static void watch(struct sk *k) {   /* lock held */
    uint32_t e = wanted(k);
    if (e == k->watching || ep < 0) return;
    struct epoll_event ev = { .events = e, .data.u64 = MNW_IO_TAG(IO_TAG_SOCKET, k - socks) };
    if (!e) epoll_ctl(ep, EPOLL_CTL_DEL, k->fd, NULL);
    else if (epoll_ctl(ep, k->watching ? EPOLL_CTL_MOD : EPOLL_CTL_ADD, k->fd, &ev) && errno == ENOENT) epoll_ctl(ep, EPOLL_CTL_ADD, k->fd, &ev);
    k->watching = e;
}

static void rearm(struct sk *k, uint32_t bits) {
    if (!k->event && !k->ops) return;
    lock();
    if (bits & FD_READ) k->close_deferred = 0;
    k->armed |= bits;
    watch(k);
    unlock();
}

/* Finishes an overlapped operation through kernel32's delivery: OVERLAPPED, then the completion routine, or the
   event and the completion port. */
static void complete(struct op *o, int err, DWORD bytes, DWORD flags, int immediate) {
    if (o->from && !err && o->kind == OP_RECV && o->msg.msg_namelen) ws2_sa_out((struct sockaddr *)&o->addr, o->msg.msg_namelen, o->from, o->fromlen);
    mnw_io_complete((HANDLE)o->h, o->ov, status_of(err), bytes, (DWORD)err, flags, o->cr, o->thread, immediate);
    pthread_mutex_lock(&lk); pthread_cond_broadcast(&done_cv); pthread_mutex_unlock(&lk);
    free(o->iov); free(o->ctl); free(o);
}

static size_t iov_total(const struct iovec *v, int n) { size_t t = 0; for (int i = 0; i < n; i++) t += v[i].iov_len; return t; }
static void iov_advance(struct msghdr *m, size_t n) {
    while (n && m->msg_iovlen) {
        if (n < m->msg_iov->iov_len) { m->msg_iov->iov_base = (char *)m->msg_iov->iov_base + n; m->msg_iov->iov_len -= n; return; }
        n -= m->msg_iov->iov_len; m->msg_iov++; m->msg_iovlen--;
    }
}

static void write_accept_addrs(struct op *o) {
    struct sockaddr_storage a; socklen_t l = sizeof a; char *p = o->buf + o->rlen;
    int room = (int)o->llen - 4;
    if (!getsockname(o->acc->fd, (struct sockaddr *)&a, &l) && !ws2_sa_out((struct sockaddr *)&a, l, p + 4, &room)) *(int *)p = room;
    p += o->llen; room = (int)o->plen - 4; l = sizeof a;
    if (!getpeername(o->acc->fd, (struct sockaddr *)&a, &l) && !ws2_sa_out((struct sockaddr *)&a, l, p + 4, &room)) *(int *)p = room;
}

/* One attempt at an operation. Returns -1 while it can't progress, otherwise it has finished with *err and *bytes. */
static int try_op(struct sk *k, struct op *o, int *err, DWORD *bytes, DWORD *flags) {
    *flags = 0;
    if (o->kind == OP_RECV) {
        o->msg.msg_namelen = o->from ? sizeof o->addr : 0;
        ssize_t n = recvmsg(k->fd, &o->msg, MSG_DONTWAIT | o->flags);
        if (n < 0 && (errno == EAGAIN || errno == EINTR)) return -1;
        if (n < 0 && errno == ECONNREFUSED && k->type == SOCK_DGRAM && k->udp_noreset) return -1;
        *err = n < 0 ? ws2_errno(errno) : (o->msg.msg_flags & MSG_TRUNC) ? WSAEMSGSIZE : 0;
        *bytes = n < 0 ? 0 : (DWORD)n;
        if (o->msg.msg_flags & MSG_TRUNC) *flags = 0x8000;   /* MSG_PARTIAL */
        if (n >= 0 && k->state == ST_CONNECTING) k->state = ST_CONNECTED;
        return 0;
    }
    if (o->kind == OP_CONNECT) {
        if (o->stage == 0) {
            struct pollfd p = { k->fd, POLLOUT, 0 };
            if (poll(&p, 1, 0) <= 0) return -1;
            int e = 0; socklen_t l = sizeof e;
            getsockopt(k->fd, SOL_SOCKET, SO_ERROR, &e, &l);
            if (e) { k->state = ST_NEW; *err = ws2_errno(e); *bytes = 0; return 0; }
            k->state = ST_CONNECTED; k->connected_at = mono_ms();
            if (!o->msg.msg_iovlen) { *err = 0; *bytes = 0; return 0; }
            o->stage = 1;
        }
    }
    if (o->kind == OP_SEND || o->kind == OP_CONNECT) {
        for (;;) {
            ssize_t n = sendmsg(k->fd, &o->msg, MSG_DONTWAIT | MSG_NOSIGNAL | o->flags);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0 && errno == EAGAIN) return -1;
            if (n < 0) { *err = k->shut_wr && errno == EPIPE ? WSAESHUTDOWN : ws2_errno(errno); *bytes = (DWORD)o->done; return 0; }
            o->done += (size_t)n; iov_advance(&o->msg, (size_t)n);
            o->msg.msg_control = NULL; o->msg.msg_controllen = 0;
            if (!o->msg.msg_iovlen || k->type != SOCK_STREAM) { *err = 0; *bytes = (DWORD)o->done; return 0; }
        }
    }
    /* OP_ACCEPT: stage 0 takes a connection into the prepared socket, stage 1 waits for its first data */
    if (o->stage == 0) {
        int nfd = accept4(k->fd, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK);
        if (nfd < 0 && (errno == EAGAIN || errno == EINTR || errno == ECONNABORTED)) return -1;
        if (nfd < 0) { *err = ws2_errno(errno); *bytes = 0; return 0; }
        if (dup3(nfd, o->acc->fd, O_CLOEXEC) < 0) { *err = ws2_errno(errno); close(nfd); *bytes = 0; return 0; }
        close(nfd);
        fcntl(o->acc->fd, F_SETFL, fcntl(o->acc->fd, F_GETFL) | O_NONBLOCK);
        o->acc->state = ST_CONNECTED; o->acc->connected_at = mono_ms();
        o->acc->family = k->family; o->acc->type = k->type; o->acc->protocol = k->protocol;
        o->stage = 1;
        if (!o->rlen) { write_accept_addrs(o); *err = 0; *bytes = 0; return 0; }
    }
    ssize_t n = recv(o->acc->fd, o->buf, o->rlen, MSG_DONTWAIT);
    if (n < 0 && (errno == EAGAIN || errno == EINTR)) return -1;
    write_accept_addrs(o);
    *err = n < 0 ? ws2_errno(errno) : 0; *bytes = n < 0 ? 0 : (DWORD)n;
    return 0;
}

static void progress_ops(struct sk *k, uint32_t ev) {   /* lock held */
    int in_blocked = !(ev & (EPOLLIN | EPOLLERR | EPOLLHUP | EPOLLRDHUP)), out_blocked = !(ev & (EPOLLOUT | EPOLLERR | EPOLLHUP));
    for (struct op **p = &k->ops; *p;) {
        struct op *o = *p;
        int in = o->kind == OP_RECV || o->kind == OP_ACCEPT;
        if (in ? in_blocked : out_blocked) { p = &o->next; continue; }
        int err; DWORD bytes, flags;
        int stage = o->stage;
        if (try_op(k, o, &err, &bytes, &flags) < 0) {
            if (o->kind == OP_ACCEPT && stage == 0 && o->stage == 1) {   /* accepted; now wait on the new socket for data */
                *p = o->next; o->next = NULL;
                struct op **q = &o->acc->ops; while (*q) q = &(*q)->next; *q = o;
                watch(o->acc);
                continue;
            }
            if (in) in_blocked = 1; else out_blocked = 1;
            p = &o->next; continue;
        }
        *p = o->next;
        unlock(); complete(o, err, bytes, flags, 0); lock();
        p = &k->ops;   /* the list may have changed while unlocked */
    }
}

static void on_ready(struct sk *k, uint32_t ev) {   /* lock held */
    if (k->ops) progress_ops(k, ev);
    if (k->event && k->mask && !k->dead) {
        uint32_t m = k->mask & k->armed;
        if (k->state == ST_CONNECTING && (ev & (EPOLLOUT | EPOLLERR | EPOLLHUP))) {
            int e = 0; socklen_t l = sizeof e;
            getsockopt(k->fd, SOL_SOCKET, SO_ERROR, &e, &l);
            if (e) { k->so_error = ws2_errno(e); k->state = ST_NEW; k->dead = 1; if (k->mask & FD_CONNECT) record(k, FD_CONNECT, k->so_error); }
            else { k->state = ST_CONNECTED; k->connected_at = mono_ms(); if (k->mask & FD_CONNECT) record(k, FD_CONNECT, 0); }
        }
        else if (k->state == ST_LISTENING) { if ((ev & EPOLLIN) && (m & FD_ACCEPT)) record(k, FD_ACCEPT, 0); }
        else if (k->type != SOCK_STREAM) {
            if (ev & EPOLLERR) {
                int e = 0; socklen_t l = sizeof e;
                getsockopt(k->fd, SOL_SOCKET, SO_ERROR, &e, &l);
                if (e && !k->udp_noreset) k->so_error = ws2_errno(e);
                if (e && !k->udp_noreset && (m & FD_READ)) record(k, FD_READ, 0);
            }
            if ((ev & EPOLLIN) && (m & FD_READ)) record(k, FD_READ, 0);
            if ((ev & EPOLLOUT) && (m & FD_WRITE)) record(k, FD_WRITE, 0);
        }
        else if (k->state == ST_CONNECTED) {
            if (ev & (EPOLLIN | EPOLLRDHUP | EPOLLHUP | EPOLLERR)) {
                char c; ssize_t n = recv(k->fd, &c, 1, MSG_PEEK | MSG_DONTWAIT);
                if (n > 0) {
                    if (m & FD_READ) record(k, FD_READ, 0);
                    else if (ev & (EPOLLRDHUP | EPOLLHUP | EPOLLERR)) k->close_deferred = 1;
                }
                else if (n == 0 || errno != EAGAIN) {
                    int e = n == 0 ? 0 : ws2_errno(errno);
                    if (k->mask & FD_CLOSE) record(k, FD_CLOSE, e);
                    else if (m & FD_READ) record(k, FD_READ, 0);
                    k->dead = 1;
                }
            }
            m = k->mask & k->armed;
            if (!k->dead && (ev & EPOLLOUT) && (m & FD_WRITE)) record(k, FD_WRITE, 0);
            if (!k->dead && (ev & EPOLLPRI) && (m & FD_OOB)) record(k, FD_OOB, 0);
        }
    }
    watch(k);
}

static void sock_ready(uint32_t index, uint32_t events) {
    if (index >= NSK) return;
    lock();
    struct sk *k = &socks[index];
    if (k->fd >= 0 && k->watching) on_ready(k, events);
    unlock();
}
static void mon_start(void) {
    k32();
    mnw_io_handler(IO_TAG_SOCKET, sock_ready);
    ep = mnw_io_epoll();
}
static void need_monitor(void) { pthread_once(&mon_once, mon_start); }

/* CancelIo(Ex) and closing the handle: the operation with that OVERLAPPED, wherever it waits, ends with 995 */
static void cancel_op(void *unused, struct ovl *ov) {
    lock();
    for (size_t i = 0; i < NSK; i++) for (struct op **p = &socks[i].ops; *p; p = &(*p)->next) if ((*p)->ov == ov) {
        struct op *o = *p; *p = o->next;
        watch(&socks[i]);
        unlock(); complete(o, 995, 0, 0, 0);
        return;
    }
    unlock();
}

/* Starts an overlapped operation: done at once if it can be, otherwise queued for the monitor. Returns 0 or SOCKET_ERROR. */
static int start_op(struct sk *k, struct op *o, struct ovl *ov, io_routine cr, DWORD *bytes_out, DWORD *flags_out) {
    need_monitor();
    o->h = sk_handle(k); o->ov = ov; o->cr = cr;
    if (cr) k_DuplicateHandle((HANDLE)(intptr_t)-1, (HANDLE)(intptr_t)-2, (HANDLE)(intptr_t)-1, &o->thread, 0, 0, 2);
    else if (ov->hEvent) k_ResetEvent((HANDLE)((uintptr_t)ov->hEvent & ~(uintptr_t)1));
    ov->Internal = STATUS_PENDING; ov->InternalHigh = 0;
    int in = o->kind == OP_RECV || o->kind == OP_ACCEPT, busy = 0;
    lock();
    for (struct op *p = k->ops; p; p = p->next) if ((p->kind == OP_RECV || p->kind == OP_ACCEPT) == in) busy = 1;
    int err = 0; DWORD bytes = 0, flags = 0;
    if (!busy) {
        int stage = o->stage;
        if (try_op(k, o, &err, &bytes, &flags) == 0) {
            unlock();
            if (bytes_out) *bytes_out = bytes;
            if (flags_out) *flags_out = flags;
            complete(o, err, bytes, flags, 1);
            return err ? ws2_fail(err) : 0;
        }
        if (o->kind == OP_ACCEPT && stage == 0 && o->stage == 1) k = o->acc;
    }
    struct op **q = &k->ops; while (*q) q = &(*q)->next; *q = o;
    watch(k);
    unlock();
    mnw_io_pending((HANDLE)o->h, ov, cancel_op, NULL);
    return ws2_fail(WSA_IO_PENDING);
}

static void cancel_ops(struct sk *k) {   /* lock held */
    while (k->ops) {
        struct op *o = k->ops; k->ops = o->next;
        unlock(); complete(o, 995, 0, 0, 0); lock();
    }
}

static BOOL WINAPI WSAGetOverlappedResult(SOCKET s, struct ovl *ov, DWORD *bytes, BOOL wait, DWORD *flags) {
    if (!sk_get(s)) return 0;
    if (__atomic_load_n(&ov->Internal, __ATOMIC_ACQUIRE) == STATUS_PENDING) {
        if (!wait) { ws2_fail(WSA_IO_INCOMPLETE); return 0; }
        lock();
        while (__atomic_load_n(&ov->Internal, __ATOMIC_ACQUIRE) == STATUS_PENDING) pthread_cond_wait(&done_cv, &lk);
        unlock();
    }
    if (bytes) *bytes = (DWORD)ov->InternalHigh;
    uint32_t st = (uint32_t)ov->Internal;
    if (flags) *flags = st == 0x80000005 ? 0x8000 : 0;
    if (st) { ws2_fail(err_of(st)); return 0; }
    return 1;
}

static int WINAPI WSAEventSelect(SOCKET s, HANDLE event, long mask) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    need_monitor();
    lock();
    if (mask && !event) { unlock(); return ws2_fail(WSAEINVAL); }
    k->event = mask ? event : NULL; k->mask = (uint32_t)mask & FD_ALL; k->pending = 0;
    k->armed = FD_ALL & ~FD_CONNECT; if (k->state == ST_CONNECTING) k->armed |= FD_CONNECT;
    k->close_deferred = 0; k->dead = 0; memset(k->errors, 0, sizeof k->errors);
    if (mask) k->nonblock = 1;
    watch(k);
    unlock();
    return 0;
}

static int WINAPI WSAEnumNetworkEvents(SOCKET s, HANDLE event, int32_t *out) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    if (!out) return ws2_fail(WSAEFAULT);
    k32();
    lock();
    out[0] = (int32_t)k->pending;
    memcpy(out + 1, k->errors, sizeof k->errors);
    k->pending = 0; memset(k->errors, 0, sizeof k->errors);
    if (event) k_ResetEvent(event);
    unlock();
    return 0;
}

static HANDLE WINAPI WSACreateEvent(void) { k32(); return k_CreateEventW(NULL, 1, 0, NULL); }
static BOOL WINAPI WSACloseEvent(HANDLE h) { k32(); return k_CloseHandle(h); }
static BOOL WINAPI WSASetEvent(HANDLE h) { k32(); return k_SetEvent(h); }
static BOOL WINAPI WSAResetEvent(HANDLE h) { k32(); return k_ResetEvent(h); }
static DWORD WINAPI WSAWaitForMultipleEvents(DWORD n, const HANDLE *h, BOOL all, DWORD ms, BOOL alertable) {
    k32(); return k_WaitForMultipleObjectsEx(n, h, all, ms, alertable);
}

/* ---------- connections ---------- */

static int WINAPI ws_closesocket(SOCKET s) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    lock();
    cancel_ops(k);
    if (k->watching && ep >= 0) epoll_ctl(ep, EPOLL_CTL_DEL, k->fd, NULL);
    int fd = k->fd, waiters = __atomic_load_n(&k->waiters, __ATOMIC_ACQUIRE);
    k->fd = -1; k->event = NULL; k->watching = 0;
    unlock();
    if (waiters) shutdown(fd, SHUT_RDWR);   /* wakes threads blocked on it, which then report WSAEINTR */
    mnw_handle_close((HANDLE)s);
    return 0;
}

static int is_unbound(int fd) {
    struct sockaddr_storage a; socklen_t l = sizeof a;
    if (getsockname(fd, (struct sockaddr *)&a, &l)) return 1;
    if (a.ss_family == AF_INET) return !((struct sockaddr_in *)&a)->sin_port;
    if (a.ss_family == AF_INET6) return !((struct sockaddr_in6 *)&a)->sin6_port;
    return 0;
}

static int WINAPI ws_bind(SOCKET s, const void *name, int len) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    struct sockaddr_storage a; socklen_t l; int e = ws2_sa_in(name, len, &a, &l);
    if (e) return ws2_fail(e);
    if (a.ss_family != k->family) return ws2_fail(WSAEAFNOSUPPORT);
    if (bind(k->fd, (struct sockaddr *)&a, l)) return ws2_fail(ws2_errno(errno));
    return 0;
}

static int WINAPI ws_listen(SOCKET s, int backlog) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    if (k->type != SOCK_STREAM && k->type != SOCK_SEQPACKET) return ws2_fail(WSAEOPNOTSUPP);
    if (k->state == ST_CONNECTED || k->state == ST_CONNECTING) return ws2_fail(WSAEISCONN);
    if (k->family != AF_UNIX && is_unbound(k->fd)) return ws2_fail(WSAEINVAL);
    if (backlog < 0) backlog = backlog == -0x7FFFFFFF - 1 ? 0x7FFFFFFF : -backlog;   /* SOMAXCONN_HINT */
    if (listen(k->fd, backlog > 4096 ? 4096 : backlog)) return ws2_fail(ws2_errno(errno));
    lock(); k->state = ST_LISTENING; k->armed |= FD_ACCEPT; watch(k); unlock();
    return 0;
}

static SOCKET do_accept(struct sk *k, void *addr, int *addrlen) {
    if (k->state != ST_LISTENING) { ws2_fail(WSAEINVAL); return INVALID_SOCKET; }
    if (addr && !addrlen) { ws2_fail(WSAEFAULT); return INVALID_SOCKET; }
    struct sockaddr_storage a; socklen_t l; int fd = k->fd, nfd;
    for (;;) {
        l = sizeof a;
        nfd = accept4(fd, (struct sockaddr *)&a, &l, SOCK_CLOEXEC | SOCK_NONBLOCK);
        if (nfd >= 0) break;
        if (errno == EINTR || errno == ECONNABORTED) continue;
        if (errno != EAGAIN || k->nonblock) { int e = ws2_errno(errno); rearm(k, FD_ACCEPT); ws2_fail(e); return INVALID_SOCKET; }
        int e = sk_block(k, fd, POLLIN, 0);
        if (e) { ws2_fail(e); return INVALID_SOCKET; }
    }
    rearm(k, FD_ACCEPT);
    if (addr) {
        int e = ws2_sa_out((struct sockaddr *)&a, l, addr, addrlen);
        if (e) { close(nfd); ws2_fail(e); return INVALID_SOCKET; }
    }
    SOCKET s = sk_new(nfd, k->family, k->type, k->protocol);
    if (s == INVALID_SOCKET) return s;
    struct sk *n = &socks[sk_index(s)];
    lock();
    n->state = ST_CONNECTED; n->connected_at = mono_ms();
    n->nonblock = k->nonblock; n->rcvtimeo = k->rcvtimeo; n->sndtimeo = k->sndtimeo;
    if (k->event && k->mask) { n->event = k->event; n->mask = k->mask; n->armed = FD_ALL & ~FD_CONNECT; watch(n); }   /* Windows hands the listening socket's WSAEventSelect on */
    unlock();
    return s;
}
static SOCKET WINAPI ws_accept(SOCKET s, void *addr, int *addrlen) {
    struct sk *k = sk_get(s);
    return k ? do_accept(k, addr, addrlen) : INVALID_SOCKET;
}

/* WSAAccept: the connection is already taken by the time the condition function runs, as on Windows without
   SO_CONDITIONAL_ACCEPT, so CF_REJECT closes it. */
typedef int (WINAPI *condition_fn)(struct wsabuf *, struct wsabuf *, void *, void *, struct wsabuf *, struct wsabuf *, unsigned *, uintptr_t);
static SOCKET WINAPI WSAAccept(SOCKET s, void *addr, int *addrlen, condition_fn cond, uintptr_t data) {
    struct sk *k = sk_get(s);
    if (!k) return INVALID_SOCKET;
    SOCKET n = do_accept(k, addr, addrlen);
    if (n == INVALID_SOCKET || !cond) return n;
    struct sockaddr_storage peer, self; socklen_t pl = sizeof peer, sl = sizeof self;
    char pw[128], sw[128]; int pwl = sizeof pw, swl = sizeof sw;
    int fd = socks[sk_index(n)].fd;
    getpeername(fd, (struct sockaddr *)&peer, &pl); getsockname(fd, (struct sockaddr *)&self, &sl);
    ws2_sa_out((struct sockaddr *)&peer, pl, pw, &pwl); ws2_sa_out((struct sockaddr *)&self, sl, sw, &swl);
    struct wsabuf caller = { (uint32_t)pwl, pw }, callee = { (uint32_t)swl, sw };
    unsigned g = 0;
    int r = cond(&caller, NULL, NULL, NULL, &callee, NULL, &g, data);
    if (r == 0) return n;
    ws_closesocket(n);
    ws2_fail(r == 1 ? WSAECONNREFUSED : WSATRY_AGAIN);
    return INVALID_SOCKET;
}

static int do_connect(struct sk *k, const void *name, int len) {
    struct sockaddr_storage a; socklen_t l; int e = ws2_sa_in(name, len, &a, &l);
    if (e) return ws2_fail(e);
    if (k->state == ST_LISTENING) return ws2_fail(WSAEINVAL);
    if (a.ss_family == AF_INET && k->family == AF_INET && !((struct sockaddr_in *)&a)->sin_addr.s_addr && k->type == SOCK_STREAM)
        return ws2_fail(WSAEADDRNOTAVAIL);
    int fd = k->fd;
    if (!connect(fd, (struct sockaddr *)&a, l)) {
        lock(); k->state = ST_CONNECTED; k->connected_at = mono_ms(); watch(k); unlock();
        return 0;
    }
    if (errno != EINPROGRESS) return ws2_fail(ws2_errno(errno));
    lock(); k->state = ST_CONNECTING; k->armed |= FD_CONNECT | FD_WRITE; k->dead = 0; watch(k); unlock();
    if (k->nonblock) return ws2_fail(WSAEWOULDBLOCK);
    if ((e = sk_block(k, fd, POLLOUT, 0))) return ws2_fail(e);
    int err = 0; socklen_t el = sizeof err;
    getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &el);
    lock();
    if (err) k->state = ST_NEW; else { k->state = ST_CONNECTED; k->connected_at = mono_ms(); }
    watch(k);
    unlock();
    return err ? ws2_fail(ws2_errno(err)) : 0;
}
static int WINAPI ws_connect(SOCKET s, const void *name, int len) { struct sk *k = sk_get(s); return k ? do_connect(k, name, len) : SOCKET_ERROR; }
static int WINAPI WSAConnect(SOCKET s, const void *name, int len, struct wsabuf *caller, struct wsabuf *callee, void *sqos, void *gqos) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    if ((caller && caller->len) || gqos) return ws2_fail(WSAEOPNOTSUPP);   /* connect data needs a protocol that carries it; TCP/IP has none */
    if (callee) callee->len = 0;
    return do_connect(k, name, len);
}

static int WINAPI ws_shutdown(SOCKET s, int how) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    if (how < 0 || how > 2) return ws2_fail(WSAEINVAL);
    if (shutdown(k->fd, how)) return ws2_fail(ws2_errno(errno));
    if (how != 1) k->shut_rd = 1;
    if (how != 0) k->shut_wr = 1;
    return 0;
}

static int WINAPI ws_getsockname(SOCKET s, void *name, int *len) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    if (!name || !len) return ws2_fail(WSAEFAULT);
    struct sockaddr_storage a; socklen_t l = sizeof a;
    if (getsockname(k->fd, (struct sockaddr *)&a, &l)) return ws2_fail(ws2_errno(errno));
    if (k->family != AF_UNIX && is_unbound(k->fd)) return ws2_fail(WSAEINVAL);
    int e = ws2_sa_out((struct sockaddr *)&a, l, name, len);
    return e ? ws2_fail(e) : 0;
}
static int WINAPI ws_getpeername(SOCKET s, void *name, int *len) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    if (!name || !len) return ws2_fail(WSAEFAULT);
    struct sockaddr_storage a; socklen_t l = sizeof a;
    if (getpeername(k->fd, (struct sockaddr *)&a, &l)) return ws2_fail(ws2_errno(errno));
    int e = ws2_sa_out((struct sockaddr *)&a, l, name, len);
    return e ? ws2_fail(e) : 0;
}

/* ---------- sending and receiving ---------- */

/* Windows MSG_ flags: OOB 1, PEEK 2, DONTROUTE 4, WAITALL 8; -1 for flags Mercury can't honour */
static int msg_flags(int f) {
    if (f & ~0xF) return -1;
    return (f & 1 ? MSG_OOB : 0) | (f & 2 ? MSG_PEEK : 0) | (f & 4 ? MSG_DONTROUTE : 0) | (f & 8 ? MSG_WAITALL : 0);
}

/* recvmsg with Windows' blocking rules; returns bytes or -1 with *err */
static ssize_t do_recv(struct sk *k, struct msghdr *m, int fl, int *err) {
    if (k->shut_rd) { *err = WSAESHUTDOWN; return -1; }
    if (k->so_error && k->type == SOCK_DGRAM) { *err = k->so_error; k->so_error = 0; return -1; }
    int fd = k->fd, waitall = (fl & MSG_WAITALL) && k->type == SOCK_STREAM && !k->nonblock;
    size_t want = iov_total(m->msg_iov, (int)m->msg_iovlen), got = 0;
    struct iovec *iov0 = m->msg_iov; size_t n0 = m->msg_iovlen;
    struct iovec *copy = NULL; ssize_t r = -1;
    if (waitall) { copy = malloc(sizeof *copy * (n0 ? n0 : 1)); memcpy(copy, iov0, n0 * sizeof *copy); m->msg_iov = copy; }
    socklen_t namelen = m->msg_namelen;
    for (;;) {
        m->msg_namelen = namelen;
        ssize_t n = recvmsg(fd, m, (fl & ~MSG_WAITALL) | MSG_DONTWAIT);
        if (n > 0 && waitall) {
            got += (size_t)n; iov_advance(m, (size_t)n);
            if (got < want) continue;
            n = (ssize_t)got;
        }
        if (n == 0 && waitall) n = (ssize_t)got;
        if (n >= 0) {
            if (k->state == ST_CONNECTING) k->state = ST_CONNECTED;
            rearm(k, FD_READ | (fl & MSG_OOB ? FD_OOB : 0));
            if ((m->msg_flags & MSG_TRUNC) && k->type != SOCK_STREAM) *err = WSAEMSGSIZE;
            else r = n;
            break;
        }
        if (errno == EINTR) continue;
        if (errno == ECONNREFUSED && k->type == SOCK_DGRAM && k->udp_noreset) continue;
        if (errno != EAGAIN) { *err = ws2_errno(errno); break; }
        if (k->nonblock) { rearm(k, FD_READ); *err = WSAEWOULDBLOCK; break; }
        if ((*err = sk_block(k, fd, fl & MSG_OOB ? POLLPRI : POLLIN, k->rcvtimeo))) break;
    }
    m->msg_iov = iov0; m->msg_iovlen = n0; free(copy);
    return r;
}

/* sendmsg with Windows' rules: a blocking stream send returns once everything is queued */
static ssize_t do_send(struct sk *k, struct msghdr *m, int fl, int *err) {
    if (k->shut_wr) { *err = WSAESHUTDOWN; return -1; }
    int fd = k->fd; size_t want = iov_total(m->msg_iov, (int)m->msg_iovlen), sent = 0;
    struct iovec *copy = malloc(sizeof *copy * (m->msg_iovlen ? m->msg_iovlen : 1)); ssize_t r;
    memcpy(copy, m->msg_iov, m->msg_iovlen * sizeof *copy); m->msg_iov = copy;
    for (;;) {
        ssize_t n = sendmsg(fd, m, fl | MSG_DONTWAIT | MSG_NOSIGNAL);
        if (n >= 0) {
            sent += (size_t)n;
            if (k->state == ST_CONNECTING) k->state = ST_CONNECTED;
            if (k->type != SOCK_STREAM || k->nonblock || sent >= want) { r = (ssize_t)sent; break; }
            iov_advance(m, (size_t)n); m->msg_control = NULL; m->msg_controllen = 0;
            continue;
        }
        if (errno == EINTR) continue;
        if (errno != EAGAIN) { *err = errno == EPIPE && k->shut_wr ? WSAESHUTDOWN : ws2_errno(errno); r = -1; break; }
        if (k->nonblock) {
            if (sent) { r = (ssize_t)sent; break; }
            rearm(k, FD_WRITE); *err = WSAEWOULDBLOCK; r = -1; break;
        }
        if ((*err = sk_block(k, fd, POLLOUT, k->sndtimeo))) { r = sent ? (ssize_t)sent : -1; break; }
    }
    free(copy);
    return r;
}

static int WINAPI ws_recv(SOCKET s, char *buf, int len, int flags) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    int fl = msg_flags(flags); if (fl < 0) return ws2_fail(WSAEOPNOTSUPP);
    if (len < 0) return ws2_fail(WSAEFAULT);
    struct iovec v = { buf, (size_t)len }; struct msghdr m = { .msg_iov = &v, .msg_iovlen = 1 };
    int err; ssize_t n = do_recv(k, &m, fl, &err);
    return n < 0 ? ws2_fail(err) : (int)n;
}

static int WINAPI ws_recvfrom(SOCKET s, char *buf, int len, int flags, void *from, int *fromlen) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    int fl = msg_flags(flags); if (fl < 0) return ws2_fail(WSAEOPNOTSUPP);
    if (len < 0 || (from && !fromlen)) return ws2_fail(WSAEFAULT);
    struct sockaddr_storage a; struct iovec v = { buf, (size_t)len };
    struct msghdr m = { .msg_name = from ? &a : NULL, .msg_namelen = from ? sizeof a : 0, .msg_iov = &v, .msg_iovlen = 1 };
    int err; ssize_t n = do_recv(k, &m, fl, &err);
    if (n < 0 && err != WSAEMSGSIZE) return ws2_fail(err);
    if (from && m.msg_namelen) { int e = ws2_sa_out((struct sockaddr *)&a, m.msg_namelen, from, fromlen); if (e) return ws2_fail(e); }
    return n < 0 ? ws2_fail(err) : (int)n;
}

static int WINAPI ws_send(SOCKET s, const char *buf, int len, int flags) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    int fl = msg_flags(flags); if (fl < 0 || (fl & (MSG_PEEK | MSG_WAITALL))) return ws2_fail(WSAEOPNOTSUPP);
    if (len < 0) return ws2_fail(WSAEFAULT);
    struct iovec v = { (void *)buf, (size_t)len }; struct msghdr m = { .msg_iov = &v, .msg_iovlen = 1 };
    int err; ssize_t n = do_send(k, &m, fl, &err);
    return n < 0 ? ws2_fail(err) : (int)n;
}

static int WINAPI ws_sendto(SOCKET s, const char *buf, int len, int flags, const void *to, int tolen) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    int fl = msg_flags(flags); if (fl < 0 || (fl & (MSG_PEEK | MSG_WAITALL))) return ws2_fail(WSAEOPNOTSUPP);
    if (len < 0) return ws2_fail(WSAEFAULT);
    struct sockaddr_storage a; socklen_t l = 0;
    if (to && k->type != SOCK_STREAM) { int e = ws2_sa_in(to, tolen, &a, &l); if (e) return ws2_fail(e); }
    struct iovec v = { (void *)buf, (size_t)len }; struct msghdr m = { .msg_name = l ? &a : NULL, .msg_namelen = l, .msg_iov = &v, .msg_iovlen = 1 };
    int err; ssize_t n = do_send(k, &m, fl, &err);
    return n < 0 ? ws2_fail(err) : (int)n;
}

static struct iovec *iov_from(const struct wsabuf *b, DWORD n) {
    struct iovec *v = malloc(sizeof *v * (n ? n : 1));
    for (DWORD i = 0; i < n; i++) v[i] = (struct iovec){ b[i].buf, b[i].len };
    return v;
}

static int wsa_recv(SOCKET s, struct wsabuf *bufs, DWORD n, DWORD *got, DWORD *flags, void *from, int *fromlen, struct ovl *ov, io_routine cr) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    if (!flags) return ws2_fail(WSAEFAULT);
    int fl = msg_flags((int)*flags); if (fl < 0) return ws2_fail(WSAEOPNOTSUPP);
    if (from && !fromlen) return ws2_fail(WSAEFAULT);
    if (ov) {
        struct op *o = calloc(1, sizeof *o);
        o->kind = OP_RECV; o->flags = fl; o->iov = iov_from(bufs, n);
        o->msg = (struct msghdr){ .msg_name = from ? &o->addr : NULL, .msg_iov = o->iov, .msg_iovlen = n };
        o->from = from; o->fromlen = fromlen;
        DWORD fo = 0; int r = start_op(k, o, ov, cr, got, &fo);
        if (!r || mnw_get_last_error() != WSA_IO_PENDING) *flags = fo;
        return r;
    }
    struct iovec *v = iov_from(bufs, n); struct sockaddr_storage a;
    struct msghdr m = { .msg_name = from ? &a : NULL, .msg_namelen = from ? sizeof a : 0, .msg_iov = v, .msg_iovlen = n };
    int err; ssize_t r = do_recv(k, &m, fl, &err);
    free(v);
    if (r < 0 && err != WSAEMSGSIZE) return ws2_fail(err);
    if (from && m.msg_namelen) { int e = ws2_sa_out((struct sockaddr *)&a, m.msg_namelen, from, fromlen); if (e) return ws2_fail(e); }
    *flags = r < 0 ? 0x8000 : 0;
    if (got) *got = r < 0 ? (DWORD)iov_total(m.msg_iov, (int)n) : (DWORD)r;
    return r < 0 ? ws2_fail(err) : 0;
}
static int WINAPI WSARecv(SOCKET s, struct wsabuf *b, DWORD n, DWORD *got, DWORD *flags, struct ovl *ov, io_routine cr) {
    return wsa_recv(s, b, n, got, flags, NULL, NULL, ov, cr);
}
static int WINAPI WSARecvFrom(SOCKET s, struct wsabuf *b, DWORD n, DWORD *got, DWORD *flags, void *from, int *fromlen, struct ovl *ov, io_routine cr) {
    return wsa_recv(s, b, n, got, flags, from, fromlen, ov, cr);
}

/* Windows control messages have Mercury's cmsghdr layout; only the level and type numbers and the
   IPv4 packet-info structure differ. */
static int cmsg_in(const struct wsabuf *c, char **out, size_t *outlen) {
    *out = NULL; *outlen = 0;
    if (!c || !c->len || !c->buf) return 0;
    char *buf = calloc(1, c->len * 2 + 64); size_t o = 0;
    for (size_t p = 0; p + sizeof(struct cmsghdr) <= c->len;) {
        struct cmsghdr *h = (struct cmsghdr *)(c->buf + p);
        if (h->cmsg_len < sizeof *h || p + h->cmsg_len > c->len) break;
        size_t dlen = h->cmsg_len - sizeof *h; const uint8_t *d = (const uint8_t *)(h + 1);
        struct cmsghdr *u = (struct cmsghdr *)(buf + o);
        if (h->cmsg_level == IPPROTO_IP && h->cmsg_type == 19 && dlen >= 8) {   /* IP_PKTINFO: { addr, ifindex } */
            struct in_pktinfo pi = { 0 }; memcpy(&pi.ipi_spec_dst, d, 4); memcpy(&pi.ipi_ifindex, d + 4, 4);
            u->cmsg_level = IPPROTO_IP; u->cmsg_type = IP_PKTINFO; u->cmsg_len = CMSG_LEN(sizeof pi); memcpy(CMSG_DATA(u), &pi, sizeof pi);
        }
        else if (h->cmsg_level == IPPROTO_IPV6 && h->cmsg_type == 19 && dlen >= 20) {
            u->cmsg_level = IPPROTO_IPV6; u->cmsg_type = IPV6_PKTINFO; u->cmsg_len = CMSG_LEN(20); memcpy(CMSG_DATA(u), d, 20);
        }
        else if (h->cmsg_level == IPPROTO_IP && h->cmsg_type == 3 && dlen >= 4) {   /* IP_TOS */
            u->cmsg_level = IPPROTO_IP; u->cmsg_type = IP_TOS; u->cmsg_len = CMSG_LEN(1); *CMSG_DATA(u) = d[0];
        }
        else { free(buf); return WSAEINVAL; }
        o += CMSG_SPACE(u->cmsg_len - CMSG_LEN(0));
        p += (h->cmsg_len + 7) & ~(size_t)7;
    }
    *out = buf; *outlen = o;
    return 0;
}

static int wsa_send(SOCKET s, struct wsabuf *bufs, DWORD n, DWORD *sent, DWORD flags, const void *to, int tolen, const struct wsabuf *control, struct ovl *ov, io_routine cr) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    int fl = msg_flags((int)flags); if (fl < 0 || (fl & (MSG_PEEK | MSG_WAITALL))) return ws2_fail(WSAEOPNOTSUPP);
    struct sockaddr_storage a; socklen_t l = 0;
    if (to && k->type != SOCK_STREAM) { int e = ws2_sa_in(to, tolen, &a, &l); if (e) return ws2_fail(e); }
    char *ctl; size_t ctllen; int e = cmsg_in(control, &ctl, &ctllen);
    if (e) return ws2_fail(e);
    if (ov) {
        struct op *o = calloc(1, sizeof *o);
        o->kind = OP_SEND; o->flags = fl; o->iov = iov_from(bufs, n);
        if (l) memcpy(&o->addr, &a, l);
        o->msg = (struct msghdr){ .msg_name = l ? &o->addr : NULL, .msg_namelen = l, .msg_iov = o->iov, .msg_iovlen = n,
                                  .msg_control = ctl, .msg_controllen = ctllen };
        o->ctl = ctl;
        return start_op(k, o, ov, cr, sent, NULL);
    }
    struct iovec *v = iov_from(bufs, n);
    struct msghdr m = { .msg_name = l ? &a : NULL, .msg_namelen = l, .msg_iov = v, .msg_iovlen = n, .msg_control = ctl, .msg_controllen = ctllen };
    int err; ssize_t r = do_send(k, &m, fl, &err);
    free(v); free(ctl);
    if (r < 0) return ws2_fail(err);
    if (sent) *sent = (DWORD)r;
    return 0;
}
static int WINAPI WSASend(SOCKET s, struct wsabuf *b, DWORD n, DWORD *sent, DWORD flags, struct ovl *ov, io_routine cr) {
    return wsa_send(s, b, n, sent, flags, NULL, 0, NULL, ov, cr);
}
static int WINAPI WSASendTo(SOCKET s, struct wsabuf *b, DWORD n, DWORD *sent, DWORD flags, const void *to, int tolen, struct ovl *ov, io_routine cr) {
    return wsa_send(s, b, n, sent, flags, to, tolen, NULL, ov, cr);
}
struct wsamsg { void *name; int namelen; struct wsabuf *bufs; uint32_t count; struct wsabuf control; uint32_t flags; };
static int WINAPI WSASendMsg(SOCKET s, struct wsamsg *m, DWORD flags, DWORD *sent, struct ovl *ov, io_routine cr) {
    if (!m) return ws2_fail(WSAEFAULT);
    return wsa_send(s, m->bufs, m->count, sent, flags, m->name, m->namelen, &m->control, ov, cr);
}

/* AcceptEx's buffer: received data, then the local and remote address, each an int length and a sockaddr */
static BOOL WINAPI AcceptEx(SOCKET ls, SOCKET as, void *buf, DWORD rlen, DWORD llen, DWORD plen, DWORD *got, struct ovl *ov) {
    struct sk *k = sk_get(ls), *a = k ? sk_get(as) : NULL;
    if (!a) return 0;
    if (!ov || !buf) { ws2_fail(WSAEFAULT); return 0; }
    if (k->state != ST_LISTENING || a->state != ST_NEW || llen < 20 || plen < 20) { ws2_fail(WSAEINVAL); return 0; }
    struct op *o = calloc(1, sizeof *o);
    o->kind = OP_ACCEPT; o->acc = a; o->buf = buf; o->rlen = rlen; o->llen = llen; o->plen = plen;
    return start_op(k, o, ov, NULL, got, NULL) == 0;
}
static void WINAPI GetAcceptExSockaddrs(void *buf, DWORD rlen, DWORD llen, DWORD plen, void **local, int *locallen, void **remote, int *remotelen) {
    char *p = (char *)buf + rlen;
    if (local) *local = p + 4;
    if (locallen) *locallen = *(int *)p;
    p += llen;
    if (remote) *remote = p + 4;
    if (remotelen) *remotelen = *(int *)p;
}

static BOOL WINAPI ConnectEx(SOCKET s, const void *name, int len, void *sendbuf, DWORD sendlen, DWORD *sent, struct ovl *ov) {
    struct sk *k = sk_get(s);
    if (!k) return 0;
    if (!ov) { ws2_fail(WSAEFAULT); return 0; }
    if (k->state == ST_CONNECTED || k->state == ST_CONNECTING) { ws2_fail(WSAEISCONN); return 0; }
    if (k->type != SOCK_STREAM || is_unbound(k->fd)) { ws2_fail(WSAEINVAL); return 0; }
    struct sockaddr_storage a; socklen_t l; int e = ws2_sa_in(name, len, &a, &l);
    if (e) { ws2_fail(e); return 0; }
    if (connect(k->fd, (struct sockaddr *)&a, l) && errno != EINPROGRESS) { ws2_fail(ws2_errno(errno)); return 0; }
    k->state = ST_CONNECTING;
    struct op *o = calloc(1, sizeof *o);
    o->kind = OP_CONNECT;
    struct wsabuf b = { sendlen, sendbuf };
    o->iov = iov_from(&b, sendbuf && sendlen ? 1 : 0);
    o->msg = (struct msghdr){ .msg_iov = o->iov, .msg_iovlen = sendbuf && sendlen ? 1 : 0 };
    return start_op(k, o, ov, NULL, sent, NULL) == 0;
}

/* ---------- select and poll ---------- */

struct wfd_set { uint32_t count; SOCKET fd[]; };
struct wtimeval { int32_t sec, usec; };

static int WINAPI ws_select(int nfds, struct wfd_set *r, struct wfd_set *w, struct wfd_set *x, const struct wtimeval *tv) {
    struct wfd_set *sets[3] = { r, w, x };
    size_t total = 0;
    for (int i = 0; i < 3; i++) if (sets[i]) total += sets[i]->count;
    if (!total) return ws2_fail(WSAEINVAL);
    struct pollfd *p = calloc(total, sizeof *p); SOCKET *hs = calloc(total, sizeof *hs); struct sk **ks = calloc(total, sizeof *ks);
    size_t n = 0;
    for (int i = 0; i < 3; i++) for (uint32_t j = 0; sets[i] && j < sets[i]->count; j++) {
        SOCKET s = sets[i]->fd[j]; size_t q = 0;
        while (q < n && hs[q] != s) q++;
        if (q == n) {
            struct sk *k = sk_get(s);
            if (!k) { free(p); free(hs); free(ks); return SOCKET_ERROR; }
            hs[n] = s; ks[n] = k; p[n].fd = k->fd; n++;
        }
        p[q].events |= i == 0 ? POLLIN : i == 1 ? POLLOUT : (POLLPRI | (ks[q]->state == ST_CONNECTING ? POLLOUT : 0));
    }
    int64_t deadline = tv ? mono_ms() + tv->sec * 1000LL + (tv->usec + 999) / 1000 : 0;
    int got;
    for (;;) {
        int wait = -1;
        if (tv) { int64_t left = deadline - mono_ms(); wait = left > 0 ? (int)left : 0; }
        got = poll(p, n, wait);
        if (got >= 0 || errno != EINTR) break;
    }
    if (got < 0) { int e = ws2_errno(errno); free(p); free(hs); free(ks); return ws2_fail(e); }
    int count = 0;
    for (int i = 0; i < 3; i++) {
        if (!sets[i]) continue;
        uint32_t keep = 0;
        for (uint32_t j = 0; j < sets[i]->count; j++) {
            size_t q = 0; while (hs[q] != sets[i]->fd[j]) q++;
            struct sk *k = ks[q]; short re = p[q].revents; int ready = 0;
            int fresh = k->type == SOCK_STREAM && k->state == ST_NEW, failed = re & (POLLERR | POLLHUP);
            if (i == 0) ready = k->state != ST_CONNECTING && ((re & POLLIN) || (!fresh && failed));
            else if (i == 1) {
                ready = !fresh && (re & POLLOUT) && !(k->state == ST_CONNECTING && failed);
                if (ready && k->state == ST_CONNECTING) { k->state = ST_CONNECTED; k->connected_at = mono_ms(); }
            }
            else ready = (k->state == ST_CONNECTING && failed) || (re & POLLPRI);
            if (ready) sets[i]->fd[keep++] = sets[i]->fd[j];
        }
        sets[i]->count = keep; count += (int)keep;
    }
    free(p); free(hs); free(ks);
    return count;
}

static int WINAPI __WSAFDIsSet(SOCKET s, struct wfd_set *set) {
    for (uint32_t i = 0; set && i < set->count; i++) if (set->fd[i] == s) return 1;
    return 0;
}

struct wpollfd { SOCKET fd; int16_t events, revents; };
#define WPOLLRDNORM 0x100
#define WPOLLRDBAND 0x200
#define WPOLLWRNORM 0x10
#define WPOLLWRBAND 0x20
static int WINAPI WSAPoll(struct wpollfd *fds, uint32_t n, int timeout) {
    if (!fds) return ws2_fail(WSAEFAULT);
    if (!n) return ws2_fail(WSAEINVAL);
    struct pollfd *p = calloc(n, sizeof *p); struct sk **ks = calloc(n, sizeof *ks);
    for (uint32_t i = 0; i < n; i++) {
        struct mnw_handle *e = mnw_handle_get((HANDLE)fds[i].fd);
        ks[i] = e && e->kind == H_FILE ? sk_get(fds[i].fd) : NULL;
        p[i].fd = ks[i] ? ks[i]->fd : -1;
        int16_t ev = fds[i].events;
        p[i].events = (ev & WPOLLRDNORM ? POLLIN : 0) | (ev & WPOLLRDBAND ? POLLPRI : 0) | (ev & WPOLLWRNORM ? POLLOUT : 0) | (ev & WPOLLWRBAND ? POLLWRBAND : 0);
    }
    int64_t deadline = timeout >= 0 ? mono_ms() + timeout : 0; int got;
    for (;;) {
        int wait = -1;
        if (timeout >= 0) { int64_t left = deadline - mono_ms(); wait = left > 0 ? (int)left : 0; }
        got = poll(p, n, wait);
        if (got >= 0 || errno != EINTR) break;
    }
    if (got < 0) { int e = ws2_errno(errno); free(p); free(ks); return ws2_fail(e); }
    int count = 0;
    for (uint32_t i = 0; i < n; i++) {
        short re = p[i].revents; int16_t out = 0;
        if (!ks[i]) out = 4;   /* POLLNVAL */
        else {
            if (re & POLLIN) out |= fds[i].events & WPOLLRDNORM;
            if (re & POLLPRI) out |= fds[i].events & WPOLLRDBAND;
            if (re & POLLOUT) out |= fds[i].events & WPOLLWRNORM;
            if (re & POLLWRBAND) out |= fds[i].events & WPOLLWRBAND;
            if (re & POLLERR) out |= 1;
            if (re & POLLHUP) out |= 2;
            if ((re & POLLOUT) && !(re & POLLERR) && ks[i]->state == ST_CONNECTING) { ks[i]->state = ST_CONNECTED; ks[i]->connected_at = mono_ms(); }
        }
        fds[i].revents = out;
        if (out) count++;
    }
    free(p); free(ks);
    return count;
}

/* ---------- options and control ---------- */

#define WSOL_SOCKET 0xFFFF
enum { K_INT, K_BOOL, K_RAW, K_LINGER, K_DONTLINGER, K_RCVTIMEO, K_SNDTIMEO, K_ERROR, K_BUF, K_EXCL, K_REUSE, K_DONTFRAG,
       K_ACCEPTCTX, K_CONNECTCTX, K_CONNTIME, K_MAXMSG, K_IF6 };
static const struct { int wl, wo, ll, lo, kind; } OPTS[] = {
    { WSOL_SOCKET, 0x0001, SOL_SOCKET, SO_DEBUG, K_BOOL }, { WSOL_SOCKET, 0x0002, SOL_SOCKET, SO_ACCEPTCONN, K_BOOL },
    { WSOL_SOCKET, 0x0004, SOL_SOCKET, SO_REUSEADDR, K_REUSE }, { WSOL_SOCKET, 0x0008, SOL_SOCKET, SO_KEEPALIVE, K_BOOL },
    { WSOL_SOCKET, 0x0010, SOL_SOCKET, SO_DONTROUTE, K_BOOL }, { WSOL_SOCKET, 0x0020, SOL_SOCKET, SO_BROADCAST, K_BOOL },
    { WSOL_SOCKET, 0x0080, SOL_SOCKET, SO_LINGER, K_LINGER }, { WSOL_SOCKET, 0x0100, SOL_SOCKET, SO_OOBINLINE, K_BOOL },
    { WSOL_SOCKET, ~0x0080, SOL_SOCKET, SO_LINGER, K_DONTLINGER }, { WSOL_SOCKET, ~0x0004, SOL_SOCKET, SO_REUSEADDR, K_EXCL },
    { WSOL_SOCKET, 0x1001, SOL_SOCKET, SO_SNDBUF, K_BUF }, { WSOL_SOCKET, 0x1002, SOL_SOCKET, SO_RCVBUF, K_BUF },
    { WSOL_SOCKET, 0x1004, SOL_SOCKET, SO_RCVLOWAT, K_INT },
    { WSOL_SOCKET, 0x1005, 0, 0, K_SNDTIMEO }, { WSOL_SOCKET, 0x1006, 0, 0, K_RCVTIMEO },
    { WSOL_SOCKET, 0x1007, SOL_SOCKET, SO_ERROR, K_ERROR }, { WSOL_SOCKET, 0x1008, SOL_SOCKET, SO_TYPE, K_INT },
    { WSOL_SOCKET, 0x2003, 0, 0, K_MAXMSG }, { WSOL_SOCKET, 0x700B, 0, 0, K_ACCEPTCTX },
    { WSOL_SOCKET, 0x700C, 0, 0, K_CONNTIME }, { WSOL_SOCKET, 0x7010, 0, 0, K_CONNECTCTX },
    { IPPROTO_TCP, 1, IPPROTO_TCP, TCP_NODELAY, K_BOOL }, { IPPROTO_TCP, 3, IPPROTO_TCP, TCP_KEEPIDLE, K_INT },
    { IPPROTO_TCP, 4, IPPROTO_TCP, TCP_MAXSEG, K_INT }, { IPPROTO_TCP, 16, IPPROTO_TCP, TCP_KEEPCNT, K_INT },
    { IPPROTO_TCP, 17, IPPROTO_TCP, TCP_KEEPINTVL, K_INT },
    { IPPROTO_IP, 1, IPPROTO_IP, IP_OPTIONS, K_RAW }, { IPPROTO_IP, 2, IPPROTO_IP, IP_HDRINCL, K_BOOL },
    { IPPROTO_IP, 3, IPPROTO_IP, IP_TOS, K_INT }, { IPPROTO_IP, 4, IPPROTO_IP, IP_TTL, K_INT },
    { IPPROTO_IP, 9, IPPROTO_IP, IP_MULTICAST_IF, K_RAW }, { IPPROTO_IP, 10, IPPROTO_IP, IP_MULTICAST_TTL, K_INT },
    { IPPROTO_IP, 11, IPPROTO_IP, IP_MULTICAST_LOOP, K_BOOL }, { IPPROTO_IP, 12, IPPROTO_IP, IP_ADD_MEMBERSHIP, K_RAW },
    { IPPROTO_IP, 13, IPPROTO_IP, IP_DROP_MEMBERSHIP, K_RAW }, { IPPROTO_IP, 14, IPPROTO_IP, IP_MTU_DISCOVER, K_DONTFRAG },
    { IPPROTO_IP, 19, IPPROTO_IP, IP_PKTINFO, K_BOOL }, { IPPROTO_IP, 31, IPPROTO_IP, IP_UNICAST_IF, K_INT },
    { IPPROTO_IPV6, 4, IPPROTO_IPV6, IPV6_UNICAST_HOPS, K_INT }, { IPPROTO_IPV6, 9, IPPROTO_IPV6, IPV6_MULTICAST_IF, K_INT },
    { IPPROTO_IPV6, 10, IPPROTO_IPV6, IPV6_MULTICAST_HOPS, K_INT }, { IPPROTO_IPV6, 11, IPPROTO_IPV6, IPV6_MULTICAST_LOOP, K_BOOL },
    { IPPROTO_IPV6, 12, IPPROTO_IPV6, IPV6_ADD_MEMBERSHIP, K_RAW }, { IPPROTO_IPV6, 13, IPPROTO_IPV6, IPV6_DROP_MEMBERSHIP, K_RAW },
    { IPPROTO_IPV6, 19, IPPROTO_IPV6, IPV6_RECVPKTINFO, K_BOOL }, { IPPROTO_IPV6, 27, IPPROTO_IPV6, IPV6_V6ONLY, K_BOOL },
    { IPPROTO_IPV6, 31, IPPROTO_IPV6, IPV6_UNICAST_IF, K_IF6 },
};
static int find_opt(int level, int opt) {
    for (size_t i = 0; i < sizeof OPTS / sizeof *OPTS; i++) if (OPTS[i].wl == level && OPTS[i].wo == opt) return (int)i;
    return -1;
}

static int WINAPI ws_setsockopt(SOCKET s, int level, int opt, const char *val, int len) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    int i = find_opt(level, opt);
    if (i < 0) return ws2_fail(WSAENOPROTOOPT);
    int kind = OPTS[i].kind, ll = OPTS[i].ll, lo = OPTS[i].lo, v = 0;
    if (kind != K_RAW && kind != K_LINGER && kind != K_ACCEPTCTX && kind != K_CONNECTCTX) {
        if (!val || len < 1) return ws2_fail(WSAEFAULT);
        v = len >= 4 ? *(const int *)val : (unsigned char)val[0];
    }
    int r = 0;
    switch (kind) {
    case K_INT: r = setsockopt(k->fd, ll, lo, &v, sizeof v); break;
    case K_BOOL: v = v != 0; r = setsockopt(k->fd, ll, lo, &v, sizeof v); break;
    case K_IF6: r = setsockopt(k->fd, ll, lo, &v, sizeof v); break;
    case K_RAW: if (!val || len < 0) return ws2_fail(WSAEFAULT); r = setsockopt(k->fd, ll, lo, val, (socklen_t)len); break;
    case K_BUF: r = setsockopt(k->fd, ll, lo, &v, sizeof v); break;
    case K_LINGER: {
        if (!val || len < 4) return ws2_fail(WSAEFAULT);
        struct linger l = { ((const uint16_t *)val)[0] != 0, ((const uint16_t *)val)[1] };
        r = setsockopt(k->fd, SOL_SOCKET, SO_LINGER, &l, sizeof l); break;
    }
    case K_DONTLINGER: { struct linger l = { 0, 0 }; socklen_t sl = sizeof l; getsockopt(k->fd, SOL_SOCKET, SO_LINGER, &l, &sl);
        l.l_onoff = !v; r = setsockopt(k->fd, SOL_SOCKET, SO_LINGER, &l, sizeof l); break; }
    case K_REUSE: {
        if (v && k->exclusive) return ws2_fail(WSAEINVAL);
        v = v != 0; r = setsockopt(k->fd, SOL_SOCKET, SO_REUSEADDR, &v, sizeof v); break;
    }
    case K_EXCL: {
        int ru = 0; socklen_t sl = sizeof ru; getsockopt(k->fd, SOL_SOCKET, SO_REUSEADDR, &ru, &sl);
        if (v && ru) return ws2_fail(WSAEINVAL);
        k->exclusive = v != 0; break;   /* without SO_REUSEADDR/SO_REUSEPORT Mercury never shares a bound address */
    }
    case K_RCVTIMEO: k->rcvtimeo = (uint32_t)v; break;
    case K_SNDTIMEO: k->sndtimeo = (uint32_t)v; break;
    case K_DONTFRAG: v = v ? IP_PMTUDISC_DO : IP_PMTUDISC_DONT; r = setsockopt(k->fd, ll, lo, &v, sizeof v); break;
    case K_ACCEPTCTX: {
        if (!val || len < (int)sizeof(SOCKET)) return ws2_fail(WSAEFAULT);
        struct sk *l = sk_get(*(const SOCKET *)val);
        if (!l) return SOCKET_ERROR;
        k->nonblock = l->nonblock; k->rcvtimeo = l->rcvtimeo; k->sndtimeo = l->sndtimeo;
        k->state = ST_CONNECTED; break;
    }
    case K_CONNECTCTX: if (k->state != ST_CONNECTED) return ws2_fail(WSAENOTCONN); break;
    default: return ws2_fail(WSAENOPROTOOPT);
    }
    return r ? ws2_fail(ws2_errno(errno)) : 0;
}

static int WINAPI ws_getsockopt(SOCKET s, int level, int opt, char *val, int *len) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    int i = find_opt(level, opt);
    if (i < 0) return ws2_fail(WSAENOPROTOOPT);
    if (!val || !len) return ws2_fail(WSAEFAULT);
    int kind = OPTS[i].kind, ll = OPTS[i].ll, lo = OPTS[i].lo, v = 0; socklen_t sl = sizeof v;
    if (kind == K_RAW) {
        socklen_t l = (socklen_t)(*len < 0 ? 0 : *len);
        if (getsockopt(k->fd, ll, lo, val, &l)) return ws2_fail(ws2_errno(errno));
        *len = (int)l; return 0;
    }
    if (kind == K_LINGER) {
        if (*len < 4) return ws2_fail(WSAEFAULT);
        struct linger l; sl = sizeof l;
        if (getsockopt(k->fd, SOL_SOCKET, SO_LINGER, &l, &sl)) return ws2_fail(ws2_errno(errno));
        ((uint16_t *)val)[0] = (uint16_t)(l.l_onoff != 0); ((uint16_t *)val)[1] = (uint16_t)l.l_linger;
        *len = 4; return 0;
    }
    if (*len < 4) return ws2_fail(WSAEFAULT);
    switch (kind) {
    case K_INT: case K_BOOL: case K_REUSE: case K_IF6:
        if (getsockopt(k->fd, ll, lo, &v, &sl)) return ws2_fail(ws2_errno(errno));
        if (kind != K_INT && kind != K_IF6) v = v != 0;
        break;
    case K_BUF: if (getsockopt(k->fd, ll, lo, &v, &sl)) return ws2_fail(ws2_errno(errno)); v /= 2; break;   /* Mercury reports twice what was asked for */
    case K_DONTLINGER: { struct linger l; sl = sizeof l; getsockopt(k->fd, SOL_SOCKET, SO_LINGER, &l, &sl); v = !l.l_onoff; break; }
    case K_EXCL: v = k->exclusive; break;
    case K_RCVTIMEO: v = (int)k->rcvtimeo; break;
    case K_SNDTIMEO: v = (int)k->sndtimeo; break;
    case K_ERROR:
        if (k->so_error) { v = k->so_error; k->so_error = 0; break; }
        if (getsockopt(k->fd, SOL_SOCKET, SO_ERROR, &v, &sl)) return ws2_fail(ws2_errno(errno));
        v = ws2_errno(v); break;
    case K_DONTFRAG: if (getsockopt(k->fd, ll, lo, &v, &sl)) return ws2_fail(ws2_errno(errno)); v = v == IP_PMTUDISC_DO; break;
    case K_CONNTIME: v = k->state == ST_CONNECTED ? (int)((mono_ms() - k->connected_at) / 1000) : -1; break;
    case K_MAXMSG:
        if (k->type == SOCK_STREAM) return ws2_fail(WSAENOPROTOOPT);
        v = k->family == AF_INET6 ? 65527 : 65507; break;
    default: return ws2_fail(WSAENOPROTOOPT);
    }
    *(int *)val = v; *len = 4;
    return 0;
}

#define FIONBIO_W 0x8004667E
#define FIONREAD_W 0x4004667F
#define SIOCATMARK_W 0x40047307
#define SIO_KEEPALIVE_VALS 0x98000004
#define SIO_UDP_CONNRESET 0x9800000C
#define SIO_GET_EXTENSION_FUNCTION_POINTER 0xC8000006
#define SIO_IDEAL_SEND_BACKLOG_QUERY 0x4004747B
#define SIO_BASE_HANDLE 0x48000022

static int ioctl_common(struct sk *k, DWORD cmd, uint32_t *arg) {
    if (cmd == FIONBIO_W) {
        if (!*arg && k->event && k->mask) return ws2_fail(WSAEINVAL);
        k->nonblock = *arg != 0; return 0;
    }
    if (cmd == FIONREAD_W) {
        int n = 0;
        if (k->state == ST_LISTENING) return ws2_fail(WSAEINVAL);
        if (ioctl(k->fd, FIONREAD, &n)) return ws2_fail(ws2_errno(errno));
        *arg = (uint32_t)n; return 0;
    }
    if (cmd == SIOCATMARK_W) {
        int at = 0;
        if (ioctl(k->fd, SIOCATMARK, &at)) return ws2_fail(ws2_errno(errno));
        *arg = !at; return 0;   /* Windows answers TRUE when no urgent data is waiting */
    }
    return ws2_fail(WSAEINVAL);
}
static int WINAPI ioctlsocket(SOCKET s, long cmd, uint32_t *arg) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    if (!arg) return ws2_fail(WSAEFAULT);
    return ioctl_common(k, (DWORD)cmd, arg);
}

struct guid { uint32_t a; uint16_t b, c; uint8_t d[8]; };
static const struct { struct guid g; void *fn; } EXTENSIONS[] = {
    { { 0xb5367df1, 0xcbac, 0x11cf, { 0x95, 0xca, 0x00, 0x80, 0x5f, 0x48, 0xa1, 0x92 } }, (void *)AcceptEx },
    { { 0x25a207b9, 0xddf3, 0x4660, { 0x8e, 0xe9, 0x76, 0xe5, 0x8c, 0x74, 0x06, 0x3e } }, (void *)ConnectEx },
    { { 0xb5367df2, 0xcbac, 0x11cf, { 0x95, 0xca, 0x00, 0x80, 0x5f, 0x48, 0xa1, 0x92 } }, (void *)GetAcceptExSockaddrs },
};

static int WINAPI WSAIoctl(SOCKET s, DWORD code, void *in, DWORD inlen, void *out, DWORD outlen, DWORD *ret, struct ovl *ov, io_routine cr) {
    struct sk *k = sk_get(s);
    if (!k) return SOCKET_ERROR;
    DWORD n = 0; int r = 0;
    switch (code) {
    case FIONBIO_W:
        if (!in || inlen < 4) return ws2_fail(WSAEFAULT);
        r = ioctl_common(k, code, in); break;
    case FIONREAD_W: case SIOCATMARK_W:
        if (!out || outlen < 4) return ws2_fail(WSAEFAULT);
        r = ioctl_common(k, code, out); n = 4; break;
    case SIO_KEEPALIVE_VALS: {
        if (!in || inlen < 12) return ws2_fail(WSAEFAULT);
        const uint32_t *v = in; int on = v[0] != 0, idle = (int)((v[1] + 999) / 1000), intvl = (int)((v[2] + 999) / 1000);
        if (idle < 1) idle = 1;
        if (intvl < 1) intvl = 1;
        if (setsockopt(k->fd, SOL_SOCKET, SO_KEEPALIVE, &on, sizeof on) ||
            (on && (setsockopt(k->fd, IPPROTO_TCP, TCP_KEEPIDLE, &idle, sizeof idle) || setsockopt(k->fd, IPPROTO_TCP, TCP_KEEPINTVL, &intvl, sizeof intvl))))
            return ws2_fail(ws2_errno(errno));
        break;
    }
    case SIO_UDP_CONNRESET:
        if (!in || inlen < 4) return ws2_fail(WSAEFAULT);
        if (k->type != SOCK_DGRAM) return ws2_fail(WSAEINVAL);
        k->udp_noreset = !*(const uint32_t *)in; break;
    case SIO_IDEAL_SEND_BACKLOG_QUERY: {
        if (!out || outlen < 4) return ws2_fail(WSAEFAULT);
        if (k->type != SOCK_STREAM) return ws2_fail(WSAEOPNOTSUPP);
        if (k->state != ST_CONNECTED) return ws2_fail(WSAENOTCONN);
        /* the bandwidth-delay product: what the congestion window lets through in one round trip */
        struct tcp_info ti; socklen_t l = sizeof ti;
        if (getsockopt(k->fd, IPPROTO_TCP, TCP_INFO, &ti, &l)) return ws2_fail(ws2_errno(errno));
        uint64_t bdp = (uint64_t)ti.tcpi_snd_cwnd * ti.tcpi_snd_mss;
        if (bdp < 65536) bdp = 65536;
        *(uint32_t *)out = (uint32_t)(bdp > 0x7FFFFFFF ? 0x7FFFFFFF : bdp); n = 4; break;
    }
    case SIO_BASE_HANDLE:
        if (!out || outlen < sizeof(SOCKET)) return ws2_fail(WSAEFAULT);
        *(SOCKET *)out = s; n = sizeof(SOCKET); break;   /* no layered providers sit over Mercury's sockets */
    case SIO_GET_EXTENSION_FUNCTION_POINTER: {
        if (!in || inlen < sizeof(struct guid) || !out || outlen < sizeof(void *)) return ws2_fail(WSAEFAULT);
        size_t i = 0;
        while (i < sizeof EXTENSIONS / sizeof *EXTENSIONS && memcmp(&EXTENSIONS[i].g, in, sizeof(struct guid))) i++;
        if (i == sizeof EXTENSIONS / sizeof *EXTENSIONS) return ws2_fail(WSAEINVAL);
        *(void **)out = EXTENSIONS[i].fn; n = sizeof(void *); break;
    }
    default: return ws2_fail(WSAEINVAL);
    }
    if (r) return r;
    if (ret) *ret = n;
    if (ov) {
        k32();
        HANDLE t = NULL;
        if (cr) k_DuplicateHandle((HANDLE)(intptr_t)-1, (HANDLE)(intptr_t)-2, (HANDLE)(intptr_t)-1, &t, 0, 0, 2);
        else if (ov->hEvent) k_ResetEvent((HANDLE)((uintptr_t)ov->hEvent & ~(uintptr_t)1));
        mnw_io_complete((HANDLE)s, ov, 0, n, 0, 0, cr, t, 1);
    }
    return 0;
}

/* ---------- byte order ---------- */

static uint32_t WINAPI ws_htonl(uint32_t v) { return __builtin_bswap32(v); }
static uint16_t WINAPI ws_htons(uint16_t v) { return __builtin_bswap16(v); }
static int WINAPI WSAHtonl(SOCKET s, uint32_t v, uint32_t *out) {
    if (!sk_get(s)) return SOCKET_ERROR;
    if (!out) return ws2_fail(WSAEFAULT);
    *out = __builtin_bswap32(v); return 0;
}
static int WINAPI WSAHtons(SOCKET s, uint16_t v, uint16_t *out) {
    if (!sk_get(s)) return SOCKET_ERROR;
    if (!out) return ws2_fail(WSAEFAULT);
    *out = __builtin_bswap16(v); return 0;
}

extern const struct mnw_export mnw_ws2_names[];
const struct mnw_dll mnw_ws2_32 = { "ws2_32.dll", (const struct mnw_export[]){
    EXPORT("accept", ws_accept), EXPORT("#1", ws_accept), EXPORT("bind", ws_bind), EXPORT("#2", ws_bind),
    EXPORT("closesocket", ws_closesocket), EXPORT("#3", ws_closesocket), EXPORT("connect", ws_connect), EXPORT("#4", ws_connect),
    EXPORT("getpeername", ws_getpeername), EXPORT("#5", ws_getpeername), EXPORT("getsockname", ws_getsockname), EXPORT("#6", ws_getsockname),
    EXPORT("getsockopt", ws_getsockopt), EXPORT("#7", ws_getsockopt), EXPORT("htonl", ws_htonl), EXPORT("#8", ws_htonl),
    EXPORT("htons", ws_htons), EXPORT("#9", ws_htons), EXPORT("ioctlsocket", ioctlsocket), EXPORT("#10", ioctlsocket),
    EXPORT("listen", ws_listen), EXPORT("#13", ws_listen), EXPORT("ntohl", ws_htonl), EXPORT("#14", ws_htonl),
    EXPORT("ntohs", ws_htons), EXPORT("#15", ws_htons), EXPORT("recv", ws_recv), EXPORT("#16", ws_recv),
    EXPORT("recvfrom", ws_recvfrom), EXPORT("#17", ws_recvfrom), EXPORT("select", ws_select), EXPORT("#18", ws_select),
    EXPORT("send", ws_send), EXPORT("#19", ws_send), EXPORT("sendto", ws_sendto), EXPORT("#20", ws_sendto),
    EXPORT("setsockopt", ws_setsockopt), EXPORT("#21", ws_setsockopt), EXPORT("shutdown", ws_shutdown), EXPORT("#22", ws_shutdown),
    EXPORT("socket", ws_socket), EXPORT("#23", ws_socket),
    EXPORT("WSAGetLastError", WSAGetLastError), EXPORT("#111", WSAGetLastError), EXPORT("WSASetLastError", WSASetLastError), EXPORT("#112", WSASetLastError),
    EXPORT("WSAStartup", WSAStartup), EXPORT("#115", WSAStartup), EXPORT("WSACleanup", WSACleanup), EXPORT("#116", WSACleanup),
    EXPORT("__WSAFDIsSet", __WSAFDIsSet), EXPORT("#151", __WSAFDIsSet),
    EXPORT("WSASocketA", WSASocketA), EXPORT("WSASocketW", WSASocketW), EXPORT("WSAAccept", WSAAccept), EXPORT("WSAConnect", WSAConnect),
    EXPORT("WSARecv", WSARecv), EXPORT("WSARecvFrom", WSARecvFrom), EXPORT("WSASend", WSASend), EXPORT("WSASendTo", WSASendTo),
    EXPORT("WSASendMsg", WSASendMsg), EXPORT("WSAGetOverlappedResult", WSAGetOverlappedResult), EXPORT("WSAIoctl", WSAIoctl),
    EXPORT("WSAPoll", WSAPoll), EXPORT("WSAEventSelect", WSAEventSelect), EXPORT("WSAEnumNetworkEvents", WSAEnumNetworkEvents),
    EXPORT("WSACreateEvent", WSACreateEvent), EXPORT("WSACloseEvent", WSACloseEvent), EXPORT("WSASetEvent", WSASetEvent),
    EXPORT("WSAResetEvent", WSAResetEvent), EXPORT("WSAWaitForMultipleEvents", WSAWaitForMultipleEvents),
    EXPORT("WSAHtonl", WSAHtonl), EXPORT("WSAHtons", WSAHtons), EXPORT("WSANtohl", WSAHtonl), EXPORT("WSANtohs", WSAHtons),
    { NULL, NULL } }, (const struct mnw_export *const[]){ mnw_ws2_names, NULL } };

const struct mnw_dll mnw_mswsock = { "mswsock.dll", (const struct mnw_export[]){
    EXPORT("AcceptEx", AcceptEx), EXPORT("GetAcceptExSockaddrs", GetAcceptExSockaddrs), { NULL, NULL } }, NULL };
