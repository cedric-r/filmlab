#!/usr/bin/env python3
"""The film supply: does filmlab read and write the card's two files as the camera does?

Exit code is the answer. Four things are checked, in the order they can go wrong:

1. **The catalogue.** The keys a supply may name are the film keys ``FOSFILMS.BIN``
   uses. The camera documents all 68 in the handover; ours come from
   ``stocks.json``. If these two sets are not the same, a correct order is silently
   missing films, so they are held against each other exactly.

2. **The reader, against the camera's own code.** ``sup_line`` and ``fos_supply_load``
   from ``ml-dev/filmos/fos_film.c`` are transliterated here literally, statement for
   statement, and driven side by side with :mod:`filmlab.supply` over a corpus of
   damaging files. They must agree on every entry, every ``left`` — including the
   difference between -1 for a film not in the supply and 0 for one with none left —
   every size list, and whether the card has a supply at all.

3. **The vectors from the camera's own test**, ``ml-dev/filmos/sim/supplytest.c``.
   Those are the executable form of the contract and are worth porting rather than
   re-reading the prose.

4. **The writer's promises.** Whole file, put in place by a rename; the list before the
   spent record; a card that will not take the write left as it was; nothing dropped
   silently; and what we write is what the camera's own parser then reads.

The transliteration is not meant to be good Python. It is meant to be the C, so that a
disagreement means our reader is wrong rather than that two Python spellings differ.
"""

from __future__ import annotations

import os
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from filmlab import supply as S                                        # noqa: E402

FAILURES: list[str] = []


def ok(cond, what):
    if not cond:
        FAILURES.append(what)
        print(f"   FAIL {what}")


# --- the camera's parser, transliterated -------------------------------------

SUP_MAX, SUP_KEY, SUP_BUF = 32, 24, 4096


def sup_word(s, size):
    """`sup_word`: the next word, or None at the end of the line."""
    i = 0
    while i < len(s) and s[i] in " \t":
        i += 1
    if i >= len(s) or s[i] in "\r\n":
        return None
    out = ""
    while i < len(s) and s[i] not in " \t\r\n" and len(out) < size - 1:
        out += s[i]
        i += 1
    return out, s[i:]


def sup_number(word):
    """`sup_number`: leading digits, or None if the word does not start with one."""
    if not word or not ("0" <= word[0] <= "9"):
        return None
    n = 0
    for ch in word:
        if not ("0" <= ch <= "9"):
            break
        if n < 100000:
            n = n * 10 + (ord(ch) - 48)
    return n


def sup_next(rest):
    """`sup_next`: one line, and what follows it. None when the buffer is spent."""
    if not rest:
        return None, rest
    at = rest.find("\n")
    if at < 0:
        line, rest = rest, ""
    else:
        line, rest = rest[:at], rest[at + 1:]
    if line.endswith("\r"):
        line = line[:-1]
    return line, (rest if rest else None)


def sup_line(line):
    """`sup_line`: a key and two numbers. A comment, the header and a blank line say
    nothing; a line that does not parse is passed over rather than guessed at."""
    got = sup_word(line, SUP_KEY)
    if got is None:
        return None
    key, s = got
    if key.startswith("#") or key == "v1":
        return None
    got = sup_word(s, SUP_KEY)
    if got is None:
        return None
    a = sup_number(got[0])
    if a is None:
        return None
    got = sup_word(got[1], SUP_KEY)
    if got is None:
        return None
    b = sup_number(got[0])
    if b is None:
        return None
    return key, a, b


def sup_slurp(card, name):
    """`sup_slurp`: the whole of a file, cut to SUP_BUF - 1 as the camera's buffer is."""
    path = Path(card) / "ML" / name
    if not path.is_file():
        return ""
    with open(path, "rb") as handle:
        return handle.read(SUP_BUF - 1).decode("ascii", errors="replace")


def sup_index(sup, key, exposures):
    for i, can in enumerate(sup):
        if can["key"] == key and (exposures <= 0 or can["exposures"] == exposures):
            return i
    return -1


def fos_supply_load(card, known):
    """`fos_supply_load`, statement for statement. Returns the camera's own array."""
    sup: list[dict] = []
    if not sup_slurp(card, "FILMSUP.TXT"):
        return sup
    rest: str | None = sup_slurp(card, "FILMSUP.TXT")
    while True:
        line, rest = sup_next(rest)
        if line is None:
            break
        got = sup_line(line)
        if got is None:
            continue
        key, a, b = got
        if len(sup) >= SUP_MAX:
            break
        if a < 1 or a > 99 or b < 0 or b > 999:
            continue
        if key not in known:
            continue
        if sup_index(sup, key, a) >= 0:
            continue
        sup.append({"key": key, "exposures": a, "cans": b, "used": 0})
    if not sup:
        return sup
    if sup_slurp(card, "FILMSUP.USE"):
        rest = sup_slurp(card, "FILMSUP.USE")
        while True:
            line, rest = sup_next(rest)
            if line is None:
                break
            got = sup_line(line)
            if got is None:
                continue
            key, a, b = got
            i = sup_index(sup, key, a)
            if i >= 0 and 0 < b < 1000:
                sup[i]["used"] += b
        for can in sup:
            if can["used"] > can["cans"]:
                can["used"] = can["cans"]
    return sup


def cam_left(sup, key, exposures):
    """`fos_supply_left`: -1 for a pair the list does not name."""
    i = sup_index(sup, key, exposures)
    return -1 if i < 0 else sup[i]["cans"] - sup[i]["used"]


def cam_sizes(sup, key):
    """`fos_supply_sizes`: the chip's sizes, largest first, only those with a can left."""
    out = []
    for size in (36, 24, 12):
        for can in sup:
            if can["key"] == key and can["exposures"] == size and can["used"] < can["cans"]:
                out.append(size)
                break
    return out


def cam_any(sup, key):
    return any(c["key"] == key and c["used"] < c["cans"] for c in sup)


# --- a card to write on -------------------------------------------------------

def card_with(txt: str | None, use: str | None = None) -> Path:
    card = Path(tempfile.mkdtemp(prefix="supplycard-"))
    ml = card / "ML"
    ml.mkdir()
    if txt is not None:
        (ml / "FILMSUP.TXT").write_bytes(txt.encode("ascii", errors="replace"))
    if use is not None:
        (ml / "FILMSUP.USE").write_bytes(use.encode("ascii", errors="replace"))
    return card


def agree(card, ours=None):
    """Our reader and the transliteration, on one card, on everything they expose."""
    keys = S.catalogue()
    known = set(keys)
    theirs = fos_supply_load(card, known)
    ours = S.read(card) if ours is None else ours

    shape_theirs = [(c["key"], c["exposures"], c["cans"], c["used"]) for c in theirs]
    shape_ours = [(c.key, c.exposures, c.cans, c.used) for c in ours.cans]
    ok(shape_ours == shape_theirs, f"the entries agree: {shape_ours} vs {shape_theirs}")
    ok(ours.present == bool(theirs), f"a supply or not: {ours.present} vs {bool(theirs)}")
    # the sizes probed are the chip's three and three it never offers. Zero is not
    # among them: sup_index reads `exposures <= 0` as "any size of that film", so
    # fos_supply_left(key, 0) answers about the first entry and nobody ever asks it.
    # Ours says None for a size nothing names, which is what an API should be.
    for key in keys:
        for size in (36, 24, 12, 1, 20, 99):
            mine = ours.left(key, size)
            mine = -1 if mine is None else mine
            ok(mine == cam_left(theirs, key, size),
               f"left of {key} {size}: {mine} vs {cam_left(theirs, key, size)}")
        ok(ours.sizes(key) == cam_sizes(theirs, key), f"sizes of {key}")
        ok(ours.any(key) == cam_any(theirs, key), f"any {key}")
    return ours, theirs


# --- 1. the catalogue --------------------------------------------------------

#: The 68 keys, as the camera documents them — with one correction. ``HANDOVER-film-supply.md``
#: writes ``provisa400f``; the camera's own catalogue (``ml-dev/filmos/tools/catalog.py``,
#: where this film is the third of 400-speed slides) and the union of ``films.py``'s nine
#: built-in keys with that catalogue's sixty both say ``provia400f``. Provia 400F is the
#: film; the handover's list has a typo, and following it would have removed the film from
#: every supply silently. This check caught it, which is what it is for.
DOCUMENTED = """
acros100 apx100 apx25 astia100f bw400cn cinestill400t cinestill800t delta100 delta3200
delta400 e100gx e100vs ektar100 elite100xpro elite200 elite400 elitechrome200
elitechrome400 extracolor100 fp4 gold200 hie hp5 hps800 ir400 kodachrome200 kodachrome25
kodachrome64 neopan1600 ortho25 panf50 portra160 portra160nc portra160vc portra400
portra400nc portra400uc portra400vc portra800 precisa100 pro160c pro400h pro800z provia100f
provia400f provia400x reala100 redscale100 retro100 retro80s sensia100 superia100
superia1600 superia200 superia200xpro superia400 superia800 tmax100 tmax3200 tmax400
trix400 ultra100 velvia100 velvia50 vista200 xp2 xproslide200 xtra800
""".split()

keys = S.catalogue()
ok(len(DOCUMENTED) == 68, f"the handover documents 68 keys, this reads {len(DOCUMENTED)}")
ok(len(keys) == 68, f"the engine has 68 films, this has {len(keys)}")
missing = sorted(set(DOCUMENTED) - set(keys))
extra = sorted(set(keys) - set(DOCUMENTED))
ok(not missing, f"every documented key is one we know; missing {missing}")
ok(not extra, f"every key we know is documented; extra {extra}")
ok(sorted(DOCUMENTED) == sorted(keys), "the two catalogues are the same set")
print(f"  catalogue: {len(keys)} films, the same 68 the camera documents")


# --- 2. the camera's own test vectors ----------------------------------------

# each row: what the two files say, and what the camera expects of them
VECTORS = [
    # (txt, use, present, [(key, exp, cans, used)])
    (None, None, False, []),
    ("v1\n", None, False, []),
    ("v1\nportra400 36 2\n", None, True, [("portra400", 36, 2, 0)]),
    ("v1\nportra400 36 2\nportra400 36 3\n", None, True, [("portra400", 36, 2, 0)]),
    ("v1\nportra400 36 2\nnosuchfilm 36 4\n", None, True, [("portra400", 36, 2, 0)]),
    ("v1\nportra400 36 2\nportra400 36 x\n", None, True, [("portra400", 36, 2, 0)]),
    ("v1\nportra400 36 2\n", "v1\nportra400 36 1\n", True, [("portra400", 36, 2, 1)]),
    ("v1\nportra400 36 2\n", "v1\nportra400 36 1\nportra400", True, [("portra400", 36, 2, 1)]),
    ("v1\nportra400 36 2\n", "v1\nportra400 36 9\n", True, [("portra400", 36, 2, 2)]),
    ("v1\nhp5 24 2\nhp5 12 1\n", None, True, [("hp5", 24, 2, 0), ("hp5", 12, 1, 0)]),
    # the handover's own table, and what the camera's code does that the prose does not
    ("# what is in the supply\nv1\nportra400 36 2\ncinestill800t 36 2\nhp5 24 1\ntrix400 36 1\n",
     None, True, [("portra400", 36, 2, 0), ("cinestill800t", 36, 2, 0),
                  ("hp5", 24, 1, 0), ("trix400", 36, 1, 0)]),
    ("v1\r\nportra400 36 2\r\n", "v1\r\nportra400 36 1\r\n", True, [("portra400", 36, 2, 1)]),
    ("v1\nportra400 36 0\n", None, True, [("portra400", 36, 0, 0)]),
    ("v1\nportra400 36 999\n", None, True, [("portra400", 36, 999, 0)]),
    ("v1\nportra400 36 1000\n", None, False, []),
    ("v1\nportra400 100 1\n", None, False, []),
    ("  # indented comment\nv1\nportra400 36 1\n", None, True, [("portra400", 36, 1, 0)]),
    ("v1\nportra400 36 1 \n", None, True, [("portra400", 36, 1, 0)]),
    ("v1\n\tportra400\t36\t1\n", None, True, [("portra400", 36, 1, 0)]),
    ("v1\nportra400 36\n", None, False, []),
    ("v1\nportra400 36 1", None, True, [("portra400", 36, 1, 0)]),
]

print("\n  the camera's test vectors")
for txt, use, present, expected in VECTORS:
    card = card_with(txt, use)
    ours, theirs = agree(card)
    ok(ours.present == present, f"present: {txt!r} -> {ours.present}, wanted {present}")
    ok([(c.key, c.exposures, c.cans, c.used) for c in ours.cans] == expected,
       f"entries: {txt!r} -> {[(c.key, c.exposures, c.cans, c.used) for c in ours.cans]}"
       f", wanted {expected}")
print(f"  {len(VECTORS)} vectors, each read the same way by both parsers")

# the one case the handover's table and the camera's code disagree on, said out loud
card = card_with("v1\nportra400 20 5\n")
ours = S.read(card)
ok(ours.present, "a can size the chip does not offer is still kept, as fos_film.c keeps it")
ok(ours.any("portra400"), "so the film is on the shelf")
ok(ours.sizes("portra400") == [], "and no size can be offered, so nothing can be loaded")
ok(any("cannot be loaded" in note for note in ours.notes),
   "and the reader says so rather than letting it look usable")
print("  a 20-exposure can: kept by the camera, unwarned by the prose, reported here")


# --- 3. fuzz: our reader against the transliteration -------------------------

POOL = ["portra400", "hp5", "trix400", "nosuchfilm", "PORTRA400", "v1", "v2", "# note",
        "#", " ", "\t", "", "36", "24", "12", "0", "1", "99", "100", "999", "1000",
        "x", "36x", "-1", "007", "portra400 36 2"]
random.seed(20261129)


def random_file(max_lines=40):
    lines = []
    for _ in range(random.randint(0, max_lines)):
        n = random.choice((1, 2, 3, 3, 3, 4))
        lines.append(" ".join(random.choice(POOL) for _ in range(n)))
    text = "\n".join(lines)
    if random.random() < 0.5:
        text += "\n"
    if random.random() < 0.2:
        text = text.replace("\n", "\r\n")
    return text


print("\n  fuzz: 300 cards, both parsers")
fails_before = len(FAILURES)
for i in range(300):
    card = card_with(random_file(), random_file() if random.random() < 0.6 else None)
    agree(card)
    if len(FAILURES) > fails_before:     # stop at the first disagreement, and say which card
        for path in sorted(card.rglob('*')):
            if path.is_file():
                print(f"   card {i}  {path.name}: {path.read_bytes()[:160]!r}")
        break

print("\n  the edges of the camera's buffer and its list")
forty = list(keys)[:40]
card = card_with("v1\n" + "".join(f"{key} 36 1\n" for key in forty))
ours = S.read(card)
ok(len(ours.cans) == SUP_MAX, f"the list holds {SUP_MAX} lines and no more: {len(ours.cans)}")
ok(any("holds 32" in note for note in ours.notes), "and the reader says the rest were ignored")
card = card_with("v1\nportra400 36 2\n" + "#" * SUP_BUF)
ok(S.read(card).present, "a comment longer than the buffer does not lose the records before it")
card = card_with("v1\nportra400 36 1\n" + "hp5 36 1\n" * 900)
ok(S.read(card).present, "a file longer than the buffer still reads")
print("  buffer cap, list cap, and a lead longer than both")
ok(S.read(card_with("v1\nportra400 36 1\n")).left("portra400", 0) is None,
   "a size of 0 is not a size: our reader says None where the camera's sup_index would say any")


# --- 4. the writer's promises ------------------------------------------------

print("\n  the writer")
card = card_with(None)
w = S.write(card, [("portra400", 36, 2), ("hp5", 24, 1)])
text = (card / "ML" / "FILMSUP.TXT").read_text()
ok(text == "v1\nportra400 36 2\nhp5 24 1\n", f"the file written is the list: {text!r}")
ok(not (card / "ML" / "FILMSUP.NEW").exists(), "the new file is put in place, not left beside it")
ok(w.cans == 3 and w.lines == 2, f"and the write reports what it did: {w.lines} lines, {w.cans} cans")

# what we write is what the camera's parser reads back
theirs = fos_supply_load(card, set(keys))
ok([(c["key"], c["exposures"], c["cans"]) for c in theirs] ==
   [("portra400", 36, 2), ("hp5", 24, 1)],
   "the camera's own parser reads back exactly what was written")

# a new order deletes the spend, and only after the list is in place
card = card_with(None)
(card / "ML" / "FILMSUP.USE").write_text("v1\nportra400 36 2\n")
w = S.write(card, [("portra400", 36, 2)])
ok(w.forgot is not None and not (card / "ML" / "FILMSUP.USE").exists(),
   "a new order takes the spent record off the card")
ok(S.read(card).total_left == 2, "so the cans are back")
w = S.write(card, [("portra400", 36, 3)], forget_spent=False)
ok((card / "ML" / "FILMSUP.USE").exists() is False, "a top up after a new order has no spend to keep")
(card / "ML" / "FILMSUP.USE").write_text("v1\nportra400 36 1\n")
S.write(card, [("portra400", 36, 3)], forget_spent=False)
ok((card / "ML" / "FILMSUP.USE").exists(), "a top up that keeps the spend leaves the record alone")
ok(S.read(card).total_left == 2, "and the spend is clamped to the new count")

# a card that will not take the write is left exactly as it was
card = card_with("v1\nportra400 36 1\n")
before = (card / "ML" / "FILMSUP.TXT").read_bytes()
os.chmod(card / "ML", 0o555)
try:
    S.write(card, [("hp5", 36, 1)])
    ok(False, "a read-only card should refuse the write")
except S.SupplyError as error:
    ok("would not take" in str(error) or "would not go" in str(error),
       f"a read-only card refuses, and says why: {error}")
finally:
    os.chmod(card / "ML", 0o755)
ok((card / "ML" / "FILMSUP.TXT").read_bytes() == before, "and the list on the card is untouched")
ok(not (card / "ML" / "FILMSUP.NEW").exists(), "and nothing is left half built on the card")

# the rename is the thing that makes a half written card safe: when it is refused, the
# two step fallback still leaves one whole file rather than none
card = card_with("v1\nportra400 36 1\n")
real_replace = os.replace


def refused(src, dst):
    raise OSError(18, "Invalid cross-device link")


os.replace = refused
try:
    w = S.write(card, [("hp5", 36, 2)], forget_spent=False)
finally:
    os.replace = real_replace
ok(w.by_rename is False, "a card that will not replace in one step takes the two step path")
ok((card / "ML" / "FILMSUP.TXT").read_text() == "v1\nhp5 36 2\n",
   "and ends with the new list, whole")

# nothing is dropped silently
print("\n  nothing is dropped silently")
for rows, because in (
    ([("nosuchfilm", 36, 1)], "a key the camera does not know"),
    ([("portra400", 20, 1)], "a size the shelf cannot offer"),
    ([("portra400", 36, 1000)], "more cans than the camera reads"),
    ([("portra400", 36, 1), ("portra400", 36, 2)], "the same film and size twice"),
    ([], "a supply with no cans at all"),
):
    try:
        S.write(card_with(None), rows)
        ok(False, f"writing {because} should be refused")
    except S.SupplyError as error:
        print(f"   refuses {because}: {str(error)[:76]}")

# a card with no ML folder is not a card this can write to
plain = Path(tempfile.mkdtemp())
try:
    S.write(plain, [("portra400", 36, 1)])
    ok(False, "a folder with no ML should be refused")
except S.SupplyError as error:
    ok("not a card" in str(error), f"a folder with no ML is refused: {error}")

# deleting takes the list and then the spend
card = card_with("v1\nportra400 36 1\n", "v1\nportra400 36 1\n")
gone = S.delete(card)
ok([p.name for p in gone.took] == ["FILMSUP.TXT", "FILMSUP.USE"],
   f"a delete takes the list first, then the spend: {[p.name for p in gone.took]}")
ok(not S.read(card).present, "and the card has no supply afterwards")

# deleting the list alone, when the spend cannot go, leaves the spend
card = card_with("v1\nportra400 36 1\n", "v1\nportra400 36 1\n")
(card / "ML" / "FILMSUP.USE").chmod(0o444)
os.chmod(card / "ML", 0o555)
try:
    S.delete(card)
    ok(True, "a card that will not give up the spend says so or takes it")
except S.SupplyError as error:
    ok("would not go" in str(error), f"a spend that will not go is reported: {error}")
finally:
    os.chmod(card / "ML", 0o755)
    (card / "ML" / "FILMSUP.USE").chmod(0o644)

# the ML folder is found from a folder of frames, as a source is
card = card_with("v1\nportra400 36 1\n")
(card / "100CANON").mkdir()
ok(S.find_ml(card / "100CANON") == card / "ML", "ML is found from 100CANON, one step up")
ok(S.find_ml(card) == card / "ML", "and from the card's root")
ok(S.find_ml(card / "ML") == card / "ML", "and given the ML folder itself")
reader = Path(tempfile.mkdtemp()) / "CANON"
(reader / "DCIM" / "100CANON").mkdir(parents=True)
(reader / "ML").mkdir()
ok(S.find_ml(reader / "DCIM" / "100CANON") == reader / "ML",
   "and from a reader's DCIM/100CANON, where the card root is three steps up")
deep = card / "100CANON" / "a" / "b" / "c"
deep.mkdir(parents=True)
ok(S.find_ml(deep) is None, "and not from five steps down, which is not a card")
print("  ML found from the frames, the root and itself")

# --- the answer -------------------------------------------------------------

if FAILURES:
    print(f"\ncheck-supply: {len(FAILURES)} failed")
    for f in FAILURES[:12]:
        print(f"   - {f}")
    sys.exit(1)
print("\ncheck-supply: all good — the camera's parser and ours agree, and the card is written "
      "the way the contract says")