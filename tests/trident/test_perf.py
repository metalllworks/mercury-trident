import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../trident"))
from trident import perf as P
G, M = P.GIB, P.MIB; EXISTS = os.path.exists
def cpu(t, model="CPU", x64=True): return {"model": model, "threads": t, "x86_64": x64, "max_mhz": None}
IGPU = [{"vendor": "Intel", "driver": "i915", "boot": True, "vram": None}]
RTX = [{"vendor": "NVIDIA", "driver": "nvidia", "boot": True, "vram": 6 * G}]
HW_GL = {"renderer": "Mesa Intel HD 4600", "version": 46, "software": False}
SW_GL = {"renderer": "llvmpipe (LLVM 19, 128 bits)", "version": 45, "software": True}
def fake(c, m, g, fb=True):
    P.cpu, P.ram, P.gpus = (lambda: c), (lambda: m), (lambda: g); P.os.path.exists = lambda p: fb if p == "/dev/fb0" else EXISTS(p)
    return P.check(with_gl=False)
class Tier(unittest.TestCase):
    def test_pentium4_1gb(self): self.assertEqual(P.auto_tier(cpu(2), 900 * M, IGPU, None), "lightweight")
    def test_haswell_i3_igpu(self): self.assertEqual(P.auto_tier(cpu(4), int(7.7 * G), IGPU, HW_GL), "balanced")
    def test_software_gl(self): self.assertEqual(P.auto_tier(cpu(12), 16 * G, RTX, SW_GL), "lightweight")
    def test_recommended(self): self.assertEqual(P.auto_tier(cpu(12), int(15.6 * G), RTX, HW_GL), "full")
class Gate(unittest.TestCase):
    def tearDown(self): P.os.path.exists = EXISTS
    def test_512mb_fails(self): d = fake(cpu(1), 480 * M, IGPU); self.assertFalse(d["meets_minimum"]); self.assertIn("1 GB", d["problems"][0])
    def test_1gb_with_shared_graphics_passes(self): self.assertTrue(fake(cpu(1), 800 * M, IGPU)["meets_minimum"])
    def test_32bit_fails(self): self.assertFalse(fake(cpu(1, x64=False), 2 * G, IGPU)["meets_minimum"])
    def test_no_display_fails(self): self.assertFalse(fake(cpu(2), 2 * G, [], fb=False)["meets_minimum"])
    def test_recommended(self): d = fake(cpu(12), int(15.6 * G), RTX); self.assertTrue(d["meets_recommended"], d["below_recommended"])
    def test_below_recommended_lists_why(self): d = fake(cpu(4), 8 * G, IGPU); self.assertTrue(d["meets_minimum"]); self.assertEqual(len(d["below_recommended"]), 3)
if __name__ == "__main__": unittest.main()
