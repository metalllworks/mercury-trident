#!/usr/bin/env python3
"""QEMU test driver: boots a VM headless and controls it the way a person would, through real input events
(QMP keyboard/tablet) and framebuffer screenshots. Runs with only qemu-system-x86_64 and OVMF on the host."""
import json, os, re, shutil, socket, subprocess, tempfile, time
OVMF_CODE = next(p for p in ("/usr/share/edk2/x64/OVMF_CODE.4m.fd", "/usr/share/OVMF/OVMF_CODE_4M.fd") if os.path.exists(p))
OVMF_VARS = next(p for p in ("/usr/share/edk2/x64/OVMF_VARS.4m.fd", "/usr/share/OVMF/OVMF_VARS_4M.fd") if os.path.exists(p))
KEYS = {"\n": "ret", " ": "spc", "-": "minus", "=": "equal", ".": "dot", ",": "comma", "/": "slash", ";": "semicolon", "'": "apostrophe", "\t": "tab"}
SHIFT = {"_": "minus", "+": "equal", ":": "semicolon", '"': "apostrophe", "?": "slash", "<": "comma", ">": "dot", "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0"}
class VM:
    def __init__(self, workdir, mem="8G", cpus=8, uefi=True, disks=(), iso=None, vga="std", net=True, drives_extra=(), fw_cfg=None, extra=(), res=None, tpm=False, usb_input=True, cpu="host"):
        self.dir = workdir; os.makedirs(workdir, exist_ok=True)
        self.qmp_path = f"/tmp/mq-{os.getpid()}-{int(time.time()*1000)%100000}.sock"; self.serial = os.path.join(workdir, "serial.log")
        if os.path.exists(self.qmp_path): os.unlink(self.qmp_path)
        a = ["qemu-system-x86_64", "-enable-kvm", "-cpu", cpu, "-smp", str(cpus), "-m", mem, "-display", "none",
             "-qmp", f"unix:{self.qmp_path},server,nowait", "-chardev", f"socket,id=s0,path={self.qmp_path}.ser,server=on,wait=off,logfile={self.serial}", "-serial", "chardev:s0", "-device", "qemu-xhci",
             "-device", "intel-hda", "-audiodev", "none,id=a0", "-device", "hda-duplex,audiodev=a0"]
        if usb_input: a += ["-device", "usb-kbd", "-device", "usb-tablet"]
        if vga == "virtio": a += ["-device", "virtio-vga"]
        elif vga == "hd": a += ["-vga", "none", "-device", "VGA,vgamem_mb=64,xres=1920,yres=1080"]
        elif vga == "triple": a += ["-vga", "none", "-device", "virtio-vga,id=gpu0,max_outputs=3,xres=1920,yres=1080"]
        elif vga == "dual": a += ["-vga", "none", "-device", "VGA,vgamem_mb=64,xres=1920,yres=1080", "-device", "secondary-vga,vgamem_mb=64,xres=1280,yres=1024"]
        else: a += ["-vga", vga]
        if uefi:
            v = os.path.join(workdir, "OVMF_VARS.fd")
            if not os.path.exists(v): shutil.copy(OVMF_VARS, v)
            a += ["-drive", f"if=pflash,format=raw,readonly=on,file={OVMF_CODE}", "-drive", f"if=pflash,format=raw,file={v}"]
        if iso: a += ["-drive", f"file={iso},media=cdrom,readonly=on,if=none,id=cd0", "-device", "ide-cd,drive=cd0,bootindex=1"]
        for i, d in enumerate(disks):
            sn = d.get("serial", f"MERCTEST{i}")
            snap = ",snapshot=on" if d.get("snapshot") else ""; a += ["-drive", f"file={d['file']},format={d.get('format','raw')},if=none,id=d{i},cache=unsafe{snap}", "-device", f"{d.get('bus','virtio-blk-pci')},drive=d{i},serial={sn}" + (f",bootindex={d['boot']}" if "boot" in d else "")]
        if net: a += ["-netdev", "user,id=n0", "-device", "virtio-net-pci,netdev=n0"]
        else: a += ["-nic", "none"]
        if fw_cfg:
            for k, v in fw_cfg.items(): a += ["-fw_cfg", f"name=opt/mercury/{k},string={v}"]
        a += list(extra)
        self.log = open(os.path.join(workdir, "qemu.log"), "w")
        self.proc = subprocess.Popen(a, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(100):
            if os.path.exists(self.qmp_path): break
            if self.proc.poll() is not None: break
            time.sleep(0.1)
        time.sleep(0.2)
        if self.proc.poll() is not None:
            raise RuntimeError("qemu exited: " + open(os.path.join(workdir, "qemu.log")).read()[-400:])
        self.s = socket.socket(socket.AF_UNIX); self.s.connect(self.qmp_path); self.f = self.s.makefile("r")
        json.loads(self.f.readline()); self.cmd("qmp_capabilities")
    def cmd(self, name, **args):
        self.s.sendall(json.dumps({"execute": name, "arguments": args}).encode() + b"\n")
        while True:
            r = json.loads(self.f.readline())
            if "return" in r: return r["return"]
            if "error" in r: raise RuntimeError(r["error"])
    def alive(self): return self.proc.poll() is None
    def shot(self, path, head=None):
        tmp = path + ".ppm"; self.cmd("screendump", filename=os.path.abspath(tmp), **({} if head is None else dict(device="gpu0", head=int(head))))
        from PIL import Image
        for _ in range(20):
            try: Image.open(tmp).load(); break
            except Exception: time.sleep(0.1)
        Image.open(tmp).convert("RGB").save(path); os.unlink(tmp); return path
    def key(self, *names, hold=0.04):
        ev = [{"type": "qcode", "data": n} for n in names]
        self.cmd("input-send-event", events=[{"type": "key", "data": {"down": True, "key": e}} for e in ev]); time.sleep(hold)
        self.cmd("input-send-event", events=[{"type": "key", "data": {"down": False, "key": e}} for e in ev]); time.sleep(0.02)
    def type(self, text):
        for ch in text:
            if ch in KEYS: self.key(KEYS[ch])
            elif ch in SHIFT: self.key("shift", SHIFT[ch])
            elif ch.isupper(): self.key("shift", ch.lower())
            else: self.key(ch)
    def move(self, x, y, w=1920, h=1080):
        ax, ay = int(x * 32767 / (w - 1)), int(y * 32767 / (h - 1))
        self.cmd("input-send-event", events=[{"type": "abs", "data": {"axis": "x", "value": ax}}, {"type": "abs", "data": {"axis": "y", "value": ay}}])
    def rel(self, dx, dy):
        self.cmd("input-send-event", events=[{"type": "rel", "data": {"axis": "x", "value": dx}}, {"type": "rel", "data": {"axis": "y", "value": dy}}])
    def rel_click(self):
        self.cmd("input-send-event", events=[{"type": "btn", "data": {"down": True, "button": "left"}}]); time.sleep(0.08)
        self.cmd("input-send-event", events=[{"type": "btn", "data": {"down": False, "button": "left"}}])
    def click(self, x, y, w=1920, h=1080, button="left"):
        self.move(x, y, w, h); time.sleep(0.15)
        self.cmd("input-send-event", events=[{"type": "btn", "data": {"down": True, "button": button}}]); time.sleep(0.06)
        self.cmd("input-send-event", events=[{"type": "btn", "data": {"down": False, "button": button}}]); time.sleep(0.1)
    def serial_text(self):
        try: return open(self.serial, errors="replace").read()
        except FileNotFoundError: return ""
    def wait_serial(self, needle, timeout=300):
        t = time.time()
        while time.time() - t < timeout:
            if needle in self.serial_text(): return True
            if not self.alive(): return False
            time.sleep(0.5)
        return False
    def sh(self, cmd, timeout=120):
        """Runs a command in the guest over the test console (only there when fw_cfg testmode=1 was set)."""
        import uuid
        if not hasattr(self, "ser"):
            import threading
            self.ser = socket.socket(socket.AF_UNIX); self.ser.connect(self.qmp_path + ".ser")
            # Keep draining it: an unread socket makes QEMU stall the guest's serial output.
            threading.Thread(target=lambda: [None for _ in iter(lambda: self.ser.recv(65536), b"")], daemon=True).start()
        tag = uuid.uuid4().hex[:8]; before = len(self.serial_text()); self.ser.sendall(f"{cmd}; echo __DONE_{tag}_$?__\n".encode()); t = time.time()
        while time.time() - t < timeout:
            txt = self.serial_text()[before:]; m = re.search(rf"__DONE_{tag}_(\d+)__\r?\n", txt)
            if m:
                body = txt[:m.start()]; i = body.find("\n"); return int(m.group(1)), re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", body[i + 1:]).replace("\r", "")
            time.sleep(.3)
        raise TimeoutError(cmd)
    def powerdown(self): self.cmd("system_powerdown")
    def kill(self):
        try: self.cmd("quit")
        except Exception: pass
        try: self.proc.wait(5)
        except Exception: self.proc.kill()
