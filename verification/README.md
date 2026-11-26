# verification

mfilm's own output, kept here as the **oracle**: the Python engine in
`filmlab/engine` is checked against it, never against a written description of
it.

Nothing in this directory is ours. The tables are mfilm's, the JPEG and PPM are
mfilm's developer's output.

## There are two table sets, and they are not the same colour

This is the thing to know before touching the colour.

| | |
|---|---|
| `tables/` | **look-mixed** — what `devtest -T` writes, which is the analytic model in `look.py` |
| `tables-shipped/` | **the card's own** — the 68 `LOOKnn.LUT` from mfilm's **release asset**, baked from `.cube` files |

**63 of the 68 films take their colour from a baked LUT**, so for all but five
the look-mixed table is a different picture. The five that are look-mixed are
`cinestill400t`, `hp5`, `superia400`, `trix400` and `velvia50`. `filmlab.engine.Shipment`
develops with the shipped set and falls back to mixing from the look — which is
what the camera does the first time it meets a film whose table is not on the card.

The look hash in every shipped table's header is the hash of the *look*, not of
the payload, so all 68 still agree with `stocks.json` — which is how the import
of mfilm's numbers is checked against the card's real data rather than against
itself.

## Files

| file | what |
|---|---|
| `portra400-large.jpg` | `SAMPLE.CR2` with Portra 400, full colour, 2592×1728 |
| `portra400-screen.ppm` | the same frame's 720×480 print, as the screen shows it |
| `portra400-screen.FOP` | the same print in the camera's own format |
| `tables/LOOKnn.LUT` | the 68 look-mixed tables |
| `tables-shipped/LOOKnn.LUT` | the 68 tables the card ships |
| `reference.json` | the pin: repositories, branch, commit, release, and a sha256 for everything |

`LOOKnn.LUT` is `"FOL1"` + a little-endian uint32 look-hash + 33³ × 3 bytes of
RGB, in that order: indexed by **Cineon code**, yielding display sRGB. 107,819
bytes each. Exact equality is therefore possible and is what is required.

`SAMPLE.CR2` is mfilm's own: 5280×3528 raw, picture 5184×3456, orientation 1,
ships at `ml-dev/films/sample/SAMPLE.CR2`.

## Where it comes from, and which mfilm

**The arithmetic is Cedric's fork, `cedric-r/mfilm-canon-film-simulation`,
branch `darkroom-grain-size` at `04353b9`** (2026-11-25) — not upstream `main`,
because the fork holds develop work upstream has deleted. **The colour is
upstream's release `v0.2.4`**, asset `M-Film-0.2.4-tables.zip`, because that is
where releases are published; the fork has none.

The fork is not a divergent line: `main` is identical in both (`51fea4e`) and
every branch the two share is at the same commit. What the fork adds is branches
upstream has since dropped:

| branch | tip | what |
|---|---|---|
| `darkroom-grain-size` | `04353b9` | grain strength falls with print width below Darkrooms' smallest print (`grain_resolve`); changes `fos_dev.c`, `fos_dev.h`, `sim/graintest.c` and **`DEVELOPING.md`** |
| `grain-resolve` | `03ab79c` | the earlier pass at the same thing (#104, #186, #188) |
| `review-fixes` | `76472e1` | the grain strength from one expression; the font loader checks a glyph's runs |
| `roll096-log` | `265155c` | a 6D roll 96 log (#197) — a record, not engine |
| `darkroom-grain`, `darkroom-grain-plate`, `darkroom-plate-review` | `ea97d5d0`, `0d99b521` | the texture-plate line |

At **Large and above** — which includes the full-size development filmlab does —
the grain change makes no difference: the Large JPEG is byte-identical between
upstream `main` and the fork branch. It is felt **below** Darkrooms' smallest
print: the camera's 720×480 screen print differs (max 80, mean 3.19). The rule
is in the port anyway, because contact sheets and thumbnails are below it.

**`78cb4a2` of that branch does not compile** — `fos_dev.c:2911` opens a block
comment and never closes it, swallowing the rest of `finish()` and `make_thumb()`,
so the compiler reports `invalid storage class for function` from line 2918.
`04353b9` closed it. If a checkout of this branch will not build, that is why.

## The pinned oracle is an EOS M oracle

**`devtest` is built with no camera configured**, so its `#if` chains fall to
their `#else` and it develops **every** frame with the EOS M's scale (13600) and
the EOS M's sensor colours. On mfilm's own `SAMPLE.CR2`, an EOS M, that is
correct and invisible — which is why `check-develop.py` matches it to 0.045. On a
Canon EOS 6D that scale is 13.9 per cent out: the pinned build reads **0.908**
from Darkrooms' print of `IMG_7794` where the truth is 0.62, and mfilm's own check
of issue #132 read 0.92 for the same reason until **694b59b, "the body's scale and
colours come from the frame"** (2026-11-26, one day after this pin) fixed it by
reading the body's name out of the frame and looking it up.

So: **a frame from any body other than the EOS M must not be held against this
`devtest`.** Use mfilm built with `-DCONFIG_<body>`, or a build that reads the
name from the frame, or the photographer's own prints in
`verification/darkrooms/` — which is what `tools/check-darkrooms.py` already does,
on an EOS 6D.

`694b59b` is **not** a drop-in replacement for this pin: it lives on
`white-from-frame` and **lacks the grain work** `darkroom-grain-size` carries (on
the EOS M sample the raw dumps and the Large JPEG are byte-identical, but the
screen print and Medium are not). The body fix and the grain fix are on disjoint
branches, and `694b59b` is not merged.

filmlab itself reads the body from the frame (`engine/raw.py`, `engine/frame.py`),
so it develops a 6D frame the way mfilm's fixed build does: on `IMG_7794` it prints
**mul 19667**, the number `694b59b`'s own message gives for a 6D build, where the
pinned mfilm sits at 0.908 from Darkrooms and filmlab sits at 0.616 — filmlab is
ahead of the oracle it is checked against on that frame.

## The photographer's own prints, which are not here

`verification/darkrooms/` holds a real roll — CineStill 800T on an **EOS 6D**,
November 2023 — and its developed prints, which is how the engine is checked on
a body and a film that `SAMPLE.CR2` never covers. **The photographs are the
owner's, so they are gitignored and are not in the repository**;
`tools/check-darkrooms.py` skips itself when they are absent.

| file | what |
|---|---|
| `IMG_<n>.CR2` | the frame, from the card's `100CANON/` |
Each is named by the `software` tag it carries, which is the one thing about
these that cannot be guessed from the picture.

| file | what |
|---|---|
| `IMG_<n>-small-mfilmdarkroom.jpg` | 720×480 — the algorithmic small print |
| `IMG_<n>-half-mfilmdarkroom.jpg` | 2736×1824 — the camera's own darkroom |
| `IMG_<n>-half-filmrolllab.jpg` | 2736×1824 — **Darkrooms** |
| `IMG_<n>-full-filmrolllab.jpg` | 5472×3648 — one to one, **Darkrooms, Full's reference** |


Two things about these matter to reading the numbers:

* The 720×480 print is **not Darkrooms':** Darkrooms does not develop at that
  size, and the small print is developed algorithmically instead — the code for it
  is in the fork. It carries mfilm's own `software` tag because it is mfilm's own
  arithmetic, so it is held to mfilm's limit like any other oracle (0.150 on the
  mean). Being *full colour*, it checks Small more sharply than mfilm's simulator
  can, which writes the screen's print only into its 240-colour palette.
* The 2736×1824 print is mfilm's own darkroom too — the camera's Large on this
  body — and is held to the same limit (0.097 on the mean). It is **the camera's
  own build** (mfilm on the card, which knows its body), so it is the body-correct
  print, 0.618 from Darkrooms. The pinned `devtest` would read 0.908 on this frame;
  see "The pinned oracle is an EOS M oracle" above.
* The two `filmroll lab` prints are **Darkrooms'**, and the 5472×3648 one is Full's
  reference: full size is the one size only Darkrooms produces. Ours agrees with
  the full-size one at 0.638 on the mean, inside mfilm's limit.

* **The half-size pair is what makes those numbers mean anything**, because there
  both programs have a print. Ours is 0.097 from mfilm's own darkroom and 0.616
  from Darkrooms, while mfilm's own darkroom is 0.618 from Darkrooms — so our
  distance from Darkrooms *is* mfilm's, at both sizes. The gap is the two
  references' own difference, not filmlab's. See `README.md`.

They live on `katsumi`, which is not part of this repository:

```sh
ssh jeeves-katsumi 'sudo cat "/mnt/photos4/photos/mfilm/2/100CANON/IMG_7794.CR2"' > IMG_7794.CR2
ssh jeeves-katsumi 'sudo cat "/mnt/photos4/photos/mfilm/2/Nov1123 CineStill800T/01_IMG_7794.jpg"' > IMG_7794-full-filmrolllab.jpg
ssh jeeves-katsumi 'sudo cat "/home/cedric/mfilmtests/large - Nov1123 CineStill800T/IMG_7794.JPG"' > IMG_7794-half-darkrooms.jpg
ssh jeeves-katsumi 'sudo cat "/home/cedric/mfilmtests/small - Nov1123 CineStill800T/IMG_7794.JPG"' > IMG_7794-small-darkrooms.jpg
```

Only **`/mnt/photos4/photos/mfilm/2/`** is trusted there. The trees beside it are
experiments — prints that are not developed right — and must not be used.


## Rebuilding

```sh
tools/mfilm-reference.py sync     # fetch, build, download, and re-pin
tools/mfilm-reference.py verify   # is what is on disk what we pinned?
```

`sync` does all of it: the fork's commit, mfilm's `Makefile`, `devtest`, the
sample frame, and the release asset (whose own `SHA256SUMS` is checked before
anything is kept). `FOS_SIZE=2` is the camera's largest print, **Large**, half the sensor each way.
`FOS_SIZE=1` is **Medium**, a third of it; both are pinned, as `portra400-large.jpg`
and `portra400-medium.jpg`, and `check-develop.py` holds filmlab to each.

The camera's 720×480 screen print comes out of either run — and came out
byte-identical from both, which is worth knowing: it is drawn from the frame
alone, and the big print is made after it.

`FOS_MIX=1` is what mixes a table from the look instead of reading a baked one.
Both are mfilm's, and they are different colours.
