"""The rating a roll carries, said out loud.

M-Film's camera rates film by moving its ISO, so the exposure, the meter and the record are one act:
the raw's own ISO *is* the rated speed. That is the desktop's opening. A roll's log says
`push = <stops>` and the frames beside it say what ISO they were shot at, so the two can be checked
against each other rather than trusted -- which was not possible while the camera carried the rating
as exposure compensation and the ISO stayed at box speed.

The other half is what a maker publishes. Ilford's charts rate HP5 Plus to EI 3200 from its 400 box
speed; CineStill gives a time per push and Ektachrome pushes by first developer time. Only stocks
with a *published* figure are here: the other sixty-odd have no entry on purpose, because an
invented limit is a number nobody measured, and this engine does not carry those.
"""

from __future__ import annotations

import math
from pathlib import Path

from .engine import exif

#: stock key -> (lowest published stops, highest, and where it comes from)
PUBLISHED = {
    "hp5": (0.0, 3.0, "Ilford's DD-X and HP5 Plus sheets give times from EI 400 to EI 3200"),
}

#: ISOSpeedRatings: the one tag that says what the camera actually was, rather than what was logged
ISO_TAG = 0x8827


def published(key: str):
    """(low, high, source) for a stock whose maker publishes a rating range, or None."""
    return PUBLISHED.get((key or "").strip().lower())


def past_the_chart(key: str, stops: int) -> str | None:
    """A sentence when the rating is outside what the maker publishes, else None."""
    got = published(key)
    if got is None or not stops:
        return None
    low, high, source = got
    if low <= stops <= high:
        return None
    return f"rated {stops:+d}, and the maker publishes {low:+.0f} to {high:+.0f} stops -- {source}"


def iso_of(path) -> float | None:
    """The ISO a frame was shot at, from its own tags rather than from any record."""
    value = exif.read(Path(path)).get(ISO_TAG)
    if not value:
        return None
    v = value[1]
    if isinstance(v, (tuple, list)):
        v = v[0] if v else None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def shot_at(frame_iso, box_iso) -> int | None:
    """The stops the frames were shot at: the ISO over the stock's box speed, in log2, rounded.

    Rounded rather than exact because a photographer can rate a film at an ISO that is not a whole
    stop above its box speed, and a check that called that a disagreement would be crying wolf.
    """
    if not frame_iso or not box_iso:
        return None
    return int(round(math.log2(float(frame_iso) / float(box_iso))))


def disagrees(logged: int, frame_iso, box_iso, label: str = "the log says") -> str | None:
    """A sentence when the rating in hand and the frames' own ISO say different things.

    `label` is whose rating it was: the roll's log, on a roll, or the person's own request when a
    rating is given by hand -- the sentence should not blame a log that was never read.
    """
    at = shot_at(frame_iso, box_iso)
    if at is None or at == int(logged or 0):
        return None
    return (f"{label} {int(logged or 0):+d} stop(s), and the frames' own ISO "
            f"({frame_iso:.0f} against a box speed of {box_iso:.0f}) says {at:+d}")


def said(name: str, stops: int, raw, look, label: str = "the log says") -> list[str]:
    """Every sentence a rating deserves, ready to print: past the chart, or not what was shot."""
    out = []
    if (line := past_the_chart(getattr(look, "key", ""), stops)):
        out.append(f"  {name} {look.name}: {line}")
    if raw is not None and (line := disagrees(stops, iso_of(raw), getattr(look, "iso", None),
                                              label)):
        out.append(f"  {name}: {line}")
    return out
