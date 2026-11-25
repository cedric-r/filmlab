"""Cineon code: the density of a film scan.

The film's colour table is indexed by this, not by light, so it is the hinge
between a scene-linear value and the table. Straight from `fos_dev.c`:

    #define CIN_BLACK 0.0108f          /* 10^((95 - 685) * 0.002 / 0.6) */

    static float cineon_decode(float v)     /* code 0..1 -> light */
    {
        float x = powf(10, (v * 1023 - 685) / 300);
        return (x - CIN_BLACK) / (1 - CIN_BLACK);
    }

    static int cineon_encode(float lin)     /* light -> code, 0..65535 */
    {
        float x = (lin > 0 ? lin : 0) * (1 - CIN_BLACK) + CIN_BLACK;
        float v = (685 + 300 * log10f(x)) / 1023;
        return v < 0 ? 0 : v > 1 ? 65535 : (int) (v * 65535 + 0.5f);
    }

Everything here is float32 on purpose: mfilm works in `float`, and a table has
to match it byte for byte.
"""

from __future__ import annotations

import numpy as np

BLACK = np.float32(0.0108)
GRID = 33
NGRID = GRID * GRID * GRID
#: bump when the look model changes -- it is mixed into every table's hash
LOOK_MODEL = 1
_TEN = np.float32(10.0)


def decode(v):
    """Cineon code (0..1, or an array of them) to scene-linear light."""
    v = np.asarray(v, dtype=np.float32)
    x = _TEN ** ((v * np.float32(1023) - np.float32(685)) / np.float32(300))
    return ((x - BLACK) / (np.float32(1) - BLACK)).astype(np.float32)


def encode(lin) -> int:
    """Scene-linear light to a Cineon code, 0..65535."""
    lin = np.float32(lin)
    x = (lin if lin > 0 else np.float32(0)) * (np.float32(1) - BLACK) + BLACK
    v = (np.float32(685) + np.float32(300) * np.log10(x)) / np.float32(1023)
    if v < 0:
        return 0
    if v > 1:
        return 65535
    return int(v * np.float32(65535) + np.float32(0.5))


def grid_position(lin: int) -> int:
    """A value at 4096 = 1.0 to a grid position in 1/256 (0..8191).

    `tables_ready()` in `fos_dev.c` builds a lookup for this so the per-pixel
    path is a read: 4096 entries up to 1.0, then coarser steps of 16 up to 16.
    Here it is the same arithmetic, done directly.
    """
    if lin < 4096:
        code = encode(lin / 4096.0)
    elif lin > 65535:
        code = encode((4096 + 3840 * 16) / 4096.0)
    else:
        code = encode((4096 + ((lin - 4096) >> 4) * 16) / 4096.0)
    return (code * ((GRID - 1) * 256)) >> 16
