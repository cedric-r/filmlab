"""What is our shipped Portra 400 table, and is it any other film's?

Our look for Portra 400 is mfilm's own, field for field, so the table mixed from it is faithful
to mfilm's parametric model -- and it matches Darkrooms' own print at 0.612 dE. The table we
*ship* for the same stock reads 4.685 against that print, which is not a subtle difference.

The 68 shipped files each carry the hash of the look they were baked for, and all 68 match ours,
so the file is not mis-addressed: whatever is inside it was baked under Portra 400's name. The
question this answers is what the contents are. Two measurements, both on the 33-cubed grids:

  * how far each stock's shipped table is from the table its own look builds, so Portra 400 can be
    seen against the other 67 rather than in isolation;
  * which other stock's shipped table Portra 400's is nearest to, on the chance that a wrong cube
    went in under the right name.

Shipped tables are read as they are; the mixed ones are built with the same builder the engine uses.
"""
import sys
from pathlib import Path

import numpy as np

REPO = Path('/home/cedric/workspace/filmlab')
sys.path.insert(0, str(REPO))

from filmlab.engine import Shipment, load_stocks                    # noqa: E402
from filmlab.engine.table import SHIPPED, Table, build_table        # noqa: E402
from filmlab.engine import cineon                                    # noqa: E402

LOOKS = {s.key: s for s in load_stocks()}
SHIPMENT = Shipment(SHIPPED)


def grid_of(table) -> np.ndarray:
    """The table's own 33-cubed grid of RGB codes, as one flat array."""
    return np.asarray(table.lut, dtype=np.float64).ravel()


rows = []
for key, look in LOOKS.items():
    shipped = SHIPMENT.of(look)
    mixed = Table.mixed(look)
    a, b = grid_of(shipped), grid_of(mixed)
    if a.shape != b.shape:
        print(f"  {key}: shipped {a.shape} vs mixed {b.shape}, skipped")
        continue
    rows.append((key, float(np.abs(a - b).mean()), a))

rows.sort(key=lambda r: -r[1])
print("\n  how far each shipped table is from the table its own look builds")
print("  (mean absolute difference over the whole 33-cubed grid, in 0-255 codes)")
print(f"  {'stock':16s} {'mean |shipped - mixed|':>22s}")
for key, dist, _ in rows[:8]:
    print(f"  {key:16s} {dist:22.2f}")
print(f"  {'...':16s}")
print(f"  {'median of 68':16s} {np.median([r[1] for r in rows]):22.2f}")

portra = next(r for r in rows if r[0] == 'portra400')
print(f"\n  Portra 400 is {'the largest' if rows[0][0] == 'portra400' else 'ranked ' + str([r[0] for r in rows].index('portra400') + 1) + ' of 68'} "
      f"by that measure, at {portra[1]:.2f}")

others = [(key, float(np.abs(a - portra[2]).mean())) for key, _, a in rows if key != 'portra400']
others.sort(key=lambda r: r[1])
print("\n  and the shipped tables nearest to Portra 400's, on the same measure:")
for key, dist in others[:5]:
    print(f"    {key:16s} {dist:8.2f}")
print(f"    {'(its own look, mixed)':16s} {portra[1]:8.2f}")