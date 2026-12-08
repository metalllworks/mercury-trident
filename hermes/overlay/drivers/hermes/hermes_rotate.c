// SPDX-License-Identifier: GPL-2.0
/*
 * Hermes screen rotation: Ctrl+R on a text screen turns every text console a quarter turn clockwise.
 * Works wherever the kernel owns the screen (text-only mode, Hermes mode, recovery, boot messages).
 * When a graphical session owns the display (KD_GRAPHICS) the keys pass through untouched and
 * Trident rotates the picture itself. The current turn is in /proc/hermes/rotation (0-3).
 */
#include <linux/input.h>
#include <linux/module.h>
#include <linux/slab.h>
#include <linux/workqueue.h>
#include <linux/kd.h>
#include <linux/tty.h>
#include <linux/console.h>
#include <linux/console_struct.h>
#include <linux/vt_kern.h>
#include "hermes.h"

extern int hermes_fbcon_rotate_step(void);
static bool hr_ctrl_l, hr_ctrl_r;
int hermes_rotation;

static void hr_work_fn(struct work_struct *w)
{
	int r = hermes_fbcon_rotate_step();

	if (r >= 0) {
		hermes_rotation = r;
		pr_info("hermes: Ctrl+R turned the text screens to %d degrees\n", r * 90);
	}
}
static DECLARE_WORK(hr_work, hr_work_fn);

static bool hr_text_console(void)
{
	struct vc_data *vc = vc_cons[fg_console].d;

	return vc && vc->vc_mode == KD_TEXT;
}

static bool hr_filter(struct input_handle *h, unsigned int type, unsigned int code, int value)
{
	if (type != EV_KEY)
		return false;
	if (code == KEY_LEFTCTRL) {
		hr_ctrl_l = value != 0;
		return false;
	}
	if (code == KEY_RIGHTCTRL) {
		hr_ctrl_r = value != 0;
		return false;
	}
	if (code == KEY_R && (hr_ctrl_l || hr_ctrl_r) && hr_text_console()) {
		if (value == 1)
			schedule_work(&hr_work);
		return true;	/* the console never sees this Ctrl+R */
	}
	return false;
}

static int hr_connect(struct input_handler *handler, struct input_dev *dev, const struct input_device_id *id)
{
	struct input_handle *h = kzalloc(sizeof(*h), GFP_KERNEL);
	int err;

	if (!h)
		return -ENOMEM;
	h->dev = dev;
	h->handler = handler;
	h->name = "hermes-rotate";
	err = input_register_handle(h);
	if (err)
		goto free;
	err = input_open_device(h);
	if (err)
		goto unreg;
	return 0;
unreg:
	input_unregister_handle(h);
free:
	kfree(h);
	return err;
}

static void hr_disconnect(struct input_handle *h)
{
	input_close_device(h);
	input_unregister_handle(h);
	kfree(h);
}

static const struct input_device_id hr_ids[] = {
	{
		.flags = INPUT_DEVICE_ID_MATCH_EVBIT | INPUT_DEVICE_ID_MATCH_KEYBIT,
		.evbit = { [BIT_WORD(EV_KEY)] = BIT_MASK(EV_KEY) },
		.keybit = { [BIT_WORD(KEY_R)] = BIT_MASK(KEY_R) },
	},
	{ },
};

static struct input_handler hr_handler = {
	.filter = hr_filter,
	.connect = hr_connect,
	.disconnect = hr_disconnect,
	.name = "hermes-rotate",
	.id_table = hr_ids,
};

static int __init hermes_rotate_init(void)
{
	return input_register_handler(&hr_handler);
}
late_initcall(hermes_rotate_init);

static int __init hermes_rotate_param(char *s)
{
	int v;

	if (!kstrtoint(s, 0, &v) && v >= 0 && v < 4)
		hermes_rotation = v;
	return 1;
}
__setup("hermes.rotate=", hermes_rotate_param);
