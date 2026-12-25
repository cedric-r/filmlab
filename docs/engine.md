# The engine

What filmlab computes, size by size, and how it relates to mfilm and to Darkrooms.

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


## The camera's own noise, before the film

One stage is not mfilm's, and it is the only one: `engine/noise.py`'s `denoise_chroma`, which
takes the camera's chroma noise out of the exposed linear picture before the film's table and
before the grain. It is there because the measurements say the camera's noise reaches the print
otherwise, in proportion to how fine the film's own grain is (the ladder's growth in a print's
fine band: T-MAX P3200 ×1.51, APX 25 ×4.59, Kodachrome 25 ×8.52, against the sensor's own ×14–17).

Three things make it safe to have in an engine that is otherwise a transcription:

* it is **off unless the photographer has calibrated that camera**, and off means `lin` is
  returned itself, so the eight byte-exact print pins are unaffected;
* it **carries the luma through untouched** — the picture is split into a luma and two colour
  differences, the differences are smoothed, and the picture is rebuilt from the same luma, so
  brightness, contrast and texture cannot move;
* a **black-and-white stock never takes it**: a mono print is exactly 0.00 on both colour
  differences at every ISO, so there is nothing chromatic in it to clean.

The strength comes from the photographer's own measurement (`filmlab/bodies.py`, written by
`filmlab --calibrate`), and the reach is a property of this pipeline, fitted on the 6D against
Darkrooms' own prints — see [calibration.md](calibration.md) for the numbers and the trade-off.

## A push and a pull, from the roll's own line

A push is film rated above its box speed and developed longer; a pull is rated below and developed
shorter. M-Film's camera carries it per roll: `filmroll.push` is an index from 0 to 4 for minus two
to plus two stops, and on loading a roll the card's roll log gains a line `push = <stops>` beside
`film =` and `exposures =`, which the darkroom reads back with the roll. filmlab reads the same line
from the same log and carries it to the print, so a roll developed weeks later develops as it was
shot.

Two things happen to the print, and they are `fos_dev_push`'s own numbers:

* **the toe** -- a 3 x 256 table of print levels, `moved = toe * stops * 60 * (1 - v/255)^2` taken
  off the value and clamped. `toe` is 0.04 red, 0.03 green, 0.02 blue, and a monochrome stock uses
  the green figure on all three so its print stays neutral. The change falls away squared towards
  the top, so a highlight does not move at all.
* **the grain** -- its strength multiplied by `1 + 1.00 * stops` for a push and `1 + 0.5 * stops`
  for a pull: one stop doubles the grain, two triple it. That is Kodak's motion picture guidance on
  ECN-2, where push processing and underexposure give additive granularity increases of about 10 to
  12 units on stocks that sit near 4 to 5; the transfer to C-41 and to black and white is untested,
  and both sides label it so. A pull has no published source at all and is the same mechanism with
  half the factor, labelled an assumption.

The rating is on the print as well as applied to it: the comment reads
`Film: Kodak Portra 400 (portra400), ISO 400, push +1`, so a pushed frame opened a year later
says what was done to it rather than leaving it to be inferred from the ISO alone. The rolls
screen says the same words on the roll's own card.

With no push both are the identity and the print is byte for byte what it was: `check-push.py`
makes that claim by running it, at Small and at Large, on a real frame. The print, `IMG_7794`, Portra
400, against the same frame with no push:

| push | shadows | mid tones | highlights | fine texture, Small | fine texture, Large |
|---|---|---|---|---|---|
| +1 | -1.42 | -0.56 | +0.00 | +2.5% | **+39.5%** |
| +2 | -2.84 | -1.08 | -0.06 | +5.9% | **+88.3%** |
| -1 | +1.41 | +0.56 | -0.00 | -1.1% | -13.6% |

**The rating is checked rather than trusted.** The camera now rates a film by moving its ISO, so
the raw's own ISO *is* the rated speed: a roll's `push = <stops>` can therefore be held against the
frames beside it. `filmlab/ratings.py` reads `ISOSpeedRatings` from the first frame and says when the
log and the shoot disagree. That check was not possible while the camera carried the rating as
exposure compensation and left the ISO at box speed, and it is the reason to prefer the newer route.

Where a maker publishes how far a stock will go -- Ilford charts HP5 Plus to EI 3200 from its 400 box
speed -- a rating past that chart is named, with the sheet it came from. Only stocks with a published
figure are in that table: the other sixty-seven have none, on purpose, because an invented limit is a
number nobody measured.

The camera's own measurement of the 720 print reads -1.50, -0.65 and +5.0% at a push of one, and the
tonal moves agree to a couple of tenths, which is what the same formula on the same kind of frame
should do. The texture figure is much larger at Large, which is what doubling the grain should look
like where the print resolves grain at all: the 720 screen print resolves little, by design, so a
push measured only there understates itself.

## Frames a roll's log does not name

A roll can be shot past the end of its own log: the card then holds files no `ROLL_*.TXT` lists.
They lie after the roll's last listed frame and before the next roll's first one, so they are
that roll's own -- its film, its rating, its folder -- and they develop with it. On by default;
`--no-infer` (or unticking **Unlisted frames join the roll before them** in the develop panel)
leaves them loose, where the only way to develop one is `--film`.

* The ruler is the number at the end of the file's name (`IMG_7796.CR2` is 7796), held against
  the numbers of the rolls' own listed frames.
* A frame **before the first roll** has no roll to belong to and stays loose.
* A **hole in the middle** of a roll's list is left alone: filling it would renumber the log's
  own frames after it, and those numbers are what a print is named by.
* If the numbering goes backwards between two rolls -- a wrap -- no gap is measured and nothing
  is inferred for the earlier roll.
* An inferred frame is marked `inferred` and numbered after the log's own frames, so its print
  is `03_IMG_7796.jpg`; the run says how many it added (`3 frame(s) (1 not in its log)`) and the
  contact sheet says `4 frames (the log says 2)` once the count passes the roll's exposures.

`tools/check-infer.py` builds such a card out of real frames and holds every line of the above.

## Auto levels, off unless asked for

A print comes off the finish table with the film's own ceiling on its whites -- 238 on a real
frame, not 255 -- and a frame shot on a flat subject can sit in a band half that wide. A printer
does not leave it there: it sets the black point of the negative it was given, and the white point
of the same negative. That is all this stage is, and it is one straight line per channel:

    (v - black) * gain

* **black** is the luminance below which `STRETCH_CLIP` (0.1 per cent) of the picture lies;
* **gain** takes the bright end of the same span to 255, capped at `STRETCH_GAIN_MAX` (4x) so a
  frame with almost nothing in it cannot be wrung out into noise;
* both are measured **once, on the 720 x 480 screen print** -- the same place the scanner's key is
  measured -- so Small, Medium, Large and Full are cut by the same numbers rather than each by its
  own. The binding is per channel, so the ends a print reaches are its channels' own.

**It is not mfilm's arithmetic, and neither the camera nor the desktop has it.** That is why it is
off by default, and the first thing `tools/check-stretch.py` asserts is the pinned print: with no
`stretch` the print is byte for byte what it was. Where it does move a print it moves *away* from
Darkrooms, which has no such stage; the trade is stated rather than hidden.

| frame | black | gain | mean | p50 | p99.9 |
|---|---|---|---|---|---|
| IMG_7794, CineStill 800T, a window (range 9-238) | 7.44 | **1.105x** | 104.8 -> 107.6 | 85.5 -> 86.3 | 238.3 -> 254.8 |
| IMG_7522, Portra 400, a flat target (range 41-159) | 35.40 | **2.022x** | 105.6 -> 141.9 | -- | 161.5 -> 248.1 |

On the command line `--develop frame.CR2 --stretch`; in the window **Auto levels**, with the other
tick rows in the develop panel. It cannot be recorded on the print: the EXIF has no field for it,
and a scan knows nothing of what was done to it afterwards.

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
