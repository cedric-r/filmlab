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

Early. The design system, the shell and the first two screens are real; the
engine is being ported against mfilm's own.

- [x] design system (`filmlab/theme.py`) — Darkrooms' palette, type and rules
- [x] the shell: header, routes, a screen stack
- [x] **Connect** and **Film rolls**
- [ ] **Develop**, **Developing**, **Lights on**, **Choose a film**
- [ ] the engine (`filmlab/engine`) — mfilm's arithmetic, developed at full size

## The engine

**mfilm's arithmetic, at full size.** The pipeline is the ten steps written
down in mfilm's `ml-dev/DEVELOPING.md` and implemented in
`ml-dev/filmos/fos_dev.c`: black/white level → the frame's own white balance →
where the frame clips → camera colour to linear sRGB → the scanner's exposure →
the vignette → halation → the film's colour table → grain → the file.

Two deliberate choices, both Cedric's:

- **mfilm's engine, not latent's.** `~/workspace/filmbag` (latent) has its own
  fitted look; it is not used here. The point is to be compatible with
  Darkrooms, and mfilm writes its own arithmetic down precisely so that other
  implementations can match it.
- **Full size.** mfilm's camera can only draw its largest print — *Large*, half
  the sensor each way (2592×1728 on an 18 MP frame). Darkrooms' *Full size* is
  every pixel of the RAW, 5184×3456, and that is what this develops. The
  stages are unchanged; only the enlargement factor is 1 instead of 2.

## Tracking mfilm

**The reference is Cedric's fork, `cedric-r/mfilm-canon-film-simulation`, not
upstream `HNGSeries`.** Upstream *deletes* the branches the develop work lives
on; the fork still holds them, while both `main`s are the same commit and every
shared branch matches. The fork is therefore strictly the more complete of the
two for this purpose. It is added as a remote named `mfilm`, for reading.

The engine is checked against mfilm's **own developer**, built from its source —
never against a written description of it. `tools/mfilm-reference.py` pins one
commit, builds that mfilm's `devtest`, regenerates the reference corpus into
`verification/`, and records the hashes:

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

Every screen renders headless, and the engine reference still matches its pin.
Run it before a commit; there is no test framework here yet and this is not
trying to become one.

### What the engine must satisfy

- the 68 film colour tables come out **byte-for-byte** equal to the ones
  `devtest -T` writes (`LOOKnn.LUT`: `"FOL1"` + uint32 look-hash + 33³ × 3 bytes,
  indexed by Cineon code, 107,819 bytes each);
- a developed frame matches the oracle's in **dE2000 on a 30 × 20 block
  reduction** — mfilm's own check, *mean ≤ 1, worst block ≤ 3*.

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
| `filmlab/theme.py` | the design system: Darkrooms' palette, type and rules |
| `filmlab/widgets/` | the drawn parts — canisters, filmstrips, the camera, the tick |
| `filmlab/screens/` | one module per screen |
| `filmlab/model.py` | what the screens show |
| `filmlab/demo.py` | made-up rolls, for the screens with no card present |
| `tools/` | the reference tracker and the checks |
| `verification/` | mfilm's own output, kept as the oracle |

## Licence

GPL-2.0-or-later, matching the camera side it talks to. The film colour tables
adapt Pat David's (CC BY-SA 4.0) and spektrafilm's (CC BY-SA 4.0); neither is
GPL. See mfilm's `THIRD_PARTY.md`.
