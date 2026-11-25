#!/usr/bin/env python3
"""Track mfilm as filmlab's engine reference, and keep its oracle honest.

filmlab's engine is mfilm's arithmetic, not our own idea of it, so the thing the
engine is checked against has to be a *specific* mfilm, named by commit, and it
has to be re-checkable when that mfilm moves.

**The source is Cedric's fork, not upstream.** Upstream `HNGSeries` deletes the
branches the develop work lives on; `cedric-r/mfilm-canon-film-simulation` still
holds them. Both `main`s are the same commit and every shared branch matches, so
the fork is strictly the more complete of the two for this purpose.

    tools/mfilm-reference.py status          # has the branch moved since we pinned it?
    tools/mfilm-reference.py sync            # fetch the pin, build devtest, remake the corpus
    tools/mfilm-reference.py verify          # is the corpus on disk the corpus we pinned?

`sync` needs a C compiler and the network; `verify` needs neither, and is what
runs before a commit. Nothing here is committed except `reference.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERIFY = ROOT / "verification"
MANIFEST = VERIFY / "reference.json"
WORK = VERIFY / "mfilm"                       # the checkout; not committed

# --- what is pinned (rewritten by `sync`) ---------------------------------

DEFAULTS = {
    "repo": "https://github.com/cedric-r/mfilm-canon-film-simulation.git",
    "branch": "darkroom-grain-size",
    "upstream": "https://github.com/HNGSeries/mfilm-canon-film-simulation.git",
    "raw": "ml-dev/films/sample/SAMPLE.CR2",
    "film": "portra400",
    "env": {"FOS_MIX": "1", "FOS_SIZE": "2"},
    "artifacts": [],
    "tables": {},
}


def run(cmd, cwd=None, env=None, check=True, quiet=False):
    if not quiet:
        print("  $", " ".join(str(c) for c in cmd))
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if check and p.returncode != 0:
        sys.stderr.write(p.stdout[-2000:] + p.stderr[-2000:])
        raise SystemExit(f"failed: {' '.join(str(c) for c in cmd)}")
    return p


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def table_digest(tables: list[Path]) -> str:
    """One digest over the whole set, name and contents both."""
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
        return 0
    if tip == m.get("commit"):
        print(f"tip    : {tip[:10]}  — unchanged")
        return 0
    print(f"tip    : {tip[:10]}  — MOVED. Re-read the develop spec before syncing:")
    print("         git log --oneline %s..%s -- ml-dev/DEVELOPING.md ml-dev/filmos/fos_dev.c"
          % (m.get("commit", "")[:10], tip[:10]))
    return 1


def cmd_sync(args):
    m = dict(DEFAULTS)
    commit = args.commit or branch_tip(DEFAULTS["repo"], DEFAULTS["branch"])
    if not commit:
        raise SystemExit("could not resolve the branch tip; pass --commit")
    m["commit"] = commit
    ref = args.ref or commit

    print(f"fetching {m['repo']} {ref}")
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.parent.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "-q", str(WORK)])
    run(["git", "-C", str(WORK), "remote", "add", "origin", m["repo"]])
    run(["git", "-C", str(WORK), "fetch", "-q", "--depth", "1", "origin", ref])
    run(["git", "-C", str(WORK), "checkout", "-q", "FETCH_HEAD"])
    m["commit_date"] = run(
        ["git", "-C", str(WORK), "log", "-1", "--format=%ad", "--date=short"],
        quiet=True).stdout.strip()

    sim = WORK / "ml-dev" / "filmos" / "sim"
    print("building mfilm's own devtest")
    run(["make", "out/devtest"], cwd=sim)

    print("regenerating the corpus")
    tables = VERIFY / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    for old in tables.glob("*.LUT"):
        old.unlink()
    run([str(sim / "out" / "devtest"), "-T", str(tables)], cwd=sim, quiet=True)

    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", **m["env"]}
    jpg = VERIFY / "portra400-large.jpg"
    fop = VERIFY / "portra400-screen.FOP"
    ppm = VERIFY / "portra400-screen.ppm"
    env = {**env, "FOS_JPEG": str(jpg)}
    run([str(sim / "out" / "devtest"), "-f", m["film"],
         str(WORK / m["raw"]), str(fop), str(ppm)], cwd=sim, env=env)

    m["artifacts"] = [{"name": p.name, "sha256": sha256(p)}
                      for p in (jpg, fop, ppm)]
    lut = sorted(tables.glob("*.LUT"))
    m["tables"] = {"count": len(lut), "digest": table_digest(lut)}
    MANIFEST.write_text(json.dumps(m, indent=2, sort_keys=False) + "\n")
    print(f"wrote {MANIFEST.relative_to(ROOT)}")
    return cmd_verify(args)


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
        ok = got == art["sha256"]
        print(f"  {'ok      ' if ok else 'CHANGED '} {art['name']}  {got[:16]}")
        bad += 0 if ok else 1

    tables = sorted((VERIFY / "tables").glob("*.LUT"))
    want = m.get("tables", {})
    if len(tables) != want.get("count"):
        print(f"  CHANGED  tables: {len(tables)} on disk, {want.get('count')} pinned")
        bad += 1
    elif table_digest(tables) != want.get("digest"):
        print("  CHANGED  tables: the set differs from the pin")
        bad += 1
    else:
        print(f"  ok       tables: {len(tables)} files, digest {want['digest'][:16]}")

    print(f"\n{m['branch']} @ {m['commit'][:10]} — "
          f"{'verified' if not bad else str(bad) + ' problem(s)'}")
    return 1 if bad else 0


def cmd_where(args):
    """Where the checkout is, for another tool to use."""
    print(WORK)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="has the fork's branch moved since we pinned it?")
    s = sub.add_parser("sync", help="fetch the pin, build devtest, remake the corpus")
    s.add_argument("--commit", help="a commit to pin instead of the branch tip")
    s.add_argument("--ref", help="what to fetch (defaults to the commit)")
    sub.add_parser("verify", help="is the corpus the corpus we pinned?")
    sub.add_parser("where", help="print the checkout path")
    args = ap.parse_args(argv)
    return {"status": cmd_status, "sync": cmd_sync,
            "verify": cmd_verify, "where": cmd_where}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
