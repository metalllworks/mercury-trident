// Mercury System Interface conformance test. Runs on a booted Hermes kernel; exit 0 means all checks passed.
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>
#include <sys/prctl.h>
#include <linux/seccomp.h>
#include "linux/hermes.h"
static int fails;
#define CHECK(c, ...) do { int ok_ = (c); printf("%s  ", ok_ ? "PASS" : "FAIL"); printf(__VA_ARGS__); printf("\n"); if (!ok_) fails++; } while (0)
static long mc(uint32_t id, uint64_t a, uint64_t b, uint64_t c, uint64_t d, uint64_t e, uint64_t f) {
	uint64_t v[6] = {a, b, c, d, e, f};
	return syscall(__NR_mercury_call, HERMES_ABI_VERSION, id, v);
}
static pid_t sleeper(void) { pid_t p = fork(); if (!p) { execlp("sleep", "sleep", "60", NULL); _exit(9); } usleep(100000); return p; }
static int dead(pid_t p) { int st; return waitpid(p, &st, 0) == p; }
int main(void) {
	struct hermes_version v;
	CHECK(syscall(__NR_mercury_call, 99, HSYS_PROCESS_ID, (uint64_t[6]){0}) == -1 && errno == EPROTONOSUPPORT, "wrong ABI version is refused");
	CHECK(mc(0xFFFF, 0,0,0,0,0,0) == -1 && errno == ENOSYS, "unknown identifier returns ENOSYS");
	CHECK(mc(HSYS_INFO_VERSION, (uint64_t)&v, 0,0,0,0,0) == 0 && v.abi == 1 && !strcmp(v.codename, "Trident"), "version: Hermes %u.%u.%u \"%s\" on Linux %s", v.major, v.minor, v.patch, v.codename, v.linux_base);
	CHECK(mc(HSYS_INFO_VERSION, 0xffffffffffffff00ULL, 0,0,0,0,0) == -1 && errno == EFAULT, "kernel pointer argument is refused with EFAULT");
	CHECK(mc(HSYS_PROCESS_ID, 0,0,0,0,0,0) == getpid(), "forwarded process id matches getpid");
	void *m = (void *)mc(HSYS_MEMORY_MAP, 0, 8192, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS, (uint64_t)-1, 0);
	CHECK(m != MAP_FAILED, "memory map"); if (m != MAP_FAILED) { memset(m, 1, 8192); CHECK(mc(HSYS_MEMORY_UNMAP, (uint64_t)m, 8192, 0,0,0,0) == 0, "memory unmap"); }
	long fd = mc(HSYS_FILE_OPEN, (uint64_t)AT_FDCWD, (uint64_t)"/proc/hermes/version", O_RDONLY, 0, 0, 0); char b[64] = {0};
	CHECK(fd >= 0 && mc(HSYS_FILE_READ, fd, (uint64_t)b, 6, 0,0,0) == 6 && !strncmp(b, "Hermes", 6), "file open and read through the gate");
	if (fd >= 0) mc(HSYS_FILE_CLOSE, fd, 0,0,0,0,0);
	long f = mc(HSYS_PROCESS_CREATE, 0,0,0,0,0,0);
	if (f == 0) _exit(42);
	int st = 0; CHECK(f > 0 && waitpid(f, &st, 0) == f && WEXITSTATUS(st) == 42, "process creation through the gate returns correctly in the child");
	struct hermes_term_result r = {0};
	pid_t s = sleeper(); long t = mc(HSYS_PROCESS_TERMINATE, s, HERMES_TERM_END, (uint64_t)&r, 0,0,0);
	CHECK(t == 1 && r.signalled == 1 && dead(s), "tier 1 End terminates own process");
	s = sleeper(); kill(s, SIGSTOP); t = mc(HSYS_PROCESS_TERMINATE, s, HERMES_TERM_TERMINATE, (uint64_t)&r, 0,0,0);
	CHECK(t == 1 && dead(s), "tier 2 Terminate reaches a stopped process");
	CHECK(mc(HSYS_PROCESS_TERMINATE, 1, HERMES_TERM_END, (uint64_t)&r, 0,0,0) == -1 && errno == EPERM, "init is protected (normal tier)");
	CHECK(mc(HSYS_PROCESS_TERMINATE, getppid(), HERMES_TERM_END, (uint64_t)&r, 0,0,0) == -1 && errno == EPERM, "caller's own ancestors are protected");
	CHECK(mc(HSYS_PROCESS_TERMINATE, 2, HERMES_TERM_END, (uint64_t)&r, 0,0,0) == -1 && errno == EPERM, "kernel threads are protected");
	CHECK(mc(HSYS_PROCESS_TERMINATE, 1, 7, (uint64_t)&r, 0,0,0) == -1 && errno == EINVAL, "invalid tier returns EINVAL");
	CHECK(mc(HSYS_PROCESS_TERMINATE, 0, 1, (uint64_t)&r, 0,0,0) == -1 && errno == EINVAL, "pid 0 is not a broadcast");
	if (geteuid() != 0) {
		s = sleeper();
		CHECK(mc(HSYS_PROCESS_TERMINATE, s, HERMES_TERM_KILL, (uint64_t)&r, 0,0,0) == -1 && errno == EPERM, "tier 3 Kill needs Limitless");
		CHECK(mc(HSYS_PROCESS_TERMINATE, s, HERMES_TERM_EVISCERATE, (uint64_t)&r, 0,0,0) == -1 && errno == EACCES, "tier 6 Eviscerate needs Godmode");
		CHECK(mc(HSYS_SEC_GOD_ENTER, getpid(), 0,0,0,0,0) == -1 && errno == EPERM, "a normal user cannot enter Godmode");
		CHECK(mc(HSYS_SEC_PRIV_GET, 0,0,0,0,0,0) == HERMES_PRIV_NORMAL, "privilege reads normal");
		kill(s, SIGKILL); dead(s);
	} else {
		CHECK(mc(HSYS_SEC_PRIV_GET, 0,0,0,0,0,0) == HERMES_PRIV_LIMITLESS, "root reads limitless");
		s = sleeper();
		CHECK(mc(HSYS_PROCESS_TERMINATE, s, HERMES_TERM_EVISCERATE, (uint64_t)&r, 0,0,0) == -1 && errno == EACCES, "tier 6 refused for root without Godmode");
		CHECK(mc(HSYS_SEC_GOD_ENTER, getpid(), 0,0,0,0,0) == 0 && mc(HSYS_SEC_PRIV_GET, 0,0,0,0,0,0) == HERMES_PRIV_GOD, "Godmode entered");
		CHECK(mc(HSYS_PROCESS_TERMINATE, s, HERMES_TERM_EVISCERATE, (uint64_t)&r, 0,0,0) >= 1 && dead(s), "tier 6 works in Godmode");
		pid_t kid = fork(); if (!kid) { _exit(mc(HSYS_SEC_PRIV_GET, 0,0,0,0,0,0) == HERMES_PRIV_GOD ? 0 : 1); }
		st = 1; waitpid(kid, &st, 0); CHECK(WEXITSTATUS(st) == 0, "Godmode is inherited by children");
		CHECK(mc(HSYS_SEC_GOD_EXIT, 0,0,0,0,0,0) >= 1 && mc(HSYS_SEC_PRIV_GET, 0,0,0,0,0,0) == HERMES_PRIV_LIMITLESS, "mortal releases Godmode");
		/* purge: only direct children; obliterate: the whole tree */
		pid_t a = fork();
		if (!a) { setsid(); pid_t b_ = fork(); if (!b_) { pid_t c = fork(); if (!c) { pause(); _exit(0);} pause(); _exit(0);} pause(); _exit(0);} usleep(200000);
		t = mc(HSYS_PROCESS_TERMINATE, a, HERMES_TERM_OBLITERATE, (uint64_t)&r, 0,0,0);
		CHECK(t == 3 && r.signalled == 3, "tier 5 Obliterate signals the whole 3-process tree (%ld)", t); dead(a);
		a = fork();
		if (!a) { pid_t b_ = fork(); if (!b_) { pid_t c = fork(); if (!c) { pause(); _exit(0);} pause(); _exit(0);} pause(); _exit(0);} usleep(200000);
		t = mc(HSYS_PROCESS_TERMINATE, a, HERMES_TERM_PURGE, (uint64_t)&r, 0,0,0);
		CHECK(t == 2, "tier 4 Purge signals the process and direct children only (%ld)", t); dead(a);
	}
	/* A seccomp-confined process must not use the gate to reach syscalls. */
	pid_t sc = fork();
	if (!sc) { prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0); struct { unsigned short l; void *f; } dummy; (void)dummy;
		/* minimal allow-all BPF filter: enabling any filter makes the task seccomp-confined */
		unsigned long long allow[1] = { 0x7fff000000000006ULL };
		struct { unsigned short len; void *filter; } prog = { 1, allow };
		if (prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &prog)) _exit(3);
		errno = 0; long rr = mc(HSYS_NET_SOCKET, 2, 1, 0, 0,0,0); _exit(rr == -1 && errno == EPERM ? 0 : 1); }
	st = 1; waitpid(sc, &st, 0); CHECK(WEXITSTATUS(st) == 0, "seccomp-confined task cannot forward through the gate");
	printf("%s: %d failure(s)\n", fails ? "FAILED" : "OK", fails);
	return fails ? 1 : 0;
}
