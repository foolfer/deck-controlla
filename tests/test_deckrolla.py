import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "deckrolla"))
import deckrolla as d  # noqa: E402


def steam_pad_mapper(**kw):
    """Mapper set up like Steam's virtual Xbox 360 pad on the Deck."""
    info = {d.ABS_X: (-32768, 32767), d.ABS_Y: (-32768, 32767),
            d.ABS_RX: (-32768, 32767), d.ABS_RY: (-32768, 32767),
            d.ABS_Z: (0, 255), d.ABS_RZ: (0, 255),
            d.ABS_HAT0X: (-1, 1), d.ABS_HAT0Y: (-1, 1)}
    return d.Mapper(info, **kw)


class IoctlNumbers(unittest.TestCase):
    def test_match_linux_headers(self):
        self.assertEqual(d.EVIOCGNAME(256), 0x81004506)
        self.assertEqual(d.EVIOCGABS(0), 0x80184540)
        self.assertEqual(d.EVIOCGID, 0x80084502)
        self.assertEqual(d.FF_EFFECT.size, 48)
        self.assertEqual(d.EVIOCSFF, 0x40304580)
        self.assertEqual(d.INPUT_EVENT.size, 24)


class Mapping(unittest.TestCase):
    def test_neutral(self):
        self.assertEqual(steam_pad_mapper().state(), d.NEUTRAL)

    def test_buttons(self):
        m = steam_pad_mapper()
        for code in (d.BTN_SOUTH, d.BTN_NORTH, d.BTN_TL, d.BTN_START, d.BTN_THUMBR):
            m.keys[code] = True
        self.assertEqual(m.state()[0], d.XB_A | d.XB_X | d.XB_LB | d.XB_START | d.XB_RS)

    def test_swap_xy(self):
        m = steam_pad_mapper(swap_xy=True)
        m.keys[d.BTN_NORTH] = True
        self.assertEqual(m.state()[0], d.XB_Y)

    def test_hat_and_dpad_keys(self):
        m = steam_pad_mapper()
        m.abs[d.ABS_HAT0X], m.abs[d.ABS_HAT0Y] = -1, -1
        self.assertEqual(m.state()[0], d.XB_LEFT | d.XB_UP)
        m = steam_pad_mapper()
        m.keys[d.BTN_DPAD_DOWN] = True
        self.assertEqual(m.state()[0], d.XB_DOWN)

    def test_sticks_inverted_y(self):
        m = steam_pad_mapper()
        m.abs[d.ABS_X], m.abs[d.ABS_Y] = 32767, -32768  # right and up
        m.abs[d.ABS_RX], m.abs[d.ABS_RY] = -32768, 32767  # left and down
        _, _, _, lx, ly, rx, ry = m.state()
        self.assertEqual((lx, ly, rx, ry), (32767, 32767, -32768, -32767))

    def test_other_ranges(self):
        m = d.Mapper({d.ABS_X: (0, 1023), d.ABS_HAT2Y: (0, 1023)})
        m.abs[d.ABS_X], m.abs[d.ABS_HAT2Y] = 1023, 1023
        st = m.state()
        self.assertEqual(st[3], 32767)
        self.assertEqual(st[1], 255)  # hid-steam style left trigger

    def test_digital_trigger_fallback(self):
        m = d.Mapper({})
        m.keys[d.BTN_TR2] = True
        self.assertEqual(m.state()[2], 255)

    def test_pad_score_prefers_steam_input(self):
        self.assertGreater(d.pad_score("Microsoft X-Box 360 pad 0", 0x28DE, 0x11FF),
                           d.pad_score("Steam Deck", 0x28DE, 0x1205))


class DeadZone(unittest.TestCase):
    def sticks(self, deadzone, x, y):
        m = steam_pad_mapper(deadzone=deadzone)
        m.abs[d.ABS_X], m.abs[d.ABS_Y] = x, -y  # evdev: down is positive
        return m.state()[3:5]

    def test_off_passes_through(self):
        self.assertEqual(self.sticks(0, 1000, 0), (1000, 0))

    def test_inside_is_centred(self):
        # 10% of 32767 is ~3277; a drifting stick at ~2000 reads as centred
        self.assertEqual(self.sticks(10, 2000, -1500), (0, 0))

    def test_outside_starts_from_zero_and_reaches_full(self):
        x, y = self.sticks(10, 3600, 0)
        self.assertTrue(0 < x < 600 and y == 0, x)
        self.assertEqual(self.sticks(10, 32767, 0), (32767, 0))
        self.assertEqual(self.sticks(10, -32768, 0), (-32767, 0))

    def test_round_keeps_direction(self):
        x, y = self.sticks(20, 20000, 20000)
        self.assertEqual(x, y)
        self.assertGreater(x, 0)

    def test_right_stick_too(self):
        m = steam_pad_mapper(deadzone=10)
        m.abs[d.ABS_RX] = 2000
        self.assertEqual(m.state()[5], 0)

    def test_parser(self):
        a = d.build_parser().parse_args(["run", "--deadzone", "15"])
        self.assertEqual(a.deadzone, 15)
        self.assertEqual(d.build_parser().parse_args(["run"]).deadzone, 0)
        with self.assertRaises(SystemExit):
            d.build_parser().parse_args(["run", "--deadzone", "80"])


class OptionsFile(unittest.TestCase):
    def sh(self, script, line=""):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "options")
            if line:
                with open(path, "w") as f:
                    f.write(line + "\n")
            here = os.path.join(os.path.dirname(__file__), "..", "deckrolla", "options.sh")
            return subprocess.run(
                ["bash", "-c", '. "$1"; ' + script, "sh", here],
                env=dict(os.environ, OPTIONS_FILE=path),
                capture_output=True, text=True, check=True).stdout.strip()

    def test_deadzone_round_trip(self):
        self.assertEqual(self.sh("opt_load; opt_deadzone_label; opt_line",
                                 "--mode hid --swap-xy --deadzone 15"),
                         "15%\n--mode hid --swap-xy --deadzone 15")

    def test_deadzone_default_off(self):
        self.assertEqual(self.sh("opt_load; opt_deadzone_label; opt_line", "--mode hid"),
                         "Off\n--mode hid")


class Pretty(unittest.TestCase):
    def test_pretty_state(self):
        text = d.pretty_state((d.XB_A | d.XB_LB, 128, 255, 32767, -32768, 0, 0))
        self.assertEqual(text.split(" | ")[0], "Buttons: A  LB")
        self.assertIn("L2:  50%", text)
        self.assertIn("R2: 100%", text)
        self.assertIn("+100% right", text)
        self.assertIn("-100% up", text)


class Reports(unittest.TestCase):
    def test_xinput_report(self):
        r = d.pack_xinput((d.XB_A | d.XB_UP, 10, 255, -1, 2, -32768, 32767))
        self.assertEqual(len(r), 20)
        self.assertEqual(r[:2], b"\x00\x14")
        self.assertEqual(struct.unpack_from("<HBBhhhh", r, 2),
                         (d.XB_A | d.XB_UP, 10, 255, -1, 2, -32768, 32767))
        self.assertEqual(r[14:], bytes(6))

    def test_rumble_parse(self):
        self.assertEqual(d.parse_xinput_out(bytes([0, 8, 0, 200, 50, 0, 0, 0])), (200, 50))
        self.assertIsNone(d.parse_xinput_out(bytes([1, 3, 2])))  # LED command

    def test_hid_report(self):
        r = d.pack_hid((d.XB_A | d.XB_B | d.XB_UP | d.XB_RIGHT, 1, 2, 3, 100, 5, -100))
        self.assertEqual(len(r), 13)
        buttons, hat, lx, ly, rx, ry, lt, rt = d.HID_REPORT.unpack(r)
        self.assertEqual((buttons, hat), (0b11, 1))  # up-right
        self.assertEqual((lx, ly, rx, ry, lt, rt), (3, -100, 5, 100, 1, 2))
        self.assertEqual(d.HID_REPORT.unpack(d.pack_hid(d.NEUTRAL))[1], 8)  # centred

    def test_hid_invert_triggers(self):
        rest = d.HID_REPORT.unpack(d.pack_hid(d.NEUTRAL, invert_triggers=True))
        self.assertEqual(rest[6:], (255, 255))
        full = d.HID_REPORT.unpack(d.pack_hid((0, 255, 200, 0, 0, 0, 0), True))
        self.assertEqual(full[6:], (0, 55))

    def test_hid_report_descriptor_size_matches_report(self):
        bits, size, desc, i = 0, 0, d.HID_REPORT_DESC, 0
        while i < len(desc):
            prefix = desc[i]
            n = prefix & 3
            n = 4 if n == 3 else n
            value = int.from_bytes(desc[i + 1:i + 1 + n], "little")
            tag = prefix & 0xFC
            if tag == 0x74:
                size = value
            elif tag == 0x94:
                count = value
            elif tag == 0x80:  # Input
                bits += size * count
            i += 1 + n
        self.assertEqual(bits, d.HID_REPORT.size * 8)


class Descriptors(unittest.TestCase):
    def check(self, with_extra):
        blob = d.xinput_descriptors(with_extra)
        magic, length, flags, fs, hs = struct.unpack_from("<5I", blob)
        self.assertEqual((magic, length, flags), (3, len(blob), 3 | 64))
        n = 4 if with_extra else 3
        self.assertEqual((fs, hs), (n, n))
        # walk descriptors and check every bLength
        off, seen = 20, 0
        while off < len(blob):
            self.assertGreater(blob[off], 0)
            seen += 1
            off += blob[off]
        self.assertEqual(off, len(blob))
        self.assertEqual(seen, fs + hs)
        iface = blob[20:29]
        self.assertEqual(iface[5:8], b"\xff\x5d\x01")  # XInput class triple

    def test_with_and_without_extra(self):
        self.check(True)
        self.check(False)

    def test_control_replies(self):
        self.assertEqual(d.xinput_control_reply(0xC1, 1, 0x0100, 0, 20), d.XINPUT_CAPS_INPUT)
        self.assertEqual(len(d.XINPUT_CAPS_INPUT), 20)
        self.assertEqual(d.xinput_control_reply(0xC1, 1, 0x0000, 0, 8), d.XINPUT_CAPS_RUMBLE)
        self.assertEqual(d.xinput_control_reply(0xC0, 1, 0, 0, 4), d.XINPUT_SERIAL)
        self.assertEqual(d.xinput_control_reply(0xC1, 1, 0x0100, 0, 2), b"\x00\x14")
        self.assertEqual(d.xinput_control_reply(0xC1, 9, 0, 0, 3), bytes(3))
        self.assertIsNone(d.xinput_control_reply(0xC0, 9, 0, 0, 3))

    def test_strings(self):
        self.assertEqual(d.ffs_strings(), struct.pack("<4I", 2, 16, 0, 0))


class Cli(unittest.TestCase):
    def test_parser(self):
        with self.assertRaises(SystemExit):
            d.main(["--version"])


if __name__ == "__main__":
    unittest.main()
