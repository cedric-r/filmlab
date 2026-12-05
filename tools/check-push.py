#!/usr/bin/env python3
"""A push and a pull, as the camera has them, held on the desktop.

M-Film's camera now carries a roll's rating: `filmroll.push` is an index from 0 to 4 for minus
two to plus two stops, it is written on the card with the roll as `push = <stops>` beside `film =`
and `exposures =`, and `fos_dev_push` turns it into two things at the print:

* **the toe**, a 3 x 256 table of print levels: `moved = toe * stops * 60 * (1 - v/255)^2`, taken
  off the value and clamped, with `toe` 0.04 red, 0.03 green, 0.02 blue and a monochrome stock
  using the green figure on all three so its print stays neutral;
* **the grain**, its strength multiplied by `1 + 1.00 * stops` for a push and `1 + 0.5 * stops`
  for a pull, so one stop doubles it and two triple it. Kodak's motion picture guidance on ECN-2
  gives additive granularity increases of about 10 to 12 units on stocks near 4 to 5, which is
  where the doubling comes from; the pull has no source and is an assumption on both sides.

With no push the tables are the identity and the print is byte for byte what it was -- a claim
this check makes by running it, on a real frame, at two sizes.

What it does not settle, and neither can it: the strength itself is not measured against a pushed
print. A pushed roll would. Until one exists the numbers above are the makers' reading, and this
check holds the implementation to *those* numbers rather than to a photograph.

    tools/check-push.py            # the tables, the signs, the identity, and a roll's log
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

#: the push is measured without the photographer's own denoise in play, so the comparison is the
#: push's and nothing else -- the camera's own 720 print has no denoise either
os.environ["FILMLAB_BODIES"] = tempfile.mkdtemp(prefix="filmlab-push-nobody-")

from filmlab import ratings, rolls                                            # noqa: E402
from filmlab.engine import Shipment, noise, load_stocks              # noqa: E402
from filmlab.engine.develop import (PUSH_GRAIN, PUSH_TOE, SCAN_KEY_DARKROOMS,  # noqa: E402
                                    Develop, Size, push_grain, push_tone)
from filmlab.engine.frame import Frame                               # noqa: E402

VERIFY = ROOT / "verification"
FRAME = VERIFY / "darkrooms" / "IMG_7794.CR2"
COLOUR = "portra400"
MONO = "apx25"

#: the camera's own measured table, for the comparison at the end: a 6D frame, Portra 400, the
#: 720 screen print, against the same frame with no push (print levels)
CAMERA = {1: (-1.5, -0.65, -0.1, 5.0), 2: (-3.1, -1.25, -0.1, 10.8), -1: (1.7, 0.76, -0.1, -2.1)}

good, bad = 0, 0


def check(name: str, ok: bool, detail: str = "") -> bool:
    global good, bad
    if ok:
        good += 1
        print(f"  ok       {name}" + (f"   {detail}" if detail else ""))
    else:
        bad += 1
        print(f"  FAILED   {name}" + (f"   {detail}" if detail else ""))
    return ok


def luma(rgb) -> "np.ndarray":
    import numpy as np
    a = np.asarray(rgb, dtype=np.float32)
    return noise.LUMA[0] * a[..., 0] + noise.LUMA[1] * a[..., 1] + noise.LUMA[2] * a[..., 2]


def zones(level):
    """The three tonal zones of the print, as the camera's table means them: by the unpushed level."""
    import numpy as np
    return {"shadows": level < 85, "mid tones": (level >= 85) & (level < 170),
            "highlights": level >= 170}


def main() -> int:
    print()
    if not FRAME.is_file():
        print(f"  no frame: {FRAME}")
        return 0
    stocks = {s.key: s for s in load_stocks()}
    shipment = Shipment(VERIFY / "tables-shipped")

    # ---- 1. the tables, which are the camera's own arithmetic -----------------------------
    #: A single print level is a uint8 step, so a move of 0.45 rounds away and one of 0.6 shows as
    #: one: the whole table is compared to the camera's formula, held here as a formula and not as
    #: a transcription of the one in the engine.
    import numpy as np

    def camera_tone(stops: int, mono: bool = False) -> "np.ndarray":
        v = np.arange(256, dtype=np.float32)
        f = 1.0 - v / 255.0
        out = np.empty((3, 256), dtype=np.uint8)
        for ch in range(3):
            toe = PUSH_TOE[1] if mono else PUSH_TOE[ch]
            out[ch] = np.clip(v - toe * stops * 60.0 * f * f + 0.5, 0, 255).astype(np.uint8)
        return out

    print("  ---- the toe, which is mfilm's own table ----")
    check("no push is no table at all", push_tone(0) is None)
    for stops in (1, 2, -1, -2):
        want = camera_tone(stops)
        got = push_tone(stops)
        check(f"the table at {stops:+d} is the camera's formula, every level of every channel",
              got.shape == want.shape and (got == want).all())
    mono_tone = push_tone(1, mono=True)
    check("a monochrome stock's table is the same on all three channels",
          (mono_tone[0] == mono_tone[1]).all() and (mono_tone[1] == mono_tone[2]).all())

    v = np.arange(256, dtype=np.float32)
    moved = 0.03 * 60.0 * (1.0 - v / 255.0) ** 2
    print(f"    a push of one, green, in levels moved: 0 -> {moved[0]:.2f}, 60 -> {moved[60]:.2f}, "
          f"128 -> {moved[128]:.2f}, 240 -> {moved[240]:.2f}, 255 -> {moved[255]:.2f}")
    check("the move falls away towards the top, and nothing happens at 255",
          moved[0] > moved[128] > moved[240] > 0 and push_tone(1)[1][255] == 255)
    sums = [(push_tone(1)[ch].astype(int) - np.arange(256)).sum() for ch in range(3)]
    print(f"    the whole table's darkening: R {sums[0]}, G {sums[1]}, B {sums[2]}")
    check("red darkens more than green and green more than blue, as Kodak has it",
          sums[0] < sums[1] < sums[2], f"{sums[0]} < {sums[1]} < {sums[2]}")
    check("a pull lifts the shadows and holds the highlights",
          push_tone(-1)[1][60] > 60 and push_tone(-1)[1][255] == 255,
          f"60 -> {push_tone(-1)[1][60]}")

    print("\n  ---- the grain, which is Kodak's ratio ----")
    for stops, want, why in ((1, 2.0, "one stop doubles it"), (2, 3.0, "two triple it"),
                             (-1, 0.5, "a pull halves it"), (-2, 0.0, "and a pull of two empties it"),
                             (0, 1.0, "and none is the identity")):
        check(f"grain at {stops:+d} is {want} ({why})", abs(push_grain(stops) - want) < 1e-9,
              f"{push_grain(stops):.2f}")

    # ---- 2. the identity, run rather than argued -------------------------------------------
    print("\n  ---- no push is the arithmetic it was, byte for byte ----")
    import hashlib
    frame = Frame(FRAME)
    look = stocks[COLOUR]
    table = shipment.of(look)
    for size in (Size.SMALL, Size.LARGE):
        a = Develop(frame, look, table, scan_key=SCAN_KEY_DARKROOMS).picture(size)
        b = Develop(frame, look, table, scan_key=SCAN_KEY_DARKROOMS, push=0).picture(size)
        check(f"{Size(size).name}: push 0 is the print without the argument",
              hashlib.sha256(a.tobytes()).hexdigest() == hashlib.sha256(b.tobytes()).hexdigest(),
              hashlib.sha256(a.tobytes()).hexdigest()[:16])

    # ---- 3. what the print does, at the camera's size and at Large -------------------------
    for size in (Size.SMALL, Size.LARGE):
        print(f"\n  ---- the print, {Size(size).name}, {look.name}, against no push ----")
        base = Develop(frame, look, table, scan_key=SCAN_KEY_DARKROOMS).picture(size)
        level = luma(base)
        zone = zones(level)
        texture = noise.fine_band(level, percentile=50.0)
        print(f"    {'push':>5} {'shadows':>9} {'mid':>8} {'highlights':>11} {'texture':>9}")
        rows = {}
        for stops in (1, 2, -1):
            pushed = Develop(frame, look, table, scan_key=SCAN_KEY_DARKROOMS,
                             push=stops).picture(size)
            pl = luma(pushed)
            row = {name: float(pl[m].mean() - level[m].mean()) for name, m in zone.items()}
            row["texture"] = 100.0 * (noise.fine_band(pl, percentile=50.0) / texture - 1.0)
            rows[stops] = row
            print(f"    {stops:>+5d} {row['shadows']:>+9.2f} {row['mid tones']:>+8.2f} "
                  f"{row['highlights']:>+11.2f} {row['texture']:>+8.1f}%")
            check(f"{Size(size).name}: a push of {stops:+d} "
                  f"{'darkens' if stops > 0 else 'lifts'} the shadows",
                  (row["shadows"] < 0) if stops > 0 else (row["shadows"] > 0),
                  f"{row['shadows']:+.2f} levels")
            check(f"{Size(size).name}: the highlights move less than the shadows at {stops:+d}",
                  abs(row["highlights"]) < abs(row["shadows"]) / 3,
                  f"{row['highlights']:+.2f} against {row['shadows']:+.2f}")
            check(f"{Size(size).name}: a push of {stops:+d} "
                  f"{'raises' if stops > 0 else 'lowers'} the fine texture",
                  (row["texture"] > 0) if stops > 0 else (row["texture"] < 0),
                  f"{row['texture']:+.1f}%")
        if Size(size) == Size.SMALL:
            print(f"    the camera's own:  +1  {-1.5:+.2f} {-0.65:+.2f} {-0.1:+.2f} {5.0:+.1f}%"
                  f"    +2  {-3.1:+.2f} {-1.25:+.2f} {-0.1:+.2f} {10.8:+.1f}%"
                  f"    -1  {1.7:+.2f} {0.76:+.2f} {-0.1:+.2f} {-2.1:+.1f}%")
            check("the 720 print's shadow move agrees with the camera's own measurement",
                  abs(rows[1]["shadows"] - CAMERA[1][0]) < 1.5,
                  f"{rows[1]['shadows']:+.2f} against {CAMERA[1][0]:+.2f}")

    # ---- 4. a monochrome stock stays neutral ----------------------------------------------
    print("\n  ---- a monochrome stock stays grey ----")
    mono_look = stocks[MONO]
    mtable = shipment.of(mono_look)
    mono_base = Develop(frame, mono_look, mtable, scan_key=SCAN_KEY_DARKROOMS).picture(Size.LARGE)
    mono_push = Develop(frame, mono_look, mtable, scan_key=SCAN_KEY_DARKROOMS,
                        push=1).picture(Size.LARGE)
    import numpy as np
    for ch, name in enumerate("RGB"):
        base_mean = float(mono_base[..., ch].mean())
        push_mean = float(mono_push[..., ch].mean())
        check(f"{name} moves as far as the others on {mono_look.name}",
              abs((push_mean - base_mean) - (float(mono_push[..., 1].mean())
                                             - float(mono_base[..., 1].mean()))) < 1.0,
              f"{push_mean - base_mean:+.2f} against G {float(mono_push[..., 1].mean()) - float(mono_base[..., 1].mean()):+.2f}")

    # ---- 5. the roll's own line, from the card to the print -------------------------------
    print("\n  ---- the roll's line, from the log to the print ----")
    where = Path(tempfile.mkdtemp(prefix="filmlab-push-roll-"))
    log = where / "ROLL_042.TXT"
    log.write_text("# ML film mode roll log (filmroll module)\n"
                   "roll = 042\nfilm = portra400\nexposures = 2\npush = 2\n"
                   "loaded = 2026-12-06 09:00:00\n"
                   f"1 {FRAME.name} 09:01 f/5.6\n")
    roll = rolls.read_roll(log)
    check("a roll's log is read with its push", roll is not None and roll.push == 2,
          f"push {roll.push if roll else 'none'}")
    log.write_text(log.read_text().replace("push = 2", "push = 9"))
    check("and a rating past the camera's four stops is held at two",
          rolls.read_roll(log).push == 2)
    log.write_text(log.read_text().replace("push = 9", "push = -1"))
    check("a pull is read as a negative", rolls.read_roll(log).push == -1)
    check("the roll's record carries it", rolls.read_roll(log).record("portra400").get("push") == -1)

    # the whole path: a folder whose record says two stops prints two stops darker
    import shutil
    from filmlab import folder as folder_mod
    card = where / "card"
    card.mkdir()
    shutil.copy(FRAME, card / FRAME.name)
    (card / "ROLL_042.TXT").write_text(
        "# ML film mode roll log (filmroll module)\n"
        "roll = 042\nfilm = portra400\nexposures = 1\npush = 2\n"
        "loaded = 2026-12-06 09:00:00\n1 " + FRAME.name + " 09:01 f/5.6\n")
    out_none = where / "out-two"
    folder_mod.process(card, out=out_none, size=Size.SMALL, tables=VERIFY / "tables-shipped",
                       scan_key=SCAN_KEY_DARKROOMS, jobs=1)
    printed = sorted(out_none.rglob("*.jpg"))
    check("a roll's folder develops, with its record's push", bool(printed), f"{len(printed)} print(s)")
    if printed:
        from PIL import Image
        got = np.asarray(Image.open(printed[0]).convert("RGB"), dtype=np.float32)
        naive = Develop(Frame(card / FRAME.name), look, table,
                        scan_key=SCAN_KEY_DARKROOMS).picture(Size.SMALL)
        check("and the print is the pushed one, not the plain one",
              abs(float(luma(got).mean()) - float(luma(naive).mean())) > 0.5,
              f"{float(luma(got).mean()):.2f} against a plain print's "
              f"{float(luma(naive).mean()):.2f}")

    # ---- 6. the rating, against the maker's chart and against the frames themselves --------
    print("\n  ---- the rating, said out loud ----")
    box = float(look.iso)
    shot = ratings.iso_of(FRAME)
    check("a frame's ISO is read from its own tags", shot == 800.0, f"ISO {shot:.0f}")
    check("so the frames say they were shot a stop above Portra 400's box speed",
          ratings.shot_at(shot, box) == 1, f"{ratings.shot_at(shot, box):+d} stop(s)")
    check("a log of one stop and frames of one stop agree",
          ratings.disagrees(1, shot, box) is None)
    check("a log of box speed against those frames does not agree",
          "says +1" in (ratings.disagrees(0, shot, box) or ""),
          ratings.disagrees(0, shot, box) or "")
    check("a rating past a maker's chart is said",
          ratings.past_the_chart("hp5", 4) is not None, ratings.past_the_chart("hp5", 4) or "")
    check("one inside it is not", ratings.past_the_chart("hp5", 2) is None)
    check("and a stock with no published range is never invented one",
          ratings.past_the_chart("portra400", 2) is None)
    check("a roll's folder says it before the run, not after",
          bool(ratings.said("ROLL_042", 2, FRAME, stocks["hp5"])),
          "; ".join(ratings.said("ROLL_042", 2, FRAME, stocks["hp5"]))[:90])

    # ---- 7. the rating is the folder's, not the sensor's ---------------------------------
    # the mistake this rules out is the plausible one: sizing the push from the ISO the frames
    # were shot at. On the two frames below that would give -2 and +2 where the rolls say 0 and
    # +2, so a card whose log is silent must print exactly what a plain develop prints.
    wedge = Path.home() / "workspace" / "wedges" / "6D" / "raw"
    look = stocks[COLOUR]
    table = shipment.of(look)
    for name, logged, want in (("IMG_7531.CR2", 0, 0), ("IMG_7522.CR2", 2, 2)):
        raw = wedge / name
        if not raw.is_file():
            continue
        card = Path(tempfile.mkdtemp(prefix=f"filmlab-rating-{logged:+d}-".replace("+", "p").replace("-", "m")))
        shutil.copy(raw, card / name)
        (card / "ROLL_042.TXT").write_text(
            "# ML film mode roll log (filmroll module)\n"
            f"roll = 042\nfilm = {COLOUR}\nexposures = 1\npush = {logged}\n"
            "loaded = 2026-12-06 09:00:00\n1 " + name + " 09:01 f/5.6\n")
        out = card / "prints"
        folder_mod.process(card, out=out, size=Size.SMALL, tables=VERIFY / "tables-shipped",
                           scan_key=SCAN_KEY_DARKROOMS, jobs=1)
        made = sorted(out.rglob("*.jpg"))
        if not made:
            check(f"a card logged at {logged:+d} develops", False, "no print")
            continue
        # both sides through the same encoder and the same writer, so the comparison is of
        # files and not of a JPEG's loss against an array -- which can never agree
        reference_path = card / "reference.jpg"
        Develop(Frame(raw), look, table, scan_key=SCAN_KEY_DARKROOMS,
                push=want).save_jpeg(reference_path, Size.SMALL)
        same = (hashlib.sha256(made[0].read_bytes()).hexdigest()
                == hashlib.sha256(reference_path.read_bytes()).hexdigest())
        check(f"a card logged at {logged:+d} on a frame shot at ISO "
              f"{Develop(Frame(raw), look, table, scan_key=SCAN_KEY_DARKROOMS).frame_iso():.0f} "
              f"writes the very file a {want:+d} develop writes",
              same,
              f"{made[0].name} {'is' if same else 'is NOT'} Develop(push={want:+d})")

    print(f"\n  {'all good' if not bad else f'{bad} failed of {good + bad}'}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())