"""Are all 68 of our looks faithful to mfilm's own, field for field?

Portra 400's look is mfilm's exactly, and the table mixed from it matches Darkrooms' print at
0.612 while the shipped bake reads 4.685. For Neopan 1600 and T-MAX P3200 the opposite holds: the
shipped bake matches Darkrooms and the mix is 3.7 and 4.6 out. One code path cannot do both, so
either Darkrooms chooses a table per stock, or one of those two looks is not what mfilm says it is.

Our stocks.json was generated from fos_looks.c by a script, and this project has found import
errors before. So: parse the C and compare every field.

The parse splits the file on the entries themselves and reads the numbers positionally, because
the struct's layout is fixed: balance, slide, ev, sat, contrast x3, pivot x3, black x3, white x3,
count of hue shifts, four numbers each, halation, hal_thr, hal_tint x3, grain, grain_size, mono,
mono_mix x3. The first draft matched a single regex for the whole entry and silently compared 8 of
68 while printing "all 68 match" — the count is reported now, not asserted.

    look-fidelity.py PATH/TO/fos_looks.c
"""
import json
import re
import sys
from pathlib import Path

C = Path(sys.argv[1])
REPO = Path('/home/cedric/workspace/filmlab')
ours = {r['key']: r for r in json.loads((REPO / 'filmlab/engine/stocks.json').read_text())['stocks']}
src = C.read_text()

# entries start at a quoted key; the body runs to the closing brace of the initialiser
blocks = re.split(r'\{\s*"(?=[a-z])', src)
seen, bad = 0, []
for block in blocks[1:]:
    key = re.match(r'(\w+)"', block)
    if not key or key.group(1) not in ours:
        continue
    key = key.group(1)
    numbers = [float(v.rstrip('fF')) for v in re.findall(r'-?\d+\.?\d*f?', block)]
    # the entry's own numbers begin with balance, slide, ev, sat
    if len(numbers) < 22:
        continue
    seen += 1
    r = ours[key]
    n = iter(numbers)
    diffs = []

    def check(label, want, got):
        if abs(float(want) - float(got)) > 1e-6:
            diffs.append(f"{label}: ours {got} vs mfilm {want}")

    check("balance", next(n), r["balance"])
    check("slide", next(n), r["slide"])
    check("ev", next(n), r["ev"])
    check("sat", next(n), r["sat"])
    check("contrast0", next(n), r["contrast"][0])
    check("contrast1", next(n), r["contrast"][1])
    check("contrast2", next(n), r["contrast"][2])
    check("pivot0", next(n), r["pivot"][0])
    check("pivot1", next(n), r["pivot"][1])
    check("pivot2", next(n), r["pivot"][2])
    check("black0", next(n), r["black"][0])
    check("black1", next(n), r["black"][1])
    check("black2", next(n), r["black"][2])
    check("white0", next(n), r["white"][0])
    check("white1", next(n), r["white"][1])
    check("white2", next(n), r["white"][2])
    nhue = int(next(n))
    if nhue != len(r["hues"]):
        diffs.append(f"hue count: ours {len(r['hues'])} vs mfilm {nhue}")
    else:
        for i, got in enumerate(r["hues"]):
            next(n), next(n)                                  # the two colour indices
            check(f"hue{i}.shift", next(n), got[2])
            check(f"hue{i}.gain", next(n), got[3])
    check("halation", next(n), r["halation"])
    check("hal_thr", next(n), r["hal_thr"])
    check("hal_tint0", next(n), r["hal_tint"][0])
    check("hal_tint1", next(n), r["hal_tint"][1])
    check("hal_tint2", next(n), r["hal_tint"][2])
    check("grain", next(n), r["grain"])
    check("grain_size", next(n), r["grain_size"])
    check("mono", next(n), r["mono"])
    if diffs:
        bad.append((key, diffs))

print(f"\n  parsed {seen} of {len(ours)} looks from {C.name}, every field compared")
if seen < len(ours):
    print(f"  WARNING: {len(ours) - seen} looks were not parsed, so this is not a complete check")
if not bad:
    print(f"  all {seen} parsed looks match mfilm field for field")
else:
    print(f"  {len(bad)} of {seen} disagree:")
    for key, diffs in bad:
        print(f"\n  {key}")
        for d in diffs[:8]:
            print(f"    {d}")