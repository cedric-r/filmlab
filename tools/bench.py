#!/usr/bin/env python3
"""The AAE benchmark harness for filmlab's develop engine. READ-ONLY during a session.

It is fixed at setup and never modified afterwards: it defines the metric, the inputs
and the evaluation procedure, and a session that edits its own yardstick is measuring
itself. A change that requires the harness to change is not a candidate.

  primary_metric      geometric mean of the seconds per input, lower is better
  input_<name>        the seconds for that one Full develop, and the print's checksum
  peak_memory_gb      this process's high-water mark
  inputs_measured     how many of the listed inputs were present

One develop per input, at Full, at a fixed film per input, at the desktop's scanner key
and with the shipped tables -- the configuration the engine is expected to be right in,
so a speedup that quietly changes the configuration is not a speedup. Reading the CR2
and building the develop are outside the clock; what is timed is `picture(Full)`, which
is the part the engine owns. A SMALL develop runs first, untimed, to warm the imports,
numpy and the table load, so the first measured input is not paying for them.

The prints' checksums are printed because a run that produced a different picture
should be visible without waiting for the assertion run; they are diagnostics, not the
correctness gate. That gate is `tools/check-print.py`.

    tools/bench.py > run.log 2>&1
    grep "^primary_metric:" run.log
"""

from __future__ import annotations

import resource
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from filmlab.engine import Shipment, load_stocks                      # noqa: E402
from filmlab.engine.develop import Develop, SCAN_KEY_DARKROOMS, Size   # noqa: E402
from filmlab.engine.frame import Frame                                # noqa: E402

#: (name, frame, film key). All three are frames the repository holds or fetches, and
#: an absent one is skipped and named rather than silently dropped, so a run always
#: says which inputs it actually measured. The two 6D frames are the owner's; the third
#: is mfilm's own sample on the EOS M, which is a different body and a different size.
INPUTS = (
    ("img7794", ROOT / "verification" / "darkrooms" / "IMG_7794.CR2", "cinestill800t"),
    ("img7795", ROOT / "verification" / "darkrooms" / "IMG_7795.CR2", "cinestill800t"),
    ("sample", ROOT / "verification" / "mfilm" / "ml-dev" / "films" / "sample" / "SAMPLE.CR2",
     "portra400"),
)


def main() -> int:
    stocks = {s.key: s for s in load_stocks()}
    shipment = Shipment(ROOT / "verification" / "tables-shipped")

    present = [i for i in INPUTS if i[1].is_file()]
    absent = [i[0] for i in INPUTS if not i[1].is_file()]
    if absent:
        print(f"skipped:\t{', '.join(absent)}")
    if not present:
        print("primary_metric:\t0.000000")
        print("peak_memory_gb:\t0.000")
        print("inputs_measured:\t0")
        return 1

    # the warm-up: one SMALL develop, so the first timed input is not paying for the
    # imports, numpy's first allocations and the table load
    warm_name, warm_raw, warm_key = present[0]
    warm_look = stocks[warm_key]
    Develop(Frame(warm_raw), warm_look, shipment.of(warm_look),
            scan_key=SCAN_KEY_DARKROOMS).picture(Size.SMALL)

    times = []
    for name, raw, key in present:
        look = stocks[key]
        develop = Develop(Frame(raw), look, shipment.of(look), scan_key=SCAN_KEY_DARKROOMS)
        t = time.perf_counter()
        rgb = develop.picture(Size.FULL)
        secs = time.perf_counter() - t
        times.append(secs)
        print(f"input_{name}:\t{secs:.4f}\t{rgb.shape}\t{int(rgb[::97, ::97].sum())}")

    geometric = float(np.exp(np.mean(np.log(times))))
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024
    print(f"primary_metric:\t{geometric:.4f}")
    print(f"peak_memory_gb:\t{peak:.3f}")
    print(f"inputs_measured:\t{len(times)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
