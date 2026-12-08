"""Monitor arrangement logic, with a stand-in xrandr that records what it is asked to do."""
import os, stat, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../trident"))
from trident import displays as D
QUERY = """Screen 0: minimum 320 x 200, current 3200 x 1080, maximum 16384 x 16384
HDMI-A-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 527mm x 296mm
   1920x1080     60.00*+
DP-1 connected 1280x1024+1920+0 (normal left inverted right x axis y axis) 376mm x 301mm
   1280x1024     60.02*+
DVI-D-1 disconnected (normal left inverted right x axis y axis)
"""
class Fake(unittest.TestCase):
    query = None
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.log = os.path.join(self.d, "calls"); x = os.path.join(self.d, "xrandr")
        open(x, "w").write(f"#!/bin/sh\nif [ \"$1\" = --query ]; then cat <<'Q'\n{self.query or QUERY}Q\nelse echo \"$@\" >> {self.log}; fi\n"); os.chmod(x, 0o755)
        os.environ["PATH"] = self.d + ":" + os.environ["PATH"]; os.environ["XDG_CONFIG_HOME"] = self.d; D.CONF = os.path.join(self.d, "mercury/displays.json")
class T(Fake):
    def test_reads_connected_monitors(self):
        m = D.query(); self.assertEqual([x["name"] for x in m], ["HDMI-A-1", "DP-1"]); self.assertEqual((m[1]["x"], m[1]["w"]), (1920, 1280)); self.assertTrue(m[0]["primary"])
    def test_drag_left_and_snap(self):
        m = D.query(); m[1]["x"] = -1250; m[1]["y"] = 30      # dragged to the left, a little low, 30 px short of touching
        D.snap(m, 1, tol=100); self.assertEqual(m[1]["x"] + m[1]["w"], 0); self.assertIn(m[1]["y"], (0, (1080 - 1024) // 2, 1080 - 1024))   # nearest: tops, centres or bottoms line up
        D.normalise(m); self.assertEqual((m[1]["x"], m[0]["x"]), (0, 1280))
    def test_apply_sends_positions_and_saves(self):
        m = D.query(); m[1]["x"], m[1]["y"] = 0, 1080; m[0]["x"] = 0
        self.assertEqual(D.apply(m), []); calls = [c for c in open(self.log).read().split("\n") if c]
        self.assertEqual(len(calls), 1, "one atomic xrandr call"); self.assertIn("--output DP-1 --mode 1280x1024 --rate 60.02 --pos 0x1080", calls[0]); self.assertIn("--output HDMI-A-1 --mode 1920x1080 --rate 60.00 --pos 0x0", calls[0])
        D.save(m); os.remove(self.log); D.apply_saved(); self.assertIn("--output DP-1 --mode 1280x1024 --rate 60.02 --pos 0x1080", open(self.log).read())
THREE = """Screen 0: minimum 320 x 200, current 2560 x 1440, maximum 16384 x 16384
DP-1 connected primary 2560x1440+0+0 (normal left inverted right x axis y axis) 597mm x 336mm
   2560x1440     143.97*+  59.95
   1920x1080     60.00
HDMI-A-1 connected 1920x1080+0+0 left (normal left inverted right x axis y axis) 527mm x 296mm
   1920x1080     60.00*+
DP-2 connected 1920x1080+0+0 right (normal left inverted right x axis y axis) 527mm x 296mm
   1920x1080     60.00*+
"""
class Three(Fake):
    """A main 1440p monitor with two portrait 1080p monitors around it, all piled at 0,0 by X."""
    query = THREE
    def test_portrait_size_and_names(self):
        m = D.query(); self.assertEqual(D.size(m[1]), (1080, 1920)); self.assertEqual(m[1]["rotation"], "left")
        self.assertTrue(D.friendly(2560, 1440).startswith("2K")); self.assertTrue(D.friendly(1280, 720).startswith("720p")); self.assertEqual(D.aspect(2560, 1440), "16:9")
    def test_piled_up_screens_extend_instead_of_mirroring(self):
        self.assertTrue(D.stacked(D.query())); D.apply_saved(); c = open(self.log).read()
        self.assertIn("--output DP-1 --mode 2560x1440 --rate 143.97 --pos 0x0 --rotate normal --primary", c)
        self.assertIn("--output DP-2 --mode 1920x1080 --rate 60.00 --pos 2560x0 --rotate right", c); self.assertIn("--output HDMI-A-1 --mode 1920x1080 --rate 60.00 --pos 3640x0 --rotate left", c)
    def test_left_center_right_layout_is_kept(self):
        m = D.query(); m[1]["x"] = 0; m[0]["x"] = 1080; m[2]["x"] = 1080 + 2560; D.apply(m); c = open(self.log).read()
        self.assertIn("HDMI-A-1 --mode 1920x1080 --rate 60.00 --pos 0x0 --rotate left", c); self.assertIn("DP-1 --mode 2560x1440 --rate 143.97 --pos 1080x0", c); self.assertIn("DP-2 --mode 1920x1080 --rate 60.00 --pos 3640x0 --rotate right", c)
class Rotation(unittest.TestCase):
    """Turning one monitor in a row of three (the reported setup: portrait, inverted main, portrait)."""
    def row(self):
        mk = lambda n, x, p=False: dict(name=n, primary=p, on=True, x=x, y=0, w=1920, h=1080, rotation="normal", mode="1920x1080", rate=60.0, preferred="1920x1080", modes={"1920x1080": [60.0]})
        return [mk("L", 0), mk("C", 1920, True), mk("R", 3840)]
    def test_portrait_sides_stay_touching(self):
        m = self.row(); D.rotate(m, 0, "left"); D.rotate(m, 2, "right"); D.rotate(m, 1, "inverted")
        self.assertEqual([(x["x"], D.size(x)) for x in m], [(0, (1080, 1920)), (1080, (1920, 1080)), (3000, (1080, 1920))])
        a = D.argv(m); i = a.index("L"); self.assertEqual(a[i + 1:i + 9], ["--mode", "1920x1080", "--rate", "60.00", "--pos", "0x0", "--rotate", "left"])
    def test_back_to_landscape_and_pointer(self):
        m = self.row(); D.rotate(m, 0, "left"); D.rotate(m, 0, "normal"); self.assertEqual([x["x"] for x in m], [0, 1920, 3840])
        D.rotate(m, 0, "left"); self.assertEqual(D.at(m, 500, 1500), 0); self.assertEqual(D.at(m, 1200, 10), 1); self.assertEqual(D.at(m, -1, -1), 1)
class Desk(unittest.TestCase):
    """Portrait left, inverted landscape main in the middle, portrait right: the main screen placed halfway down stays there."""
    def mons(self):
        P = lambda n, x: dict(name=n, primary=False, on=True, x=x, y=0, rotation="left", mode="1920x1080", preferred="1920x1080", rate=60.0, modes={"1920x1080": [60.0]})
        c = dict(name="C", primary=True, on=True, x=1080, y=420, rotation="inverted", mode="1920x1080", preferred="1920x1080", rate=60.0, modes={"1920x1080": [60.0]})
        return [P("L", 0), c, P("R", 3000)]
    def test_centred_main_is_not_pulled_up(self):
        m = self.mons(); D.snap(m, 1, tol=460); self.assertEqual((m[1]["x"], m[1]["y"]), (1080, 420))
    def test_line_up_centres(self):
        m = self.mons(); m[1]["y"] = 0; D.line_up(m, "centres"); self.assertEqual([(o["x"], o["y"]) for o in m], [(0, 0), (1080, 420), (3000, 0)])
    def test_argv_keeps_inverted_main(self):
        a = D.argv(self.mons()); i = a.index("C"); self.assertEqual(a[i + 1:i + 9], ["--mode", "1920x1080", "--rate", "60.00", "--pos", "1080x420", "--rotate", "inverted"])
if __name__ == "__main__": unittest.main()
