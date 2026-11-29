# Working on filmlab

Where it stands, how to run it, how the tree is laid out.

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
./.venv/bin/filmlab --card /media/me/CANON            # a card's film supply, straight away
```

## Layout

| | |
|---|---|
| `filmlab/engine/` | the develop engine — mfilm's arithmetic, and Full's demosaic |
| `filmlab/theme.py` | the design system: Darkrooms' palette, type and rules |
| `filmlab/widgets/`, `screens/` | the drawn parts, and one module per screen |
| `filmlab/supply.py` | the card's `ML/FILMSUP.TXT` and `ML/FILMSUP.USE`, read as the camera reads them |
| `filmlab/cli.py`, `command.py`, `app.py` | the entry point, the command line, the window |
| `tools/` | the reference tracker, the importer and the checks |
| `verification/` | mfilm's own output, kept as the oracle |
