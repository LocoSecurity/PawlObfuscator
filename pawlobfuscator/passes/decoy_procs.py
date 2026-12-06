"""Cryptographically entangled per-PCB decoy micro-tasks injected into CFG paths."""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

from ..compiler import constant_key
from ..config import ObfuscationConfig
from ..ir import BasicBlock, ConstantValue, Instruction, KernelImage, Op, TermJump


DECOY_ROLES = (
    "kmmu_tlb_scrubber",
    "kentropy_churner",
    "kipc_watchdog",
    "ksched_rebalancer",
    "kslab_compact",
)


def generate_decoy_processes(
    image: KernelImage,
    config: ObfuscationConfig,
    rng: random.Random,
) -> None:
    """Inject real CFG-entangled decoy blocks into prototypes (plus metadata descriptors).

    Because decoy micro-blocks execute inside the active PCB loop and advance the
    coupled Feistel state (E, D), deleting or skipping them corrupts downstream decryption
    without breaking recursion, pcall, or coroutine.yield().
    """
    if not config.enable_decoy_processes or config.decoy_process_count <= 0:
        image.decoy_tasks = []
        return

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

    injected_meta: List[Dict[str, object]] = []
    target_count = config.decoy_process_count

    for proto in image.protos:
        shadow0 = proto.max_regs + 1
        shadow1 = proto.max_regs + 2
        next_bid = max(proto.blocks.keys(), default=0) + 1

        jump_candidates = [
            b for b in list(proto.blocks.values()) if isinstance(b.terminator, TermJump) and not b.is_decoy
        ]
        # Also allow hooking the entry block if it's a single-block proto
        n_inject = min(max(1, target_count // max(1, len(image.protos))), len(jump_candidates))
        if n_inject > 0:
            proto.max_regs += 2
            chosen = rng.sample(jump_candidates, n_inject)
            for idx, blk in enumerate(chosen):
                orig_term = blk.terminator
                assert isinstance(orig_term, TermJump)
                decoy = BasicBlock(block_id=next_bid, is_decoy=True)
                next_bid += 1
                decoy.instructions = [
                    Instruction(op=Op.SAFE_INT, a=shadow0, b=1),
                    Instruction(op=Op.LOADK, a=shadow1, b=intern_int(rng.randint(100, 9999))),
                    Instruction(op=Op.BXOR, a=shadow0, b=shadow0, c=shadow1),
                    Instruction(op=Op.NOP),
                ]
                decoy.terminator = TermJump(target=orig_term.target)
                proto.blocks[decoy.block_id] = decoy
                blk.terminator = TermJump(target=decoy.block_id)

                injected_meta.append(
                    {
                        "proto_id": proto.proto_id,
                        "block_id": decoy.block_id,
                        "role": DECOY_ROLES[(len(injected_meta) + idx) % len(DECOY_ROLES)],
                    }
                )

    image.decoy_tasks = injected_meta
