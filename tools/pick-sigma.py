"""Which fitted sigma is closer to Darkrooms, scored where the soften actually acts.

Both candidate runs are already developed and measured, and their radial ratio lines are in
the saved logs. Scoring them on the whole spectrum would mostly score the coarse bands,
which neither sigma touches and where the remaining difference lives -- that is the grain's
business and is the same for both. So the score here is the RMS of log2(theirs/ours) over
the bins with 0.1 cycles a pixel and above, which is ten print pixels and finer: exactly the
range a low-pass is responsible for.
"""

import math
import re
from pathlib import Path

K = Path("/home/cedric/.hermes-web-ui/.ekko/workspace/teamlead/mwwlcns50k0ejf/.ekko-tmp/kat3")
RUNS = [("no soften", K / "baseline-20.txt"),
        ("sigma 0.85", K / "fit-q100-s085.txt"),
        ("sigma 1.15", K / "fit-q100-s115.txt")]

LINE = re.compile(r"([0-9.]+):([0-9.]+)")

print("\n  the bands a low-pass is responsible for: 0.1 cycles a pixel and finer\n")
print(f"  {'run':14s} {'score':>7s}  {'bands (c/px: theirs/ours)'}")
best = None
for label, path in RUNS:
    text = path.read_text()
    tail = text.split("coarse to fine")[-1]
    pairs = [(float(a), float(b)) for a, b in LINE.findall(tail) if float(b) > 0]
    fine = [(f, r) for f, r in pairs if f >= 0.1]
    if not fine:
        print(f"  {label:14s} no bands in that log")
        continue
    score = math.sqrt(sum(math.log2(r) ** 2 for _, r in fine) / len(fine))
    shown = "  ".join(f"{f:.3f}:{r:.2f}" for f, r in fine)
    line = f"  {label:14s} {score:7.3f}  {shown}"
    print(line)
    if best is None or score < best[0]:
        best = (score, label)
print(f"\n  closest to Darkrooms in that range: {best[1]} (score {best[0]:.3f}, "
      f"where 0 would be a perfect match)")
