"""Made-up rolls, so the screens have something to show with no card present.

Clearly named and clearly separate: this is not engine output, and it never
touches a real card. ``--demo`` is the only way it is reached.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from .model import Roll, Source, Stock

PORTRA = Stock("kodak_portra_400", "Kodak Portra 400", "Kodak", 400, "neg")
TMAX = Stock("kodak_t-max_3200", "Kodak T-MAX P3200", "Kodak", 3200, "bw")
NEOPAN = Stock("fuji_neopan_1600", "Fujifilm Neopan 1600", "Fuji", 1600, "bw")
CINESTILL = Stock("cinestill_800t", "CineStill 800T", "CineStill", 800, "cine")
TRIX = Stock("kodak_tri-x_400", "Kodak Tri-X 400", "Kodak", 400, "bw")
EKTAR = Stock("kodak_ektar_100", "Kodak Ektar 100", "Kodak", 100, "neg")
HP5 = Stock("ilford_hp_5_plus_400", "Ilford HP5 Plus 400", "Ilford", 400, "bw")
GOLD = Stock("kodak_gold_200", "Kodak Gold 200", "Kodak", 200, "neg")


def demo_source() -> Source:
    return Source(
        label="100CANON",
        path="M:\\mfilm\\tests\\100CANON",
        dest="…\\Pictures\\Filmlab",
        dest_free_gb=85,
    )


def demo_rolls() -> list[Roll]:
    def roll(stock, folder, date, frames, total, mb, badge="No roll log", loose=False):
        return Roll(stock=stock, folder=folder, date=date, frames=frames, total=total,
                    raw_bytes=int(mb * 1024 * 1024), badge=badge, loose=loose)

    rolls = [
        roll(PORTRA, "Nov1125 Portra400", "LOOSE RAW FILES  ·  25 NOV 2026", 9, 9, 201, loose=True),
        roll(TMAX, "Nov1125 TMAX3200", "ROLL 105  ·  25 NOV 2026", 8, 36, 160, badge="In the camera"),
        roll(TMAX, "Nov1125 TMAX3200 2", "ROLL 104  ·  25 NOV 2026", 36, 36, 810),
        roll(NEOPAN, "Nov1125 Neopan1600", "ROLL 103  ·  25 NOV 2026", 36, 36, 780),
        roll(CINESTILL, "Nov1123 CineStill800T", "ROLL 102  ·  23 NOV 2026", 12, 36, 240),
        roll(TRIX, "Nov1123 TriX400", "ROLL 101  ·  23 NOV 2026", 36, 36, 800),
        roll(EKTAR, "Nov1122 Ektar100", "ROLL 100  ·  22 NOV 2026", 24, 36, 520),
        roll(HP5, "Nov1122 HP5", "ROLL 099  ·  22 NOV 2026", 36, 36, 790),
        roll(GOLD, "Nov1121 Gold200", "ROLL 098  ·  21 NOV 2026", 36, 36, 800),
        roll(PORTRA, "Nov1121 Portra400", "ROLL 097  ·  21 NOV 2026", 18, 36, 400),
    ]
    rolls[2].selected = True
    rolls[3].selected = True
    return rolls

def demo_card() -> str:
    """A card on disk for the supply screen, in the temporary folder.

    Every other screen can invent what it shows, because a roll is a handful of numbers. A
    supply is two text files and the screen's whole job is to read them, so a made-up
    supply has to be a real card with real files on it — otherwise the screen opens on an
    empty state and proves nothing. It is written where temporary files go, and the screen
    prints the path it read.
    """
    root = Path(tempfile.gettempdir()) / "filmlab-demo-card"
    ml = root / "ML"
    ml.mkdir(parents=True, exist_ok=True)
    (root / "100CANON").mkdir(exist_ok=True)
    (ml / "FILMSUP.TXT").write_text(
        "# what is in the supply for this card\n"
        "v1\n"
        "portra400 36 2\n"
        "cinestill800t 36 2\n"
        "hp5 24 1\n"
        "trix400 36 1\n")
    (ml / "FILMSUP.USE").write_text("v1\nportra400 36 1\ncinestill800t 36 1\n")
    return str(root)
