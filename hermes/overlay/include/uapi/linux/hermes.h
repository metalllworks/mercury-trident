/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
/*
 * Hermes kernel: Mercury System Interface (MSI), ABI version 1.
 * Stable: identifiers below are never renumbered or reused. See docs/SYSCALLS.md.
 *
 *   long syscall(__NR_mercury_call, __u32 abi, __u32 id, const __u64 args[6]);
 *
 * Returns >= 0 on success or a negative errno (-1/errno through libc's syscall()).
 */
#ifndef _UAPI_LINUX_HERMES_H
#define _UAPI_LINUX_HERMES_H
#include <linux/types.h>

#define __NR_mercury_call 600
#define HERMES_ABI_VERSION 1

#define HSYS(family, idx) (((family) << 8) | (idx))
enum hermes_family {
	HF_PROCESS = 1, HF_THREAD, HF_MEMORY, HF_FILE, HF_DIR, HF_DEVICE, HF_TIME, HF_EVENT,
	HF_IPC, HF_SHM, HF_NET, HF_USER, HF_PERM, HF_SECURITY, HF_INFO, HF_POWER,
};

enum hermes_call {
	/* Process */
	HSYS_PROCESS_CREATE    = HSYS(HF_PROCESS, 1),  /* fork */
	HSYS_PROCESS_EXEC      = HSYS(HF_PROCESS, 2),  /* path, argv, envp */
	HSYS_PROCESS_EXIT      = HSYS(HF_PROCESS, 3),  /* status */
	HSYS_PROCESS_WAIT      = HSYS(HF_PROCESS, 4),  /* pid, status*, options, rusage* */
	HSYS_PROCESS_ID        = HSYS(HF_PROCESS, 5),
	HSYS_PROCESS_SIGNAL    = HSYS(HF_PROCESS, 6),  /* pid, signal */
	HSYS_PROCESS_TERMINATE = HSYS(HF_PROCESS, 7),  /* native: pid, tier(1-6), hermes_term_result* */
	HSYS_PROCESS_PROTECT   = HSYS(HF_PROCESS, 8),  /* native: pid, on(0/1) - needs CAP_SYS_ADMIN */
	/* Thread */
	HSYS_THREAD_CREATE     = HSYS(HF_THREAD, 1),   /* clone_args*, size */
	HSYS_THREAD_YIELD      = HSYS(HF_THREAD, 2),
	HSYS_THREAD_SET_AFFINITY = HSYS(HF_THREAD, 3), /* tid, len, mask* */
	HSYS_THREAD_GET_AFFINITY = HSYS(HF_THREAD, 4), /* tid, len, mask* */
	HSYS_THREAD_SET_PRIORITY = HSYS(HF_THREAD, 5), /* which, who, nice */
	HSYS_THREAD_GET_PRIORITY = HSYS(HF_THREAD, 6), /* which, who */
	HSYS_THREAD_EXIT       = HSYS(HF_THREAD, 7),   /* status */
	HSYS_THREAD_SET_SCHED  = HSYS(HF_THREAD, 8),   /* tid, policy, sched_param* */
	/* Memory */
	HSYS_MEMORY_BREAK      = HSYS(HF_MEMORY, 1),   /* addr */
	HSYS_MEMORY_MAP        = HSYS(HF_MEMORY, 2),   /* addr, len, prot, flags, fd, off */
	HSYS_MEMORY_UNMAP      = HSYS(HF_MEMORY, 3),   /* addr, len */
	HSYS_MEMORY_PROTECT    = HSYS(HF_MEMORY, 4),   /* addr, len, prot */
	HSYS_MEMORY_ADVISE     = HSYS(HF_MEMORY, 5),   /* addr, len, advice */
	HSYS_MEMORY_LOCK       = HSYS(HF_MEMORY, 6),   /* addr, len */
	/* File */
	HSYS_FILE_OPEN         = HSYS(HF_FILE, 1),     /* dirfd, path, flags, mode */
	HSYS_FILE_CLOSE        = HSYS(HF_FILE, 2),     /* fd */
	HSYS_FILE_READ         = HSYS(HF_FILE, 3),     /* fd, buf, count */
	HSYS_FILE_WRITE        = HSYS(HF_FILE, 4),     /* fd, buf, count */
	HSYS_FILE_SEEK         = HSYS(HF_FILE, 5),     /* fd, off, whence */
	HSYS_FILE_STAT         = HSYS(HF_FILE, 6),     /* dirfd, path, stat*, flags */
	HSYS_FILE_RENAME       = HSYS(HF_FILE, 7),     /* olddirfd, old, newdirfd, new, flags */
	HSYS_FILE_REMOVE       = HSYS(HF_FILE, 8),     /* dirfd, path, flags */
	/* Directory */
	HSYS_DIR_CREATE        = HSYS(HF_DIR, 1),      /* dirfd, path, mode */
	HSYS_DIR_LIST          = HSYS(HF_DIR, 2),      /* fd, dirent64*, count */
	HSYS_DIR_ENTER         = HSYS(HF_DIR, 3),      /* path */
	HSYS_DIR_CURRENT       = HSYS(HF_DIR, 4),      /* buf, size */
	/* Device */
	HSYS_DEVICE_CONTROL    = HSYS(HF_DEVICE, 1),   /* fd, request, arg */
	/* Time */
	HSYS_TIME_NOW          = HSYS(HF_TIME, 1),     /* clockid, timespec* */
	HSYS_TIME_SLEEP        = HSYS(HF_TIME, 2),     /* req*, rem* */
	HSYS_TIMER_CREATE      = HSYS(HF_TIME, 3),     /* clockid, flags */
	HSYS_TIMER_SET         = HSYS(HF_TIME, 4),     /* fd, flags, new*, old* */
	/* Events */
	HSYS_EVENT_CREATE      = HSYS(HF_EVENT, 1),    /* initval, flags */
	HSYS_EVENT_POLL_CREATE = HSYS(HF_EVENT, 2),    /* flags */
	HSYS_EVENT_POLL_CTL    = HSYS(HF_EVENT, 3),    /* epfd, op, fd, event* */
	HSYS_EVENT_POLL_WAIT   = HSYS(HF_EVENT, 4),    /* epfd, events*, max, timeout */
	/* IPC */
	HSYS_IPC_PIPE          = HSYS(HF_IPC, 1),      /* fds[2]*, flags */
	HSYS_IPC_QUEUE_GET     = HSYS(HF_IPC, 2),      /* key, flags */
	HSYS_IPC_QUEUE_SEND    = HSYS(HF_IPC, 3),      /* id, msg*, size, flags */
	HSYS_IPC_QUEUE_RECV    = HSYS(HF_IPC, 4),      /* id, msg*, size, type, flags */
	/* Shared memory */
	HSYS_SHM_CREATE_FD     = HSYS(HF_SHM, 1),      /* name, flags */
	HSYS_SHM_GET           = HSYS(HF_SHM, 2),      /* key, size, flags */
	HSYS_SHM_ATTACH        = HSYS(HF_SHM, 3),      /* id, addr, flags */
	HSYS_SHM_DETACH        = HSYS(HF_SHM, 4),      /* addr */
	/* Networking */
	HSYS_NET_SOCKET        = HSYS(HF_NET, 1),      /* domain, type, protocol */
	HSYS_NET_CONNECT       = HSYS(HF_NET, 2),      /* fd, addr*, len */
	HSYS_NET_BIND          = HSYS(HF_NET, 3),      /* fd, addr*, len */
	HSYS_NET_LISTEN        = HSYS(HF_NET, 4),      /* fd, backlog */
	HSYS_NET_ACCEPT        = HSYS(HF_NET, 5),      /* fd, addr*, len*, flags */
	HSYS_NET_SEND          = HSYS(HF_NET, 6),      /* fd, buf, len, flags, addr*, addrlen */
	HSYS_NET_RECV          = HSYS(HF_NET, 7),      /* fd, buf, len, flags, addr*, addrlen* */
	/* Users */
	HSYS_USER_ID           = HSYS(HF_USER, 1),
	HSYS_USER_EFFECTIVE_ID = HSYS(HF_USER, 2),
	HSYS_USER_GROUPS       = HSYS(HF_USER, 3),     /* size, list* */
	HSYS_USER_SET          = HSYS(HF_USER, 4),     /* uid - kernel enforces CAP_SETUID */
	/* Permissions */
	HSYS_PERM_MODE         = HSYS(HF_PERM, 1),     /* dirfd, path, mode */
	HSYS_PERM_OWNER        = HSYS(HF_PERM, 2),     /* dirfd, path, uid, gid, flags */
	HSYS_PERM_CHECK        = HSYS(HF_PERM, 3),     /* dirfd, path, mode */
	/* Security (native) */
	HSYS_SEC_PRIV_GET      = HSYS(HF_SECURITY, 1), /* -> enum hermes_priv */
	HSYS_SEC_GOD_ENTER     = HSYS(HF_SECURITY, 2), /* pid - needs CAP_SYS_ADMIN */
	HSYS_SEC_GOD_EXIT      = HSYS(HF_SECURITY, 3), /* pid (0 = caller's chain) */
	HSYS_SEC_LOG           = HSYS(HF_SECURITY, 4), /* msg*, len - writes the Hermes event log */
	HSYS_SEC_RANDOM        = HSYS(HF_SECURITY, 5), /* buf, len, flags (getrandom) */
	/* Information */
	HSYS_INFO_VERSION      = HSYS(HF_INFO, 1),     /* native: hermes_version* */
	HSYS_INFO_SYSTEM       = HSYS(HF_INFO, 2),     /* sysinfo* */
	HSYS_INFO_UNAME        = HSYS(HF_INFO, 3),     /* utsname* */
	HSYS_INFO_BOOT_MODE    = HSYS(HF_INFO, 4),     /* native: -> enum hermes_boot_mode */
	/* Power */
	HSYS_POWER_REBOOT      = HSYS(HF_POWER, 1),    /* magic1, magic2, cmd, arg* - kernel enforces CAP_SYS_BOOT */
};

enum hermes_priv { HERMES_PRIV_NORMAL = 0, HERMES_PRIV_LIMITLESS = 1, HERMES_PRIV_GOD = 2 };
enum hermes_boot_mode { HERMES_MODE_FULL = 0, HERMES_MODE_TEXT, HERMES_MODE_KERNEL, HERMES_MODE_RECOVERY, HERMES_MODE_SAFE };
/* Six-tier process hierarchy; privilege: tiers 1-2 normal, 3-5 Limitless (CAP_KILL), 6 Godmode. */
enum hermes_term_tier {
	HERMES_TERM_END = 1, HERMES_TERM_TERMINATE, HERMES_TERM_KILL,
	HERMES_TERM_PURGE, HERMES_TERM_OBLITERATE, HERMES_TERM_EVISCERATE,
};
struct hermes_term_result {
	__u32 signalled;  /* processes that received the signal */
	__u32 protected;  /* skipped: kernel threads, init, essential services, the caller */
	__u32 denied;     /* skipped: caller lacks permission over them */
	__u32 truncated;  /* 1 when the set exceeded the kernel's walk limit */
};
struct hermes_version {
	__u32 abi;
	__u32 major, minor, patch;
	char codename[16];
	char linux_base[32];
};
#endif
