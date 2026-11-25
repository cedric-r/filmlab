"""The engine: mfilm's arithmetic, developed at full size.

Nothing here is invented. Every number comes from mfilm's `ml-dev/filmos/`, and
the spec it is written to match is `ml-dev/DEVELOPING.md`. Where a choice had to
be made, the source is named in a comment.

The sizes are mfilm's own three -- Small, its 720 x 480 screen print, Medium at
three sensor pixels to a print pixel and Large at two -- plus **Full**, one to
one, every pixel of the RAW. Full is the one place there is no mfilm to be right
against: the camera cannot draw below two by two, so Full needs a demosaic in
front of the stages, and that demosaic is ours (`develop._demosaic`).
"""

from .cineon import BLACK, GRID, LOOK_MODEL, decode, encode
from .look import Look, film_color, load_stocks
from .table import Shipment, Table, build_table, fol_bytes, fol_header

__all__ = ["BLACK", "GRID", "LOOK_MODEL", "decode", "encode",
           "Look", "film_color", "load_stocks",
           "Shipment", "Table", "build_table", "fol_bytes", "fol_header"]
