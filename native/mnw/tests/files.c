/* ReadFile and WriteFile with an OVERLAPPED on a handle opened for synchronous IO: the transfer happens at the
   OVERLAPPED's offset, the file pointer follows it, and the OVERLAPPED, its event and a completion port see the result. */
#include <windows.h>
#include <stdio.h>
#include <string.h>

static int failed;
static void check(int ok, const char *what) { printf("%s %s\n", ok ? "ok  " : "FAIL", what); if (!ok) failed = 1; }

static OVERLAPPED at(unsigned long long off, HANDLE ev) {
    OVERLAPPED ov; memset(&ov, 0, sizeof ov);
    ov.Offset = (DWORD)off; ov.OffsetHigh = (DWORD)(off >> 32); ov.hEvent = ev;
    return ov;
}
static unsigned long long pointer(HANDLE h) { LARGE_INTEGER z = { 0 }, p; SetFilePointerEx(h, z, &p, FILE_CURRENT); return (unsigned long long)p.QuadPart; }

int main(void) {
    char path[MAX_PATH], dir[MAX_PATH];
    GetTempPathA(sizeof dir, dir); GetTempFileNameA(dir, "mnw", 0, path);
    HANDLE h = CreateFileA(path, GENERIC_READ | GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    check(h != INVALID_HANDLE_VALUE, "a scratch file opens");
    HANDLE ev = CreateEventA(NULL, TRUE, FALSE, NULL);

    static const unsigned long long offs[] = { 70000, 3, 5000000, 0x100000010ull, 1234567 };
    char msg[5][32];
    for (int i = 0; i < 5; i++) {
        int n = sprintf(msg[i], "piece %d at %llu", i, offs[i]);
        OVERLAPPED ov = at(offs[i], ev); DWORD done = 0;
        BOOL ok = WriteFile(h, msg[i], (DWORD)n, &done, &ov);
        char what[96];
        sprintf(what, "write %d lands at offset %llu", i, offs[i]);
        check(ok && done == (DWORD)n && ov.Internal == 0 && ov.InternalHigh == (ULONG_PTR)n, what);
        sprintf(what, "write %d leaves the file pointer just past it", i);
        check(pointer(h) == offs[i] + (unsigned long long)n, what);
        sprintf(what, "write %d signals its event", i);
        check(WaitForSingleObject(ev, 0) == WAIT_OBJECT_0, what);
        ResetEvent(ev);
    }
    LARGE_INTEGER size; GetFileSizeEx(h, &size);
    check((unsigned long long)size.QuadPart == offs[3] + strlen(msg[3]), "the file is as long as its farthest write");

    for (int i = 4; i >= 0; i--) {
        char buf[32] = { 0 }; DWORD done = 0, n = (DWORD)strlen(msg[i]);
        OVERLAPPED ov = at(offs[i], ev);
        SetEvent(ev);
        BOOL ok = ReadFile(h, buf, n, &done, &ov);
        char what[96];
        sprintf(what, "read %d finds its piece at offset %llu", i, offs[i]);
        check(ok && done == n && !memcmp(buf, msg[i], n), what);
        DWORD got = 0;
        sprintf(what, "GetOverlappedResult reports read %d", i);
        check(GetOverlappedResult(h, &ov, &got, FALSE) && got == n, what);
    }

    char hole[16]; DWORD done = 0; OVERLAPPED ov = at(100, NULL);
    memset(hole, 'x', sizeof hole);
    check(ReadFile(h, hole, sizeof hole, &done, &ov) && done == sizeof hole && !memcmp(hole, "\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0", 16),
          "the gap between writes reads as zeros");
    char next[8] = { 0 };
    check(ReadFile(h, next, 5, &done, NULL) && done == 5 && pointer(h) == 121, "a plain read continues from where the overlapped one ended");

    unsigned long long end = offs[3] + strlen(msg[3]);
    char tail[64]; ov = at(end - 4, NULL);
    check(ReadFile(h, tail, sizeof tail, &done, &ov) && done == 4 && !memcmp(tail, msg[3] + strlen(msg[3]) - 4, 4),
          "a read across the end of the file returns what is there");
    ov = at(end + 10, ev); ResetEvent(ev);
    BOOL ok = ReadFile(h, tail, sizeof tail, &done, &ov);
    DWORD err = GetLastError();
    check(!ok && err == ERROR_HANDLE_EOF && done == 0, "a read past the end fails with ERROR_HANDLE_EOF");
    check(ov.Internal == 0xC0000011 && ov.InternalHigh == 0, "the OVERLAPPED holds STATUS_END_OF_FILE");
    ov = at(end, NULL);
    check(ReadFile(h, tail, 0, &done, &ov) && done == 0, "a zero-length read at the end succeeds");

    ov = at(0, NULL); ov.Offset = ov.OffsetHigh = 0xFFFFFFFF;
    check(WriteFile(h, "END", 3, &done, &ov) && done == 3, "offset 0xFFFFFFFF:0xFFFFFFFF writes at the end");
    GetFileSizeEx(h, &size);
    check((unsigned long long)size.QuadPart == end + 3 && pointer(h) == end + 3, "the appended write grows the file and moves the pointer");

    ov = at(3, (HANDLE)((ULONG_PTR)ev | 1)); ResetEvent(ev);
    check(ReadFile(h, tail, 5, &done, &ov) && done == 5 && !memcmp(tail, "piece", 5) && WaitForSingleObject(ev, 0) == WAIT_OBJECT_0,
          "an event with the low bit set is still signalled");
    LARGE_INTEGER d, p; d.QuadPart = -10;
    check(!SetFilePointerEx(h, d, &p, FILE_BEGIN) && GetLastError() == ERROR_NEGATIVE_SEEK, "a seek before the start fails");

    CloseHandle(h); CloseHandle(ev); DeleteFileA(path);
    return failed;
}
