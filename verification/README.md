# verification

mfilm's own developer, kept here as the **oracle**: the Python engine in
`filmlab/engine` is checked against it, not against a written description of it.

Nothing in this directory is ours. `tables/` is mfilm's, `*.jpg`/`*.ppm` are
mfilm's developer's output.

## What is here

| file | what |
|---|---|
| `portra400-large.jpg` | `SAMPLE.CR2` developed with Portra 400, full colour |
| `portra400-screen.ppm` | the same frame's 720x480 print |
| `portra400-screen.FOP` | the same print in the camera's own format |
| `tables/LOOKnn.LUT` | **all 68 films' colour tables**, as the camera's card carries them |

`LOOKnn.LUT` is `"FOL1"` + a little-endian uint32 look-hash + 33³ × 3 bytes of
`RGB`, in that order: the table is indexed by **Cineon code** and yields display
sRGB. It is byte-for-byte the thing the engine must build, which makes it the
tightest check available — a port that is off by one rounding shows up at once.

## Rebuilding the oracle

mfilm's own `Makefile` builds it (`ml-dev/filmos/sim`):

```sh
git clone --depth 1 --branch main https://github.com/HNGSeries/mfilm-canon-film-simulation.git
cd mfilm-canon-film-simulation/ml-dev/filmos/sim
make out/devtest
```

Then, from that directory (`SAMPLE.CR2` ships in the repo):

```sh
./out/devtest -T tables                                  # every film's table
FOS_MIX=1 FOS_SIZE=2 FOS_JPEG=out.jpg \
  ./out/devtest -f portra400 ../../films/sample/SAMPLE.CR2 out.FOP out.ppm
```

`FOS_SIZE=2` is the camera's largest print (**Large**, half the sensor each
way: 2592×1728 on this 18 MP frame). Darkrooms' own *Full size* is the whole
sensor, 5184×3456, and is what filmlab develops; the arithmetic is the same
with the enlargement factor at 1 instead of 2.

`FOS_MIX=1` mixes each film's table from its **look** (the analytic model in
`fos_film_color`) instead of reading a table baked from a `.cube`. Both are
allowed; they are different colours for the same film, and the tables from
`.cube` files are the ones the card ships.

## A warning about the branch this was first read from

`origin/darkroom-grain-size` at `78cb4a2` **does not compile**: `fos_dev.c`
line 2911 opens a block comment (`/* the clump is the print's own width's…`)
and never closes it, so the rest of `finish()` and `make_thumb()` are swallowed
and the compiler reports `invalid storage class for function` from line 2918 on.
`main` is fine and is what is used here.
