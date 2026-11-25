#!/usr/bin/env python3
"""The checks that run before a commit.

There is no test framework here yet, and this is not trying to become one: it is
the short list of things that must still be true. Exit code is the answer.

  * the app imports, builds its window and renders every screen headless —
    the cheapest way to catch a broken import, a Qt call that moved, or a
    paint that throws, none of which a type checker would notice;
  * the engine reference is the one we pinned (`tools/mfilm-reference.py verify`).
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCREENS = ("connect", "rolls")


def headless(env):
    e = dict(env)
    e["QT_QPA_PLATFORM"] = "offscreen"
    return e


def render_screens(tmp: Path) -> list[str]:
    failures = []
    for screen in SCREENS:
        out = tmp / f"{screen}.png"
        p = subprocess.run(
            [sys.executable, "-m", "filmlab", "--shot", str(out), "--screen", screen],
            cwd=ROOT, env=headless(os.environ), capture_output=True, text=True)
        if p.returncode != 0:
            failures.append(f"{screen}: exit {p.returncode}\n{p.stderr[-800:]}")
            continue
        if not out.exists() or out.stat().st_size < 5000:
            failures.append(f"{screen}: no usable PNG at {out}")
            continue
        print(f"  ok     {screen} screen renders ({out.stat().st_size // 1024} KB)")
    return failures


def reference() -> list[str]:
    tool = ROOT / "tools" / "mfilm-reference.py"
    p = subprocess.run([sys.executable, str(tool), "verify"],
                       capture_output=True, text=True)
    print("".join("  " + line + "\n" for line in p.stdout.strip().splitlines()))
    if p.returncode != 0:
        return ["the engine reference does not match its pin"]
    return []


def main() -> int:
    print("smoke")
    failures = []
    with tempfile.TemporaryDirectory() as d:
        failures += render_screens(Path(d))
    print("reference")
    failures += reference()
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
