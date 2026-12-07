import os
import struct
import sys
import tempfile
import time
import unittest
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "deckrolla"))
import deckrolla as d  # noqa: E402
import steam_art  # noqa: E402
import tester  # noqa: E402


def vdf_shortcuts(entries):
    """Binary shortcuts.vdf with the given entries (dicts of str/int)."""
    out = b"\x00shortcuts\x00"
    for i, e in enumerate(entries):
        out += b"\x00" + str(i).encode() + b"\x00"
        for k, v in e.items():
            if isinstance(v, int):
                out += b"\x02" + k.encode() + b"\x00" + struct.pack("<i", v)
            else:
                out += b"\x01" + k.encode() + b"\x00" + v.encode() + b"\x00"
        out += b"\x00tags\x00\x08" + b"\x08"
    return out + b"\x08\x08"


class SteamArt(unittest.TestCase):
    LAUNCHER = "/home/deck/.local/share/deckrolla/Deckrolla"

    def write_vdf(self, entries):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "shortcuts.vdf")
        with open(path, "wb") as f:
            f.write(vdf_shortcuts(entries))
        return path

    def test_appid_from_vdf(self):
        path = self.write_vdf([
            {"appid": -12345, "AppName": "Other", "Exe": '"/usr/bin/other"'},
            {"appid": -2000000000, "AppName": "Deckrolla", "Exe": '"%s"' % self.LAUNCHER},
        ])
        self.assertEqual(steam_art.shortcut_appids(path, self.LAUNCHER),
                         [-2000000000 & 0xFFFFFFFF])

    def test_appid_fallback(self):
        exe = '"%s"' % self.LAUNCHER
        path = self.write_vdf([{"AppName": "Deckrolla", "Exe": exe}])
        want = zlib.crc32((exe + "Deckrolla").encode()) | 0x80000000
        self.assertEqual(steam_art.shortcut_appids(path, self.LAUNCHER), [want])

    def test_install_and_remove(self):
        home = tempfile.mkdtemp()
        user = os.path.join(home, ".local/share/Steam/userdata/123/config")
        os.makedirs(user)
        with open(os.path.join(user, "shortcuts.vdf"), "wb") as f:
            f.write(vdf_shortcuts([{"appid": 77, "AppName": "Deckrolla",
                                    "Exe": '"%s"' % self.LAUNCHER}]))
        assets = os.path.join(os.path.dirname(__file__), "..", "assets")
        old = steam_art.STEAM_DIRS
        steam_art.STEAM_DIRS = [os.path.join(home, ".local/share/Steam")]
        try:
            self.assertEqual(steam_art.main(["install", self.LAUNCHER, assets]), 0)
            grid = os.path.join(user, "grid")
            self.assertEqual(sorted(os.listdir(grid)),
                             ["77.png", "77_hero.png", "77_icon.png", "77_logo.png", "77p.png"])
            steam_art.main(["remove", self.LAUNCHER])
            self.assertEqual(os.listdir(grid), [])
        finally:
            steam_art.STEAM_DIRS = old


class LiveFile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = d.Status.path
        d.Status.path = os.path.join(self.dir, "status")
        d.Status.last_live_write = 0.0
        d.Status.live_pending = None

    def tearDown(self):
        d.Status.path = self.old

    def test_rate_limit_keeps_last_state(self):
        live = os.path.join(self.dir, "live")
        self.assertFalse(d.Status.live((1, 2, 3, 4, 5, 6, 7)))
        self.assertEqual(tester.read_live(live), (1, 2, 3, 4, 5, 6, 7))
        # too soon: held back, then written by flush_live
        self.assertTrue(d.Status.live((0, 0, 0, 0, 0, 0, 0)))
        self.assertEqual(tester.read_live(live), (1, 2, 3, 4, 5, 6, 7))
        time.sleep(0.02)
        self.assertFalse(d.Status.flush_live())
        self.assertEqual(tester.read_live(live), (0, 0, 0, 0, 0, 0, 0))

    def test_reset_removes_it(self):
        d.Status.live(d.NEUTRAL)
        d.Status.reset(state="starting")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "live")))


class Checks(unittest.TestCase):
    def test_poll_ms(self):
        self.assertEqual(d.poll_ms("hid", "high-speed"), 1)
        self.assertEqual(d.poll_ms("hid", "full-speed"), 10)
        self.assertEqual(d.poll_ms("xinput", "full-speed"), 1)
        self.assertEqual(d.poll_ms("hid", "UNKNOWN"), "")

    def test_other_gadgets_released(self):
        root = tempfile.mkdtemp()
        for name, udc in (("deckrolla", "x"), ("deckjoy", "fe800000.usb"), ("idle", "")):
            os.makedirs(os.path.join(root, "usb_gadget", name))
            with open(os.path.join(root, "usb_gadget", name, "UDC"), "w") as f:
                f.write(udc + "\n")
        old = d.CONFIGFS, d.GADGET
        d.CONFIGFS, d.GADGET = root, root + "/usb_gadget/deckrolla"
        try:
            self.assertEqual(d.other_gadgets(), [("deckjoy", "fe800000.usb"), ("idle", "")])
            self.assertEqual(d.release_other_gadgets(), ["deckjoy"])
            self.assertEqual(d.other_gadgets(), [("deckjoy", ""), ("idle", "")])
        finally:
            d.CONFIGFS, d.GADGET = old

    def test_trigger_watch(self):
        seen = []
        old = d.Status.update
        d.Status.update = classmethod(lambda cls, **kw: seen.append(kw))
        try:
            w = d.TriggerWatch()
            w.started -= 30
            for i in range(299):
                w.feed((i % 2, 255, i % 200, 0, 0, 0, 0))
            self.assertEqual(seen, [])
            w.feed((0, 230, 0, 0, 0, 0, 0))
            self.assertEqual(seen, [{"trig_stuck": "L2"}])
            w.feed((0, 0, 0, 0, 0, 0, 0))  # released after all
            self.assertEqual(seen[-1], {"trig_stuck": ""})
        finally:
            d.Status.update = old

    def test_rumble_test(self):
        class FakePad:
            has_ff = True
            calls = []

            def rumble(self, strong, weak):
                self.calls.append((strong, weak))

        class FakeReader:
            active = FakePad()
            pads = {}

        seen = []
        old = d.Status.update
        d.Status.update = classmethod(lambda cls, **kw: seen.append(kw))
        path = os.path.join(tempfile.mkdtemp(), "rumble-test")
        open(path, "w").close()
        try:
            d.run_rumble_test(FakeReader(), path)
            for _ in range(50):
                if seen:
                    break
                time.sleep(0.05)
            self.assertFalse(os.path.exists(path))
            self.assertEqual(FakePad.calls, [(200, 200), (0, 0)])
            self.assertTrue(seen[0]["rumble_test"].endswith(":ok"))
        finally:
            d.Status.update = old


class BacklightTest(unittest.TestCase):
    def test_dark_and_restore(self):
        base = tempfile.mkdtemp()
        for name, mx, cur in (("acpi_video0", "0", "0"), ("amdgpu_bl0", "255", "180")):
            os.makedirs(os.path.join(base, name))
            for f, v in (("max_brightness", mx), ("brightness", cur)):
                with open(os.path.join(base, name, f), "w") as fh:
                    fh.write(v + "\n")
        bl = d.Backlight(base)
        self.assertTrue(bl.path.endswith("amdgpu_bl0"))
        read = lambda: open(os.path.join(bl.path, "brightness")).read().strip()
        bl.set_dark(True)
        self.assertEqual(read(), "0")
        bl.set_dark(True)  # twice: still remembers 180, not 0
        self.assertTrue(bl.dark)
        bl.set_dark(False)
        self.assertEqual(read(), "180")
        self.assertFalse(bl.dark)

    def test_no_backlight(self):
        bl = d.Backlight(tempfile.mkdtemp())
        bl.set_dark(True)
        self.assertFalse(bl.dark)


class Legacy(unittest.TestCase):
    def test_removes_old_units(self):
        units = tempfile.mkdtemp()
        for u in d.LEGACY_UNITS:
            open(os.path.join(units, u), "w").close()
        calls = []
        self.assertTrue(d.remove_legacy(units, lambda cmd, **kw: calls.append(cmd)))
        self.assertEqual(os.listdir(units), [])
        self.assertIn(["systemctl", "disable", "--now", d.LEGACY_NAME + ".path"], calls)
        self.assertNotEqual(d.LEGACY_NAME, "deckrolla")


class Report(unittest.TestCase):
    def test_issue_url_fits_and_keeps_newest_log(self):
        import urllib.parse
        report = "Deckrolla 2.0.0\n\n✓ Installed\n! Connected, but slowly\n\n== Log\n" + \
            "\n".join("log line %03d with some text in it" % i for i in range(200))
        url = tester.issue_url(report, "foolfer/deck-controlla")
        self.assertLessEqual(len(url), tester.REPORT_URL_LIMIT)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["template"], ["bug_report.yml"])
        self.assertEqual(q["title"], ["Problem: Connected, but slowly"])
        body = q["report"][0]
        self.assertIn("✓ Installed", body)
        self.assertIn("log line 199", body)
        self.assertNotIn("log line 000", body)

    def test_both_log_sections_survive(self):
        import urllib.parse
        report = "Deckrolla 2.1.2\n\n! Something\n\n== Launcher\n" + \
            "\n".join("launcher line %02d with (noise) and ?=! chars" % i for i in range(40)) + \
            "\n\n== Log\n" + "\n".join("log line %03d with some text in it" % i for i in range(200))
        url = tester.issue_url(report, "foolfer/deck-controlla")
        self.assertLessEqual(len(url), tester.REPORT_URL_LIMIT)
        body = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["report"][0]
        self.assertIn("launcher line 39", body)
        self.assertIn("log line 199", body)
        self.assertIn("== Log", body)

    def test_qr_matrix_shape(self):
        import qr
        m = qr.qr_matrix("x" * 1500, "L")
        self.assertEqual(len(m), len(m[0]))
        self.assertEqual((len(m) - 17) % 4, 0)


class Tester(unittest.TestCase):
    def test_read_live_rejects_garbage(self):
        path = os.path.join(tempfile.mkdtemp(), "live")
        with open(path, "w") as f:
            f.write("1 2 x\n")
        self.assertIsNone(tester.read_live(path))
        self.assertIsNone(tester.read_live(path + ".missing"))

    def test_done_hit_area_scales(self):
        t = tester.Tester(None, None)
        self.assertTrue(t.hit_done(640, 728, 1280, 800))
        self.assertTrue(t.hit_done(1280, 1456, 2560, 1600))
        self.assertFalse(t.hit_done(100, 100, 1280, 800))

    def test_snapshot_draws(self):
        try:
            tester.Lib(["cairo", "libcairo.so.2"], tester.CAIRO)
        except OSError:
            self.skipTest("no cairo")
        out = os.path.join(tempfile.mkdtemp(), "t.png")
        self.assertEqual(tester.main(["--snapshot", out, "--state", "4096 128 0 0 0 0 0"]), 0)
        self.assertGreater(os.path.getsize(out), 10000)


if __name__ == "__main__":
    unittest.main()
