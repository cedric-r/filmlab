"""The calibration: what a photographer runs once, for their own camera.

filmlab cannot know how noisy a camera it has never seen is, and inventing a number for one
would be the one kind of guess this project does not make. So the photographer measures it:

    filmlab --calibrate ~/Pictures/calibration

**What to shoot.** One frame at each ISO you use -- a plain, evenly lit surface filling the
frame: a wall, a sheet of paper, the sky on a flat day. The exposure should be the camera's own
idea of normal for that surface (the meter on it), because the measurement is stored as a
fraction of the picture's level and a very dark frame would report read noise as if it were
shot noise. Nothing has to be perfectly flat: the measurement takes the *quiet* windows of the
frame -- the ones edges are not in -- rather than the whole picture.

**What it writes.** `~/.config/filmlab/bodies/<model>[-<serial>].json` (see `bodies.py`), one
file per body, carrying the luma and chroma fine bands per ISO as fractions of the picture's
level. From then on a develop of that body's frames is denoised by its own numbers: the chroma
noise is taken out in proportion to how much noisier the frame's ISO is than that camera's base
ISO, and at base ISO nothing happens at all.

**Two ISOs are the minimum, and more is better.** The rule is relative to the body's own base
ISO, so a profile with one ISO would denoise nothing anywhere. Six or eight ISOs across the
range you actually use is plenty: between two measured ISOs the curve is interpolated in
log2(ISO), and beyond the ends the nearest value is held rather than extrapolated.

    filmlab --calibrate FOLDER     # measure and write the profile
    filmlab --bodies               # what is already measured, and what it implies
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

from .bodies import Profile, directory, raws_in
from .engine import exif, noise
from .engine.develop import Develop, Size
from .engine.frame import Frame
from .engine.look import load_stocks

#: which windows count. A real photograph has edges in it, and the noise is the *floor* of the
#: window-to-window distribution, so the quiet fifth of the windows is read and the rest left
#: out. On a flat card any percentile gives the same answer to a hundredth of a level.
PERCENTILE = 20.0

#: the size the linear picture is measured at. Large (half the sensor each way) is four times
#: cheaper than Full and has the same noise *relative* to the picture's own level, which is what
#: gets stored; the denoise then works at whatever size the print is drawn at.
MEASURE_SIZE = Size.LARGE


def frames_in(folder: Path) -> list[Path]:
    """The raw frames of a folder, or one file as itself: `bodies.raws_in`, under the name this
    module has always used for it."""
    return raws_in(folder)


def _tag_text(value) -> str:
    from .bodies import _text
    return _text(value)


def _tag_number(value):
    """An EXIF number however the reader handed it over, or None."""
    if value is None:
        return None
    v = value[1] if isinstance(value, tuple) and len(value) == 2 else value
    if isinstance(v, (tuple, list)):
        v = v[0] if v else None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def shots(where) -> list[Path]:
    """Every frame named by what was given: one folder, one frame, or a list of either."""
    given = where if isinstance(where, (list, tuple, set)) else [where]
    return [path for item in given for path in frames_in(Path(item))]


def survey(where) -> dict:
    """What these shots are, from their own tags and measuring nothing: the cameras, the ISOs,
    and how many of the frames could be read at all.

    Cheap enough to run the moment the photographer has chosen them, so a folder of the wrong
    thing says so before a minute of arithmetic rather than after it."""
    paths = shots(where)
    cameras: list[str] = []
    isos: list[float] = []
    read = 0
    for path in paths:
        try:
            tags = exif.read(path)
        except Exception:                     # a file that is not a raw file at all
            continue
        model = _tag_text(tags.get(0x0110))
        if not model:
            continue
        read += 1
        if model not in cameras:
            cameras.append(model)
        iso = _tag_number(tags.get(0x8827))
        if iso and iso not in isos:
            isos.append(iso)
    return {"frames": len(paths), "read": read, "cameras": cameras, "isos": sorted(isos)}


def command(where) -> list[str]:
    """How to run this calibration in a process of its own: what the app spawns so the window
    stays alive while ten frames are read, and what a frozen build has to say to itself -- the
    exe routes its own flags, since `-m` means nothing to a bundle."""
    given = where if isinstance(where, (list, tuple, set)) else [where]
    named = [str(item) for item in given]
    if getattr(sys, "frozen", False):
        return [sys.executable, "--calibrate", *named]
    return [sys.executable, "-m", "filmlab.calibrate", *named]


def measure(path: Path) -> dict | None:
    """One frame's noise, in the linear picture's own units and as a fraction of its level.

    The picture is read through the engine's own exposure path -- the same arithmetic a print
    goes through up to the point the denoise acts -- so what is measured here is exactly what
    the stage will be sizing itself against.
    """
    tags = exif.read(path)
    model = tags.get(0x0110, (None, None))[1]
    if isinstance(model, bytes):
        model = model.split(b"\x00")[0].decode("utf-8", "replace")
    iso = tags.get(0x8827, (None, None))[1]
    if isinstance(iso, (tuple, list)):
        iso = iso[0] if len(iso) else None
    serial = tags.get(0xA431, (None, None))[1]
    if isinstance(serial, bytes):
        serial = serial.split(b"\x00")[0].decode("utf-8", "replace")
    if not model or not iso:
        return None

    look = load_stocks()[0]                 # any film: the measurement is stored relative to
    dev = Develop(Frame(path), look)        # the picture's own level, so the film cancels
    lin = dev.linear(MEASURE_SIZE)
    if lin is None:
        return None
    luma, rg, bg = noise.bands(lin, percentile=PERCENTILE)
    level = float(lin.astype(np.float32).mean())
    if level <= 0:
        return None
    return {"model": model, "serial": serial, "iso": float(iso), "luma": luma, "rg": rg, "bg": bg,
            "rel": rg / level, "level": level, "file": path.name}


def calibrate(where, verbose: bool = True) -> Profile | None:
    """Measure the shots and write the profile: a folder, a frame, or a list of either.

    Returns the profile, or None -- nothing to measure, or fewer than two ISOs, which is a
    profile that would denoise nothing (the rule is relative to the camera's own base ISO)."""
    paths = shots(where)
    if not paths:
        named = where if isinstance(where, (list, tuple, set)) else [where]
        print(f"  no raw frames in {', '.join(str(n) for n in named)}", file=sys.stderr)
        return None

    found: dict[float, list[dict]] = {}
    model = serial = ""
    for path in paths:
        got = measure(path)
        if got is None:
            if verbose:
                print(f"  {path.name:20} no camera or ISO in its EXIF: skipped")
            continue
        model = model or got["model"]
        serial = serial or got.get("serial") or ""
        if got["model"] != model:
            print(f"  {path.name:20} is a {got['model']}, not a {model}: skipped",
                  file=sys.stderr)
            continue
        found.setdefault(got["iso"], []).append(got)
        if verbose:
            print(f"  {path.name:20} ISO {got['iso']:>7.0f}  luma {got['luma']:7.2f}  "
                  f"chroma {got['rg']:7.2f}  (level {got['level']:6.0f})")

    if len(found) < 2:
        print(f"\n  {model}: only {len(found)} ISO measured. The rule is relative to the "
              f"camera's own base ISO,\n  so two at least are needed -- one at the lowest ISO "
              f"you use and one or more above it.", file=sys.stderr)
        return None

    measured = {}
    for iso in sorted(found):
        rows = found[iso]
        median = lambda key: float(np.median([r[key] for r in rows]))          # noqa: E731
        measured[str(int(iso))] = {"luma": median("luma"), "rg": median("rg"),
                                   "bg": median("bg"), "rel": median("rel"),
                                   "frames": len(rows)}
    profile = Profile(model=model, serial=serial, measured=measured)
    target = profile.save()
    if verbose:
        base = profile.base_chroma()
        print(f"\n  {profile.describe()}")
        print(f"\n  base ISO {profile.base_iso:.0f}, chroma {base:.2f} of the picture's level")
        print(f"  written to {target}")
    return profile


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="filmlab",
                                 description="Measure this camera's own noise, so that the "
                                             "camera's chroma noise stops reaching the print.")
    ap.add_argument("--calibrate", nargs="+", metavar="SHOTS", dest="shots", type=Path,
                    help="the shots to measure: the folder holding them, or the frames "
                         "themselves. A plain surface, one frame per ISO, two ISOs or more, all "
                         "from one camera")
    ap.add_argument("shots_at", nargs="*", type=Path,
                    help="the same, for `python -m filmlab.calibrate SHOTS`")
    ap.add_argument("--quiet", action="store_true", help="write the profile and say nothing")
    ap.add_argument("--bodies", action="store_true",
                    help="list the profiles already measured, and stop")
    args = ap.parse_args(argv)
    where = list(args.shots or []) + list(args.shots_at)

    if args.bodies:
        from .bodies import all_profiles
        profiles = all_profiles()
        print()
        if not profiles:
            print(f"  no camera has been calibrated yet ({directory()} is empty)")
            print("  shoot a plain surface, one frame per ISO, and run:")
            print("      filmlab --calibrate <folder>")
        for p in profiles:
            print(p.describe())
            print()
        return 0

    if not where:
        ap.print_help()
        return 2
    missing = [str(p) for p in where if not p.exists()]
    if missing:
        print(f"  {', '.join(missing)} does not exist", file=sys.stderr)
        return 2
    return 0 if calibrate(where, verbose=not args.quiet) else 1


if __name__ == "__main__":
    # `python -m filmlab.calibrate SHOTS` -- which is what the noise library screen spawns
    # whenever the program is not a frozen build. Without this the module is imported, its
    # arguments are read by nobody, and the screen's Measure button does nothing at all while
    # looking as though it did.
    sys.exit(main())
