#!/usr/bin/env python3
"""Deckrolla "Test controls" screen: a drawing of the Deck whose buttons light
up as they are pressed, with the sticks and L2/R2 shown live.

Standard library only: it draws with cairo and opens its window with Xlib
through ctypes (both are part of SteamOS, which needs them for its own
dialogs). It reads the state the Deckrolla service writes to /run/deckrolla/live
("buttons lt rt lx ly rx ry", XInput layout).

    python3 tester.py [--live FILE] [--parent PID] [--demo]

Exit codes: 0 closed by the user, 2 no display or library (the caller then
falls back to its text view).
"""

import argparse
import ctypes
import urllib.parse
import ctypes.util
import math
import os
import select
import signal
import sys
import time

W, H = 1280, 800  # the layout's own size; scaled to the window
HINT_SECONDS = 5  # how long "Screen off" shows its hint

HERE = os.path.dirname(os.path.abspath(__file__))
LOGO_CANDIDATES = [os.path.join(HERE, "..", "assets", "logo-wide.png"),
                   os.path.join(HERE, "assets", "logo-wide.png")]

# XInput button bits (same as deckrolla.py)
XB_UP, XB_DOWN, XB_LEFT, XB_RIGHT = 0x0001, 0x0002, 0x0004, 0x0008
XB_START, XB_BACK, XB_LS, XB_RS = 0x0010, 0x0020, 0x0040, 0x0080
XB_LB, XB_RB, XB_GUIDE = 0x0100, 0x0200, 0x0400
XB_A, XB_B, XB_X, XB_Y = 0x1000, 0x2000, 0x4000, 0x8000


def hexrgb(h, a=1.0):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)) + (a,)


BG = hexrgb("#0A0C10")
BODY = hexrgb("#161A21")
BODY_EDGE = hexrgb("#2A313C")
PART = hexrgb("#252B35")
PART_EDGE = hexrgb("#3A4351")
PAD = hexrgb("#1B2028")
SCREEN = hexrgb("#06080B")
TEXT = hexrgb("#F6F6F6")
DIM = hexrgb("#8A8F98")
FAINT = hexrgb("#5A616C")
BLUE1 = hexrgb("#27CDF6")
BLUE2 = hexrgb("#1778F6")
ON_BLUE = hexrgb("#06121F")


# ---------------------------------------------------------------- libraries

class Lib:
    """Thin ctypes wrapper: lib.fn(...) with argtypes declared up front."""

    def __init__(self, names, protos):
        self.dll = None
        for name in names:
            path = ctypes.util.find_library(name) or name
            try:
                self.dll = ctypes.CDLL(path)
                break
            except OSError:
                continue
        if self.dll is None:
            raise OSError("cannot load %s" % names[0])
        for fn, (res, args) in protos.items():
            f = getattr(self.dll, fn)
            f.restype, f.argtypes = res, args
            setattr(self, fn, f)


P, D, I, U, L, UL = (ctypes.c_void_p, ctypes.c_double, ctypes.c_int, ctypes.c_uint,
                     ctypes.c_long, ctypes.c_ulong)
S = ctypes.c_char_p


class TextExtents(ctypes.Structure):
    _fields_ = [(n, D) for n in ("x_bearing", "y_bearing", "width", "height",
                                 "x_advance", "y_advance")]


CAIRO = {
    "cairo_create": (P, [P]), "cairo_destroy": (None, [P]),
    "cairo_surface_destroy": (None, [P]), "cairo_surface_flush": (None, [P]),
    "cairo_image_surface_create": (P, [I, I, I]),
    "cairo_image_surface_create_from_png": (P, [S]),
    "cairo_image_surface_get_width": (I, [P]), "cairo_image_surface_get_height": (I, [P]),
    "cairo_surface_status": (I, [P]),
    "cairo_xlib_surface_create": (P, [P, UL, P, I, I]),
    "cairo_xlib_surface_set_size": (None, [P, I, I]),
    "cairo_save": (None, [P]), "cairo_restore": (None, [P]),
    "cairo_translate": (None, [P, D, D]), "cairo_scale": (None, [P, D, D]),
    "cairo_set_source_rgba": (None, [P, D, D, D, D]),
    "cairo_set_source_surface": (None, [P, P, D, D]),
    "cairo_set_source": (None, [P, P]),
    "cairo_paint": (None, [P]), "cairo_paint_with_alpha": (None, [P, D]),
    "cairo_fill": (None, [P]), "cairo_fill_preserve": (None, [P]),
    "cairo_stroke": (None, [P]), "cairo_clip": (None, [P]),
    "cairo_new_path": (None, [P]), "cairo_new_sub_path": (None, [P]),
    "cairo_close_path": (None, [P]),
    "cairo_move_to": (None, [P, D, D]), "cairo_line_to": (None, [P, D, D]),
    "cairo_arc": (None, [P, D, D, D, D, D]),
    "cairo_rectangle": (None, [P, D, D, D, D]),
    "cairo_set_line_width": (None, [P, D]),
    "cairo_set_line_cap": (None, [P, I]), "cairo_set_line_join": (None, [P, I]),
    "cairo_select_font_face": (None, [P, S, I, I]),
    "cairo_set_font_size": (None, [P, D]),
    "cairo_text_extents": (None, [P, S, ctypes.POINTER(TextExtents)]),
    "cairo_show_text": (None, [P, S]),
    "cairo_pattern_create_linear": (P, [D, D, D, D]),
    "cairo_pattern_create_radial": (P, [D, D, D, D, D, D]),
    "cairo_pattern_add_color_stop_rgba": (None, [P, D, D, D, D, D]),
    "cairo_pattern_destroy": (None, [P]),
}

XLIB = {
    "XOpenDisplay": (P, [S]), "XCloseDisplay": (I, [P]),
    "XDefaultScreen": (I, [P]), "XRootWindow": (UL, [P, I]),
    "XDefaultVisual": (P, [P, I]), "XDefaultDepth": (I, [P, I]),
    "XCreateSimpleWindow": (UL, [P, UL, I, I, U, U, U, UL, UL]),
    "XSelectInput": (I, [P, UL, L]), "XMapWindow": (I, [P, UL]),
    "XStoreName": (I, [P, UL, S]), "XInternAtom": (UL, [P, S, I]),
    "XSetWMProtocols": (I, [P, UL, ctypes.POINTER(UL), I]),
    "XChangeProperty": (I, [P, UL, UL, UL, I, I, P, I]),
    "XPending": (I, [P]), "XNextEvent": (I, [P, P]), "XFlush": (I, [P]),
    "XConnectionNumber": (I, [P]),
    "XLookupKeysym": (UL, [P, I]),
}

KeyPress, ButtonPress, Expose, ConfigureNotify, ClientMessage = 2, 4, 12, 22, 33
MASKS = (1 << 0) | (1 << 2) | (1 << 15) | (1 << 17)  # key, button, exposure, structure


# ---------------------------------------------------------------- drawing

class Painter:
    def __init__(self, cairo, cr):
        self.c, self.cr = cairo, cr

    def __getattr__(self, name):  # p.fill() -> cairo_fill(cr)
        fn = getattr(self.c, "cairo_" + name)
        return lambda *a: fn(self.cr, *a)

    def rgba(self, col, alpha=None):
        r, g, b, a = col
        self.set_source_rgba(r, g, b, a if alpha is None else alpha)

    def rrect(self, x, y, w, h, r):
        r = min(r, w / 2.0, h / 2.0)
        self.new_sub_path()
        self.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        self.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        self.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        self.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
        self.close_path()

    def circle(self, x, y, r):
        self.new_sub_path()
        self.arc(x, y, r, 0, 2 * math.pi)

    def blue(self, y0, y1):
        pat = self.c.cairo_pattern_create_linear(0, y0, 0, y1)
        self.c.cairo_pattern_add_color_stop_rgba(pat, 0, *BLUE1)
        self.c.cairo_pattern_add_color_stop_rgba(pat, 1, *BLUE2)
        self.set_source(pat)
        self.c.cairo_pattern_destroy(pat)

    def glow(self, x, y, r):
        pat = self.c.cairo_pattern_create_radial(x, y, 0, x, y, r)
        self.c.cairo_pattern_add_color_stop_rgba(pat, 0, BLUE2[0], BLUE2[1], BLUE2[2], 0.45)
        self.c.cairo_pattern_add_color_stop_rgba(pat, 1, BLUE2[0], BLUE2[1], BLUE2[2], 0)
        self.set_source(pat)
        self.circle(x, y, r)
        self.fill()
        self.c.cairo_pattern_destroy(pat)

    def part(self, lit, y0, y1, edge=True):
        """Fills (and strokes) the current path as a button, lit or not."""
        if lit:
            self.blue(y0, y1)
            self.fill()
            self.new_path()
            return
        self.rgba(PART)
        self.fill_preserve()
        if edge:
            self.rgba(PART_EDGE)
            self.set_line_width(2)
            self.stroke()
        self.new_path()

    def text(self, x, y, s, size, col=TEXT, bold=False, align="left"):
        s = s.encode("utf-8")
        self.select_font_face(b"sans-serif", 0, 1 if bold else 0)
        self.set_font_size(size)
        ext = TextExtents()
        self.text_extents(s, ctypes.byref(ext))
        if align == "center":
            x -= ext.x_advance / 2.0
        elif align == "right":
            x -= ext.x_advance
        self.rgba(col)
        self.move_to(x, y)
        self.show_text(s)
        return ext.x_advance

    def label(self, x, y, s, lit, size=22):
        """A button label centred on (x, y)."""
        self.text(x, y + size * 0.36, s, size, ON_BLUE if lit else DIM, True, "center")


# Layout (logical coordinates). Body of a handheld: a wide bar with grips.
BODY_SHAPES = [(110, 232, 1060, 310, 110), (110, 232, 300, 380, 130), (870, 232, 300, 380, 130)]
SCREEN_RECT = (448, 262, 384, 232, 20)
LSTICK, RSTICK = (330, 338), (950, 338)
DPAD, ABXY = (192, 336), (1088, 336)
LPAD, RPAD = (300, 478), (980, 478)
DONE = (540, 692, 200, 72)
SCREEN_OFF_BUTTON = (520, 610, 240, 72)
REPORT_DONE = (960, 660, 200, 72)
REPORT_URL_LIMIT = 1900  # bytes: keeps the QR code easy to scan off the screen
LOG_HEADER = "== Log"
LAUNCHER_HEADER = "== Launcher"


def issue_url(report, repo, limit=REPORT_URL_LIMIT):
    """GitHub "new issue" link with the report filled in. Drops the oldest
    lines of the log sections, keeping a few of each, until it fits in a QR
    code; then anything past the limit."""
    lines = report.rstrip("\n").splitlines()
    title = "Problem report"
    for line in lines:
        if line.startswith(("✗", "!")):
            title = "Problem: " + line.lstrip("✗! ").strip()
            break
    base = "https://github.com/%s/issues/new?template=bug_report.yml&title=%s&report=" % (
        repo, urllib.parse.quote_plus(title[:80]))

    def url(ls):
        return base + urllib.parse.quote_plus("\n".join(ls))

    def section(header):
        """(first, end) line indexes of a section's body, or None."""
        if header not in lines:
            return None
        first = lines.index(header) + 1
        end = first
        while end < len(lines) and not lines[end].startswith("== "):
            end += 1
        return first, end

    keep = 6  # lines each log section keeps while the other one is trimmed
    while len(url(lines)) > limit:
        trimmed = False
        for header in (LOG_HEADER, LAUNCHER_HEADER):
            sec = section(header)
            if sec and sec[1] - sec[0] > keep:
                del lines[sec[0]]
                trimmed = True
                break
        if not trimmed:
            if keep > 0:
                keep -= 1
            elif lines:
                lines.pop()
            else:
                break
    return url(lines)


class Tester:
    def __init__(self, cairo, logo):
        self.c = cairo
        self.logo = logo
        self.state = None

    def draw(self, cr, width, height, done_down=False):
        p = Painter(self.c, cr)
        p.rgba(BG)
        p.paint()
        scale = min(width / float(W), height / float(H))
        p.save()
        p.translate((width - W * scale) / 2.0, (height - H * scale) / 2.0)
        p.scale(scale, scale)
        st = self.state or (0, 0, 0, 0, 0, 0, 0)
        b, lt, rt, lx, ly, rx, ry = st
        on = lambda bit: bool(b & bit)

        # Header
        x = 48
        if self.logo:
            lw = self.c.cairo_image_surface_get_width(self.logo)
            lh = self.c.cairo_image_surface_get_height(self.logo)
            s = 44.0 / lh
            p.save()
            p.translate(48, 36)
            p.scale(s, s)
            p.set_source_surface(self.logo, 0, 0)
            p.paint()
            p.restore()
            x = 48 + lw * s + 20
        p.text(x, 70, "Test controls", 32, TEXT, True)
        p.text(W - 48, 70, "Everything you press also goes to the PC", 20, DIM, False, "right")

        # Triggers (drawn behind the body) with their percentage above.
        for cx, val, name, mirror in ((240, lt, "L2", False), (1040, rt, "R2", True)):
            pct = int(round(val * 100 / 255.0))
            tx, ty, tw, th = cx - 80, 150, 160, 58
            p.rrect(tx, ty, tw, th, 22)
            p.rgba(PART)
            p.fill_preserve()
            p.rgba(PART_EDGE)
            p.set_line_width(2)
            p.stroke()
            if val > 0:  # fill from the bottom, like pressing it in
                p.save()
                p.rrect(tx, ty, tw, th, 22)
                p.clip()
                fill = th * val / 255.0
                p.rectangle(tx, ty + th - fill, tw, fill)
                p.blue(ty, ty + th)
                p.fill()
                p.restore()
                if val >= 250:
                    p.glow(cx, ty + th / 2.0, 110)
            p.text(cx, 132, "%s  %d%%" % (name, pct), 26, TEXT if val else DIM, True, "center")

        # Bumpers
        for cx, bit, name in ((240, XB_LB, "L1"), (1040, XB_RB, "R1")):
            if on(bit):
                p.glow(cx, 214, 100)
            p.rrect(cx - 110, 198, 220, 50, 22)
            p.part(on(bit), 198, 248)
            p.label(cx, 215, name, on(bit), 16)

        # Body: outline every shape, then fill them all, so only the outer
        # edge of their union shows.
        p.set_line_width(6)
        p.rgba(BODY_EDGE)
        for r in BODY_SHAPES:
            p.rrect(*r)
            p.stroke()
        p.rgba(BODY)
        for r in BODY_SHAPES:
            p.rrect(*r)
            p.fill()

        # Screen with the numbers
        sx, sy, sw, sh, sr = SCREEN_RECT
        p.rrect(sx, sy, sw, sh, sr)
        p.rgba(SCREEN)
        p.fill_preserve()
        p.rgba(BODY_EDGE)
        p.set_line_width(2)
        p.stroke()
        mid = sx + sw / 2.0
        if self.state is None:
            p.text(mid, sy + 108, "Press any button", 26, TEXT, True, "center")
            p.text(mid, sy + 144, "Waiting for the controls...", 18, DIM, False, "center")
        else:
            def pct(v):
                return int(round(v * 100 / 32767.0))
            rows = (("L2 / R2", "%d%%  /  %d%%" % (round(lt * 100 / 255.0), round(rt * 100 / 255.0))),
                    ("Left stick", "%+d  %+d" % (pct(lx), pct(ly))),
                    ("Right stick", "%+d  %+d" % (pct(rx), pct(ry))))
            y = sy + 62
            for k, v in rows:
                p.text(sx + 32, y, k, 20, DIM)
                p.text(sx + sw - 32, y, v, 22, TEXT, True, "right")
                y += 46
            names = [n for bit, n in ((XB_A, "A"), (XB_B, "B"), (XB_X, "X"), (XB_Y, "Y"),
                                      (XB_LB, "L1"), (XB_RB, "R1"), (XB_LS, "L3"), (XB_RS, "R3"),
                                      (XB_BACK, "View"), (XB_START, "Menu"), (XB_GUIDE, "Steam"),
                                      (XB_UP, "Up"), (XB_DOWN, "Down"), (XB_LEFT, "Left"),
                                      (XB_RIGHT, "Right")) if on(bit)]
            p.text(mid, sy + sh - 30, "  ".join(names) if names else "No buttons pressed", 18,
                   BLUE1 if names else FAINT, bool(names), "center")

        # Trackpads: not sent to the PC on their own (Steam maps them), so
        # they stay in the background.
        for cx, cy in (LPAD, RPAD):
            p.rrect(cx - 62, cy - 62, 124, 124, 22)
            p.rgba(PAD)
            p.fill_preserve()
            p.rgba(BODY_EDGE)
            p.set_line_width(2)
            p.stroke()

        # D-pad: four arms around a centre square
        cx, cy = DPAD
        arm_l, arm_w = 38, 34
        half = arm_w / 2.0
        for bit, dx, dy in ((XB_UP, 0, -1), (XB_DOWN, 0, 1), (XB_LEFT, -1, 0), (XB_RIGHT, 1, 0)):
            if dx:
                x0 = cx + half + 2 if dx > 0 else cx - half - 2 - arm_l
                p.rrect(x0, cy - half, arm_l, arm_w, 8)
                p.part(on(bit), cy - half, cy + half)
            else:
                y0 = cy + half + 2 if dy > 0 else cy - half - 2 - arm_l
                p.rrect(cx - half, y0, arm_w, arm_l, 8)
                p.part(on(bit), y0, y0 + arm_l)
        p.rrect(cx - half, cy - half, arm_w, arm_w, 4)
        p.rgba(PAD)
        p.fill()

        # Sticks: the cap follows the stick, lit when clicked (L3/R3).
        for (cx, cy), sxv, syv, bit, name in ((LSTICK, lx, ly, XB_LS, "L3"),
                                             (RSTICK, rx, ry, XB_RS, "R3")):
            p.circle(cx, cy, 54)
            p.rgba(PAD)
            p.fill_preserve()
            p.rgba(PART_EDGE)
            p.set_line_width(2)
            p.stroke()
            dx, dy = sxv / 32767.0 * 22, -syv / 32767.0 * 22
            moved = abs(sxv) > 2000 or abs(syv) > 2000
            if moved:
                p.rgba(BLUE1, 0.9)
                p.set_line_width(3)
                p.set_line_cap(1)
                p.move_to(cx, cy)
                p.line_to(cx + dx * 1.9, cy + dy * 1.9)
                p.stroke()
            if on(bit):
                p.glow(cx + dx, cy + dy, 90)
            p.circle(cx + dx, cy + dy, 36)
            p.part(on(bit), cy + dy - 36, cy + dy + 36)
            p.circle(cx + dx, cy + dy, 27)
            p.rgba(BLUE1 if moved and not on(bit) else (ON_BLUE if on(bit) else PART_EDGE),
                   0.8 if not on(bit) else 0.35)
            p.set_line_width(2)
            p.stroke()

        # A B X Y
        cx, cy = ABXY
        for bit, name, dx, dy in ((XB_Y, "Y", 0, -1), (XB_A, "A", 0, 1),
                                  (XB_X, "X", -1, 0), (XB_B, "B", 1, 0)):
            bx, by = cx + dx * 46, cy + dy * 46
            if on(bit):
                p.glow(bx, by, 60)
            p.circle(bx, by, 25)
            p.part(on(bit), by - 25, by + 25)
            p.label(bx, by, name, on(bit))

        # View / Menu (beside the screen) and Steam / Quick access (below)
        for cx, cy, bit, name in ((418, 270, XB_BACK, "View"), (862, 270, XB_START, "Menu")):
            p.rrect(cx - 15, cy - 10, 30, 20, 10)
            p.part(on(bit), cy - 10, cy + 10)
            p.text(cx, cy + 32, name, 14, TEXT if on(bit) else FAINT, False, "center")
        cx, cy = 480, 520
        if on(XB_GUIDE):
            p.glow(cx, cy, 70)
        p.rrect(cx - 34, cy - 13, 68, 26, 13)
        p.part(on(XB_GUIDE), cy - 13, cy + 13)
        p.label(cx, cy, "STEAM", on(XB_GUIDE), 12)
        p.rrect(800 - 34, cy - 13, 68, 26, 13)
        p.rgba(PAD)
        p.fill()
        p.label(800, cy - 4, "...", False, 16)

        # Footer
        p.text(W / 2.0, 652, "Back buttons, trackpads and gyro light up whatever Steam maps them to.",
               18, FAINT, False, "center")
        dx, dy, dw, dh = DONE
        p.rrect(dx, dy, dw, dh, dh / 2.0)
        if done_down:
            p.rgba(BLUE2)
        else:
            p.blue(dy, dy + dh)
        p.fill()
        p.text(dx + dw / 2.0, dy + dh / 2.0 + 11, "Done", 30, TEXT, True, "center")
        p.restore()
        return scale

    def draw_blank(self, cr, width, height, hint):
        """Screen off: all black, with a short hint at first."""
        p = Painter(self.c, cr)
        p.set_source_rgba(0, 0, 0, 1)
        p.paint()
        if hint:
            scale = min(width / float(W), height / float(H))
            p.save()
            p.translate((width - W * scale) / 2.0, (height - H * scale) / 2.0)
            p.scale(scale, scale)
            p.text(W / 2.0, 380, "Screen off", 30, FAINT, True, "center")
            p.text(W / 2.0, 420, "Your controls still go to the PC. Tap anywhere to turn the screen back on.",
                   20, hexrgb("#3A4049"), False, "center")
            p.restore()

    def draw_report(self, cr, width, height, matrix, done_down=False):
        """Report a problem: a QR code that opens the filled-in GitHub issue."""
        p = Painter(self.c, cr)
        p.rgba(BG)
        p.paint()
        scale = min(width / float(W), height / float(H))
        p.save()
        p.translate((width - W * scale) / 2.0, (height - H * scale) / 2.0)
        p.scale(scale, scale)
        # the code, white with a quiet zone, as big as the screen allows
        box = 680
        bx, by = 50, (H - box) / 2.0
        p.rrect(bx, by, box, box, 18)
        p.set_source_rgba(1, 1, 1, 1)
        p.fill()
        n = len(matrix)
        cell = (box - 40) / float(n + 0)
        ox, oy = bx + 20, by + 20
        p.set_source_rgba(0, 0, 0, 1)
        for y, row in enumerate(matrix):
            x = 0
            while x < n:  # one rectangle per run of dark modules
                if row[x]:
                    start = x
                    while x < n and row[x]:
                        x += 1
                    p.rectangle(ox + start * cell, oy + y * cell, (x - start) * cell + 0.3, cell + 0.3)
                else:
                    x += 1
        p.fill()

        tx = 790
        p.text(tx, 150, "Report a problem", 34, TEXT, True)
        steps = ("Scan the code with your phone's camera.",
                 "GitHub opens a new issue with Deckrolla's",
                 "report already filled in.",
                 "Add what went wrong if you like,",
                 "then tap Submit.")
        y = 215
        for i, line in enumerate(steps):
            if i in (0, 1, 3):
                num = {0: "1", 1: "2", 3: "3"}[i]
                p.circle(tx + 14, y - 8, 15)
                p.blue(y - 23, y + 7)
                p.fill()
                p.text(tx + 14, y - 1, num, 17, ON_BLUE, True, "center")
                if i:
                    y += 12
            p.text(tx + 42, y, line, 21, TEXT)
            y += 34
        p.text(tx, 470, "Nothing is sent until you tap Submit.", 18, DIM)
        p.text(tx, 500, "A full report was also saved as", 18, DIM)
        p.text(tx, 528, "Deckrolla-report.txt (on the desktop", 18, DIM)
        p.text(tx, 556, "in Desktop Mode).", 18, DIM)
        dx, dy, dw, dh = REPORT_DONE
        p.rrect(dx, dy, dw, dh, dh / 2.0)
        if done_down:
            p.rgba(BLUE2)
        else:
            p.blue(dy, dy + dh)
        p.fill()
        p.text(dx + dw / 2.0, dy + dh / 2.0 + 11, "Done", 30, TEXT, True, "center")
        p.restore()

    def draw_status(self, cr, width, height, fields):
        """The simple Deckrolla screen, used when the full window can't open."""
        p = Painter(self.c, cr)
        p.rgba(BG)
        p.paint()
        scale = min(width / float(W), height / float(H))
        p.save()
        p.translate((width - W * scale) / 2.0, (height - H * scale) / 2.0)
        p.scale(scale, scale)
        if self.logo:
            lw = self.c.cairo_image_surface_get_width(self.logo)
            lh = self.c.cairo_image_surface_get_height(self.logo)
            s = 150.0 / lh
            p.save()
            p.translate((W - lw * s) / 2.0, 130)
            p.scale(s, s)
            p.set_source_surface(self.logo, 0, 0)
            p.paint()
            p.restore()
        title, body, good = status_text(fields)
        p.text(W / 2.0, 375, title, 44, BLUE1 if good else TEXT, True, "center")
        y = 425
        for line in body:
            p.text(W / 2.0, y, line, 22, DIM, False, "center")
            y += 34
        dx, dy, dw, dh = SCREEN_OFF_BUTTON
        p.rrect(dx, dy, dw, dh, dh / 2.0)
        p.blue(dy, dy + dh)
        p.fill()
        p.text(dx + dw / 2.0, dy + dh / 2.0 + 10, "Screen off", 28, TEXT, True, "center")
        p.text(W / 2.0, 760, "To stop Deckrolla, quit it like a game (Steam button > Exit game).",
               17, FAINT, False, "center")
        p.restore()

    def hit_done(self, x, y, width, height, rect=DONE):
        scale = min(width / float(W), height / float(H))
        lx = (x - (width - W * scale) / 2.0) / scale
        ly = (y - (height - H * scale) / 2.0) / scale
        dx, dy, dw, dh = rect
        return dx - 20 <= lx <= dx + dw + 20 and dy - 20 <= ly <= dy + dh + 20


# ---------------------------------------------------------------- input

def read_status(path):
    fields = {}
    try:
        with open(path) as f:
            for line in f:
                k, _, v = line.rstrip("\n").partition("=")
                fields[k] = v
    except OSError:
        pass
    return fields


def status_text(f):
    """(title, [lines], good) for the simple status screen."""
    state, link = f.get("state", ""), f.get("link", "")
    if state == "error":
        if f.get("error") == "bios":
            return ("USB device mode is off", [
                "Turn it on once in the BIOS: power off, hold Volume Up + Power,",
                "Setup Utility > Advanced > USB Configuration > USB Dual Role Device > DRD."], False)
        return ("Deckrolla couldn't start", [f.get("message", "")[:90],
                "In Desktop Mode, run Deckrolla Report a problem."], False)
    if state == "stopped":
        return ("Deckrolla stopped", ["Quit it and start it again from your library."], False)
    if state in ("", "starting"):
        return ("Starting...", ["Setting up the USB connection."], False)
    if link == "configured":
        if f.get("no_input") == "1":
            return ("Connected, but no controls arrive", [
                "Steam button > Controller settings for Deckrolla > choose the Gamepad layout."], False)
        return ("Connected", ["Your PC sees the Deck as a gamepad. Play away!"], True)
    if link == "suspended":
        return ("PC is asleep", ["Wake it up; Deckrolla reconnects by itself."], False)
    if link in ("attached", "powered", "default", "addressed"):
        return ("Connecting to your PC...", [], False)
    return ("Plug the Deck into your PC", [
        "Use a USB-C cable that carries data (not a charge-only cable).",
        "A USB port on the back of the PC works best."], False)


def report_matrix(path, repo):
    import qr
    with open(path, encoding="utf-8", errors="replace") as f:
        return qr.qr_matrix(issue_url(f.read(), repo), "L")


def read_live(path):
    try:
        with open(path) as f:
            vals = [int(v) for v in f.read().split()]
    except (OSError, ValueError):
        return None
    return tuple(vals) if len(vals) == 7 else None


def demo_state(t):
    """Fake input for screenshots and development."""
    b = [XB_A, XB_B | XB_RB, XB_Y | XB_UP, XB_X | XB_LS, XB_LEFT | XB_START, 0][int(t) % 6]
    lt = int(255 * (0.5 + 0.5 * math.sin(t * 1.3)))
    rt = int(255 * (0.5 + 0.5 * math.sin(t * 0.7 + 2)))
    return (b, lt, rt, int(30000 * math.cos(t)), int(30000 * math.sin(t)),
            int(20000 * math.sin(t * 2)), int(-25000 * math.cos(t * 1.5)), )


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", default=os.environ.get("DECKROLLA_LIVE", "/run/deckrolla/live"))
    ap.add_argument("--parent", type=int, default=0, help="exit when this process ends")
    ap.add_argument("--demo", action="store_true", help="animate fake input")
    ap.add_argument("--blank", action="store_true",
                    help="screen off: a black window that closes when tapped")
    ap.add_argument("--report", metavar="FILE",
                    help="show a QR code that opens a GitHub issue with this report")
    ap.add_argument("--repo", default="foolfer/deck-controlla", help="GitHub repo for --report")
    ap.add_argument("--status", metavar="FILE",
                    help="simple Deckrolla screen showing this status file, with Screen off")
    ap.add_argument("--dark-file", metavar="FILE",
                    help="with --status: file that asks the service to turn the backlight off")
    ap.add_argument("--snapshot", metavar="PNG",
                    help="draw one frame to a PNG file (no window) and exit")
    ap.add_argument("--state", help="with --snapshot: 'b lt rt lx ly rx ry'")
    args = ap.parse_args(argv)

    try:
        cairo = Lib(["cairo", "libcairo.so.2"], CAIRO)
    except (OSError, AttributeError) as e:
        print("tester: %s" % e, file=sys.stderr)
        return 2
    logo = None
    for path in LOGO_CANDIDATES:
        if os.path.isfile(path):
            logo = cairo.cairo_image_surface_create_from_png(os.path.abspath(path).encode())
            if cairo.cairo_surface_status(logo) != 0:
                logo = None
            break
    tester = Tester(cairo, logo)

    if args.snapshot:
        if args.state:
            tester.state = tuple(int(v) for v in args.state.split())
        surf = cairo.cairo_image_surface_create(0, W, H)
        cr = cairo.cairo_create(surf)
        if args.report:
            tester.draw_report(cr, W, H, report_matrix(args.report, args.repo))
        elif args.status:
            tester.draw_status(cr, W, H, read_status(args.status))
        else:
            tester.draw(cr, W, H)
        cairo.cairo_destroy(cr)
        write_png = cairo.dll.cairo_surface_write_to_png
        write_png.argtypes = [P, S]
        return 0 if write_png(surf, args.snapshot.encode()) == 0 else 1

    try:
        x = Lib(["X11", "libX11.so.6"], XLIB)
    except (OSError, AttributeError) as e:
        print("tester: %s" % e, file=sys.stderr)
        return 2
    dpy = x.XOpenDisplay(None)
    if not dpy:
        print("tester: cannot open the display", file=sys.stderr)
        return 2

    scr = x.XDefaultScreen(dpy)
    root = x.XRootWindow(dpy, scr)
    width, height = W, H
    win = x.XCreateSimpleWindow(dpy, root, 0, 0, width, height, 0, 0,
                                0 if args.blank else 0x0A0C10)
    # Game Mode finds out which game a window belongs to from its process
    # (_NET_WM_PID); without it the window isn't shown as the game's.
    pid = (L * 1)(os.getpid())
    x.XChangeProperty(dpy, win, x.XInternAtom(dpy, b"_NET_WM_PID", 0), 6, 32, 0,
                      ctypes.cast(pid, P), 1)  # XA_CARDINAL
    matrix = report_matrix(args.report, args.repo) if args.report else None
    x.XStoreName(dpy, win, b"Deckrolla: Screen off" if args.blank else
                 b"Deckrolla: Report a problem" if args.report else
                 b"Deckrolla" if args.status else b"Deckrolla: Test controls")
    # Fullscreen (gamescope does that anyway; a desktop WM needs asking).
    net_state = x.XInternAtom(dpy, b"_NET_WM_STATE", 0)
    fullscreen = (UL * 1)(x.XInternAtom(dpy, b"_NET_WM_STATE_FULLSCREEN", 0))
    x.XChangeProperty(dpy, win, net_state, 4, 32, 0, ctypes.cast(fullscreen, P), 1)  # XA_ATOM
    wm_delete = (UL * 1)(x.XInternAtom(dpy, b"WM_DELETE_WINDOW", 0))
    x.XSetWMProtocols(dpy, win, wm_delete, 1)
    x.XSelectInput(dpy, win, MASKS)
    x.XMapWindow(dpy, win)
    x.XFlush(dpy)

    visual = x.XDefaultVisual(dpy, scr)
    target = cairo.cairo_xlib_surface_create(dpy, win, visual, width, height)
    fd = x.XConnectionNumber(dpy)
    ev = ctypes.create_string_buffer(192)  # sizeof(XEvent) on 64-bit
    i32 = lambda off: ctypes.c_int.from_buffer(ev, off).value
    u64 = lambda off: ctypes.c_ulong.from_buffer(ev, off).value

    def present(done_down=False):
        # Draw off screen, then copy in one go: no flicker.
        buf = cairo.cairo_image_surface_create(1, width, height)  # RGB24
        cr = cairo.cairo_create(buf)
        if args.report:
            tester.draw_report(cr, width, height, matrix, done_down)
        elif args.status and not dark:
            tester.draw_status(cr, width, height, status)
        elif args.blank or dark:
            tester.draw_blank(cr, width, height, time.monotonic() - started < HINT_SECONDS)
        else:
            tester.draw(cr, width, height, done_down)
        cairo.cairo_destroy(cr)
        cr = cairo.cairo_create(target)
        cairo.cairo_set_source_surface(cr, buf, 0, 0)
        cairo.cairo_paint(cr)
        cairo.cairo_destroy(cr)
        cairo.cairo_surface_flush(target)
        cairo.cairo_surface_destroy(buf)
        x.XFlush(dpy)

    # Steam stops a game with SIGINT/SIGTERM: close quietly (and turn the
    # screen back on) instead of printing a traceback.
    stop = []
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: stop.append(1))
    dirty = True
    last_mtime = None
    started = time.monotonic()
    dark = False
    status = read_status(args.status) if args.status else {}

    def set_dark(on):
        nonlocal dark, started
        dark = on
        started = time.monotonic()  # restarts the "Screen off" hint
        if args.dark_file:
            try:
                if on:
                    open(args.dark_file, "w").close()
                else:
                    os.unlink(args.dark_file)
            except OSError:
                pass

    last_parent_check = 0.0
    running = True
    while running and not stop:
        while x.XPending(dpy):
            x.XNextEvent(dpy, ev)
            t = i32(0)
            if t == Expose:
                dirty = True
            elif t == ConfigureNotify:
                w, h = i32(56), i32(60)
                if (w, h) != (width, height) and w > 0 and h > 0:
                    width, height = w, h
                    cairo.cairo_xlib_surface_set_size(target, width, height)
                    dirty = True
            elif t == ButtonPress and args.status:
                if dark:
                    set_dark(False)
                elif tester.hit_done(i32(64), i32(68), width, height, SCREEN_OFF_BUTTON):
                    set_dark(True)
                dirty = True
            elif t == ButtonPress and args.blank:
                running = False
            elif t == ButtonPress and args.report:
                if tester.hit_done(i32(64), i32(68), width, height, REPORT_DONE):
                    present(done_down=True)
                    time.sleep(0.12)
                    running = False
            elif t == ButtonPress:
                if tester.hit_done(i32(64), i32(68), width, height):
                    present(done_down=True)
                    time.sleep(0.12)
                    running = False
            elif t == KeyPress:
                if x.XLookupKeysym(ev, 0) in (0xFF1B, 0xFF0D, 0x71):  # Esc, Return, q
                    running = False
            elif t == ClientMessage and u64(56) == wm_delete[0]:
                running = False
        if not running:
            break

        if args.report:
            pass
        elif args.status:
            try:
                mtime = os.stat(args.status).st_mtime_ns
            except OSError:
                mtime = None
            if mtime != last_mtime:
                last_mtime = mtime
                status = read_status(args.status)
                dirty = True
            if dark:
                hint_shown = time.monotonic() - started < HINT_SECONDS
                if hint_shown != getattr(tester, "hint_shown", None):
                    tester.hint_shown = hint_shown
                    dirty = True
        elif args.blank:
            hint_shown = time.monotonic() - started < HINT_SECONDS
            if hint_shown != getattr(tester, "hint_shown", None):
                tester.hint_shown = hint_shown
                dirty = True
        elif args.demo:
            tester.state = demo_state(time.monotonic() - started)
            dirty = True
        else:
            try:
                mtime = os.stat(args.live).st_mtime_ns
            except OSError:
                mtime = None
            if mtime != last_mtime:
                last_mtime = mtime
                st = read_live(args.live) if mtime else None
                if st != tester.state and st is not None:
                    tester.state = st
                    dirty = True

        now = time.monotonic()
        if args.parent and now - last_parent_check > 1.0:
            last_parent_check = now
            if not alive(args.parent):
                break

        if dirty:
            present()
            dirty = False
        select.select([fd], [], [], 1 / 60.0)

    if dark:
        set_dark(False)
    cairo.cairo_surface_destroy(target)
    x.XCloseDisplay(dpy)
    return 0


if __name__ == "__main__":
    sys.exit(main())
