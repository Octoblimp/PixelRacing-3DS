#!/usr/bin/env python3
"""Build the 3DS RomFS from the extracted iOS resources.

Usage:  python -I tools/build_romfs.py [--raw build/ios_raw] [--out "3DS Files/romfs"] [--tex3ds PATH]

Run tools/extract_ios.py first. Output layout (flat, like the iOS bundle; the port's fs layer
drops the Wii-style directories the game code asks for, as the iOS build did):
  *.t3x          textures (tex3ds; rgb8 if fully opaque, else rgba8), padded to power-of-two;
                 buttons.png shows A/B for the Wii Remote's 2/1 (tools/relabel_buttons.py);
                 the help pages page_*.png come from build/help (tools/make_help_pages.py: the
                 3DS's controls and buttons) when it has them
  textures.txt   name  width height pot_width pot_height format   (one line per texture)
  *.bin          models ("SMD Reference bin File", see docs/formats/models.md), with hidden
                 coplanar overlaps cut out by tools/smd_dedupe.py (a car's access part and
                 windows also against its body, which is drawn first with the same transform)
  opt_*.bin/.t3x the port's own Options props (Controls / 3D pages), from tools/make_menu_props.py
  *.smd          only road_00.smd (its material is an .ifl texture list; kept for reference)
  *.map *.pbm *_objs.txt   tracks (docs/formats/tracks.md)
  *.wav          PCM16 mono, played by ndsp as-is
  lang_*.txt sys_msg_*.txt  text
  ios_image.bin  the game's static data: iOS addresses [0x3b000, 0x8c000) of the armv7 slice
                 (__cstring/__const/__DATA file contents, zero-filled __common/__bss), loaded by
                 3DS Files/source/game/game_main.c as the global-variable image (see include/ios.h)
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pngio  # noqa: E402
import relabel_buttons  # noqa: E402
import smd_dedupe  # noqa: E402
import make_menu_props  # noqa: E402

IMG_LO, IMG_HI = 0x3B000, 0x8C000    # iOS addresses ios_image.bin covers


def write_image(binpath, out):
    """Cut the iOS data image out of the (thin, decrypted) armv7 Mach-O."""
    import struct
    d = open(binpath, "rb").read()
    img = bytearray(IMG_HI - IMG_LO)
    # Mach-O: 28-byte header, then load commands; an LC_SEGMENT's 68-byte section entries
    # follow its 56-byte command.
    ncmds = struct.unpack_from("<I", d, 16)[0]
    off = 28
    for _ in range(ncmds):
        cmd, sz = struct.unpack_from("<II", d, off)
        if cmd == 1:  # LC_SEGMENT
            nsects = struct.unpack_from("<I", d, off + 48)[0]
            for j in range(nsects):
                sec = off + 56 + j * 68
                addr, size, foff = struct.unpack_from("<III", d, sec + 32)
                flags = struct.unpack_from("<I", d, sec + 56)[0]
                zerofill = (flags & 0xFF) in (1, 0x12)  # S_ZEROFILL, S_THREAD_LOCAL_ZEROFILL
                lo, hi = max(addr, IMG_LO), min(addr + size, IMG_HI)
                if lo < hi and not zerofill and foff:
                    img[lo - IMG_LO:hi - IMG_LO] = d[foff + lo - addr:foff + hi - addr]
        off += sz
    strip_build_paths(img)
    open(os.path.join(out, "ios_image.bin"), "wb").write(img)


def strip_build_paths(img):
    """The original developer's source paths (assert file names, "/Users/<name>/.../x.m") are
    cut down to the file name in place: same address, NUL-padded, so the game still reads
    "x.m" and no personal working directory ends up in a build."""
    import re
    n = 0
    for m in list(re.finditer(rb"/(?:Users|home)/[^\0]*?/([^/\0]+)\0", bytes(img))):
        name = m.group(1)
        img[m.start():m.end()] = name + b"\0" * (m.end() - m.start() - len(name))
        n += 1
    if n:
        print("ios_image.bin: %d build paths cut down to file names" % n)


# Store-only images the game never loads.
SKIP = {"iTunesArtwork.png"}


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=os.path.join(root, "build", "ios_raw"))
    ap.add_argument("--out", default=os.path.join(root, "3DS Files", "romfs"))
    ap.add_argument("--bin", default=os.path.join(root, "build", "bin", "3d_pixel_racing.armv7"))
    ap.add_argument("--extra", nargs="*",
                    default=[os.path.join(root, "build", "banner", "bottom_logo.png")],
                    help="more PNGs to convert (bottom_logo.png: tools/banner/make_banner.py)")
    ap.add_argument("--image-only", action="store_true", help="only (re)write ios_image.bin")
    dkp = os.environ.get("DEVKITPRO", "C:/devkitPro")
    if os.name == "nt" and (dkp.startswith("/opt/") or not os.path.isdir(dkp)):
        dkp = "C:/devkitPro"  # the msys2 path devkitPro's installer sets (Git Bash: .../Git/opt/..)
    ap.add_argument("--tex3ds", default=os.path.join(dkp, "tools", "bin",
                                                     "tex3ds.exe" if os.name == "nt" else "tex3ds"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    write_image(a.bin, a.out)
    if a.image_only:
        print("wrote", os.path.join(a.out, "ios_image.bin"))
        return

    manifest = []
    counts = {}
    props = os.path.join(root, "build", "menu_props")
    # make_menu_props parses sys.argv itself; ours has been read by now
    sys.argv = [sys.argv[0], "--out", props]
    make_menu_props.main()
    a.extra += [os.path.join(props, n) for n in sorted(os.listdir(props))]
    help_dir = os.path.join(root, "build", "help")
    if os.path.isdir(help_dir):
        a.extra += [os.path.join(help_dir, n) for n in sorted(os.listdir(help_dir))
                    if n.startswith("page_") and n.endswith(".png")]
    else:
        print("note: %s missing (run tools/make_help_pages.py): iPhone help pages" % help_dir)
    with tempfile.TemporaryDirectory() as tmp:
        # an extra file replaces the bundle's file of the same name (help pages)
        extra = {os.path.basename(p): p for p in a.extra if os.path.exists(p)}
        for p in a.extra:
            if not os.path.exists(p):
                print("note: %s missing (run tools/banner/make_banner.py)" % p)
        for name in sorted(set(os.listdir(a.raw)) | set(extra)):
            src = extra.get(name) or os.path.join(a.raw, name)
            base, ext = os.path.splitext(name)
            if name in SKIP:
                continue
            if ext == ".png":
                w, h, rgba, _ = pngio.read_png(open(src, "rb").read())
                if name == "buttons.png":  # Wii Remote "1"/"2" -> the 3DS's B/A
                    rgba = relabel_buttons.relabel(w, h, rgba)
                opaque = all(v == 255 for v in rgba[3::4])
                pw, ph, padded = pngio.pad_pot(w, h, rgba)
                fmt = "rgb8" if opaque else "rgba8"
                tmp_png = os.path.join(tmp, name)
                pngio.write_png(tmp_png, pw, ph, padded)
                r = subprocess.run([a.tex3ds, "-f", fmt, "-z", "none", "-o",
                                    os.path.join(a.out, base + ".t3x"), tmp_png],
                                   capture_output=True, text=True)
                if r.returncode:
                    raise SystemExit(f"tex3ds failed on {name}: {r.stderr or r.stdout}")
                manifest.append(f"{base} {w} {h} {pw} {ph} {fmt}")
                counts["t3x"] = counts.get("t3x", 0) + 1
            elif ext == ".smd" and base != "road_00":
                continue  # the .bin carries the same mesh
            elif ext == ".bin" and open(src, "rb").read(3) == b"SMD":
                data = open(src, "rb").read()
                # a car's parts drawn before this one, which hide its coplanar triangles too
                earlier = []
                for part, before in (("_access", ("_body",)), ("_window", ("_body", "_access"))):
                    if base.startswith("car_") and base.endswith(part):
                        stem = base[: -len(part)]
                        earlier = [open(os.path.join(a.raw, stem + b + ".bin"), "rb").read()
                                   for b in before]
                new, n0, n1 = smd_dedupe.dedupe(data, earlier)
                if new != data:
                    counts["bin (overlaps cut)"] = counts.get("bin (overlaps cut)", 0) + 1
                open(os.path.join(a.out, name), "wb").write(new)
                counts[ext] = counts.get(ext, 0) + 1
            else:
                shutil.copyfile(src, os.path.join(a.out, name))
                counts[ext] = counts.get(ext, 0) + 1
    # the original sizes: the GL layer scales texture coordinates of padded images by them
    with open(os.path.join(a.out, "textures.txt"), "w", newline="\n") as f:
        f.write("\n".join(manifest) + "\n")
    total = sum(os.path.getsize(os.path.join(a.out, n)) for n in os.listdir(a.out))
    print(", ".join(f"{v} {k}" for k, v in sorted(counts.items())), f"-> {a.out} ({total / 1048576:.1f} MB)")


if __name__ == "__main__":
    main()
