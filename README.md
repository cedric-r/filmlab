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

The **engine works and is checked against mfilm's own, end to end**. The screens
are built but still show made-up rolls: the engine is not wired to them yet.

- [x] design system (`filmlab/theme.py`) — Darkrooms' palette, type and rules
- [x] the shell, and **Connect** and **Film rolls**
- [x] **the raw path** — identical to mfilm's own dumps, every pixel
- [x] **the colour** — the tables the card ships, and the look model behind them
- [x] **the stages** — exposure, vignette, halation, table, grain, the file
- [x] **the developed print is mfilm's picture**: dE2000 mean 0.045, worst block
      0.174, against mfilm's own limit of 1 and 3
- [ ] **full size** — every pixel of the RAW, which needs a demosaic (below)
- [ ] **Develop**, **Developing**, **Lights on**, **Choose a film**
- [ ] the engine wired to the screens, and a CLI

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

### Two table sets, and they are not the same colour

mfilm has a table **mixed from each film's look**, and the tables the card
**actually ships**, baked from `.cube` files. **63 of the 68 films take their
colour from the baked table**, so for all but five the look-mixed one is a
different picture. filmlab develops with the shipped set and falls back to
mixing from the look, which is what the camera does the first time it meets a
film whose table is not on the card. The shipped tables come from mfilm's release
asset, checked against its own `SHA256SUMS`.

That distinction cost a day: the oracle was first built with `FOS_MIX=1` — the
look-mixed tables — so the engine and the oracle were developing *different
films*, and no amount of arithmetic would close the gap.

### Full size needs a demosaic

mfilm's camera can only draw **Large** — its pixels two by two, 2592×1728 on an
18 MP frame — or Medium, three by three. That is not a memory limit but the
design: at two by two a print pixel holds one red, two greens and a blue, and the
stages need no interpolation at all ("nothing to interpolate").

At **one to one — every pixel of the RAW, Darkrooms' *Full size*** — a print
pixel holds a single sample of a single colour, and the other two channels are
empty. mfilm stops at 2 for exactly this reason. So full size is not a flag on
these stages: it needs a **demosaic** in front of them — a change to the
*sampling*, not to the developing, and one where Darkrooms' own choice is not
observable from outside. `Develop.picture(level)` takes the level, and level 1
refuses until that decision is made.

## What is built

| | |
|---|---|
| `engine/raw.py` | the CR2's own geometry: the picture area, the masked columns and Canon's white balance, parsed from the TIFF rather than taken from a library |
| `engine/frame.py` | steps 1–4, on the print grid — a print pixel is the mean of the samples that fall in it |
| `engine/cineon.py` | Cineon code, the density of a film scan — the table's index |
| `engine/look.py` | `fos_film_color`: the logistic curve, the saturation move, the selective hue shifts; the look as mfilm packs it, with its hash |
| `engine/table.py` | the 33³ table, the `FOL1` file, the tetrahedral lookup, and the 68 the card ships |
| `engine/develop.py` | steps 5–9, and the file |
| `engine/measure.py` | sRGB to Lab and plain dE2000 — mfilm's own way of comparing two prints |
| `engine/stocks.json` | the 68 films, **imported from mfilm**, not retyped |

## How it is checked

Against mfilm's own developer, never against a description of it.
`tools/mfilm-reference.py` pins one commit, builds that mfilm's `devtest`, and
keeps what it writes in `verification/`. Every check is **exact where exactness
is possible**, and says what is left over when it is not.

| check | what |
|---|---|
| `check-raw.py` | steps 1–4 against mfilm's own `FOS_DUMP_LIN` and `FOS_DUMP_CUT` — the 720×480 linear picture and the clip mask. **Identical, every pixel** |
| `check-lookup.py` | the tetrahedral lookup against a transliteration of `lut_apply()` — 20,000 positions, and the grid points exactly. It found a wrong corner weight that made every print whose blue was darkest too cool |
| `check-tables.py` | the 68 look-mixed tables, **byte for byte** (one byte in 737,152 is a float32 knife-edge where an independent float64 evaluation shows ours is the exact answer); and the 68 shipped tables' hashes against the looks we imported |
| `check-develop.py` | the developed print against mfilm's, at Large — **dE2000 mean 0.045, worst block 0.174**, inside mfilm's limit of 1 and 3 |

```sh
./.venv/bin/python tools/smoke.py     # all of it, ~15 s
```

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

Development flags:

```sh
./.venv/bin/filmlab --demo                          # made-up rolls, for the screens
./.venv/bin/filmlab --shot out.png --screen rolls   # render a screen to a PNG, headless
```

## Layout

| | |
|---|---|
| `filmlab/engine/` | the develop engine — mfilm's arithmetic |
| `filmlab/theme.py` | the design system: Darkrooms' palette, type and rules |
| `filmlab/widgets/` | the drawn parts — canisters, filmstrips, the camera, the tick |
| `filmlab/screens/` | one module per screen |
| `filmlab/model.py`, `demo.py` | what the screens show, and made-up rolls |
| `tools/` | the reference tracker, the importer and the checks |
| `verification/` | mfilm's own output, kept as the oracle |

## Licence

GPL-2.0-or-later, matching the camera side it talks to. The film colour tables
adapt Pat David's (CC BY-SA 4.0) and spektrafilm's (CC BY-SA 4.0); neither is
GPL. See mfilm's `THIRD_PARTY.md`.
