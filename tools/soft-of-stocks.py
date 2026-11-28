"""What softness does mfilm give each stock, and is any of it a default rather than a value?

`films.py` is the lab's source of truth. It is Python, so this reads it with `ast` rather than a
regex: every `dict(...)` under the FILMS mapping, with `soft` where the entry states one, and the
generator's fallback where it does not, which is the number the camera's C never sees and our
import never carried.

    soft-of-stocks.py PATH/TO/films.py
"""
import ast
import json
import sys
from pathlib import Path

SRC = Path(sys.argv[1])
REPO = Path('/home/cedric/workspace/filmlab')
OURS = {r['key'] for r in json.loads((REPO / 'filmlab/engine/stocks.json').read_text())['stocks']}
tree = ast.parse(SRC.read_text())


def dict_items(node: ast.Dict):
    out = {}
    for k, v in zip(node.keys, node.values):
        if isinstance(k, ast.Constant) and isinstance(k.value, str):
            out[k.value] = v
    return out


# find the mapping of key -> dict(...) for the films
films: dict[str, dict] = {}
softs: dict[str, float | None] = {}
for node in ast.walk(tree):
    if isinstance(node, ast.Dict):
        for k, v in zip(node.keys, node.values):
            if (isinstance(k, ast.Constant) and isinstance(k.value, str)
                    and isinstance(v, ast.Call) and getattr(v.func, 'id', '') == 'dict'):
                films[k.value] = {kw.arg: kw.value for kw in v.keywords if kw.arg}
    if isinstance(node, ast.Assign):
        # a defaults dict, if the file has one: DEFAULTS = dict(soft=..., ...)
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id.isupper() and isinstance(node.value, ast.Call) \
                    and getattr(node.value.func, 'id', '') == 'dict':
                films.setdefault(f'__{target.id}', {kw.arg: kw.value for kw in node.value.keywords if kw.arg})


def const(v):
    return v.value if isinstance(v, ast.Constant) else None


defaults = {k: const(v) for k, v in films.pop('__DEFAULTS', {}).items()}
print(f"\n  {len(films)} stocks in {SRC.name}; defaults {defaults or 'none'}")

have, miss = [], []
for key, kw in films.items():
    soft = const(kw.get('soft')) if 'soft' in kw else None
    if soft is None:
        miss.append(key)
    else:
        have.append((key, soft))
print(f"  {len(have)} state a soft, {len(miss)} do not"
      + (f" (falling back to {defaults.get('soft')})" if miss else ""))
print(f"\n  {'stock':16s} {'soft':>6s}   ours?")
for key, soft in sorted(have):
    print(f"  {key:16s} {soft:6.2f}   {'yes' if key in OURS else 'not one of the 68'}")
if miss:
    print(f"\n  no soft of their own: {', '.join(sorted(miss)[:12])}"
          + (" ..." if len(miss) > 12 else ""))

spread = sorted({s for _, s in have})
print(f"\n  the values in use: {spread}")
print(f"  ours that have one: {sum(1 for k, _ in have if k in OURS)} of {len(OURS)}")
missing_ours = sorted(OURS - {k for k, _ in have})
print(f"  ours without a value in this file: {missing_ours[:10]}"
      + (f" (+{len(missing_ours) - 10} more)" if len(missing_ours) > 10 else ""))