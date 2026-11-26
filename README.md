# filmlab

A desktop developer for film-camera rolls, built from scratch to be compatible
with **Darkrooms** — the closed-source desktop half of
[M-Film](https://github.com/HNGSeries/mfilm-canon-film-simulation) — but open,
and ours to extend.

M-Film turns a Canon that runs Magic Lantern into a film camera: you load a can
from a shelf of 68 stocks, shoot the roll without seeing it, then develop it.
The camera develops a roll itself, slowly; Darkrooms does it on the computer,
fast. **This is that program, written from scratch.**

## Status

The **engine works, at every size, and is checked against mfilm's own** end to
end. The screens are built but still show made-up rolls: the engine is not yet
wired to them.

- [x] design system (`filmlab/theme.py`) — Darkrooms' palette, type and rules
- [x] the shell, and **Connect** and **Film rolls**
- [x] **the raw path** — identical to mfilm's own dumps, every pixel
- [x] **the colour** — the tables the card ships, and the look model behind them
- [x] **the stages** — exposure, vignette, halation, table, grain, the file
- [x] **all four sizes**: Small, Medium and Large matched to mfilm's own prints,
      and Full at one to one from the RAW
- [x] **a command line** that develops a RAW at any of the four
- [ ] **the demosaic** — Full's sampling, the one number here with no mfilm behind it
- [ ] **Develop**, **Developing**, **Lights on**, **Choose a film**, wired to the engine
- [ ] **mfilm's print palette** — for an exact Small, and for the card's own `.FOP`

## The sizes

```sh
filmlab --develop frame.CR2 --film portra400 --print full --tables ~/card/ML/DARKROOM
```

| | on the 18 MP sample | what it is |
|---|---|---|
| **Small** | 720 × 480 | the camera's own screen print, `FOS_SIZE_S` |
| **Medium** | 1728 × 1152 | a third of the sensor each way, `FOS_SIZE_M` |
| **Large** | 2592 × 1728 | half of it, `FOS_SIZE_L` — mfilm's biggest, and Darkrooms' smallest |
| **Full** | 5184 × 3456 | one to one, every pixel of the RAW — Darkrooms' "Full", which the camera cannot draw at all |

The camera always draws the screen print, and optionally one bigger one; Darkrooms
draws between half the sensor and all of it. filmlab draws all four.

**Which of the two programs each size is held to:**

| size | the reference | why |
|---|---|---|
| **Small** | mfilm, as an indication | Darkrooms does not develop at 720×480 at all — that print is algorithmic, and its code is in the fork. mfilm is the only program that makes one, and even so it is a reading and not a reference, because mfilm may itself change |
| Medium | mfilm, as an indication | no program that is to be matched draws this size |
| **Large** | **Darkrooms** | both programs draw this size, so the desktop's print is the one to match |
| **Full** | **Darkrooms** | only Darkrooms can produce it |

The camera drifts a little from the desktop, for its own reasons — memory and
developing time — and at the two sizes both can draw, the desktop is the one to
match. It is worth knowing exactly how far apart the two are, because it is the
whole of the number in the `check-darkrooms.py` row above: **filmlab reproduces
mfilm to a tenth of a unit at every size**, and sits as far from Darkrooms as
mfilm's own darkroom does (0.616 against 0.618 at half, 0.638 at full).

**So matching Darkrooms at Large and Full is the work still to do.** It means
porting the *softening* stage Darkrooms has between its exposure and its vignette
— which mfilm's own specification does not name — and re-checking the black level,
since Darkrooms reads raw through LibRaw where mfilm and filmlab decode the CR2
themselves. `mfilm-vs-darkrooms.md` is the write-up of what that difference is
made of; it is kept out of this repository because Darkrooms is closed source.

## The engine

**mfilm's arithmetic.** The pipeline is the ten steps written down in mfilm's
`ml-dev/DEVELOPING.md` and implemented in `ml-dev/filmos/fos_dev.c`:

    1  the black level, from the masked columns left of the picture
    2  the frame's own white balance, from Canon's maker note
    3  where this frame clips, from its own blown samples
    4  camera colour to linear sRGB
    5  the scanner's exposure: the frame keyed to 0.11, plus the stock's offset
    6  the vignette
    7  halation: the highlights' glow, gathered on a quarter-size grid
    8  the film's colour table, tetrahedral
    9  grain: a draw at every print pixel, spread into the stock's clumps
    10 the file: JPEG, quality 92, 4:2:0

It is mfilm's engine and not latent's on purpose: `~/workspace/filmbag` (latent)
has its own fitted look, and the point here is to be compatible with Darkrooms.
mfilm writes its arithmetic down precisely so that other implementations *can*
match it, and it does: the numbers above are mfilm's own.

Everything is **float32**, because mfilm works in `float`. This is not fussiness —
computing the look model's hue sigma in double and rounding once moved a byte of
a table.

### Small, Medium and Large are mfilm's, and are checked against mfilm's own

Each is developed here and against mfilm's own developer on mfilm's own sample
frame, at mfilm's own size — the screen's 720 × 480 print, a third of the sensor
each way, half of it. By `DEVELOPING.md`'s own measure, mean and worst block
dE2000 over 30 × 20 blocks of light, against its own limit of **1 and 3**:

| | mean | worst block |
|---|---|---|
| Small | 0.274 | 2.955 |
| Medium | **0.099** | 0.451 |
| Large | **0.053** | 0.395 |

Small's residual is not the arithmetic's: mfilm writes the screen's print only
into its own palette of 240 colours, and 240 colours cannot carry a photograph's
gradients. (Porting that palette is on the list above, and it is also what the
card's own `.FOP` prints need.)

### Full is ours

![Full at one to one against Large](docs/full-vs-large.png)

*Left, Full at one to one; right, Large brought up to the same size. Same frame,
same film, same scale.*

mfilm's camera cannot draw below two by two, and its comment says why: at two by
two a print pixel holds "one of red, two of green, one of blue … nothing to
interpolate". At **one to one** a site holds one sample of one colour and the
other two are empty, so Full needs a **demosaic** in front of the stages — a
change to the *sampling*, not to the developing.

That makes Full the one place in the engine with no mfilm to be right against, so
the choice is ours and `develop._demosaic` says so. It is **Malvar, He and
Cutler's linear filters** (ICASSP 2004, Table 1), the published table rather than
an approximation of it: the green of a red or blue site from one 5 × 5, and the
red and blue of the sites that have neither from the 5 × 5 that turns on whether
the site's row is a red one or a blue one. The picture area's own edge stands in
for what is off it, which is the rule mfilm's own glow uses.

Because it is linear and in front of the stages, it changes nothing else: the
exposure, the vignette, the glow, the table and the grain are the same code at
every size. And because it is ours, it is checked the only way it can be — Full
against Large, both reduced to the same blocks, against **mfilm's own figures
between its sizes** (Large against Medium is 0.34 and 1.67 there, Large against
Small 0.62 and 3.16, and "a mean under about 0.3 cannot be asked of two pictures
of different sizes"). Full against Large comes to **0.376 and 1.935**, between
mfilm's own two — so what is left is the enlargement, not a demosaic gone wrong.
A demosaic that interpolated the wrong channels, or had red and blue the wrong way
round, would not come near that.

**Full's reference is Darkrooms itself.** Full size is the one size only
Darkrooms produces — and the 5472×3648 print of the photographer's own frame is
Darkrooms'. Ours agrees with it at dE2000 **mean 0.638, worst block 1.722** —
inside mfilm's limit of 1 and 3, and reproducible frame to frame (0.638, 0.634).

**And that number is not filmlab's.** Developing the same frame at *half* size
settles it, because there both programs have a print of their own:

| half size, 2736×1824, one frame | mean | worst |
|---|---|---|
| ours against **mfilm's** own darkroom | **0.097** | 0.476 |
| ours against **Darkrooms** | 0.616 | 1.419 |
| **mfilm's** own darkroom against **Darkrooms** — no filmlab in it at all | 0.618 | 1.392 |
| *and at full size*, ours against Darkrooms | 0.638 | 1.722 |

Ours is a tenth of a unit from mfilm, and **as far from Darkrooms as mfilm is**.
The distance to Darkrooms is the two reference programs' own difference — and it
is the same at both sizes (0.616 at half, 0.638 at full), so **nothing here is
specific to full size** and the demosaic is not implicated at all.

Darkrooms' own changelog reaches for the same thing from the other side — "a roll
comes out the same colour here and in the camera" — so the two are aiming at each
other and landing 0.62 apart. filmlab sits on mfilm's side of that, which is where
the arithmetic it is built from lives: it reproduces the camera's darkroom to a
tenth of a unit at every size the camera can draw, and is 0.64 from the desktop's,
which is exactly as close as the desktop gets to the camera.

### Two table sets, and they are not the same colour

mfilm has a table **mixed from each film's look**, and the tables the card
**actually ships**, baked from `.cube` files. **63 of the 68 films take their
colour from the baked table**, so for all but five the look-mixed one is a
different picture. filmlab develops with the shipped set and falls back to mixing
from the look, which is what the camera does the first time it meets a film whose
table is not on the card. The shipped tables come from mfilm's release asset,
checked against its own `SHA256SUMS`.

That distinction cost a day: the oracle was first built with `FOS_MIX=1` — the
look-mixed tables — so the engine and the oracle were developing *different
films*, and no amount of arithmetic would close the gap.

## What is built

| | |
|---|---|
| `engine/raw.py` | the CR2's own geometry: the picture area, the masked columns and Canon's white balance, parsed from the TIFF rather than taken from a library |
| `engine/frame.py` | steps 1–4, on the print grid — a print pixel is the mean of the samples that fall in it |
| `engine/cineon.py` | Cineon code, the density of a film scan — the table's index |
| `engine/look.py` | `fos_film_color`: the logistic curve, the saturation move, the selective hue shifts; the look as mfilm packs it, with its hash |
| `engine/table.py` | the 33³ table, the `FOL1` file, the tetrahedral lookup, and the 68 the card ships |
| `engine/develop.py` | steps 5–9 and the file, at all four sizes, and Full's demosaic |
| `engine/measure.py` | sRGB to Lab and plain dE2000 — mfilm's own way of comparing two prints |
| `engine/stocks.json` | the 68 films, **imported from mfilm**, not retyped |
| `command.py` | the command line: `--films`, and `--develop` at any size |

## How it is checked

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

## Speed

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

## Tracking mfilm

**The reference is Cedric's fork, `cedric-r/mfilm-canon-film-simulation`, not
upstream `HNGSeries`.** Upstream *deletes* the branches the develop work lives
on; the fork still holds them, while both `main`s are the same commit and every
shared branch matches. The tables come from upstream's release, because that is
where releases are published. The fork is a remote named `mfilm`, **fetch-only** —
push is wired to a dead URL so a mistake is loud rather than damaging.

```sh
tools/mfilm-reference.py status   # has the branch moved since we pinned it?
tools/mfilm-reference.py sync     # fetch, build, download, remake the corpus
tools/mfilm-reference.py verify   # is what is on disk what we pinned?
```

## Running

```sh
python3 -m venv .venv
./.venv/bin/pip install -e .
./.venv/bin/filmlab
```

```sh
./.venv/bin/filmlab --films                            # the 68 stocks, their keys and names
./.venv/bin/filmlab --develop frame.CR2 --film hp5 --print medium --out print.jpg
./.venv/bin/filmlab --demo                             # made-up rolls, for the screens
./.venv/bin/filmlab --shot out.png --screen rolls      # render a screen to a PNG, headless
```

## Layout

| | |
|---|---|
| `filmlab/engine/` | the develop engine — mfilm's arithmetic, and Full's demosaic |
| `filmlab/theme.py` | the design system: Darkrooms' palette, type and rules |
| `filmlab/widgets/`, `screens/` | the drawn parts, and one module per screen |
| `filmlab/cli.py`, `command.py`, `app.py` | the entry point, the command line, the window |
| `tools/` | the reference tracker, the importer and the checks |
| `verification/` | mfilm's own output, kept as the oracle |

## Licence

GPL-2.0-or-later, matching the camera side it talks to. The film colour tables
adapt Pat David's (CC BY-SA 4.0) and spektrafilm's (CC BY-SA 4.0); neither is
GPL. See mfilm's `THIRD_PARTY.md`.
