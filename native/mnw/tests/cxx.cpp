// C++ exceptions: throw and catch across functions and across a DLL, destructors on the way, rethrow, longjmp.
#include <cstdio>
#include <cstring>
#include <csetjmp>
#include <stdexcept>
extern "C" void dll_throw(int *dtors);
static int failed;
static void check(bool ok, const char *what) { std::printf("%s %s\n", ok ? "ok  " : "FAIL", what); if (!ok) failed = 1; }
struct Counter { int *n; ~Counter() { ++*n; } };
static int dtors;
__attribute__((noinline)) static void inner(int v) { Counter c{&dtors}; if (v) throw v; }
__attribute__((noinline)) static void middle(int v) { Counter c{&dtors}; inner(v); }
static jmp_buf jb;
__attribute__((noinline)) static void jump() { longjmp(jb, 7); }
int main() {
    int got = 0;
    try { middle(42); } catch (int v) { got = v; }
    check(got == 42 && dtors == 2, "an int thrown two frames down is caught, both destructors run");
    dtors = 0; std::string what;
    try { dll_throw(&dtors); } catch (const std::exception &e) { what = e.what(); }
    check(what == "from the dll" && dtors == 1, "an exception from a DLL is caught by base class, its destructor ran");
    got = 0;
    try { try { middle(5); } catch (int) { throw; } } catch (int v) { got = v; }
    check(got == 5, "throw; rethrows to the outer handler");
    got = 0;
    try { try { throw std::runtime_error("a"); } catch (std::exception &) { throw 9; } } catch (int v) { got = v; }
    check(got == 9, "a new exception thrown from a catch block is caught outside");
    int r = setjmp(jb);
    if (!r) jump();
    check(r == 7, "longjmp returns to setjmp with its value");
    return failed;
}
