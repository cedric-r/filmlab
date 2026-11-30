"""The camera's own noise: measuring it, and removing the part of it film cannot make.

Two different things live here and they must not be confused.

**The measurement** (`box_mean`, `fine_band`, `bands`) is the one the wedge tools use: the RMS
of what a 3x3 box average does not explain, taken as the median over a grid of windows, and
reported per patch so a real frame's edges can be dropped rather than averaged in. On a flat
field the only content is noise, which is what makes it a measurement of noise rather than of
detail. Units are the array's own: 0..255 levels on a print, and `lin` on the linear picture
(4096 = 1.0).

**The stage** (`denoise_chroma`) removes chroma noise only, and the reason is the film model
rather than taste: the grain mfilm draws is **achromatic** -- a black-and-white stock's print
measures exactly 0.00 on both colour differences at every ISO, because that print is grey. So
chromatic texture in a colour print is the camera's by construction, and removing it removes
nothing the model can produce. Luma texture is the opposite: it is what grain *is*, so this
stage leaves the luma alone and whatever the sensor puts there stays.

What the measurements settled, all on the 6D ISO wedge (a flat card, ISO 100 to 25600):

* the print's chroma band grows x10.7 across the ladder, against the sensor's own x14-17;
* a full-resolution reach of two passes takes that growth to x4.9 and no further: the energy
  left is at 7-21 px and coarser -- the green and magenta blotches high-ISO sensors are known
  for -- which a 5-px kernel cannot see (7.39 -> 5.52 at ISO 25600);
* smoothing on a grid **eight times smaller** reaches 32 px for the price of four cheap passes
  over a grid 1/64 the pixels, and takes the print's chroma band at ISO 25600 from 8.45 to
  0.93 levels against 0.66 at ISO 100, i.e. growth x10.7 -> x1.4.

**The decomposition is a luma and two differences, and the luma is carried through untouched**
-- not the green channel, which is the obvious thing to do and is wrong. Rebuilding from
`green + smoothed difference` looks right on a flat field's colour differences and is a bug
underneath them: the two reconstructed channels then inherit the green channel's own noise, so
the print's *luma* comes out noisier than it went in (measured: 20.7 -> 32.2 on a synthetic
field whose green was the noisiest channel). With the luma carried through, the linear luma
measures the same after the stage as before it, at every setting -- which is the invariant the
unit test holds it to.

Where it acts: on the exposed linear picture, before the film's table and before the grain, and
so before the stock's own soften has been applied -- the stage cleans the *capture*, then the
film is applied to a clean capture. Off is exactly off: `lin` is returned itself when the
strength is zero, so a develop with no profile is the arithmetic it was, byte for byte.

Sized by measurement, never by taste: the strength and the gate come from the photographer's own
camera (`bodies.py`), which is the only per-body input there is.
"""
from __future__ import annotations

import numpy as np

#: the window a patch is measured in, and how many patches across and down
WIN = 512
PATCHES = 8

#: the luma the picture is decomposed by. The weights sum to one exactly, which is what lets
#: the luma be put back untouched.
LUMA = (np.float32(0.299), np.float32(0.587), np.float32(0.114))

#: The reach, and what each one costs against Darkrooms' own print of a real frame -- roll 107
#: at ISO 800, CineStill 800T, Full, measured by the trade-off tool that produced this choice:
#:
#:   none at all                     mean dE 1.535   worst block 10.97   fine chroma 2.61
#:   full resolution, 2 px reach           1.515             11.00               2.19
#:   full resolution, 3 px reach           1.502             11.03               2.09
#:   full resolution, 5 px reach           1.485             11.05               2.03   <-- shipped
#:   full resolution, 7 px reach           1.471             11.04               2.01
#:   full resolution, 9 px reach           1.475             10.89               2.01
#:   on a grid 8x smaller, 8 px            1.522             18.47               2.01
#:   on a grid 8x smaller, 32 px           1.709             26.66               2.02   <-- costs
#:
#: So a full-resolution reach is *free*: at every one of those it matches Darkrooms a shade
#: better than no stage at all, because Darkrooms has a chroma denoise of its own and a small one.
#: The coarse-grid trick is what damages a real frame -- it is also the only reach that flattens
#: the *coarse* bands of a flat field, and the price of that is 2.4x on the worst block, which is
#: visible as colour smearing wherever the scene has colour structure. The default is the free
#: one; the flat-ladder one is kept for a photographer who would rather have the ladder flat and
#: pay for it, and is chosen with FILMLAB_REACH=long.
REACH = (1, 8)
LONG_REACH = (8, 4)

#: the gate, as a multiple of the frame's own luma sigma: a real edge sits this far or more
#: from its own 3x3 mean, and the chroma blend falls away there so a colour boundary keeps its
#: colour. Measured on a hard colour edge: with the gate the transition is one pixel wide and
#: the colours either side are exact; without it, two pixels wide.
EDGE_SIGMAS = 6.0


def box_mean(a: np.ndarray, k: int) -> np.ndarray:
    """The mean of every `k` x `k` window, by two cumulative sums."""
    pad = k // 2
    p = np.pad(a, ((pad, pad), (pad, pad)), mode="reflect")
    ii = np.zeros((p.shape[0] + 1, p.shape[1] + 1), dtype=np.float64)
    ii[1:, 1:] = np.cumsum(np.cumsum(p, axis=0, dtype=np.float64), axis=1)
    h, w = a.shape
    total = (ii[k:k + h, k:k + w] - ii[0:h, k:k + w] - ii[k:k + h, 0:w] + ii[0:h, 0:w])
    return (total / float(k * k)).astype(np.float32)


def fine_band(a: np.ndarray, win: int = WIN, patches: int = PATCHES,
              percentile: float = 50.0) -> float:
    """The 1-3 px RMS over a grid of windows, as their median (or a percentile).

    The percentile is what lets a real photograph be measured rather than only a flat card: the
    noise is the *floor* of the window-to-window distribution, so a low percentile reports the
    quiet windows and leaves the edges out."""
    h, w = a.shape
    if h < 3 * win or w < 3 * win:                       # a small frame: one window
        win = min(h, w) // 3
    ys = np.linspace(win, h - 2 * win, max(1, patches // 2)).astype(int)
    xs = np.linspace(win, w - 2 * win, max(1, patches // 2)).astype(int)
    rows = []
    for y in ys:
        for x in xs:
            p = a[y:y + win, x:x + win]
            mean = box_mean(p, 3)
            rows.append(float(np.sqrt(np.mean((p.astype(np.float32) - mean) ** 2))))
    return float(np.percentile(rows, percentile))


def luma_band(lin: np.ndarray, percentile: float = 50.0) -> float:
    """The fine band of an array's luma alone, in the array's own units.

    What the denoise's gate is set from: a real edge sits a few times the frame's own luma noise
    away from its neighbours, so the threshold needs the frame's noise and not a constant."""
    a = lin.astype(np.float32)
    return fine_band(LUMA[0] * a[:, :, 0] + LUMA[1] * a[:, :, 1] + LUMA[2] * a[:, :, 2],
                     percentile=percentile)


def bands(lin: np.ndarray, percentile: float = 50.0) -> tuple[float, float, float]:
    """(luma, R-G, B-G) fine bands of an RGB array, in the array's own units."""
    a = lin.astype(np.float32)
    luma = LUMA[0] * a[:, :, 0] + LUMA[1] * a[:, :, 1] + LUMA[2] * a[:, :, 2]
    return (fine_band(luma, percentile=percentile),
            fine_band(a[:, :, 0] - a[:, :, 1], percentile=percentile),
            fine_band(a[:, :, 2] - a[:, :, 1], percentile=percentile))


def _smooth3(plane: np.ndarray, times: int) -> np.ndarray:
    """`times` passes of a separable 3-tap [1 2 1]/4, edges held.

    Two passes reach five pixels, three reach seven. A box would need cumulative sums over a
    20 MP plane; this is three cheap ops a pass, and its kernel is the one the engine's own glow
    already uses."""
    p = plane
    for _ in range(max(0, times)):
        for axis in (1, 0):
            pad = [(0, 0), (0, 0)]
            pad[axis] = (1, 1)
            q = np.pad(p, pad, mode="edge")
            left = q.take(range(0, p.shape[axis]), axis=axis)
            mid = q.take(range(1, p.shape[axis] + 1), axis=axis)
            right = q.take(range(2, p.shape[axis] + 2), axis=axis)
            p = (left + np.float32(2.0) * mid + right) * np.float32(0.25)
    return p


def smooth_large(plane: np.ndarray, times: int = REACH[1],
                 factor: int = REACH[0]) -> np.ndarray:
    """A long reach for the blotches: average onto a grid `factor` smaller, smooth there, put
    it back.

    Chroma has no fine detail worth protecting, and the film model has no chroma texture to
    lose (its grain is achromatic), so averaging the plane down, smoothing, and interpolating
    back is both equivalent to a very wide blur and far cheaper than doing it at full size: one
    pass on the smaller grid is `factor` pixels of reach."""
    if factor <= 1:                            # full resolution: no grid, nothing to put back
        return _smooth3(plane, times)
    h, w = plane.shape
    H, W = (h // factor) * factor, (w // factor) * factor
    small = plane[:H, :W].reshape(H // factor, factor, W // factor, factor).mean(axis=(1, 3))
    small = _smooth3(small.astype(np.float32), times)
    up = np.repeat(np.repeat(small, factor, axis=0), factor, axis=1)
    up = _smooth3(_smooth3(up, 1), 1)          # the grid's own edges, swept away
    if up.shape != plane.shape:                # a size that is not a multiple
        up = np.pad(up, [(0, h - up.shape[0]), (0, w - up.shape[1])], mode="edge")
    return up


def denoise_chroma(lin: np.ndarray, strength: float = 0.0, edge: float | None = None,
                   factor: int = REACH[0], times: int = REACH[1]) -> np.ndarray:
    """The camera's chroma noise, taken out of the linear picture.

    The picture is split into a luma and the two colour differences; the differences are
    smoothed over `factor` x `times`; and the picture is put back together **from the same luma
    it came in with**, so brightness, contrast and texture are all left where they were.

    `strength` is the blend at a pixel with no structure -- 1 meaning "all of the smoothed
    value" -- and is meant to come from the photographer's own calibration, rising with how much
    noisier this ISO is than the camera's base ISO. `edge` is the gate, in the array's own
    units: where the luma sits that far or more from its own 3x3 mean the blend falls away as
    1/(1 + (g/edge)^2), so a colour boundary keeps its colour.

    Off is exactly off: at strength zero the input is returned itself.
    """
    if strength <= 0.0:
        return lin

    a = lin.astype(np.float32)
    red, green, blue = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    luma = LUMA[0] * red + LUMA[1] * green + LUMA[2] * blue

    weight = np.float32(strength)
    if edge is not None and edge > 0:
        detail = luma - _smooth3(luma, 1)
        weight = np.float32(strength) / (np.float32(1.0) + (np.abs(detail) / np.float32(edge)) ** 2)

    rg, bg = red - green, blue - green
    rg2 = rg + (smooth_large(rg, times, factor) - rg) * weight
    bg2 = bg + (smooth_large(bg, times, factor) - bg) * weight

    # the luma comes back out untouched: green is whatever the luma and the cleaned differences
    # imply, which is the inverse of the three the picture was split by
    green2 = luma - LUMA[0] * rg2 - LUMA[2] * bg2
    out = np.empty_like(a)
    out[:, :, 1] = green2
    out[:, :, 0] = green2 + rg2
    out[:, :, 2] = green2 + bg2
    return np.floor(out + np.float32(0.5)).astype(lin.dtype)
