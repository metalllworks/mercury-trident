// SPDX-License-Identifier: GPL-2.0
/*
 * The Mercury System Interface gate: syscall 600.
 *
 * Every identifier has a defined argument count, a pointer mask (validated with access_ok), a required
 * capability (or none, when the forwarded syscall performs its own permission check) and a call counter.
 * Forwarded identifiers execute the matching native syscall on the caller's own task and registers, so
 * semantics, restarts and fork returns are the kernel's.
 *
 * Security: seccomp filters see only syscall 600, not what a forwarded call would run. The gate therefore
 * refuses forwarded calls from any seccomp-confined task, so it can never widen a sandbox.
 */
#include <linux/atomic.h>
#include <linux/capability.h>
#include <linux/kernel.h>
#include <linux/seccomp.h>
#include <linux/sched.h>
#include <linux/seq_file.h>
#include <linux/syscalls.h>
#include <linux/uaccess.h>
#include <linux/utsname.h>
#include <asm/syscall.h>
#include <asm/unistd.h>
#include "hermes.h"

#define NO_CAP (-1)
/* arm64 has neither fork nor epoll_wait: clone with SIGCHLD and epoll_pwait with no mask do the same. */
#ifndef __NR_fork
#define __NR_fork __NR_clone
#define HERMES_FORK_VIA_CLONE 1
#endif
#ifndef __NR_epoll_wait
#define __NR_epoll_wait __NR_epoll_pwait
#endif
#define NATIVE (-1)
struct hermes_entry {
	u32 id; const char *name; int nr; u8 nargs; u8 ptrs; /* bit n: argument n is a user pointer */
	int cap; atomic64_t calls, errors;
};
#define F(_id, _nr, _n, _p)	{ .id = _id, .name = #_id, .nr = _nr, .nargs = _n, .ptrs = _p, .cap = NO_CAP }
#define N(_id, _n, _p, _c)	{ .id = _id, .name = #_id, .nr = NATIVE, .nargs = _n, .ptrs = _p, .cap = _c }
#define P(n) (1u << (n))

static struct hermes_entry table[] = {
	F(HSYS_PROCESS_CREATE, __NR_fork, 0, 0),
	F(HSYS_PROCESS_EXEC, __NR_execve, 3, P(0) | P(1) | P(2)),
	F(HSYS_PROCESS_EXIT, __NR_exit_group, 1, 0),
	F(HSYS_PROCESS_WAIT, __NR_wait4, 4, P(1) | P(3)),
	F(HSYS_PROCESS_ID, __NR_getpid, 0, 0),
	F(HSYS_PROCESS_SIGNAL, __NR_kill, 2, 0),
	N(HSYS_PROCESS_TERMINATE, 3, P(2), NO_CAP), /* per-tier checks inside */
	N(HSYS_PROCESS_PROTECT, 2, 0, CAP_SYS_ADMIN),
	F(HSYS_THREAD_CREATE, __NR_clone3, 2, P(0)),
	F(HSYS_THREAD_YIELD, __NR_sched_yield, 0, 0),
	F(HSYS_THREAD_SET_AFFINITY, __NR_sched_setaffinity, 3, P(2)),
	F(HSYS_THREAD_GET_AFFINITY, __NR_sched_getaffinity, 3, P(2)),
	F(HSYS_THREAD_SET_PRIORITY, __NR_setpriority, 3, 0),
	F(HSYS_THREAD_GET_PRIORITY, __NR_getpriority, 2, 0),
	F(HSYS_THREAD_EXIT, __NR_exit, 1, 0),
	F(HSYS_THREAD_SET_SCHED, __NR_sched_setscheduler, 3, P(2)),
	F(HSYS_MEMORY_BREAK, __NR_brk, 1, 0),
	F(HSYS_MEMORY_MAP, __NR_mmap, 6, 0),
	F(HSYS_MEMORY_UNMAP, __NR_munmap, 2, 0),
	F(HSYS_MEMORY_PROTECT, __NR_mprotect, 3, 0),
	F(HSYS_MEMORY_ADVISE, __NR_madvise, 3, 0),
	F(HSYS_MEMORY_LOCK, __NR_mlock, 2, 0),
	F(HSYS_FILE_OPEN, __NR_openat, 4, P(1)),
	F(HSYS_FILE_CLOSE, __NR_close, 1, 0),
	F(HSYS_FILE_READ, __NR_read, 3, P(1)),
	F(HSYS_FILE_WRITE, __NR_write, 3, P(1)),
	F(HSYS_FILE_SEEK, __NR_lseek, 3, 0),
	F(HSYS_FILE_STAT, __NR_newfstatat, 4, P(1) | P(2)),
	F(HSYS_FILE_RENAME, __NR_renameat2, 5, P(1) | P(3)),
	F(HSYS_FILE_REMOVE, __NR_unlinkat, 3, P(1)),
	F(HSYS_DIR_CREATE, __NR_mkdirat, 3, P(1)),
	F(HSYS_DIR_LIST, __NR_getdents64, 3, P(1)),
	F(HSYS_DIR_ENTER, __NR_chdir, 1, P(0)),
	F(HSYS_DIR_CURRENT, __NR_getcwd, 2, P(0)),
	F(HSYS_DEVICE_CONTROL, __NR_ioctl, 3, 0), /* arg may be an integer, so the driver validates it */
	F(HSYS_TIME_NOW, __NR_clock_gettime, 2, P(1)),
	F(HSYS_TIME_SLEEP, __NR_nanosleep, 2, P(0) | P(1)),
	F(HSYS_TIMER_CREATE, __NR_timerfd_create, 2, 0),
	F(HSYS_TIMER_SET, __NR_timerfd_settime, 4, P(2) | P(3)),
	F(HSYS_EVENT_CREATE, __NR_eventfd2, 2, 0),
	F(HSYS_EVENT_POLL_CREATE, __NR_epoll_create1, 1, 0),
	F(HSYS_EVENT_POLL_CTL, __NR_epoll_ctl, 4, P(3)),
	F(HSYS_EVENT_POLL_WAIT, __NR_epoll_wait, 4, P(1)),
	F(HSYS_IPC_PIPE, __NR_pipe2, 2, P(0)),
	F(HSYS_IPC_QUEUE_GET, __NR_msgget, 2, 0),
	F(HSYS_IPC_QUEUE_SEND, __NR_msgsnd, 4, P(1)),
	F(HSYS_IPC_QUEUE_RECV, __NR_msgrcv, 5, P(1)),
	F(HSYS_SHM_CREATE_FD, __NR_memfd_create, 2, P(0)),
	F(HSYS_SHM_GET, __NR_shmget, 3, 0),
	F(HSYS_SHM_ATTACH, __NR_shmat, 3, 0),
	F(HSYS_SHM_DETACH, __NR_shmdt, 1, 0),
	F(HSYS_NET_SOCKET, __NR_socket, 3, 0),
	F(HSYS_NET_CONNECT, __NR_connect, 3, P(1)),
	F(HSYS_NET_BIND, __NR_bind, 3, P(1)),
	F(HSYS_NET_LISTEN, __NR_listen, 2, 0),
	F(HSYS_NET_ACCEPT, __NR_accept4, 4, P(1) | P(2)),
	F(HSYS_NET_SEND, __NR_sendto, 6, P(1) | P(4)),
	F(HSYS_NET_RECV, __NR_recvfrom, 6, P(1) | P(4) | P(5)),
	F(HSYS_USER_ID, __NR_getuid, 0, 0),
	F(HSYS_USER_EFFECTIVE_ID, __NR_geteuid, 0, 0),
	F(HSYS_USER_GROUPS, __NR_getgroups, 2, P(1)),
	F(HSYS_USER_SET, __NR_setuid, 1, 0),
	F(HSYS_PERM_MODE, __NR_fchmodat, 3, P(1)),
	F(HSYS_PERM_OWNER, __NR_fchownat, 5, P(1)),
	F(HSYS_PERM_CHECK, __NR_faccessat, 3, P(1)),
	N(HSYS_SEC_PRIV_GET, 0, 0, NO_CAP),
	N(HSYS_SEC_GOD_ENTER, 1, 0, CAP_SYS_ADMIN),
	N(HSYS_SEC_GOD_EXIT, 1, 0, NO_CAP), /* lowering privilege needs no privilege */
	N(HSYS_SEC_LOG, 2, P(0), NO_CAP),
	F(HSYS_SEC_RANDOM, __NR_getrandom, 3, P(0)),
	N(HSYS_INFO_VERSION, 1, P(0), NO_CAP),
	F(HSYS_INFO_SYSTEM, __NR_sysinfo, 1, P(0)),
	F(HSYS_INFO_UNAME, __NR_uname, 1, P(0)),
	N(HSYS_INFO_BOOT_MODE, 0, 0, NO_CAP),
	F(HSYS_POWER_REBOOT, __NR_reboot, 4, P(3)),
};

static struct hermes_entry *lookup(u32 id)
{
	size_t i;

	for (i = 0; i < ARRAY_SIZE(table); i++)
		if (table[i].id == id)
			return &table[i];
	return NULL;
}

void hermes_gate_seq_show(struct seq_file *m)
{
	size_t i;

	seq_printf(m, "# Mercury System Interface ABI %d: syscall %d\n# id     kind      args calls errors name\n",
		   HERMES_ABI_VERSION, __NR_mercury_call);
	for (i = 0; i < ARRAY_SIZE(table); i++)
		seq_printf(m, "0x%04x %-9s %d %llu %llu %s\n", table[i].id,
			   table[i].nr == NATIVE ? "native" : "forwarded", table[i].nargs,
			   (u64)atomic64_read(&table[i].calls), (u64)atomic64_read(&table[i].errors), table[i].name);
}

static long native_call(u32 id, const u64 *a)
{
	switch (id) {
	case HSYS_PROCESS_TERMINATE:
		return hermes_terminate((pid_t)a[0], (u32)a[1], (struct hermes_term_result __user *)a[2]);
	case HSYS_PROCESS_PROTECT:
		return hermes_protect((pid_t)a[0], a[1] != 0);
	case HSYS_SEC_PRIV_GET:
		return hermes_priv_of_current();
	case HSYS_SEC_GOD_ENTER:
		return hermes_god_enter((pid_t)a[0]);
	case HSYS_SEC_GOD_EXIT:
		return hermes_god_exit((pid_t)a[0]);
	case HSYS_SEC_LOG: {
		char buf[128];
		size_t n = min_t(size_t, a[1], sizeof(buf) - 1);

		if (copy_from_user(buf, (const void __user *)a[0], n))
			return -EFAULT;
		buf[n] = 0;
		hermes_event("user[%d/uid %u]: %.*s", task_tgid_vnr(current),
			     from_kuid(&init_user_ns, current_uid()), (int)n, buf);
		return 0;
	}
	case HSYS_INFO_VERSION: {
		struct hermes_version v = { .abi = HERMES_ABI_VERSION, .major = HERMES_MAJOR,
					    .minor = HERMES_MINOR, .patch = HERMES_PATCH };

		strscpy(v.codename, HERMES_CODENAME, sizeof(v.codename));
		strscpy(v.linux_base, init_uts_ns.name.release, sizeof(v.linux_base));
		return copy_to_user((void __user *)a[0], &v, sizeof(v)) ? -EFAULT : 0;
	}
	case HSYS_INFO_BOOT_MODE:
		return hermes_boot_mode();
	}
	return -ENOSYS;
}

SYSCALL_DEFINE3(mercury_call, u32, abi, u32, id, const u64 __user *, uargs)
{
	struct hermes_entry *e;
	u64 a[6] = { };
	long ret;
	int i;

	if (abi != HERMES_ABI_VERSION)
		return -EPROTONOSUPPORT;
	e = lookup(id);
	if (!e)
		return -ENOSYS;
	if (e->nargs && (!uargs || copy_from_user(a, uargs, e->nargs * sizeof(u64))))
		return -EFAULT;
	for (i = 0; i < e->nargs; i++)
		if ((e->ptrs & P(i)) && a[i] && !access_ok((void __user *)a[i], 1))
			return -EFAULT;
	atomic64_inc(&e->calls);
	if (e->cap != NO_CAP && !capable(e->cap)) {
		atomic64_inc(&e->errors);
		return -EPERM;
	}
	if (e->nr == NATIVE) {
		ret = native_call(id, a);
	} else {
		struct pt_regs regs;

		/* Never let the gate see past a sandbox: see the note at the top of this file. */
		if (current->seccomp.mode != SECCOMP_MODE_DISABLED) {
			atomic64_inc(&e->errors);
			return -EPERM;
		}
		regs = *current_pt_regs();
#ifdef CONFIG_X86_64
		regs.di = a[0]; regs.si = a[1]; regs.dx = a[2];
		regs.r10 = a[3]; regs.r8 = a[4]; regs.r9 = a[5];
		ret = x64_sys_call(&regs, e->nr);
#else
#ifdef HERMES_FORK_VIA_CLONE
		if (e->id == HSYS_PROCESS_CREATE)
			a[0] = SIGCHLD;
#endif
		for (i = 0; i < 6; i++)
			regs.regs[i] = a[i];
		regs.orig_x0 = a[0];
		ret = sys_call_table[e->nr](&regs);
#endif
	}
	if (ret < 0)
		atomic64_inc(&e->errors);
	return ret;
}
