#!/usr/bin/env python3
"""What this PC can run: the minimum and recommended specs, and the performance tier the desktop uses.

  full         KWin with blur and every window effect
  balanced     KWin compositing (smooth, tear-free) without blur or wobbly effects; denser glass
  lightweight  no compositor at all, solid surfaces and no animations: for 1-2 GB, old CPUs and software-only graphics

python3 -m trident.perf            report as JSON
python3 -m trident.perf --tier     the tier to use now (the user's choice in Settings, else the automatic one)
python3 -m trident.perf --gate     exit 1 and explain if this PC is below the minimum
Standard library only: the installer and the live media's first screen use it before anything else is set up."""
import glob, json, os, re, subprocess, sys
GIB = 1 << 30; MIB = 1 << 20
MINIMUM = {"cpu": "Any 64-bit x86 processor (Pentium 4 with EM64T or newer)", "ram": "1 GB", "storage": "30 GB recommended (25.5 GB is the smallest Setup accepts), any drive type",
           "gpu": "Any graphics that can show a picture through UEFI GOP or VESA (OpenGL 2.0 for effects)"}
RECOMMENDED = {"cpu": "AMD Ryzen 5 2600 (6 cores, 12 threads) or better", "ram": "16 GB DDR4", "gpu": "NVIDIA GeForce RTX 2060 6 GB or better", "storage": "SSD"}
MIN_RAM = 768 * MIB   # what a 1 GB PC reports once firmware and integrated graphics take their share; a 512 MB PC reports ~480 MB
REC_RAM = 14 * GIB    # what a 16 GB PC reports
REC_THREADS = 12; REC_VRAM = 6 * GIB - 512 * MIB
VENDORS = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel", "0x1af4": "Virtio", "0x1234": "QEMU", "0x15ad": "VMware", "0x80ee": "VirtualBox"}
SETTING = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mercury/shell.json")

def _read(p):
    try:
        with open(p) as f: return f.read().strip()
    except OSError: return ""

def ram():
    m = re.search(r"MemTotal:\s+(\d+)", _read("/proc/meminfo")); return int(m.group(1)) * 1024 if m else 0

def cpu():
    info = _read("/proc/cpuinfo"); model = re.search(r"model name\s*:\s*(.+)", info); flags = re.search(r"^flags\s*:\s*(.+)$", info, re.M)
    mhz = _read("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq")
    return {"model": re.sub(r"\s+", " ", model.group(1)) if model else "Unknown processor", "threads": os.cpu_count() or 1,
            "x86_64": os.uname().machine == "x86_64" or bool(flags and " lm " in f" {flags.group(1)} "), "max_mhz": int(mhz) // 1000 if mhz.isdigit() else None}

def gpus():
    out = []
    for card in sorted(glob.glob("/sys/class/drm/card[0-9]*")):
        if "-" in os.path.basename(card): continue
        d = os.path.join(card, "device"); vendor = _read(f"{d}/vendor"); drv = os.path.basename(os.path.realpath(f"{d}/driver")) if os.path.exists(f"{d}/driver") else ""
        vram = _read(f"{d}/mem_info_vram_total")   # amdgpu reports it; others don't
        out.append({"vendor": VENDORS.get(vendor, vendor or "unknown"), "driver": drv, "boot": _read(f"{d}/boot_vga") == "1", "vram": int(vram) if vram.isdigit() else None})
    if any(g["vendor"] == "NVIDIA" for g in out):
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
            sizes = [int(x) * MIB for x in r.stdout.split() if x.isdigit()]
            for g, s in zip([g for g in out if g["vendor"] == "NVIDIA"], sizes): g["vram"] = s
        except (OSError, subprocess.TimeoutExpired): pass
    return out

def gl():
    """The OpenGL renderer the X server gives this session, or None without a display or glxinfo."""
    if not os.environ.get("DISPLAY"): return None
    try: r = subprocess.run(["glxinfo", "-B"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired): return None
    rend = re.search(r"OpenGL renderer string:\s*(.+)", r.stdout); ver = re.search(r"OpenGL version string:\s*(\d+)\.(\d+)", r.stdout)
    if not rend: return {"renderer": None, "version": 0, "software": True}
    return {"renderer": rend.group(1).strip(), "version": int(ver.group(1)) * 10 + int(ver.group(2)) if ver else 0, "software": bool(re.search(r"llvmpipe|softpipe|swrast|software", rend.group(1), re.I))}

def check(with_gl=True):
    c = cpu(); m = ram(); g = gpus(); fb = os.path.exists("/dev/fb0"); gx = gl() if with_gl else None
    problems = []
    if not c["x86_64"]: problems.append(f"The processor ({c['model']}) isn't 64-bit. Mercury needs {MINIMUM['cpu'].lower()}.")
    if m and m < MIN_RAM: problems.append(f"This PC has {m / GIB:.2f} GB of memory. Mercury needs at least {MINIMUM['ram']}.")
    if not g and not fb: problems.append("No graphics adapter Mercury can draw on was found (no UEFI GOP, VESA or graphics driver).")
    short = []
    if m < REC_RAM: short.append(f"Memory: {m / GIB:.1f} GB (recommended {RECOMMENDED['ram']})")
    if c["threads"] < REC_THREADS: short.append(f"Processor: {c['model']}, {c['threads']} threads (recommended {RECOMMENDED['cpu']})")
    dgpu = [x for x in g if x["vendor"] in ("NVIDIA", "AMD")]; best = max((x["vram"] or 0 for x in dgpu), default=0)
    if not dgpu: short.append(f"Graphics: no dedicated graphics card (recommended {RECOMMENDED['gpu']})")
    elif best and best < REC_VRAM: short.append(f"Graphics: {best / GIB:.0f} GB of video memory (recommended {RECOMMENDED['gpu']})")
    return {"cpu": c, "ram": m, "gpus": g, "framebuffer": fb, "gl": gx, "meets_minimum": not problems, "problems": problems,
            "meets_recommended": not problems and not short, "below_recommended": short, "auto_tier": auto_tier(c, m, g, gx)}

def auto_tier(c, m, g, gx):
    if m < 3 * GIB or c["threads"] < 2: return "lightweight"
    if gx is not None and (gx["software"] or gx["version"] < 20): return "lightweight"   # KWin's OpenGL compositor needs GL 2.0 on real hardware
    if not g or c["threads"] < 4 or m < 7 * GIB: return "balanced"
    if not any(x["vendor"] in ("NVIDIA", "AMD") for x in g): return "balanced"   # integrated graphics: blur at full resolution costs too many frames
    return "full"

def chosen():
    try:
        with open(SETTING) as f: v = json.load(f).get("performance", "auto")
    except (OSError, ValueError): v = "auto"
    return v if v in ("full", "balanced", "lightweight") else "auto"

def tier():
    """The tier for this session. The automatic result is cached per boot, so glxinfo runs once."""
    v = chosen()
    if v != "auto": return v
    env = os.environ.get("MERCURY_PERF")
    if env in ("full", "balanced", "lightweight"): return env
    cache = os.path.expanduser("~/.cache/mercury/hardware.json"); boot = _read("/proc/sys/kernel/random/boot_id")
    try:
        with open(cache) as f: d = json.load(f)
        if d.get("boot") == boot: return d["auto_tier"]
    except (OSError, ValueError, KeyError): pass
    d = check(); d["boot"] = boot
    try:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache + ".tmp", "w") as f: json.dump(d, f)
        os.replace(cache + ".tmp", cache)
    except OSError: pass
    return d["auto_tier"]

def current():
    """Fast, for apps: the tier the session started with (no probing)."""
    v = os.environ.get("MERCURY_PERF")
    if v in ("full", "balanced", "lightweight"): return v
    try:   # started outside the session (a service, a terminal over ssh): the tier sign-in chose, saved per user
        with open(os.path.expanduser("~/.cache/mercury/session-tier")) as f: v = f.read().strip()
    except OSError: v = ""
    return v if v in ("full", "balanced", "lightweight") else "full"

def gate_text(d):
    return ("This PC can't run Mercury.\n\n" + "\n".join("  - " + p for p in d["problems"]) + "\n\nMinimum: " + "; ".join(f"{k.upper()}: {v}" for k, v in MINIMUM.items()) + ".")

if __name__ == "__main__":
    if "--tier" in sys.argv: print(tier())
    elif "--gate" in sys.argv:
        d = check(with_gl=False)
        if not d["meets_minimum"]: print(gate_text(d)); sys.exit(1)
    else: print(json.dumps(check(), indent=1))
