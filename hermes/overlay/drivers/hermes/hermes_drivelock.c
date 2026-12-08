// SPDX-License-Identifier: GPL-2.0
/*
 * Hermes drive lock. On the Mercury USB, nothing in the live session may change this computer's own drives,
 * whoever asks: once sealed, Hermes refuses every write to a disk that isn't on the allow list (the USB
 * stick itself), plus RAM-backed devices. Sealing lasts until the next boot; not even root can lift it.
 * /proc/hermes/drivelock: "allow MAJ:MIN" (before sealing), "seal", and a read-out of the state.
 */
#include <linux/bio.h>
#include <linux/blkdev.h>
#include <linux/capability.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/uaccess.h>
#include <linux/hermes_drivelock.h>
#include "hermes.h"

#define HDL_MAX 16
static dev_t hdl_allow[HDL_MAX];
static int hdl_n;
static bool hdl_sealed;
static atomic_long_t hdl_refused = ATOMIC_LONG_INIT(0);
static DEFINE_SPINLOCK(hdl_lock);

static bool ram_backed(struct gendisk *d)
{
	return !strncmp(d->disk_name, "loop", 4) || !strncmp(d->disk_name, "zram", 4) || !strncmp(d->disk_name, "ram", 3);
}

bool hermes_drivelock_denies(struct bio *bio)
{
	struct gendisk *d;
	dev_t dt;
	int i;

	if (likely(!READ_ONCE(hdl_sealed)) || !op_is_write(bio_op(bio)) || !bio->bi_bdev)
		return false;
	d = bio->bi_bdev->bd_disk;
	if (ram_backed(d))
		return false;
	dt = disk_devt(d);
	for (i = 0; i < READ_ONCE(hdl_n); i++)
		if (hdl_allow[i] == dt)
			return false;
	if (atomic_long_inc_return(&hdl_refused) < 20)
		pr_warn_ratelimited("hermes: drive lock refused a write to %s (live session)\n", d->disk_name);
	return true;
}

static int hdl_show(struct seq_file *m, void *v)
{
	int i;

	seq_printf(m, "state %s\nrefused_writes %ld\n", hdl_sealed ? "sealed" : "open", atomic_long_read(&hdl_refused));
	for (i = 0; i < hdl_n; i++)
		seq_printf(m, "allow %u:%u\n", MAJOR(hdl_allow[i]), MINOR(hdl_allow[i]));
	return 0;
}

static int hdl_open(struct inode *inode, struct file *f) { return single_open(f, hdl_show, NULL); }

static ssize_t hdl_write(struct file *f, const char __user *ubuf, size_t len, loff_t *off)
{
	char buf[32];
	unsigned int maj, min;
	int ret = len;

	if (!capable(CAP_SYS_ADMIN))
		return -EPERM;
	if (len >= sizeof(buf))
		return -EINVAL;
	if (copy_from_user(buf, ubuf, len))
		return -EFAULT;
	buf[len] = 0;
	spin_lock(&hdl_lock);
	if (hdl_sealed)
		ret = -EPERM;
	else if (!strncmp(buf, "seal", 4)) {
		WRITE_ONCE(hdl_sealed, true);
		hermes_event("drivelock: sealed with %d allowed disk(s)", hdl_n);
	} else if (sscanf(buf, "allow %u:%u", &maj, &min) == 2 && hdl_n < HDL_MAX) {
		hdl_allow[hdl_n] = MKDEV(maj, min);
		WRITE_ONCE(hdl_n, hdl_n + 1);
	} else
		ret = -EINVAL;
	spin_unlock(&hdl_lock);
	return ret;
}

static const struct proc_ops hdl_ops = {
	.proc_open = hdl_open, .proc_read = seq_read, .proc_lseek = seq_lseek, .proc_release = single_release, .proc_write = hdl_write,
};

void hermes_drivelock_proc(struct proc_dir_entry *d)
{
	proc_create("drivelock", 0644, d, &hdl_ops);
}
