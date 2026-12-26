<p align="center">
  <img src="filmlab/assets/logo.png" width="200" alt="FilmLab">
</p>

# FilmLab

**Develop the film your camera never had.**

FilmLab is an open-source desktop application that develops RAW photographs as a particular film
stock would have developed them. Not a filter: the frame is taken through the arithmetic of a real
emulsion — its curve, its colour, its grain, its halation — and comes out as the print that film
would have made.

## Why it exists

**Darkrooms is closed source, and this is my view of what it should do.**

A photograph stops where the tool stops. When the program is closed you cannot change the
arithmetic even when you believe it is wrong, you cannot choose the size or the sharpening or the
grain you want, and you cannot take the thing in a direction its authors did not plan for. Every
interesting question about a frame ends at somebody else's binary.

So I wrote this one from scratch. I have control over the code, it processes exactly as I want it
to, and I can develop it in whatever direction it needs to go. That is the whole reason it exists.

The camera side of digital film is open — the camera application that makes these negatives is
GPL-2.0 — and the development side was not. FilmLab closes that asymmetry from the other end: no
account, no subscription, no upload, every pixel of the frame, on your own machine.

## What it does

Point it at a folder of photographs and it works the rest out for itself.

- **It reads the camera's own roll records.** Each roll log names the stock that was in the camera
  and the exposure number of every frame, so a folder of RAW files becomes a set of rolls rather
  than a pile of images.
- **It picks up the frames a roll's log does not name.** A roll shot past the end of its own log
  leaves files that no `ROLL_*.TXT` lists; they lie after that roll's last frame and before the
  next roll's first, so they develop as that roll -- its film, its rating, its folder. On by
  default; `--no-infer` leaves them loose.
- **It develops each roll with that stock.** Sixty-eight emulsions, from Kodachrome 25 to T-MAX
  P3200, each with its own curve, colour, grain and glow.
- **It develops a roll the way it was rated.** A push or a pull is read from the roll's own log --
  the line the camera writes beside the film and the exposures -- and carried to the print: the
  shadows come down, the grain doubles at one stop and triples at two, and a highlight does not
  move at all. [docs/engine.md](docs/engine.md) has the arithmetic and the measurements.
- **Auto levels, off unless asked for.** A print's whites sit at the film's own ceiling, and a flat
  subject sits in half the range. `--stretch` (or **Auto levels** in the develop panel) takes the
  print's own black and white points to the full range, as a printer would; with it off the print
  is byte for byte what it was.
- **It checks a rating rather than trusting it.** Because the camera's ISO moves with the rating,
  the frames' own tags say what they were shot at — so a roll's log can be held against them. And
  where a maker publishes how far a stock will go, a rating past that chart is named, with the
  sheet it came from.
- **Full resolution, one to one.** Every pixel of the frame — 5472 × 3648 from an EOS 6D — plus the
  smaller sizes the camera itself draws.
- **It keeps the camera's data on every print** — make and model, the date to the
  sub-second, shutter, aperture, ISO and the lens — and the film itself, by name, by key,
  and with the roll's push or pull, in the comment and in the tags. A print opened a year later still says what made
  it and what it was made of.
- **It prints a contact sheet** and writes the record of what it developed beside the prints, so
  the folder describes itself a year later.
- **It keeps the film supply on the card.** The camera's Ultra mode will load only the film the
  card names, and each can once. FilmLab writes that list, reads back what the camera has
  spent, forgets the spend when you refill, and takes the supply off a card again.
- **It shows you the work as it happens**, frame by frame, in a darkroom: a drying line of strips,
  a print rising in the tray, a clock counting frames.

![Waiting for your camera](docs/screens/waiting.png)

*Switch the camera on and plug it in, or open a folder of frames. It reads either.*

![Choosing what to develop](docs/screens/choosing.png)

*One stock for every roll, one size for every frame, and how much is about to be developed.*

![The darkroom](docs/screens/darkroom.png)

*The darkroom, mid-roll: a print rising in the tray, the finished strips hung on the line, twenty
frames at a time.*

![The prints](docs/screens/prints.png)

*Lights on. The contact sheet the run wrote, and the folder it wrote it in.*

![The shelf of films](docs/screens/emulsions.png)

*Sixty-eight emulsions, from Kodachrome 25 to T-MAX P3200. Every roll is developed with
the one you give it.*

## Your camera's own noise

A sensor adds noise and how much depends on the camera and the ISO, so a 5D and a 6D at the same
ISO do not start from the same place — and the finer the film, the more of that difference reaches
the print. FilmLab removes the chroma half of it, because film's own grain is grey by construction
and chromatic texture in a colour print can only be the camera's. The luma half it leaves alone:
luma texture is what grain is.

Nothing is guessed for a camera nobody has measured. One command measures yours:

```bash
filmlab --calibrate ~/Pictures/calibration   # a plain surface, one frame per ISO
filmlab --bodies                             # what is measured, and what it implies
```

The app asks the same thing itself: load the rolls to process and a camera it has not measured
gets a warning with **Ignore, and develop anyway** and **Calibrate this camera…** — the second
opens a screen that explains the shoot, takes your frames and measures them. Either way nothing
is guessed. With no profile there is no denoise at all, and the prints are byte for byte the
arithmetic they were. [docs/calibration.md](docs/calibration.md) has the measurements, the
trade-off behind the reach it uses, and what is still not done.


The engine is not a look-alike fitted by eye. It is a transcription of the arithmetic of
[mfilm](https://github.com/HNGSeries/mfilm-canon-film-simulation) — the camera application that
turns a Canon running Magic Lantern into a film camera — carried across a measured corpus and
checked byte for byte against mfilm's own prints, and against the prints of Darkrooms itself over
whole rolls and several stocks. Where a byte differs it is because two floating-point paths
legitimately differ, and the check says which value is the exact one.

## Getting it

**Windows** — a portable build, no installer and no Python. Unzip and run `filmlab.exe`.
`packaging/` and [WINDOWS.md](WINDOWS.md) are how the build is assembled; the executable is a
frozen copy of this repository at a given commit.

**Linux and macOS** — Python 3.11 and Qt:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e .
filmlab --develop frame.CR2 --film portra400 --print full --out print.jpg
```

`filmlab --films` lists the stocks, their keys and what each is balanced for.

## Documentation

| | |
|---|---|
| [CHANGELOG.md](CHANGELOG.md) | version by version, what a release adds |
| [docs/engine.md](docs/engine.md) | what the engine computes, size by size |
| [docs/verification.md](docs/verification.md) | how the prints and the tables are checked, and what each check may decide |
| [docs/speed.md](docs/speed.md) | where a develop's time goes, and why not PyPy |
| [docs/development.md](docs/development.md) | layout, running it, where it stands |
| [docs/calibration.md](docs/calibration.md) | the camera's own noise, and the one command that measures yours |
| [WINDOWS.md](WINDOWS.md) | building the executable on Windows |

## Licence

GPL-2.0-or-later, as mfilm is. The film stocks it can develop, and the arithmetic underneath them,
are mfilm's and remain mfilm's.