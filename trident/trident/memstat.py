"""Real memory use, split three ways: RAM, swap on disk, and Excursion (zswap and its overflow file, or zram on the live USB). Read straight from the kernel."""
import glob, os
EXC_FILE = "/var/lib/mercury/excursion.swap"

def read():
    m = {}
    with open("/proc/meminfo") as f:
        for l in f:
            k, v = l.split(":", 1); m[k] = int(v.split()[0]) * 1024
    disk_total = disk_used = size = used = 0
    with open("/proc/swaps") as f:
        for l in list(f)[1:]:
            p = l.split()
            if p[0] == EXC_FILE: size += int(p[2]) * 1024; used += int(p[3]) * 1024
            elif not p[0].startswith("/dev/zram"): disk_total += int(p[2]) * 1024; disk_used += int(p[3]) * 1024
    data, ram = m.get("Zswapped", 0), m.get("Zswap", 0)
    for d in glob.glob("/sys/block/zram*"):
        try:
            st = open(os.path.join(d, "mm_stat")).read().split(); data += int(st[0]); ram += int(st[2]); used += int(st[0]); size += int(open(os.path.join(d, "disksize")).read())
        except (OSError, IndexError, ValueError): pass
    return dict(ram_total=m["MemTotal"], ram_used=m["MemTotal"] - m.get("MemAvailable", m["MemFree"]), swap_total=disk_total, swap_used=disk_used,
                exc_size=size, exc_used=used, exc_data=data, exc_ram=ram, exc_disk=max(used - data, 0), exc_ratio=(data / ram) if ram > 1048576 else 0.0)

def gb(n): return f"{n / 1073741824:.1f} GB" if n >= 1073741824 else f"{n / 1048576:.0f} MB"

def multiple(s):
    """Excursion as multiples of RAM: (RAM + Excursion available) / RAM, and (RAM in use + Excursion in use) / RAM."""
    r = s["ram_total"]; return (r + s["exc_size"]) / r, (s["ram_used"] + s["exc_used"]) / r

def installed():
    """The RAM fitted in the PC (16 GB), not what's left after the firmware and graphics take their share (15.6 GB): the memory blocks the kernel lists."""
    try:
        d = "/sys/devices/system/memory"; return int(open(d + "/block_size_bytes").read(), 16) * sum(1 for n in os.listdir(d) if n.startswith("memory"))
    except (OSError, ValueError): return -(-read()["ram_total"] // 1073741824) * 1073741824   # whole GB, rounded up
def summary(s=None):
    """One line per kind, for tooltips and Task Manager."""
    s = s or read(); out = [f"RAM: {gb(s['ram_used'])} of {gb(s['ram_total'])}"]
    if s["exc_size"]: out.append(f"Excursion: {gb(s['exc_used'])} of {gb(s['exc_size'])} (\u00d7{(s['ram_total'] + s['exc_size']) / s['ram_total']:.1f} your RAM). {gb(s['exc_data'])} compressed into {gb(s['exc_ram'])} of RAM" + (f" ({s['exc_ratio']:.1f}x)" if s["exc_ratio"] else "") + (f", {gb(s['exc_disk'])} in the overflow file" if s["exc_disk"] > 1048576 else ""))
    else: out.append("Excursion: off")
    out.append(f"Swap on disk: {gb(s['swap_used'])} of {gb(s['swap_total'])}" if s["swap_total"] else "Swap on disk: none")
    return out

if __name__ == "__main__":
    s = read(); assert s["ram_total"] > 0 and 0 <= s["ram_used"] <= s["ram_total"]; print("\n".join(summary(s)))
