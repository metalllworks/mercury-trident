/*
 * hinit: what runs in the "Hermes (kernel)" boot entry. PID 1 in the initramfs: no systemd, no X, no mouse, keyboard only.
 * "Pretty much a text-only file manager": browse any local drive, read files, and see what Hermes is doing.
 * Drives are mounted read-only unless the user types `rw`, so this mode can't quietly damage anything.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <termios.h>
#include <sys/ioctl.h>
#include <unistd.h>
#define MAXE 4096
struct ent { char name[256]; int dir; long long size; };
static struct ent E[MAXE]; static int nE, sel, top, showhidden, rows = 24, cols = 80; static char cwd[4096] = "/"; static char note[256];
static struct termios orig;
static void getsize(void) { FILE *f = fopen("/sys/class/graphics/fbcon/rotate", "r"); if (f) fclose(f); printf("\033[999;999H\033[6n"); fflush(stdout); char b[32] = {0}; int i = 0; while (i < 31 && read(0, b + i, 1) == 1 && b[i] != 'R') i++; int r, c; if (sscanf(b, "\033[%d;%dR", &r, &c) == 2 && r > 4) { rows = r; cols = c; } }
static int cmp(const void *a, const void *b) { const struct ent *x = a, *y = b; if (x->dir != y->dir) return y->dir - x->dir; return strcasecmp(x->name, y->name); }
static void load(void) { DIR *d = opendir(cwd); nE = 0; sel = top = 0; if (!d) { snprintf(note, sizeof note, "Can't open this folder: %s", strerror(errno)); return; } struct dirent *e; while ((e = readdir(d)) && nE < MAXE) { if (!strcmp(e->d_name, ".") || (!showhidden && e->d_name[0] == '.' && strcmp(e->d_name, ".."))) continue; char p[4400]; struct stat st; snprintf(p, sizeof p, "%s/%s", cwd, e->d_name); if (stat(p, &st)) memset(&st, 0, sizeof st); snprintf(E[nE].name, 256, "%s", e->d_name); E[nE].dir = S_ISDIR(st.st_mode); E[nE].size = st.st_size; nE++; } closedir(d); qsort(E, nE, sizeof E[0], cmp); }
static const char *human(long long n) { static char b[32]; const char *u[] = {"B", "KB", "MB", "GB", "TB"}; int i = 0; double v = n; while (v >= 1024 && i < 4) { v /= 1024; i++; } snprintf(b, 32, i ? "%.1f %s" : "%.0f %s", v, u[i]); return b; }
static void draw(void) { printf("\033[2J\033[H\033[7m Hermes  %-*.*s \033[0m\n", cols - 10, cols - 10, cwd); int h = rows - 4; if (sel < top) top = sel; if (sel >= top + h) top = sel - h + 1; for (int i = top; i < nE && i < top + h; i++) printf("%s %-*.*s %12s\033[0m\n", i == sel ? "\033[7m" : "", cols - 16, cols - 16, E[i].name, E[i].dir ? "<dir>" : human(E[i].size)); printf("\033[%d;1H\033[K%s", rows - 1, note); printf("\033[%d;1H\033[7m Up/Down move  Enter open  Backspace up  v view  m drives  k kernel  h hidden  r restart  p power off \033[0m", rows); fflush(stdout); }
static void shell_view(const char *title, const char *path, long maxb) { printf("\033[2J\033[H\033[7m %s \033[0m\n", title); int fd = open(path, O_RDONLY); if (fd < 0) { printf("Can't open it: %s\n", strerror(errno)); } else { static char b[8192]; long total = 0; ssize_t n; int line = 1; while ((n = read(fd, b, sizeof b)) > 0 && total < maxb) { for (ssize_t i = 0; i < n; i++) { char c = b[i]; if (c == '\n') { line++; if (line >= rows - 1) { printf("\n\033[7m Any key: more   q: back \033[0m"); fflush(stdout); char k; if (read(0, &k, 1) != 1 || k == 'q') { close(fd); return; } printf("\033[2J\033[H"); line = 1; continue; } } putchar((c == '\n' || c == '\t' || (c >= 32 && c < 127)) ? c : '.'); } total += n; } close(fd); } printf("\n\033[7m Any key to go back \033[0m"); fflush(stdout); char k; if (read(0, &k, 1) != 1) return; }
static void mount_all(void) { /* Every partition, read-only, under /drives. */ mkdir("/drives", 0755); DIR *d = opendir("/sys/class/block"); struct dirent *e; int n = 0; if (!d) return; static const char *fs[] = {"ext4", "vfat", "ntfs3", "exfat", "btrfs", "xfs", "iso9660", "f2fs", NULL}; while ((e = readdir(d))) { char p[300], m[300], s[300]; if (e->d_name[0] == '.' || !strncmp(e->d_name, "loop", 4) || !strncmp(e->d_name, "ram", 3)) continue; snprintf(s, sizeof s, "/sys/class/block/%s/partition", e->d_name); int ispart = access(s, F_OK) == 0; if (!ispart && strncmp(e->d_name, "sr", 2)) continue; snprintf(p, sizeof p, "/dev/%s", e->d_name); snprintf(m, sizeof m, "/drives/%s", e->d_name); mkdir(m, 0755); int ok = 0; for (int i = 0; fs[i]; i++) if (!mount(p, m, fs[i], MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL)) { ok = 1; n++; break; } if (!ok) rmdir(m); } closedir(d); snprintf(note, sizeof note, "%d partition(s) mounted read-only under /drives", n); }
static void hsys_banner(void) { char v[128] = "unknown"; FILE *f = fopen("/proc/hermes/version", "r"); if (f) { if (!fgets(v, sizeof v, f)) strcpy(v, "unknown"); fclose(f); v[strcspn(v, "\n")] = 0; } snprintf(note, sizeof note, "%s. Keyboard only. Drives are read-only.", v); }
int main(void) {
	mount("proc", "/proc", "proc", 0, NULL); mount("sysfs", "/sys", "sysfs", 0, NULL); mount("devtmpfs", "/dev", "devtmpfs", 0, NULL); mkdir("/tmp", 0755); mount("tmpfs", "/tmp", "tmpfs", 0, NULL); setsid(); int c = open("/dev/tty1", O_RDWR); if (c < 0) c = open("/dev/console", O_RDWR); if (c >= 0) { dup2(c, 0); dup2(c, 1); dup2(c, 2); ioctl(0, 0x540E /* TIOCSCTTY */, 1); }
	/* Storage and input drivers are modules: load what the machine needs, without a udev daemon. */
	for (const char *m = "/hermes/modprobe-all"; access(m, X_OK) == 0; m = "") { pid_t p = fork(); if (!p) { execl(m, m, NULL); _exit(1); } waitpid(p, NULL, 0); break; }
	sleep(1); tcgetattr(0, &orig); struct termios t = orig; cfmakeraw(&t); t.c_oflag |= OPOST | ONLCR; tcsetattr(0, TCSANOW, &t); getsize(); hsys_banner(); mount_all(); strcpy(cwd, "/drives"); load();
	for (;;) { draw(); unsigned char k[8] = {0}; ssize_t n = read(0, k, sizeof k); if (n <= 0) { sleep(1); continue; } note[0] = 0;
		if (k[0] == 27 && k[1] == '[' && k[2] == 'A') { if (sel > 0) sel--; } else if (k[0] == 27 && k[1] == '[' && k[2] == 'B') { if (sel < nE - 1) sel++; }
		else if (k[0] == 27 && k[1] == '[' && k[2] == '5') { sel = sel > rows - 4 ? sel - (rows - 4) : 0; } else if (k[0] == 27 && k[1] == '[' && k[2] == '6') { sel = sel + rows - 4 < nE ? sel + rows - 4 : nE - 1; if (sel < 0) sel = 0; }
		else if (k[0] == '\r' || k[0] == '\n' || k[0] == 'v') { if (nE) { char p[4400]; snprintf(p, sizeof p, "%s/%s", cwd, E[sel].name); if (E[sel].dir && k[0] != 'v') { char r[4096]; if (realpath(p, r)) { snprintf(cwd, sizeof cwd, "%s", r); load(); } } else if (!E[sel].dir) shell_view(p, p, 1L << 24); } }
		else if (k[0] == 127 || k[0] == 8) { char *s = strrchr(cwd, '/'); if (s && s != cwd) *s = 0; else strcpy(cwd, "/"); load(); }
		else if (k[0] == 'm') { mount_all(); strcpy(cwd, "/drives"); load(); } else if (k[0] == 'h') { showhidden = !showhidden; load(); }
		else if (k[0] == 'k') { static const char *pg[] = {"/proc/hermes/version", "/proc/hermes/stats", "/proc/hermes/log", "/proc/hermes/interface", "/proc/modules", NULL}; for (int i = 0; pg[i]; i++) shell_view(pg[i], pg[i], 1L << 20); }
		else if (k[0] == 'r') { sync(); reboot(RB_AUTOBOOT); } else if (k[0] == 'p') { sync(); reboot(RB_POWER_OFF); }
	}
}
