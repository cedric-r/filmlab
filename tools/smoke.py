#!/usr/bin/env python3
"""The checks that run before a commit.

There is no test framework here yet, and this is not trying to become one: it is
the short list of things that must still be true. Exit code is the answer.

  * the app imports, builds its window and renders every screen headless —
    the cheapest way to catch a broken import, a Qt call that moved, or a
    paint that throws, none of which a type checker would notice;
  * the raw path is byte for byte mfilm's, every pixel;
  * the tetrahedral lookup is mfilm's, exactly;
  * every film's colour table still matches mfilm's own, byte for byte;
  * the reading against mfilm's own developer -- **an indication only**, since
    filmlab is matched to Darkrooms and mfilm drifts;
  * the reference itself: a real roll the photographer developed in Darkrooms,
    on a body and a film the sample frame never covered (skipped when not to hand);
  * the engine reference is still the one we pinned;
    * the film supply on a card is read the way the camera's own parser reads it, and
      written the way the contract says -- the list first, the spent record second;
    * every control that is drawn does something: the probe clicks them and looks at
      what came of it, which is how three dead buttons and a screen with no route in
      were found.
    * a print carries the camera's own EXIF -- make, model, dates, exposure, ISO and
      lens, compared tag for tag with the frame they came from;
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
# the supply screen needs a card to read, so its shot makes one in the temp folder
SCREENS = ("connect", "rolls", "supply")


def run_tool(script: str, *args: str) -> tuple[int, str]:
    p = subprocess.run([sys.executable, str(TOOLS / script), *args],
                       cwd=ROOT, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).rstrip()


def render_screens(tmp: Path) -> list[str]:
    failures = []
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    for screen in SCREENS:
        out = tmp / f"{screen}.png"
        p = subprocess.run(
            [sys.executable, "-m", "filmlab", "--shot", str(out), "--screen", screen],
            cwd=ROOT, env=env, capture_output=True, text=True)
        if p.returncode != 0:
            failures.append(f"{screen} screen: exit {p.returncode}\n{p.stderr[-800:]}")
        elif not out.exists() or out.stat().st_size < 5000:
            failures.append(f"{screen} screen: no usable PNG at {out}")
        else:
            print(f"  ok       {screen} screen renders ({out.stat().st_size // 1024} KB)")
    return failures


def checked(name: str, script: str, *args: str) -> list[str]:
    code, out = run_tool(script, *args)
    print("\n".join("  " + line for line in out.splitlines() if line.strip()))
    return [] if code == 0 else [f"{name} failed"]


def main() -> int:
    print("screens")
    failures: list[str] = []
    with tempfile.TemporaryDirectory() as d:
        failures += render_screens(Path(d))

    print("\nraw path")
    failures += checked("the raw path", "check-raw.py")

    print("\nlookup")
    failures += checked("the tetrahedral lookup", "check-lookup.py")

    print("\ntables")
    failures += checked("the film tables", "check-tables.py")

    print("\nmfilm's own, as an indication")
    failures += checked("the reading against mfilm", "check-develop.py")
    failures += checked("the print, byte for byte", "check-print.py")
    failures += checked("the exposure ladder", "check-ev.py")
    failures += checked("a push and a pull", "check-push.py")
    failures += checked("auto levels", "check-stretch.py")
    failures += checked("the film supply on a card", "check-supply.py")
    failures += checked("the frames a roll log does not name", "check-infer.py")
    failures += checked("the controls that are drawn", "probe-ui.py")
    failures += checked("the camera data on a print", "check-exif.py")
    failures += checked("the print coming up in the tray", "check-tray.py")

    print("\nthe camera's own noise, and the calibration a photographer makes for it")
    failures += checked("the calibration", "check-calibrate.py")
    failures += checked("the noise library in the window", "check-calibrate-ui.py")
    failures += checked("the chroma denoise against the ISO ladder", "check-iso-flatness.py")

    print("\nDarkrooms, the reference, on a 6D")
    failures += checked("the reference", "check-darkrooms.py")

    print("\nreference")
    failures += checked("the engine reference", "mfilm-reference.py", "verify")

    print()
    if failures:
        print(f"FAILED ({len(failures)})")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("all good")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
