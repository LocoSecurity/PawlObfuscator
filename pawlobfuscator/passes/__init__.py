"""Obfuscation passes (Kernel Modules) for PawlObfuscator."""

from __future__ import annotations

import random

from ..config import ObfuscationConfig
from ..ir import KernelImage
from .decoy_procs import generate_decoy_processes
from .entropy_chain import apply_entropy_chaining
from .micro_split import apply_micro_splitting
from .mmu_paging import build_mmu_pages
from .optimize import optimize_kernel_image
from .string_shard import shard_string_constants
from .syscall_remap import build_opcode_and_syscall_maps


def run_kernel_passes(image: KernelImage, config: ObfuscationConfig) -> None:
    """Execute the configured pipeline of PawlObfuscator transformation passes."""
    rng = random.Random(config.seed)
    image.build_seed = rng.randrange(1, 2**31 - 1)

    # 1. Constant folding & redundant move elimination + dead constant sweeping
    if config.enable_optimizer:
        optimize_kernel_image(image)

    # 2. Shard string literals & global names across distinct MMU constants
    shard_string_constants(image, config, rng)

    # 3. Micro-task CFG splitting & live-register opaque predicates
    apply_micro_splitting(image, config, rng)

    # 4. Inject CFG-entangled decoy micro-blocks BEFORE MMU & entropy passes
    generate_decoy_processes(image, config, rng)

    # 5. Permute Micro-ISA opcodes, Syscall traps & generate per-build S-box
    build_opcode_and_syscall_maps(image, config, rng)

    # 6. Segment, shuffle, and sponge-encrypt constants into Virtual Memory Pages (MMU)
    build_mmu_pages(image, config, rng)

    # 7. Assign shuffled Task PIDs, compute coupled (E, D) convergence & sponge-encrypt blocks
    apply_entropy_chaining(image, config, rng)
