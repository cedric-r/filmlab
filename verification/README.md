# verification

mfilm's own developer, kept here as the **oracle**: the Python engine in
`filmlab/engine` is checked against it, never against a written description of it.

Nothing in this directory is ours. `tables/` is mfilm's, `*.jpg`/`*.ppm`/`*.FOP`
are mfilm's developer's output.

## Where it came from

**`cedric-r/mfilm-canon-film-simulation`, branch `darkroom-grain-size` at
`04353b9`** (2026-11-25) — *not* upstream `main`, because the fork holds develop
work upstream no longer has. See "Which form of mfilm" below.

| file | what |
|---|---|
| `portra400-large.jpg` | `SAMPLE.CR2` with Portra 400, full colour, 2592×1728 |
| `portra400-screen.ppm` | the same frame's 720×480 print, as the screen shows it |
| `portra400-screen.FOP` | the same print in the camera's own format |
| `tables/LOOKnn.LUT` | **all 68 films' colour tables**, as the card carries them |

`LOOKnn.LUT` is `"FOL1"` + a little-endian uint32 look-hash + 33³ × 3 bytes of
`RGB`, in that order: the table is indexed by **Cineon code** and yields display
sRGB. 107,819 bytes each. It is byte-for-byte what the engine must build, which
makes it the tightest check available — an off-by-one rounding shows up at once.

`SAMPLE.CR2` is mfilm's own: 5280×3528 raw, picture 5184×3456, orientation 1,
ships at `ml-dev/films/sample/SAMPLE.CR2`.

## Which form of mfilm

The fork is not a divergent line: `main` is identical in both
(`51fea4e`), and **every branch the two share is at the same commit**. What the
fork adds is branches **upstream has since deleted**:

| branch | tip | what |
|---|---|---|
| `darkroom-grain-size` | `04353b9` | the newest develop arithmetic: grain strength falls with print width below Darkrooms' smallest print (`grain_resolve`). Changes `fos_dev.c` (+75), `fos_dev.h`, `sim/graintest.c`, and **`DEVELOPING.md`** |
| `grain-resolve` | `03ab79c` | the earlier pass at the same thing (#104, #186, #188) |
| `review-fixes` | `76472e1` | the grain strength from one expression (#104/#188); the font loader checks a glyph's runs |
| `roll096-log` | `265155c` | a 6D roll 96 log, three builds (#197) — a record, not engine |
| `darkroom-grain`, `darkroom-grain-plate`, `darkroom-plate-review` | `ea97d5d0`, `0d99b521` | the grain texture-plate line |

### What it changes, measured

Same oracle built from both, same frame, same film:

| | upstream `main` | fork `darkroom-grain-size` | |
|---|---|---|---|
| the 68 film tables | — | — | **identical** (0 of 68 differ) |
| Portra 400, Large 2592×1728 JPEG | `d1d6a7e3d642dc01` | `d1d6a7e3d642dc01` | **byte-identical** |
| Portra 400, 720×480 screen print | `91ac95eab0879ef2` | `789b1053f3900e67` | differs: max 80, mean 3.19, 248,212 pixels |

So at **Large and above** — which includes the full-size development filmlab
does — the two are the same picture. The change is felt **below** Darkrooms'
smallest print, i.e. on the camera's own 720×480 screen print and its Medium
print, and on anything filmlab draws smaller: contact sheets, thumbnails. The
rule has to be in the port regardless, because those are things we draw.

**`78cb4a2` of the same branch does not compile** — `fos_dev.c:2911` opens a
block comment and never closes it, swallowing the rest of `finish()` and
`make_thumb()`, so the compiler reports `invalid storage class for function`
from line 2918. `04353b9` closed it. If a checkout of this branch will not
build, that is why.

## Rebuilding the oracle

```sh
git clone --depth 1 --branch darkroom-grain-size \
    https://github.com/cedric-r/mfilm-canon-film-simulation.git mfilm
cd mfilm/ml-dev/filmos/sim
make out/devtest                       # mfilm's own Makefile

./out/devtest -T ../../reference/tables

FOS_MIX=1 FOS_SIZE=2 FOS_JPEG=reference/portra400-large.jpg \
  ./out/devtest -f portra400 ../../films/sample/SAMPLE.CR2 \
                reference/portra400-screen.FOP reference/portra400-screen.ppm
```

`FOS_SIZE=2` is the camera's largest print, **Large**, half the sensor each way.
Darkrooms' own *Full size* is the whole sensor, 5184×3456, and is what filmlab
develops: the same stages with the enlargement factor at 1 instead of 2.

`FOS_MIX=1` mixes each film's table from its **look** (the analytic model in
`fos_film_color`) instead of a table baked from a `.cube`. The card ships the
`.cube`-baked ones; both are allowed, and they are different colours for the
same film.
