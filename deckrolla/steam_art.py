#!/usr/bin/env python3
"""Give Deckrolla's Steam shortcut its library artwork.

    steam_art.py install LAUNCHER ASSETS_DIR   copy the art for the shortcut
    steam_art.py remove LAUNCHER               delete it again

Finds the non-Steam shortcut whose target is LAUNCHER in every Steam user's
shortcuts.vdf and writes <appid>p.png (cover), <appid>.png (banner),
<appid>_hero.png and <appid>_logo.png into that user's config/grid folder,
where Steam looks for custom artwork. Existing custom art is kept.
"""

import glob
import os
import shutil
import struct
import sys
import zlib

ART = {  # file in assets/ -> name in config/grid ("%d" = appid)
    "steam-cover.png": "%dp.png",
    "steam-wide.png": "%d.png",
    "steam-hero.png": "%d_hero.png",
    "steam-logo.png": "%d_logo.png",
    "icon-256.png": "%d_icon.png",
}

STEAM_DIRS = ["~/.local/share/Steam", "~/.steam/steam"]


def parse_vdf(data, pos=0):
    """Parses binary VDF (as in shortcuts.vdf). Returns (dict, next_pos)."""
    out = {}
    while pos < len(data):
        kind = data[pos]
        pos += 1
        if kind == 0x08:
            return out, pos
        end = data.index(b"\0", pos)
        key = data[pos:end].decode("utf-8", "replace").lower()
        pos = end + 1
        if kind == 0x00:
            out[key], pos = parse_vdf(data, pos)
        elif kind == 0x01:
            end = data.index(b"\0", pos)
            out[key] = data[pos:end].decode("utf-8", "replace")
            pos = end + 1
        elif kind == 0x02:
            out[key] = struct.unpack_from("<i", data, pos)[0]
            pos += 4
        elif kind == 0x07:
            out[key] = struct.unpack_from("<Q", data, pos)[0]
            pos += 8
        else:
            raise ValueError("unknown VDF type %d" % kind)
    return out, pos


def shortcut_appids(vdf_path, launcher):
    """Unsigned appids of the shortcuts in vdf_path that start launcher."""
    with open(vdf_path, "rb") as f:
        data, _ = parse_vdf(f.read())
    ids = []
    for entry in data.get("shortcuts", {}).values():
        if not isinstance(entry, dict):
            continue
        exe = entry.get("exe", "")
        if exe.strip('"') != launcher:
            continue
        appid = entry.get("appid")
        if isinstance(appid, int) and appid:
            ids.append(appid & 0xFFFFFFFF)
        else:  # older Steam: derived from the target and the name
            name = entry.get("appname", "")
            ids.append(zlib.crc32((exe + name).encode("utf-8")) | 0x80000000)
    return ids


def targets(launcher):
    """(grid_dir, appid) for every Steam user with the shortcut."""
    seen = set()
    for base in STEAM_DIRS:
        for vdf in glob.glob(os.path.join(os.path.expanduser(base),
                                          "userdata", "*", "config", "shortcuts.vdf")):
            real = os.path.realpath(vdf)
            if real in seen:
                continue
            seen.add(real)
            try:
                ids = shortcut_appids(real, launcher)
            except (OSError, ValueError, KeyError, struct.error):
                continue
            for appid in ids:
                yield os.path.join(os.path.dirname(real), "grid"), appid


def install(launcher, assets):
    done = 0
    for grid, appid in targets(launcher):
        os.makedirs(grid, exist_ok=True)
        for src, pattern in ART.items():
            dst = os.path.join(grid, pattern % appid)
            path = os.path.join(assets, src)
            if os.path.isfile(path) and not os.path.exists(dst):
                shutil.copyfile(path, dst)
        done += 1
    return done


def remove(launcher):
    for grid, appid in targets(launcher):
        for pattern in ART.values():
            try:
                os.unlink(os.path.join(grid, pattern % appid))
            except OSError:
                pass


def main(argv):
    if len(argv) >= 3 and argv[0] == "install":
        return 0 if install(argv[1], argv[2]) else 1
    if len(argv) >= 2 and argv[0] == "remove":
        remove(argv[1])
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
