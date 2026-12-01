"""Inspecciona archivos .pickle/.pkl SIN ejecutarlos (pickletools) y lista los objetos globales
que importarían. Rechaza cualquier referencia fuera de una lista permitida (pandas, numpy y
reconstructores estándar), que es la forma en que un pickle malicioso ejecuta código.

Uso: python -I scripts/scan_pickles.py <carpeta>
"""
from __future__ import annotations

import pickletools
import sys
from collections import Counter
from pathlib import Path

ALLOWED_PREFIXES = ("pandas.", "numpy.")
ALLOWED_EXACT = {
    ("builtins", "slice"), ("builtins", "object"), ("builtins", "complex"), ("builtins", "set"),
    ("builtins", "frozenset"), ("builtins", "bytearray"), ("copyreg", "_reconstructor"),
    ("_codecs", "encode"), ("datetime", "datetime"), ("datetime", "timedelta"), ("datetime", "date"),
    ("collections", "OrderedDict"), ("numpy", "dtype"), ("numpy", "ndarray"),
}
STR_OPS = {"SHORT_BINUNICODE", "BINUNICODE", "BINUNICODE8", "UNICODE", "SHORT_BINSTRING", "BINSTRING", "STRING"}


def globals_in(path: Path) -> list[tuple[str, str]]:
    found, stack, memo = [], [], {}
    for op, arg, _ in pickletools.genops(path.read_bytes()):
        name = op.name
        if name in STR_OPS:
            stack.append(arg)
        elif name in ("MEMOIZE",):
            memo[len(memo)] = stack[-1] if stack else None
        elif name in ("PUT", "BINPUT", "LONG_BINPUT"):
            memo[arg] = stack[-1] if stack else None
        elif name in ("GET", "BINGET", "LONG_BINGET"):
            stack.append(memo.get(arg))
        elif name in ("GLOBAL", "INST"):
            mod, _, attr = arg.partition(" ")
            found.append((mod, attr))
        elif name == "STACK_GLOBAL":
            strs = [s for s in stack if isinstance(s, str)]
            found.append((strs[-2], strs[-1]) if len(strs) >= 2 else ("?", "?"))
            stack.append(None)
        else:
            stack.append(None)
    return found


def allowed(mod: str, attr: str) -> bool:
    return (mod + ".").startswith(ALLOWED_PREFIXES) or mod in ("pandas", "numpy") or (mod, attr) in ALLOWED_EXACT


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    files = sorted(folder.glob("*.pkl"))
    seen, bad = Counter(), []
    for f in files:
        for g in globals_in(f):
            seen[g] += 1
            if not allowed(*g):
                bad.append((f.name, g))
    print(f"Archivos inspeccionados: {len(files)}")
    print("Objetos globales referenciados:")
    for (m, a), n in sorted(seen.items()):
        print(f"  {'OK ' if allowed(m, a) else 'NO '} {m}.{a}  ({n})")
    if bad:
        print(f"\nRECHAZADO: {len(bad)} referencias no permitidas, p. ej. {bad[:5]}")
        sys.exit(1)
    print("\nResultado: todos los archivos contienen sólo estructuras de pandas/numpy. Seguro para cargar.")
