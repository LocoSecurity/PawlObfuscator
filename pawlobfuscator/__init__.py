"""PawlObfuscator: A Microkernel-Architecture Lua Obfuscator & Studio."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

from .compiler import compile_ast
from .config import PRESETS, ObfuscationConfig, get_preset
from .ir import KernelImage
from .parser import parse_lua
from .passes import run_kernel_passes
from .runtime import emit_pawl_script

__version__ = "0.2.0"
__all__ = [
    "__version__",
    "KernelBuildReport",
    "ObfuscationConfig",
    "PRESETS",
    "get_preset",
    "compile_to_kernel_image",
    "obfuscate",
]


@dataclass
class KernelBuildReport:
    """Telemetry returned alongside an obfuscated Lua script."""

    output_code: str
    preset: str
    protos: int
    basic_blocks: int
    instructions: int
    constants: int
    mmu_pages: int
    decoy_processes: int
    input_bytes: int
    output_bytes: int
    syscalls: Dict[str, int]
    image: KernelImage


def compile_to_kernel_image(
    source: str,
    config: ObfuscationConfig | None = None,
) -> KernelImage:
    """Parse, compile, and run all configured PawlObfuscator passes without emitting Lua text."""
    cfg = config or get_preset("kernel")
    ast = parse_lua(source)
    image = compile_ast(ast)
    run_kernel_passes(image, cfg)
    return image


def obfuscate(
    source: str,
    config: ObfuscationConfig | str | None = None,
    *,
    seed: int | None = None,
) -> KernelBuildReport:
    """Obfuscate Lua source code into a self-contained PawlObfuscator microkernel script."""
    if isinstance(config, str):
        cfg = get_preset(config, seed=seed)
    elif config is None:
        cfg = get_preset("kernel", seed=seed)
    else:
        cfg = config
        if seed is not None:
            cfg.seed = seed

    image = compile_to_kernel_image(source, cfg)
    output_code = emit_pawl_script(image, cfg)

    total_blocks = sum(len(p.blocks) for p in image.protos)
    total_insts = sum(len(b.instructions) for p in image.protos for b in p.blocks.values())

    return KernelBuildReport(
        output_code=output_code,
        preset=cfg.preset,
        protos=len(image.protos),
        basic_blocks=total_blocks,
        instructions=total_insts,
        constants=len(image.constants),
        mmu_pages=len(image.mmu_pages),
        decoy_processes=len(image.decoy_tasks),
        input_bytes=len(source.encode("utf-8")),
        output_bytes=len(output_code.encode("utf-8")),
        syscalls=dict(image.syscall_table),
        image=image,
    )
