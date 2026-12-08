/*
 * Merloader: the Mercury 1 "Trident" UEFI boot loader.
 * Draws the supplied boot screen on the UEFI GOP framebuffer, takes keyboard and mouse input,
 * and starts Hermes through its EFI stub. Nothing here depends on an operating system.
 *
 * Boot failure detection: the MerloaderTries UEFI variable is incremented before each boot and cleared by
 * merloader-boot-ok.service once Mercury is up. Three unfinished boots in a row default to Recovery.
 */
#include <efi.h>
#include <efilib.h>
#include "assets.h"

#define W 1920.0f /* the design space; everything is laid out at 1080p and scaled to the real mode */
static EFI_GRAPHICS_OUTPUT_PROTOCOL *gop;
static UINT32 sw, sh, spp; static UINT32 *back; static UINT32 *bgcache; static float S; static int bgr;
/* Rotation (Ctrl+R): everything draws on a logical canvas sw x sh; present() turns it onto the physical pw x ph screen. */
static int rot; static UINT32 pw, ph; static UINT32 *physbuf;
static EFI_GUID merloader_guid = {0x6d657263,0x7572,0x7931,{0x74,0x72,0x69,0x64,0x65,0x6e,0x74,0x01}};

/* ---- configuration ---- */
#define MAX_ENTRIES 12
struct entry { char title[48], desc[96], linux_path[96], initrd[96], options[512], mode[12]; int hidden; EFI_HANDLE dev; };
static struct entry entries[MAX_ENTRIES]; static int nentries, nvisible, def_entry, timeout_s = 5;
static EFI_FILE_HANDLE root_dir; static EFI_HANDLE dev_handle; static EFI_LOADED_IMAGE *self_image;
static EFI_HANDLE image_handle_g;
static UINT8 sys_part[16]; static int have_sys; /* `system=` in merloader.conf: the Mercury System partition's PARTUUID */

static void sbcpy(char *d, const char *s, int n) { int i = 0; for (; s[i] && i < n - 1; i++) d[i] = s[i]; d[i] = 0; }
static int sblen(const char *s) { int n = 0; while (s[n]) n++; return n; }
static int sbeq(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }
static void set_entry(struct entry *e, const char *t, const char *d, const char *m, int hidden, const char *opts) {
	sbcpy(e->title, t, 48); sbcpy(e->desc, d, 96); sbcpy(e->mode, m, 12); e->hidden = hidden;
	sbcpy(e->linux_path, "\\EFI\\mercury\\vmlinuz", 96); sbcpy(e->initrd, "\\EFI\\mercury\\initrd.img", 96); sbcpy(e->options, opts, 512);
}
static void defaults(void) {
	set_entry(&entries[0], "Mercury (Full OS)", "The default Mercury Experience, complete with a GUI", "full", 0, "splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=full");
	set_entry(&entries[1], "Mercury (text only)", "Literally just the Full OS, minus the GUI and (some) apps", "text", 0, "quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=text systemd.unit=multi-user.target");
	set_entry(&entries[2], "Recovery", "Repair Mercury without losing your files", "recovery", 1, "quiet loglevel=0 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=recovery systemd.unit=mercury-recovery.target");
	set_entry(&entries[3], "Safe boot", "Mercury with the basic display driver and no extras", "safe", 1, "splash quiet loglevel=0 plymouth.use-simpledrm fbcon=vc:2-6 systemd.show_status=false rd.systemd.show_status=false udev.log_level=0 rd.udev.log_level=0 vt.global_cursor_default=0 hermes.mode=safe nomodeset");
	nentries = 4; nvisible = 2; def_entry = 0; timeout_s = 5;
}
/* "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" into the on-disk GPT byte order (first three fields little-endian). */
static int hexv(char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1; }
static int parse_guid(const char *s, UINT8 *g) {
	static const int at[16] = {3, 2, 1, 0, 5, 4, 7, 6, 8, 9, 10, 11, 12, 13, 14, 15}; int k = 0;
	for (int i = 0; s[i] && k < 32; i++) { if (s[i] == '-') continue; int v = hexv(s[i]); if (v < 0) return 0; if (k & 1) g[at[k / 2]] |= (UINT8)v; else g[at[k / 2]] = (UINT8)(v << 4); k++; }
	return k == 32;
}
/* merloader.conf: `key=value` globals, then `[entry]` blocks. Lines over 512 chars are truncated. */
static void parse_config(char *buf, UINTN len) {
	char *p = buf, *end = buf + len; struct entry *cur = NULL; int custom = 0;
	while (p < end) {
		char *nl = p; while (nl < end && *nl != '\n') nl++;
		if (nl < end) *nl = 0; else { if (nl == end) *(end - 1) = (*(end - 1) == '\n') ? 0 : *(end - 1); }
		if (*p == '[') {
			if (nentries < MAX_ENTRIES || !custom) { if (!custom) { nentries = 0; nvisible = 0; custom = 1; } cur = &entries[nentries++]; { char *z = (char *)cur; for (UINTN i = 0; i < sizeof(*cur); i++) z[i] = 0; } sbcpy(cur->linux_path, "\\EFI\\mercury\\vmlinuz", 96); sbcpy(cur->initrd, "\\EFI\\mercury\\initrd.img", 96); }
		} else if (*p && *p != '#') {
			char *v = p; while (*v && *v != '=') v++;
			if (*v == '=') { *v++ = 0;
				if (cur) {
					if (sbeq(p, "title")) sbcpy(cur->title, v, 48); else if (sbeq(p, "desc")) sbcpy(cur->desc, v, 96);
					else if (sbeq(p, "linux")) sbcpy(cur->linux_path, v, 96); else if (sbeq(p, "initrd")) sbcpy(cur->initrd, v, 96);
					else if (sbeq(p, "options")) sbcpy(cur->options, v, 512); else if (sbeq(p, "mode")) sbcpy(cur->mode, v, 12);
					else if (sbeq(p, "hidden")) cur->hidden = (*v == '1');
				} else if (sbeq(p, "timeout")) { int n = 0; for (; *v >= '0' && *v <= '9'; v++) n = n * 10 + (*v - '0'); timeout_s = n; }
				else if (sbeq(p, "system")) have_sys = parse_guid(v, sys_part);
				else if (sbeq(p, "default")) { int n = 0; for (; *v >= '0' && *v <= '9'; v++) n = n * 10 + (*v - '0'); def_entry = n; }
			}
		}
		p = nl + 1;
	}
	nvisible = 0; for (int i = 0; i < nentries; i++) if (!entries[i].hidden) nvisible++;
	if (def_entry >= nentries) def_entry = 0;
}
/* Other systems on any drive: Windows, other Linux installs, macOS (on Macs), anything bootable on a USB. */
static void scan_other_systems(void) {
	static const struct { const CHAR16 *path; const char *name; } known[] = {
		{L"\\EFI\\Microsoft\\Boot\\bootmgfw.efi", "Windows"}, {L"\\EFI\\ubuntu\\shimx64.efi", "Ubuntu"}, {L"\\EFI\\debian\\shimx64.efi", "Debian"},
		{L"\\EFI\\fedora\\shimx64.efi", "Fedora"}, {L"\\EFI\\opensuse\\shim.efi", "openSUSE"}, {L"\\EFI\\arch\\grubx64.efi", "Arch Linux"},
		{L"\\EFI\\cachyos\\grubx64.efi", "CachyOS"}, {L"\\EFI\\systemd\\systemd-bootx64.efi", "Linux (systemd-boot)"}, {L"\\EFI\\refind\\refind_x64.efi", "rEFInd"},
		{L"\\System\\Library\\CoreServices\\boot.efi", "macOS"}, {L"\\EFI\\BOOT\\BOOTX64.EFI", "Other drive"} };
	EFI_HANDLE *hs; UINTN n;
	if (EFI_ERROR(uefi_call_wrapper(BS->LocateHandleBuffer, 5, ByProtocol, &FileSystemProtocol, NULL, &n, &hs))) return;
	for (UINTN h = 0; h < n && nentries < MAX_ENTRIES; h++) {
		if (hs[h] == dev_handle) continue;                 /* Merloader's own partition */
		EFI_FILE_HANDLE r = LibOpenRoot(hs[h]); if (!r) continue;
		for (UINTN k = 0; k < sizeof(known) / sizeof(known[0]) && nentries < MAX_ENTRIES; k++) {
			EFI_FILE_HANDLE f;
			if (EFI_ERROR(uefi_call_wrapper(r->Open, 5, r, &f, (CHAR16 *)known[k].path, EFI_FILE_MODE_READ, 0))) continue;
			uefi_call_wrapper(f->Close, 1, f);
			struct entry *e = &entries[nentries++]; set_entry(e, known[k].name, "Another system on this computer", "chain", 0, "");
			e->dev = hs[h]; e->initrd[0] = 0; { int i = 0; for (; known[k].path[i] && i < 95; i++) e->linux_path[i] = (char)known[k].path[i]; e->linux_path[i] = 0; }
			nvisible++; break;                                  /* one entry per partition: its main loader */
		}
		uefi_call_wrapper(r->Close, 1, r);
	}
	uefi_call_wrapper(BS->FreePool, 1, hs);
}
/* The Mercury USB: a volume whose merloader.conf has a Setup entry. Starts its Merloader; returns only if there is none. */
static void chain_to_setup_media(void) {
	EFI_HANDLE *hs; UINTN n; static char buf[8192];
	if (EFI_ERROR(uefi_call_wrapper(BS->LocateHandleBuffer, 5, ByProtocol, &FileSystemProtocol, NULL, &n, &hs))) return;
	for (UINTN h = 0; h < n; h++) {
		if (hs[h] == dev_handle) continue;
		EFI_FILE_HANDLE r = LibOpenRoot(hs[h]), f; if (!r) continue;
		int found = 0; UINTN len = sizeof(buf) - 1;
		if (!EFI_ERROR(uefi_call_wrapper(r->Open, 5, r, &f, L"\\EFI\\mercury\\merloader.conf", EFI_FILE_MODE_READ, 0))) {
			if (!EFI_ERROR(uefi_call_wrapper(f->Read, 3, f, &len, buf))) { buf[len] = 0; for (UINTN i = 0; i + 10 <= len && !found; i++) if (buf[i] == 'm' && buf[i+1] == 'o' && buf[i+2] == 'd' && buf[i+3] == 'e' && buf[i+4] == '=' && buf[i+5] == 's' && buf[i+6] == 'e' && buf[i+7] == 't' && buf[i+8] == 'u' && buf[i+9] == 'p') found = 1; }
			uefi_call_wrapper(f->Close, 1, f);
		}
		uefi_call_wrapper(r->Close, 1, r);
		if (!found) continue;
		EFI_HANDLE img; EFI_DEVICE_PATH *dp = FileDevicePath(hs[h], L"\\EFI\\mercury\\merloader.efi");
		if (!EFI_ERROR(uefi_call_wrapper(BS->LoadImage, 6, FALSE, image_handle_g, dp, NULL, 0, &img))) uefi_call_wrapper(BS->StartImage, 3, img, NULL, NULL);
	}
	uefi_call_wrapper(BS->FreePool, 1, hs);
}
static void load_config(void) {
	EFI_FILE_HANDLE f; defaults();
	if (EFI_ERROR(uefi_call_wrapper(root_dir->Open, 5, root_dir, &f, L"\\EFI\\mercury\\merloader.conf", EFI_FILE_MODE_READ, 0))) return;
	static char buf[8192]; UINTN n = sizeof(buf) - 1;
	if (!EFI_ERROR(uefi_call_wrapper(f->Read, 3, f, &n, buf))) { buf[n] = 0; if (n) parse_config(buf, n); }
	uefi_call_wrapper(f->Close, 1, f);
}

/* ---- drawing ---- */
static inline UINT32 px(int r, int g, int b) { return bgr ? (UINT32)(r << 16 | g << 8 | b) : (UINT32)(b << 16 | g << 8 | r); }
static inline UINT32 blend(UINT32 d, int r, int g, int b, int a) {
	int dr = bgr ? (d >> 16) & 255 : d & 255, dg = (d >> 8) & 255, db = bgr ? d & 255 : (d >> 16) & 255;
	return px((r * a + dr * (255 - a)) / 255, (g * a + dg * (255 - a)) / 255, (b * a + db * (255 - a)) / 255);
}
static void build_bg(void) {
	/* cover-scale the background to the mode */
	for (UINT32 y = 0; y < sh; y++) {
		UINT32 fy = (UINT32)(((UINT64)y * (bg_h - 1) << 8) / (sh > 1 ? sh - 1 : 1)); UINT32 iy = fy >> 8, ty = fy & 255; UINT32 iy2 = iy + 1 < (UINT32)bg_h ? iy + 1 : iy;
		for (UINT32 x = 0; x < sw; x++) {
			UINT32 fx = (UINT32)(((UINT64)x * (bg_w - 1) << 8) / (sw > 1 ? sw - 1 : 1)); UINT32 ix = fx >> 8, tx = fx & 255; UINT32 ix2 = ix + 1 < (UINT32)bg_w ? ix + 1 : ix;
			const unsigned char *a = bg_rgb + 3 * (iy * bg_w + ix), *b = bg_rgb + 3 * (iy * bg_w + ix2), *c = bg_rgb + 3 * (iy2 * bg_w + ix), *d = bg_rgb + 3 * (iy2 * bg_w + ix2);
			int v[3]; for (int k = 0; k < 3; k++) v[k] = ((a[k] * (256 - tx) + b[k] * tx) * (256 - ty) + (c[k] * (256 - tx) + d[k] * tx) * ty) >> 16;
			bgcache[y * sw + x] = px(v[0], v[1], v[2]);
		}
	}
}
static void clear_tinted(int tint /* 0-255 black */) {
	/* A plain loop on purpose: gnu-efi CopyMem did not copy here, which QEMU testing caught. */
	if (!tint) { for (UINT32 i = 0; i < sw * sh; i++) back[i] = bgcache[i]; return; }
	int k = 255 - tint;
	for (UINT32 i = 0; i < sw * sh; i++) { UINT32 c = bgcache[i]; back[i] = (((c & 0xff00ff) * k >> 8) & 0xff00ff) | (((c & 0x00ff00) * k >> 8) & 0x00ff00); }
}
/* Width of a string in screen pixels. */
static float text_width(const char *s, int bold, float size) {
	const struct glyph *g = bold ? font_bold_glyphs : font_reg_glyphs; float w = 0;
	for (; *s; s++) if (*s >= 32 && *s < 127) w += g[*s - 32].adv;
	return w * (size / 64.0f) * S;
}
/* Draws text with baseline-box top at design coordinates (x, y). size is the design px height of the 64px atlas. */
static float draw_text(float x, float y, const char *s, int bold, float size, int r, int g_, int b, int alpha) {
	const struct glyph *gl = bold ? font_bold_glyphs : font_reg_glyphs; const unsigned char *pix = bold ? font_bold_pix : font_reg_pix; int H = bold ? font_bold_h : font_reg_h;
	float k = size / 64.0f * S; float px_x = x * S, px_y = y * S;
	for (; *s; s++) {
		if (*s < 32 || *s >= 127) continue;
		const struct glyph *g = &gl[*s - 32]; const unsigned char *src = pix + g->off;
		int dw = (int)(g->w * k) + 1, dh = (int)(H * k) + 1, ox = (int)px_x, oy = (int)px_y;
		for (int dy = 0; dy < dh; dy++) {
			int ty = oy + dy; if (ty < 0 || ty >= (int)sh) continue;
			int sy = (int)((dy << 8) / k), iy = sy >> 8, fy = sy & 255; if (iy >= H) continue; int iy2 = iy + 1 < H ? iy + 1 : iy;
			for (int dx = 0; dx < dw; dx++) {
				int tx = ox + dx; if (tx < 0 || tx >= (int)sw) continue;
				int sx = (int)((dx << 8) / k), ix = sx >> 8, fx = sx & 255; if (ix >= g->w) continue; int ix2 = ix + 1 < g->w ? ix + 1 : ix;
				int a = ((src[iy * g->w + ix] * (256 - fx) + src[iy * g->w + ix2] * fx) * (256 - fy) + (src[iy2 * g->w + ix] * (256 - fx) + src[iy2 * g->w + ix2] * fx) * fy) >> 16;
				if (a) back[ty * sw + tx] = blend(back[ty * sw + tx], r, g_, b, a * alpha / 255);
			}
		}
		px_x += g->adv * k;
	}
	return px_x / S;
}
static void fill_rect(float x, float y, float w, float h, int r, int g, int b, int a) {
	int x0 = (int)(x * S), y0 = (int)(y * S), x1 = (int)((x + w) * S), y1 = (int)((y + h) * S); if (y1 == y0) y1++;
	for (int yy = y0; yy < y1 && yy < (int)sh; yy++) for (int xx = x0; xx < x1 && xx < (int)sw; xx++) back[yy * sw + xx] = blend(back[yy * sw + xx], r, g, b, a);
}
static float sqrt_f(float x) { if (x <= 0) return 0; float r = x > 1 ? x / 2 : 1; for (int i = 0; i < 12; i++) r = .5f * (r + x / r); return r; }
static float atan2_f(float y, float x) { /* max error about 0.005 rad: plenty for a progress ring */
	float ax = x < 0 ? -x : x, ay = y < 0 ? -y : y, a = (ax > ay ? ay / (ax + 1e-9f) : ax / (ay + 1e-9f)), s2 = a * a;
	float r = ((-0.0464964749f * s2 + 0.15931422f) * s2 - 0.327622764f) * s2 * a + a;
	if (ay > ax) r = 1.57079637f - r; if (x < 0) r = 3.14159274f - r; if (y < 0) r = -r; return r; }
static void line_aa(float x0, float y0, float x1, float y1, float t, int a) { /* simple thick AA-ish line */
	float dx = x1 - x0, dy = y1 - y0; int n = (int)((dx < 0 ? -dx : dx) + (dy < 0 ? -dy : dy)) * 2 + 1;
	for (int i = 0; i <= n; i++) { float f = (float)i / n; fill_rect(x0 + dx * f - t / 2, y0 + dy * f - t / 2, t, t, 255, 255, 255, a); }
}
static void draw_emblem(float cx, float cy, float frame) {
	float k = S; int dw = (int)(emblem_w * k), dh = (int)(emblem_h * k), ox = (int)(cx * S - dw / 2), oy = (int)(cy * S - dh / 2);
	for (int dy = 0; dy < dh; dy++) { int sy = (int)(dy / k); if (sy >= emblem_h) continue;
		for (int dx = 0; dx < dw; dx++) { int sx = (int)(dx / k); if (sx >= emblem_w) continue;
			const unsigned char *p = emblem_rgba + 4 * (sy * emblem_w + sx);
			int tx = ox + dx, ty = oy + dy;
			if (p[3] && tx >= 0 && ty >= 0 && tx < (int)sw && ty < (int)sh) back[ty * sw + tx] = blend(back[ty * sw + tx], p[0], p[1], p[2], p[3]);
		}
	}
}
/* The ring around the trident is the loading bar: a dim track, and a bright arc that fills clockwise from the top. */
static void draw_ring(float cx, float cy, float progress) {
	return;   /* the trident itself is the progress bar now (Plymouth fills it); no ring */
	float k = S, ri = emblem_w * 0.4740f * k, ro = emblem_w * 0.4985f * k, ccx = cx * S, ccy = cy * S;
	int x0 = (int)(ccx - ro - 2), x1 = (int)(ccx + ro + 2), y0 = (int)(ccy - ro - 2), y1 = (int)(ccy + ro + 2);
	for (int y = y0; y <= y1; y++) for (int x = x0; x <= x1; x++) {
		if (x < 0 || y < 0 || x >= (int)sw || y >= (int)sh) continue;
		float dx = x + .5f - ccx, dy = y + .5f - ccy, d2 = dx * dx + dy * dy;
		if (d2 < (ri - 1) * (ri - 1) || d2 > (ro + 1) * (ro + 1)) continue;
		float d = sqrt_f(d2), cov = 1.0f; if (d < ri) cov = 1 - (ri - d); else if (d > ro) cov = 1 - (d - ro);
		float ang = atan2_f(dx, -dy); if (ang < 0) ang += 6.2831853f;           /* 0 at 12 o'clock, clockwise */
		int lit = ang <= progress * 6.2831853f;
		int v = lit ? 245 : 62; back[y * sw + x] = blend(back[y * sw + x], v, v, v - (lit ? 4 : 2), (int)(255 * cov));
	}
}
static void present(void) {
	if (!rot || !physbuf) { uefi_call_wrapper(gop->Blt, 10, gop, (EFI_GRAPHICS_OUTPUT_BLT_PIXEL *)back, EfiBltBufferToVideo, 0, 0, 0, 0, sw, sh, 0); return; }
	/* quarter turns clockwise: logical (x, y) lands at physical (sh-1-y, x) for one turn, and so on */
	for (UINT32 y = 0; y < sh; y++) { UINT32 *row = back + y * sw;
		for (UINT32 x = 0; x < sw; x++) { UINT32 px_, py_;
			if (rot == 1) { px_ = sh - 1 - y; py_ = x; } else if (rot == 2) { px_ = sw - 1 - x; py_ = sh - 1 - y; } else { px_ = y; py_ = sw - 1 - x; }
			physbuf[py_ * pw + px_] = row[x]; } }
	uefi_call_wrapper(gop->Blt, 10, gop, (EFI_GRAPHICS_OUTPUT_BLT_PIXEL *)physbuf, EfiBltBufferToVideo, 0, 0, 0, 0, pw, ph, 0);
}
static void build_bg(void);
static void set_rotation(int r) {
	rot = r & 3; if (rot & 1) { sw = ph; sh = pw; } else { sw = pw; sh = ph; } S = (float)sw / W;
	if (bgcache) build_bg();
}

/* ---- the screen ---- */
static float mx, my; static int mouse_seen, cursor_on;
static float pos[MAX_ENTRIES], ssize[MAX_ENTRIES], salpha[MAX_ENTRIES], desc_alpha[MAX_ENTRIES];
static int selected, countdown_left, countdown_active = 1; static int fail_notice;
/* Row layout: selected entry large; size and opacity fall off with distance, as in Bootloader 1-3.png. */
static const float size_for[] = {54.0f, 46.0f, 32.0f}; static const int alpha_for[] = {255, 190, 140};
static int visible_index(int e) { int v = 0; for (int i = 0; i < e; i++) if (!entries[i].hidden) v++; return v; }
static void target(int e, float *y, float *size, int *alpha) {
	int v = visible_index(e), sv = visible_index(selected), d = v > sv ? v - sv : sv - v;
	if (entries[selected].hidden) d = v + 1; if (d > 2) d = 2;
	*size = size_for[d]; *alpha = alpha_for[d]; *y = 0;
}
static void layout_targets(float *ty) {
	/* rows stack upward from the rule at y=912 */
	float y = 888; int row = 0;
	for (int i = nentries - 1; i >= 0; i--) { if (entries[i].hidden) continue; float s; int a; float d; target(i, &d, &s, &a); y -= s * 1.36f; ty[i] = y; row++; }
}
static int hit_entry(float x, float y) {
	for (int i = 0; i < nentries; i++) { if (entries[i].hidden) continue; float h = ssize[i] * 1.36f; if (x >= 40 && x <= 1300 && y >= pos[i] && y < pos[i] + h) return i; }
	return -1;
}
static char *itoa_s(int n, char *b) { char t[12]; int i = 0, j = 0; if (!n) t[i++] = '0'; while (n) { t[i++] = '0' + n % 10; n /= 10; } while (i) b[j++] = t[--i]; b[j] = 0; return b; }
static void draw_menu(float frame, int tint, int chrome_alpha) {
	clear_tinted(tint);
	if (chrome_alpha) {
		for (int i = 0; i < nentries; i++) {
			if (entries[i].hidden && i != selected) continue;
			if (entries[i].hidden) continue;
			int a = (int)(salpha[i] * chrome_alpha / 255);
			float end = draw_text(47, pos[i], entries[i].title, 0, ssize[i], 255, 255, 255, a);
			if (desc_alpha[i] > 1) {
				/* the "<" chevron and description to the right of the selected row */
				float cy = pos[i] + ssize[i] * 0.70f, cx = end + 30; int da = (int)(desc_alpha[i] * chrome_alpha / 255);
				line_aa(cx + 18, cy - 18, cx, cy, 5, da); line_aa(cx, cy, cx + 18, cy + 18, 5, da);
				draw_text(cx + 52, cy - 22, entries[i].desc, 0, 28, 255, 255, 255, da);
			}
		}
		if (entries[selected].hidden) { /* recovery or safe boot chosen through the shortcut keys */
			draw_text(47, 640, entries[selected].title, 1, 40, 255, 255, 255, chrome_alpha);
			draw_text(47, 695, entries[selected].desc, 0, 26, 255, 255, 255, chrome_alpha);
		}
		fill_rect(46, 910, 702, 4, 255, 255, 255, chrome_alpha);
		draw_text(47, 943, "Welcome to Mercury", 1, 66, 255, 255, 255, chrome_alpha);
		char num[12], line[64]; const char *p1 = "Selected option auto boots in ", *p2 = " seconds";
		if (countdown_active) {
			itoa_s(countdown_left, num); int n = 0; for (const char *q = p1; *q; q++) line[n++] = *q; for (const char *q = num; *q; q++) line[n++] = *q;
			const char *q2 = countdown_left == 1 ? " second" : p2; for (const char *q = q2; *q; q++) line[n++] = *q; line[n] = 0;
		} else sbcpy(line, "Press Enter or click to boot", 64);
		draw_text(1920 - 42 - text_width(line, 0, 44) / S, 950, line, 0, 44, 255, 255, 255, chrome_alpha);
		const char *hint = "Arrow keys to move around, mouse is ok as well tho";
		draw_text(1920 - 42 - text_width(hint, 0, 26) / S, 1002, hint, 0, 26, 255, 255, 255, chrome_alpha * 170 / 255);
		const char *hint2 = "R: Recovery    S: Safe boot    I: Device info    Ctrl+R: Rotate screen";
		if (fail_notice == 2) draw_text(47, 20, "Mercury's system partition isn't on this computer any more.", 1, 30, 255, 255, 255, chrome_alpha);
		else if (fail_notice) draw_text(47, 20, "Mercury didn't finish starting last time, so Recovery is selected.", 1, 30, 255, 255, 255, chrome_alpha);
		draw_text(1920 - 42 - text_width(hint2, 0, 20) / S, 1040, hint2, 0, 20, 255, 255, 255, chrome_alpha * 120 / 255);
	}
	(void)frame;
}
static void draw_cursor(void) {
	if (!cursor_on) return;
	static const char *arrow[] = {"X","XX","X.X","X..X","X...X","X....X","X.....X","X......X","X.......X","X........X","X.....XXXXX","X..X..X","X.X X..X","XX  X..X","X    X..X","     X..X","      XX"};
	int ox = (int)(mx * S), oy = (int)(my * S);
	for (int y = 0; y < 17; y++) for (int x = 0; arrow[y][x]; x++) { char c = arrow[y][x]; if (c == ' ') continue; int t = c == 'X' ? 0 : 255; for (int a = 0; a < 2; a++) for (int b = 0; b < 2; b++) { int tx = ox + x * 2 + a, ty = oy + y * 2 + b; if (tx >= 0 && ty >= 0 && tx < (int)sw && ty < (int)sh) back[ty * sw + tx] = px(t, t, t); } }
}
static void animate(void) {
	float ty[MAX_ENTRIES]; layout_targets(ty);
	for (int i = 0; i < nentries; i++) { if (entries[i].hidden) continue; float d, s; int a; target(i, &d, &s, &a);
		ssize[i] += (s - ssize[i]) * 0.28f; salpha[i] += (a - salpha[i]) * 0.28f; pos[i] += (ty[i] - pos[i]) * 0.28f;
		float da = i == selected ? 255 : 0; desc_alpha[i] += (da - desc_alpha[i]) * 0.3f; }
}
static void snap(void) { float ty[MAX_ENTRIES]; layout_targets(ty); for (int i = 0; i < nentries; i++) { if (entries[i].hidden) continue; float d, s; int a; target(i, &d, &s, &a); ssize[i] = s; salpha[i] = a; pos[i] = ty[i]; desc_alpha[i] = i == selected ? 255 : 0; } }

/* ---- input ---- */
#define MAX_POINTERS 8
static int diag_loaded, diag_handles[2]; static UINT32 diag_load_err, diag_start_err;
static EFI_SIMPLE_POINTER_PROTOCOL *simple_ptrs[MAX_POINTERS]; static EFI_ABSOLUTE_POINTER_PROTOCOL *abs_ptrs[MAX_POINTERS];
static int nsimple, nabs; static EFI_SIMPLE_TEXT_IN_PROTOCOL *conin;
/* A machine can expose several pointers (USB, PS/2, touch, a console splitter), so all of them are polled. */
static void find_pointers(void) {
	EFI_GUID sg = EFI_SIMPLE_POINTER_PROTOCOL_GUID, ag = EFI_ABSOLUTE_POINTER_PROTOCOL_GUID; EFI_HANDLE *hs; UINTN n, i;
	if (!EFI_ERROR(uefi_call_wrapper(BS->LocateHandleBuffer, 5, ByProtocol, &ag, NULL, &n, &hs))) {
		for (i = 0; i < n && nabs < MAX_POINTERS; i++) { EFI_ABSOLUTE_POINTER_PROTOCOL *p; if (!EFI_ERROR(uefi_call_wrapper(BS->HandleProtocol, 3, hs[i], &ag, (void **)&p))) { uefi_call_wrapper(p->Reset, 2, p, FALSE); abs_ptrs[nabs++] = p; } }
		uefi_call_wrapper(BS->FreePool, 1, hs); }
	if (!EFI_ERROR(uefi_call_wrapper(BS->LocateHandleBuffer, 5, ByProtocol, &sg, NULL, &n, &hs))) {
		for (i = 0; i < n && nsimple < MAX_POINTERS; i++) { EFI_SIMPLE_POINTER_PROTOCOL *p; if (!EFI_ERROR(uefi_call_wrapper(BS->HandleProtocol, 3, hs[i], &sg, (void **)&p))) { uefi_call_wrapper(p->Reset, 2, p, FALSE); simple_ptrs[nsimple++] = p; } }
		uefi_call_wrapper(BS->FreePool, 1, hs); }
}
/* Many firmwares ship no mouse driver at all (OVMF is one), and the console splitter's virtual pointer hides
 * that. So Merloader carries EDK2's mouse drivers. A driver that finds a device already claimed by the
 * firmware's own driver simply declines it, so loading these on firmware that has mouse support is harmless. */
static void load_mouse_drivers(void) {
	static CHAR16 *names[] = { L"UsbMouseDxe.efi", L"UsbMouseAbsolutePointerDxe.efi", L"Ps2MouseDxe.efi" };
	CHAR16 path[80]; EFI_HANDLE h; int loaded = 0; EFI_STATUS st;
	for (UINTN d = 0; d < 3; d++) {
		StrCpy(path, L"\\EFI\\mercury\\drivers\\"); StrCat(path, names[d]);
		EFI_DEVICE_PATH *dp = FileDevicePath(dev_handle, path);
		if (!dp) continue;
		st = uefi_call_wrapper(BS->LoadImage, 6, FALSE, image_handle_g, dp, NULL, 0, &h);
		if (EFI_ERROR(st)) { diag_load_err = (UINT32)(st & 0xff); continue; }
		st = uefi_call_wrapper(BS->StartImage, 3, h, NULL, NULL);
		if (EFI_ERROR(st)) diag_start_err = (UINT32)(st & 0xff); else loaded++;
	}
	diag_loaded = loaded;
	if (!loaded) return;
	/* Bind them, touching only USB and Super I/O handles rather than reconnecting the whole machine. */
	EFI_GUID usbio = {0x2B2F68D6,0x0CD2,0x44CF,{0x8E,0x8B,0xBB,0xA2,0x0B,0x1B,0x5B,0x75}}, sio = {0x215FDD18,0xBD50,0x4FEB,{0x89,0x0B,0x58,0xCA,0x0B,0x47,0x39,0xE9}};
	EFI_GUID *gs[2] = { &usbio, &sio };
	for (int g = 0; g < 2; g++) { EFI_HANDLE *hs; UINTN n;
		if (EFI_ERROR(uefi_call_wrapper(BS->LocateHandleBuffer, 5, ByProtocol, gs[g], NULL, &n, &hs))) continue;
		diag_handles[g] = (int)n;
		for (UINTN i = 0; i < n; i++) uefi_call_wrapper(BS->ConnectController, 4, hs[i], NULL, NULL, TRUE);
		uefi_call_wrapper(BS->FreePool, 1, hs); }
}
static void init_pointers(void) { load_mouse_drivers(); find_pointers(); }
/* Returns 1 on a button press. */
static int poll_mouse(int *moved) {
	int click = 0; static int prev_abs[MAX_POINTERS], prev_l[MAX_POINTERS], abs_live[MAX_POINTERS]; static UINT64 abs_x0[MAX_POINTERS], abs_y0[MAX_POINTERS]; static int abs_seen[MAX_POINTERS]; *moved = 0;
	for (int i = 0; i < nabs; i++) { EFI_ABSOLUTE_POINTER_PROTOCOL *p = abs_ptrs[i]; EFI_ABSOLUTE_POINTER_STATE st;
		if (EFI_ERROR(uefi_call_wrapper(p->GetState, 2, p, &st))) continue;
		/* A tablet or VM pointer reports where it already rests, and may report a held button. Neither is the
		   person choosing anything, so the pointer counts only once it has actually moved. */
		if (!abs_seen[i]) { abs_seen[i] = 1; abs_x0[i] = st.CurrentX; abs_y0[i] = st.CurrentY; prev_abs[i] = st.ActiveButtons & 1; continue; }
		if (!abs_live[i]) { if (st.CurrentX == abs_x0[i] && st.CurrentY == abs_y0[i]) { prev_abs[i] = st.ActiveButtons & 1; continue; } abs_live[i] = 1; }
		UINT64 rx = p->Mode->AbsoluteMaxX - p->Mode->AbsoluteMinX, ry = p->Mode->AbsoluteMaxY - p->Mode->AbsoluteMinY;
		if (rx && ry) { float fx = (float)(st.CurrentX - p->Mode->AbsoluteMinX) / (float)rx, fy = (float)(st.CurrentY - p->Mode->AbsoluteMinY) / (float)ry, lx = fx, ly = fy;
			if (rot == 1) { lx = fy; ly = 1 - fx; } else if (rot == 2) { lx = 1 - fx; ly = 1 - fy; } else if (rot == 3) { lx = 1 - fy; ly = fx; }
			float nx = lx * 1920.0f, ny = ly * (float)sh / S; if (nx != mx || ny != my) *moved = 1; mx = nx; my = ny; }
		int down = st.ActiveButtons & 1; if (down && !prev_abs[i]) click = 1; prev_abs[i] = down; }
	for (int i = 0; i < nsimple; i++) { EFI_SIMPLE_POINTER_PROTOCOL *p = simple_ptrs[i]; EFI_SIMPLE_POINTER_STATE st;
		if (EFI_ERROR(uefi_call_wrapper(p->GetState, 2, p, &st))) continue;
		float dx = (float)st.RelativeMovementX / (float)(p->Mode->ResolutionX ? p->Mode->ResolutionX : 1) * 30.0f, dy = (float)st.RelativeMovementY / (float)(p->Mode->ResolutionY ? p->Mode->ResolutionY : 1) * 30.0f;
		if (rot == 1) { float t = dx; dx = dy; dy = -t; } else if (rot == 2) { dx = -dx; dy = -dy; } else if (rot == 3) { float t = dx; dx = -dy; dy = t; }
		if (dx != 0 || dy != 0) { float maxy = (float)sh / S - 1; mx += dx; my += dy; *moved = 1; if (mx < 0) mx = 0; if (my < 0) my = 0; if (mx > 1919) mx = 1919; if (my > maxy) my = maxy; }
		if (st.LeftButton && !prev_l[i]) click = 1; prev_l[i] = st.LeftButton; }
	if (*moved) { cursor_on = 1; mouse_seen = 1; }
	return click;
}
static void show_error(const CHAR16 *msg, EFI_STATUS st) {
	if (back) { for (UINT32 i = 0; i < sw * sh; i++) back[i] = 0; present(); }
	uefi_call_wrapper(ST->ConOut->ClearScreen, 1, ST->ConOut); uefi_call_wrapper(ST->ConOut->EnableCursor, 2, ST->ConOut, TRUE);
	Print(L"\n Merloader could not start Mercury.\n\n %s\n Status: %r\n\n Press any key to return to the boot menu.\n", msg, st);
	EFI_INPUT_KEY k; UINTN idx; uefi_call_wrapper(BS->WaitForEvent, 3, 1, &conin->WaitForKey, &idx); uefi_call_wrapper(conin->ReadKeyStroke, 2, conin, &k);
}

/* ---- Mercury removed from another system ----
   Windows can delete Mercury's system partition but not its EFI partition, so Merloader and Hermes keep starting first
   with nothing to boot. When the partition named in `system=` is on no drive, Merloader takes its own firmware entry out
   of BootOrder and starts the other system instead. No partition or file of any system is changed. */
static int system_present(void) {
	EFI_HANDLE *hs; UINTN n; int found = 0;
	if (!have_sys) return 1;
	if (EFI_ERROR(uefi_call_wrapper(BS->LocateHandleBuffer, 5, ByProtocol, &BlockIoProtocol, NULL, &n, &hs))) return 1;
	for (UINTN h = 0; h < n && !found; h++) {
		EFI_DEVICE_PATH *dp = DevicePathFromHandle(hs[h]);
		for (; dp && !IsDevicePathEnd(dp); dp = NextDevicePathNode(dp))
			if (DevicePathType(dp) == MEDIA_DEVICE_PATH && DevicePathSubType(dp) == MEDIA_HARDDRIVE_DP) {
				HARDDRIVE_DEVICE_PATH *hd = (HARDDRIVE_DEVICE_PATH *)dp;
				if (hd->SignatureType == SIGNATURE_TYPE_GUID && !CompareMem(hd->Signature, sys_part, 16)) found = 1;
			}
	}
	uefi_call_wrapper(BS->FreePool, 1, hs);
	return found;
}
static void leave_boot_order(void) {
	UINT16 cur; UINTN sz = sizeof(cur); UINT32 attr; CHAR16 name[9];
	if (EFI_ERROR(uefi_call_wrapper(RT->GetVariable, 5, L"BootCurrent", &EfiGlobalVariable, &attr, &sz, &cur))) return;
	SPrint(name, sizeof(name), L"Boot%04X", cur);
	UINTN osz; UINT8 *opt = LibGetVariableAndSize(name, &EfiGlobalVariable, &osz);
	/* Only the entry the installer made: a firmware entry for the whole drive may also be how Windows starts. */
	int ours = opt && osz > 6 + 16 && !StrCmp((CHAR16 *)(opt + 6), L"Mercury"); if (opt) FreePool(opt);
	if (!ours) return;
	UINTN bsz; UINT16 *ord = LibGetVariableAndSize(L"BootOrder", &EfiGlobalVariable, &bsz); if (!ord) return;
	UINTN m = 0; for (UINTN i = 0; i < bsz / 2; i++) if (ord[i] != cur) ord[m++] = ord[i];
	if (m && m < bsz / 2) uefi_call_wrapper(RT->SetVariable, 5, L"BootOrder", &EfiGlobalVariable, EFI_VARIABLE_NON_VOLATILE | EFI_VARIABLE_BOOTSERVICE_ACCESS | EFI_VARIABLE_RUNTIME_ACCESS, m * 2, ord);
	FreePool(ord);
}

/* ---- boot ---- */
static UINT32 get_rotate(void) { UINT32 v = 0, attr; UINTN n = sizeof(v); if (EFI_ERROR(uefi_call_wrapper(RT->GetVariable, 5, L"MerloaderRotate", &merloader_guid, &attr, &n, &v))) return 0; return v & 3; }
static void save_rotate(UINT32 v) { uefi_call_wrapper(RT->SetVariable, 5, L"MerloaderRotate", &merloader_guid, EFI_VARIABLE_NON_VOLATILE | EFI_VARIABLE_BOOTSERVICE_ACCESS | EFI_VARIABLE_RUNTIME_ACCESS, sizeof(v), &v); }
static UINT32 get_tries(void) { UINT32 v = 0, attr; UINTN n = sizeof(v); if (EFI_ERROR(uefi_call_wrapper(RT->GetVariable, 5, L"MerloaderTries", &merloader_guid, &attr, &n, &v))) return 0; return v; }
static void set_tries(UINT32 v) { uefi_call_wrapper(RT->SetVariable, 5, L"MerloaderTries", &merloader_guid, EFI_VARIABLE_NON_VOLATILE | EFI_VARIABLE_BOOTSERVICE_ACCESS | EFI_VARIABLE_RUNTIME_ACCESS, sizeof(v), &v); }
static void boot(int e) {
	struct entry *en = &entries[e]; CHAR16 wpath[100], wopts[640]; int i, n = 0; EFI_HANDLE kimg; EFI_STATUS st; EFI_LOADED_IMAGE *li; EFI_DEVICE_PATH *dp;
	char opts[640]; n = 0;
	if (sbeq(en->mode, "chain")) { opts[0] = 0; goto have_opts; }
	if (en->initrd[0]) { const char *a = "initrd="; while (*a) opts[n++] = *a++; for (const char *p = en->initrd; *p && n < 300; p++) opts[n++] = *p; opts[n++] = ' '; }
	for (const char *p = en->options; *p && n < 590; p++) {
		if (rot && (p == en->options || p[-1] == ' ') && p[0] == 's' && p[1] == 'p' && p[2] == 'l' && p[3] == 'a' && p[4] == 's' && p[5] == 'h' && (p[6] == ' ' || !p[6])) { p += 5; continue; }
		opts[n++] = *p; }
	if (rot) { const char *a = " fbcon=rotate:"; while (*a) opts[n++] = *a++; opts[n++] = '0' + rot; a = " hermes.rotate="; while (*a) opts[n++] = *a++; opts[n++] = '0' + rot; }
	opts[n] = 0;
have_opts:
	for (i = 0; en->linux_path[i]; i++) wpath[i] = en->linux_path[i]; wpath[i] = 0;
	for (i = 0; opts[i]; i++) wopts[i] = opts[i]; wopts[i] = 0;
	dp = FileDevicePath(en->dev ? en->dev : dev_handle, wpath);
	st = uefi_call_wrapper(BS->LoadImage, 6, FALSE, image_handle_g, dp, NULL, 0, &kimg);
	if (EFI_ERROR(st)) { show_error(L"Hermes could not be loaded from \\EFI\\mercury.", st); return; }
	st = uefi_call_wrapper(BS->HandleProtocol, 3, kimg, &LoadedImageProtocol, (void **)&li);
	if (EFI_ERROR(st)) { show_error(L"Hermes image is damaged.", st); return; }
	if (wopts[0]) { li->LoadOptions = wopts; li->LoadOptionsSize = (StrLen(wopts) + 1) * sizeof(CHAR16); }
	if (!sbeq(en->mode, "recovery") && !sbeq(en->mode, "chain")) set_tries(get_tries() + 1);
	st = uefi_call_wrapper(BS->StartImage, 3, kimg, NULL, NULL);
	set_tries(0);
	show_error(L"Hermes returned control to Merloader.", st);
}
/* Fade the dark tint in (the "bootloader simply gets darker"), then the emblem over it. */
static void transition_to_loading(void) {
	for (int f = 0; f <= 24; f++) { int t = f * 193 / 24; draw_menu(f, t, 255 - f * 255 / 24); present(); uefi_call_wrapper(BS->Stall, 1, 16000); }
	for (int f = 0; f < 12; f++) { clear_tinted(193); draw_emblem(960, 540, f); draw_ring(960, 540, 0.02f + f * 0.004f); present(); uefi_call_wrapper(BS->Stall, 1, 16000); }
}
static void show_device_info(void) {
	clear_tinted(193); char b[64]; int y = 180; UINTN ms = 0, mk, ds; UINT32 dv; EFI_MEMORY_DESCRIPTOR *map = NULL; UINT64 total = 0;
	draw_text(120, 90, "Device information", 1, 54, 255, 255, 255, 255);
	uefi_call_wrapper(BS->GetMemoryMap, 5, &ms, map, &mk, &ds, &dv); ms += 2 * ds; uefi_call_wrapper(BS->AllocatePool, 3, EfiLoaderData, ms, (void **)&map);
	if (map && !EFI_ERROR(uefi_call_wrapper(BS->GetMemoryMap, 5, &ms, map, &mk, &ds, &dv))) { for (UINTN i = 0; i < ms / ds; i++) { EFI_MEMORY_DESCRIPTOR *d = (EFI_MEMORY_DESCRIPTOR *)((UINT8 *)map + i * ds); if (d->Type == EfiConventionalMemory || d->Type == EfiBootServicesCode || d->Type == EfiBootServicesData || d->Type == EfiLoaderCode || d->Type == EfiLoaderData) total += d->NumberOfPages * 4096; } }
	char num[12]; const char *lbl[] = {"Firmware memory available (MiB): ", "Display mode: "};
	sbcpy(b, lbl[0], 64); itoa_s((int)(total >> 20), num); sbcpy(b + sblen(b), num, 12); draw_text(120, y, b, 0, 34, 255, 255, 255, 240); y += 56;
	sbcpy(b, lbl[1], 64); itoa_s(sw, num); sbcpy(b + sblen(b), num, 12); sbcpy(b + sblen(b), " x ", 4); itoa_s(sh, num); sbcpy(b + sblen(b), num, 12); draw_text(120, y, b, 0, 34, 255, 255, 255, 240); y += 56;
	EFI_GUID ag = EFI_ABSOLUTE_POINTER_PROTOCOL_GUID, sg = EFI_SIMPLE_POINTER_PROTOCOL_GUID; (void)ag; (void)sg;
	draw_text(120, y, mouse_seen ? "Mouse: working" : "Mouse: move it to check; the keyboard always works", 0, 34, 255, 255, 255, 240); y += 56;
	{ char d[96]; int n = 0; const char *q; char nb[12];
	  #define DA(str) for (q = (str); *q; q++) d[n++] = *q
	  #define DN(v) do { itoa_s((int)(v), nb); DA(nb); } while (0)
	  DA("Mouse drivers loaded: "); DN(diag_loaded); DA("  USB devices: "); DN(diag_handles[0]); DA("  SIO: "); DN(diag_handles[1]); d[n] = 0;
	  draw_text(120, y, d, 0, 30, 255, 255, 255, 220); y += 50; n = 0;
	  DA("Pointers: simple "); DN(nsimple); DA(", absolute "); DN(nabs); DA("  Errors: load "); DN(diag_load_err); DA(", start "); DN(diag_start_err); d[n] = 0;
	  draw_text(120, y, d, 0, 30, 255, 255, 255, 220); y += 56; }
	draw_text(120, y, "Full hardware details are on the Mercury lock screen.", 0, 34, 255, 255, 255, 240); y += 90;
	draw_text(120, y, "Press any key to go back.", 0, 28, 255, 255, 255, 180); present();
	if (map) uefi_call_wrapper(BS->FreePool, 1, map);
	EFI_INPUT_KEY k; UINTN idx; uefi_call_wrapper(BS->WaitForEvent, 3, 1, &conin->WaitForKey, &idx); uefi_call_wrapper(conin->ReadKeyStroke, 2, conin, &k);
}
static int select_gop_mode(void) {
	EFI_GUID g = EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID;
	if (EFI_ERROR(uefi_call_wrapper(BS->LocateProtocol, 3, &g, NULL, (void **)&gop))) return 0;
	int best = -1; UINT64 best_score = 0; UINTN sz; EFI_GRAPHICS_OUTPUT_MODE_INFORMATION *inf;
	for (UINT32 m = 0; m < gop->Mode->MaxMode; m++) {
		if (EFI_ERROR(uefi_call_wrapper(gop->QueryMode, 4, gop, m, &sz, &inf))) continue;
		if (inf->PixelFormat <= PixelBlueGreenRedReserved8BitPerColor && inf->HorizontalResolution <= 1920 && inf->VerticalResolution <= 1080) {
			UINT64 sc = (UINT64)inf->HorizontalResolution * inf->VerticalResolution; if (inf->HorizontalResolution * 9 == inf->VerticalResolution * 16) sc += sc / 4;
			if (sc > best_score) { best_score = sc; best = (int)m; }
		}
	}
	if (best >= 0 && (UINT32)best != gop->Mode->Mode) uefi_call_wrapper(gop->SetMode, 2, gop, (UINT32)best);
	pw = sw = gop->Mode->Info->HorizontalResolution; ph = sh = gop->Mode->Info->VerticalResolution; spp = gop->Mode->Info->PixelsPerScanLine;
	bgr = gop->Mode->Info->PixelFormat == PixelBlueGreenRedReserved8BitPerColor; S = (float)sw / W;
	return 1;
}

EFI_STATUS EFIAPI efi_main(EFI_HANDLE image, EFI_SYSTEM_TABLE *systab) {
	InitializeLib(image, systab); image_handle_g = image; conin = ST->ConIn;
	uefi_call_wrapper(BS->SetWatchdogTimer, 4, 0, 0, 0, NULL);
	if (EFI_ERROR(uefi_call_wrapper(BS->HandleProtocol, 3, image, &LoadedImageProtocol, (void **)&self_image))) return EFI_LOAD_ERROR;
	dev_handle = self_image->DeviceHandle; root_dir = LibOpenRoot(dev_handle);
	if (!root_dir) return EFI_LOAD_ERROR;
	load_config();
	if (!select_gop_mode()) { /* no graphics: plain text boot of the default entry after the countdown */
		Print(L"Merloader: no graphical display. Booting Mercury (text only).\n"); boot(1); return EFI_SUCCESS; }
	{ /* Check every allocation: a NULL buffer here would scribble over low memory. */
		UINTN pages = ((UINTN)sw * sh * 4 + 4095) / 4096; EFI_PHYSICAL_ADDRESS a1 = 0, a2 = 0; EFI_STATUS s1, s2;
		s1 = uefi_call_wrapper(BS->AllocatePages, 4, AllocateAnyPages, EfiLoaderData, pages, &a1);
		s2 = uefi_call_wrapper(BS->AllocatePages, 4, AllocateAnyPages, EfiLoaderData, pages, &a2);
		if (EFI_ERROR(s1) || EFI_ERROR(s2)) { Print(L"Merloader: not enough memory for the boot screen (%r, %r). Booting Mercury.\n", s1, s2); boot(def_entry); return EFI_OUT_OF_RESOURCES; }
		back = (UINT32 *)(UINTN)a1; bgcache = (UINT32 *)(UINTN)a2;
		EFI_PHYSICAL_ADDRESS a3 = 0; if (!EFI_ERROR(uefi_call_wrapper(BS->AllocatePages, 4, AllocateAnyPages, EfiLoaderData, pages, &a3))) physbuf = (UINT32 *)(UINTN)a3;
	}
	if (physbuf) { UINT32 r0 = get_rotate(); if (r0) { rot = (int)r0; if (rot & 1) { sw = ph; sh = pw; } S = (float)sw / W; } }
	build_bg(); init_pointers(); uefi_call_wrapper(ST->ConOut->EnableCursor, 2, ST->ConOut, FALSE);
	selected = def_entry; UINT32 tries = get_tries();
	if (!system_present()) {
		int base = nentries; scan_other_systems(); int pick = -1;
		for (int i = base; i < nentries; i++) if (sbeq(entries[i].title, "Other drive")) continue; else if (pick < 0 || (sbeq(entries[i].title, "Windows") && !sbeq(entries[pick].title, "Windows"))) pick = i;
		if (pick >= 0) { leave_boot_order(); selected = pick; clear_tinted(193); present(); boot(pick); }
		fail_notice = 2; tries = 0; set_tries(0); timeout_s = 0;   /* nothing else to start, or it failed: wait on the menu */
	}
	{ /* MerloaderNext: a one-shot choice from `boot into recovery`. Consumed here, so it can't repeat. */
		UINT32 nx = 0, attr; UINTN nn = sizeof(nx);
		if (!EFI_ERROR(uefi_call_wrapper(RT->GetVariable, 5, L"MerloaderNext", &merloader_guid, &attr, &nn, &nx))) {
			uefi_call_wrapper(RT->SetVariable, 5, L"MerloaderNext", &merloader_guid, attr, 0, NULL);
			if (nx < (UINT32)nentries) { boot((int)nx); selected = (int)nx; }
		}
	}
	if (tries >= 3) { for (int i = 0; i < nentries; i++) if (sbeq(entries[i].mode, "recovery")) { selected = i; fail_notice = 1; } }
	{ /* Mercury Setup, started from another operating system, sets MerloaderSetup for one boot: go straight to setup. */
		UINT32 su = 0, attr; UINTN sn = sizeof(su);
		if (!EFI_ERROR(uefi_call_wrapper(RT->GetVariable, 5, L"MerloaderSetup", &merloader_guid, &attr, &sn, &su)) && su) {
			int own = 0; for (int i = 0; i < nentries; i++) if (sbeq(entries[i].mode, "setup")) own = 1;
			/* An installed Merloader has no Setup entry. When the firmware starts the internal drive instead of the USB
			   (BootNext ignored, or the USB was a one-time F12 choice), hand over to the Mercury USB's Merloader with the
			   flag still set, instead of eating it and starting the old install. */
			if (!own) chain_to_setup_media();
			uefi_call_wrapper(RT->SetVariable, 5, L"MerloaderSetup", &merloader_guid, attr, 0, NULL);
			for (int i = 0; i < nentries; i++) if (sbeq(entries[i].mode, "setup")) { clear_tinted(193); draw_emblem(960, 540, 0); draw_ring(960, 540, 0.04f); present(); boot(i); snap(); break; }
		}
	}
	{ /* Like Windows, the boot menu stays out of the way. Settings -> "Show boot menu at next restart" sets
	     MerloaderShowMenu for one boot; three failed starts in a row also bring it up, so Recovery is always reachable. */
		UINT32 sm = 0, attr; UINTN sn = sizeof(sm);
		int show = !EFI_ERROR(uefi_call_wrapper(RT->GetVariable, 5, L"MerloaderShowMenu", &merloader_guid, &attr, &sn, &sm)) && sm;
		if (show) uefi_call_wrapper(RT->SetVariable, 5, L"MerloaderShowMenu", &merloader_guid, attr, 0, NULL);
		if (show && fail_notice != 2) scan_other_systems();
		if (!show && !fail_notice) {
			/* Fade in from black to the boot screen (about half a second). Alt+V during the fade opens the boot menu;
			   keys pressed or held earlier are buffered by the firmware, so holding Alt+V from power-on works too. */
			EFI_SIMPLE_TEXT_INPUT_EX_PROTOCOL *kx = NULL; int want_menu = 0;
			uefi_call_wrapper(BS->HandleProtocol, 3, ST->ConsoleInHandle, &SimpleTextInputExProtocol, (void **)&kx);
			for (int f = 0; f <= 30 && !want_menu; f++) {
				clear_tinted(255 - (255 - 193) * f / 30); draw_emblem(960, 540, 0); draw_ring(960, 540, 0.04f);
				if (f < 30) { UINT32 *px = back; int k = 255 - 255 * f / 30; for (UINT32 i = 0; i < sw * sh; i++) px[i] = blend(px[i], 0, 0, 0, k); }
				present();
				if (kx) { EFI_KEY_DATA kd;
					while (!EFI_ERROR(uefi_call_wrapper(kx->ReadKeyStrokeEx, 2, kx, &kd))) {
						UINT32 sst = kd.KeyState.KeyShiftState; CHAR16 c = kd.Key.UnicodeChar;
						if ((c == 'v' || c == 'V') && (sst & EFI_SHIFT_STATE_VALID) && (sst & (EFI_LEFT_ALT_PRESSED | EFI_RIGHT_ALT_PRESSED))) want_menu = 1; } }
				uefi_call_wrapper(BS->Stall, 1, 16000);
			}
			if (!want_menu) { boot(def_entry); snap(); }
			else { scan_other_systems(); snap(); }
		}
	}
	snap(); mx = 960; my = 540; countdown_left = timeout_s; countdown_active = timeout_s > 0;
	/* Fixed 60-ish Hz tick using Stall. The countdown counts frames so it stays correct with slow Blt. */
	EFI_TIME t0, t1; uefi_call_wrapper(RT->GetTime, 2, &t0, NULL); int last_sec = t0.Second; int frame = 0;
	for (;;) {
		int moved = 0, click = poll_mouse(&moved);
		if (moved) { int h = hit_entry(mx, my); if (h >= 0 && h != selected) selected = h; if (countdown_active) countdown_active = 0; }
		if (click) { int h = hit_entry(mx, my); if (h >= 0) { selected = h; countdown_active = 0; goto do_boot; } }
		EFI_INPUT_KEY k;
		while (!EFI_ERROR(uefi_call_wrapper(conin->ReadKeyStroke, 2, conin, &k))) {
			countdown_active = 0;
			if (k.ScanCode == SCAN_UP) { int i = selected; do { i = (i + nentries - 1) % nentries; } while (entries[i].hidden); selected = i; }
			else if (k.ScanCode == SCAN_DOWN) { int i = selected; do { i = (i + 1) % nentries; } while (entries[i].hidden); selected = i; }
			else if (k.UnicodeChar == 0x12 && physbuf) { set_rotation(rot + 1); save_rotate((UINT32)rot); mx = 960; my = 540; }
			else if (k.UnicodeChar == CHAR_CARRIAGE_RETURN || k.UnicodeChar == ' ') goto do_boot;
			else if (k.UnicodeChar == 'r' || k.UnicodeChar == 'R') { for (int i = 0; i < nentries; i++) if (sbeq(entries[i].mode, "recovery")) selected = i; }
			else if (k.UnicodeChar == 's' || k.UnicodeChar == 'S') { for (int i = 0; i < nentries; i++) if (sbeq(entries[i].mode, "safe")) selected = i; }
			else if (k.UnicodeChar == 'i' || k.UnicodeChar == 'I') { show_device_info(); }
		}
		if (countdown_active) { uefi_call_wrapper(RT->GetTime, 2, &t1, NULL); if (t1.Second != last_sec) { last_sec = t1.Second; if (--countdown_left <= 0) goto do_boot; } }
		animate(); draw_menu(frame++, 0, 255); draw_cursor(); present();
		uefi_call_wrapper(BS->Stall, 1, 12000);
		continue;
do_boot:
		if (!sbeq(entries[selected].mode, "kernel")) transition_to_loading();
		boot(selected);
		/* boot() only returns on failure */
		snap(); countdown_active = 0;
	}
}
