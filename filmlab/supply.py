"""The film supply: the two files on the card that say what film there is.

The camera's Ultra film mode loads only the film the card says is in the supply, and
every can once. Two files carry it, both in ``ML`` at the card's root beside
``modules`` and ``DATA`` (the contract is the camera's, documented in
``ml-dev/filmos/fos_film.c`` under "the film you have"):

===================  =============  =============================================
``FILMSUP.TXT``      this program   the film brought: film key, can size, how many
``FILMSUP.USE``      the camera     what has been spent, in the same shape
===================  =============  =============================================

Grammar, both files: the header ``v1``, then one record a line — ``<key> <exposures>
<count>``, ``\\n`` or ``\\r\\n``. A ``#`` at the start of the first word is a comment.

Two rules decide every surprise in here, and they are opposite on purpose:

* **reading fails open.** A line that does not parse, a film this build does not know,
  a repeat of a film and size, a spent record claiming more than was bought — all are
  passed over or clamped, so a damaged card leaves an endless shelf rather than a
  camera without film. That is the right way round in the field.
* **writing fails closed.** The list is written whole, into a new file, then put in
  place by a rename, so a card pulled mid-write reads as the file it had. And a new
  order writes the list *before* it deletes the spent record: a crash in between then
  leaves the old spend clamped against the new list, which costs nothing and gives no
  free film. The other order would leave the old list with nothing spent, which is a
  supply nobody bought.

Only the camera writes ``FILMSUP.USE``. This module deletes it and never writes it.

One divergence from the handover's prose, taken from the camera's code: ``fos_film.c``
keeps a record whose exposures are 1 to 99, not just the 36, 24 and 12 the shelf's chip
offers (``fos_exposure_choices``). Such a film appears on the shelf — ``sup_has`` asks
``fos_supply_any``, which any size satisfies — but the chip can never select it, so a
load is refused with "No 36-exposure X in the supply". Reading keeps it, as the camera
does, and :func:`notes_for` says so rather than letting it look like a usable can.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .engine import load_stocks

#: the folder at the card's root, beside ``modules`` and ``DATA``
ML = "ML"
#: the list, which this program writes
TXT = "FILMSUP.TXT"
#: what the camera has spent, which this program only deletes
USE = "FILMSUP.USE"
#: where the list is built before it is put in place
NEW = "FILMSUP.NEW"

#: the one header this build understands. A file with any other header gives no
#: records rather than wrong ones, so a future `v2` is safe to leave lying about.
HEADER = "v1"

#: the can sizes the shelf's exposure chip offers, largest first: mfilm's own
#: ``fos_exposure_choices``. These are the only sizes this program will write.
SIZES = (36, 24, 12)

#: the camera's own bounds, from ``fos_supply_load``
MAX_ENTRIES = 32
MAX_EXPOSURES = 99
MAX_CANS = 999
#: ``SUP_BUF``: both files are a few hundred bytes
MAX_BYTES = 4096


class SupplyError(Exception):
    """Something that would have been written is not a supply the camera would read."""


def catalogue() -> dict[str, str]:
    """The keys a supply may name, and the names to show for them.

    The keys are the film keys ``ML/DATA/FOSFILMS.BIN`` uses — the engine's own
    ``stocks.json`` carries them, and ``tools/check-supply.py`` holds them against the
    68 the camera documents. A key is not a display name and not a shelf position: a
    camera that does not know a key drops that line, which silently removes the film.
    """
    return {look.key: look.name for look in load_stocks()}


@dataclass
class Can:
    """One film at one can size, with how many were bought and how many are spent."""

    key: str
    exposures: int
    cans: int
    used: int = 0

    @property
    def left(self) -> int:
        return self.cans - self.used

    @property
    def record(self) -> str:
        return f"{self.key} {self.exposures} {self.cans}"

    def __str__(self) -> str:
        return self.record


@dataclass
class Record:
    """A line that parsed: a film, a can size and a count. Not yet accepted."""

    key: str
    exposures: int
    count: int
    line: int


@dataclass
class Supply:
    """What a card says, read the way the camera reads it."""

    card: Path | None = None
    cans: list[Can] = field(default_factory=list)
    #: did FILMSUP.TXT exist and name at least one usable line? A header alone is no
    #: list, and no list is the endless shelf every card has today.
    present: bool = False
    use_present: bool = False
    #: lines the camera would pass over, said out loud so the screen can repeat them
    notes: list[str] = field(default_factory=list)
    #: how many lines the list had at all, useful when it is present but empty
    records: int = 0

    # -- what is left, by the camera's own arithmetic ----------------------

    @property
    def total_left(self) -> int:
        return sum(c.left for c in self.cans)

    @property
    def total_cans(self) -> int:
        return sum(c.cans for c in self.cans)

    @property
    def spent(self) -> int:
        return sum(c.used for c in self.cans)

    def find(self, key: str, exposures: int) -> Can | None:
        for can in self.cans:
            if can.key == key and can.exposures == exposures:
                return can
        return None

    def left(self, key: str, exposures: int) -> int | None:
        """Cans of that film at that size, or ``None`` when the list does not name it.

        The camera returns -1 for the same case, and the difference matters: -1 is
        "not in the supply", 0 is "in the supply and none left", and the shelf says
        one or the other to the photographer.
        """
        can = self.find(key, exposures)
        return None if can is None else can.left

    def sizes(self, key: str) -> list[int]:
        """The sizes the shelf's chip can offer for that film, largest first."""
        return [s for s in SIZES if (self.left(key, s) or 0) > 0]

    def any(self, key: str) -> bool:
        """Is there a can of that film at any size at all?"""
        return any(c.key == key and c.left > 0 for c in self.cans)

    def keys(self) -> list[str]:
        """The films in the list's own order — the order the shelf lists them in."""
        out: list[str] = []
        for can in self.cans:
            if can.key not in out:
                out.append(can.key)
        return out

    def empty(self) -> bool:
        """True when the card has a list and nothing left on it."""
        return self.present and self.total_left == 0


# --- the parser, line for line with fos_film.c ---------------------------------


def _words(line: str) -> list[str]:
    """``sup_word``: spaces and tabs between words, whatever ends the line."""
    return line.replace("\r", "").split()


def _number(word: str) -> int | None:
    """``sup_number``: leading digits, or nothing. `36x` reads as 36, as the camera's
    does, because the word was already split and only its head is looked at."""
    if not word or not ("0" <= word[0] <= "9"):
        return None
    value = 0
    for ch in word:
        if not ("0" <= ch <= "9"):
            break
        # the camera stops growing the accumulator past 100000; anything that large is
        # out of bounds moments later anyway
        if value < 100000:
            value = value * 10 + (ord(ch) - 48)
    return value


def parse(text: str) -> list[Record]:
    """``sup_line`` over a whole file: every line that is a record, and nothing else.

    A comment, the header and a blank line say nothing and are not records; a line that
    does not parse is passed over rather than guessed at. Whether a record is *usable*
    — a film the build knows, a size, a count — is :func:`read`'s to decide, because
    that needs the catalogue and the list it is going into.
    """
    out: list[Record] = []
    for index, line in enumerate(text.split("\n"), 1):
        words = _words(line)
        if not words:
            continue
        key = words[0]
        if key.startswith("#"):
            continue
        if key == HEADER:
            continue
        if len(words) < 3:
            continue
        exposures, count = _number(words[1]), _number(words[2])
        if exposures is None or count is None:
            continue
        out.append(Record(key, exposures, count, index))
    return out


def notes_for(records: list[Record], keys: dict[str, str]) -> tuple[list[Record], list[str]]:
    """Which of a file's records the camera would take, and what to say about the rest.

    The camera drops these silently, which is right for a camera. A program that shows
    you what is on the card has to say it, or the film simply is not there and nothing
    explains why. The size case is the one that bites: the camera keeps 1..99 but the
    shelf can only offer 36, 24 and 12, so a film at 20 appears in the supply and
    cannot be loaded at any size.
    """
    kept: list[Record] = []
    said: list[str] = []
    for record in records:
        if not (1 <= record.exposures <= MAX_EXPOSURES):
            said.append(f"line {record.line}: {record.exposures} exposures is out of range, "
                        f"so the camera passes the line over")
            continue
        if record.key not in keys:
            said.append(f"line {record.line}: no film is keyed {record.key!r}, so the camera "
                        f"drops the line and the film will not be in the supply")
            continue
        if record.exposures not in SIZES:
            said.append(f"line {record.line}: {keys[record.key]} in {record.exposures}s — the "
                        f"shelf can only offer 36, 24 and 12, so this film will be listed "
                        f"and cannot be loaded")
        if not (0 <= record.count <= MAX_CANS):
            said.append(f"line {record.line}: {record.count} cans is out of range, so the "
                        f"camera passes the line over")
            continue
        if any(k.key == record.key and k.exposures == record.exposures for k in kept):
            said.append(f"line {record.line}: {keys[record.key]} in {record.exposures}s is "
                        f"named twice and the second line is ignored")
            continue
        kept.append(record)
    return kept, said


def read(card) -> Supply:
    """A card's supply, read exactly as ``fos_supply_load`` reads it."""
    supply = Supply(card=None if card is None else Path(card))
    keys = catalogue()
    ml = find_ml(card) if card is not None else None
    if ml is None:
        return supply

    list_file = ml / TXT
    if list_file.is_file():
        text, ascii_clean = _read(list_file)
        if not ascii_clean:
            supply.notes.append(f"{ml.name}/{TXT} is not plain ASCII; anything that is not "
                                f"is passed over")
        records = parse(text)
        supply.records = len(records)
        kept, said = notes_for(records, keys)
        supply.notes.extend(said)
        if len(kept) > MAX_ENTRIES:
            supply.notes.append(f"{len(kept)} lines name cans and the camera's list holds "
                                f"{MAX_ENTRIES}; the rest are ignored")
            kept = kept[:MAX_ENTRIES]
        supply.cans = [Can(r.key, r.exposures, r.count) for r in kept]
        # a header alone is no list, and neither is a list of lines that all failed
        supply.present = bool(supply.cans)

    use_file = ml / USE
    if use_file.is_file():
        supply.use_present = True
        if supply.present:
            text, _ = _read(use_file)
            for record in parse(text):
                can = supply.find(record.key, record.exposures)
                if can is None:
                    if record.count > 0 and record.key in keys:
                        supply.notes.append(
                            f"{ml.name}/{USE} has spent {record.count} of {keys[record.key]} "
                            f"in {record.exposures}s, which this supply does not name; it is "
                            f"ignored")
                    continue
                if 0 < record.count < 1000:
                    can.used += record.count
            for can in supply.cans:
                if can.used > can.cans:
                    can.used = can.cans          # no more can be taken than there were
    return supply


def _read(path: Path) -> tuple[str, bool]:
    """The whole of a file, and whether it was plain ASCII.

    Read as bytes and cut at ``SUP_BUF``, as the camera's own buffer does, so a card
    with junk on the end behaves here the way it will there.
    """
    with open(path, "rb") as handle:
        raw = handle.read(MAX_BYTES - 1)
    text = raw.decode("ascii", errors="replace")
    return text, "\ufffd" not in text


def find_ml(folder) -> Path | None:
    """The card's ``ML`` folder for a folder somebody opened.

    A source is the folder of RAW files (``100CANON``) or a copy of the card, so these
    are looked for in the folder, then its parents: the card's root is one or two steps
    up from the frames.
    """
    if folder is None:
        return None
    path = Path(folder)
    if path.is_file():
        path = path.parent
    for _ in range(4):
        if path.name.upper() == ML:
            return path
        for child in path.iterdir() if path.is_dir() else ():
            if child.is_dir() and child.name.upper() == ML:
                return child
        if path.parent == path:
            break
        path = path.parent
    return None


# --- the writer ----------------------------------------------------------------


def format(rows) -> str:
    """The text of a list: the header, then a line a record, ``\\n`` endings.

    A record may be a :class:`Can` (with ``cans`` as its count) or a ``(key, exposures,
    count)`` triple, so an order being composed needs no ceremony.
    """
    lines = [HEADER]
    for row in rows:
        if isinstance(row, Can):
            key, exposures, count = row.key, row.exposures, row.cans
        else:
            key, exposures, count = row
        lines.append(f"{key} {int(exposures)} {int(count)}")
    return "\n".join(lines) + "\n"


def check(rows, keys: dict[str, str] | None = None) -> list[Can]:
    """What would be written, or a :class:`SupplyError` naming what is wrong.

    Nothing is dropped here. A program that quietly removes a film from an order
    because it does not recognise the key is worse than one that refuses: the film
    would be bought, paid for, and not in the supply.
    """
    keys = catalogue() if keys is None else keys
    out: list[Can] = []
    for row in rows:
        if isinstance(row, Can):
            key, exposures, count = row.key, row.exposures, row.cans
        else:
            key, exposures, count = row
        key = str(key).strip()
        if key not in keys:
            raise SupplyError(f"{key!r} is not a film key the camera knows, so it would be "
                              f"dropped from the supply")
        if int(exposures) not in SIZES:
            raise SupplyError(f"{exposures} exposures is not a can size the shelf offers — "
                              f"36, 24 or 12")
        if not (0 <= int(count) <= MAX_CANS):
            raise SupplyError(f"{count} cans is outside what the camera will read, 0 to "
                              f"{MAX_CANS}")
        if any(c.key == key and c.exposures == int(exposures) for c in out):
            raise SupplyError(f"{keys[key]} in {int(exposures)}s is in the order twice")
        out.append(Can(key, int(exposures), int(count)))
    if len(out) > MAX_ENTRIES:
        raise SupplyError(f"{len(out)} lines is more than the camera's list holds "
                          f"({MAX_ENTRIES})")
    return out


@dataclass
class Wrote:
    """What a write did, for the screen to say without guessing."""

    path: Path
    lines: int
    cans: int
    forgot: Path | None = None
    by_rename: bool = True


def write(card, rows, forget_spent: bool = True) -> Wrote:
    """Write the list to the card, and put the spend behind it.

    Whole file, never appended: built in memory, written to ``FILMSUP.NEW``, closed,
    and then put in place by a rename — which is what keeps a card pulled mid-write
    from being read as a supply. ``os.replace`` is a rename that overwrites, so it
    needs no window in between; where a card's filesystem will not take it, the
    documented two-step (delete, then rename) is used instead and said so.

    Then, and only then, ``FILMSUP.USE`` is deleted, which makes this a new order: a
    crash before this line leaves the old spend clamped against the new list, costing
    nothing and giving no free film. The other order — spend first, list second —
    would leave the old list with nothing spent on it, which is a supply nobody
    bought.
    """
    if card is None:
        raise SupplyError("no card to write to")
    ml = find_ml(card)
    if ml is None:
        raise SupplyError(f"no {ML} folder in {Path(card)}: this is not a card the film "
                          f"mode reads")
    cans = check(rows)
    if not cans:
        raise SupplyError("a supply with no cans in it is not a supply — delete it instead")
    text = format(cans)
    if len(text.encode("ascii")) >= MAX_BYTES:
        raise SupplyError(f"the list is longer than the {MAX_BYTES} bytes the camera reads")

    new = ml / NEW
    list_file = ml / TXT
    try:
        with open(new, "wb") as handle:
            handle.write(text.encode("ascii"))
            handle.flush()
            os.fsync(handle.fileno())
        by_rename = True
        try:
            os.replace(new, list_file)
        except OSError:
            # a card that will not replace in one step: the camera's own order, delete
            # the old file and rename the new one over it
            by_rename = False
            if list_file.exists():
                list_file.unlink()
            new.rename(list_file)
    except OSError as error:
        raise SupplyError(f"the card would not take the list: {error}") from error

    forgot = None
    if forget_spent:
        use = ml / USE
        try:
            if use.exists():
                use.unlink()
                forgot = use
        except OSError as error:
            # the list is written and in place; the spend is still there. Not an error
            # the caller can undo, and the next write will try again.
            raise SupplyError(f"the list was written, but {USE} would not go: {error}") from error
    return Wrote(path=list_file, lines=len(cans), cans=sum(c.cans for c in cans),
                 forgot=forgot, by_rename=by_rename)


def forget(card) -> Path | None:
    """Delete what the camera has spent, and nothing else.

    This is for topping a supply up rather than replacing it: raising a count in the
    list leaves the spend alone, and the spend on a film you have restocked is what
    makes its cans look used. Nothing here is recoverable on the card.
    """
    ml = find_ml(card)
    if ml is None:
        return None
    use = ml / USE
    if not use.exists():
        return None
    try:
        use.unlink()
    except OSError as error:
        raise SupplyError(f"{USE} would not go: {error}") from error
    return use


@dataclass
class Deleted:
    """What a delete took off the card."""

    took: list[Path]

    def __bool__(self) -> bool:
        return bool(self.took)

    def __str__(self) -> str:
        return ", ".join(f"{p.parent.name}/{p.name}" for p in self.took)


def delete(card) -> Deleted:
    """Take the supply off the card: the list first, then the spend.

    The order is the same rule as writing one, for the same reason. Left the other way
    round, a card would carry a spend with no list, and the next list written to it
    would have yesterday's cans clamped off it.
    """
    ml = find_ml(card)
    if ml is None:
        return Deleted([])
    took: list[Path] = []
    for name in (TXT, USE):
        path = ml / name
        try:
            if path.exists():
                path.unlink()
                took.append(path)
        except OSError as error:
            raise SupplyError(f"{name} would not go: {error}") from error
    return Deleted(took)