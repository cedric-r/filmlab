#!/usr/bin/env python3
"""What PyPy would have to be able to install, read off PyPI's own index.

The question "would PyPy be faster" only matters if PyPy can run the thing, and this
program is PySide6 (the window), rawpy (which is libraw, for the CR2 samples), numpy,
Pillow, tifffile -- and numpy 2 in particular, whose scalar-promotion rules the
engine's integer arithmetic leans on.

For each package: whether it publishes wheels tagged for PyPy (a compiled extension
built for it), or a pure-Python wheel that any interpreter can use, or only wheels for
CPython -- in which case pip on PyPy has nothing to install.
"""

import json
import re
import urllib.request

PACKAGES = ["PySide6", "rawpy", "numpy", "Pillow", "tifffile", "numba"]


def files(name):
    req = urllib.request.Request(
        f"https://pypi.org/simple/{name}/",
        headers={"Accept": "application/vnd.pypi.simple.v1+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return [f["filename"] for f in json.load(r)["files"]]


def version_key(v):
    return [int(p) if p.isdigit() else 0 for p in re.split(r"[.\-+]", v)[:3]]


print()
print(f"  {'package':10} {'files':>6}  {'for PyPy':>8}  {'pure python':>11}   verdict")
for p in PACKAGES:
    try:
        names = files(p)
    except Exception as e:                                     # noqa: BLE001
        print(f"  {p:10} {'?':>6}  {'?':>8}  {'?':>11}   index unreadable: {e}")
        continue
    pp = [n for n in names if re.search(r"-(pp|pypy)", n)]
    pure = [n for n in names if n.endswith("-none-any.whl")]
    if pp:
        newest = sorted((re.search(r"-(pp\d+)", n).group(1), n.split("-")[1]) for n in pp
                        if re.search(r"-(pp\d+)", n))
        tags = sorted({t for t, _ in newest})
        vers = sorted({v for _, v in newest}, key=version_key)
        verdict = f"installs on PyPy ({','.join(tags)}), latest {vers[-1]}"
    elif pure:
        verdict = "pure Python, so PyPy can use it"
    else:
        verdict = "CPython only -- pip on PyPy has nothing to install"
    print(f"  {p:10} {len(names):6}  {len(pp):8}  {len(pure):11}   {verdict}")

# and the one that matters most: which numpy a PyPy would end up with
names = files("numpy")
pp = sorted({n.split("-")[1] for n in names if re.search(r"-pp\d+", n)}, key=version_key)
cp2 = sorted({n.split("-")[1] for n in names
              if re.search(r"-cp3\d+-", n) and n.split("-")[1].startswith("2.")}, key=version_key)
print()
print(f"  numpy with a PyPy wheel:   {', '.join(pp) or 'none'}")
print(f"  numpy 2.x for CPython:     {cp2[-1] if cp2 else 'none'} ... {cp2[0] if cp2 else ''}")
