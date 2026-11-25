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

Early, but the colour is right. The design system, the shell and the first two
screens are real, and the engine's colour half is built and checked against
mfilm's own.

- [x] design system (`filmlab/theme.py`) — Darkrooms' palette, type and rules
- [x] the shell: header, routes, a screen stack
- [x] **Connect** and **Film rolls**
- [x] **the engine's colour**: Cineon, the look model, and the 33³ table —
      **68/68 films byte-for-byte against mfilm's own** — and the 68 tables the
      card actually ships, read, hash-checked and ready to develop with
- [x] **the raw path**: the black level, the frame's own white balance, where
      the frame clips, and camera colour to linear sRGB — **identical to mfilm's
      own dumps, every pixel of the 720 × 480 grid**
- [ ] the rest of the stages at full size: the scanner's exposure, the vignette,
      halation, the film's table, grain, and the file
- [ ] **Develop**, **Developing**, **Lights on**, **Choose a film**

## The engine

**mfilm's arithmetic, at full size.** The pipeline is the ten steps written down
in mfilm's `ml-dev/DEVELOPING.md` and implemented in `ml-dev/filmos/fos_dev.c`:
black/white level → the frame's own white balance → where the frame clips →
camera colour to linear sRGB → the scanner's exposure → the vignette → halation
→ the film's colour table → grain → the file.

Two deliberate choices, both Cedric's:

- **mfilm's engine, not latent's.** `~/workspace/filmbag` (latent) has its own
  fitted look; it is not used here. The point is to be compatible with
  Darkrooms, and mfilm writes its own arithmetic down precisely so that other
  implementations can match it.
- **Full size.** mfilm's camera can only draw its largest print — *Large*, half
  the sensor each way (2592×1728 on an 18 MP frame). Darkrooms' *Full size* is
  every pixel of the RAW, 5184×3456, and that is what this develops. The
  stages are unchanged; only the enlargement factor is 1 instead of 2.

Everything is **float32**, because mfilm works in `float`. This is not
fussiness: the look model's hue sigma came out one ulp different when computed
in double and rounded once, and that single ulp moved a byte of a table.

**Two table sets, and they are not the same colour.** mfilm has a table mixed
from each film's look, and the tables the card actually ships, baked from
`.cube` files. **63 of the 68 films take their colour from the baked table**, so
for all but five the look-mixed one is a different picture. filmlab develops
with the shipped set and falls back to mixing from the look, which is what the
camera does the first time it meets a film whose table is not on the card. The
shipped tables come from mfilm's release asset, checked against its own
`SHA256SUMS`; the arithmetic comes from the pinned branch.

### What is built

| | |
|---|---|
| `engine/raw.py` | the CR2's own geometry: the picture area, the masked columns and Canon's white balance, parsed from the TIFF rather than taken from a library |
| `engine/frame.py` | steps 1–4: black level, the frame's own balance, where it clips, and camera colour to linear sRGB — on the print grid, a print pixel the mean of the samples that fall in it |
| `engine/cineon.py` | Cineon code, the density of a film scan — the table's index |
| `engine/look.py` | `fos_film_color`: the logistic curve, the saturation move, the selective hue shifts; and the look as mfilm packs it, with its hash |
| `engine/table.py` | the 33³ table, the `FOL1` file, and the tetrahedral lookup |
| `engine/stocks.json` | the 68 films, **imported from mfilm**, not retyped (`tools/import-stocks.py`) |
| `engine/table.py` `Shipment` | the 68 tables the card ships, by film key, each checked against its look's hash; falls back to mixing when a table is missing |

### How it is checked

Against mfilm's own developer, never against a description of it. `tools/mfilm-reference.py`
pins one commit, builds that mfilm's `devtest`, and keeps its output in
`verification/`.

- **the raw path**, against mfilm's own `FOS_DUMP_LIN` and `FOS_DUMP_CUT`:
  720 × 480 of three int32 (scene-linear sRGB, before the scanner and the film)
  and a byte a pixel of where a colour reached the frame's clip. **Identical,
  every pixel** — which is what makes the geometry, the black from the masked
  columns, the frame's own white balance, the clip and the matrix all right at
  once, and is why there is nothing left to interpret.
- **the film tables**, in two parts. Ours against the 68 look-mixed
  `LOOKnn.LUT`: **68/68 byte for byte**. The single difference in 737,152 is
  explained rather than tolerated — `tools/check-tables.py` recomputes that grid
  point in **float64**, a second implementation, and requires it to be a rounding
  knife-edge on which ours is the exact answer (`cinestill800t`, exact value
  12.0000000). And the 68 shipped tables' header hashes against the looks we
  imported: **68/68**, which is what proves `stocks.json` carries mfilm's own
  numbers rather than a retyping of them.
- **a developed frame**, next, by dE2000 on a 30 × 20 block reduction — mfilm's
  own check, *mean ≤ 1, worst block ≤ 3*.

## Tracking mfilm

**The reference is Cedric's fork, `cedric-r/mfilm-canon-film-simulation`, not
upstream `HNGSeries`.** Upstream *deletes* the branches the develop work lives
on; the fork still holds them, while both `main`s are the same commit and every
shared branch matches. The fork is therefore strictly the more complete of the
two for this purpose. It is a remote named `mfilm`, **fetch-only** — push is
wired to a dead URL so a mistake is loud rather than damaging.

```sh
tools/mfilm-reference.py status   # has the branch moved since we pinned it?
tools/mfilm-reference.py sync     # fetch the pin, build devtest, remake the corpus
tools/mfilm-reference.py verify   # is the corpus the corpus we pinned?
```

`verification/reference.json` is the pin: repository, branch, commit, and the
sha256 of every artifact, the 68 tables included. Only the developed frame
(`portra400-large.jpg`) is committed besides it, because that one is worth
looking at; the rest is machine-only and `sync` rebuilds every byte of it.

## Checks

```sh
./.venv/bin/python tools/smoke.py
```

Every screen renders headless, every film's table still matches mfilm's, and the
reference is still the one we pinned. Run it before a commit; there is no test
framework here yet and this is not trying to become one.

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
| `filmlab/model.py` | what the screens show |
| `filmlab/demo.py` | made-up rolls, for the screens with no card present |
| `tools/` | the reference tracker, the importer and the checks (`check-raw.py`, `check-tables.py`, `smoke.py`) |
| `verification/` | mfilm's own output, kept as the oracle |

## Licence

GPL-2.0-or-later, matching the camera side it talks to. The film colour tables
adapt Pat David's (CC BY-SA 4.0) and spektrafilm's (CC BY-SA 4.0); neither is
GPL. See mfilm's `THIRD_PARTY.md`.
