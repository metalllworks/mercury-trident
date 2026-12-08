CFLAGS ?= -O2 -g
CFLAGS += -Wall -Wextra -Wno-unused-parameter -std=gnu11 -fno-strict-aliasing
OBJ = loader.o text.o kernel32.o k32files.o k32system.o k32thread.o ucrtbase.o crtio.o misc.o ws2_32.o ws2names.o ws2iphlp.o k32io.o k32except.o crtexcept.o

mnw: $(OBJ)
	$(CC) $(CFLAGS) -o $@ $(OBJ) -lpthread

%.o: %.c mnw.h
	$(CC) $(CFLAGS) -c $<

ws2_32.o ws2names.o ws2iphlp.o: ws2.h
ws2_32.o k32io.o kernel32.o: k32io.h
loader.o k32except.o k32thread.o crtexcept.o: seh.h

clean:
	rm -f mnw $(OBJ)



test: mnw
	./test.sh

.PHONY: test
.PHONY: clean
