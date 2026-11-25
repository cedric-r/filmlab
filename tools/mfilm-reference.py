#!/usr/bin/env python3
"""Track mfilm as filmlab's engine reference, and keep its oracle honest.

filmlab's engine is mfilm's arithmetic, not our own idea of it, so the thing the
engine is checked against has to be a *specific* mfilm, named by commit, and it
has to be re-checkable when that mfilm moves.

**The source is Cedric's fork, not upstream.** Upstream `HNGSeries` deletes the
branches the develop work lives on; `cedric-r/mfilm-canon-film-simulation` still
holds them. Both `main`s are the same commit and every shared branch matches, so
the fork is strictly the more complete of the two for this purpose.

There are two things to keep, and they come from different places:

* **the arithmetic** — the pinned branch, built with mfilm's own `Makefile` into
  `devtest`, run once per print size, so mfilm's own **Medium** and **Large**
  prints are both kept as oracles (`check-develop.py` holds each to its own);
* **the colour** — mfilm's **release** asset `M-Film-<tag>-tables.zip`, which
  holds the 68 `LOOKnn.LUT` the card actually ships, baked from `.cube` files.
  Only upstream publishes releases, the fork does not. The sample frame is
  developed **with these** (`FOS_LUT_DIR`), not with `FOS_MIX`: for 63 of the 68
  films the look-mixed table is a different picture.

Both matter, and they are not the same tables: the look-mixed ones are the right
colour for only five films, and the shipped ones are the real colour.

    tools/mfilm-reference.py status          # has the branch moved since we pinned it?
    tools/mfilm-reference.py sync            # fetch the pin, build devtest, remake both sets
    tools/mfilm-reference.py verify          # is what is on disk what we pinned?

`sync` needs a C compiler and the network; `verify` needs neither, and is what
runs before a commit. Nothing here is committed except `reference.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

VERIFY = ROOT / "verification"
MANIFEST = VERIFY / "reference.json"
WORK = VERIFY / "mfilm"                    # the checkout; not committed
MIXED = VERIFY / "tables"                  # devtest -T; not committed
SHIPPED = VERIFY / "tables-shipped"        # the release asset; not committed

# --- what is pinned (rewritten by `sync`) ---------------------------------

DEFAULTS = {
    "repo": "https://github.com/cedric-r/mfilm-canon-film-simulation.git",
    "branch": "darkroom-grain-size",
    "upstream": "https://github.com/HNGSeries/mfilm-canon-film-simulation.git",
    "raw": "ml-dev/films/sample/SAMPLE.CR2",
    "film": "portra400",
    # FOS_SIZE is per pass (`_look_mixed`): devtest develops at one size a run
    "env": {},                         # and FOS_LUT_DIR: the card's own tables
    # where the card's own tables come from; releases exist upstream only
    "release": {"repo": "https://github.com/HNGSeries/mfilm-canon-film-simulation",
                "tag": "v0.2.4", "asset": "M-Film-0.2.4-tables.zip"},
    "artifacts": [],
    "tables": {},
    "shipped": {},
}


def run(cmd, cwd=None, env=None, check=True, quiet=False):
    if not quiet:
        print("  $", " ".join(str(c) for c in cmd))
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if check and p.returncode != 0:
        sys.stderr.write(p.stdout[-2000:] + p.stderr[-2000:])
        raise SystemExit(f"failed: {' '.join(str(c) for c in cmd)}")
    return p


def download(url: str) -> bytes:
    """curl if it is there (Python's certificates are a common trap), else urllib."""
    if shutil.which("curl"):
        p = subprocess.run(["curl", "-fsSL", url], capture_output=True)
        if p.returncode == 0:
            return p.stdout
    with urllib.request.urlopen(url) as resp:
        return resp.read()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def table_digest(tables: list[Path]) -> str:
    """One digest over a whole set, name and contents both."""
    h = hashlib.sha256()
    for p in sorted(tables, key=lambda p: p.name):
        h.update(p.name.encode())
        h.update(b"\0")
        h.update(bytes.fromhex(sha256(p)))
    return h.hexdigest()


def read_manifest() -> dict:
    if MANIFEST.exists():
        return json.loads(MANIFEST.read_text())
    return dict(DEFAULTS)


def branch_tip(repo: str, branch: str) -> str | None:
    p = run(["git", "ls-remote", "--heads", repo, branch], check=False, quiet=True)
    for line in p.stdout.splitlines():
        sha, _, ref = line.partition("\t")
        if ref.strip() == f"refs/heads/{branch}":
            return sha.strip()
    return None


# --- commands -------------------------------------------------------------


def cmd_status(args):
    m = read_manifest()
    if not m.get("commit"):
        print("no pin yet — run: tools/mfilm-reference.py sync")
        return 0
    print(f"pinned : {m['branch']} @ {m.get('commit', '?')[:10]}  ({m.get('commit_date', '?')})")
    print(f"         {m['repo']}")
    tip = branch_tip(m["repo"], m["branch"])
    if tip is None:
        print("tip    : (could not reach the fork — offline, or the branch is gone)")
    elif tip == m.get("commit"):
        print(f"tip    : {tip[:10]}  — unchanged")
    else:
        print(f"tip    : {tip[:10]}  — MOVED. Re-read the develop spec before syncing:")
        print(f"         git log --oneline {m.get('commit', '')[:10]}..{tip[:10]} "
              f"-- ml-dev/DEVELOPING.md ml-dev/filmos/fos_dev.c")
    rel = m.get("release", {})
    shipped = m.get("shipped", {})
    if shipped:
        print(f"tables : {shipped.get('count')} shipped from {rel.get('tag')} "
              f"({rel.get('asset')})")
    return 0


def _fetch_tree(m: dict, ref: str):
    """The pinned checkout, in WORK."""
    print(f"fetching {m['repo']} {ref}")
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "-q", str(WORK)])
    run(["git", "-C", str(WORK), "remote", "add", "origin", m["repo"]])
    run(["git", "-C", str(WORK), "fetch", "-q", "--depth", "1", "origin", ref])
    run(["git", "-C", str(WORK), "checkout", "-q", "FETCH_HEAD"])
    m["commit_date"] = run(["git", "-C", str(WORK), "log", "-1", "--format=%ad", "--date=short"],
                           quiet=True).stdout.strip()
    return WORK / "ml-dev" / "filmos" / "sim"


def _look_mixed(m: dict, sim: Path):
    """`devtest -T`: the look-mixed tables, and the sample frame."""
    print("building mfilm's own devtest")
    run(["make", "out/devtest"], cwd=sim)

    print("regenerating the look-mixed tables and the sample frame")
    if MIXED.exists():
        shutil.rmtree(MIXED)
    MIXED.mkdir(parents=True)
    run([str(sim / "out" / "devtest"), "-T", str(MIXED)], cwd=sim, quiet=True)

    # FOS_LUT_DIR, not FOS_MIX: develop with the tables the card ships, which is
    # the colour the camera and Darkrooms make. FOS_MIX would mix them from the
    # look, and for 63 of the 68 films that is a different picture.
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "FOS_LUT_DIR": str(SHIPPED), **m["env"]}
    jpg = VERIFY / f"{m['film']}-large.jpg"
    medium = VERIFY / f"{m['film']}-medium.jpg"
    fop = VERIFY / "portra400-screen.FOP"
    ppm = VERIFY / "portra400-screen.ppm"
    # FOS_DUMP_LIN/FOS_DUMP_CUT are the frame *before* the scanner and the film:
    # three int32 a pixel (4096 = 1.0, scene-linear sRGB), and a byte a pixel of
    # where a colour reached the frame's own clip. They are how the raw path and
    # steps 1-4 are checked on their own, without the film in the way.
    lin = VERIFY / "portra400-lin.raw"
    cut = VERIFY / "portra400-cut.raw"
    env["FOS_DUMP_LIN"] = str(lin)
    env["FOS_DUMP_CUT"] = str(cut)

    # devtest develops at one size a run -- FOS_SIZE 2 for Large, 1 for Medium --
    # and the JPEG it writes is the *big* print in full colour, the only
    # full-colour of a size mfilm ever puts on disk. The screen's print comes out
    # of both runs and must come out the same: it is drawn from the frame alone,
    # and the big print is made after it. (The .FOP and the .ppm below are its
    # palette-quantised form, so they are pinned but are not a size's oracle.)
    with tempfile.TemporaryDirectory() as tmp:
        for size, target, ofop, oppm in (("2", jpg, fop, ppm),
                                         ("1", medium, Path(tmp) / "m.FOP",
                                          Path(tmp) / "m.ppm")):
            env["FOS_SIZE"] = size
            env["FOS_JPEG"] = str(target)
            run([str(sim / "out" / "devtest"), "-f", m["film"], str(WORK / m["raw"]),
                 str(ofop), str(oppm)], cwd=sim, env=env)
            if ofop != fop and (sha256(ofop) != sha256(fop) or sha256(oppm) != sha256(ppm)):
                raise SystemExit("the screen's print changed with the big print's size")

    m["artifacts"] = [{"name": p.name, "sha256": sha256(p)}
                      for p in (jpg, medium, fop, ppm, lin, cut)]
    lut = sorted(MIXED.glob("*.LUT"))
    m["tables"] = {"count": len(lut), "digest": table_digest(lut)}


def _shipped_tables(m: dict):
    """The release asset: the 68 tables the card actually ships."""
    rel = m["release"]
    url = f"{rel['repo']}/releases/download/{rel['tag']}/{rel['asset']}"
    print(f"downloading the shipped tables: {rel['tag']}/{rel['asset']}")
    blob = download(url)
    rel["sha256"] = hashlib.sha256(blob).hexdigest()

    if SHIPPED.exists():
        shutil.rmtree(SHIPPED)
    SHIPPED.mkdir(parents=True)
    verified = 0
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = z.namelist()
        for name in names:
            if name.upper().endswith(".LUT"):
                (SHIPPED / Path(name).name).write_bytes(z.read(name))
        # the asset carries its own SHA256SUMS, and we believe it only after checking
        if "SHA256SUMS" in names:
            for line in z.read("SHA256SUMS").decode().splitlines():
                line = line.strip()
                if not line:
                    continue
                want, name = line.split(None, 1)
                p = SHIPPED / Path(name.lstrip("*")).name
                if p.is_file() and sha256(p) == want:
                    verified += 1
    rel["sha256sums_verified"] = verified

    luts = sorted(SHIPPED.glob("*.LUT"))
    m["shipped"] = {"count": len(luts), "digest": table_digest(luts)}
    print(f"  {len(luts)} tables -> {SHIPPED.relative_to(ROOT)}, "
          f"{verified} checked against the asset's own SHA256SUMS")


def cmd_sync(args):
    m = dict(DEFAULTS)
    commit = args.commit or branch_tip(DEFAULTS["repo"], DEFAULTS["branch"])
    if not commit:
        raise SystemExit("could not resolve the branch tip; pass --commit")
    m["commit"] = commit
    sim = _fetch_tree(m, args.ref or commit)
    _shipped_tables(m)                 # first: the development reads these
    _look_mixed(m, sim)
    MANIFEST.write_text(json.dumps(m, indent=2) + "\n")
    print(f"wrote {MANIFEST.relative_to(ROOT)}")
    return cmd_verify(args)


def _check(name: str, files: list[Path], want: dict) -> int:
    if len(files) != want.get("count"):
        print(f"  CHANGED  {name}: {len(files)} on disk, {want.get('count')} pinned")
        return 1
    digest = table_digest(files)
    if digest != want.get("digest"):
        print(f"  CHANGED  {name}: the set differs from the pin")
        return 1
    print(f"  ok       {name}: {len(files)} files, digest {digest[:16]}")
    return 0


def cmd_verify(args):
    m = read_manifest()
    if not m.get("commit"):
        raise SystemExit("no pin yet — run sync first")
    bad = 0
    for art in m.get("artifacts", []):
        p = VERIFY / art["name"]
        if not p.exists():
            print(f"  MISSING  {art['name']}")
            bad += 1
            continue
        got = sha256(p)
        print(f"  {'ok      ' if got == art['sha256'] else 'CHANGED '} {art['name']}  {got[:16]}")
        bad += got != art["sha256"]
    bad += _check("look-mixed tables", sorted(MIXED.glob("*.LUT")), m.get("tables", {}))
    if m.get("shipped"):
        bad += _check("shipped tables", sorted(SHIPPED.glob("*.LUT")), m["shipped"])
    print(f"\n{m['branch']} @ {m['commit'][:10]}, release {m.get('release', {}).get('tag')} — "
          f"{'verified' if not bad else str(bad) + ' problem(s)'}")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="has the fork's branch moved since we pinned it?")
    s = sub.add_parser("sync", help="fetch the pin, build devtest, remake both table sets")
    s.add_argument("--commit", help="a commit to pin instead of the branch tip")
    s.add_argument("--ref", help="what to fetch (defaults to the commit)")
    sub.add_parser("verify", help="is what is on disk what we pinned?")
    args = ap.parse_args(argv)
    return {"status": cmd_status, "sync": cmd_sync, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
