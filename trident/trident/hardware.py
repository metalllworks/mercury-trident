"""What's in this PC and whether each part has a working driver, plus the driver packages that would fix the rest.
Setup's Drivers page and Device Manager read it; `oobe-helper install-drivers` installs only packages named in DRIVER_PKGS."""
import glob, os, re, subprocess

CLASSES = (("03", "Graphics", "video-display"), ("0401", "Sound", "audio-card"), ("0403", "Sound", "audio-card"), ("0280", "Wi-Fi", "network-wireless"),
           ("0200", "Ethernet", "network-wired"), ("0d11", "Bluetooth", "bluetooth"), ("0c03", "USB", "drive-removable-media"), ("0108", "Storage", "drive-harddisk"),
           ("0106", "Storage", "drive-harddisk"), ("0c05", "SMBus", "computer"), ("0480", "Camera", "camera-web"), ("0c80", "Serial bus", "computer"))
# Firmware the kernel asked for, by path prefix -> the Debian package that ships it.
FIRMWARE_PKGS = (("iwlwifi", "firmware-iwlwifi"), ("rtw", "firmware-realtek"), ("rtl", "firmware-realtek"), ("amdgpu", "firmware-amd-graphics"), ("radeon", "firmware-amd-graphics"),
                 ("intel/sof", "firmware-sof-signed"), ("intel/avs", "firmware-intel-sound"), ("ath", "firmware-atheros"), ("qca", "firmware-atheros"), ("brcm", "firmware-brcm80211"),
                 ("mediatek", "firmware-mediatek"), ("mt7", "firmware-mediatek"), ("nvidia", "firmware-nvidia-gsp"), ("i915", "firmware-misc-nonfree"), ("xe/", "firmware-intel-graphics"),
                 ("cirrus", "firmware-cirrus"), ("qcom", "firmware-qcom-soc"), ("libertas", "firmware-libertas"), ("ti-connectivity", "firmware-ti-connectivity"), ("", "firmware-misc-nonfree"))
NVIDIA = ["nvidia-driver", "firmware-nvidia-gsp", "nvidia-kernel-dkms"]
DRIVER_PKGS = {p for _, p in FIRMWARE_PKGS} | set(NVIDIA) | {"fwupd"}

def _rd(p):
    try: return open(p).read().strip()
    except OSError: return ""

def _names():
    r = subprocess.run(["lspci", "-mm"], capture_output=True, text=True)
    out = {}
    for ln in r.stdout.splitlines():
        f = re.findall(r'"([^"]*)"', ln); slot = ln.split()[0] if ln.split() else ""
        if len(f) >= 3: out["0000:" + slot] = f"{f[1]} {f[2]}".replace(" Corporation", "").replace(" Technology Co., Ltd.", "")
    return out

def devices():
    """[{slot, kind, icon, name, driver, vendor}] for the PCI parts people care about."""
    names, res = _names(), []
    for d in sorted(glob.glob("/sys/bus/pci/devices/*")):
        cls = _rd(d + "/class")[2:]
        hit = next((c for c in CLASSES if cls.startswith(c[0])), None)
        if not hit or hit[1] in ("SMBus", "Serial bus"): continue
        drv = os.path.basename(os.readlink(d + "/driver")) if os.path.islink(d + "/driver") else None
        res.append(dict(slot=os.path.basename(d), kind=hit[1], icon=hit[2], name=names.get(os.path.basename(d), "Unknown device"), driver=drv, vendor=_rd(d + "/vendor")))
    if glob.glob("/sys/class/bluetooth/hci*") and not any(x["kind"] == "Bluetooth" for x in res):
        res.append(dict(slot="usb", kind="Bluetooth", icon="bluetooth", name="Bluetooth adapter", driver="btusb", vendor=""))
    order = ["Graphics", "Sound", "Wi-Fi", "Ethernet", "Bluetooth", "Camera", "Storage", "USB"]
    return sorted(res, key=lambda x: order.index(x["kind"]) if x["kind"] in order else 99)

def missing_firmware():
    """Firmware files this boot asked for and couldn't find."""
    r = subprocess.run(["journalctl", "-k", "-b", "-o", "cat", "--no-pager"], capture_output=True, text=True)
    txt = r.stdout if r.returncode == 0 else subprocess.run(["dmesg"], capture_output=True, text=True).stdout
    return sorted(set(re.findall(r"(?:Direct firmware load for|failed to load firmware|firmware: failed to load) ([\w./+-]+)", txt)))

def _installed(pkg): return subprocess.run(["dpkg-query", "-W", "-f=${Status}", pkg], capture_output=True, text=True).stdout.endswith(" installed")

def proposals(devs=None):
    """[{id, title, why, pkgs, on}] the Drivers page offers. on = ticked by default."""
    devs = devs if devs is not None else devices(); out = []
    nv = [d for d in devs if d["vendor"] == "0x10de" and d["kind"] == "Graphics"]
    if nv and not any(d["driver"] == "nvidia" for d in nv):
        out.append(dict(id="nvidia", title="NVIDIA graphics driver", why=f"For {nv[0]['name']}. Much faster than the built-in driver in games and 3D apps. About 400 MB; builds itself for this kernel, so it takes a few minutes.", pkgs=NVIDIA, on=True))
    need = {}
    for f in missing_firmware():
        pkg = next(p for pre, p in FIRMWARE_PKGS if f.startswith(pre))
        if not _installed(pkg): need.setdefault(pkg, []).append(f)   # installed and still missing: nothing better to offer
    for pkg, files in sorted(need.items()):
        out.append(dict(id=pkg, title=f"Firmware: {pkg.replace('firmware-', '')}", why=f"A part of this PC asked for {files[0]}{f' and {len(files) - 1} more' if len(files) > 1 else ''}, which isn't installed.", pkgs=[pkg], on=True))
    if not _installed("fwupd") and os.path.isdir("/sys/firmware/efi"):
        out.append(dict(id="fwupd", title="Firmware updates", why="Lets Updates install BIOS, SSD and dock updates from the makers that publish them.", pkgs=["fwupd"], on=False))
    return out

if __name__ == "__main__":
    for d in devices(): print(f'{d["kind"]:10} {d["driver"] or "NO DRIVER":16} {d["name"]}')
    print("missing firmware:", missing_firmware())
    for p in proposals(): print("offer:", p["title"], p["pkgs"])
