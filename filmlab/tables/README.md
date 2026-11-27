# The 68 tables the card ships

`LOOK00.LUT` … `LOOK67.LUT`, in mfilm's own film order, exactly as the camera and
Darkrooms carry them. They are mfilm's release asset `M-Film-0.2.4-tables.zip` —
GPL-2.0, as mfilm is and as this is — imported unmodified.

They live here rather than in `verification/` because the application ships with them: a
folder of RAW files with no card of its own is still developed in the colour the camera
uses, and 63 of these 68 films take that colour from a `.cube` baked into the table
rather than from the look, so mixing from the look gives a different picture for all of
them.

`Shipment` checks each table against its film's look hash on the way in, and refuses one
from another build rather than quietly using it for a picture. `tools/check-tables.py`
holds all 68 to that, and `verification/tables-shipped/` holds the same 68 as downloaded,
for the checks to read.

The other file the engine reads from disk is `filmlab/engine/stocks.json`: the catalogue,
with each film's name, speed and look.
