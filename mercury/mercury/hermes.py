"""Bindings to the Hermes kernel: the Mercury System Interface (syscall 600) and /proc/hermes."""
import ctypes, errno, os
_libc = ctypes.CDLL(None, use_errno=True)
NR = 600; ABI = 1
def HSYS(fam, idx): return (fam << 8) | idx
PROCESS_TERMINATE = HSYS(1, 7); PROCESS_PROTECT = HSYS(1, 8); PROCESS_ID = HSYS(1, 5)
SEC_PRIV_GET = HSYS(14, 1); SEC_GOD_ENTER = HSYS(14, 2); SEC_GOD_EXIT = HSYS(14, 3); SEC_LOG = HSYS(14, 4)
INFO_VERSION = HSYS(15, 1); INFO_BOOT_MODE = HSYS(15, 4)
PRIV = {0: "normal", 1: "limitless", 2: "godmode"}
MODES = {0: "full", 1: "text", 2: "kernel", 3: "recovery", 4: "safe"}
class TermResult(ctypes.Structure):
    _fields_ = [("signalled", ctypes.c_uint32), ("protected", ctypes.c_uint32), ("denied", ctypes.c_uint32), ("truncated", ctypes.c_uint32)]
class Version(ctypes.Structure):
    _fields_ = [("abi", ctypes.c_uint32), ("major", ctypes.c_uint32), ("minor", ctypes.c_uint32), ("patch", ctypes.c_uint32),
                ("codename", ctypes.c_char * 16), ("linux_base", ctypes.c_char * 32)]
class HermesError(OSError): pass
def call(id_, *args):
    a = (ctypes.c_uint64 * 6)(*[int(x) for x in args])
    _libc.syscall.restype = ctypes.c_long
    r = _libc.syscall(ctypes.c_long(NR), ctypes.c_uint32(ABI), ctypes.c_uint32(id_), a)
    if r < 0:
        e = ctypes.get_errno(); raise HermesError(e, os.strerror(e))
    return r
def available():
    try: call(PROCESS_ID); return True
    except OSError as e: return e.errno not in (errno.ENOSYS, errno.EPROTONOSUPPORT)
def version():
    v = Version(); call(INFO_VERSION, ctypes.addressof(v))
    return dict(abi=v.abi, version=f"{v.major}.{v.minor}.{v.patch}", codename=v.codename.decode(), linux_base=v.linux_base.decode())
def boot_mode(): return MODES.get(call(INFO_BOOT_MODE), "unknown")
def privilege(): return PRIV.get(call(SEC_PRIV_GET), "normal")
def terminate(pid, tier):
    res = TermResult(); n = call(PROCESS_TERMINATE, pid, tier, ctypes.addressof(res))
    return dict(returned=n, signalled=res.signalled, protected=res.protected, denied=res.denied, truncated=bool(res.truncated))
def protect(pid, on=True): return call(PROCESS_PROTECT, pid, 1 if on else 0)
def god_enter(pid): return call(SEC_GOD_ENTER, pid)
def god_exit(pid=0): return call(SEC_GOD_EXIT, pid)
def log(msg):
    b = ctypes.create_string_buffer(msg.encode()[:127]); return call(SEC_LOG, ctypes.addressof(b), len(b.value))
def proc_read(name, default=""):
    try:
        with open(f"/proc/hermes/{name}") as f: return f.read()
    except OSError: return default
