/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _DRIVERS_HERMES_H
#define _DRIVERS_HERMES_H
#include <linux/types.h>
#include <linux/hermes.h>
#define HERMES_MAJOR 1
#define HERMES_MINOR 0
#define HERMES_PATCH 0
#define HERMES_CODENAME "Trident"
__printf(1, 2) void hermes_event(const char *fmt, ...);
enum hermes_boot_mode hermes_boot_mode(void);
const char *hermes_boot_mode_name(void);
enum hermes_priv hermes_priv_of_current(void);
long hermes_god_enter(pid_t nr);
long hermes_god_exit(pid_t nr);
long hermes_terminate(pid_t nr, u32 tier, struct hermes_term_result __user *res);
long hermes_protect(pid_t nr, bool on);
void hermes_proc_seq_protected(struct seq_file *m);
void hermes_gate_seq_show(struct seq_file *m);
#endif
