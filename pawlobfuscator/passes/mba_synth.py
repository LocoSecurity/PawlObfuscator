"""Variable-Coupled Mixed Boolean-Arithmetic (MBA) Lattice Constant Synthesis."""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

MOD31 = 2147483648  # 2^31


def create_lattice_roots(rng: random.Random) -> List[Tuple[str, int, str]]:
    """Create per-build runtime lattice root variables whose literals avoid 2^31 giveaways."""
    roots: List[Tuple[str, int, str]] = []
    for idx in range(4):
        name = f"_LAT_{idx}"
        a = rng.randrange(1024, 32768)
        b = rng.randrange(1024, 32768)
        c = rng.randrange(1, 500_000_000)
        val = (a * b + c) % MOD31
        expr = f"(({a} * {b} + {c}) % _MOD31)"
        roots.append((name, val, expr))
    return roots


def synthesize_lua_int(
    value: int,
    rng: random.Random,
    *,
    enabled: bool = True,
    lattice_map: Dict[str, int] | None = None,
    sbox: List[int] | None = None,
    mod31_name: str = "_MOD31",
    sbox_name: str = "_SBOX",
) -> str:
    """Return a pure-Lua nonlinear arithmetic/lattice expression evaluating to `value % 2^31`.

    Uses strictly bounded intermediates (< 2^52) with runtime lattice roots and
    optional 256-entry S-Box lookup permutations to resist linear SMT folding.
    """
    target = value % MOD31
    if not enabled:
        return str(target)

    randbits = rng.getrandbits
    if sbox and lattice_map and randbits(1):
        names = tuple(lattice_map.keys())
        n1 = names[randbits(2) % len(names)]
        v1 = lattice_map[n1]
        idx1 = randbits(8)
        idx2 = randbits(8)
        s1 = sbox[idx1]
        s2 = sbox[idx2]
        k1 = 257 + (randbits(14) % 16127)
        k2 = 257 + (randbits(14) % 16127)
        m1 = 17 + (randbits(11) % 2031)
        base = (s1 * k1 + v1 * m1 - s2 * k2) & 0x7FFFFFFF
        rem = (target - base) & 0x7FFFFFFF
        return (
            f"(((({sbox_name}[{idx1 + 1}] * {k1}) + ({n1} * {m1})) "
            f"- ({sbox_name}[{idx2 + 1}] * {k2}) + {rem}) % {mod31_name})"
        )

    if lattice_map:
        names = tuple(lattice_map.keys())
        style = randbits(2)
        if style == 0 and len(names) >= 2:
            i1 = randbits(2) % len(names)
            i2 = (i1 + 1 + (randbits(2) % (len(names) - 1))) % len(names)
            n1, n2 = names[i1], names[i2]
            v1, v2 = lattice_map[n1], lattice_map[n2]
            m1 = 17 + (randbits(12) % 4079)
            m2 = 17 + (randbits(12) % 4079)
            base = (v1 * m1 - v2 * m2) & 0x7FFFFFFF
            rem = (target - base) & 0x7FFFFFFF
            return f"((({n1} * {m1} - {n2} * {m2}) + {rem}) % {mod31_name})"
        if style == 1:
            n1 = names[randbits(2) % len(names)]
            v1 = lattice_map[n1]
            k = 1024 + (randbits(16) % 64512)
            rem = (target - (v1 * k)) & 0x7FFFFFFF
            return f"((({n1} * {k}) + {rem}) % {mod31_name})"

    style = randbits(2) % 3
    if style == 0:
        a = 1024 + (randbits(20) % 1047552)
        x = 1024 + (randbits(20) % 1047552)
        prod = (a * x) & 0x7FFFFFFF
        b = (target - prod) & 0x7FFFFFFF
        return f"((({a} * {x}) + {b}) % {mod31_name})"

    if style == 1:
        r = 512 + (randbits(18) % 261632)
        s = 512 + (randbits(18) % 261632)
        rs = (r * s) & 0x7FFFFFFF
        q = (randbits(30) or 1)
        p = (target - rs + q) & 0x7FFFFFFF
        return f"((({p} - {q}) + ({r} * {s})) % {mod31_name})"

    k1 = randbits(31) or 1
    k2 = randbits(31) or 1
    c = (target - k1 - k2) & 0x7FFFFFFF
    return f"(({k1} + {k2} + {c}) % {mod31_name})"
