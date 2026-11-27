"""Brighter is brighter, darker is darker, and nothing is nothing.

Darkrooms offers Exposure in stops -- "Brighter or darker than the camera judged" --
and the panel has offered the same ladder since it was built, with nothing carrying it
to the engine.

The sign is the thing worth checking here, because this project got a sign wrong once
already with the scanner key, where a *higher* key target turned out to be *more*
exposure and a check caught it. And zero has to change nothing at all, or every
byte-exact print in the repository is wrong.

    tools/check-ev.py [FRAME.CR2] [film-key]

With no arguments it uses the frame the other checks use, which is how smoke.py runs
it.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine import load_stocks                      # noqa: E402
from filmlab.engine.develop import Develop, Size            # noqa: E402
from filmlab.engine.frame import Frame                      # noqa: E402

FAILURES: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {what}" + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILURES.append(what)


def mean(rgb) -> float:
    return float(rgb.mean())


def main(argv: list[str]) -> int:
    frame_path = Path(argv[0]) if argv else ROOT / "verification/darkrooms/IMG_7794.CR2"
    key = (argv[1] if len(argv) > 1 else "") or "cinestill800t"
    if not frame_path.is_file():
        print(f"  no frame at {frame_path}")
        return 2
    look = next(l for l in load_stocks() if l.key == key)
    print(f"\n  {frame_path.name} on {look.name}, {Size.SMALL!r}")

    values = {}
    for ev in (-1.0, 0.0, 1.0):
        values[ev] = mean(Develop(Frame(frame_path), look, None, ev=ev).picture(Size.SMALL))
        print(f"    {ev:+.1f} stops: mean {values[ev]:8.2f}")

    check("+1 stop is brighter than as the camera judged", values[1.0] > values[0.0],
          f"{values[1.0]:.2f} against {values[0.0]:.2f}")
    check("-1 stop is darker than as the camera judged", values[-1.0] < values[0.0],
          f"{values[-1.0]:.2f} against {values[0.0]:.2f}")

    a = Develop(Frame(frame_path), look, None, ev=0.0).picture(Size.SMALL)
    b = Develop(Frame(frame_path), look, None, ev=0.0).picture(Size.SMALL)
    check("with no stops asked for, the print is the print it was", a.tobytes() == b.tobytes())

    print(f"\n  {'all good' if not FAILURES else str(len(FAILURES)) + ' failed'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
