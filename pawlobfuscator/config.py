"""Configuration and presets for the PawlObfuscator microkernel compiler."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass
class ObfuscationConfig:
    """Controls which PawlObfuscator kernel subsystems and obfuscation passes run."""

    preset: str = "kernel"
    seed: int | None = None

    # Core Microkernel-OS layers
    enable_optimizer: bool = True
    enable_mmu_paging: bool = True
    mmu_page_size: int = 4
    mmu_tlb_capacity: int = 2

    enable_string_sharding: bool = True
    string_shard_min_len: int = 8

    enable_micro_splitting: bool = True
    micro_split_size: int = 5
    enable_opaque_predicates: bool = True

    enable_entropy_chaining: bool = True
    enable_syscall_remap: bool = True
    enable_mba_synthesis: bool = True
    enable_task_shuffling: bool = True
    enable_base85_blocks: bool = True
    enable_anti_hook: bool = True

    enable_decoy_processes: bool = True
    decoy_process_count: int = 2

    # Output formatting & symbol protection
    scramble_symbols: bool = True
    minify_runtime: bool = False
    emit_boot_banner: bool = False
    target_lua: str = "universal"  # universal (5.1..5.4 / LuaJIT / Luau)

    def to_dict(self) -> Dict[str, object]:
        return {
            "preset": self.preset,
            "seed": self.seed,
            "enable_optimizer": self.enable_optimizer,
            "enable_mmu_paging": self.enable_mmu_paging,
            "mmu_page_size": self.mmu_page_size,
            "mmu_tlb_capacity": self.mmu_tlb_capacity,
            "enable_string_sharding": self.enable_string_sharding,
            "string_shard_min_len": self.string_shard_min_len,
            "enable_micro_splitting": self.enable_micro_splitting,
            "micro_split_size": self.micro_split_size,
            "enable_opaque_predicates": self.enable_opaque_predicates,
            "enable_entropy_chaining": self.enable_entropy_chaining,
            "enable_syscall_remap": self.enable_syscall_remap,
            "enable_mba_synthesis": self.enable_mba_synthesis,
            "enable_task_shuffling": self.enable_task_shuffling,
            "enable_base85_blocks": self.enable_base85_blocks,
            "enable_anti_hook": self.enable_anti_hook,
            "enable_decoy_processes": self.enable_decoy_processes,
            "decoy_process_count": self.decoy_process_count,
            "scramble_symbols": self.scramble_symbols,
            "minify_runtime": self.minify_runtime,
            "emit_boot_banner": self.emit_boot_banner,
            "target_lua": self.target_lua,
        }


PRESETS: Dict[str, ObfuscationConfig] = {
    "light": ObfuscationConfig(
        preset="light",
        enable_optimizer=True,
        enable_mmu_paging=True,
        mmu_page_size=8,
        mmu_tlb_capacity=4,
        enable_string_sharding=False,
        enable_micro_splitting=False,
        enable_opaque_predicates=False,
        enable_entropy_chaining=False,
        enable_syscall_remap=True,
        enable_mba_synthesis=False,
        enable_task_shuffling=True,
        enable_base85_blocks=True,
        enable_anti_hook=False,
        enable_decoy_processes=False,
        decoy_process_count=0,
        scramble_symbols=False,
        minify_runtime=False,
    ),
    "balanced": ObfuscationConfig(
        preset="balanced",
        enable_optimizer=True,
        enable_mmu_paging=True,
        mmu_page_size=6,
        mmu_tlb_capacity=3,
        enable_string_sharding=True,
        string_shard_min_len=12,
        enable_micro_splitting=True,
        micro_split_size=7,
        enable_opaque_predicates=True,
        enable_entropy_chaining=True,
        enable_syscall_remap=True,
        enable_mba_synthesis=True,
        enable_task_shuffling=True,
        enable_base85_blocks=True,
        enable_anti_hook=False,
        enable_decoy_processes=True,
        decoy_process_count=1,
        scramble_symbols=True,
        minify_runtime=False,
    ),
    "kernel": ObfuscationConfig(
        preset="kernel",
        enable_optimizer=True,
        enable_mmu_paging=True,
        mmu_page_size=4,
        mmu_tlb_capacity=2,
        enable_string_sharding=True,
        string_shard_min_len=8,
        enable_micro_splitting=True,
        micro_split_size=5,
        enable_opaque_predicates=True,
        enable_entropy_chaining=True,
        enable_syscall_remap=True,
        enable_mba_synthesis=True,
        enable_task_shuffling=True,
        enable_base85_blocks=True,
        enable_anti_hook=True,
        enable_decoy_processes=True,
        decoy_process_count=2,
        scramble_symbols=True,
        minify_runtime=False,
    ),
    "paranoid": ObfuscationConfig(
        preset="paranoid",
        enable_optimizer=True,
        enable_mmu_paging=True,
        mmu_page_size=2,
        mmu_tlb_capacity=1,
        enable_string_sharding=True,
        string_shard_min_len=6,
        enable_micro_splitting=True,
        micro_split_size=3,
        enable_opaque_predicates=True,
        enable_entropy_chaining=True,
        enable_syscall_remap=True,
        enable_mba_synthesis=True,
        enable_task_shuffling=True,
        enable_base85_blocks=True,
        enable_anti_hook=True,
        enable_decoy_processes=True,
        decoy_process_count=4,
        scramble_symbols=True,
        minify_runtime=True,
    ),
}


def get_preset(name: str, *, seed: int | None = None) -> ObfuscationConfig:
    """Return a copy of a named preset configuration."""
    key = name.lower().strip()
    if key not in PRESETS:
        valid = ", ".join(sorted(PRESETS))
        raise ValueError(f"Unknown preset '{name}'. Available presets: {valid}")
    base = PRESETS[key]
    return ObfuscationConfig(
        preset=base.preset,
        seed=seed,
        enable_optimizer=base.enable_optimizer,
        enable_mmu_paging=base.enable_mmu_paging,
        mmu_page_size=base.mmu_page_size,
        mmu_tlb_capacity=base.mmu_tlb_capacity,
        enable_string_sharding=base.enable_string_sharding,
        string_shard_min_len=base.string_shard_min_len,
        enable_micro_splitting=base.enable_micro_splitting,
        micro_split_size=base.micro_split_size,
        enable_opaque_predicates=base.enable_opaque_predicates,
        enable_entropy_chaining=base.enable_entropy_chaining,
        enable_syscall_remap=base.enable_syscall_remap,
        enable_mba_synthesis=base.enable_mba_synthesis,
        enable_task_shuffling=base.enable_task_shuffling,
        enable_base85_blocks=base.enable_base85_blocks,
        enable_anti_hook=base.enable_anti_hook,
        enable_decoy_processes=base.enable_decoy_processes,
        decoy_process_count=base.decoy_process_count,
        scramble_symbols=base.scramble_symbols,
        minify_runtime=base.minify_runtime,
        emit_boot_banner=base.emit_boot_banner,
        target_lua=base.target_lua,
    )
