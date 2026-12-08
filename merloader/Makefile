# Builds merloader.efi with gnu-efi on Debian 13.
EFIINC=/usr/include/efi
LIBDIR=/usr/lib
OUT?=build
CFLAGS=-I$(EFIINC) -I$(EFIINC)/x86_64 -Isrc -fno-stack-protector -fpic -fshort-wchar -mno-red-zone -DEFI_FUNCTION_WRAPPER -O2 -Wall -Wno-misleading-indentation -Wno-unused-function -ffreestanding -mno-avx -msse2
all: $(OUT)/merloader.efi
$(OUT)/assets.c: tools/gen_assets.py $(wildcard ../assets/fonts/*)
	mkdir -p $(OUT)
	F=../assets/fonts/mercurysans.otf; if [ -f $$F ]; then R=$$F; B=$$F; else R=/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf; B=/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf; fi; python3 -I tools/gen_assets.py ../assets/generated $$R $$B $@
$(OUT)/assets.o: $(OUT)/assets.c src/assets.h
	gcc $(CFLAGS) -c $< -o $@
$(OUT)/merloader.o: src/merloader.c src/assets.h
	mkdir -p $(OUT)
	gcc $(CFLAGS) -c $< -o $@
$(OUT)/merloader.so: $(OUT)/merloader.o $(OUT)/assets.o
	ld -nostdlib -znocombreloc -shared -Bsymbolic -T $(LIBDIR)/elf_x86_64_efi.lds $(LIBDIR)/crt0-efi-x86_64.o $^ -o $@ -L$(LIBDIR) -lefi -lgnuefi
$(OUT)/merloader.efi: $(OUT)/merloader.so
	objcopy -j .text -j .sdata -j .data -j .rodata -j .dynamic -j .dynsym -j .rel -j .rela -j '.rel.*' -j '.rela.*' -j .reloc --target=efi-app-x86_64 --subsystem=10 $< $@
	ls -la $@
clean:
	rm -rf $(OUT)
