#!/usr/bin/env python3
"""Render Deckrolla's artwork from assets/logo.svg.

Needs rsvg-convert (librsvg) and the "Inter Display" font. The PNGs it
writes are committed, so this only has to run when the artwork changes:

    python3 assets/make_art.py

Outputs (in assets/):
    icon.svg, icon-256.png, icon-512.png   app icon (logo on a dark tile)
    logo-wide.png                          logo alone, transparent (UI)
    steam-cover.png    600x900             Steam library cover
    steam-wide.png     920x430             Steam library banner
    steam-hero.png     1920x620            Steam library hero background
    steam-logo.png     1280x400            Steam logo drawn over the hero
"""

import os
import re
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BG = "#0A0C10"
BLUE1, BLUE2 = "#27CDF6", "#1778F6"
FONT = "Inter Display"

logo_src = open(os.path.join(HERE, "logo.svg")).read()
VIEWBOX = re.search(r'viewBox="([^"]+)"', logo_src).group(1)
VB = [float(v) for v in VIEWBOX.split()]
LOGO_RATIO = VB[3] / VB[2]  # height / width
LOGO_INNER = re.search(r"<svg[^>]*>(.*)</svg>", logo_src, re.S).group(1)


def logo(x, y, w, opacity=1.0):
    """The logo as a nested <svg> at (x, y), w wide."""
    return ('<svg x="%g" y="%g" width="%g" height="%g" viewBox="%s" opacity="%g">%s</svg>'
            % (x, y, w, w * LOGO_RATIO, VIEWBOX, opacity, LOGO_INNER))


def glow(cx, cy, r, alpha=0.35):
    return ('<defs><radialGradient id="glow"><stop offset="0" stop-color="%s" stop-opacity="%g"/>'
            '<stop offset="1" stop-color="%s" stop-opacity="0"/></radialGradient></defs>'
            '<circle cx="%g" cy="%g" r="%g" fill="url(#glow)"/>' % (BLUE2, alpha, BLUE2, cx, cy, r))


def text(x, y, size, s, fill="#F6F6F6", weight=800, anchor="middle", spacing=0):
    return ('<text x="%g" y="%g" font-family="%s" font-weight="%d" font-size="%g" '
            'letter-spacing="%g" fill="%s" text-anchor="%s">%s</text>'
            % (x, y, FONT, weight, size, spacing, fill, anchor, s))


def svg(w, h, body, background=True):
    bg = '<rect width="%d" height="%d" fill="%s"/>' % (w, h, BG) if background else ""
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
            '%s%s</svg>' % (w, h, w, h, bg, body))


def render(name, content, w, h=None):
    with tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False) as f:
        f.write(content)
        tmp = f.name
    try:
        cmd = ["rsvg-convert", "-w", str(w)] + (["-h", str(h)] if h else [])
        subprocess.run(cmd + ["-o", os.path.join(HERE, name), tmp], check=True)
    finally:
        os.unlink(tmp)
    print("wrote", name)


def icon_svg():
    s = 512
    w = s * 0.80
    body = ('<rect width="%d" height="%d" rx="%g" fill="%s"/>' % (s, s, s * 0.22, BG)
            + logo((s - w) / 2, (s - w * LOGO_RATIO) / 2, w))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">%s</svg>'
            % (s, s, s, s, body))


def main():
    icon = icon_svg()
    with open(os.path.join(HERE, "icon.svg"), "w") as f:
        f.write(icon)
    print("wrote icon.svg")
    render("icon-256.png", icon, 256)
    render("icon-512.png", icon, 512)

    w = 1200
    render("logo-wide.png", svg(w, int(w * LOGO_RATIO), logo(0, 0, w), background=False), 600)

    # Cover 600x900: logo, name, tagline
    lw = 440
    render("steam-cover.png", svg(600, 900,
        glow(300, 360, 380) + logo((600 - lw) / 2, 250, lw)
        + text(300, 640, 104, "Deckrolla", spacing=-2)
        + text(300, 700, 30, "Your Deck as a PC gamepad", fill="#8A8F98", weight=500)), 600)

    # Banner 920x430: logo left, name right
    lw = 300
    render("steam-wide.png", svg(920, 430,
        glow(210, 215, 300) + logo(60, (430 - lw * LOGO_RATIO) / 2, lw)
        + text(395, 240, 96, "Deckrolla", anchor="start", spacing=-2)
        + text(400, 292, 27, "Your Deck as a PC gamepad", fill="#8A8F98", weight=500,
               anchor="start")), 920)

    # Hero 1920x620: background only (Steam draws steam-logo.png on top)
    render("steam-hero.png", svg(1920, 620,
        glow(1500, 300, 900, 0.30) + logo(1050, 40, 1000, opacity=0.10)), 1920)

    # Logo over the hero: transparent, logo + name
    lw = 420
    render("steam-logo.png", svg(1280, 400,
        logo(20, (400 - lw * LOGO_RATIO) / 2, lw)
        + text(500, 245, 150, "Deckrolla", anchor="start", spacing=-3), background=False), 1280)


if __name__ == "__main__":
    main()
