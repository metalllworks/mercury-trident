// SPDX-License-Identifier: GPL-2.0
/*
 * Hermes identity. uname() and kernel.ostype say "Hermes" to everyone, with two exceptions that keep
 * Linux-built software working:
 *   - programs that choose their own platform code from the name (Python's pip, Java's natives, Node,
 *     Perl, CMake, Steam's runtime): the compatibility list, editable in /proc/hermes/identity;
 *   - `uname` when a script captures its output (configure, installers), rather than a person reading it.
 * Boot with hermes.identity=compat to answer "Hermes" only to system-information tools, or =linux to never.
 */
#include <linux/hermes_identity.h>
#include <linux/sched.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/major.h>
#include <linux/string.h>
#include <linux/rcupdate.h>
#include <linux/spinlock.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/uaccess.h>
#include <linux/capability.h>
#include <linux/init.h>

enum { ID_HERMES, ID_COMPAT, ID_LINUX };
static int id_mode = ID_HERMES;
static const char * const id_tools[] = {
	"fastfetch", "neofetch", "hyfetch", "screenfetch", "inxi", "pfetch", "macchina", "nitch", "cpufetch",
	"systemd-hostnam", "hostnamectl", "hardinfo", "hardinfo2", "cpu-x", "trident-sysinfo", NULL
};
#define ID_MAX 48
static char id_compat[ID_MAX][TASK_COMM_LEN] = {
	"python*", "java", "node", "nodejs", "perl", "cmake", "ruby*", "steam", "steamwebhelper", "pressure-vessel*",
	"srt-*", "steam-runtime*", "reaper", "pv-*", "gradle*", "mvn",
};
static DEFINE_SPINLOCK(id_lock);

static bool match(const char *pat, const char *s)
{
	size_t n = strlen(pat);

	if (n && pat[n - 1] == '*')
		return !strncmp(pat, s, n - 1);
	return !strcmp(pat, s);
}

static bool in_tools(const char *c)
{
	int i;

	for (i = 0; id_tools[i]; i++)
		if (!strcmp(c, id_tools[i]))
			return true;
	return false;
}

static bool in_compat(const char *c)
{
	bool r = false;
	int i;

	spin_lock(&id_lock);
	for (i = 0; i < ID_MAX && id_compat[i][0]; i++)
		if (match(id_compat[i], c)) {
			r = true;
			break;
		}
	spin_unlock(&id_lock);
	return r;
}

static bool stdout_is_terminal(void)
{
	struct file *f = fget(1);
	bool r = false;

	if (f) {
		struct inode *i = file_inode(f);
		unsigned int maj = imajor(i);

		r = S_ISCHR(i->i_mode) && (maj == TTY_MAJOR || maj == TTYAUX_MAJOR ||
					  (maj >= UNIX98_PTY_SLAVE_MAJOR && maj < UNIX98_PTY_SLAVE_MAJOR + 8));
		fput(f);
	}
	return r;
}

bool hermes_identity_wanted(void)
{
	char comm[TASK_COMM_LEN], pcomm[TASK_COMM_LEN];

	if (id_mode == ID_LINUX)
		return false;
	get_task_comm(comm, current);
	rcu_read_lock();
	strscpy(pcomm, rcu_dereference(current->real_parent)->comm, sizeof(pcomm));
	rcu_read_unlock();
	if (in_tools(comm) || in_tools(pcomm))
		return true;
	if (!strcmp(comm, "uname"))
		return stdout_is_terminal() || in_tools(pcomm);
	if (id_mode == ID_COMPAT)
		return false;
	return !in_compat(comm);
}

void hermes_identity(struct new_utsname *u)
{
	if (hermes_identity_wanted())
		strscpy(u->sysname, "Hermes", sizeof(u->sysname));
}

static int __init id_param(char *s)
{
	if (!strcmp(s, "compat"))
		id_mode = ID_COMPAT;
	else if (!strcmp(s, "linux"))
		id_mode = ID_LINUX;
	return 1;
}
__setup("hermes.identity=", id_param);

static int id_show(struct seq_file *m, void *v)
{
	int i;

	seq_printf(m, "# uname() reports Hermes to every program except the compatibility list (and `uname` captured by a script).\n"
		      "# Write \"compat add NAME\", \"compat del NAME\" (NAME* matches a prefix) or \"mode hermes|compat|linux\".\nmode %s\n",
		   id_mode == ID_HERMES ? "hermes" : id_mode == ID_COMPAT ? "compat" : "linux");
	spin_lock(&id_lock);
	for (i = 0; i < ID_MAX && id_compat[i][0]; i++)
		seq_printf(m, "compat %s\n", id_compat[i]);
	spin_unlock(&id_lock);
	for (i = 0; id_tools[i]; i++)
		seq_printf(m, "tool %s\n", id_tools[i]);
	return 0;
}
static int id_open(struct inode *inode, struct file *f) { return single_open(f, id_show, NULL); }
static ssize_t id_write(struct file *f, const char __user *ub, size_t len, loff_t *off)
{
	char buf[48], name[TASK_COMM_LEN];
	int i, ret = len;

	if (!capable(CAP_SYS_ADMIN))
		return -EPERM;
	if (len >= sizeof(buf))
		return -EINVAL;
	if (copy_from_user(buf, ub, len))
		return -EFAULT;
	buf[len] = 0;
	strim(buf);
	if (!strcmp(buf, "mode hermes")) { id_mode = ID_HERMES; return len; }
	if (!strcmp(buf, "mode compat")) { id_mode = ID_COMPAT; return len; }
	if (!strcmp(buf, "mode linux")) { id_mode = ID_LINUX; return len; }
	if (sscanf(buf, "compat add %15s", name) == 1) {
		spin_lock(&id_lock);
		for (i = 0; i < ID_MAX && id_compat[i][0]; i++)
			;
		if (i < ID_MAX)
			strscpy(id_compat[i], name, TASK_COMM_LEN);
		else
			ret = -ENOSPC;
		spin_unlock(&id_lock);
		return ret;
	}
	if (sscanf(buf, "compat del %15s", name) == 1) {
		spin_lock(&id_lock);
		for (i = 0; i < ID_MAX && id_compat[i][0]; i++)
			if (!strcmp(id_compat[i], name)) {
				for (; i < ID_MAX - 1; i++)
					memcpy(id_compat[i], id_compat[i + 1], TASK_COMM_LEN);
				id_compat[ID_MAX - 1][0] = 0;
				break;
			}
		spin_unlock(&id_lock);
		return len;
	}
	return -EINVAL;
}
static const struct proc_ops id_ops = {
	.proc_open = id_open, .proc_read = seq_read, .proc_lseek = seq_lseek, .proc_release = single_release, .proc_write = id_write,
};
void hermes_identity_proc(struct proc_dir_entry *d)
{
	proc_create("identity", 0644, d, &id_ops);
}
