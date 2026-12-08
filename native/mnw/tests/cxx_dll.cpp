// A DLL that throws through its own frames, for cxx.exe.
#include <stdexcept>
struct Counter { int *n; ~Counter() { ++*n; } };
extern "C" __declspec(dllexport) void dll_throw(int *dtors) { Counter c{dtors}; throw std::runtime_error("from the dll"); }
