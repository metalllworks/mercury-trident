// SPDX-License-Identifier: GPL-2.0
/*
 * Hermes process authority: the six-tier termination hierarchy and kernel-enforced Godmode.
 *
 * Tier 1 End         SIGTERM to the process. Userspace asks the window to close first, so apps can save.
 * Tier 2 Terminate   SIGCONT + SIGTERM, so a stopped process also receives it.
 * Tier 3 Kill        SIGKILL to the process.                                         (Limitless)
 * Tier 4 Purge       SIGKILL to the process and its direct children.                 (Limitless)
 * Tier 5 Obliterate  SIGKILL to the whole descendant tree.                           (Limitless)
 * Tier 6 Eviscerate  Tier 5 plus every process group and session rooted in the tree. (Godmode)
 *
 * Never signalled at any tier: kernel threads, init, processes marked essential, and the caller's own chain
 * of ancestors. Godmode is a per-process grant inherited by descendants. It is held through a struct pid
 * reference, so it dies with its holder and a recycled PID can never inherit it.
 */
#include <linux/capability.h>
#include <linux/cred.h>
#include <linux/kernel.h>
#include <linux/list.h>
#include <linux/mutex.h>
#include <linux/pid.h>
#include <linux/rcupdate.h>
#include <linux/sched.h>
#include <linux/sched/signal.h>
#include <linux/sched/task.h>
#include <linux/seq_file.h>
#include <linux/signal.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/vmalloc.h>
#include "hermes.h"

#define MAX_TARGETS 8192

struct pid_entry { struct list_head node; struct pid *pid; };
static LIST_HEAD(god_list);
static LIST_HEAD(protected_list);
static DEFINE_SPINLOCK(authority_lock);

static bool list_has_task(struct list_head *head, struct task_struct *p)
{
	struct pid_entry *e;

	list_for_each_entry(e, head, node)
		if (pid_task(e->pid, PIDTYPE_TGID) == p)
			return true;
	return false;
}

/* Must hold rcu_read_lock. */
static bool chain_has_god(struct task_struct *t)
{
	bool found = false;
	unsigned long flags;

	spin_lock_irqsave(&authority_lock, flags);
	if (!list_empty(&god_list)) {
		for (t = t->group_leader; t && !is_global_init(t) && t->pid;
		     t = rcu_dereference(t->real_parent)->group_leader) {
			if (list_has_task(&god_list, t)) {
				found = true;
				break;
			}
		}
	}
	spin_unlock_irqrestore(&authority_lock, flags);
	return found;
}

enum hermes_priv hermes_priv_of_current(void)
{
	bool god;

	rcu_read_lock();
	god = chain_has_god(current);
	rcu_read_unlock();
	if (god)
		return HERMES_PRIV_GOD;
	return ns_capable_noaudit(&init_user_ns, CAP_SYS_ADMIN) ? HERMES_PRIV_LIMITLESS : HERMES_PRIV_NORMAL;
}

static long pid_list_add(struct list_head *head, pid_t nr)
{
	struct pid_entry *e = kzalloc(sizeof(*e), GFP_KERNEL);
	struct pid *pid;
	unsigned long flags;

	if (!e)
		return -ENOMEM;
	pid = find_get_pid(nr);
	if (!pid) {
		kfree(e);
		return -ESRCH;
	}
	e->pid = pid;
	spin_lock_irqsave(&authority_lock, flags);
	list_add(&e->node, head);
	spin_unlock_irqrestore(&authority_lock, flags);
	return 0;
}

static int pid_list_del(struct list_head *head, struct pid *pid)
{
	struct pid_entry *e, *tmp;
	unsigned long flags;
	int removed = 0;
	LIST_HEAD(gone);

	spin_lock_irqsave(&authority_lock, flags);
	list_for_each_entry_safe(e, tmp, head, node)
		if (!pid || e->pid == pid) {
			list_move(&e->node, &gone);
			removed++;
		}
	spin_unlock_irqrestore(&authority_lock, flags);
	list_for_each_entry_safe(e, tmp, &gone, node) {
		put_pid(e->pid);
		kfree(e);
	}
	return removed;
}

long hermes_god_enter(pid_t nr)
{
	long ret = pid_list_add(&god_list, nr);

	if (!ret)
		hermes_event("privilege: godmode granted to pid %d by uid %u", nr,
			     from_kuid(&init_user_ns, current_uid()));
	return ret;
}

long hermes_god_exit(pid_t nr)
{
	struct pid *pid;
	int n = 0;

	if (nr <= 0) {
		/* Drop every grant in the caller's ancestor chain. */
		struct task_struct *t;
		struct pid *found[16];
		int i, c = 0;
		unsigned long flags;
		struct pid_entry *e;

		rcu_read_lock();
		spin_lock_irqsave(&authority_lock, flags);
		for (t = current->group_leader; t && !is_global_init(t) && t->pid && c < 16;
		     t = rcu_dereference(t->real_parent)->group_leader)
			list_for_each_entry(e, &god_list, node)
				if (pid_task(e->pid, PIDTYPE_TGID) == t && c < 16)
					found[c++] = get_pid(e->pid);
		spin_unlock_irqrestore(&authority_lock, flags);
		rcu_read_unlock();
		for (i = 0; i < c; i++) {
			n += pid_list_del(&god_list, found[i]);
			put_pid(found[i]);
		}
	} else {
		pid = find_get_pid(nr);
		if (!pid)
			return -ESRCH;
		if (pid_task(pid, PIDTYPE_TGID) != current->group_leader && !capable(CAP_SYS_ADMIN)) {
			put_pid(pid);
			return -EPERM;
		}
		n = pid_list_del(&god_list, pid);
		put_pid(pid);
	}
	if (n)
		hermes_event("privilege: godmode released (%d grant%s) by pid %d", n, n == 1 ? "" : "s",
			     task_tgid_vnr(current));
	return n;
}

long hermes_protect(pid_t nr, bool on)
{
	struct pid *pid;
	long ret = 0;

	if (on)
		ret = pid_list_add(&protected_list, nr);
	else {
		pid = find_get_pid(nr);
		if (!pid)
			return -ESRCH;
		pid_list_del(&protected_list, pid);
		put_pid(pid);
	}
	if (!ret)
		hermes_event("process: pid %d %s essential", nr, on ? "marked" : "unmarked");
	return ret;
}

void hermes_proc_seq_protected(struct seq_file *m)
{
	struct pid_entry *e;
	unsigned long flags;

	seq_puts(m, "# Essential processes (never terminated by any tier), plus kernel threads and init\n");
	rcu_read_lock();
	spin_lock_irqsave(&authority_lock, flags);
	list_for_each_entry(e, &protected_list, node) {
		struct task_struct *p = pid_task(e->pid, PIDTYPE_TGID);

		if (p)
			seq_printf(m, "%d %s\n", pid_vnr(e->pid), p->comm);
	}
	spin_unlock_irqrestore(&authority_lock, flags);
	rcu_read_unlock();
}

/* Must hold rcu_read_lock. */
static bool is_protected(struct task_struct *p)
{
	struct task_struct *t;
	unsigned long flags;
	bool prot;

	if ((p->flags & PF_KTHREAD) || is_global_init(p) || p->pid == 0)
		return true;
	spin_lock_irqsave(&authority_lock, flags);
	prot = list_has_task(&protected_list, p);
	spin_unlock_irqrestore(&authority_lock, flags);
	if (prot)
		return true;
	/* The caller's own ancestry: killing it would take down the shell that issued the command. */
	for (t = current->group_leader; t && !is_global_init(t) && t->pid;
	     t = rcu_dereference(t->real_parent)->group_leader)
		if (t == p)
			return true;
	return false;
}

static bool may_signal(struct task_struct *p)
{
	const struct cred *c = current_cred(), *tc = __task_cred(p);

	return uid_eq(c->euid, tc->suid) || uid_eq(c->euid, tc->uid) ||
	       uid_eq(c->uid, tc->suid) || uid_eq(c->uid, tc->uid) ||
	       ns_capable_noaudit(&init_user_ns, CAP_KILL);
}

static bool in_set(struct pid **set, int n, struct pid *pid)
{
	int i;

	for (i = 0; i < n; i++)
		if (set[i] == pid)
			return true;
	return false;
}

/* Must hold tasklist_lock for read. */
static int collect(struct task_struct *root, u32 tier, struct pid **set, bool *trunc)
{
	struct task_struct *p, *child;
	struct pid *pg = NULL, *sid = NULL;
	int n = 0, i;

	set[n++] = get_pid(task_tgid(root));
	if (tier >= HERMES_TERM_PURGE) {
		/* Breadth-first over children; `set` doubles as the work queue. */
		for (i = 0; i < n; i++) {
			struct task_struct *cur = pid_task(set[i], PIDTYPE_TGID), *th;

			if (!cur)
				continue;
			for_each_thread(cur, th) {
				list_for_each_entry(child, &th->children, sibling) {
					struct pid *cp = task_tgid(child);

					if (n >= MAX_TARGETS) {
						*trunc = true;
						break;
					}
					if (!in_set(set, n, cp))
						set[n++] = get_pid(cp);
				}
			}
			if (tier == HERMES_TERM_PURGE)
				break; /* direct children only */
		}
	}
	if (tier == HERMES_TERM_EVISCERATE) {
		int base = n;

		for (i = 0; i < base; i++) {
			struct task_struct *cur = pid_task(set[i], PIDTYPE_TGID);

			if (!cur)
				continue;
			pg = task_pgrp(cur);
			sid = task_session(cur);
			/* Only groups and sessions the tree leads: never the caller's or an unrelated one. */
			for_each_process(p) {
				if (n >= MAX_TARGETS) {
					*trunc = true;
					break;
				}
				if (((task_pgrp(p) == pg && pid_task(pg, PIDTYPE_PGID) && task_tgid(cur) == pg) ||
				     (task_session(p) == sid && task_tgid(cur) == sid)) && !in_set(set, n, task_tgid(p)))
					set[n++] = get_pid(task_tgid(p));
			}
		}
	}
	return n;
}

long hermes_terminate(pid_t nr, u32 tier, struct hermes_term_result __user *ures)
{
	struct hermes_term_result res = { };
	struct task_struct *root;
	struct pid **set;
	bool trunc = false, root_prot;
	int n, i;
	long ret = 0;

	if (tier < HERMES_TERM_END || tier > HERMES_TERM_EVISCERATE)
		return -EINVAL;
	if (tier >= HERMES_TERM_KILL && tier <= HERMES_TERM_OBLITERATE && !capable(CAP_KILL))
		return -EPERM;
	if (tier == HERMES_TERM_EVISCERATE && hermes_priv_of_current() != HERMES_PRIV_GOD)
		return -EACCES;
	if (nr <= 0)
		return -EINVAL; /* "all processes" is a userspace loop with its own confirmation */
	set = kvmalloc_array(MAX_TARGETS, sizeof(*set), GFP_KERNEL);
	if (!set)
		return -ENOMEM;
	rcu_read_lock();
	read_lock(&tasklist_lock);
	root = find_task_by_vpid(nr);
	if (root && !thread_group_leader(root))
		root = root->group_leader;
	if (!root) {
		read_unlock(&tasklist_lock);
		rcu_read_unlock();
		kvfree(set);
		return -ESRCH;
	}
	root_prot = is_protected(root);
	n = root_prot ? 0 : collect(root, tier, set, &trunc);
	read_unlock(&tasklist_lock);
	rcu_read_unlock();
	if (root_prot) {
		res.protected = 1;
		ret = -EPERM;
	}
	/* Deepest last in the queue: signal leaves first so parents cannot respawn them. */
	for (i = n - 1; i >= 0; i--) {
		struct task_struct *p;
		bool prot, may;

		rcu_read_lock();
		p = pid_task(set[i], PIDTYPE_TGID);
		if (!p) {
			rcu_read_unlock();
			put_pid(set[i]);
			continue;
		}
		prot = is_protected(p);
		may = may_signal(p);
		rcu_read_unlock();
		if (prot)
			res.protected++;
		else if (!may)
			res.denied++;
		else if (tier <= HERMES_TERM_TERMINATE) {
			if (tier == HERMES_TERM_TERMINATE)
				kill_pid(set[i], SIGCONT, 1);
			if (!kill_pid(set[i], SIGTERM, 1))
				res.signalled++;
		} else if (!kill_pid(set[i], SIGKILL, 1)) {
			res.signalled++;
		}
		put_pid(set[i]);
	}
	kvfree(set);
	res.truncated = trunc;
	hermes_event("terminate: tier %u pid %d by uid %u: signalled %u protected %u denied %u", tier, nr,
		     from_kuid(&init_user_ns, current_uid()), res.signalled, res.protected, res.denied);
	if (ures && copy_to_user(ures, &res, sizeof(res)))
		return -EFAULT;
	if (!ret && !res.signalled && res.denied)
		ret = -EPERM;
	return ret ?: res.signalled;
}
