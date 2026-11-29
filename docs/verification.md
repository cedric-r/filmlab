# How it is checked

The prints, the tables and the oracle, and what each check is allowed to decide.


**What is a reference and what is only a reading.** filmlab is matched to
**Darkrooms**, not to mfilm. mfilm drifts a little from the desktop already, and it
may move again as mfilm is improved, so `check-darkrooms.py` is the **only check
that fails on a distance**. The comparison against mfilm's own developer
(`check-develop.py`) is kept as an **indication** — it is where the engine came
from, and it is worth watching as the engine is deliberately moved off it. The
things that are simply *fixed* — the raw path, the tables, the lookup, the pinned
reference — are still gates.

`tools/mfilm-reference.py` pins one commit, builds that mfilm's `devtest`, runs it
once per size, and keeps what it writes in `verification/`. Every check is
**exact where exactness is possible**, and says what is left over when it is not.

| check | what |
|---|---|
| `check-raw.py` | steps 1–4 against mfilm's own `FOS_DUMP_LIN` and `FOS_DUMP_CUT` — the 720 × 480 linear picture and the clip mask. **Identical, every pixel** |
| `check-lookup.py` | the tetrahedral lookup against a transliteration of `lut_apply()` — 20,000 positions, and the grid points exactly. It found a wrong corner weight that made every print whose blue was darkest too cool |
| `check-tables.py` | the 68 look-mixed tables, **byte for byte** (one byte in 737,152 is a float32 knife-edge where an independent float64 evaluation shows ours is the exact answer); and the 68 shipped tables' hashes against the looks we imported |
| `check-develop.py` | the developed print at all four sizes against **mfilm's** own — **an indication, not a gate**, because filmlab is matched to Darkrooms and mfilm drifts |
| `check-darkrooms.py` | the developed print against **the photographer's own prints** — **the reference, and the only check that fails on a distance**. On an EOS 6D and CineStill 800T, a body and a film the sample frame never covers, and with the two reference programs side by side: 0.616 against Darkrooms, where mfilm's own darkroom is 0.618 from Darkrooms |

```sh
./.venv/bin/python tools/smoke.py     # all of it, ~90 s
```

`check-darkrooms.py` needs the photographer’s own prints, which are gitignored
and not in the repository; it says so and skips when they are not to hand.
`verification/README.md` has the four `ssh` lines that fetch them.
