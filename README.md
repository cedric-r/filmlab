# filmlab

A desktop developer for film-camera rolls, built from scratch to be compatible
with **Darkrooms** — the closed-source desktop half of
[M-Film](https://github.com/HNGSeries/mfilm-canon-film-simulation) — but open,
and ours to extend.

M-Film turns a Canon that runs Magic Lantern into a film camera: you load a can
from a shelf of 68 stocks, shoot the roll without seeing it, then develop it.
The camera can develop a roll itself, slowly; Darkrooms does it on the computer,
fast. **This is that program, written from scratch.**

## Status

Early. The shell and the first two screens are real; the rest are stubs.

- [x] design system (`filmlab/theme.py`) — Darkrooms' palette, type and rules
- [x] the shell: header, routes, a screen stack
- [x] **Connect** — waiting for a camera, or open a folder
- [x] **Film rolls** — the source rail, roll cards, selection, tabs
- [ ] **Develop** — the right-hand settings panel
- [ ] **Developing** — the safelight, the line, the step readout
- [ ] **Lights on** — contact sheets and the developed rolls
- [ ] **Choose a film** — the picker
- [ ] the engine: read a card, develop a frame

## Running

```sh
python3 -m venv .venv
./.venv/bin/pip install -e .
./.venv/bin/filmlab
```

Development flags:

```sh
./.venv/bin/filmlab --demo                 # made-up rolls, so the screens have something
./.venv/bin/filmlab --shot out.png --screen rolls   # render a screen to a PNG, headless
```

## Engine

The develop pipeline is not written here. It lives in `latent`
(`~/workspace/filmbag`, `github.com/cedric-r/latent`) and is adopted through
`filmlab/engine.py`, so there is one implementation of the arithmetic and the
GUI is only a face on it.

## Licence

GPL-2.0-or-later, matching the camera side it talks to.
