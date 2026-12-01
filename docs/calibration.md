# The camera's own noise, and the calibration for it

A digital sensor adds noise, and how much depends on the camera and the ISO. Film does not: a
stock's grain is the stock's. So if the camera's noise reaches the print, two bodies at the same
ISO do not start from the same place — a 5D is noisier than a 6D — and the print's texture
becomes a property of the camera rather than of the film.

That is measurable, and it was measured on the one body here, a 6D, with a flat brown card shot
at ISO 100 to 25600 (`~/workspace/wedges/6D`). The card has no content, so all of its texture is
noise or grain, and the print's **fine band** — the RMS of what a 3×3 box average does not
explain — is the measurement.

| | ISO 100 | ISO 25600 | growth |
|---|---|---|---|
| the sensor's own noise, no reduction (DxO / rawpy) | 0.70 / 0.79 | 11.74 / 11.31 | **×14–17** |
| the print, **T-MAX P3200** (grain 0.0375, mono) | 3.86 | 5.84 | **×1.51** |
| the print, **APX 25** (0.0060, mono) | 0.97 | 4.47 | **×4.59** |
| the print, **Kodachrome 25** (0.0042, colour) | 0.81 | 6.92 | **×8.52** |

So the camera's noise **does** reach the print, in proportion to how fine the film's own grain
is. T-MAX P3200 hides it because its grain is the coarsest in the catalogue; Kodachrome 25 shows
it almost whole. An earlier reading of this same wedge concluded the opposite — that the print's
texture was flat across the ladder and therefore bounded by the film — and it was wrong: it had
measured the coarsest stock only.

## What the stage does

`engine/noise.py`'s `denoise_chroma` takes the chroma noise out and leaves the luma alone, and
the reason is the film model rather than taste: the grain mfilm draws is **achromatic** — a
black-and-white stock's print measures *exactly* 0.00 on both colour differences at every ISO,
because that print is grey. So chromatic texture in a colour print is the camera's by
construction, and removing it removes nothing the model can produce. Luma texture is what grain
*is*, so the stage does not touch it.

Two properties it must have, and both are checked:

* **the luma is carried through untouched.** The picture is split into a luma and the two colour
  differences, the differences are smoothed, and the picture is rebuilt from *the same luma* —
  not from the green channel, which is the obvious thing to do and is a bug: the two rebuilt
  channels then inherit the green channel's noise and the print's luma comes out noisier than it
  went in (measured on a synthetic field: 20.7 → 32.2).
* **off is exactly off.** With no profile for the body, `denoise_chroma` returns its input
  itself, and the eight byte-exact print pins are unchanged. A black-and-white stock never takes
  the stage at all.

## Calibrating your own camera

filmlab ships no profile and invents no number for a body it has never seen. The measurement is
yours to make, once:

```bash
filmlab --calibrate ~/Pictures/calibration
filmlab --bodies
```

**What to shoot:** a plain, evenly lit surface filling the frame — a wall, a sheet of paper, the
sky on a flat day — one frame at each ISO you use, at the exposure the camera's own meter calls
normal for that surface. Two ISOs are the minimum (the rule is relative to the lowest one) and
six or eight across your range is plenty. Nothing has to be perfectly flat: the measurement reads
the **quiet fifth** of the frame's windows, so a wall with a picture on it is fine.

**Where it goes:** `~/.config/filmlab/bodies/` on Linux
(`%LOCALAPPDATA%\filmlab\bodies\` on Windows, `~/Library/Application Support/filmlab/bodies/`
on macOS), and `FILMLAB_BODIES` overrides the directory — which is how the checks keep a library of
their own apart from the photographer's. The name is the camera's own: `Canon-EOS-6D-133053000534.json`
is that one body, and a file without the serial — `Canon-EOS-6D.json` — stands for every body of the
model, which is the one to copy to another machine. A profile is a small file and nothing else: **to
turn the stage off again, take it away.** No profile is no denoise, byte for byte — which is also
what the app tells you when it meets a camera whose body nobody has measured.

**What it writes:** that file, carrying the luma and chroma fine bands per ISO as a
fraction of the picture's own level — a fraction, because the exposure multiplier that the film's
offset and the scanner's key apply scales the noise and the signal together, which is what makes
the numbers a property of the camera rather than of the film it was measured with.

**What it drives:** the strength of the denoise is `1 - 1/ratio`, `ratio` being how much noisier
this ISO is than that camera's own base ISO. At base ISO the strength is exactly zero, so a
calibrated body's ISO-100 print is byte-identical to an uncalibrated one's. Between measured ISOs
the curve is interpolated in log2(ISO); beyond the ends the nearest value is held rather than
extrapolated. A 6D measured at nine ISOs comes out 0.00, 0.24, 0.47, 0.64, 0.76, 0.81, 0.87,
0.92, 0.94 from ISO 100 to 25600.

## How much it takes out

The profile settles **how strong the pull is**. It does not carry the shape of the hand that pulls:
three things decide what happens to a frame, and only the first is in the JSON.

| what | where it comes from | |
|---|---|---|
| the **strength** | the profile, per ISO: `1 - 1/ratio` against that body's own base ISO | 0.00 at ISO 100, 0.94 at 25600 for the 6D |
| the **reach** | `engine/noise.py`, next to the stage: eight passes of a `[1 2 1]/4` at full resolution, a radius of about two pixels | the same for every body and every film |
| the **gate** | the frame being developed: six times its own luma-band noise, so a colour boundary keeps its colour | rises on a textured frame |

`tools/denoise-tradeoff.py` is the reach's own curve: what each reach costs, measured against the
reference developer's own print of a real frame at Full. The worst block goes 11.05 → 18.47 → 26.66
on the two coarse-grid reaches against 11.05 at full resolution — which is why the free one ships.

`tools/denoise-amount.py` measures the result, on a flat ladder of the 6D's own frames with
Kodachrome 25 — the finest grain in the catalogue, so the worst case — at Large:

| ISO | 200 | 400 | 800 | 1600 | 3200 | 6400 | 12800 | 25600 |
|---|---|---|---|---|---|---|---|---|
| strength | 0.24 | 0.47 | 0.64 | 0.76 | 0.81 | 0.87 | 0.92 | 0.94 |
| chroma noise taken out | 23% | 46% | 62% | 74% | 79% | 85% | 89% | 92% |
| what is left (linear units) | 15.5 | 15.8 | 16.0 | 16.2 | 18.3 | 17.1 | 18.5 | 22.8 |

Two things to read out of that. The removal rises with ISO while what is **left** stays roughly
where base ISO's was — a print from ISO 25600 carries about the chroma noise of one from ISO 100,
which is the property the stage exists for. And the luma moves by at most 0.08%, which is rounding:
the stage does not touch it, by construction. The gate costs a few points rather than changing the
answer: the same measurement on a real frame, `IMG_7794` at ISO 800 with the same stock and the same
strength, takes out 59% of the linear chroma and 55% of the print's, against a flat field's 62%.
A black-and-white stock never takes the stage, and at base ISO the strength is exactly zero.

## What it achieves

`tools/check-iso-flatness.py` is the acceptance test, and it runs the whole ladder through the
engine for two colour stocks and one mono control:

| | fine 1–3 px | mid 3–7 px | coarse 7–21 px |
|---|---|---|---|
| Kodachrome 25, **no profile** | ×10.73 | ×15.21 | ×16.13 |
| Kodachrome 25, **shipped reach** | **×1.48** | **×2.66** | ×8.73 |
| Ektar 100, **no profile** | ×8.71 | ×11.67 | ×12.40 |
| Ektar 100, **shipped reach** | **×1.32** | **×2.15** | ×6.82 |
| T-MAX P3200, either | ×0.00 | ×0.00 | ×0.00 |

and the distance from Darkrooms' own print of a real frame (**roll 107, CineStill 800T, Full**)
*slightly improves*: mean dE 0.285 with the profile against 0.288 without, worst block 1.087
against 1.132.

The coarse band is where the shipped reach is weakest, and that is a deliberate trade, below.

## The reach, and what it costs

The reach is a property of the print pipeline, not of the body, so it was fitted once on the 6D,
against Darkrooms' own print of a real frame:

| reach | mean dE | worst block | fine chroma |
|---|---|---|---|
| no stage at all | 1.535 | 10.97 | 2.61 |
| full resolution, 5 px (**shipped**) | 1.485 | 11.05 | 2.03 |
| full resolution, 9 px | 1.475 | 10.89 | 2.01 |
| on a grid 8× smaller, 8 px | 1.522 | **18.47** | 2.01 |
| on a grid 8× smaller, 32 px | **1.709** | **26.66** | 2.02 |

A full-resolution reach is **free** — at every one of those it matches Darkrooms a shade better
than no stage at all, because Darkrooms has a small chroma denoise of its own. The coarse-grid
reach is the only one that also flattens the coarse bands, and it costs 2.4× on the worst block,
which is visible as colour smearing wherever the scene has colour structure. So the shipped
default is the free one, and the flat-ladder one is available:

```bash
FILMLAB_REACH=long filmlab --develop frame.CR2 --film kodachrome25 --print full --out p.jpg
```

With it, the ladder is flat to ×1.18 (fine), ×0.85 (mid) and ×0.78 (coarse) — and the print
deviates from Darkrooms' own. `tools/denoise-tradeoff.py` prints the whole curve.

## In the app

The app asks the same question the command line answers, at the moment it matters: **when the
rolls to process are loaded**, it reads the camera from their own EXIF and looks it up in the
library. If the camera is there the develop uses it and says nothing. If it is not, the window
says so once, and offers the two honest things:

* **Ignore, and develop anyway** — no profile, no denoise: the print keeps the camera's chroma
  noise, exactly as FilmLab worked before this stage existed. Nothing is broken by it.
* **Calibrate this camera…** — the noise library screen: what the camera's noise does to a print,
  what to shoot, a button to choose the shots, and then the measurement itself, run in a process
  of its own so the window keeps drawing. It shows the calibrator's own output, because that
  output *is* the measurement, and when it finishes the camera is in the library and every later
  develop of its frames uses it.

There is no third button and no "denoise anyway": a strength invented for a camera nobody has
measured is the one kind of number this project does not write.

The screen is also reachable on purpose, from the first screen's *The noise library…*, for a
photographer who would rather measure their camera before there are rolls to develop — which is
the order that works better anyway, since a calibration shoot wants a plain wall, not a roll.

## What is not done

* **The luma half.** This stage removes chroma and leaves luma texture where it was, by design.
  The camera's luma noise still reaches the print, and cleaning the chroma makes it *slightly*
  more visible (the print's own luma band at ISO 25600 goes 5.85 → 7.32), because the film's
  colour stage, given a clean chromaticity, applies its full contrast to the luma instead of
  partly compressing it. A luma stage would remove detail that a fine stock shows, so it is a
  separate decision with a real cost.
* **One body.** Only the 6D was measured; the 5D-against-6D claim itself is untested. The
  mechanism is what a second body needs, and the calibration is what makes it possible.
* **The absolute numbers depend a little on the calibration frame's exposure**, since the
  measurement is a fraction of the picture's level. The recommendation above (a normally exposed
  plain surface) keeps that small; the *ratio* the rule uses is unaffected by it.
* **Cost.** About two seconds on a 20 MP frame, and only when a profile exists.
