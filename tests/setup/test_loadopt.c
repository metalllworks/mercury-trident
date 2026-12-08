/* Builds the Mercury Setup boot entry for a disk image, as the Windows app would, and prints it as hex.
 * Usage: test_loadopt <disk image> [description] [path]. Compare with the bytes efibootmgr writes for the same disk. */
#include <stdio.h>
#include <stdlib.h>
#include "../../setup-media/windows/loadopt.h"
int main(int argc, char **argv)
{
	if (argc < 2) return 2;
	FILE *f = fopen(argv[1], "rb"); if (!f) { perror(argv[1]); return 1; }
	uint8_t hdr[512]; static uint8_t ents[128 * 1024];
	fseek(f, 512, SEEK_SET); if (fread(hdr, 1, 512, f) != 512) return 1;
	uint64_t lba = le64(hdr + 72); fseek(f, (long)(lba * 512), SEEK_SET); size_t got = fread(ents, 1, sizeof ents, f); fclose(f);
	uint32_t num; uint64_t start, size; uint8_t guid[16];
	if (gpt_find_esp(hdr, ents, (uint32_t)got, &num, &start, &size, guid)) { fprintf(stderr, "no EFI partition\n"); return 1; }
	uint8_t opt[512]; int n = build_load_option(opt, sizeof opt, argc > 2 ? argv[2] : "Mercury Setup", num, start, size, guid, argc > 3 ? argv[3] : "\\EFI\\BOOT\\BOOTX64.EFI");
	if (n < 0) return 1;
	fprintf(stderr, "partition %u start %llu size %llu\n", num, (unsigned long long)start, (unsigned long long)size);
	for (int i = 0; i < n; i++) printf("%02x", opt[i]);
	printf("\n"); return 0;
}
