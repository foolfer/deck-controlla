#!/usr/bin/env python3
"""Deckrolla: use a Steam Deck as a wired USB gamepad for a PC.

The Deck's USB-C port is switched into USB *device* mode and presents itself
to the PC as an Xbox 360 controller (XInput). Windows drives it with its own
built-in driver, so the PC needs no software, and browsers / Xbox Cloud Gaming
see a normal Xbox controller.

If Windows will not accept the Xbox 360 mode, ``--mode hid`` presents a
generic USB HID gamepad instead (what DeckJoy did).

Input is read from the gamepad Steam Input exposes on the Deck, so Steam's
controller layouts and remapping still apply. Everything uses only the Python
standard library, so there is nothing to install on SteamOS.

Commands (most need root):
    check      diagnose USB device mode, kernel support and gamepads
    test       print the buttons/sticks Deckrolla reads (no USB needed)
    run        start the USB gamepad (Ctrl+C or closing the game stops it)
    install    copy Deckrolla to /etc/deckrolla and allow password-less start
    uninstall  remove what install added
"""

import argparse
import errno
import fcntl
import glob
import math
import os
import select
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time

VERSION = "1.1.0"

# --------------------------------------------------------------------------
# Linux evdev
# --------------------------------------------------------------------------

EV_SYN, EV_KEY, EV_ABS, EV_FF = 0x00, 0x01, 0x03, 0x15
SYN_REPORT, SYN_DROPPED = 0, 3
FF_RUMBLE = 0x50

INPUT_EVENT = struct.Struct("llHHi")  # struct input_event (64-bit)

BTN_SOUTH, BTN_EAST, BTN_C, BTN_NORTH, BTN_WEST = 0x130, 0x131, 0x132, 0x133, 0x134
BTN_TL, BTN_TR, BTN_TL2, BTN_TR2 = 0x136, 0x137, 0x138, 0x139
BTN_SELECT, BTN_START, BTN_MODE, BTN_THUMBL, BTN_THUMBR = 0x13A, 0x13B, 0x13C, 0x13D, 0x13E
BTN_DPAD_UP, BTN_DPAD_DOWN, BTN_DPAD_LEFT, BTN_DPAD_RIGHT = 0x220, 0x221, 0x222, 0x223

ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05
ABS_HAT0X, ABS_HAT0Y, ABS_HAT2X, ABS_HAT2Y = 0x10, 0x11, 0x14, 0x15

KEY_BYTES = 0x300 // 8  # KEY_MAX + 1 bits
ABS_BYTES = 0x40 // 8


def _ioc(direction, nr, size):
    return (direction << 30) | (size << 16) | (ord("E") << 8) | nr


def EVIOCGNAME(length=256):
    return _ioc(2, 0x06, length)


EVIOCGID = _ioc(2, 0x02, 8)


def EVIOCGBIT(ev, length):
    return _ioc(2, 0x20 + ev, length)


def EVIOCGKEY(length):
    return _ioc(2, 0x18, length)


def EVIOCGABS(code):
    return _ioc(2, 0x40 + code, 24)


FF_EFFECT = struct.Struct("<HhHHHHH2xHH28x")  # struct ff_effect, rumble variant
EVIOCSFF = _ioc(1, 0x80, FF_EFFECT.size)


def _bit(bits, n):
    return n // 8 < len(bits) and bool(bits[n // 8] & (1 << (n % 8)))


# --------------------------------------------------------------------------
# Gamepad state, XInput layout
# --------------------------------------------------------------------------

XB_UP, XB_DOWN, XB_LEFT, XB_RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
XB_START, XB_BACK, XB_LS, XB_RS = 0x0010, 0x0020, 0x0040, 0x0080
XB_LB, XB_RB, XB_GUIDE = 0x0100, 0x0200, 0x0400
XB_A, XB_B, XB_X, XB_Y = 0x1000, 0x2000, 0x4000, 0x8000

BUTTON_NAMES = [
    (XB_A, "A"), (XB_B, "B"), (XB_X, "X"), (XB_Y, "Y"),
    (XB_LB, "LB"), (XB_RB, "RB"), (XB_BACK, "View"), (XB_START, "Menu"),
    (XB_GUIDE, "Guide"), (XB_LS, "L3"), (XB_RS, "R3"),
    (XB_UP, "Up"), (XB_DOWN, "Down"), (XB_LEFT, "Left"), (XB_RIGHT, "Right"),
]

# Steam's virtual pad uses the Linux xpad codes: the X button is BTN_X
# (== BTN_NORTH, 0x133) and Y is BTN_Y (== BTN_WEST, 0x134).
KEY_MAP = {
    BTN_SOUTH: XB_A, BTN_EAST: XB_B, BTN_NORTH: XB_X, BTN_WEST: XB_Y,
    BTN_TL: XB_LB, BTN_TR: XB_RB, BTN_SELECT: XB_BACK, BTN_START: XB_START,
    BTN_MODE: XB_GUIDE, BTN_THUMBL: XB_LS, BTN_THUMBR: XB_RS,
    BTN_DPAD_UP: XB_UP, BTN_DPAD_DOWN: XB_DOWN,
    BTN_DPAD_LEFT: XB_LEFT, BTN_DPAD_RIGHT: XB_RIGHT,
}
TRACKED_KEYS = set(KEY_MAP) | {BTN_TL2, BTN_TR2}
LT_AXES = (ABS_Z, ABS_HAT2Y)   # xpad / Steam virtual pad, then hid-steam
RT_AXES = (ABS_RZ, ABS_HAT2X)
TRACKED_ABS = {ABS_X, ABS_Y, ABS_RX, ABS_RY, ABS_HAT0X, ABS_HAT0Y} | set(LT_AXES) | set(RT_AXES)

NEUTRAL = (0, 0, 0, 0, 0, 0, 0)  # buttons, lt, rt, lx, ly, rx, ry


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


class Mapper:
    """Turns evdev key/axis values into an XInput state tuple."""

    def __init__(self, absinfo, swap_xy=False, deadzone=0):
        self.absinfo = absinfo  # code -> (min, max)
        self.deadzone = deadzone  # percent of the stick's reach, 0 = off
        self.keys = {}
        self.abs = {}
        self.key_map = dict(KEY_MAP)
        if swap_xy:
            self.key_map[BTN_NORTH], self.key_map[BTN_WEST] = XB_Y, XB_X

    def _stick(self, code, invert=False):
        lo, hi = self.absinfo.get(code, (-32768, 32767))
        if hi <= lo:
            return 0
        v = self.abs.get(code, 0 if lo <= 0 <= hi else (lo + hi) // 2)
        n = (v - lo) * 65535 // (hi - lo) - 32768
        if invert:
            n = -n
        return _clamp(n, -32768, 32767)

    def _deadzone(self, x, y):
        """Round dead zone: inside it the stick is centred; outside it the
        rest of the travel is stretched to the full range, so there's no jump."""
        if self.deadzone <= 0:
            return x, y
        mag = math.hypot(x, y)
        dz = 32767 * self.deadzone / 100.0
        if mag <= dz:
            return 0, 0
        scale = (min(mag, 32767) - dz) / (32767 - dz) * 32767 / mag
        return (_clamp(int(round(x * scale)), -32768, 32767),
                _clamp(int(round(y * scale)), -32768, 32767))

    def _trigger(self, axes, button):
        for code in axes:
            if code in self.absinfo:
                lo, hi = self.absinfo[code]
                if hi > lo:
                    v = self.abs.get(code, lo)
                    return _clamp((v - lo) * 255 // (hi - lo), 0, 255)
        return 255 if self.keys.get(button) else 0

    def state(self):
        b = 0
        for code, bit in self.key_map.items():
            if self.keys.get(code):
                b |= bit
        hx, hy = self.abs.get(ABS_HAT0X, 0), self.abs.get(ABS_HAT0Y, 0)
        if hx < 0:
            b |= XB_LEFT
        elif hx > 0:
            b |= XB_RIGHT
        if hy < 0:
            b |= XB_UP
        elif hy > 0:
            b |= XB_DOWN
        lx, ly = self._deadzone(self._stick(ABS_X),
                                self._stick(ABS_Y, invert=True))  # XInput: up is positive
        rx, ry = self._deadzone(self._stick(ABS_RX), self._stick(ABS_RY, invert=True))
        return (
            b,
            self._trigger(LT_AXES, BTN_TL2),
            self._trigger(RT_AXES, BTN_TR2),
            lx, ly, rx, ry,
        )


def describe_state(st):
    b, lt, rt, lx, ly, rx, ry = st
    names = [n for bit, n in BUTTON_NAMES if b & bit] or ["-"]
    return "buttons: %-28s LT %3d RT %3d  L(%6d,%6d) R(%6d,%6d)" % (
        " ".join(names), lt, rt, lx, ly, rx, ry)


def pretty_state(st):
    """Human-readable state for the 'Test controls' screen; ' | ' = new line."""
    b, lt, rt, lx, ly, rx, ry = st
    names = [n for bit, n in BUTTON_NAMES if b & bit]

    def pct(v, full):
        return int(round(v * 100.0 / full))

    return " | ".join([
        "Buttons: %s" % ("  ".join(names) if names else "none"),
        "L2: %3d%%     R2: %3d%%" % (pct(lt, 255), pct(rt, 255)),
        "Left stick:  %+4d%% right  %+4d%% up" % (pct(lx, 32767), pct(ly, 32767)),
        "Right stick: %+4d%% right  %+4d%% up" % (pct(rx, 32767), pct(ry, 32767)),
    ])


# --------------------------------------------------------------------------
# Reading gamepads on the Deck
# --------------------------------------------------------------------------

STEAM_VID = 0x28DE
STEAM_VIRTUAL_PID = 0x11FF
STEAM_DECK_PID = 0x1205


def pad_score(name, vendor, product):
    """Higher is better. Prefer the pad Steam Input feeds."""
    if vendor == STEAM_VID and product == STEAM_VIRTUAL_PID:
        return 100
    lname = name.lower()
    if "steam virtual gamepad" in lname or "x-box 360 pad" in lname:
        return 80
    if vendor == STEAM_VID and product == STEAM_DECK_PID:
        return 50
    return 10


class Pad:
    def __init__(self, path, swap_xy=False, deadzone=0):
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
            self.writable = True
        except PermissionError:
            self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            self.writable = False
        try:
            buf = bytearray(256)
            fcntl.ioctl(self.fd, EVIOCGNAME(256), buf, True)
            self.name = bytes(buf).split(b"\0", 1)[0].decode("utf-8", "replace")
            buf = bytearray(8)
            fcntl.ioctl(self.fd, EVIOCGID, buf, True)
            _, self.vendor, self.product, _ = struct.unpack("HHHH", buf)
            evbits = self._bits(0, 4)
            keybits = self._bits(EV_KEY, KEY_BYTES)
            absbits = self._bits(EV_ABS, ABS_BYTES)
        except OSError:
            self.close()
            raise
        self.is_gamepad = _bit(keybits, BTN_SOUTH) and _bit(absbits, ABS_X)
        self.has_ff = _bit(evbits, EV_FF) and self.writable
        self.score = pad_score(self.name, self.vendor, self.product)
        self.abs_codes = [c for c in TRACKED_ABS if _bit(absbits, c)]
        absinfo = {}
        for code in self.abs_codes:
            info = self._absinfo(code)
            absinfo[code] = (info[1], info[2])
        self.mapper = Mapper(absinfo, swap_xy, deadzone)
        self.dropped = False
        self.ff_id = -1
        self.resync()

    def _bits(self, ev, length):
        buf = bytearray(length)
        fcntl.ioctl(self.fd, EVIOCGBIT(ev, length), buf, True)
        return bytes(buf)

    def _absinfo(self, code):
        buf = bytearray(24)
        fcntl.ioctl(self.fd, EVIOCGABS(code), buf, True)
        return struct.unpack("6i", buf)  # value, min, max, fuzz, flat, res

    def resync(self):
        buf = bytearray(KEY_BYTES)
        fcntl.ioctl(self.fd, EVIOCGKEY(KEY_BYTES), buf, True)
        for code in TRACKED_KEYS:
            self.mapper.keys[code] = _bit(buf, code)
        for code in self.abs_codes:
            self.mapper.abs[code] = self._absinfo(code)[0]

    def fileno(self):
        return self.fd

    def read(self):
        """Drain pending events. True if a tracked input changed."""
        changed = False
        while True:
            try:
                data = os.read(self.fd, INPUT_EVENT.size * 64)
            except BlockingIOError:
                return changed
            if not data:
                return changed
            for off in range(0, len(data) - INPUT_EVENT.size + 1, INPUT_EVENT.size):
                _, _, etype, code, value = INPUT_EVENT.unpack_from(data, off)
                if etype == EV_SYN:
                    if code == SYN_DROPPED:
                        self.dropped = True
                    elif code == SYN_REPORT and self.dropped:
                        self.dropped = False
                        self.resync()
                        changed = True
                elif self.dropped:
                    continue
                elif etype == EV_KEY and code in TRACKED_KEYS:
                    self.mapper.keys[code] = value != 0
                    changed = True
                elif etype == EV_ABS and code in TRACKED_ABS:
                    self.mapper.abs[code] = value
                    changed = True

    def rumble(self, strong, weak):
        """strong/weak 0-255. Blocks while Steam handles the effect."""
        if not self.has_ff:
            return
        if strong == 0 and weak == 0:
            if self.ff_id >= 0:
                os.write(self.fd, INPUT_EVENT.pack(0, 0, EV_FF, self.ff_id, 0))
            return
        buf = bytearray(FF_EFFECT.pack(FF_RUMBLE, self.ff_id, 0, 0, 0, 0xFFFF, 0,
                                       strong * 257, weak * 257))
        fcntl.ioctl(self.fd, EVIOCSFF, buf, True)
        self.ff_id = struct.unpack_from("<h", buf, 2)[0]
        os.write(self.fd, INPUT_EVENT.pack(0, 0, EV_FF, self.ff_id, 1))

    def close(self):
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = -1


def scan_pads(known, swap_xy=False, deadzone=0):
    """Open gamepads not in ``known`` (path -> Pad). Returns new pads."""
    found = []
    for path in sorted(glob.glob("/dev/input/event*")):
        if path in known:
            continue
        try:
            pad = Pad(path, swap_xy, deadzone)
        except OSError:
            continue
        if pad.is_gamepad:
            found.append(pad)
        else:
            pad.close()
    return found


class PadReader:
    """Follows every gamepad; the one used most recently drives the output."""

    def __init__(self, swap_xy=False, verbose=True, deadzone=0):
        self.swap_xy = swap_xy
        self.deadzone = deadzone
        self.verbose = verbose
        self.pads = {}
        self.active = None
        self.last_scan = 0.0

    def log(self, msg):
        if self.verbose:
            print(msg, flush=True)

    def rescan(self):
        self.last_scan = time.monotonic()
        for pad in scan_pads(self.pads, self.swap_xy, self.deadzone):
            self.pads[pad.path] = pad
            self.log("gamepad: %s (%04x:%04x, %s)%s" % (
                pad.name, pad.vendor, pad.product, pad.path,
                "" if pad.score >= 80 else "  [not Steam Input]"))
            if self.active is None or pad.score > self.active.score:
                self.active = pad

    def drop(self, pad):
        self.log("gamepad gone: %s (%s)" % (pad.name, pad.path))
        pad.close()
        self.pads.pop(pad.path, None)
        if self.active is pad:
            self.active = max(self.pads.values(), key=lambda p: p.score, default=None)

    def wait(self, timeout=1.0):
        """Wait for input. Returns the current state, or None if unchanged."""
        if time.monotonic() - self.last_scan > 2.0:
            self.rescan()
        pads = list(self.pads.values())
        if not pads:
            time.sleep(min(timeout, 0.5))
            return None
        try:
            ready, _, _ = select.select(pads, [], [], timeout)
        except (OSError, ValueError):
            ready = pads
        changed = False
        for pad in ready:
            try:
                if pad.read():
                    changed = True
                    self.active = pad
            except OSError:
                self.drop(pad)
                changed = True
        if not changed:
            return None
        return self.active.mapper.state() if self.active else NEUTRAL

    def close(self):
        for pad in list(self.pads.values()):
            pad.close()
        self.pads.clear()
        self.active = None


class Rumbler(threading.Thread):
    """Applies rumble on the Deck without ever blocking input."""

    def __init__(self, reader):
        super().__init__(daemon=True)
        self.reader = reader
        self.cond = threading.Condition()
        self.pending = None

    def set(self, strong, weak):
        with self.cond:
            self.pending = (strong, weak)
            self.cond.notify()

    def run(self):
        while True:
            with self.cond:
                while self.pending is None:
                    self.cond.wait()
                strong, weak = self.pending
                self.pending = None
            pad = self.reader.active
            if pad is not None:
                try:
                    pad.rumble(strong, weak)
                except OSError:
                    pass


# --------------------------------------------------------------------------
# USB reports and descriptors
# --------------------------------------------------------------------------

XINPUT_REPORT = struct.Struct("<BBHBBhhhh6x")  # 20 bytes


def pack_xinput(st):
    b, lt, rt, lx, ly, rx, ry = st
    return XINPUT_REPORT.pack(0x00, 0x14, b, lt, rt, lx, ly, rx, ry)


def parse_xinput_out(data):
    """Rumble command from the host -> (strong, weak), else None."""
    if len(data) >= 5 and data[0] == 0x00 and data[1] >= 0x08:
        return data[3], data[4]
    return None


FFS_DESC_MAGIC_V2, FFS_STRINGS_MAGIC = 3, 2
FFS_HAS_FS_DESC, FFS_HAS_HS_DESC = 1, 2
FFS_ALL_CTRL_RECIP = 64  # also pass us vendor requests addressed to the device

# Undocumented class descriptor real Xbox 360 pads carry. Some kernels reject
# it in FunctionFS; Windows works without it, so it is optional.
XINPUT_EXTRA_DESC = bytes([0x11, 0x21, 0x00, 0x01, 0x01, 0x25, 0x81, 0x14, 0x00,
                           0x00, 0x00, 0x00, 0x13, 0x02, 0x08, 0x00, 0x00])


def xinput_descriptors(with_extra=True):
    iface = struct.pack("<9B", 9, 4, 0, 0, 2, 0xFF, 0x5D, 0x01, 0)

    def ep(addr, interval):
        return struct.pack("<BBBBHB", 7, 5, addr, 0x03, 32, interval)

    extra = [XINPUT_EXTRA_DESC] if with_extra else []
    # IN polled every 1 ms (full speed: 1 frame, high speed: 2^(4-1) microframes)
    fs = [iface] + extra + [ep(0x81, 1), ep(0x02, 8)]
    hs = [iface] + extra + [ep(0x81, 4), ep(0x02, 8)]
    body = b"".join(fs) + b"".join(hs)
    header = struct.pack("<5I", FFS_DESC_MAGIC_V2, 20 + len(body),
                         FFS_HAS_FS_DESC | FFS_HAS_HS_DESC | FFS_ALL_CTRL_RECIP,
                         len(fs), len(hs))
    return header + body


# What a wired Xbox 360 controller tells Windows it supports, in the layout
# of an input report: every button (0xF7FF), full triggers, and sticks.
XINPUT_CAPS_INPUT = bytes([0x00, 0x14, 0xFF, 0xF7, 0xFF, 0xFF, 0xC0, 0xFF, 0xC0, 0xFF,
                           0xC0, 0xFF, 0xC0, 0xFF, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
XINPUT_CAPS_RUMBLE = bytes([0x00, 0x08, 0x00, 0xFF, 0xFF, 0x00, 0x00, 0x00])
XINPUT_SERIAL = bytes([0x44, 0x50, 0x41, 0x44])


def xinput_control_reply(rtype, req, value, index, length):
    """Data for a host-to-us IN control request, or None to stall it."""
    vendor = (rtype & 0x60) == 0x40
    recipient = rtype & 0x1F
    if vendor and req == 0x01 and recipient == 1:      # interface
        if value == 0x0100:
            return XINPUT_CAPS_INPUT[:length]
        if value == 0x0000:
            return XINPUT_CAPS_RUMBLE[:length]
    if vendor and req == 0x01 and recipient == 0:      # device: serial number
        return XINPUT_SERIAL[:length]
    if recipient == 1:
        return bytes(length)  # unknown interface request: zeros, as before
    return None


def ffs_strings():
    return struct.pack("<4I", FFS_STRINGS_MAGIC, 16, 0, 0)


FFS_EVENT = struct.Struct("<BBHHHB3x")  # struct usb_functionfs_event
FFS_BIND, FFS_UNBIND, FFS_ENABLE, FFS_DISABLE, FFS_SETUP, FFS_SUSPEND, FFS_RESUME = range(7)

# Generic HID gamepad: 16 buttons, hat, 4 x 16-bit sticks, 2 x 8-bit triggers.
HID_REPORT_DESC = bytes([
    0x05, 0x01, 0x09, 0x05, 0xA1, 0x01,             # Generic Desktop, Gamepad
    0x05, 0x09, 0x19, 0x01, 0x29, 0x10,             # Buttons 1-16
    0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x10, 0x81, 0x02,
    0x05, 0x01, 0x09, 0x39, 0x15, 0x00, 0x25, 0x07,  # Hat switch 0-7
    0x35, 0x00, 0x46, 0x3B, 0x01, 0x65, 0x14,
    0x75, 0x04, 0x95, 0x01, 0x81, 0x42,
    0x65, 0x00, 0x75, 0x04, 0x95, 0x01, 0x81, 0x03,  # padding
    0x09, 0x30, 0x09, 0x31, 0x09, 0x33, 0x09, 0x34,  # X Y Rx Ry
    0x16, 0x00, 0x80, 0x26, 0xFF, 0x7F, 0x75, 0x10, 0x95, 0x04, 0x81, 0x02,
    0x09, 0x32, 0x09, 0x35, 0x15, 0x00, 0x26, 0xFF, 0x00,  # Z Rz (triggers)
    0x75, 0x08, 0x95, 0x02, 0x81, 0x02,
    0xC0,
])
HID_REPORT = struct.Struct("<HBhhhhBB")  # 13 bytes
HID_BUTTON_ORDER = [XB_A, XB_B, XB_X, XB_Y, XB_LB, XB_RB, XB_BACK, XB_START,
                    XB_LS, XB_RS, XB_GUIDE]
HAT = {(0, -1): 0, (1, -1): 1, (1, 0): 2, (1, 1): 3, (0, 1): 4,
       (-1, 1): 5, (-1, 0): 6, (-1, -1): 7}


def pack_hid(st, invert_triggers=False):
    b, lt, rt, lx, ly, rx, ry = st
    if invert_triggers:  # for PCs (Steam) that read the trigger axes upside down
        lt, rt = 255 - lt, 255 - rt
    buttons = 0
    for i, bit in enumerate(HID_BUTTON_ORDER):
        if b & bit:
            buttons |= 1 << i
    hx = (1 if b & XB_RIGHT else 0) - (1 if b & XB_LEFT else 0)
    hy = (1 if b & XB_DOWN else 0) - (1 if b & XB_UP else 0)
    hat = HAT.get((hx, hy), 8)  # 8 = centred (null)
    # HID convention: Y grows downwards, so undo the XInput inversion
    return HID_REPORT.pack(buttons, hat, lx, _clamp(-ly, -32768, 32767),
                           rx, _clamp(-ry, -32768, 32767), lt, rt)


# --------------------------------------------------------------------------
# USB gadget (configfs)
# --------------------------------------------------------------------------

CONFIGFS = "/sys/kernel/config"
GADGET = CONFIGFS + "/usb_gadget/deckrolla"
FFS_NAME = "deckrolla"
FFS_MOUNT = "/run/deckrolla-ffs"
BIOS_HINT = (
    "The Deck's USB port is not in device mode. Turn on USB device mode in the BIOS:\n"
    "  power off, hold Volume Up + press Power -> Setup Utility -> Advanced ->\n"
    "  USB Configuration -> USB Dual Role Device -> DRD. Save and reboot.\n"
    "Then connect the Deck to the PC with a USB cable and try again.")


class SetupError(Exception):
    pass


def _write(path, value):
    with open(path, "w") as f:
        f.write(value)


def _read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def modprobe(name):
    try:
        subprocess.run(["modprobe", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
    except OSError:
        pass


def list_udcs():
    try:
        return sorted(os.listdir("/sys/class/udc"))
    except OSError:
        return []


def role_switches():
    out = []
    for path in sorted(glob.glob("/sys/class/usb_role/*/role")):
        out.append((path, _read(path, "?")))
    return out


def ensure_configfs():
    modprobe("libcomposite")
    if not os.path.isdir(CONFIGFS + "/usb_gadget"):
        if not os.path.ismount(CONFIGFS):
            subprocess.run(["mount", "-t", "configfs", "none", CONFIGFS], check=False)
    if not os.path.isdir(CONFIGFS + "/usb_gadget"):
        raise SetupError("This kernel has no USB gadget support (libcomposite / configfs).")


def force_device_role(restore):
    """Put the USB-C port in device (gadget) role; remembers what to restore.

    With DRD enabled in the BIOS the port can be either role, but it is
    normally left as host, and then a PC on the cable sees nothing.
    """
    for path, role in role_switches():
        if role != "device":
            try:
                _write(path, "device")
                restore.append((path, role))
                print("USB port role: %s -> device (%s)" % (role, path.split("/")[-2]),
                      flush=True)
            except OSError as e:
                print("Could not switch %s to device role: %s" % (path, e), flush=True)


def find_udc(wanted, restore):
    """Find the USB device controller, switching the port role first."""
    force_device_role(restore)
    udcs = list_udcs()
    deadline = time.monotonic() + 3
    while not udcs and time.monotonic() < deadline:
        time.sleep(0.2)
        udcs = list_udcs()
    if not udcs:
        raise SetupError(BIOS_HINT)
    if wanted:
        if wanted not in udcs:
            raise SetupError("USB controller %r not found (have: %s)" % (wanted, ", ".join(udcs)))
        return wanted
    return udcs[0]


UDC_STATE_HELP = {
    "not attached": "the PC is not detected on the cable. Check the cable carries "
                    "data and try another PC port (a rear USB port on the motherboard "
                    "is best)",
    "attached": "cable detected, waiting for the PC",
    "powered": "cable detected, waiting for the PC",
    "default": "the PC is starting to talk to the Deck",
    "addressed": "the PC read the device but has not set it up. Look in Windows "
                 "Device Manager for an error",
    "configured": "the PC has set up the device; it should be in Windows now",
    "suspended": "the PC put the USB port to sleep",
}


class Status:
    """Machine-readable state for the Deckrolla window (key=value lines).

    Written to /run/deckrolla/status by the root service; the window in Game
    Mode polls it. Writes are atomic and skipped when nothing changed.
    """

    path = os.environ.get("DECKROLLA_STATUS", "/run/deckrolla/status")
    lock = threading.Lock()
    fields = {}
    last_input_write = 0.0

    @classmethod
    def update(cls, **kw):
        with cls.lock:
            new = dict(cls.fields)
            for k, v in kw.items():
                new[k] = str(v).replace("\n", " ")
            if new == cls.fields:
                return
            cls.fields = new
            cls._write()

    @classmethod
    def input(cls, text):
        """Live input for the 'Test controls' view, at most 10 times a second."""
        now = time.monotonic()
        if now - cls.last_input_write >= 0.1:
            cls.last_input_write = now
            cls.update(input=text)

    # Raw state for the controller picture in "Test controls": its own tiny
    # file, written up to 60 times a second. A change held back by the rate
    # limit stays pending until flush_live() writes it.
    live_pending = None
    last_live_write = 0.0

    @classmethod
    def live_path(cls):
        return os.path.join(os.path.dirname(cls.path), "live")

    @classmethod
    def live(cls, st):
        cls.live_pending = st
        return cls.flush_live()

    @classmethod
    def flush_live(cls):
        """Writes the pending state if due. True while one is still pending."""
        st = cls.live_pending
        if st is None:
            return False
        now = time.monotonic()
        if now - cls.last_live_write < 1 / 60.0:
            return True
        cls.last_live_write = now
        cls.live_pending = None
        path = cls.live_path()
        if not os.access(os.path.dirname(path), os.W_OK):
            return False
        try:
            with open(path + ".tmp", "w") as f:
                f.write(" ".join(str(v) for v in st) + "\n")
            os.chmod(path + ".tmp", 0o644)
            os.replace(path + ".tmp", path)
        except OSError:
            pass
        return False

    @classmethod
    def reset(cls, **kw):
        with cls.lock:
            cls.fields = {}
        cls.live_pending = None
        try:
            os.unlink(cls.live_path())
        except OSError:
            pass
        cls.update(**kw)

    @classmethod
    def _write(cls):
        directory = os.path.dirname(cls.path)
        if not os.path.isdir(directory) or not os.access(directory, os.W_OK):
            return
        tmp = cls.path + ".tmp"
        try:
            with open(tmp, "w") as f:
                for k in sorted(cls.fields):
                    f.write("%s=%s\n" % (k, cls.fields[k]))
            os.chmod(tmp, 0o644)
            os.replace(tmp, cls.path)
        except OSError:
            pass


def setup_error_code(message):
    if BIOS_HINT in message:
        return "bios"
    if "lacks" in message or "no USB gadget support" in message:
        return "kernel"
    return "setup"


def poll_ms(kind, speed):
    """How often the PC reads the controls, in ms (see create_gadget)."""
    if kind == "xinput" or speed in ("high-speed", "super-speed", "super-speed-plus"):
        return 1
    return 10 if speed == "full-speed" else ""


class UdcMonitor(threading.Thread):
    """Prints the USB link state so problems on the PC side are visible."""

    def __init__(self, udc, kind=""):
        super().__init__(daemon=True)
        self.base = "/sys/class/udc/" + udc
        self.kind = kind

    def run(self):
        last = None
        while True:
            state = _read(self.base + "/state", "?")
            speed = _read(self.base + "/current_speed", "?")
            roles = ", ".join(r for _, r in role_switches()) or "-"
            cur = (state, speed, roles)
            if cur != last:
                last = cur
                print("USB link: %s (speed %s, port role %s) - %s" % (
                    state, speed, roles, UDC_STATE_HELP.get(state, "")), flush=True)
                Status.update(link=state, speed=speed if state == "configured" else "",
                              poll_ms=poll_ms(self.kind, speed) if state == "configured" else "")
            time.sleep(0.5)


def unbind_gadget():
    if os.path.isdir(GADGET):
        try:
            _write(GADGET + "/UDC", "\n")
        except OSError:
            pass


def remove_gadget():
    unbind_gadget()
    if os.path.isdir(GADGET):
        for cfg in glob.glob(GADGET + "/configs/*"):
            for entry in os.listdir(cfg):
                if os.path.islink(os.path.join(cfg, entry)):
                    os.unlink(os.path.join(cfg, entry))
            for d in glob.glob(cfg + "/strings/*"):
                os.rmdir(d)
    if os.path.ismount(FFS_MOUNT):
        if subprocess.run(["umount", FFS_MOUNT], stderr=subprocess.DEVNULL).returncode:
            subprocess.run(["umount", "-l", FFS_MOUNT], check=False)
    if os.path.isdir(GADGET):
        for d in glob.glob(GADGET + "/configs/*") + glob.glob(GADGET + "/functions/*") \
                + glob.glob(GADGET + "/strings/*"):
            try:
                os.rmdir(d)
            except OSError:
                pass
        try:
            os.rmdir(GADGET)
        except OSError:
            pass
    try:
        os.rmdir(FFS_MOUNT)
    except OSError:
        pass


def other_gadgets():
    """[(name, udc)] of USB gadgets set up by other programs (e.g. DeckJoy)."""
    out = []
    for path in sorted(glob.glob(CONFIGFS + "/usb_gadget/*")):
        if os.path.realpath(path) != os.path.realpath(GADGET) and os.path.isdir(path):
            out.append((os.path.basename(path), _read(path + "/UDC")))
    return out


def release_other_gadgets():
    """Unbinds other programs' gadgets from the USB port. Returns their names."""
    released = []
    for name, udc in other_gadgets():
        if not udc:
            continue
        try:
            _write("%s/usb_gadget/%s/UDC" % (CONFIGFS, name), "\n")
            released.append(name)
            print("Released the USB port from another program's gadget '%s' "
                  "(DeckJoy leaves one behind)." % name, flush=True)
        except OSError as e:
            print("Could not release gadget '%s': %s" % (name, e), flush=True)
    return released


def create_gadget(mode):
    """Create the gadget skeleton and its function. Returns the function dir."""
    os.makedirs(GADGET)
    if mode == "xinput":
        # Microsoft Xbox 360 Controller IDs: Windows loads its built-in driver.
        ids = {"idVendor": "0x045e", "idProduct": "0x028e", "bcdDevice": "0x0114",
               "bDeviceClass": "0xff", "bDeviceSubClass": "0xff", "bDeviceProtocol": "0xff"}
        product = "Controller"
    else:
        ids = {"idVendor": "0x1209", "idProduct": "0x0d3c", "bcdDevice": "0x0100",
               "bDeviceClass": "0x00", "bDeviceSubClass": "0x00", "bDeviceProtocol": "0x00"}
        product = "Deckrolla Gamepad"
    ids["bcdUSB"] = "0x0200"
    for k, v in ids.items():
        _write("%s/%s" % (GADGET, k), v)
    if mode == "xinput":
        # What a real 360 pad is; our endpoints are polled every 1 ms anyway.
        # The HID function is left at high speed: at full speed Linux has the
        # PC poll it only every 10 ms, at high speed every 1 ms.
        try:
            _write(GADGET + "/max_speed", "full-speed")
        except OSError:
            pass
    os.makedirs(GADGET + "/strings/0x409")
    _write(GADGET + "/strings/0x409/manufacturer", "Deckrolla")
    _write(GADGET + "/strings/0x409/product", product)
    _write(GADGET + "/strings/0x409/serialnumber", "DECKROLLA0001")
    os.makedirs(GADGET + "/configs/c.1/strings/0x409")
    _write(GADGET + "/configs/c.1/MaxPower", "500")
    _write(GADGET + "/configs/c.1/bmAttributes", "0xa0")
    _write(GADGET + "/configs/c.1/strings/0x409/configuration", "Deckrolla")

    if mode == "xinput":
        modprobe("usb_f_fs")
        func = GADGET + "/functions/ffs." + FFS_NAME
    else:
        modprobe("usb_f_hid")
        func = GADGET + "/functions/hid.usb0"
    try:
        os.makedirs(func)
    except OSError as e:
        missing = "usb_f_fs (FunctionFS)" if mode == "xinput" else "usb_f_hid"
        raise SetupError("The kernel lacks %s: %s" % (missing, e))
    if mode == "hid":
        _write(func + "/protocol", "0")
        _write(func + "/subclass", "0")
        _write(func + "/report_length", str(HID_REPORT.size))
        with open(func + "/report_desc", "wb") as f:
            f.write(HID_REPORT_DESC)
    os.symlink(func, GADGET + "/configs/c.1/" + os.path.basename(func))
    return func


class Sink:
    """Sends the newest state to the host whenever it changes."""

    name = "?"

    def __init__(self):
        self.cond = threading.Condition()
        self.latest = NEUTRAL
        self.enabled = False
        self.generation = 0
        self.stopped = False
        self.on_rumble = None
        self.reports = 0
        self.delivered = False
        self.write_errors = set()

    def push(self, st):
        with self.cond:
            if st != self.latest:
                self.latest = st
                self.cond.notify_all()

    def set_enabled(self, on):
        with self.cond:
            if on and not self.enabled:
                self.generation += 1
            self.enabled = on
            self.cond.notify_all()

    def _writer(self, fd, pack):
        sent, sent_gen = None, -1
        while True:
            with self.cond:
                while not self.stopped and not (
                        self.enabled and (self.latest != sent or self.generation != sent_gen)):
                    self.cond.wait(0.5)
                if self.stopped:
                    return
                st, gen = self.latest, self.generation
            try:
                os.write(fd, pack(st))
                sent, sent_gen = st, gen
                self.reports += 1
                if st != NEUTRAL and not self.delivered:
                    self.delivered = True
                    Status.update(delivered=1)
                    print("The PC is reading the controller: first button press "
                          "delivered.", flush=True)
            except OSError as e:
                if e.errno == errno.EBADF:
                    return
                if e.errno not in self.write_errors:
                    self.write_errors.add(e.errno)
                    print("Sending to the PC failed: %s" % os.strerror(e.errno), flush=True)
                # host unplugged / not configured: wait for it to come back
                self.on_write_error()
                time.sleep(0.05)

    def on_write_error(self):
        pass

    def stop(self):
        with self.cond:
            self.stopped = True
            self.cond.notify_all()


class XInputSink(Sink):
    name = "Xbox 360 controller"
    kind = "xinput"

    def __init__(self, with_extra):
        super().__init__()
        self.fds = []
        self.ep0 = os.open(FFS_MOUNT + "/ep0", os.O_RDWR)
        self.fds.append(self.ep0)
        os.write(self.ep0, xinput_descriptors(with_extra))
        os.write(self.ep0, ffs_strings())
        print("Xbox 360 descriptors accepted (%s the extra class descriptor)." % (
            "with" if with_extra else "without"), flush=True)
        self.setup_logged = 0
        self.ep_in = os.open(FFS_MOUNT + "/ep1", os.O_RDWR)
        self.ep_out = os.open(FFS_MOUNT + "/ep2", os.O_RDWR)
        self.fds += [self.ep_in, self.ep_out]

    def start(self):
        for target in (self._ep0_loop, self._out_loop,
                       lambda: self._writer(self.ep_in, pack_xinput)):
            threading.Thread(target=target, daemon=True).start()

    def on_write_error(self):
        # A failed write means the host is gone; ENABLE will bring it back.
        pass

    def _ep0_loop(self):
        while not self.stopped:
            try:
                data = os.read(self.ep0, FFS_EVENT.size * 4)
            except OSError:
                if self.stopped:
                    return
                time.sleep(0.1)
                continue
            for off in range(0, len(data) - FFS_EVENT.size + 1, FFS_EVENT.size):
                rtype, req, value, index, length, etype = FFS_EVENT.unpack_from(data, off)
                if etype == FFS_ENABLE:
                    print("PC connected: Windows sees an Xbox 360 controller.", flush=True)
                    self.set_enabled(True)
                elif etype in (FFS_DISABLE, FFS_UNBIND):
                    if self.enabled:
                        print("PC disconnected.", flush=True)
                    self.set_enabled(False)
                elif etype == FFS_SETUP:
                    self._setup(rtype, req, value, index, length)

    def _setup(self, rtype, req, value, index, length):
        # Vendor requests the Windows Xbox driver sends after connecting.
        reply = xinput_control_reply(rtype, req, value, index, length) \
            if rtype & 0x80 else b""
        if self.setup_logged < 40:
            self.setup_logged += 1
            print("PC request: type %02x req %02x value %04x index %04x len %d -> %s" % (
                rtype, req, value, index, length,
                "stall" if reply is None else
                ("%d bytes" % len(reply) if rtype & 0x80 else "ok")), flush=True)
        try:
            if not rtype & 0x80:
                os.read(self.ep0, length)
            elif reply is None:
                os.read(self.ep0, 0)  # reading during an IN request stalls it
            else:
                os.write(self.ep0, reply)
        except OSError:
            pass

    def _out_loop(self):
        while not self.stopped:
            try:
                data = os.read(self.ep_out, 64)
            except OSError:
                if self.stopped:
                    return
                time.sleep(0.1)
                continue
            if not getattr(self, "out_logged", False):
                self.out_logged = True
                print("PC sent its first command (%s)." % data[:8].hex(" "), flush=True)
            rumble = parse_xinput_out(data)
            if rumble is not None and any(rumble):
                Status.update(pc_rumble=1)
            if rumble is not None and self.on_rumble:
                self.on_rumble(*rumble)

    def close(self):
        self.stop()
        for fd in self.fds:
            try:
                os.close(fd)
            except OSError:
                pass
        self.fds = []


class HidSink(Sink):
    name = "generic HID gamepad"
    kind = "hid"

    def __init__(self, func, invert_triggers=False):
        super().__init__()
        self.invert_triggers = invert_triggers
        self.fd = os.open(self._hidg_path(func), os.O_RDWR)

    @staticmethod
    def _hidg_path(func):
        dev = _read(func + "/dev")
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            for path in glob.glob("/dev/hidg*"):
                try:
                    rdev = os.stat(path).st_rdev
                except OSError:
                    continue
                if not dev or "%d:%d" % (os.major(rdev), os.minor(rdev)) == dev:
                    return path
            time.sleep(0.1)
        raise SetupError("HID gadget device /dev/hidgN did not appear.")

    def start(self):
        # hidg has no connect event; writes fail until the PC configures us.
        self.enabled = True
        pack = lambda st: pack_hid(st, self.invert_triggers)  # noqa: E731
        threading.Thread(target=self._writer, args=(self.fd, pack), daemon=True).start()

    def on_write_error(self):
        with self.cond:
            self.generation += 1  # resend once the host is back

    def close(self):
        self.stop()
        try:
            os.close(self.fd)
        except OSError:
            pass


def start_usb(mode, udc_wanted, restore, invert_triggers=False):
    """Bring up the gadget. Returns a started Sink."""
    ensure_configfs()
    released = release_other_gadgets()
    if released:
        Status.update(released=",".join(released))
    udc = find_udc(udc_wanted, restore)
    attempts = []
    if mode in ("auto", "xinput"):
        attempts += [("xinput", True), ("xinput", False)]
    if mode in ("auto", "hid"):
        attempts.append(("hid", False))
    last_error = None
    for kind, extra in attempts:
        remove_gadget()
        sink = None
        try:
            func = create_gadget(kind)
            if kind == "xinput":
                os.makedirs(FFS_MOUNT, exist_ok=True)
                subprocess.run(["mount", "-t", "functionfs", FFS_NAME, FFS_MOUNT], check=True)
                sink = XInputSink(extra)
            _write(GADGET + "/UDC", udc)
            if kind == "hid":
                sink = HidSink(func, invert_triggers)
            sink.start()
            sink.udc = udc
            print("USB gadget up on %s as a %s." % (udc, sink.name), flush=True)
            return sink
        except (OSError, SetupError, subprocess.CalledProcessError) as e:
            last_error = e
            if sink is not None:
                sink.stop()
                unbind_gadget()
                sink.close()
            if isinstance(e, SetupError) and "lacks" in str(e) and kind == "xinput":
                print("Xbox 360 mode unavailable: %s" % e, flush=True)
            elif not (kind == "xinput" and extra):
                print("%s mode failed: %s" % (kind, e), flush=True)
    remove_gadget()
    raise SetupError("Could not start the USB gadget: %s" % last_error)


def restore_roles(restore):
    for path, role in reversed(restore):
        try:
            _write(path, role)
        except OSError:
            pass
    restore.clear()


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def need_root():
    if os.geteuid() != 0:
        sys.exit("This needs root. Run it with sudo.")


class _Exit(Exception):
    pass


def _on_signal(signum, frame):
    raise _Exit()


class TriggerWatch:
    """Notices L2/R2 that read as pressed even at rest on the Deck's side.

    A trigger that is never released below 80% over hundreds of inputs is
    stuck, or reversed by the controller layout.
    """

    def __init__(self):
        self.changes = 0
        self.lows = [255, 255]
        self.started = time.monotonic()
        self.reported = None

    def feed(self, st):
        self.changes += 1
        self.lows = [min(self.lows[0], st[1]), min(self.lows[1], st[2])]
        if self.changes < 300 or time.monotonic() - self.started < 20:
            return
        stuck = ",".join(n for n, low in zip(("L2", "R2"), self.lows) if low >= 200)
        if stuck != self.reported:
            self.reported = stuck
            Status.update(trig_stuck=stuck)
            if stuck:
                print("%s read as pressed even at rest." % stuck, flush=True)


class Backlight:
    """Turns the Deck's screen backlight down while the Deckrolla window asks
    for it (Screen off), and always back up afterwards."""

    def __init__(self, base="/sys/class/backlight"):
        self.path = None
        self.saved = None
        names = sorted(glob.glob(base + "/*"), key=lambda p: (not os.path.basename(p).startswith("amdgpu"), p))
        for path in names:
            if _read(path + "/max_brightness", "0").isdigit() and int(_read(path + "/max_brightness", "0")) > 0:
                self.path = path
                break

    def set_dark(self, dark):
        if self.path is None or dark == (self.saved is not None):
            return
        try:
            if dark:
                self.saved = _read(self.path + "/brightness")
                _write(self.path + "/brightness", "0")
                print("Screen off (backlight %s -> 0)." % self.saved, flush=True)
            else:
                _write(self.path + "/brightness", self.saved)
                print("Screen back on (backlight %s)." % self.saved, flush=True)
                self.saved = None
        except OSError as e:
            print("Could not change the backlight: %s" % e, flush=True)
            if not dark:
                self.saved = None

    @property
    def dark(self):
        return self.saved is not None


def rumble_test_path():
    """The file the Deckrolla window creates to ask for a vibration test."""
    req = os.environ.get("DECKROLLA_REQUEST")
    return os.path.join(os.path.dirname(req), "rumble-test") if req else None


def run_rumble_test(reader, path):
    try:
        os.unlink(path)
    except OSError:
        return
    pad = reader.active or next(iter(reader.pads.values()), None)
    if pad is None or not pad.has_ff:
        result = "nopad" if pad is None else "unsupported"
        Status.update(rumble_test="%d:%s" % (time.time(), result))
        print("Vibration test: %s." % result, flush=True)
        return

    def buzz():
        try:
            pad.rumble(200, 200)
            time.sleep(0.6)
            pad.rumble(0, 0)
            result = "ok"
        except OSError as e:
            result = "failed"
            print("Vibration test failed: %s" % e, flush=True)
        Status.update(rumble_test="%d:%s" % (time.time(), result))

    threading.Thread(target=buzz, daemon=True).start()


def cmd_run(args):
    need_root()
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, _on_signal)
    restore = []
    sink = None
    reader = PadReader(swap_xy=args.swap_xy, deadzone=args.deadzone)
    Status.reset(state="starting", link="", mode=args.mode, input_seen=0, no_input=0,
                 delivered=0, input="", pad="", rumble_on=0 if args.no_rumble else 1)
    rumble_test = rumble_test_path()
    dark_request = rumble_test and os.path.join(os.path.dirname(rumble_test), "dark")
    backlight = Backlight()
    try:
        sink = start_usb(args.mode, args.udc, restore, args.invert_triggers)
        Status.update(state="running", mode=sink.kind)
        UdcMonitor(sink.udc, sink.kind).start()
        if not args.no_rumble:
            rumbler = Rumbler(reader)
            rumbler.start()
            sink.on_rumble = rumbler.set
        reader.rescan()
        if not reader.pads:
            print("Waiting for a gamepad... (launch Deckrolla from Game Mode so "
                  "Steam Input is active)", flush=True)
        print("Running. Close this game (or press Ctrl+C) to give the USB port back.",
              flush=True)
        started = time.monotonic()
        seen_input = warned = False
        pending = False
        triggers = TriggerWatch()
        while True:
            st = reader.wait(0.02 if pending else (0.2 if backlight.dark else 1.0))
            if dark_request:
                backlight.set_dark(os.path.lexists(dark_request))
            pending = Status.flush_live()
            if rumble_test and os.path.lexists(rumble_test):
                run_rumble_test(reader, rumble_test)
            if reader.active is not None:
                Status.update(pad=reader.active.name)
            if st is not None:
                sink.push(st)
                Status.input(pretty_state(st))
                pending = Status.live(st)
                triggers.feed(st)
                if args.verbose:
                    print(describe_state(st), flush=True)
                if not seen_input and st != NEUTRAL:
                    seen_input = True
                    Status.update(input_seen=1, no_input=0)
                    print("Receiving the Deck's controls from '%s' and sending them to "
                          "the PC (%s)." % (reader.active.name if reader.active else "?",
                                            describe_state(st)), flush=True)
            if not seen_input and not warned and time.monotonic() - started > 15:
                warned = True
                Status.update(no_input=1)
                print("No button presses seen from the Deck yet. If you pressed buttons, "
                      "Steam Input isn't sending them to Deckrolla: set the Deckrolla "
                      "shortcut's controller layout to the 'Gamepad' template. "
                      "Gamepads found: %s" % (", ".join(
                          "%s (%04x:%04x)" % (p.name, p.vendor, p.product)
                          for p in reader.pads.values()) or "none"), flush=True)
    except SetupError as e:
        print("ERROR: %s" % e, file=sys.stderr, flush=True)
        Status.update(state="error", error=setup_error_code(str(e)), message=str(e))
        return 1
    except _Exit:
        Status.update(state="stopped")
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        backlight.set_dark(False)     # first: never leave the screen dark
        if sink is not None:
            sink.push(NEUTRAL)        # release everything before leaving
            time.sleep(0.05)
            sink.stop()
        unbind_gadget()               # wakes the threads blocked on USB
        if sink is not None:
            sink.close()
        remove_gadget()
        restore_roles(restore)
        reader.close()
        print("Stopped. USB port is back to normal.", flush=True)
    return 0


def cmd_test(args):
    reader = PadReader(swap_xy=args.swap_xy, deadzone=args.deadzone)
    reader.rescan()
    if not reader.pads:
        print("No gamepad found. If you're not root, try sudo. In Game Mode, "
              "launch this from a non-Steam game so Steam Input is active.")
    print("Press buttons and move sticks. Ctrl+C to quit.")
    last = None
    try:
        while True:
            st = reader.wait(1.0)
            if st is not None and st != last:
                last = st
                src = reader.active.name if reader.active else "?"
                print("\r%s  [%s]   " % (describe_state(st), src), end="", flush=True)
    except KeyboardInterrupt:
        print()
    finally:
        reader.close()
    return 0


def _module_status(name):
    release = os.uname().release
    if os.path.isdir("/sys/module/" + name):
        return "loaded"
    base = "/lib/modules/" + release
    builtin = _read(base + "/modules.builtin")
    if ("/%s.ko" % name) in builtin:
        return "built in"
    if glob.glob(base + "/**/%s.ko*" % name, recursive=True):
        return "available"
    return "MISSING"


def cmd_check(args):
    ok = True
    print("Deckrolla %s, kernel %s, Python %s" % (
        VERSION, os.uname().release, sys.version.split()[0]))
    for mod in ("libcomposite", "usb_f_fs", "usb_f_hid"):
        status = _module_status(mod)
        print("  kernel module %-13s %s" % (mod + ":", status))
        if mod == "libcomposite" and status == "MISSING":
            ok = False
    udcs = list_udcs()
    print("  USB device controller:   %s" % (", ".join(udcs) or "none"))
    for udc in udcs:
        print("  USB link %s: %s" % (udc, _read("/sys/class/udc/%s/state" % udc, "?")))
    for path, role in role_switches():
        print("  USB role %s: %s" % (path.split("/")[-2], role))
    if not udcs:
        if role_switches():
            print("    (no controller yet; 'run' switches the port to device mode)")
        else:
            ok = False
            print("    " + BIOS_HINT.replace("\n", "\n    "))
    reader = PadReader(swap_xy=False, verbose=False)
    reader.rescan()
    if reader.pads:
        for pad in reader.pads.values():
            print("  gamepad: %s (%04x:%04x) %s%s" % (
                pad.name, pad.vendor, pad.product, pad.path,
                "  <- Steam Input" if pad.score >= 80 else ""))
    else:
        unreadable = [p for p in glob.glob("/dev/input/event*") if not os.access(p, os.R_OK)]
        print("  gamepad: none found%s" % (" (run with sudo)" if unreadable else ""))
    reader.close()
    installed = os.path.exists(INSTALL_DIR + "/deckrolla.py") and _unit_active(PATH_UNIT)
    print("  installed for Game Mode: %s" % ("yes" if installed else "no (run install.sh)"))
    print("Looks good." if ok else "Problems found, see above.")
    return 0 if ok else 1


# --------------------------------------------------------------------------
# Game Mode integration
#
# Steam starts games in an environment where sudo may not work, so the game
# never needs root. install sets up a root systemd service plus a path unit
# watching a request file in the user's home. The launcher writes its PID
# there; the service runs while that PID is alive and the file exists, and
# deletes the file when it ends.
# --------------------------------------------------------------------------

INSTALL_DIR = "/etc/deckrolla"
PYTHON = "/usr/bin/python3"
SERVICE_UNIT = "deckrolla.service"
PATH_UNIT = "deckrolla.path"
UNIT_DIR = "/etc/systemd/system"
RUN_DIR = "/run/deckrolla"
SERVE_LOG = RUN_DIR + "/deckrolla.log"
# Deckrolla was called DeckPad up to version 1.8; its system part is
# removed when Deckrolla is installed.
LEGACY_NAME = "deck" + "pad"
LEGACY_UNITS = (LEGACY_NAME + ".path", LEGACY_NAME + ".service")
LEGACY_FILES = ("/etc/sudoers.d/" + LEGACY_NAME, "/etc/sudoers.d/deckrolla")
LEGACY_DIRS = ("/etc/" + LEGACY_NAME, "/run/" + LEGACY_NAME)


def _unit_active(unit):
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0
    except OSError:
        return False


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # a zombie is as good as gone
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return False


def read_request(path):
    """Returns (pid, [options]) from the launcher's request file."""
    import shlex
    import stat
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise SetupError("request file is not a regular file")
    with open(path) as f:
        lines = f.read(4096).splitlines()
    pid = int(lines[0])
    opts = shlex.split(lines[1]) if len(lines) > 1 else []
    return pid, opts


def cmd_serve(args):
    """Started by systemd when the Game Mode launcher asks for Deckrolla."""
    need_root()
    os.makedirs(RUN_DIR, exist_ok=True)
    os.chmod(RUN_DIR, 0o755)
    log = open(SERVE_LOG, "w", buffering=1)
    os.chmod(SERVE_LOG, 0o644)
    sys.stdout = sys.stderr = log
    rc = 1
    signal.signal(signal.SIGTERM, _on_signal)
    try:
        try:
            pid, opts = read_request(args.request)
        except (OSError, ValueError, IndexError, SetupError) as e:
            print("ERROR: bad request from the launcher: %s" % e)
            return 1
        cmd = "run"
        if opts and opts[0] in ("run", "test", "check"):
            cmd = opts.pop(0)

        def watchdog():
            while _pid_alive(pid) and os.path.lexists(args.request):
                time.sleep(0.25)
            os.kill(os.getpid(), signal.SIGTERM)

        threading.Thread(target=watchdog, daemon=True).start()
        os.environ["DECKROLLA_REQUEST"] = os.path.abspath(args.request)
        try:
            sub_args = build_parser().parse_args([cmd] + opts)
        except SystemExit:
            return 2
        try:
            rc = sub_args.func(sub_args)
        except _Exit:
            rc = 0
        return rc
    except _Exit:
        return 0
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # we are leaving anyway
        try:
            os.unlink(args.request)  # tells the launcher we are done
        except OSError:
            pass
        log.flush()


def cmd_install(args):
    need_root()
    import pwd
    user = os.environ.get("SUDO_USER") or "deck"
    try:
        pw = pwd.getpwnam(user)
    except KeyError:
        sys.exit("Unknown user %r" % user)
    request_dir = os.path.join(pw.pw_dir, ".local/state/deckrolla")
    request = request_dir + "/request"
    for d in (os.path.join(pw.pw_dir, ".local"), os.path.join(pw.pw_dir, ".local/state"),
              request_dir):
        if not os.path.isdir(d):
            os.makedirs(d)
            os.chown(d, pw.pw_uid, pw.pw_gid)

    os.makedirs(INSTALL_DIR, exist_ok=True)
    target = INSTALL_DIR + "/deckrolla.py"
    shutil.copyfile(os.path.abspath(__file__), target)
    os.chown(target, 0, 0)
    os.chmod(target, 0o755)

    service = (
        "[Unit]\n"
        "Description=Deckrolla: Steam Deck as a USB gamepad\n"
        "\n"
        "[Service]\n"
        "Type=simple\n"
        "ExecStart=%s %s serve --request %s\n"
        "KillMode=mixed\n"
        "TimeoutStopSec=5\n" % (PYTHON, target, request))
    path = (
        "[Unit]\n"
        "Description=Start Deckrolla when its Game Mode launcher asks\n"
        "\n"
        "[Path]\n"
        "PathExists=%s\n"
        "Unit=%s\n"
        "\n"
        "[Install]\n"
        "WantedBy=multi-user.target\n" % (request, SERVICE_UNIT))
    for name, text in ((SERVICE_UNIT, service), (PATH_UNIT, path)):
        with open(os.path.join(UNIT_DIR, name), "w") as f:
            f.write(text)
    remove_legacy()
    if os.path.lexists(request):
        os.unlink(request)
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "reset-failed", PATH_UNIT, SERVICE_UNIT],
                   stderr=subprocess.DEVNULL)
    subprocess.run(["systemctl", "enable", PATH_UNIT], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["systemctl", "restart", PATH_UNIT], check=True)
    print("Installed %s and the Deckrolla service for user '%s'." % (target, user))
    return 0


def remove_legacy(unit_dir=UNIT_DIR, run=subprocess.run):
    """Removes what DeckPad (Deckrolla's old name) installed. Returns True if
    there was anything."""
    found = False
    for unit in LEGACY_UNITS:
        if os.path.exists(os.path.join(unit_dir, unit)):
            found = True
            run(["systemctl", "disable", "--now", unit],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            os.unlink(os.path.join(unit_dir, unit))
    for path in LEGACY_FILES:
        if os.path.exists(path):
            found = True
            os.unlink(path)
    for d in LEGACY_DIRS:
        if os.path.isdir(d):
            found = True
            shutil.rmtree(d, ignore_errors=True)
    if found:
        print("Removed the old DeckPad service (Deckrolla's previous name).")
    return found


def cmd_uninstall(args):
    need_root()
    subprocess.run(["systemctl", "disable", "--now", PATH_UNIT],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["systemctl", "stop", SERVICE_UNIT], stderr=subprocess.DEVNULL)
    for path in (os.path.join(UNIT_DIR, PATH_UNIT), os.path.join(UNIT_DIR, SERVICE_UNIT),
                 INSTALL_DIR + "/deckrolla.py"):
        if os.path.exists(path):
            os.unlink(path)
    subprocess.run(["systemctl", "daemon-reload"], stderr=subprocess.DEVNULL)
    try:
        os.rmdir(INSTALL_DIR)
    except OSError:
        pass
    print("Uninstalled.")
    return 0


def deadzone_pct(text):
    v = int(text)
    if not 0 <= v <= 50:
        raise argparse.ArgumentTypeError("dead zone must be 0-50")
    return v


def build_parser():
    p = argparse.ArgumentParser(description="Use the Steam Deck as a wired USB gamepad.")
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="start the USB gamepad")
    run.add_argument("--mode", choices=["auto", "xinput", "hid"], default="hid",
                     help="hid = generic gamepad (default), xinput = Xbox 360 "
                          "controller (experimental), auto = xinput, else hid")
    run.add_argument("--udc", help="USB device controller to use (see check)")
    run.add_argument("--swap-xy", action="store_true", help="swap X and Y buttons")
    run.add_argument("--no-rumble", action="store_true", help="ignore rumble from the PC")
    run.add_argument("--invert-triggers", action="store_true",
                     help="hid mode: flip L2/R2 if the PC reads them as pressed at rest")
    run.add_argument("--deadzone", type=deadzone_pct, default=0, metavar="PERCENT",
                     help="stick dead zone, 0-50%% of the stick's reach (default 0 = off)")
    run.add_argument("-v", "--verbose", action="store_true", help="print every input change")
    run.set_defaults(func=cmd_run)
    test = sub.add_parser("test", help="show the input Deckrolla reads")
    test.add_argument("--swap-xy", action="store_true")
    test.add_argument("--deadzone", type=deadzone_pct, default=0, metavar="PERCENT")
    test.set_defaults(func=cmd_test)
    sub.add_parser("check", help="diagnose the setup").set_defaults(func=cmd_check)
    sub.add_parser("install", help="install for launching from Game Mode") \
        .set_defaults(func=cmd_install)
    sub.add_parser("uninstall", help="remove the install").set_defaults(func=cmd_uninstall)
    serve = sub.add_parser("serve", help=argparse.SUPPRESS)
    serve.add_argument("--request", required=True)
    serve.set_defaults(func=cmd_serve)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
