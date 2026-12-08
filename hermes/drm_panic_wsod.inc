/*
 * Hermes: the Mercury White Screen of Death, drawn by the kernel itself when it panics.
 * Layout follows WSOD.png. Runs in panic context: no allocation, no sleeping, static buffers only.
 * It never claims files are safe, because a panicking kernel cannot know that.
 */
#include <linux/panic.h>
static char wsod_detail[96];
static char wsod_code[7];
static struct drm_plane *wsod_planes[8];
static int wsod_nplanes;

static void wsod_make_code(const char *s)
{
	static const char alphabet[] = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
	u32 h = 2166136261u;
	int i;

	for (; *s; s++)
		h = (h ^ (u8)*s) * 16777619u;
	for (i = 0; i < 6; i++) {
		wsod_code[i] = alphabet[h & 31];
		h = (h >> 5) | (h << 27);
	}
	wsod_code[6] = 0;
}

static const struct font_desc *wsod_font(struct drm_scanout_buffer *sb)
{
	const struct font_desc *f = sb->width >= 1280 ? find_font("TER16x32") : NULL;

	return f ?: get_default_font(sb->width, sb->height, NULL, NULL);
}

static void wsod_text(struct drm_scanout_buffer *sb, const struct font_desc *font, int x, int y,
		      const char *s, unsigned int scale, bool bold, u32 color)
{
	size_t pitch = DIV_ROUND_UP(font->width, 8);
	struct drm_rect r;
	const u8 *src;

	for (; *s && x + font->width * scale <= sb->width; s++, x += font->width * scale) {
		src = drm_draw_get_char_bitmap(font, *s, pitch);
		r = DRM_RECT_INIT(x, y, font->width * scale, font->height * scale);
		drm_panic_blit(sb, &r, src, pitch, scale, color);
		if (bold) {
			r = DRM_RECT_INIT(x + 1, y, font->width * scale, font->height * scale);
			drm_panic_blit(sb, &r, src, pitch, scale, color);
		}
	}
}

/* Returns the row of the countdown line, shared by the first draw and the per-second redraw. */
#define WSOD_COUNTDOWN_ROW 13
static void wsod_draw_countdown(struct drm_scanout_buffer *sb, const struct font_desc *font,
				int seconds, u32 fg, u32 bg)
{
	struct drm_rect r = DRM_RECT_INIT(0, WSOD_COUNTDOWN_ROW * font->height, sb->width, font->height);
	int mx = 2 * font->width;
	char line[96];

	if (seconds > 60 && seconds % 60)
		snprintf(line, sizeof(line), "Mercury will restart in %d minute%s %d second%s. If it can't restart,",
			 seconds / 60, seconds / 60 == 1 ? "" : "s", seconds % 60, seconds % 60 == 1 ? "" : "s");
	else if (seconds >= 60)
		snprintf(line, sizeof(line), "Mercury will restart in %d minute%s. If it can't restart,",
			 seconds / 60, seconds / 60 == 1 ? "" : "s");
	else if (seconds > 0)
		snprintf(line, sizeof(line), "Mercury will restart in %d second%s. If it can't restart,",
			 seconds, seconds == 1 ? "" : "s");
	else if (seconds == 0)
		snprintf(line, sizeof(line), "Mercury is restarting now. If it can't restart,");
	else
		snprintf(line, sizeof(line), "Hold the power button, then turn the computer on again. If it can't restart,");
	drm_panic_fill(sb, &r, bg);
	wsod_text(sb, font, mx, WSOD_COUNTDOWN_ROW * font->height, line, 1, false, fg);
}

static void draw_panic_hermes_wsod(struct drm_scanout_buffer *sb)
{
	u32 fg = drm_draw_color_from_xrgb8888(0x000000, sb->format->format);
	u32 bg = drm_draw_color_from_xrgb8888(0xffffff, sb->format->format);
	const struct font_desc *font = wsod_font(sb);
	struct drm_rect screen = DRM_RECT_INIT(0, 0, sb->width, sb->height);
	const struct drm_panic_line *d = &panic_msg[panic_msg_lines - 1];
	int fh, fw, mx, cx;
	char line[120];

	if (!font)
		return;
	fh = font->height;
	fw = font->width;
	mx = 2 * fw;
	cx = mx + 3 * fw * 5 + 2 * fw;
	if (!wsod_detail[0]) {
		size_t n = d->txt ? min_t(size_t, d->len, sizeof(wsod_detail) - 1) : 0;

		if (n)
			memcpy(wsod_detail, d->txt, n);
		else
			strscpy(wsod_detail, "unknown", sizeof(wsod_detail));
		wsod_detail[n ?: 7] = 0;
		wsod_make_code(wsod_detail);
	}
	/* Lines stay within 78 columns, so nothing is cut off at 1280 pixels with the 16x32 font. */
	drm_panic_fill(sb, &screen, bg);
	wsod_text(sb, font, mx, fh / 2, "Well, this is embarrassing.", 2, true, fg);
	wsod_text(sb, font, mx, 3 * fh, "Mercury hit a problem it couldn't recover from, so it's going to restart", 1, false, fg);
	wsod_text(sb, font, mx, 4 * fh, "safely. Anything that wasn't saved may be lost.", 1, false, fg);
	wsod_text(sb, font, mx, 6 * fh, ">:(", 5, true, fg);
	wsod_text(sb, font, cx, 6 * fh, "What happened:", 1, true, fg);
	wsod_text(sb, font, cx, 7 * fh, "Severity: Critical - Kernel panic", 1, false, fg);
	wsod_text(sb, font, cx, 8 * fh, "Exit Code: HERMES_KERNEL_PANIC", 1, false, fg);
	snprintf(line, sizeof(line), "Error Code: %s", wsod_code);
	wsod_text(sb, font, cx, 9 * fh, line, 1, false, fg);
	snprintf(line, sizeof(line), "Runtime failure: %s", wsod_detail);
	wsod_text(sb, font, cx, 10 * fh, line, 1, false, fg);
	wsod_text(sb, font, mx, 12 * fh, "What happens now:", 1, true, fg);
	wsod_draw_countdown(sb, font, panic_timeout, fg, bg);
	wsod_text(sb, font, mx, 14 * fh, "it will boot into Recovery Mode, where you can repair Mercury without", 1, false, fg);
	wsod_text(sb, font, mx, 15 * fh, "losing your files.", 1, false, fg);
	wsod_text(sb, font, mx, 17 * fh, "Want to help?", 1, true, fg);
	wsod_text(sb, font, mx, 18 * fh, "After the restart, press R on the crash report screen to save a bug", 1, false, fg);
	wsod_text(sb, font, mx, 19 * fh, "report to your USB drive.", 1, false, fg);
}

static void hermes_wsod_tick(int seconds)
{
	int i;

	for (i = 0; i < wsod_nplanes; i++) {
		struct drm_plane *plane = wsod_planes[i];
		struct drm_scanout_buffer sb = { };
		unsigned long flags;

		if (!drm_panic_trylock(plane->dev, flags))
			continue;
		if (!plane->helper_private->get_scanout_buffer(plane, &sb) && drm_panic_is_format_supported(sb.format) &&
		    (sb.set_pixel || sb.pages || !iosys_map_is_null(&sb.map[0]))) {
			const struct font_desc *font = wsod_font(&sb);

			if (font) {
				wsod_draw_countdown(&sb, font, seconds,
						    drm_draw_color_from_xrgb8888(0x000000, sb.format->format),
						    drm_draw_color_from_xrgb8888(0xffffff, sb.format->format));
				if (plane->helper_private->panic_flush)
					plane->helper_private->panic_flush(plane);
			}
		}
		drm_panic_unlock(plane->dev, flags);
	}
}

static void hermes_wsod_register_plane(struct drm_plane *plane)
{
	if (strcmp(drm_panic_screen, "wsod") || wsod_nplanes >= ARRAY_SIZE(wsod_planes))
		return;
	wsod_planes[wsod_nplanes++] = plane;
	hermes_panic_tick = hermes_wsod_tick;
}

