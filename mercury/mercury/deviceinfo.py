"""Reads actual hardware. Used by the lock screen panel, Settings and `system information`. Never invents a value."""
import glob, os, re, shutil, subprocess
def _run(cmd):
    try: return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=6).stdout.strip()
    except (OSError, subprocess.TimeoutExpired): return ""
def _read(p):
    try: return open(p, errors="replace").read().strip()
    except OSError: return ""
def cpu():
    for l in _read("/proc/cpuinfo").splitlines():
        if l.startswith("model name"): return f"{l.split(':', 1)[1].strip()} ({os.cpu_count()} threads)"
    return "Not detected"
def gpus():
    out = []
    for l in _run("lspci -mm 2>/dev/null").splitlines():
        f = re.findall(r'"([^"]*)"', l)
        if len(f) >= 3 and re.search(r"VGA|3D|Display", f[0]): out.append(f"{f[1].split(' [')[0].replace('Advanced Micro Devices, Inc.', 'AMD')} {f[2]}")
    return out or ["Not detected"]
def ram():
    for l in _read("/proc/meminfo").splitlines():
        if l.startswith("MemTotal"): return f"{int(l.split()[1]) / 1048576:.1f} GB"
    return "Not detected"
def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or u == "TB": return f"{n:.0f} {u}"
        n /= 1000
def drives():
    out = []
    for d in sorted(glob.glob("/sys/block/*")):
        n = os.path.basename(d)
        if re.match(r"(loop|ram|zram|dm-|sr|md)", n): continue
        try: size = int(_read(d + "/size") or 0) * 512
        except ValueError: size = 0
        if not size: continue
        model = (_read(d + "/device/model") or _read(d + "/device/name") or n).strip()
        out.append(f"{model} ({human(size)})")
    return out or ["Not detected"]
def motherboard():
    v, n = _read("/sys/class/dmi/id/board_vendor"), _read("/sys/class/dmi/id/board_name")
    s = f"{v} {n}".strip()
    return s if s and "Default string" not in s else "Not detected"
def network():
    out = []
    for l in _run("lspci -mm 2>/dev/null").splitlines():
        f = re.findall(r'"([^"]*)"', l)
        if len(f) >= 3 and re.search(r"Network|Ethernet", f[0]): out.append(f"{f[1].split(' [')[0]} {f[2]}")
    return out or ["Not detected"]
def os_version():
    for l in _read("/etc/os-release").splitlines():
        if l.startswith("PRETTY_NAME="): return l.split("=", 1)[1].strip('"')
    return "Unknown"
def kernel():
    v = _read("/proc/hermes/version").splitlines()
    return (v[0] if v else "") + f" ({os.uname().release})"
def summary():
    s = [("OS", os_version()), ("Kernel", kernel()), ("CPU", cpu())]
    s += [(f"GPU" if i == 0 else f"GPU {i+1}", g) for i, g in enumerate(gpus())]
    s.append(("RAM", ram()))
    s += [(f"Storage (drive {i+1})", d) for i, d in enumerate(drives())]
    s.append(("Motherboard", motherboard()))
    s += [("Network" if i == 0 else f"Network {i+1}", n) for i, n in enumerate(network())]
    return s
