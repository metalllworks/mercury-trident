#pragma once
struct glyph { unsigned int off; unsigned short w, adv; };
extern const int bg_w, bg_h, emblem_w, emblem_h, font_reg_h, font_bold_h;
extern const unsigned char bg_rgb[], emblem_rgba[], font_reg_pix[], font_bold_pix[];
extern const struct glyph font_reg_glyphs[95], font_bold_glyphs[95];
