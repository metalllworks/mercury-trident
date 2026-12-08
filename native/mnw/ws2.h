/* Shared by ws2_32.c, ws2names.c and ws2iphlp.c: Windows socket numbers and the conversions between Windows'
   and Mercury's socket structures. */
#pragma once
#include <sys/socket.h>
#include <netinet/in.h>
#include "mnw.h"

typedef uint64_t SOCKET;
#define INVALID_SOCKET (~(SOCKET)0)
#define SOCKET_ERROR (-1)

#define WAF_UNSPEC 0
#define WAF_UNIX 1
#define WAF_INET 2
#define WAF_INET6 23

#define WSA_INVALID_HANDLE 6
#define WSA_NOT_ENOUGH_MEMORY 8
#define WSA_INVALID_PARAMETER 87
#define WSA_IO_INCOMPLETE 996
#define WSA_IO_PENDING 997
#define WSAEINTR 10004
#define WSAEBADF 10009
#define WSAEACCES 10013
#define WSAEFAULT 10014
#define WSAEINVAL 10022
#define WSAEMFILE 10024
#define WSAEWOULDBLOCK 10035
#define WSAEINPROGRESS 10036
#define WSAEALREADY 10037
#define WSAENOTSOCK 10038
#define WSAEDESTADDRREQ 10039
#define WSAEMSGSIZE 10040
#define WSAEPROTOTYPE 10041
#define WSAENOPROTOOPT 10042
#define WSAEPROTONOSUPPORT 10043
#define WSAESOCKTNOSUPPORT 10044
#define WSAEOPNOTSUPP 10045
#define WSAEPFNOSUPPORT 10046
#define WSAEAFNOSUPPORT 10047
#define WSAEADDRINUSE 10048
#define WSAEADDRNOTAVAIL 10049
#define WSAENETDOWN 10050
#define WSAENETUNREACH 10051
#define WSAENETRESET 10052
#define WSAECONNABORTED 10053
#define WSAECONNRESET 10054
#define WSAENOBUFS 10055
#define WSAEISCONN 10056
#define WSAENOTCONN 10057
#define WSAESHUTDOWN 10058
#define WSAETOOMANYREFS 10059
#define WSAETIMEDOUT 10060
#define WSAECONNREFUSED 10061
#define WSAELOOP 10062
#define WSAENAMETOOLONG 10063
#define WSAEHOSTDOWN 10064
#define WSAEHOSTUNREACH 10065
#define WSAENOTEMPTY 10066
#define WSAVERNOTSUPPORTED 10092
#define WSANOTINITIALISED 10093
#define WSATYPE_NOT_FOUND 10109
#define WSA_E_CANCELLED 10111
#define WSAHOST_NOT_FOUND 11001
#define WSATRY_AGAIN 11002
#define WSANO_RECOVERY 11003
#define WSANO_DATA 11004

int ws2_errno(int e);                          /* Mercury errno -> Windows socket error */
int ws2_fail(int err);                         /* sets the thread's last error; returns SOCKET_ERROR */
int ws2_need_startup(void);                    /* 0 after WSAStartup; otherwise sets WSANOTINITIALISED and returns -1 */
int ws2_family_in(int waf);                    /* Windows address family -> Mercury's; -1 if unknown */
int ws2_family_out(int af);
/* Windows sockaddr -> Mercury's. Returns 0 or a Windows error. */
int ws2_sa_in(const void *w, int wlen, struct sockaddr_storage *u, socklen_t *ulen);
/* Mercury sockaddr -> Windows'. *wlen is the room on entry, the size on return. Returns 0 or a Windows error. */
int ws2_sa_out(const struct sockaddr *u, socklen_t ulen, void *w, int *wlen);
size_t ws2_sa_wlen(const struct sockaddr *u);  /* the size of a Mercury sockaddr in Windows' layout */
void *ws2_k32(const char *name);               /* one of Mercury's kernel32 functions */
