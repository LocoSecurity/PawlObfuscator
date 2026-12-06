"""Micro-Task Block Splitting & Live-Register Mathematical Opaque Predicates."""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

from ..compiler import constant_key
from ..config import ObfuscationConfig
from ..ir import (
    BasicBlock,
    ConstantValue,
    Instruction,
    KernelImage,
    Op,
    TermBranch,
    TermJump,
    TermReturn,
)


def _is_open_producer(inst: Instruction) -> bool:
    return (inst.op == Op.CALL and inst.c == -1) or (inst.op == Op.VARARG and inst.b == -1)


def apply_micro_splitting(
    image: KernelImage,
    config: ObfuscationConfig,
    rng: random.Random,
) -> None:
    """Split large basic blocks into fine-grained tasks with live-register opaque predicates."""
    if not config.enable_micro_splitting:
        return

    chunk_limit = max(2, config.micro_split_size)
    const_map: Dict[Tuple[str, object], int] = {
        constant_key(c.kind, c.value): idx for idx, c in enumerate(image.constants)
    }

    def intern_int(val: int) -> int:
        key = constant_key("int", val)
        if key in const_map:
            return const_map[key]
        idx = len(image.constants)
        image.constants.append(ConstantValue("int", val))
        const_map[key] = idx
        return idx

    for proto in image.protos:
        s0 = proto.max_regs + 1
        s1 = proto.max_regs + 2
        s2 = proto.max_regs + 3
        s3 = proto.max_regs + 4
        used_opaque_regs = False

        next_bid = max(proto.blocks.keys(), default=0) + 1
        orig_bids = list(proto.blocks.keys())

        for bid in orig_bids:
            blk = proto.blocks[bid]
            insts = blk.instructions
            if len(insts) <= chunk_limit:
                continue

            slices: List[List[Instruction]] = []
            cur_slice: List[Instruction] = []
            for idx, inst in enumerate(insts):
                cur_slice.append(inst)
                can_cut = (
                    len(cur_slice) >= chunk_limit
                    and idx < len(insts) - 1
                    and not _is_open_producer(inst)
                )
                if can_cut:
                    slices.append(cur_slice)
                    cur_slice = []
            if cur_slice:
                slices.append(cur_slice)

            if len(slices) < 2:
                continue

            orig_term = blk.terminator
            blk.instructions = slices[0]

            tail_blocks: List[BasicBlock] = [blk]
            for s_idx in range(1, len(slices)):
                nb = BasicBlock(block_id=next_bid, instructions=slices[s_idx])
                next_bid += 1
                proto.blocks[nb.block_id] = nb
                tail_blocks.append(nb)
            tail_blocks[-1].terminator = orig_term

            for i in range(len(tail_blocks) - 1):
                src_blk = tail_blocks[i]
                dst_blk = tail_blocks[i + 1]

                if not config.enable_opaque_predicates or rng.random() > 0.70:
                    src_blk.terminator = TermJump(target=dst_blk.block_id)
                    continue

                used_opaque_regs = True
                # Pick a live register (or parameter register 1) coerced safely via SAFE_INT
                # so static constant folders cannot evaluate the branch!
                witness_src = rng.randint(1, max(1, min(proto.max_regs, 3)))
                style = rng.randint(0, 2)

                # Build varied realistic decoy trap blocks
                trap_blk = BasicBlock(block_id=next_bid)
                next_bid += 1
                trap_style = rng.randint(0, 2)
                if trap_style == 0:
                    trap_blk.instructions = [
                        Instruction(op=Op.LOADK, a=s0, b=intern_int(rng.randint(10, 999))),
                        Instruction(op=Op.BXOR, a=s1, b=s0, c=s1),
                        Instruction(op=Op.SUB, a=s0, b=s1, c=s0),
                    ]
                    trap_blk.terminator = TermReturn(src_reg=s0, count=1)
                elif trap_style == 1:
                    trap_blk.instructions = [
                        Instruction(op=Op.SAFE_INT, a=s0, b=witness_src),
                        Instruction(op=Op.MUL, a=s1, b=s0, c=s0),
                        Instruction(op=Op.NOP),
                    ]
                    trap_blk.terminator = TermJump(target=dst_blk.block_id)
                else:
                    trap_blk.instructions = [
                        Instruction(op=Op.NEWTABLE, a=s0),
                        Instruction(op=Op.LOADK, a=s1, b=intern_int(rng.randint(1, 50))),
                        Instruction(op=Op.SETTABLE, a=s0, b=s1, c=s1),
                    ]
                    trap_blk.terminator = TermReturn(src_reg=s0, count=0)
                proto.blocks[trap_blk.block_id] = trap_blk

                k_zero = intern_int(0)
                k_one = intern_int(1)
                k_two = intern_int(2)
                k_six = intern_int(6)
                k_bad = intern_int(rng.choice((1, 2, 3, 4, 5)))

                if style == 0:
                    # Live invariant: (x * (x + 1)) % 2 == 0  (ALWAYS true)
                    src_blk.instructions.extend(
                        [
                            Instruction(op=Op.SAFE_INT, a=s0, b=witness_src),
                            Instruction(op=Op.LOADK, a=s1, b=k_one),
                            Instruction(op=Op.ADD, a=s1, b=s0, c=s1),
                            Instruction(op=Op.MUL, a=s0, b=s0, c=s1),
                            Instruction(op=Op.LOADK, a=s2, b=k_two),
                            Instruction(op=Op.MOD, a=s0, b=s0, c=s2),
                            Instruction(op=Op.LOADK, a=s3, b=k_zero),
                            Instruction(op=Op.EQ, a=s0, b=s0, c=s3),
                        ]
                    )
                    src_blk.terminator = TermBranch(
                        cond_reg=s0,
                        true_target=dst_blk.block_id,
                        false_target=trap_blk.block_id,
                    )
                elif style == 1:
                    # Live invariant: (x * (x + 1) * (x + 2)) % 6 == k_bad is ALWAYS false
                    src_blk.instructions.extend(
                        [
                            Instruction(op=Op.SAFE_INT, a=s0, b=witness_src),
                            Instruction(op=Op.LOADK, a=s1, b=k_one),
                            Instruction(op=Op.ADD, a=s1, b=s0, c=s1),
                            Instruction(op=Op.LOADK, a=s2, b=k_two),
                            Instruction(op=Op.ADD, a=s2, b=s0, c=s2),
                            Instruction(op=Op.MUL, a=s0, b=s0, c=s1),
                            Instruction(op=Op.MUL, a=s0, b=s0, c=s2),
                            Instruction(op=Op.LOADK, a=s3, b=k_six),
                            Instruction(op=Op.MOD, a=s0, b=s0, c=s3),
                            Instruction(op=Op.LOADK, a=s1, b=k_bad),
                            Instruction(op=Op.EQ, a=s0, b=s0, c=s1),
                        ]
                    )
                    src_blk.terminator = TermBranch(
                        cond_reg=s0,
                        true_target=trap_blk.block_id,
                        false_target=dst_blk.block_id,
                    )
                else:
                    # Live MBA identity: ((x ~ y) + 2 * (x & y)) == (x + y)  (ALWAYS true for >=0 ints)
                    k_mask = intern_int(rng.randint(7, 4095))
                    src_blk.instructions.extend(
                        [
                            Instruction(op=Op.SAFE_INT, a=s0, b=witness_src),
                            Instruction(op=Op.LOADK, a=s1, b=k_mask),
                            Instruction(op=Op.BXOR, a=s2, b=s0, c=s1),
                            Instruction(op=Op.BAND, a=s3, b=s0, c=s1),
                            Instruction(op=Op.LOADK, a=s1, b=k_two),
                            Instruction(op=Op.MUL, a=s3, b=s3, c=s1),
                            Instruction(op=Op.ADD, a=s2, b=s2, c=s3),  # (x^y) + 2*(x&y)
                            Instruction(op=Op.LOADK, a=s1, b=k_mask),
                            Instruction(op=Op.ADD, a=s0, b=s0, c=s1),  # x + y
                            Instruction(op=Op.EQ, a=s0, b=s2, c=s0),
                        ]
                    )
                    src_blk.terminator = TermBranch(
                        cond_reg=s0,
                        true_target=dst_blk.block_id,
                        false_target=trap_blk.block_id,
                    )

        if used_opaque_regs:
            proto.max_regs += 4
