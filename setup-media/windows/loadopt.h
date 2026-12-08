/* UEFI boot entries for Mercury Setup, built by hand so the Windows app can add one through
 * SetFirmwareEnvironmentVariableEx. Plain C with fixed-width types: also compiled on Linux by
 * tests/setup/test_loadopt.c, which compares the result with what efibootmgr writes. */
#ifndef MERCURY_LOADOPT_H
#define MERCURY_LOADOPT_H
#include <stdint.h>
#include <string.h>

static const uint8_t ESP_TYPE_GUID[16] = { /* C12A7328-F81F-11D2-BA4B-00A0C93EC93B as stored on disk */
	0x28, 0x73, 0x2a, 0xc1, 0x1f, 0xf8, 0xd2, 0x11, 0xba, 0x4b, 0x00, 0xa0, 0xc9, 0x3e, 0xc9, 0x3b };

static uint64_t le64(const uint8_t *p) { uint64_t v = 0; for (int i = 7; i >= 0; i--) v = v << 8 | p[i]; return v; }
static uint32_t le32(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static void put16(uint8_t *p, uint16_t v) { p[0] = v; p[1] = v >> 8; }
static void put32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = v >> (8 * i); }
static void put64(uint8_t *p, uint64_t v) { for (int i = 0; i < 8; i++) p[i] = v >> (8 * i); }

/* hdr: the 512-byte GPT header (LBA 1). ents: the partition entry array. Finds the first EFI System Partition.
 * Returns 0 and fills the outputs, or -1. partnum is 1-based. */
static int gpt_find_esp(const uint8_t *hdr, const uint8_t *ents, uint32_t ents_len, uint32_t *partnum, uint64_t *start, uint64_t *size, uint8_t guid[16])
{
	if (memcmp(hdr, "EFI PART", 8)) return -1;
	uint32_t n = le32(hdr + 80), esz = le32(hdr + 84);
	if (esz < 128 || esz > 4096) return -1;
	for (uint32_t i = 0; i < n && (uint64_t)(i + 1) * esz <= ents_len; i++) {
		const uint8_t *e = ents + (uint64_t)i * esz;
		if (memcmp(e, ESP_TYPE_GUID, 16)) continue;
		*partnum = i + 1; *start = le64(e + 32); *size = le64(e + 40) - *start + 1; memcpy(guid, e + 16, 16);
		return 0;
	}
	return -1;
}

/* EFI_LOAD_OPTION: attributes, path length, description (UTF-16), then HD(...)/File(...)/End device path.
 * desc and path are ASCII. Returns the byte length, or -1 if it doesn't fit. */
static int build_load_option(uint8_t *out, int cap, const char *desc, uint32_t partnum, uint64_t start, uint64_t size, const uint8_t guid[16], const char *path)
{
	int dl = (int)strlen(desc), pl = (int)strlen(path), fp_len = 4 + (pl + 1) * 2, list = 42 + fp_len + 4, total = 4 + 2 + (dl + 1) * 2 + list;
	if (total > cap) return -1;
	uint8_t *p = out; put32(p, 1); put16(p + 4, (uint16_t)list); p += 6;              /* LOAD_OPTION_ACTIVE */
	for (int i = 0; i <= dl; i++) { put16(p, (uint8_t)desc[i]); p += 2; }
	p[0] = 0x04; p[1] = 0x01; put16(p + 2, 42); put32(p + 4, partnum); put64(p + 8, start); put64(p + 16, size); memcpy(p + 24, guid, 16); p[40] = 0x02; p[41] = 0x02; p += 42;
	p[0] = 0x04; p[1] = 0x04; put16(p + 2, (uint16_t)fp_len); p += 4;
	for (int i = 0; i <= pl; i++) { put16(p, (uint8_t)path[i]); p += 2; }
	p[0] = 0x7f; p[1] = 0xff; put16(p + 2, 4); p += 4;
	return (int)(p - out);
}
#endif
