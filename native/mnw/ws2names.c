/* ws2_32.dll on Mercury: names and addresses. Host and service lookups go through Mercury's resolver; the results
   are rebuilt in Windows' structure layouts (addrinfo keeps its canonical name before the address, hostent and
   servent use 16-bit fields, address families are numbered differently). */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <netdb.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/un.h>
#include "ws2.h"

static int eai_error(int e) {
    switch (e) {
    case 0: return 0;
    case EAI_AGAIN: return WSATRY_AGAIN;
    case EAI_BADFLAGS: return WSAEINVAL;
    case EAI_FAIL: return WSANO_RECOVERY;
    case EAI_FAMILY: return WSAEAFNOSUPPORT;
    case EAI_MEMORY: return WSA_NOT_ENOUGH_MEMORY;
    case EAI_SERVICE: return WSATYPE_NOT_FOUND;
    case EAI_SOCKTYPE: return WSAESOCKTNOSUPPORT;
    case EAI_OVERFLOW: return WSAEFAULT;
    case EAI_SYSTEM: return ws2_errno(errno);
    default: return WSAHOST_NOT_FOUND;   /* EAI_NONAME, EAI_NODATA, EAI_ADDRFAMILY */
    }
}

/* ---------- inet_* ---------- */

static uint32_t WINAPI ws_inet_addr(const char *s) { return s ? inet_addr(s) : INADDR_NONE; }

static __thread char ntoa_buf[16];
static char *WINAPI ws_inet_ntoa(uint32_t a) { struct in_addr in = { a }; return strcpy(ntoa_buf, inet_ntoa(in)); }

static int WINAPI ws_inet_pton(int family, const char *src, void *dst) {
    int f = ws2_family_in(family);
    if (f != AF_INET && f != AF_INET6) { ws2_fail(WSAEAFNOSUPPORT); return -1; }
    if (!src || !dst) { ws2_fail(WSAEFAULT); return -1; }
    return inet_pton(f, src, dst);
}
static int WINAPI InetPtonW(int family, const WCHAR *src, void *dst) {
    if (!src) { ws2_fail(WSAEFAULT); return -1; }
    char *u = mnw_w_to_utf8(src, -1, NULL); int r = ws_inet_pton(family, u, dst); free(u); return r;
}

static const char *WINAPI ws_inet_ntop(int family, const void *src, char *buf, size_t len) {
    int f = ws2_family_in(family);
    if (f != AF_INET && f != AF_INET6) { ws2_fail(WSAEAFNOSUPPORT); return NULL; }
    if (!src || !buf) { ws2_fail(WSA_INVALID_PARAMETER); return NULL; }
    char tmp[INET6_ADDRSTRLEN];
    if (!inet_ntop(f, src, tmp, sizeof tmp) || strlen(tmp) >= len) { ws2_fail(WSA_INVALID_PARAMETER); return NULL; }
    return strcpy(buf, tmp);
}
static const WCHAR *WINAPI InetNtopW(int family, const void *src, WCHAR *buf, size_t len) {
    char tmp[INET6_ADDRSTRLEN];
    if (!buf) { ws2_fail(WSA_INVALID_PARAMETER); return NULL; }
    if (!ws_inet_ntop(family, src, tmp, sizeof tmp)) return NULL;
    size_t n = strlen(tmp);
    if (n >= len) { ws2_fail(WSA_INVALID_PARAMETER); return NULL; }
    for (size_t i = 0; i <= n; i++) buf[i] = (WCHAR)(unsigned char)tmp[i];
    return buf;
}

/* ---------- getaddrinfo ---------- */

/* Windows' addrinfo, ADDRINFOW and ADDRINFOEXW (the Ex form adds a blob and a provider before ai_next) */
struct wai { int flags, family, socktype, protocol; size_t addrlen; void *canonname; void *addr; struct wai *next; };
struct waix { int flags, family, socktype, protocol; size_t addrlen; WCHAR *canonname; void *addr; void *blob; size_t bloblen; void *provider; struct waix *next; };

#define WAI_PASSIVE 0x1
#define WAI_CANONNAME 0x2
#define WAI_NUMERICHOST 0x4
#define WAI_NUMERICSERV 0x8
#define WAI_ALL 0x100
#define WAI_ADDRCONFIG 0x400
#define WAI_V4MAPPED 0x800
#define WAI_FQDN 0x20000
#define WAI_DISABLE_IDN 0x80000
static int ai_flags_in(int w, int wide) {
    int f = (w & WAI_PASSIVE ? AI_PASSIVE : 0) | (w & (WAI_CANONNAME | WAI_FQDN) ? AI_CANONNAME : 0) | (w & WAI_NUMERICHOST ? AI_NUMERICHOST : 0)
          | (w & WAI_NUMERICSERV ? AI_NUMERICSERV : 0) | (w & WAI_ALL ? AI_ALL : 0) | (w & WAI_ADDRCONFIG ? AI_ADDRCONFIG : 0)
          | (w & WAI_V4MAPPED ? AI_V4MAPPED : 0);
    if (wide && !(w & WAI_DISABLE_IDN) && !(w & WAI_NUMERICHOST)) f |= AI_IDN;   /* the wide forms encode international names, as Windows does */
    return f;
}
static int ai_flags_out(int f) {
    return (f & AI_PASSIVE ? WAI_PASSIVE : 0) | (f & AI_CANONNAME ? WAI_CANONNAME : 0) | (f & AI_NUMERICHOST ? WAI_NUMERICHOST : 0)
         | (f & AI_NUMERICSERV ? WAI_NUMERICSERV : 0) | (f & AI_ALL ? WAI_ALL : 0) | (f & AI_ADDRCONFIG ? WAI_ADDRCONFIG : 0)
         | (f & AI_V4MAPPED ? WAI_V4MAPPED : 0);
}

/* hints: Windows' first four fields are the same ints in every form */
static int lookup(const char *node, const char *service, const int *hints, int wide, struct addrinfo **res) {
    struct addrinfo h = { 0 }, *hp = NULL;
    if (hints) {
        int f = ws2_family_in(hints[1]);
        if (f < 0) return WSAEAFNOSUPPORT;
        h.ai_flags = ai_flags_in(hints[0], wide); h.ai_family = f; h.ai_socktype = hints[2]; h.ai_protocol = hints[3];
        hp = &h;
    }
    else if (wide) { h.ai_flags = AI_IDN; hp = &h; }
    if (!node && !service) return WSAHOST_NOT_FOUND;
    return eai_error(getaddrinfo(node, service, hp, res));
}

/* one allocation per entry: the entry, its address, then its canonical name */
static void *build(const struct addrinfo *a, int form) {
    void *head = NULL, **link = &head;
    for (; a; a = a->ai_next) {
        size_t esz = form == 2 ? sizeof(struct waix) : sizeof(struct wai), alen = ws2_sa_wlen(a->ai_addr);
        size_t clen = 0; WCHAR *wc = NULL;
        if (a->ai_canonname) { if (form) wc = mnw_utf8_to_w(a->ai_canonname, -1, &clen), clen = (clen + 1) * 2; else clen = strlen(a->ai_canonname) + 1; }
        char *m = calloc(1, esz + alen + clen);
        int wl = (int)alen;
        ws2_sa_out(a->ai_addr, a->ai_addrlen, m + esz, &wl);
        void *canon = clen ? m + esz + alen : NULL;
        if (canon) memcpy(canon, form ? (void *)wc : (void *)a->ai_canonname, clen);
        free(wc);
        if (form == 2) {
            struct waix *e = (void *)m;
            *e = (struct waix){ ai_flags_out(a->ai_flags), ws2_family_out(a->ai_family), a->ai_socktype, a->ai_protocol, (size_t)wl, canon, m + esz, NULL, 0, NULL, NULL };
            *link = e; link = (void **)&e->next;
        }
        else {
            struct wai *e = (void *)m;
            *e = (struct wai){ ai_flags_out(a->ai_flags), ws2_family_out(a->ai_family), a->ai_socktype, a->ai_protocol, (size_t)wl, canon, m + esz, NULL };
            *link = e; link = (void **)&e->next;
        }
    }
    return head;
}

static int WINAPI ws_getaddrinfo(const char *node, const char *service, const int *hints, struct wai **res) {
    if (!res) return ws2_fail(WSAEINVAL), WSAEINVAL;
    *res = NULL;
    if (ws2_need_startup()) return WSANOTINITIALISED;
    struct addrinfo *r; int e = lookup(node, service, hints, 0, &r);
    if (e) { ws2_fail(e); return e; }
    *res = build(r, 0); freeaddrinfo(r);
    mnw_set_last_error(0);
    return 0;
}
static int WINAPI GetAddrInfoW(const WCHAR *node, const WCHAR *service, const int *hints, struct wai **res) {
    if (!res) return ws2_fail(WSAEINVAL), WSAEINVAL;
    *res = NULL;
    if (ws2_need_startup()) return WSANOTINITIALISED;
    char *n = node ? mnw_w_to_utf8(node, -1, NULL) : NULL, *s = service ? mnw_w_to_utf8(service, -1, NULL) : NULL;
    struct addrinfo *r; int e = lookup(n, s, hints, 1, &r);
    free(n); free(s);
    if (e) { ws2_fail(e); return e; }
    *res = build(r, 1); freeaddrinfo(r);
    mnw_set_last_error(0);
    return 0;
}
static void free_chain(void *p, int ex) {
    while (p) { void *next = ex ? (void *)((struct waix *)p)->next : (void *)((struct wai *)p)->next; free(p); p = next; }
}
static void WINAPI ws_freeaddrinfo(struct wai *p) { free_chain(p, 0); }
static void WINAPI FreeAddrInfoExW(struct waix *p) { free_chain(p, 1); }

/* GetAddrInfoExW: without an OVERLAPPED it answers at once; with one, a Mercury thread does the lookup while a
   Windows thread waits for it, the timeout or GetAddrInfoExCancel, and then reports through the event or the
   completion routine. */
struct ovl { uintptr_t Internal, InternalHigh; uint32_t Offset, OffsetHigh; HANDLE hEvent; };
typedef void (WINAPI *ex_done_fn)(DWORD err, DWORD bytes, struct ovl *ov);
struct exreq {
    struct exreq *next;
    char *node, *service; int hints[4], has_hints;
    struct waix **out; struct ovl *ov; ex_done_fn done; HANDLE *handle_out;
    int64_t deadline_ms;
    int finished, cancelled, refs, err; struct addrinfo *res;
};
static pthread_mutex_t ex_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t ex_cv = PTHREAD_COND_INITIALIZER;
static struct exreq *ex_live;

static void ex_unref(struct exreq *r) {   /* ex_lock held */
    if (--r->refs) return;
    if (r->res) freeaddrinfo(r->res);
    free(r->node); free(r->service); free(r);
}
static void *ex_lookup(void *p) {
    struct exreq *r = p;
    struct addrinfo *res = NULL;
    int e = lookup(r->node, r->service, r->has_hints ? r->hints : NULL, 1, &res);
    pthread_mutex_lock(&ex_lock);
    r->err = e; r->res = res; r->finished = 1;
    pthread_cond_broadcast(&ex_cv);
    ex_unref(r);
    pthread_mutex_unlock(&ex_lock);
    return NULL;
}
static DWORD WINAPI ex_report(void *p) {
    struct exreq *r = p;
    pthread_mutex_lock(&ex_lock);
    while (!r->finished && !r->cancelled) {
        if (!r->deadline_ms) { pthread_cond_wait(&ex_cv, &ex_lock); continue; }
        struct timespec ts = { r->deadline_ms / 1000, (r->deadline_ms % 1000) * 1000000 };
        if (pthread_cond_timedwait(&ex_cv, &ex_lock, &ts) == ETIMEDOUT) break;
    }
    int err = r->cancelled ? WSA_E_CANCELLED : !r->finished ? WSAETIMEDOUT : r->err;
    if (!err) { *r->out = build(r->res, 2); }
    for (struct exreq **q = &ex_live; *q; q = &(*q)->next) if (*q == r) { *q = r->next; break; }
    struct ovl *ov = r->ov; ex_done_fn done = r->done;
    ex_unref(r);
    pthread_mutex_unlock(&ex_lock);
    ov->InternalHigh = 0;
    __atomic_store_n(&ov->Internal, (uintptr_t)err, __ATOMIC_RELEASE);
    if (done) done((DWORD)err, 0, ov);
    else if (ov->hEvent) { BOOL (WINAPI *set)(HANDLE) = ws2_k32("SetEvent"); set(ov->hEvent); }
    return 0;
}

static int WINAPI GetAddrInfoExW(const WCHAR *node, const WCHAR *service, DWORD ns, void *nsid, const int *hints, struct waix **res,
                                 const int32_t *timeout, struct ovl *ov, ex_done_fn done, HANDLE *handle) {
    if (!res) { ws2_fail(WSAEINVAL); return WSAEINVAL; }
    *res = NULL;
    if (ws2_need_startup()) return WSANOTINITIALISED;
    if ((ns && ns != 12 /* NS_DNS */ && ns != 15 /* NS_ALL */) || nsid) { ws2_fail(WSAEINVAL); return WSAEINVAL; }
    if (!ov) {
        if (timeout || done) { ws2_fail(WSAEINVAL); return WSAEINVAL; }
        char *n = node ? mnw_w_to_utf8(node, -1, NULL) : NULL, *s = service ? mnw_w_to_utf8(service, -1, NULL) : NULL;
        struct addrinfo *r; int e = lookup(n, s, hints, 1, &r);
        free(n); free(s);
        if (e) { ws2_fail(e); return e; }
        *res = build(r, 2); freeaddrinfo(r);
        return 0;
    }
    struct exreq *r = calloc(1, sizeof *r);
    r->node = node ? mnw_w_to_utf8(node, -1, NULL) : NULL; r->service = service ? mnw_w_to_utf8(service, -1, NULL) : NULL;
    if (hints) { memcpy(r->hints, hints, sizeof r->hints); r->has_hints = 1; }
    r->out = res; r->ov = ov; r->done = done; r->refs = 2;
    if (timeout && (timeout[0] || timeout[1])) {
        struct timespec now; clock_gettime(CLOCK_REALTIME, &now);
        r->deadline_ms = now.tv_sec * 1000LL + now.tv_nsec / 1000000 + timeout[0] * 1000LL + (timeout[1] + 999) / 1000;
    }
    ov->Internal = WSA_IO_PENDING; ov->InternalHigh = 0;
    pthread_mutex_lock(&ex_lock);
    r->next = ex_live; ex_live = r;
    pthread_mutex_unlock(&ex_lock);
    if (handle) *handle = (HANDLE)r;
    pthread_t t; pthread_attr_t a; pthread_attr_init(&a); pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    int bad = pthread_create(&t, &a, ex_lookup, r);
    pthread_attr_destroy(&a);
    if (bad) { pthread_mutex_lock(&ex_lock); r->finished = 1; r->err = WSA_NOT_ENOUGH_MEMORY; r->refs--; pthread_mutex_unlock(&ex_lock); }
    HANDLE (WINAPI *create)(void *, size_t, DWORD (WINAPI *)(void *), void *, DWORD, DWORD *) = ws2_k32("CreateThread");
    BOOL (WINAPI *close_h)(HANDLE) = ws2_k32("CloseHandle");
    HANDLE th = create(NULL, 256 << 10, ex_report, r, 0, NULL);
    if (th) close_h(th);
    ws2_fail(WSA_IO_PENDING);
    return WSA_IO_PENDING;
}

static int WINAPI GetAddrInfoExCancel(HANDLE *handle) {
    if (!handle) return WSA_INVALID_HANDLE;
    pthread_mutex_lock(&ex_lock);
    struct exreq *r = ex_live; while (r && (HANDLE)r != *handle) r = r->next;
    if (r) { r->cancelled = 1; pthread_cond_broadcast(&ex_cv); }
    pthread_mutex_unlock(&ex_lock);
    return r ? 0 : WSA_INVALID_HANDLE;
}
static int WINAPI GetAddrInfoExOverlappedResult(struct ovl *ov) { return ov ? (int)__atomic_load_n(&ov->Internal, __ATOMIC_ACQUIRE) : WSAEINVAL; }

/* ---------- getnameinfo ---------- */

static int ni_flags_in(int w) {
    return (w & 1 ? NI_NOFQDN : 0) | (w & 2 ? NI_NUMERICHOST : 0) | (w & 4 ? NI_NAMEREQD : 0) | (w & 8 ? NI_NUMERICSERV : 0) | (w & 16 ? NI_DGRAM : 0);
}
static int name_info(const void *sa, int salen, char *host, DWORD hostlen, char *serv, DWORD servlen, int flags) {
    struct sockaddr_storage a; socklen_t l;
    int e = ws2_sa_in(sa, salen, &a, &l);
    if (e) return e;
    if (a.ss_family != AF_INET && a.ss_family != AF_INET6) return WSAEAFNOSUPPORT;
    return eai_error(getnameinfo((struct sockaddr *)&a, l, host, host ? hostlen : 0, serv, serv ? servlen : 0, ni_flags_in(flags)));
}
static int WINAPI ws_getnameinfo(const void *sa, int salen, char *host, DWORD hostlen, char *serv, DWORD servlen, int flags) {
    if (ws2_need_startup()) return WSANOTINITIALISED;
    int e = name_info(sa, salen, host, hostlen, serv, servlen, flags);
    if (e) ws2_fail(e);
    return e;
}
static int WINAPI GetNameInfoW(const void *sa, int salen, WCHAR *host, DWORD hostlen, WCHAR *serv, DWORD servlen, int flags) {
    if (ws2_need_startup()) return WSANOTINITIALISED;
    char h[1025], s[32];
    int e = name_info(sa, salen, host ? h : NULL, sizeof h, serv ? s : NULL, sizeof s, flags);
    size_t n;
    if (!e && host) { WCHAR *w = mnw_utf8_to_w(h, -1, &n); if (n >= hostlen) e = WSAEFAULT; else memcpy(host, w, (n + 1) * 2); free(w); }
    if (!e && serv) { WCHAR *w = mnw_utf8_to_w(s, -1, &n); if (n >= servlen) e = WSAEFAULT; else memcpy(serv, w, (n + 1) * 2); free(w); }
    if (e) ws2_fail(e);
    return e;
}

/* ---------- gethostname and the old database calls ---------- */

static int WINAPI ws_gethostname(char *name, int len) {
    if (ws2_need_startup()) return SOCKET_ERROR;
    char h[256];
    if (!name || gethostname(h, sizeof h)) return ws2_fail(WSAEFAULT);
    h[sizeof h - 1] = 0;
    if (len <= 0 || strlen(h) >= (size_t)len) return ws2_fail(WSAEFAULT);
    strcpy(name, h);
    return 0;
}
static int WINAPI GetHostNameW(WCHAR *name, int len) {
    if (ws2_need_startup()) return SOCKET_ERROR;
    char h[256];
    if (!name || gethostname(h, sizeof h)) return ws2_fail(WSAEFAULT);
    h[sizeof h - 1] = 0;
    size_t n; WCHAR *w = mnw_utf8_to_w(h, -1, &n);
    if (len <= 0 || n >= (size_t)len) { free(w); return ws2_fail(WSAEFAULT); }
    memcpy(name, w, (n + 1) * 2); free(w);
    return 0;
}

/* Windows gives each thread one hostent, one servent and one protoent, reused by the next call */
struct whostent { char *name; char **aliases; int16_t addrtype, length; char **addrs; };
struct wservent { char *name; char **aliases; char *proto; int16_t port; };
struct wprotoent { char *name; char **aliases; int16_t proto; };
static __thread struct { struct whostent h; char name[1025]; char *alias[1]; char *list[36]; char addr[35][16]; } host_buf;
static __thread struct { struct wservent s; char name[64]; char proto[16]; char *alias[9]; char aliases[8][64]; } serv_buf;
static __thread struct { struct wprotoent p; char name[64]; char *alias[9]; char aliases[8][64]; } proto_buf;

static struct whostent *WINAPI ws_gethostbyname(const char *name) {
    if (ws2_need_startup()) return NULL;
    char local[256];
    if (!name || !*name) { if (gethostname(local, sizeof local)) { ws2_fail(WSANO_RECOVERY); return NULL; } local[255] = 0; name = local; }
    struct addrinfo h = { .ai_family = AF_INET, .ai_socktype = SOCK_STREAM, .ai_flags = AI_CANONNAME }, *r;
    int e = eai_error(getaddrinfo(name, NULL, &h, &r));
    if (e) { ws2_fail(e); return NULL; }
    memset(&host_buf, 0, sizeof host_buf);
    snprintf(host_buf.name, sizeof host_buf.name, "%s", r->ai_canonname ? r->ai_canonname : name);
    int n = 0;
    for (struct addrinfo *a = r; a && n < 35; a = a->ai_next) {
        struct in_addr in = ((struct sockaddr_in *)a->ai_addr)->sin_addr; int dup = 0;
        for (int i = 0; i < n; i++) if (!memcmp(host_buf.addr[i], &in, 4)) dup = 1;
        if (!dup) { memcpy(host_buf.addr[n], &in, 4); host_buf.list[n] = host_buf.addr[n]; n++; }
    }
    freeaddrinfo(r);
    host_buf.h = (struct whostent){ host_buf.name, host_buf.alias, WAF_INET, 4, host_buf.list };
    return &host_buf.h;
}

static struct whostent *WINAPI ws_gethostbyaddr(const char *addr, int len, int type) {
    if (ws2_need_startup()) return NULL;
    struct sockaddr_storage a = { 0 }; socklen_t l;
    if (type == WAF_INET && len >= 4) { struct sockaddr_in *s = (void *)&a; s->sin_family = AF_INET; memcpy(&s->sin_addr, addr, 4); l = sizeof *s; len = 4; }
    else if (type == WAF_INET6 && len >= 16) { struct sockaddr_in6 *s = (void *)&a; s->sin6_family = AF_INET6; memcpy(&s->sin6_addr, addr, 16); l = sizeof *s; len = 16; }
    else { ws2_fail(type == WAF_INET || type == WAF_INET6 ? WSAEFAULT : WSAEAFNOSUPPORT); return NULL; }
    memset(&host_buf, 0, sizeof host_buf);
    int e = eai_error(getnameinfo((struct sockaddr *)&a, l, host_buf.name, sizeof host_buf.name, NULL, 0, NI_NAMEREQD));
    if (e) { ws2_fail(e); return NULL; }
    memcpy(host_buf.addr[0], addr, (size_t)len); host_buf.list[0] = host_buf.addr[0];
    host_buf.h = (struct whostent){ host_buf.name, host_buf.alias, (int16_t)type, (int16_t)len, host_buf.list };
    return &host_buf.h;
}

static struct wservent *serv_out(struct servent *s) {
    memset(&serv_buf, 0, sizeof serv_buf);
    snprintf(serv_buf.name, sizeof serv_buf.name, "%s", s->s_name);
    snprintf(serv_buf.proto, sizeof serv_buf.proto, "%s", s->s_proto);
    for (int i = 0; s->s_aliases && s->s_aliases[i] && i < 8; i++) { snprintf(serv_buf.aliases[i], 64, "%s", s->s_aliases[i]); serv_buf.alias[i] = serv_buf.aliases[i]; }
    serv_buf.s = (struct wservent){ serv_buf.name, serv_buf.alias, serv_buf.proto, (int16_t)s->s_port };
    return &serv_buf.s;
}
static struct wservent *WINAPI ws_getservbyname(const char *name, const char *proto) {
    if (ws2_need_startup()) return NULL;
    if (!name) { ws2_fail(WSAEFAULT); return NULL; }
    struct servent se, *r; char buf[1024];
    if (getservbyname_r(name, proto, &se, buf, sizeof buf, &r) || !r) { ws2_fail(WSANO_DATA); return NULL; }
    return serv_out(r);
}
static struct wservent *WINAPI ws_getservbyport(int port, const char *proto) {
    if (ws2_need_startup()) return NULL;
    struct servent se, *r; char buf[1024];
    if (getservbyport_r(port, proto, &se, buf, sizeof buf, &r) || !r) { ws2_fail(WSANO_DATA); return NULL; }
    return serv_out(r);
}

static struct wprotoent *proto_out(struct protoent *p) {
    memset(&proto_buf, 0, sizeof proto_buf);
    snprintf(proto_buf.name, sizeof proto_buf.name, "%s", p->p_name);
    for (int i = 0; p->p_aliases && p->p_aliases[i] && i < 8; i++) { snprintf(proto_buf.aliases[i], 64, "%s", p->p_aliases[i]); proto_buf.alias[i] = proto_buf.aliases[i]; }
    proto_buf.p = (struct wprotoent){ proto_buf.name, proto_buf.alias, (int16_t)p->p_proto };
    return &proto_buf.p;
}
static struct wprotoent *WINAPI ws_getprotobyname(const char *name) {
    if (ws2_need_startup()) return NULL;
    struct protoent pe, *r; char buf[1024];
    if (!name || getprotobyname_r(name, &pe, buf, sizeof buf, &r) || !r) { ws2_fail(WSANO_DATA); return NULL; }
    return proto_out(r);
}
static struct wprotoent *WINAPI ws_getprotobynumber(int n) {
    if (ws2_need_startup()) return NULL;
    struct protoent pe, *r; char buf[1024];
    if (getprotobynumber_r(n, &pe, buf, sizeof buf, &r) || !r) { ws2_fail(WSANO_DATA); return NULL; }
    return proto_out(r);
}

/* ---------- WSAAddressToString / WSAStringToAddress ---------- */

static int addr_text(const void *sa, DWORD len, char *out) {
    struct sockaddr_storage a; socklen_t l;
    int e = ws2_sa_in(sa, (int)len, &a, &l);
    if (e) return e;
    char ip[INET6_ADDRSTRLEN];
    if (a.ss_family == AF_INET) {
        struct sockaddr_in *s = (void *)&a; inet_ntop(AF_INET, &s->sin_addr, ip, sizeof ip);
        if (s->sin_port) sprintf(out, "%s:%u", ip, ntohs(s->sin_port)); else strcpy(out, ip);
    }
    else if (a.ss_family == AF_INET6) {
        struct sockaddr_in6 *s = (void *)&a; inet_ntop(AF_INET6, &s->sin6_addr, ip, sizeof ip);
        char scope[16] = ""; if (s->sin6_scope_id) sprintf(scope, "%%%u", s->sin6_scope_id);
        if (s->sin6_port) sprintf(out, "[%s%s]:%u", ip, scope, ntohs(s->sin6_port)); else sprintf(out, "%s%s", ip, scope);
    }
    else return WSAEINVAL;
    return 0;
}
static int WINAPI WSAAddressToStringA(const void *sa, DWORD len, void *info, char *buf, DWORD *buflen) {
    char t[80]; int e = addr_text(sa, len, t);
    if (e) return ws2_fail(e);
    if (!buflen) return ws2_fail(WSAEFAULT);
    DWORD need = (DWORD)strlen(t) + 1;
    if (!buf || *buflen < need) { *buflen = need; return ws2_fail(WSAEFAULT); }
    memcpy(buf, t, need); *buflen = need;
    return 0;
}
static int WINAPI WSAAddressToStringW(const void *sa, DWORD len, void *info, WCHAR *buf, DWORD *buflen) {
    char t[80]; int e = addr_text(sa, len, t);
    if (e) return ws2_fail(e);
    if (!buflen) return ws2_fail(WSAEFAULT);
    DWORD need = (DWORD)strlen(t) + 1;
    if (!buf || *buflen < need) { *buflen = need; return ws2_fail(WSAEFAULT); }
    for (DWORD i = 0; i < need; i++) buf[i] = (WCHAR)(unsigned char)t[i];
    *buflen = need;
    return 0;
}

static int parse_port(const char *p, uint16_t *port) {
    char *end; unsigned long v = strtoul(p, &end, 10);
    if (end == p || *end || v > 65535) return 0;
    *port = htons((uint16_t)v); return 1;
}
static int text_addr(const char *s, int family, void *out, int *len) {
    struct sockaddr_storage a = { 0 }; char buf[128];
    if (!s || !len) return WSAEINVAL;
    snprintf(buf, sizeof buf, "%s", s);
    int f = ws2_family_in(family);
    if (f == AF_INET || (f == AF_UNSPEC && !strchr(buf, '['))) {
        struct sockaddr_in *v = (void *)&a; char *c = strchr(buf, ':');
        if (c) { *c = 0; if (!parse_port(c + 1, &v->sin_port)) return WSAEINVAL; }
        if (inet_pton(AF_INET, buf, &v->sin_addr) == 1) { v->sin_family = AF_INET; goto done; }
        if (f == AF_INET || c) return WSAEINVAL;
        snprintf(buf, sizeof buf, "%s", s);
    }
    if (f == AF_INET6 || f == AF_UNSPEC) {
        struct sockaddr_in6 *v = (void *)&a; char *host = buf;
        if (*buf == '[') {
            char *end = strchr(buf, ']');
            if (!end) return WSAEINVAL;
            *end = 0; host = buf + 1;
            if (end[1] == ':') { if (!parse_port(end + 2, &v->sin6_port)) return WSAEINVAL; }
            else if (end[1]) return WSAEINVAL;
        }
        char *pct = strchr(host, '%');
        if (pct) { *pct = 0; char *e; v->sin6_scope_id = (uint32_t)strtoul(pct + 1, &e, 10); if (*e || e == pct + 1) return WSAEINVAL; }
        if (inet_pton(AF_INET6, host, &v->sin6_addr) != 1) return WSAEINVAL;
        v->sin6_family = AF_INET6; goto done;
    }
    return WSAEINVAL;
done:;
    int room = *len, e = ws2_sa_out((struct sockaddr *)&a, a.ss_family == AF_INET ? 16 : 28, out, &room);
    if (e) { *len = (int)ws2_sa_wlen((struct sockaddr *)&a); return WSAEFAULT; }
    *len = room;
    return 0;
}
static int WINAPI WSAStringToAddressA(const char *s, int family, void *info, void *out, int *len) {
    if (ws2_need_startup()) return SOCKET_ERROR;
    int e = text_addr(s, family, out, len);
    return e ? ws2_fail(e) : 0;
}
static int WINAPI WSAStringToAddressW(const WCHAR *s, int family, void *info, void *out, int *len) {
    if (ws2_need_startup()) return SOCKET_ERROR;
    char *u = s ? mnw_w_to_utf8(s, -1, NULL) : NULL;
    int e = text_addr(u, family, out, len);
    free(u);
    return e ? ws2_fail(e) : 0;
}

const struct mnw_export mnw_ws2_names[] = {
    EXPORT("inet_addr", ws_inet_addr), EXPORT("#11", ws_inet_addr), EXPORT("inet_ntoa", ws_inet_ntoa), EXPORT("#12", ws_inet_ntoa),
    EXPORT("gethostbyaddr", ws_gethostbyaddr), EXPORT("#51", ws_gethostbyaddr), EXPORT("gethostbyname", ws_gethostbyname), EXPORT("#52", ws_gethostbyname),
    EXPORT("getprotobyname", ws_getprotobyname), EXPORT("#53", ws_getprotobyname), EXPORT("getprotobynumber", ws_getprotobynumber), EXPORT("#54", ws_getprotobynumber),
    EXPORT("getservbyname", ws_getservbyname), EXPORT("#55", ws_getservbyname), EXPORT("getservbyport", ws_getservbyport), EXPORT("#56", ws_getservbyport),
    EXPORT("gethostname", ws_gethostname), EXPORT("#57", ws_gethostname), EXPORT("GetHostNameW", GetHostNameW),
    EXPORT("inet_pton", ws_inet_pton), EXPORT("InetPtonA", ws_inet_pton), EXPORT("InetPtonW", InetPtonW),
    EXPORT("inet_ntop", ws_inet_ntop), EXPORT("InetNtopA", ws_inet_ntop), EXPORT("InetNtopW", InetNtopW),
    EXPORT("getaddrinfo", ws_getaddrinfo), EXPORT("GetAddrInfoA", ws_getaddrinfo), EXPORT("GetAddrInfoW", GetAddrInfoW),
    EXPORT("freeaddrinfo", ws_freeaddrinfo), EXPORT("FreeAddrInfoA", ws_freeaddrinfo), EXPORT("FreeAddrInfoW", ws_freeaddrinfo),
    EXPORT("GetAddrInfoExW", GetAddrInfoExW), EXPORT("FreeAddrInfoExW", FreeAddrInfoExW), EXPORT("GetAddrInfoExCancel", GetAddrInfoExCancel),
    EXPORT("GetAddrInfoExOverlappedResult", GetAddrInfoExOverlappedResult),
    EXPORT("getnameinfo", ws_getnameinfo), EXPORT("GetNameInfoA", ws_getnameinfo), EXPORT("GetNameInfoW", GetNameInfoW),
    EXPORT("WSAAddressToStringA", WSAAddressToStringA), EXPORT("WSAAddressToStringW", WSAAddressToStringW),
    EXPORT("WSAStringToAddressA", WSAStringToAddressA), EXPORT("WSAStringToAddressW", WSAStringToAddressW),
    { NULL, NULL } };
