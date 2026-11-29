# Speed

Where a develop's time goes, what was measured, and why PyPy is not the answer.


A Full frame of a 6D is about 13.4 seconds, and a ten-frame roll is 155 seconds one at
a time or 130 with four frames at once. `tools/profile-stages.py` is how both numbers
were got and how the next change to this path should be compared with them: it runs the
real code with one thing switched off at a time and subtracts, or with `--whole` times
every stage of one develop on a single clock. cProfile is *not* the same instrument --
it charges the attribute and call overhead that numpy hides -- and one of these numbers
was got wrong first by mixing the two.

| stage of a Full develop | seconds | share |
|---|---|---|
| reading the CR2 | 0.65 | |
| the setup, and the glow field | 0.40 | |
| **`_finish`** (the print) | **6.89** | 52% |
| -- the colour table | 2.61 | |
| -- the grain | 3.27 | |
| -- the vignette, the glow, the position | 1.10 | |
| **`_full_linear`** (the raw path at Full) | **6.37** | 48% |
| -- the demosaic | 3.20 | 24% |
| -- the camera and the linear stages | 2.59 | |
| `_gather` | 0.04 | 0.3% |

Two things this has established, both of them measured several times and wrong first.

**The wall is memory traffic -- not arithmetic, not call overhead, and not the
interpreter.** mfilm's C walks the grain's taps in registers; numpy has to put every
intermediate in an array, and at Full that is gigabytes of read-once write-once traffic
per frame. What moved it was removing *redundant* work and reusing buffers: the grain's
row pass was being applied once for every print row that leans on a draw row, so each
row was blended seven times over, and the print's every step built a fresh array.
Together: the grain 5.08s to 3.27s, the table 3.58s to 2.61s, a Full frame 16.65s to
13.42s, roll 096 194s to 155s -- with every print byte for byte what it was, which
`tools/check-print.py` holds, and which is the only reason arithmetic this load-bearing
could be restructured in one sitting.

**Parallelism gives way as the frame gets faster.** Four at once is 130s against 155s
serial: 1.19x, where it was 1.5x. The machine's memory system saturates long before its
cores do, so more processes is the wrong lever at Full and fewer bytes is the right one.

What is left, and what each is worth:

| | the shape of the gain | what it costs |
|---|---|---|
| the raw path's stages in mfilm's own widths | small -- the grain's int64 to int32 was 2% | nothing, if the C says so: byte-exact |
| the demosaic in float32 | it is 3.20s and float64, so maybe a third | the print moves, and the dE2000 to Darkrooms decides |
| a compiled kernel for the grain and the table | 5.9s between them, all of it memory traffic | numba or Cython: a dependency |

### Why not PyPy

Asked and checked on 2026-11-26, and ruled out -- not on speed but on dependencies.
Read off PyPI's own index by `tools/check-pypy.py`:

| dependency | installable on PyPy? |
|---|---|
| numpy 2.4.6 | yes, a PyPy wheel of this exact version |
| PySide6 | yes, but 6.5.2, against the 6.12.0 we run |
| Pillow, tifffile | yes, tifffile being pure Python |
| **rawpy** | **no wheel, and no pure-Python fallback** |
| numba, for contrast | no -- but it is a CPython JIT, and CPython is what we have |

The blocker is one dependency, rawpy, which is libraw, and every develop begins by
decoding a CR2. The performance case does not survive the second look either: PyPy's JIT
compiles *Python* loops, and the only one left in the hot path is `_gather`'s grid walk
at 0.04s of a 13.4s frame, as measured above. The other 99.7% is inside numpy's C
ufuncs, where a JIT does not go and where PyPy would be paying cpyext on every call to
get there. And what the machine is waiting on is memory traffic, which no interpreter
removes.

Where the instinct is right: the technique that *would* help is a kernel that keeps the
taps in registers instead of materialising them, which is exactly what a JIT does for
scalar code. That is not reachable through numpy under PyPy -- the intermediates are made
inside numpy's C, below the JIT -- but it is reachable with numba or Cython, which run
beside Qt and rawpy on the interpreter we already have.
