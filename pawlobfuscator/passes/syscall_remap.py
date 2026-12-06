"""Randomized Micro-ISA opcode permutation, S-box, and Syscall Interrupt Vector mapping."""

from __future__ import annotations

import random
from typing import Dict

from ..config import ObfuscationConfig
from ..ir import KernelImage, Op


SYSCALL_NAMES = (
    "SYS_ENV_GET",
    "SYS_ENV_SET",
    "SYS_CALL",
    "SYS_TAILCALL",
    "SYS_MMU_READ",
)

PRIME_OP_RADICES = (131, 137, 149, 163, 173, 191, 199, 211, 227, 241, 251)
PRIME_CRADICES = (41, 43, 47, 53, 59, 61)


def build_opcode_and_syscall_maps(
    image: KernelImage,
    config: ObfuscationConfig,
    rng: random.Random,
) -> None:
    """Randomize opcode numbers across [0..op_radix-1], syscall traps, and 256-byte S-box."""
    logical_ops = [int(op) for op in Op]
    if config.enable_syscall_remap:
        op_radix = rng.choice(PRIME_OP_RADICES)
        setlist_cradix = rng.choice(PRIME_CRADICES)
        # Sample real opcode values uniformly across the entire [0..op_radix-1] space
        phys_pool = rng.sample(range(0, op_radix), len(logical_ops))
        op_map: Dict[int, int] = {op_val: phys_pool[i] for i, op_val in enumerate(logical_ops)}

        trap_pool = rng.sample(range(1000, 9999), len(SYSCALL_NAMES))
        syscall_table = {name: trap_pool[i] for i, name in enumerate(SYSCALL_NAMES)}
    else:
        op_radix = 128
        setlist_cradix = 64
        op_map = {op_val: op_val for op_val in logical_ops}
        syscall_table = {name: i + 1 for i, name in enumerate(SYSCALL_NAMES)}

    sbox = list(range(256))
    rng.shuffle(sbox)

    image.opcode_map = op_map
    image.syscall_table = syscall_table
    image.sbox = sbox
    image.metadata["op_radix"] = op_radix
    image.metadata["setlist_cradix"] = setlist_cradix
