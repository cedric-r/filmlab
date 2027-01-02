# Changelog

What each version adds, and what it changes. FilmLab follows
[semantic versioning](https://semver.org/): **major** when a print an older version wrote
would come out different, or a documented interface breaks; **minor** for a feature;
**patch** for a fix. A release is tagged `v<version>`, and its Windows build is attached
to it.

## Unreleased

- **The print comes up out of the developer.** A frame's print now lands in the tray as the
  blank sheet — solid safelight red — and rises to the whole picture over 1.4 seconds
  (`PRINT_COME_UP`), starting over with each new print. It used to appear whole, at once.

## 0.1.0 — 2026-12-26

The first public release.

### The engine

- **68 film stocks** — the tables the card ships, inside the package — each with its own
  curve, colour, grain and halation.
- **The arithmetic is mfilm's**, transcribed from `fos_dev.c` of the fork
  `cedric-r/mfilm-canon-film-simulation` (`darkroom-grain-size` @ `04353b9`), float32
  throughout, and checked byte for byte against mfilm's own dumps and prints.
- **Four print sizes**: Small (720 × 480, the camera's screen print), Medium (bin 3),
  Large (bin 2, mfilm's biggest) and Full (1:1 with the sensor, 5472 × 3648 on an EOS 6D),
  Full through a Malvar–He–Cutler demosaic.
- **Our own CR2 parser**: the sensor's picture area, masked columns and Canon's white
  balance from the maker note.
- **Push and pull** from the roll's own record: the toe and the grain (×2 at +1 stop, ×3 at
  +2). No push is the identity, byte for byte.
- **The camera's chroma noise removed** for a body that has been measured, luma left alone;
  one profile per body, stored relative to the picture's own level.
- **Auto levels** (`--stretch`), off by default: the print's own black and white points to 0
  and 255, gain capped at 4×, measured once on the 720 × 480 screen print so every size is
  cut by the same numbers.
- **A print carries the camera's own EXIF**, and the film (name, key and rating) in
  `UserComment` and `XPKeywords`. A contact sheet and a record of what was developed are
  written beside the prints.

### The application

- **Connect → Film rolls → Develop (a panel) → Developing → Lights on**, plus
  **Choose a film**, the film supply on a card, and the noise library.
- **Rolls from a folder** of RAW files, read from the camera's own `ROLL_*.TXT` records.
  Frames past a roll's last listed frame belong to that roll (on; `--no-infer` turns it
  off).
- **The film supply screen** writes the card's `ML/FILMSUP.TXT` and reads back what the
  camera spent (`ML/FILMSUP.USE`).
- **`filmlab --version`** says which version this is; the window title carries it too.
- **A camera with no noise profile gets a warning** with *Ignore* and *Calibrate*; the
  calibration screen measures the body from a plain surface shot once per ISO.

### Windows

- `filmlab-0.1.0-windows-x64.zip` on the releases page — the same build the site serves
  as `filmlab-windows-x64.zip` — a frozen PyInstaller build (Python 3.10.6, PySide6
  6.12.0). No installer and no Python needed: unzip it and run `filmlab.exe`, with
  `READ-ME.txt` beside it.

### Checks

`tools/smoke.py` runs what must stay true before a commit: the raw path, the table lookup,
the 68 tables, the reading against mfilm's devtest, the byte-exact print pins at every
size, the exposure ladder, push and pull, auto levels, frame inference, the card's supply
files, EXIF on the print, the calibration, and the window's controls.

### Known limitations

- The camera is not opened over the cable: a card in a reader, or a folder, is the way in.
- One body's noise (EOS 6D) has been measured; any other body is offered the calibration.
- The pull's grain factor (×0.5) has no published source and is labelled an assumption.
- Canon's per-frame vignetting model in the CR2 maker note is decoded but not used.
- The Develop panel's layout is cramped on narrow windows.
