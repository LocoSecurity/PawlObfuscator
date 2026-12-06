"""IR Peephole & Constant-Folding Optimizer Pass with Dead-Constant Sweeping."""

from __future__ import annotations

import math

from ..compiler import constant_key
from ..ir import ConstantValue, KernelImage, Op

SAFE_INT_LIMIT = (1 << 52)


def _fold_binary(op: Op, lv: ConstantValue, rv: ConstantValue) -> ConstantValue | None:
    if op == Op.CONCAT and lv.kind in ("str", "int") and rv.kind in ("str", "int"):
        def _as_bytes(c: ConstantValue) -> bytes:
            if c.kind == "str":
                return bytes(c.value)
            return str(int(c.value)).encode("ascii")

        return ConstantValue("str", _as_bytes(lv) + _as_bytes(rv))

    if lv.kind in ("int", "float") and rv.kind in ("int", "float"):
        a, b = lv.value, rv.value
        both_int = lv.kind == "int" and rv.kind == "int"
        # Skip folding integers outside IEEE-754 exact 53-bit range so 64-bit Lua wrap-around stays runtime-faithful
        if both_int and (abs(int(a)) > SAFE_INT_LIMIT or abs(int(b)) > SAFE_INT_LIMIT):
            return None
        if op == Op.ADD:
            res = a + b
            if both_int:
                if abs(int(res)) > SAFE_INT_LIMIT:
                    return None
                return ConstantValue("int", int(res))
            return ConstantValue("float", float(res))
        if op == Op.SUB:
            res = a - b
            if both_int:
                if abs(int(res)) > SAFE_INT_LIMIT:
                    return None
                return ConstantValue("int", int(res))
            return ConstantValue("float", float(res))
        if op == Op.MUL:
            res = a * b
            if both_int:
                if abs(int(res)) > SAFE_INT_LIMIT:
                    return None
                return ConstantValue("int", int(res))
            return ConstantValue("float", float(res))
        if op == Op.DIV and b != 0:
            return ConstantValue("float", float(a) / float(b))
        if op == Op.IDIV and b != 0 and both_int:
            return ConstantValue("int", a // b)
        if op == Op.MOD and b != 0 and both_int:
            return ConstantValue("int", a % b)
        if op == Op.POW and isinstance(b, int) and -10 <= b <= 30:
            if a == 0 and b < 0:
                return None
            try:
                val = float(a) ** float(b)
                if math.isfinite(val):
                    return ConstantValue("float", val)
            except (OverflowError, ZeroDivisionError):
                return None
    return None


def optimize_kernel_image(image: KernelImage) -> None:
    """Fold safe constants, eliminate redundant moves, and prune unused constants."""
    const_map = {constant_key(c.kind, c.value): idx for idx, c in enumerate(image.constants)}

    def intern(c: ConstantValue) -> int:
        key = constant_key(c.kind, c.value)
        if key in const_map:
            return const_map[key]
        idx = len(image.constants)
        image.constants.append(c)
        const_map[key] = idx
        return idx

    for proto in image.protos:
        for blk in proto.blocks.values():
            known_const: dict[int, int] = {}
            new_insts = []
            for inst in blk.instructions:
                if inst.op == Op.MOVE and inst.a == inst.b:
                    continue

                if inst.op == Op.LOADK:
                    known_const[inst.a] = inst.b
                    new_insts.append(inst)
                    continue

                if inst.op == Op.MOVE and inst.b in known_const:
                    known_const[inst.a] = known_const[inst.b]
                    new_insts.append(inst)
                    continue

                if inst.op in (Op.ADD, Op.SUB, Op.MUL, Op.DIV, Op.IDIV, Op.MOD, Op.POW, Op.CONCAT):
                    if inst.b in known_const and inst.c in known_const:
                        lv = image.constants[known_const[inst.b]]
                        rv = image.constants[known_const[inst.c]]
                        folded = _fold_binary(inst.op, lv, rv)
                        if folded is not None:
                            k_idx = intern(folded)
                            inst.op = Op.LOADK
                            inst.b = k_idx
                            inst.c = 0
                            known_const[inst.a] = k_idx
                            new_insts.append(inst)
                            continue

                if inst.op in (Op.CALL, Op.VARARG, Op.LOADNIL, Op.FORPREP):
                    known_const.clear()
                elif inst.op not in (Op.SETTABLE, Op.SETCELL, Op.SETUPVAL, Op.SETENV, Op.SETLIST):
                    known_const.pop(inst.a, None)

                new_insts.append(inst)
            blk.instructions = new_insts

    # Compact unreferenced constants left behind after folding
    used: set[int] = set()
    for proto in image.protos:
        for blk in proto.blocks.values():
            for inst in blk.instructions:
                if inst.op in (Op.LOADK, Op.GETENV, Op.SETENV, Op.FORPREP):
                    used.add(inst.b)

    if len(used) < len(image.constants):
        remap: dict[int, int] = {}
        compact: list[ConstantValue] = []
        for old_idx in sorted(used):
            remap[old_idx] = len(compact)
            compact.append(image.constants[old_idx])
        image.constants = compact
        for proto in image.protos:
            for blk in proto.blocks.values():
                for inst in blk.instructions:
                    if inst.op in (Op.LOADK, Op.GETENV, Op.SETENV, Op.FORPREP):
                        inst.b = remap[inst.b]
