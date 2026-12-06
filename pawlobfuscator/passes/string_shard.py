"""Universal String Sharding Pass across MMU Pages.

Splits long string literals (LOADK) AND global symbol names (GETENV/SETENV)
into shuffled byte fragments across distinct MMU constants, reassembling them
dynamically in registers via table-indexed gather or shuffled CONCAT chains.
"""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

from ..compiler import constant_key
from ..config import ObfuscationConfig
from ..ir import ConstantValue, Instruction, KernelImage, Op


def shard_string_constants(
    image: KernelImage,
    config: ObfuscationConfig,
    rng: random.Random,
) -> None:
    """Rewrite LOADK, GETENV, and SETENV string constants into sharded MMU reads."""
    if not config.enable_string_sharding or not config.enable_mmu_paging:
        return

    min_len = max(4, config.string_shard_min_len)
    const_map: Dict[Tuple[str, object], int] = {
        constant_key(c.kind, c.value): idx for idx, c in enumerate(image.constants)
    }

    def intern(kind: str, val: object) -> int:
        key = constant_key(kind, val)
        if key in const_map:
            return const_map[key]
        idx = len(image.constants)
        image.constants.append(ConstantValue(kind, val))
        const_map[key] = idx
        return idx

    for proto in image.protos:
        s_tmp = proto.max_regs + 1
        s_tbl = proto.max_regs + 2
        s_idx = proto.max_regs + 3
        used_extra = 0

        for blk in proto.blocks.values():
            out: List[Instruction] = []
            for inst in blk.instructions:
                if inst.op not in (Op.LOADK, Op.GETENV, Op.SETENV):
                    out.append(inst)
                    continue

                cv = image.constants[inst.b]
                if cv.kind != "str":
                    out.append(inst)
                    continue

                raw = bytes(cv.value)
                # For GETENV/SETENV, shard global names >= 4 bytes (like "print", "string", "require")
                threshold = 4 if inst.op in (Op.GETENV, Op.SETENV) else min_len
                if len(raw) < threshold:
                    out.append(inst)
                    continue

                n_parts = min(len(raw) // 2, rng.randint(2, 4))
                if n_parts < 2:
                    out.append(inst)
                    continue

                cuts = sorted(rng.sample(range(1, len(raw)), n_parts - 1))
                bounds = [0] + cuts + [len(raw)]
                shards = [raw[bounds[i] : bounds[i + 1]] for i in range(len(bounds) - 1)]

                if inst.op == Op.LOADK:
                    dst = inst.a
                elif inst.op == Op.GETENV:
                    dst = inst.a
                else:
                    # SETENV: keep src in inst.a intact; build name in s_tmp!
                    dst = s_tmp
                    used_extra = max(used_extra, 1)

                # Store shards into a temporary table in shuffled index-assignment order,
                # then concatenate in forward order so static left-to-right folding breaks!
                if len(shards) >= 3:
                    used_extra = max(used_extra, 3)
                    order = list(range(len(shards)))
                    rng.shuffle(order)
                    out.append(Instruction(op=Op.NEWTABLE, a=s_tbl))
                    for pos_i in order:
                        out.append(Instruction(op=Op.LOADK, a=s_idx, b=intern("int", pos_i + 1)))
                        out.append(Instruction(op=Op.LOADK, a=dst, b=intern("str", shards[pos_i])))
                        out.append(Instruction(op=Op.SETTABLE, a=s_tbl, b=s_idx, c=dst))

                    out.append(Instruction(op=Op.LOADK, a=s_idx, b=intern("int", 1)))
                    out.append(Instruction(op=Op.GETTABLE, a=dst, b=s_tbl, c=s_idx))
                    for pos_i in range(2, len(shards) + 1):
                        out.append(Instruction(op=Op.LOADK, a=s_idx, b=intern("int", pos_i)))
                        out.append(Instruction(op=Op.GETTABLE, a=s_idx, b=s_tbl, c=s_idx))
                        out.append(Instruction(op=Op.CONCAT, a=dst, b=dst, c=s_idx))
                else:
                    used_extra = max(used_extra, 2)
                    # Build right-side into s_tbl first, then concat
                    out.append(Instruction(op=Op.LOADK, a=s_tbl, b=intern("str", shards[1])))
                    out.append(Instruction(op=Op.LOADK, a=dst, b=intern("str", shards[0])))
                    out.append(Instruction(op=Op.CONCAT, a=dst, b=dst, c=s_tbl))

                if inst.op == Op.GETENV:
                    out.append(Instruction(op=Op.GETENV_REG, a=inst.a, b=dst))
                elif inst.op == Op.SETENV:
                    out.append(Instruction(op=Op.SETENV_REG, a=dst, b=inst.a))

            blk.instructions = out

        if used_extra:
            proto.max_regs += used_extra
