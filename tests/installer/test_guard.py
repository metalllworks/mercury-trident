#!/usr/bin/env python3
"""Fast safety tests for the installer's guard and planner. No disks are touched; the real two-disk test is in tests/qemu."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../installer"))
import mercury_install as I
D = lambda name, path, **k: dict(dict(name=name, path=path, size=1000 * I.GIB, model=f"Model-{name}", vendor="", serial=f"SER{name}", wwn="", tran="sata", rota=False, removable=False, pttype="gpt", ptuuid=f"u{name}", by_id=[f"/dev/disk/by-id/ata-{name}"], parts=[], mounted=[], blocked=None, free=[], fingerprint={"by_id": f"/dev/disk/by-id/ata-{name}", "serial": f"SER{name}", "wwn": "", "model": f"Model-{name}", "size": 1000 * I.GIB, "ptuuid": f"u{name}", "pttype": "gpt", "parts": []}), **k)
WIN = dict(name="sda1", path="/dev/sda1", size=500 * I.GIB, fstype="ntfs", os="Windows", label="", uuid="x", parttype="", parttypename="", start=0, mounted=[], used=None, avail=None, is_esp=False)
class G(unittest.TestCase):
    def guard(self, p="/dev/sdb"): return I.Guard(dict(path=p), log=lambda s: None, dry_run=True)
    def test_allows_only_target(self):
        g = self.guard()
        for ok in ("/dev/sdb", "/dev/sdb1", "/dev/sdb12"): self.assertTrue(g.allowed(ok), ok)
        for bad in ("/dev/sda", "/dev/sda1", "/dev/sdbb", "/dev/sdb1a", "/dev/nvme0n1", "/dev/nvme0n1p1", "/dev/sdc2"): self.assertFalse(g.allowed(bad), bad)
    def test_nvme_partitions(self):
        g = self.guard("/dev/nvme1n1"); self.assertTrue(g.allowed("/dev/nvme1n1p3")); self.assertFalse(g.allowed("/dev/nvme0n1p3")); self.assertFalse(g.allowed("/dev/nvme1n11"))
    def test_run_refuses_other_disk_anywhere_in_args(self):
        g = self.guard()
        for argv in (["mkfs.ext4", "/dev/sda1"], ["sgdisk", "--zap-all", "/dev/sda"], ["sh", "-c", "dd if=/dev/zero of=/dev/nvme0n1"], ["parted", "/dev/sdb", "/dev/sdc"]):
            with self.assertRaises(I.InstallError) as c: g.run(argv)
            self.assertIn("SAFETY STOP", str(c.exception))
    def test_run_allows_target_and_harmless_nodes(self): self.guard().run(["dd", "if=/dev/zero", "of=/dev/sdb1"])
class P(unittest.TestCase):
    def test_nothing_is_selected_by_default(self):
        import inspect
        self.assertEqual(inspect.signature(I.make_plan).parameters["disk_name"].default, inspect.Parameter.empty)
    def test_wipe_plan_lists_erasure_and_untouched(self):
        a, b = D("sda", "/dev/sda", parts=[WIN]), D("sdb", "/dev/sdb", parts=[dict(WIN, name="sdb1", path="/dev/sdb1", os=None, fstype="ext4")])
        p = I.make_plan([a, b], "sdb", "wipe"); t = I.format_plan(p); self.assertIn("INSTALLATION SUMMARY", t); self.assertIn("/dev/sdb1", t); self.assertIn("WILL BE ERASED", t); self.assertIn("Model-sda", t); self.assertIn("Windows", t); self.assertEqual(p["confirm_text"], "Model-sdb")
        self.assertIn("won't be changed", p["firmware"])
    def test_blocked_disk_cannot_be_planned(self):
        with self.assertRaises(I.InstallError): I.make_plan([D("sda", "/dev/sda", blocked="Mercury is running from this drive.")], "sda", "wipe")
    def test_unknown_disk(self):
        with self.assertRaises(I.InstallError): I.make_plan([D("sda", "/dev/sda")], "sdz", "wipe")
    def test_free_space_keeps_partitions_and_needs_gpt(self):
        d = D("sdb", "/dev/sdb", parts=[WIN], free=[dict(start=500 * I.GIB, end=1000 * I.GIB - 1, size=500 * I.GIB)]); p = I.make_plan([d], "sdb", "free"); self.assertEqual(p["erased"], []); self.assertIn("existing partition", " ".join(p["untouched"])); self.assertEqual(p["confirm_text"], "INSTALL")
        with self.assertRaises(I.InstallError): I.make_plan([D("sdb", "/dev/sdb", pttype="dos", free=[])], "sdb", "free")
    def test_too_small_free_space(self):
        with self.assertRaises(I.InstallError): I.make_plan([D("sdb", "/dev/sdb", free=[dict(start=0, end=I.GIB, size=I.GIB)])], "sdb", "free")
    def test_wrong_confirmation_changes_nothing(self):
        p = I.make_plan([D("sdb", "/dev/sdb")], "sdb", "wipe")
        for bad in ("", " ", "yes", "INSTALL", "model-sdb", "Model-sdb "):
            with self.assertRaises(I.InstallError) as c: I.install(p, bad, dry_run=True, log=lambda s: None)
            self.assertIn("Nothing was changed", str(c.exception))
    def test_nvram_is_opt_in(self):
        self.assertIn("won't be changed", I.make_plan([D("sdb", "/dev/sdb")], "sdb", "wipe")["firmware"]); self.assertIn("existing boot order won't change", I.make_plan([D("sdb", "/dev/sdb")], "sdb", "wipe", nvram=True)["firmware"])
    def test_part_paths(self): self.assertEqual(I._part_path("/dev/sdb", 2), "/dev/sdb2"); self.assertEqual(I._part_path("/dev/nvme1n1", 2), "/dev/nvme1n1p2")
if __name__ == "__main__": unittest.main()
