/* iphlpapi.dll on Mercury: network interfaces, their addresses and routes, from Mercury's getifaddrs, /sys/class/net
   and /proc/net, laid out as Windows' IP Helper structures. An interface's LUID carries its Mercury index and
   Windows interface type, and its GUID is made from its index and name, so the same interface always maps to the
   same values. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <netpacket/packet.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "ws2.h"

#define NO_ERROR 0
#define ERROR_NO_DATA 232
#define ERROR_NOT_FOUND 1168
#define ERROR_NOT_SUPPORTED 50
#define ERROR_NETWORK_UNREACHABLE 1231
#define ERROR_INVALID_NAME 123

/* ---------- interfaces ---------- */

static unsigned sys_num(const char *ifname, const char *file, unsigned dflt) {
    char p[160]; snprintf(p, sizeof p, "/sys/class/net/%.16s/%.64s", ifname, file);
    FILE *f = fopen(p, "r"); long v; int ok = f && fscanf(f, "%ld", &v) == 1;
    if (f) fclose(f);
    return ok && v >= 0 ? (unsigned)v : dflt;
}
static int sys_has(const char *ifname, const char *what) {
    char p[160]; snprintf(p, sizeof p, "/sys/class/net/%.16s/%.64s", ifname, what);
    return access(p, F_OK) == 0;
}
/* Windows IFTYPE: 6 ethernet, 24 loopback, 71 802.11, 131 tunnel, 1 other */
static unsigned if_type(const char *ifname) {
    unsigned t = sys_num(ifname, "type", 0);
    if (t == 772) return 24;
    if (t == 1) return sys_has(ifname, "wireless") || sys_has(ifname, "phy80211") ? 71 : 6;
    if (t == 768 || t == 769 || t == 776 || t == 778 || t == 65534) return 131;
    return 1;
}
static uint64_t luid_of(unsigned index, const char *ifname) { return (uint64_t)if_type(ifname) << 48 | (uint64_t)(index & 0xFFFFFF) << 24; }
static unsigned luid_index(uint64_t luid) { return (unsigned)(luid >> 24) & 0xFFFFFF; }

struct guid { uint32_t a; uint16_t b, c; uint8_t d[8]; };
static struct guid guid_of(unsigned index, const char *name) {
    struct guid g = { index, 0x4D65, 0x7263 /* "Merc" */, { 0 } };
    size_t l = strlen(name); memcpy(g.d, name, l < 8 ? l : 8);
    return g;
}
static void guid_text(const struct guid *g, char *out) {
    sprintf(out, "{%08X-%04X-%04X-%02X%02X-%02X%02X%02X%02X%02X%02X}", g->a, g->b, g->c,
            g->d[0], g->d[1], g->d[2], g->d[3], g->d[4], g->d[5], g->d[6], g->d[7]);
}

static uint8_t prefix_len(const struct sockaddr *mask) {
    if (!mask) return 0;
    const uint8_t *b; int n;
    if (mask->sa_family == AF_INET) { b = (const uint8_t *)&((const struct sockaddr_in *)mask)->sin_addr; n = 4; }
    else if (mask->sa_family == AF_INET6) { b = (const uint8_t *)&((const struct sockaddr_in6 *)mask)->sin6_addr; n = 16; }
    else return 0;
    int bits = 0; for (int i = 0; i < n; i++) bits += __builtin_popcount(b[i]);
    return (uint8_t)bits;
}

static int wfamily_match(unsigned wf, int af) {
    return wf == WAF_UNSPEC ? af == AF_INET || af == AF_INET6 : ws2_family_in((int)wf) == af;
}

/* ---------- /etc/resolv.conf and /proc/net ---------- */

static int dns_servers(struct sockaddr_storage *out, int max, char *suffix, size_t slen) {
    FILE *f = fopen("/etc/resolv.conf", "r"); int n = 0; char line[512];
    if (suffix) *suffix = 0;
    if (!f) return 0;
    while (fgets(line, sizeof line, f)) {
        char word[32], val[256];
        if (sscanf(line, "%31s %255s", word, val) != 2) continue;
        if (!strcmp(word, "nameserver") && n < max) {
            memset(&out[n], 0, sizeof *out);
            struct sockaddr_in *v4 = (void *)&out[n]; struct sockaddr_in6 *v6 = (void *)&out[n];
            char *pct = strchr(val, '%'); if (pct) *pct = 0;
            if (inet_pton(AF_INET, val, &v4->sin_addr) == 1) { v4->sin_family = AF_INET; n++; }
            else if (inet_pton(AF_INET6, val, &v6->sin6_addr) == 1) { v6->sin6_family = AF_INET6; if (pct) v6->sin6_scope_id = if_nametoindex(pct + 1); n++; }
        }
        else if ((!strcmp(word, "search") || !strcmp(word, "domain")) && suffix && !*suffix) snprintf(suffix, slen, "%s", val);
    }
    fclose(f);
    return n;
}

struct route { char ifname[IFNAMSIZ]; int family; uint8_t dst[16], gw[16]; int plen; unsigned metric; };
static int read_routes(struct route **out) {
    int n = 0, cap = 16; struct route *r = malloc(sizeof *r * (size_t)cap); char line[512];
    FILE *f = fopen("/proc/net/route", "r");
    if (f) {
        if (!fgets(line, sizeof line, f)) line[0] = 0;
        while (fgets(line, sizeof line, f)) {
            char ifn[IFNAMSIZ + 1]; unsigned dst, gw, flags, refc, use, metric, mask;
            if (sscanf(line, "%16s %x %x %x %u %u %u %x", ifn, &dst, &gw, &flags, &refc, &use, &metric, &mask) != 8 || !(flags & 1)) continue;
            if (n == cap) r = realloc(r, sizeof *r * (size_t)(cap *= 2));
            memset(&r[n], 0, sizeof *r); snprintf(r[n].ifname, IFNAMSIZ, "%.15s", ifn); r[n].family = AF_INET;
            memcpy(r[n].dst, &dst, 4); memcpy(r[n].gw, &gw, 4); r[n].plen = __builtin_popcount(mask); r[n].metric = metric; n++;
        }
        fclose(f);
    }
    if ((f = fopen("/proc/net/ipv6_route", "r"))) {
        while (fgets(line, sizeof line, f)) {
            char d[33], s[33], g[33], ifn[IFNAMSIZ + 1]; unsigned dl, sl, metric, refc, use, flags;
            if (sscanf(line, "%32s %x %32s %x %32s %x %x %x %x %16s", d, &dl, s, &sl, g, &metric, &refc, &use, &flags, ifn) != 10 || !(flags & 1)) continue;
            if (flags & 0x200) continue;   /* RTF_REJECT */
            if (n == cap) r = realloc(r, sizeof *r * (size_t)(cap *= 2));
            memset(&r[n], 0, sizeof *r); snprintf(r[n].ifname, IFNAMSIZ, "%.15s", ifn); r[n].family = AF_INET6;
            for (int i = 0; i < 16; i++) { unsigned b; sscanf(d + 2 * i, "%2x", &b); r[n].dst[i] = (uint8_t)b; sscanf(g + 2 * i, "%2x", &b); r[n].gw[i] = (uint8_t)b; }
            r[n].plen = (int)dl; r[n].metric = metric; n++;
        }
        fclose(f);
    }
    *out = r;
    return n;
}
static int prefix_match(const uint8_t *a, const uint8_t *b, int bits) {
    for (int i = 0; bits > 0; i++, bits -= 8) {
        uint8_t m = bits >= 8 ? 0xFF : (uint8_t)(0xFF << (8 - bits));
        if ((a[i] & m) != (b[i] & m)) return 0;
    }
    return 1;
}

/* ---------- GetAdaptersAddresses ---------- */

/* Layout sizes and offsets of Windows' x64 structures */
#define AA_SIZE 448
#define UA_SIZE 64
#define XA_SIZE 32       /* anycast, multicast, DNS server and gateway entries */
#define PA_SIZE 40

struct arena { char *base; size_t used, cap; };
static char *take(struct arena *a, size_t n, size_t align) {
    a->used = (a->used + align - 1) & ~(align - 1);
    char *p = a->base && a->used + n <= a->cap ? a->base + a->used : NULL;
    if (p) memset(p, 0, n);
    a->used += n;
    return p;
}
#define P8(p, off) (*(void **)((p) + (off)))
#define U32(p, off) (*(uint32_t *)((p) + (off)))
#define U64(p, off) (*(uint64_t *)((p) + (off)))

static char *sockaddr_copy(struct arena *a, const struct sockaddr *sa, int *len) {
    int room = (int)ws2_sa_wlen(sa); char *p = take(a, (size_t)room, 8);
    *len = room;
    if (p) ws2_sa_out(sa, sa->sa_family == AF_INET ? sizeof(struct sockaddr_in) : sizeof(struct sockaddr_in6), p, len);
    return p;
}
static WCHAR *wstr(struct arena *a, const char *s) {
    size_t n; WCHAR *w = mnw_utf8_to_w(s, -1, &n); char *p = take(a, (n + 1) * 2, 2);
    if (p) memcpy(p, w, (n + 1) * 2);
    free(w); return (WCHAR *)p;
}
/* a SOCKET_ADDRESS { LPSOCKADDR, INT } at p+off */
static void sock_address(struct arena *a, char *p, size_t off, const struct sockaddr *sa) {
    int len; char *s = sockaddr_copy(a, sa, &len);
    if (p) { P8(p, off) = s; U32(p, off + 8) = (uint32_t)len; }
}

static size_t fill_adapters(struct arena *a, unsigned wfamily, unsigned flags, struct ifaddrs *ifs) {
    struct sockaddr_storage dns[8]; char suffix[256];
    int ndns = flags & 8 ? 0 : dns_servers(dns, 8, suffix, sizeof suffix);
    if (flags & 8) dns_servers(dns, 0, suffix, sizeof suffix);
    struct route *routes = NULL; int nroutes = flags & 0x80 ? read_routes(&routes) : 0;
    char *prev = NULL; size_t count = 0;
    for (struct ifaddrs *i = ifs; i; i = i->ifa_next) {
        if (!i->ifa_addr || i->ifa_addr->sa_family != AF_PACKET) continue;
        const char *name = i->ifa_name; unsigned index = if_nametoindex(name), type = if_type(name);
        if (!index) continue;
        int has4 = 0, has6 = 0;
        for (struct ifaddrs *j = ifs; j; j = j->ifa_next) if (j->ifa_addr && !strcmp(j->ifa_name, name)) {
            if (j->ifa_addr->sa_family == AF_INET) has4 = 1;
            if (j->ifa_addr->sa_family == AF_INET6) has6 = 1;
        }
        char *p = take(a, AA_SIZE, 8);
        if (prev) P8(prev, 8) = p;
        prev = p; count++;
        struct guid g = guid_of(index, name); char gtext[40]; guid_text(&g, gtext);
        char *an = take(a, strlen(gtext) + 1, 1); if (an) strcpy(an, gtext);
        const struct sockaddr_ll *ll = (const struct sockaddr_ll *)i->ifa_addr;
        char drv[256] = "", link[160]; snprintf(link, sizeof link, "/sys/class/net/%s/device/driver", name);
        ssize_t dl = readlink(link, drv, sizeof drv - 1); if (dl > 0) { drv[dl] = 0; } else drv[0] = 0;
        const char *base = strrchr(drv, '/'); base = base ? base + 1 : drv;
        char desc[300];
        if (type == 24) snprintf(desc, sizeof desc, "Software Loopback Interface %u", index);
        else snprintf(desc, sizeof desc, "%s", *base ? base : name);
        WCHAR *wsuffix = wstr(a, type == 24 ? "" : suffix), *wdesc = wstr(a, desc), *wname = flags & 0x20 ? NULL : wstr(a, name);
        int up = (i->ifa_flags & IFF_UP) && (i->ifa_flags & IFF_RUNNING);
        if (p) {
            U32(p, 0) = AA_SIZE; U32(p, 4) = has4 ? index : 0;
            P8(p, 16) = an; P8(p, 56) = wsuffix; P8(p, 64) = wdesc; P8(p, 72) = wname;
            size_t ml = ll->sll_halen > 8 ? 8 : ll->sll_halen;
            memcpy(p + 80, ll->sll_addr, ml); U32(p, 88) = type == 24 ? 0 : (uint32_t)ml;
            U32(p, 92) = (type != 24 ? 1 : 0) /* DdnsEnabled */ | (has4 ? 0x100 : 0) /* Ipv4Enabled */ | (has6 ? 0x80 : 0) /* Ipv6Enabled */;
            U32(p, 96) = sys_num(name, "mtu", 1500); U32(p, 100) = type; U32(p, 104) = up ? 1 : 2;
            U32(p, 108) = has6 ? index : 0;
            for (int z = 0; z < 16; z++) U32(p, 112 + 4 * z) = z == 1 || z == 2 ? index : z ? 1 : 0;
            unsigned mbps = sys_num(name, "speed", 0);
            uint64_t speed = type == 24 ? 1073741824ULL : mbps ? (uint64_t)mbps * 1000000 : 0;
            U64(p, 184) = speed; U64(p, 192) = speed;
            U32(p, 216) = type == 24 ? 75 : 25; U32(p, 220) = type == 24 ? 75 : 25;
            U64(p, 224) = luid_of(index, name);
            U32(p, 248) = 1;   /* CompartmentId */
            U32(p, 268) = 1;   /* NET_IF_CONNECTION_DEDICATED */
        }
        char *last = NULL;
        if (!(flags & 1)) for (struct ifaddrs *j = ifs; j; j = j->ifa_next) {
            if (!j->ifa_addr || strcmp(j->ifa_name, name) || !wfamily_match(wfamily, j->ifa_addr->sa_family)) continue;
            char *u = take(a, UA_SIZE, 8);
            if (last) P8(last, 8) = u; else if (p) P8(p, 24) = u;
            last = u;
            int v6 = j->ifa_addr->sa_family == AF_INET6;
            const uint8_t *ab = v6 ? ((const struct sockaddr_in6 *)j->ifa_addr)->sin6_addr.s6_addr : (const uint8_t *)&((const struct sockaddr_in *)j->ifa_addr)->sin_addr;
            int linklocal = v6 && ab[0] == 0xFE && (ab[1] & 0xC0) == 0x80;
            sock_address(a, u, 16, j->ifa_addr);
            if (u) {
                U32(u, 0) = UA_SIZE; U32(u, 4) = type == 24 || linklocal ? 0 : 1;   /* IP_ADAPTER_ADDRESS_DNS_ELIGIBLE */
                U32(u, 32) = type == 24 || linklocal ? 2 : 0; U32(u, 36) = type == 24 ? 2 : linklocal ? 4 : 0;   /* prefix and suffix origin */
                U32(u, 40) = 4;   /* IpDadStatePreferred */
                U32(u, 44) = U32(u, 48) = U32(u, 52) = 0xFFFFFFFF;
                *(uint8_t *)(u + 56) = prefix_len(j->ifa_netmask);
            }
        }
        if (!(flags & 8) && type != 24 && up) {
            last = NULL;
            for (int d = 0; d < ndns; d++) {
                if (!wfamily_match(wfamily, dns[d].ss_family)) continue;
                char *e = take(a, XA_SIZE, 8);
                if (last) P8(last, 8) = e; else if (p) P8(p, 48) = e;
                last = e; if (e) U32(e, 0) = XA_SIZE;
                sock_address(a, e, 16, (struct sockaddr *)&dns[d]);
            }
        }
        if (flags & 0x10) {
            last = NULL;
            for (struct ifaddrs *j = ifs; j; j = j->ifa_next) {
                if (!j->ifa_addr || !j->ifa_netmask || strcmp(j->ifa_name, name) || !wfamily_match(wfamily, j->ifa_addr->sa_family)) continue;
                struct sockaddr_storage net; int plen = prefix_len(j->ifa_netmask);
                memcpy(&net, j->ifa_addr, j->ifa_addr->sa_family == AF_INET ? sizeof(struct sockaddr_in) : sizeof(struct sockaddr_in6));
                uint8_t *nb = net.ss_family == AF_INET ? (uint8_t *)&((struct sockaddr_in *)&net)->sin_addr : ((struct sockaddr_in6 *)&net)->sin6_addr.s6_addr;
                const uint8_t *mb = net.ss_family == AF_INET ? (const uint8_t *)&((const struct sockaddr_in *)j->ifa_netmask)->sin_addr : ((const struct sockaddr_in6 *)j->ifa_netmask)->sin6_addr.s6_addr;
                for (int b = 0; b < (net.ss_family == AF_INET ? 4 : 16); b++) nb[b] &= mb[b];
                char *e = take(a, PA_SIZE, 8);
                if (last) P8(last, 8) = e; else if (p) P8(p, 176) = e;
                last = e; if (e) { U32(e, 0) = PA_SIZE; U32(e, 32) = (uint32_t)plen; }
                sock_address(a, e, 16, (struct sockaddr *)&net);
            }
        }
        if (flags & 0x80) {
            last = NULL;
            for (int r = 0; r < nroutes; r++) {
                if (strcmp(routes[r].ifname, name) || routes[r].plen || !wfamily_match(wfamily, routes[r].family)) continue;
                struct sockaddr_storage gw = { 0 };
                if (routes[r].family == AF_INET) { struct sockaddr_in *s = (void *)&gw; s->sin_family = AF_INET; memcpy(&s->sin_addr, routes[r].gw, 4); if (!s->sin_addr.s_addr) continue; }
                else { struct sockaddr_in6 *s = (void *)&gw; s->sin6_family = AF_INET6; memcpy(&s->sin6_addr, routes[r].gw, 16); s->sin6_scope_id = index; if (IN6_IS_ADDR_UNSPECIFIED(&s->sin6_addr)) continue; }
                char *e = take(a, XA_SIZE, 8);
                if (last) P8(last, 8) = e; else if (p) P8(p, 208) = e;
                last = e; if (e) U32(e, 0) = XA_SIZE;
                sock_address(a, e, 16, (struct sockaddr *)&gw);
            }
        }
    }
    free(routes);
    return count;
}

static DWORD WINAPI GetAdaptersAddresses(DWORD family, DWORD flags, void *reserved, void *buf, DWORD *size) {
    if (!size || reserved) return ERROR_INVALID_PARAMETER;
    if (family != WAF_UNSPEC && family != WAF_INET && family != WAF_INET6) return ERROR_INVALID_PARAMETER;
    struct ifaddrs *ifs;
    if (getifaddrs(&ifs)) return ERROR_NOT_ENOUGH_MEMORY;
    struct arena a = { NULL, 0, 0 };
    size_t count = fill_adapters(&a, family, flags, ifs);
    if (!count) { freeifaddrs(ifs); return ERROR_NO_DATA; }
    if (!buf || *size < a.used) { *size = (DWORD)a.used; freeifaddrs(ifs); return ERROR_BUFFER_OVERFLOW; }
    a = (struct arena){ buf, 0, *size };
    fill_adapters(&a, family, flags, ifs);
    freeifaddrs(ifs);
    return NO_ERROR;
}

/* ---------- interface names, indexes, LUIDs and GUIDs ---------- */

static unsigned WINAPI ip_if_nametoindex(const char *name) { return name ? if_nametoindex(name) : 0; }
static char *WINAPI ip_if_indextoname(unsigned index, char *name) { return name && if_indextoname(index, name) ? name : NULL; }

static DWORD WINAPI ConvertInterfaceIndexToLuid(unsigned index, uint64_t *luid) {
    char n[IF_NAMESIZE];
    if (!luid) return ERROR_INVALID_PARAMETER;
    if (!if_indextoname(index, n)) { *luid = 0; return ERROR_FILE_NOT_FOUND; }
    *luid = luid_of(index, n); return NO_ERROR;
}
static DWORD WINAPI ConvertInterfaceLuidToIndex(const uint64_t *luid, unsigned *index) {
    char n[IF_NAMESIZE];
    if (!luid || !index) return ERROR_INVALID_PARAMETER;
    unsigned i = luid_index(*luid);
    if (!if_indextoname(i, n) || luid_of(i, n) != *luid) { *index = 0; return ERROR_FILE_NOT_FOUND; }
    *index = i; return NO_ERROR;
}
static DWORD WINAPI ConvertInterfaceLuidToNameW(const uint64_t *luid, WCHAR *out, size_t len) {
    char n[IF_NAMESIZE];
    if (!luid || !out) return ERROR_INVALID_PARAMETER;
    unsigned i = luid_index(*luid);
    if (!if_indextoname(i, n) || luid_of(i, n) != *luid) return ERROR_INVALID_PARAMETER;
    size_t l = strlen(n);
    if (l >= len) return ERROR_NOT_ENOUGH_MEMORY;
    for (size_t k = 0; k <= l; k++) out[k] = (WCHAR)(unsigned char)n[k];
    return NO_ERROR;
}
static DWORD WINAPI ConvertInterfaceLuidToNameA(const uint64_t *luid, char *out, size_t len) {
    char n[IF_NAMESIZE];
    if (!luid || !out) return ERROR_INVALID_PARAMETER;
    unsigned i = luid_index(*luid);
    if (!if_indextoname(i, n) || luid_of(i, n) != *luid) return ERROR_INVALID_PARAMETER;
    if (strlen(n) >= len) return ERROR_NOT_ENOUGH_MEMORY;
    strcpy(out, n); return NO_ERROR;
}
static DWORD WINAPI ConvertInterfaceNameToLuidA(const char *name, uint64_t *luid) {
    if (!name || !luid) return ERROR_INVALID_PARAMETER;
    unsigned i = if_nametoindex(name);
    if (!i) { *luid = 0; return ERROR_INVALID_NAME; }
    *luid = luid_of(i, name); return NO_ERROR;
}
static DWORD WINAPI ConvertInterfaceNameToLuidW(const WCHAR *name, uint64_t *luid) {
    if (!name || !luid) return ERROR_INVALID_PARAMETER;
    char *u = mnw_w_to_utf8(name, -1, NULL); DWORD r = ConvertInterfaceNameToLuidA(u, luid); free(u); return r;
}
static DWORD WINAPI ConvertInterfaceLuidToGuid(const uint64_t *luid, struct guid *g) {
    char n[IF_NAMESIZE];
    if (!luid || !g) return ERROR_INVALID_PARAMETER;
    unsigned i = luid_index(*luid);
    if (!if_indextoname(i, n) || luid_of(i, n) != *luid) { memset(g, 0, sizeof *g); return ERROR_INVALID_PARAMETER; }
    *g = guid_of(i, n); return NO_ERROR;
}

/* ---------- address tables and routes ---------- */

/* SOCKADDR_INET: Windows' sockaddr_in or sockaddr_in6 in 28 bytes */
static void sockaddr_inet(void *out, const struct sockaddr *sa) {
    int len = 28; memset(out, 0, 28);
    ws2_sa_out(sa, sa->sa_family == AF_INET ? sizeof(struct sockaddr_in) : sizeof(struct sockaddr_in6), out, &len);
}

#define UROW 80
static DWORD WINAPI GetUnicastIpAddressTable(DWORD family, void **table) {
    if (!table) return ERROR_INVALID_PARAMETER;
    if (family != WAF_UNSPEC && family != WAF_INET && family != WAF_INET6) return ERROR_INVALID_PARAMETER;
    struct ifaddrs *ifs;
    if (getifaddrs(&ifs)) return ERROR_NOT_ENOUGH_MEMORY;
    size_t n = 0;
    for (struct ifaddrs *i = ifs; i; i = i->ifa_next) if (i->ifa_addr && wfamily_match(family, i->ifa_addr->sa_family)) n++;
    char *t = calloc(1, 8 + n * UROW);
    size_t k = 0;
    for (struct ifaddrs *i = ifs; i; i = i->ifa_next) {
        if (!i->ifa_addr || !wfamily_match(family, i->ifa_addr->sa_family)) continue;
        char *r = t + 8 + k++ * UROW; unsigned index = if_nametoindex(i->ifa_name), type = if_type(i->ifa_name);
        sockaddr_inet(r, i->ifa_addr);
        int v6 = i->ifa_addr->sa_family == AF_INET6;
        const uint8_t *ab = v6 ? ((const struct sockaddr_in6 *)i->ifa_addr)->sin6_addr.s6_addr : NULL;
        int linklocal = ab && ab[0] == 0xFE && (ab[1] & 0xC0) == 0x80;
        U64(r, 32) = luid_of(index, i->ifa_name); U32(r, 40) = index;
        U32(r, 44) = type == 24 || linklocal ? 2 : 0; U32(r, 48) = type == 24 ? 2 : linklocal ? 4 : 0;
        U32(r, 52) = U32(r, 56) = 0xFFFFFFFF;
        *(uint8_t *)(r + 60) = prefix_len(i->ifa_netmask);
        U32(r, 64) = 4;
        U32(r, 68) = linklocal ? index : 0;
    }
    U32(t, 0) = (uint32_t)n;
    freeifaddrs(ifs);
    *table = t;
    return n ? NO_ERROR : ERROR_NOT_FOUND;
}
static void WINAPI FreeMibTable(void *t) { free(t); }

/* The source address Mercury would use to reach dest, found the way the system decides it: by connecting a UDP socket. */
static int best_source(const struct sockaddr_storage *dest, socklen_t dl, struct sockaddr_storage *src, socklen_t *sl) {
    int fd = socket(dest->ss_family, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return -1;
    struct sockaddr_storage d = *dest;
    if (d.ss_family == AF_INET && !((struct sockaddr_in *)&d)->sin_port) ((struct sockaddr_in *)&d)->sin_port = htons(9);
    if (d.ss_family == AF_INET6 && !((struct sockaddr_in6 *)&d)->sin6_port) ((struct sockaddr_in6 *)&d)->sin6_port = htons(9);
    int r = connect(fd, (struct sockaddr *)&d, dl) || getsockname(fd, (struct sockaddr *)src, sl);
    close(fd);
    return r ? -1 : 0;
}
static unsigned index_of_address(const struct sockaddr_storage *a) {
    struct ifaddrs *ifs; unsigned idx = 0;
    if (getifaddrs(&ifs)) return 0;
    for (struct ifaddrs *i = ifs; i && !idx; i = i->ifa_next) {
        if (!i->ifa_addr || i->ifa_addr->sa_family != a->ss_family) continue;
        if (a->ss_family == AF_INET && ((struct sockaddr_in *)i->ifa_addr)->sin_addr.s_addr == ((const struct sockaddr_in *)a)->sin_addr.s_addr) idx = if_nametoindex(i->ifa_name);
        if (a->ss_family == AF_INET6 && !memcmp(&((struct sockaddr_in6 *)i->ifa_addr)->sin6_addr, &((const struct sockaddr_in6 *)a)->sin6_addr, 16)) idx = if_nametoindex(i->ifa_name);
    }
    freeifaddrs(ifs);
    return idx;
}

static DWORD WINAPI GetBestInterface(uint32_t dest, DWORD *index) {
    if (!index) return ERROR_INVALID_PARAMETER;
    struct sockaddr_storage d = { 0 }, s; socklen_t sl = sizeof s;
    struct sockaddr_in *v = (void *)&d; v->sin_family = AF_INET; v->sin_addr.s_addr = dest;
    if (best_source(&d, sizeof *v, &s, &sl)) return ERROR_NETWORK_UNREACHABLE;
    unsigned i = index_of_address(&s);
    if (!i && ((uint8_t *)&dest)[0] == 127) i = if_nametoindex("lo");
    if (!i) return ERROR_NETWORK_UNREACHABLE;
    *index = i; return NO_ERROR;
}

#define ROW2 104
static DWORD WINAPI GetBestRoute2(const uint64_t *luid, unsigned ifindex, const void *source, const void *dest, unsigned options, char *row, void *best_src) {
    if (!dest || !row || !best_src) return ERROR_INVALID_PARAMETER;
    struct sockaddr_storage d, s; socklen_t dl, sl = sizeof s;
    if (ws2_sa_in(dest, 28, &d, &dl) || (d.ss_family != AF_INET && d.ss_family != AF_INET6)) return ERROR_INVALID_PARAMETER;
    char want_if[IF_NAMESIZE] = "";
    if (luid && *luid) ifindex = luid_index(*luid);
    if (ifindex && !if_indextoname(ifindex, want_if)) return ERROR_FILE_NOT_FOUND;
    if (best_source(&d, dl, &s, &sl)) return ERROR_NETWORK_UNREACHABLE;
    unsigned idx = index_of_address(&s);
    if (ifindex && idx != ifindex) return ERROR_NETWORK_UNREACHABLE;
    char ifname[IF_NAMESIZE] = "";
    if (!idx || !if_indextoname(idx, ifname)) return ERROR_NETWORK_UNREACHABLE;
    const uint8_t *db = d.ss_family == AF_INET ? (const uint8_t *)&((struct sockaddr_in *)&d)->sin_addr : ((struct sockaddr_in6 *)&d)->sin6_addr.s6_addr;
    struct route *routes; int n = read_routes(&routes), best = -1;
    for (int r = 0; r < n; r++) {
        if (routes[r].family != d.ss_family || strcmp(routes[r].ifname, ifname) || !prefix_match(routes[r].dst, db, routes[r].plen)) continue;
        if (best < 0 || routes[r].plen > routes[best].plen || (routes[r].plen == routes[best].plen && routes[r].metric < routes[best].metric)) best = r;
    }
    memset(row, 0, ROW2);
    U64(row, 0) = luid_of(idx, ifname); U32(row, 8) = idx;
    struct sockaddr_storage pfx = { 0 }, hop = { 0 };
    pfx.ss_family = hop.ss_family = d.ss_family;
    int plen = d.ss_family == AF_INET ? 32 : 128;
    if (best >= 0) {
        plen = routes[best].plen;
        if (d.ss_family == AF_INET) { memcpy(&((struct sockaddr_in *)&pfx)->sin_addr, routes[best].dst, 4); memcpy(&((struct sockaddr_in *)&hop)->sin_addr, routes[best].gw, 4); }
        else { memcpy(&((struct sockaddr_in6 *)&pfx)->sin6_addr, routes[best].dst, 16); memcpy(&((struct sockaddr_in6 *)&hop)->sin6_addr, routes[best].gw, 16); }
        U32(row, 84) = routes[best].metric;
    }
    else if (d.ss_family == AF_INET) ((struct sockaddr_in *)&pfx)->sin_addr = ((struct sockaddr_in *)&d)->sin_addr;   /* a host on the interface itself, such as loopback */
    else ((struct sockaddr_in6 *)&pfx)->sin6_addr = ((struct sockaddr_in6 *)&d)->sin6_addr;
    free(routes);
    sockaddr_inet(row + 12, (struct sockaddr *)&pfx); row[40] = (char)plen;
    sockaddr_inet(row + 44, (struct sockaddr *)&hop);
    U32(row, 76) = U32(row, 80) = 0xFFFFFFFF;
    U32(row, 88) = 3;   /* MIB_IPPROTO_NETMGMT */
    row[92] = (char)(if_type(ifname) == 24); row[93] = 1; row[94] = 1; row[95] = 1;
    sockaddr_inet(best_src, (struct sockaddr *)&s);
    return NO_ERROR;
}

/* FIXED_INFO: host and domain names, then the DNS servers as a list of IP_ADDR_STRING */
#define FI_SIZE 600
#define AS_SIZE 48
static DWORD WINAPI GetNetworkParams(char *buf, DWORD *size) {
    if (!size) return ERROR_INVALID_PARAMETER;
    struct sockaddr_storage dns[8]; char suffix[256];
    int n = dns_servers(dns, 8, suffix, sizeof suffix);
    DWORD need = FI_SIZE + (DWORD)(n > 1 ? n - 1 : 0) * AS_SIZE;
    if (!buf || *size < need) { *size = need; return ERROR_BUFFER_OVERFLOW; }
    memset(buf, 0, need);
    char host[256] = ""; gethostname(host, sizeof host); host[131] = 0;
    char *dot = strchr(host, '.');
    if (dot) { *dot = 0; if (!*suffix) snprintf(suffix, sizeof suffix, "%s", dot + 1); }
    snprintf(buf, 132, "%s", host); snprintf(buf + 132, 132, "%.131s", suffix);
    char *list = buf + 272, *prev = NULL;
    for (int i = 0; i < n; i++) {
        char *e = i ? buf + FI_SIZE + (size_t)(i - 1) * AS_SIZE : list;
        if (prev) P8(prev, 0) = e;
        if (dns[i].ss_family == AF_INET) inet_ntop(AF_INET, &((struct sockaddr_in *)&dns[i])->sin_addr, e + 8, 16);
        else inet_ntop(AF_INET6, &((struct sockaddr_in6 *)&dns[i])->sin6_addr, e + 8, 16);   /* Windows' field holds 15 characters */
        prev = e;
    }
    P8(buf, 264) = n ? list : NULL;
    U32(buf, 320) = 1;   /* BROADCAST_NODETYPE */
    return NO_ERROR;
}

const struct mnw_dll mnw_iphlpapi = { "iphlpapi.dll", (const struct mnw_export[]){
    EXPORT("GetAdaptersAddresses", GetAdaptersAddresses), EXPORT("if_nametoindex", ip_if_nametoindex), EXPORT("if_indextoname", ip_if_indextoname),
    EXPORT("ConvertInterfaceIndexToLuid", ConvertInterfaceIndexToLuid), EXPORT("ConvertInterfaceLuidToIndex", ConvertInterfaceLuidToIndex),
    EXPORT("ConvertInterfaceLuidToNameW", ConvertInterfaceLuidToNameW), EXPORT("ConvertInterfaceLuidToNameA", ConvertInterfaceLuidToNameA),
    EXPORT("ConvertInterfaceNameToLuidW", ConvertInterfaceNameToLuidW), EXPORT("ConvertInterfaceNameToLuidA", ConvertInterfaceNameToLuidA),
    EXPORT("ConvertInterfaceLuidToGuid", ConvertInterfaceLuidToGuid),
    EXPORT("GetUnicastIpAddressTable", GetUnicastIpAddressTable), EXPORT("FreeMibTable", FreeMibTable),
    EXPORT("GetBestInterface", GetBestInterface), EXPORT("GetBestRoute2", GetBestRoute2), EXPORT("GetNetworkParams", GetNetworkParams),
    { NULL, NULL } }, NULL };
