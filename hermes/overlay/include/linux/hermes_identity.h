/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _LINUX_HERMES_IDENTITY_H
#define _LINUX_HERMES_IDENTITY_H
#include <linux/utsname.h>
struct proc_dir_entry;
#ifdef CONFIG_HERMES
void hermes_identity(struct new_utsname *u);
bool hermes_identity_wanted(void);
void hermes_identity_proc(struct proc_dir_entry *d);
#else
static inline void hermes_identity(struct new_utsname *u) { }
static inline bool hermes_identity_wanted(void) { return false; }
#endif
#endif
