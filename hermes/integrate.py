#!/usr/bin/env python3
"""Integrates Hermes into a pristine Linux tree. Every edit asserts its context, so a mismatched base fails loudly."""
import sys, shutil, os
T, HERE = sys.argv[1], os.path.dirname(os.path.abspath(__file__))
def edit(path, old, new, count=1):
    p = os.path.join(T, path); s = open(p).read()
    if new in s: return
    assert s.count(old) >= 1, f"context not found in {path}: {old[:60]!r}"
    open(p, "w").write(s.replace(old, new, count))
shutil.copytree(os.path.join(HERE, "overlay"), T, dirs_exist_ok=True)
edit("drivers/Kconfig", 'menu "Device Drivers"\n', 'menu "Device Drivers"\n\nsource "drivers/hermes/Kconfig"\n')
edit("drivers/Makefile", "obj-$(CONFIG_S390)\t\t+= s390/\n", "obj-$(CONFIG_S390)\t\t+= s390/\nobj-$(CONFIG_HERMES)\t\t+= hermes/\n")
p = os.path.join(T, "arch/x86/entry/syscalls/syscall_64.tbl"); s = open(p).read()
if "mercury_call" not in s:
    open(p, "a").write("#\n# Hermes: the Mercury System Interface gate.\n#\n600\t64\tmercury_call\t\tsys_mercury_call\n")
# arm64 (and the other generic-table architectures) take the same number from scripts/syscall.tbl.
p = os.path.join(T, "scripts/syscall.tbl"); s = open(p).read()
if "mercury_call" not in s:
    open(p, "a").write("# Hermes: the Mercury System Interface gate.\n600\t64\tmercury_call\t\t\tsys_mercury_call\n")
edit("include/linux/syscalls.h", "asmlinkage long sys_ni_syscall(void);\n",
     "asmlinkage long sys_ni_syscall(void);\nasmlinkage long sys_mercury_call(u32 abi, u32 id, const u64 __user *uargs);\n")
edit("kernel/sys_ni.c", "COND_SYSCALL(io_setup);", "COND_SYSCALL(mercury_call);\nCOND_SYSCALL(io_setup);")
# Live panic countdown
edit("include/linux/panic.h", "extern long (*panic_blink)(int state);\n",
     "extern long (*panic_blink)(int state);\n/* Hermes: called once a second during the reboot countdown with the seconds remaining. */\nextern void (*hermes_panic_tick)(int seconds_left);\n")
edit("kernel/panic.c", "long (*panic_blink)(int state);\nEXPORT_SYMBOL(panic_blink);\n",
     "long (*panic_blink)(int state);\nEXPORT_SYMBOL(panic_blink);\nvoid (*hermes_panic_tick)(int seconds_left);\nEXPORT_SYMBOL(hermes_panic_tick);\n")
edit("kernel/panic.c", """		for (i = 0; i < panic_timeout * 1000; i += PANIC_TIMER_STEP) {
			touch_nmi_watchdog();
""", """		for (i = 0; i < panic_timeout * 1000; i += PANIC_TIMER_STEP) {
			touch_nmi_watchdog();
			if (hermes_panic_tick) {
				/* panic_blink can add delays to i, so compare whole seconds rather than testing i % 1000. */
				static int hermes_last_left = -1;
				int hermes_left = panic_timeout - i / 1000;

				if (hermes_left != hermes_last_left) {
					hermes_last_left = hermes_left;
					hermes_panic_tick(hermes_left);
				}
			}
""")
# WSOD
wsod = open(os.path.join(HERE, "drm_panic_wsod.inc")).read()
edit("drivers/gpu/drm/drm_panic.c", "static void draw_panic_dispatch(struct drm_scanout_buffer *sb)\n{\n", wsod +
     "static void draw_panic_dispatch(struct drm_scanout_buffer *sb)\n{\n\tif (!strcmp(drm_panic_screen, \"wsod\")) {\n\t\tdraw_panic_hermes_wsod(sb);\n\t\treturn;\n\t}\n")
edit("drivers/gpu/drm/drm_panic.c", "	if (detail->reason == KMSG_DUMP_PANIC)\n		draw_panic_plane(plane, detail->description);\n",
     "	if (detail->reason == KMSG_DUMP_PANIC) {\n		draw_panic_plane(plane, detail->description);\n		hermes_wsod_register_plane(plane);\n	}\n")
edit("drivers/gpu/drm/drm_panic.c", '"Choose what will be displayed by drm_panic, \'user\' or \'kmsg\' [default="',
     '"Choose what will be displayed by drm_panic, \'wsod\', \'user\' or \'kmsg\' [default="')
# Ctrl+R on text screens: one quarter turn of every text console (called from drivers/hermes/hermes_rotate.c)
edit("drivers/video/fbdev/core/fbcon.c", "static ssize_t rotate_all_store(struct device *device,\n", """/* Hermes: turns every text console a quarter turn clockwise. Returns the new rotation, or -1. */
int hermes_fbcon_rotate_step(void)
{
	struct fb_info *info;
	int idx, rotate = -1;

	console_lock();
	idx = con2fb_map[fg_console];
	if (idx != -1 && fbcon_registered_fb[idx]) {
		info = fbcon_registered_fb[idx];
		rotate = (fbcon_get_rotate(info) + 1) % 4;
		fbcon_rotate_all(info, rotate);
	}
	console_unlock();
	return rotate;
}

static ssize_t rotate_all_store(struct device *device,\n""")
# Identity: system checkers see "Hermes"; programs and scripts keep the "Linux" ABI name (see hermes_identity()).
edit("kernel/sys.c", """	memcpy(&tmp, utsname(), sizeof(tmp));
	up_read(&uts_sem);
	if (copy_to_user(name, &tmp, sizeof(tmp)))
		return -EFAULT;
""", """	memcpy(&tmp, utsname(), sizeof(tmp));
	up_read(&uts_sem);
	hermes_identity(&tmp);
	if (copy_to_user(name, &tmp, sizeof(tmp)))
		return -EFAULT;
""")
edit("kernel/sys.c", "#include <linux/export.h>\n", "#include <linux/export.h>\n#include <linux/hermes_identity.h>\n")
edit("fs/proc/version.c", "\t\tutsname()->sysname,", "\t\t\"Hermes\",")
edit("init/version-timestamp.c", '"Linux version " UTS_RELEASE', '"Hermes version " UTS_RELEASE')
edit("scripts/mkcompile_h", 'CC_VERSION="$2"', 'CC_VERSION="$(echo "$2" | sed -E \'s/ \\((Debian|Ubuntu)[^)]*\\)//\')"')
# Drive lock: refuse writes to locked disks at the single entry point every block write passes through
edit("block/blk-core.c", "	if (should_fail_bio(bio))\n		goto end_io;\n	bio_check_ro(bio);", "	if (should_fail_bio(bio))\n		goto end_io;\n	if (hermes_drivelock_denies(bio))\n		goto not_supported;\n	bio_check_ro(bio);")
edit("block/blk-core.c", "#include <linux/blk-crypto.h>\n", "#include <linux/blk-crypto.h>\n#include <linux/hermes_drivelock.h>\n")
# kernel.ostype follows the same identity rule as uname()
edit("kernel/utsname_sysctl.c", "	memcpy(tmp_data, get_uts(table), sizeof(tmp_data));\n	up_read(&uts_sem);\n", "	memcpy(tmp_data, get_uts(table), sizeof(tmp_data));\n	up_read(&uts_sem);\n	if (!write && !strcmp(table->procname, \"ostype\") && hermes_identity_wanted())\n		strscpy(tmp_data, \"Hermes\", sizeof(tmp_data));\n")
edit("kernel/utsname_sysctl.c", "#include <linux/export.h>\n", "#include <linux/export.h>\n#include <linux/hermes_identity.h>\n")
print("hermes integrated")
