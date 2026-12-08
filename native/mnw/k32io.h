/* Between k32io.c and the files that start overlapped IO (ws2_32.c): completion delivery, the pending-operation
   table used by GetOverlappedResult and CancelIo(Ex), and the monitor thread that watches descriptors. */
#pragma once
#include "mnw.h"

struct ovl { uintptr_t Internal, InternalHigh; uint32_t Offset, OffsetHigh; HANDLE hEvent; };
/* LPOVERLAPPED_COMPLETION_ROUTINE and LPWSAOVERLAPPED_COMPLETION_ROUTINE; the first simply ignores the flags */
typedef void (WINAPI *io_routine)(DWORD err, DWORD bytes, struct ovl *ov, DWORD flags);

#define STATUS_PENDING 0x103
#define STATUS_CANCELLED 0xC0000120

/* Finishes an overlapped operation the Windows way: status and byte count into the OVERLAPPED, then the completion
   routine as an APC to `thread` (routine_err and flags are what the routine receives), or the event and the
   completion port packet. `immediate` marks an operation that finished before its call returned, for
   FILE_SKIP_COMPLETION_PORT_ON_SUCCESS. Takes over `thread` (closes it). */
void mnw_io_complete(HANDLE h, struct ovl *ov, uint32_t status, DWORD bytes, DWORD routine_err, DWORD flags,
                     io_routine routine, HANDLE thread, int immediate);

/* An operation that couldn't finish at once. cancel(ctx, ov) must complete it with STATUS_CANCELLED if it is
   still pending; it is called without any of k32io's locks held. mnw_io_complete removes the entry. */
void mnw_io_pending(HANDLE h, struct ovl *ov, void (*cancel)(void *ctx, struct ovl *ov), void *ctx);

/* The monitor: one epoll set and one thread. Owners add their descriptors with data.u64 = MNW_IO_TAG(tag, index);
   the monitor calls the tag's handler(index, events). */
#define MNW_IO_TAG(tag, index) ((uint64_t)(tag) << 32 | (uint32_t)(index))
enum { IO_TAG_SOCKET = 1 };
int mnw_io_epoll(void);                                       /* starts the monitor on first use */
void mnw_io_handler(int tag, void (*fn)(uint32_t index, uint32_t events));

void *mnw_io_k32(const char *name);                           /* one of Mercury's kernel32 functions */
