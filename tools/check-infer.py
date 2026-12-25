#!/usr/bin/env python3
"""The frames no roll log names, and the roll they followed.

A roll shot past the end of its own log leaves files on the card that no `ROLL_*.TXT`
lists. They lie after the roll's last listed frame and before the next roll's first one,
and they belong to that roll: its film, its rating, its folder. This check builds such a
card out of real frames and holds the assignment, the loose list, the sheet-free
end-to-end run, the window's own scan, and the flag that turns it off.

    tools/check-infer.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["FILMLAB_BODIES"] = tempfile.mkdtemp(prefix="filmlab-infer-nobody-")

from filmlab import folder, library, rolls as R                                # noqa: E402
from filmlab.engine.develop import Size                                        # noqa: E402

VERIFY = ROOT / "verification" / "darkrooms"

good, bad = 0, 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global good, bad
    if ok:
        good += 1
    else:
        bad += 1
    print(f"  {'ok    ' if ok else 'FAILED'} {name}" + (f"   {detail}" if detail else ""))
    return ok


def card(gap: dict[str, list[str]] | None = None) -> Path:
    """A card of real CR2s under new names, and the roll logs that list only some of them."""
    folder_ = Path(tempfile.mkdtemp(prefix="filmlab-infer-card-"))
    # 7794..7800 are the real frames; 7793 is a copy named to sit before everything
    for name, src in (("IMG_7793.CR2", 7794), ("IMG_7794.CR2", 7794), ("IMG_7795.CR2", 7795),
                      ("IMG_7796.CR2", 7796), ("IMG_7797.CR2", 7797), ("IMG_7798.CR2", 7798),
                      ("IMG_7799.CR2", 7799), ("IMG_7800.CR2", 7800)):
        s = VERIFY / f"IMG_{src}.CR2"
        if s.is_file():
            shutil.copy(s, folder_ / name)
    listed = gap or {"041": ["IMG_7794.CR2", "IMG_7795.CR2"],
                     "042": ["IMG_7797.CR2", "IMG_7798.CR2"]}
    for num, frames in listed.items():
        body = ["# ML film mode roll log (filmroll module)", f"roll = {num}",
                "film = cinestill800t", f"exposures = {len(frames)}",
                "loaded = 2026-12-0%s 10:00:00" % (1 if num == "041" else 2)]
        body += [f"{i}  {f}  2026-12-0{1 if num == '041' else 2} 10:0{i}:00  f/2.8"
                 for i, f in enumerate(frames, 1)]
        (folder_ / f"ROLL_{num}.TXT").write_text("\n".join(body) + "\n")
    return folder_


def main() -> int:
    if not (VERIFY / "IMG_7794.CR2").is_file():
        print("  this check needs the roll 107 frames: IMG_7794..IMG_7800.")
        return 2

    print("  ---- the assignment ----")
    c = card()
    got = R.infer(R.find_rolls(c))
    by = {r.number: [e.file for e in r.frames] for r in got}
    inf = {r.number: [e.file for e in r.frames if e.inferred] for r in got}
    print(f"    ROLL_041: {by['041']}")
    print(f"    ROLL_042: {by['042']}")
    check("the gap after roll 041's last frame is 041's", inf["041"] == ["IMG_7796.CR2"], str(inf["041"]))
    check("the frames after roll 042's last frame are 042's",
          inf["042"] == ["IMG_7799.CR2", "IMG_7800.CR2"], str(inf["042"]))
    check("the log's own frames stay unmarked",
          all(not e.inferred for r in got for e in r.frames
              if e.file in ("IMG_7794.CR2", "IMG_7795.CR2", "IMG_7797.CR2", "IMG_7798.CR2")))
    left = [p.name for p in R.loose(c, got)]
    check("a frame before the first roll stays loose", left == ["IMG_7793.CR2"], str(left))
    check("and after the inference nothing else is loose", len(left) == 1)

    print("\n  ---- what the loose list says without it ----")
    plain = R.find_rolls(c)
    check("with the inference untouched, four frames are in no record",
          [p.name for p in R.loose(c, plain)] ==
          ["IMG_7793.CR2", "IMG_7796.CR2", "IMG_7799.CR2", "IMG_7800.CR2"],
          str([p.name for p in R.loose(c, plain)]))

    print("\n  ---- a hole in the middle is not renumbered ----")
    c2 = card({"041": ["IMG_7794.CR2", "IMG_7796.CR2"], "042": ["IMG_7797.CR2"]})
    got2 = R.infer(R.find_rolls(c2))
    check("a listed frame after an unlisted one does not pull it in",
          [e.file for e in got2[0].frames] == ["IMG_7794.CR2", "IMG_7796.CR2"],
          str([e.file for e in got2[0].frames]))
    check("so 7795 stays loose", "IMG_7795.CR2" in [p.name for p in R.loose(c2, got2)])
    shutil.rmtree(c2, ignore_errors=True)

    print("\n  ---- the window's own scan sees them too ----")
    _source, shown, _prints = library.scan(str(c))
    counts = {r.record.number: r.frames for r in shown}
    check("the rolls screen counts the inferred frames as the roll's",
          counts == {"041": 3, "042": 4}, str(counts))

    print("\n  ---- end to end: one folder, the option on (default) ----")
    out_on = Path(tempfile.mkdtemp(prefix="filmlab-infer-on-"))
    out_off = Path(tempfile.mkdtemp(prefix="filmlab-infer-off-"))
    n_on = folder.process(c, out=out_on, size=Size.SMALL, tables=VERIFY.parent / "tables-shipped",
                          scan_key=0.105, jobs=1)
    n_off = folder.process(c, out=out_off, size=Size.SMALL, tables=VERIFY.parent / "tables-shipped",
                           scan_key=0.105, jobs=1, infer=False)
    print(f"    infer on: {n_on} print(s);  infer off: {n_off} print(s)")
    check("7 prints with the option on: 3 for roll 041, 4 for roll 042", n_on == 7, str(n_on))
    check("4 prints with it off: the logs' own frames only", n_off == 4, str(n_off))
    names_on = sorted(x.name for x in out_on.rglob("*.jpg") if x.name[0].isdigit())
    check("the inferred frame is numbered after the log's own and named by the roll",
          "03_IMG_7796.jpg" in names_on and "04_IMG_7800.jpg" in names_on, str(names_on))
    with_inf = sorted(x.name for x in out_on.rglob("*.jpg"))
    without = sorted(x.name for x in out_off.rglob("*.jpg"))
    check("the frame before the first roll is developed by neither run",
          not any("7793" in x for x in with_inf + without))

    print("\n  ---- the panel's own drop: develop_one with infer=False ----")
    c3 = card()
    got3 = R.infer(R.find_rolls(c3))
    out3 = Path(tempfile.mkdtemp(prefix="filmlab-infer-one-"))
    paths = folder.develop_one(got3[0], folder.film_by_key("cinestill800t"), c3, out=out3,
                               size=Size.SMALL, tables=VERIFY.parent / "tables-shipped",
                               scan_key=0.105, jobs=1, infer=False)
    check("develop_one(infer=False) develops the log's two frames and no more",
          len(paths) == 2, str(len(paths)))
    check("and the roll it was handed still holds its inferred frame",
          len(got3[0].frames) == 3)

    print("\n  ---- the flag on the command line ----")
    out4 = Path(tempfile.mkdtemp(prefix="filmlab-infer-cli-a-"))
    out5 = Path(tempfile.mkdtemp(prefix="filmlab-infer-cli-b-"))
    py = sys.executable
    a = subprocess.run([py, "-m", "filmlab", "--develop", str(c), "--print", "small",
                        "--out", str(out4)], capture_output=True, text=True, cwd=str(ROOT))
    b = subprocess.run([py, "-m", "filmlab", "--develop", str(c), "--print", "small",
                        "--out", str(out5), "--no-infer"], capture_output=True, text=True, cwd=str(ROOT))
    check("--develop <folder> runs", a.returncode == 0 and b.returncode == 0,
          (a.stderr or "")[-160:] + (b.stderr or "")[-160:])
    check("the default run says how many frames were not in a log",
          "not in its log" in a.stdout, a.stdout.count("not in its log"))
    check("and --no-infer says nothing of the kind (it never saw them)",
          "not in its log" not in b.stdout)
    ca = len([x for x in out4.rglob("*.jpg") if x.name[0].isdigit()])
    cb = len([x for x in out5.rglob("*.jpg") if x.name[0].isdigit()])
    check("the two folder runs differ by the inferred frames", (ca, cb) == (7, 4), f"{ca} and {cb}")

    for d in (c, c3, out_on, out_off, out3, out4, out5):
        shutil.rmtree(d, ignore_errors=True)
    print(f"\n  {'all good' if not bad else f'{bad} failed of {good + bad}'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
