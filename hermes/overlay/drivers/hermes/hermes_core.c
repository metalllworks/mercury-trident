// SPDX-License-Identifier: GPL-2.0
/* Hermes core: boot modes, event log, /proc/hermes, module and panic observers. */
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/moduleparam.h>
#include <linux/notifier.h>
#include <linux/panic_notifier.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/spinlock.h>
#include <linux/string.h>
#include <linux/timekeeping.h>
#include <linux/utsname.h>
#include <linux/sched/stat.h>
#include <linux/mm.h>
#include <linux/hermes_drivelock.h>
#include <linux/hermes_identity.h>
#include "hermes.h"

#define HLOG_LINES 1024
#define HLOG_WIDTH 192
struct hlog_line { u64 ns; char txt[HLOG_WIDTH]; };
static struct hlog_line *hlog;
static unsigned long hlog_head; /* total lines ever written */
static DEFINE_RAW_SPINLOCK(hlog_lock);

void hermes_event(const char *fmt, ...)
{
	unsigned long flags;
	struct hlog_line *l;
	va_list ap;

	if (!hlog)
		return;
	raw_spin_lock_irqsave(&hlog_lock, flags);
	l = &hlog[hlog_head % HLOG_LINES];
	l->ns = ktime_get_boottime_ns();
	va_start(ap, fmt);
	vscnprintf(l->txt, sizeof(l->txt), fmt, ap);
	va_end(ap);
	hlog_head++;
	raw_spin_unlock_irqrestore(&hlog_lock, flags);
}

/* hermes.mode=full|text|kernel|recovery|safe on the kernel command line, set by Merloader. */
static enum hermes_boot_mode boot_mode = HERMES_MODE_FULL;
static const char * const mode_names[] = { "full", "text", "kernel", "recovery", "safe" };
enum hermes_boot_mode hermes_boot_mode(void) { return boot_mode; }
const char *hermes_boot_mode_name(void) { return mode_names[boot_mode]; }
static int __init hermes_mode_setup(char *s)
{
	int i = match_string(mode_names, ARRAY_SIZE(mode_names), s);

	if (i >= 0)
		boot_mode = i;
	else
		pr_warn("hermes: unknown boot mode '%s', using full\n", s);
	return 1;
}
__setup("hermes.mode=", hermes_mode_setup);

/* Reading the log is privileged: it records who terminated what. */
static int log_show(struct seq_file *m, void *v)
{
	unsigned long i, start, head;
	struct hlog_line *copy;
	unsigned long flags;

	copy = kvmalloc_array(HLOG_LINES, sizeof(*copy), GFP_KERNEL);
	if (!copy)
		return -ENOMEM;
	raw_spin_lock_irqsave(&hlog_lock, flags);
	memcpy(copy, hlog, HLOG_LINES * sizeof(*copy));
	head = hlog_head;
	raw_spin_unlock_irqrestore(&hlog_lock, flags);
	start = head > HLOG_LINES ? head - HLOG_LINES : 0;
	for (i = start; i < head; i++) {
		struct hlog_line *l = &copy[i % HLOG_LINES];
		u64 ns = l->ns;
		u32 rem = do_div(ns, 1000000000);

		seq_printf(m, "[%6llu.%06u] %s\n", ns, rem / 1000, l->txt);
	}
	kvfree(copy);
	return 0;
}
static int version_show(struct seq_file *m, void *v)
{
	seq_printf(m, "Hermes %d.%d.%d \"%s\"\nabi: %d\nlinux_base: %s\nrelease: %s\nmode: %s\n",
		   HERMES_MAJOR, HERMES_MINOR, HERMES_PATCH, HERMES_CODENAME, HERMES_ABI_VERSION,
		   init_uts_ns.name.release, utsname()->release, hermes_boot_mode_name());
	return 0;
}
static int mode_show(struct seq_file *m, void *v) { seq_printf(m, "%s\n", hermes_boot_mode_name()); return 0; }
static int priv_show(struct seq_file *m, void *v)
{
	static const char * const n[] = { "normal", "limitless", "godmode" };

	seq_printf(m, "%s\n", n[hermes_priv_of_current()]);
	return 0;
}
static int iface_show(struct seq_file *m, void *v) { hermes_gate_seq_show(m); return 0; }
static int prot_show(struct seq_file *m, void *v) { hermes_proc_seq_protected(m); return 0; }
extern int hermes_rotation;
static int rotation_show(struct seq_file *m, void *v) { seq_printf(m, "%d\n", hermes_rotation); return 0; }
static int stats_show(struct seq_file *m, void *v)
{
	struct sysinfo si;

	si_meminfo(&si);
	seq_printf(m, "tasks_total: %lu\ntasks_running: %u\nforks_since_boot: %lu\nram_total_kb: %lu\nram_free_kb: %lu\nevents_logged: %lu\n",
		   (unsigned long)nr_threads, nr_running(), total_forks,
		   si.totalram << (PAGE_SHIFT - 10), si.freeram << (PAGE_SHIFT - 10), hlog_head);
	return 0;
}

static int hermes_module_event(struct notifier_block *nb, unsigned long action, void *data)
{
	struct module *mod = data;

	if (action == MODULE_STATE_LIVE)
		hermes_event("driver: loaded %s%s%s", mod->name, mod->version ? " version " : "", mod->version ?: "");
	else if (action == MODULE_STATE_GOING)
		hermes_event("driver: unloaded %s", mod->name);
	return NOTIFY_DONE;
}
static struct notifier_block hermes_module_nb = { .notifier_call = hermes_module_event };

static int hermes_panic_event(struct notifier_block *nb, unsigned long action, void *data)
{
	hermes_event("PANIC: %s", (const char *)data);
	return NOTIFY_DONE;
}
static struct notifier_block hermes_panic_nb = { .notifier_call = hermes_panic_event, .priority = INT_MAX };

static int __init hermes_init(void)
{
	struct proc_dir_entry *d;

	hlog = kvcalloc(HLOG_LINES, sizeof(*hlog), GFP_KERNEL);
	if (!hlog)
		return -ENOMEM;
	d = proc_mkdir("hermes", NULL);
	if (!d)
		return -ENOMEM;
	proc_create_single("version", 0444, d, version_show);
	proc_create_single("mode", 0444, d, mode_show);
	proc_create_single("rotation", 0444, d, rotation_show);
	hermes_identity_proc(d);
	hermes_drivelock_proc(d);
	proc_create_single("privilege", 0444, d, priv_show);
	proc_create_single("interface", 0444, d, iface_show);
	proc_create_single("stats", 0444, d, stats_show);
	proc_create_single("protected", 0444, d, prot_show);
	proc_create_single("log", 0400, d, log_show);
	register_module_notifier(&hermes_module_nb);
	atomic_notifier_chain_register(&panic_notifier_list, &hermes_panic_nb);
	hermes_event("Hermes %d.%d.%d \"%s\" up, ABI %d, mode %s", HERMES_MAJOR, HERMES_MINOR, HERMES_PATCH,
		     HERMES_CODENAME, HERMES_ABI_VERSION, hermes_boot_mode_name());
	pr_info("Hermes %d.%d.%d \"%s\" kernel core: MSI ABI %d, boot mode %s\n", HERMES_MAJOR, HERMES_MINOR,
		HERMES_PATCH, HERMES_CODENAME, HERMES_ABI_VERSION, hermes_boot_mode_name());
	return 0;
}
core_initcall(hermes_init);
