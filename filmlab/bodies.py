"""The photographer's own camera, measured -- the one per-body input in the whole engine.

filmlab ships no profile and invents no numbers for a body it has never seen. A camera's noise
is a property of *that* camera: a 5D and a 6D at the same ISO do not start from the same place,
and the finer the film, the more of the difference reaches the print (measured on the 6D with
three stocks: the print's fine band grows x1.51 across ISO 100 to 25600 with T-MAX P3200, x4.59
with APX 25 and x8.52 with Kodachrome 25). So the profile is the photographer's to make, once,
with `filmlab --calibrate`, and it is the only thing that turns the chroma denoise on:

* no profile for this body  -- no denoise at all, exactly the arithmetic filmlab had before the
  stage existed, byte for byte;
* a profile, and the stage is sized by what *their* camera measured, at the ISO the frame was
  actually shot at.

**What is stored, and why it is stored relative.** The calibration measures, per ISO, the quiet
part of a frame's fine-band noise, for the luma and for the two colour differences, in the
linear picture's own units (4096 = 1.0) -- and stores each as a fraction of the picture's own
level. That fraction is what carries across films: the exposure multiplier that a film's own
offset and the scanner's key apply scales the noise and the signal together, so a ratio of two
measured sigmas is the same whatever film the calibration frames were read with. The absolute
numbers are stored too, for the record and for a later version that might equalise bodies
against each other, but nothing in the engine reads them.

**What it drives.** The strength of the denoise is how much noisier this ISO is than the body's
own base ISO -- `1 - 1/ratio`, so base ISO is left exactly alone and a body whose noise barely
rises at all is barely touched. The reach and the gate are not per-body: they are properties of
the print pipeline, fitted once on the 6D and written next to the stage in `noise.py`.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

VERSION = 1


def directory() -> Path:
    """Where profiles live. `FILMLAB_BODIES` overrides it, which is what the checks use."""
    override = os.environ.get("FILMLAB_BODIES")
    if override:
        return Path(override)
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        return base / "filmlab" / "bodies"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/filmlab/bodies"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "filmlab" / "bodies"


def _slug(model: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "-" for c in model.strip()).strip("-")


@dataclass
class Profile:
    """One body's own noise, ISO by ISO."""

    model: str
    serial: str = ""
    created: str = ""
    tool: str = "filmlab --calibrate"
    #: ISO -> {"luma": absolute sigma, "rg": ..., "bg": ..., "rel": the chroma fraction}
    measured: dict = field(default_factory=dict)

    # -- what a develop asks for -----------------------------------------
    def at(self, iso: float) -> dict | None:
        """This ISO's entry, interpolated in log2(ISO) between the measured ones.

        Outside the range the nearest end is held rather than extrapolated: a body measured at
        100 to 12800 gives a 25600 frame the 12800 numbers, which under-denoises rather than
        inventing a curve the photographer never measured."""
        points = sorted((float(k), v) for k, v in self.measured.items())
        if not points:
            return None
        if iso <= points[0][0]:
            return points[0][1]
        if iso >= points[-1][0]:
            return points[-1][1]
        for (lo, a), (hi, b) in zip(points, points[1:]):
            if lo <= iso <= hi:
                t = (np_log2(iso) - np_log2(lo)) / (np_log2(hi) - np_log2(lo))
                return {k: a[k] + (b[k] - a[k]) * t for k in a if k != "frames"}
        return points[-1][1]

    @property
    def base_iso(self) -> float | None:
        return min((float(k) for k in self.measured), default=None)

    def base_chroma(self) -> float | None:
        """The chroma fraction at the lowest ISO measured: what the strength rule is relative
        to, so a body whose noise barely rises with ISO is barely denoised."""
        if not self.measured:
            return None
        lowest = min(self.measured, key=float)
        return self.measured[lowest].get("rel")

    def plan(self, iso: float | None) -> tuple[float, int, int] | None:
        """(strength, factor, times) for a frame shot at this ISO, or None for no denoise.

        Strength is how much noisier this ISO is than the body's own base ISO:
        `1 - 1/ratio`. At the base ISO that is exactly zero, which is why a profile leaves a
        base-ISO print byte-identical to the arithmetic without any stage at all."""
        if iso is None or not self.measured:
            return None
        base = self.base_chroma()
        entry = self.at(iso)
        if not base or not entry or not entry.get("rel"):
            return None
        ratio = max(1.0, entry["rel"] / base)
        strength = min(1.0, max(0.0, 1.0 - 1.0 / ratio))
        if strength <= 0.0:
            return None
        # the reach is not per-body: it is a property of the print pipeline, measured on the 6D
        # and written down next to the stage. `FILMLAB_REACH=long` swaps the free full-resolution
        # reach for the coarse-grid one that flattens a flat field's coarse bands as well, at the
        # measured cost of the distance from Darkrooms' own prints.
        from .engine import noise
        reach = noise.LONG_REACH if os.environ.get("FILMLAB_REACH", "").lower() == "long" \
            else noise.REACH
        return strength, reach[0], reach[1]

    # -- files ------------------------------------------------------------
    def as_json(self) -> dict:
        return {"version": VERSION, "model": self.model, "serial": self.serial,
                "created": self.created or date.today().isoformat(), "tool": self.tool,
                "measured": self.measured}

    def path(self) -> Path:
        name = _slug(self.model) + (f"-{_slug(self.serial)}" if self.serial else "")
        return directory() / f"{name}.json"

    def save(self) -> Path:
        self.created = self.created or date.today().isoformat()
        target = self.path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.as_json(), indent=1) + "\n")
        return target

    def describe(self) -> str:
        base = self.base_chroma()
        lines = [f"{self.model}" + (f" (serial {self.serial})" if self.serial else ""),
                 f"  measured {self.created} by {self.tool}"]
        for iso in sorted(self.measured, key=float):
            e = self.measured[iso]
            ratio = (e["rel"] / base) if base else 0.0
            strength = min(1.0, max(0.0, 1.0 - 1.0 / max(1.0, ratio)))
            lines.append(f"  ISO {float(iso):>6.0f}: luma {e['luma']:7.2f}  chroma {e['rg']:7.2f}"
                         f"  ({ratio:5.2f}x the base)  ->  strength {strength:4.2f}"
                         f"   [{e.get('frames', '?')} frame(s)]")
        return "\n".join(lines)


def np_log2(x: float) -> float:
    import math
    return math.log2(max(1e-9, float(x)))


def _text(value) -> str:
    """An EXIF ASCII value as text, whichever way the reader handed it over."""
    if value is None:
        return ""
    v = value[1] if isinstance(value, tuple) and len(value) == 2 else value
    if isinstance(v, bytes):
        v = v.split(b"\x00")[0].decode("utf-8", "replace")
    return str(v).strip()


def for_frame(path) -> Profile | None:
    """The profile for the camera that shot this frame, or None if it has not been measured.

    Read from the frame's own tags rather than asked for: the photographer should not have to
    say which camera is calibrated, and a card with two bodies' frames on it gets each body's
    own numbers. The serial is used when it is there, so two bodies of one model can be
    measured separately without becoming separate models."""
    model, serial = camera_of(path)
    if not model:
        return None
    return load(model, serial)


def load(model: str, serial: str = "") -> Profile | None:
    """This body's profile, or None. A serial is used when it is known and a file for the model
    alone is not found, so one photographer's two bodies of the same model do not have to share
    a measurement unless they want to."""
    stem = _slug(model)
    candidates = [directory() / f"{stem}-{_slug(serial)}.json"] if serial else []
    candidates.append(directory() / f"{stem}.json")
    for path in candidates:
        if path.is_file():
            data = json.loads(path.read_text())
            return Profile(model=data.get("model", model), serial=data.get("serial", ""),
                           created=data.get("created", ""), tool=data.get("tool", ""),
                           measured={str(k): v for k, v in data.get("measured", {}).items()})
    return None


def all_profiles() -> list[Profile]:
    out = []
    for path in sorted(directory().glob("*.json")):
        data = json.loads(path.read_text())
        out.append(Profile(model=data.get("model", path.stem), serial=data.get("serial", ""),
                           created=data.get("created", ""), tool=data.get("tool", ""),
                           measured={str(k): v for k, v in data.get("measured", {}).items()}))
    return out


# -- the library, and what is not in it ---------------------------------------
#
# The app asks two questions of this module, and neither is about a single frame: *what is in
# the library* (the calibration screen lists it), and *is the camera that shot these rolls in
# it* (the warning on the develop panel). Both are answered from the frames' own tags, because
# a camera is what the tags say it is and there is nothing to ask the photographer.

RAW_SUFFIXES = (".CR2", ".cr2", ".CR3", ".cr3", ".NEF", ".nef", ".ARW", ".arw",
                ".DNG", ".dng", ".RAF", ".raf", ".ORF", ".orf", ".RW2", ".rw2")


def camera_of(path) -> tuple[str, str]:
    """(model, serial) as the frame's own tags give them -- or ("", "") if it has neither."""
    from .engine import exif
    tags = exif.read(path)
    return _text(tags.get(0x0110)), _text(tags.get(0xA431))


def raws_in(folder) -> list:
    """The raw frames of a folder, or the single file itself if that is what was handed over."""
    path = Path(folder)
    if path.is_file():
        return [path]
    if not path.is_dir():
        return []
    return sorted(p for p in path.iterdir() if p.suffix in RAW_SUFFIXES)


def cameras_in(folders) -> list[tuple[str, str]]:
    """Every camera that shot something in these folders, in the order first met.

    One frame per folder is read: a frame's tags are the camera's, and a roll is one camera's,
    so reading the rest would be reading the same answer a few hundred times."""
    seen: list[tuple[str, str]] = []
    for folder in folders:
        for path in raws_in(folder):
            model, serial = camera_of(path)
            if model and (model, serial) not in seen:
                seen.append((model, serial))
            break
    return seen


def unknown_in(folders) -> list[tuple[str, str]]:
    """The cameras in these folders the library has never been taught: exactly what a develop
    would have to do without, and what the warning on the develop panel is about."""
    return [camera for camera in cameras_in(folders) if load(camera[0], camera[1]) is None]


def label(camera) -> str:
    """A camera as a person writes it. The serial is shown only when it is known, since two
    bodies of one model are separate measurements and the model alone says nothing about which."""
    model, serial = camera
    return f"{model}" + (f" (serial {serial})" if serial else "")
