/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _LINUX_HERMES_DRIVELOCK_H
#define _LINUX_HERMES_DRIVELOCK_H
struct bio;
struct proc_dir_entry;
#ifdef CONFIG_HERMES
bool hermes_drivelock_denies(struct bio *bio);
void hermes_drivelock_proc(struct proc_dir_entry *d);
#else
static inline bool hermes_drivelock_denies(struct bio *bio) { return false; }
#endif
#endif
