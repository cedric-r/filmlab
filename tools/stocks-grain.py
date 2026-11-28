"""What the grain recipe is, per stock, and what it comes to at each print size.

Answers "do you have different recipes for grain for each stock?" from the code rather than
from memory: which numbers are per stock, which are one recipe for all sixty-eight, and what
the clump comes out at for each print size.

The scaling is `grain_size * print_width / the crop's short side` (3648 on a 6D), capped at
1.5 px -- so the ratio is 1.5 for a landscape Full print, 1.0 for a portrait one, 0.75 at
landscape Large, 0.5 at Medium and 0.197 at Small.
"""

from __future__ import annotations

import json
import statistics as st
from pathlib import Path

import numpy as np

RECORDS = json.loads(Path("/home/cedric/workspace/filmlab/filmlab/engine/stocks.json")
                     .read_text())["stocks"]
S = {r["key"]: r for r in RECORDS}
SHORT, CAP = 3648.0, 1.5
SIZES = [("Small", 720), ("Medium", 1824), ("Large L", 2736), ("Full L", 5472),
         ("Full P", 3648)]

print(f"\n  {len(S)} stocks. What one record holds:")
print("   ", ", ".join(S["portra400"].keys()))

for label, field in (("grain  (strength)", "grain"), ("grain_size (clump)", "grain_size")):
    vals = {k: float(v[field]) for k, v in S.items()}
    live = [v for v in vals.values() if v] or [0.0]
    print(f"\n  {label}: min {min(live):.3f}  q1 {np.percentile(live, 25):.3f}  "
          f"median {st.median(live):.3f}  q3 {np.percentile(live, 75):.3f}  max {max(live):.3f}")
    print("    highest: " + ", ".join(f"{k} {vals[k]:.3f}"
                                      for k in sorted(vals, key=lambda k: -vals[k])[:5]))
    print("    lowest:  " + ", ".join(f"{k} {vals[k]:.3f}"
                                      for k in sorted(vals, key=lambda k: vals[k])[:5]))

mono = [k for k, v in S.items() if v["mono"]]
colour = [k for k in S if k not in mono]
for label, group in (("mono / b&w", mono), ("colour", colour)):
    print(f"\n  {label:11s} {len(group):2d} stocks: median grain "
          f"{st.median([S[k]['grain'] for k in group]):.3f}, median size "
          f"{st.median([S[k]['grain_size'] for k in group]):.3f}")

print("\n  the clump's sigma at each print size (px, capped at 1.5):")
print(f"  {'stock':14s} {'grain':>7s} {'size':>5s} " + " ".join(f"{n:>8s}" for n, _ in SIZES))
for k in ("tmax3200", "delta3200", "trix400", "neopan1600", "cinestill800t", "hp5",
          "superia400", "portra400", "ektar100", "velvia50", "kodachrome25"):
    if k not in S:
        continue
    row = "".join(f"{min(S[k]['grain_size'] * w / SHORT, CAP):8.2f}" for _, w in SIZES)
    print(f"  {k:14s} {S[k]['grain']:7.3f} {S[k]['grain_size']:5.2f} {row}")

capped = [k for k in S if S[k]["grain_size"] * 5472 / SHORT > CAP]
print(f"\n  a landscape Full print is the only size where the cap binds: {len(capped)} of "
      f"{len(S)} stocks are capped there.")
print("  a portrait Full print (ratio 1.0) caps nothing, so the size differences survive;")
print(f"  and even uncapped, mfilm's widest tap is about {CAP} px, so no stock's clump can pass")
print("  that at any size -- which is the wall the coarse-grain fit ran into.")
print("\n  one recipe for all sixty-eight: GRAIN_TAP (the tap table), GRAIN_W (the luma")
print("  weight), GRAIN_GAIN, the 3:1 colour sharing, the flooring in the add, and the cap.")
