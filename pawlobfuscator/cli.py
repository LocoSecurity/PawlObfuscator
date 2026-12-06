"""Command-line interface for PawlObfuscator."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

if __package__ in (None, ""):
    from pawlobfuscator import __version__, compile_to_kernel_image, obfuscate
    from pawlobfuscator.config import PRESETS, get_preset
    from pawlobfuscator.ir import KernelImage, TermBranch, TermJump, TermReturn, TermTailCall
else:
    from . import __version__, compile_to_kernel_image, obfuscate
    from .config import PRESETS, get_preset
    from .ir import KernelImage, TermBranch, TermJump, TermReturn, TermTailCall


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pawlobfuscator",
        description="PawlObfuscator: Microkernel-Architecture Lua Obfuscator & Studio",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"pawlobfuscator {__version__}",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # obfuscate
    obf = sub.add_parser("obfuscate", aliases=["obf", "build"], help="Obfuscate a Lua file")
    obf.add_argument("input", type=Path, help="Input .lua file (or '-' for stdin)")
    obf.add_argument("-o", "--output", type=Path, default=None, help="Output .lua path")
    obf.add_argument(
        "-p",
        "--preset",
        choices=sorted(PRESETS),
        default="kernel",
        help="Obfuscation profile (default: kernel)",
    )
    obf.add_argument("--seed", type=int, default=None, help="Deterministic build seed")
    obf.add_argument("--minify", action="store_true", help="Minify whitespace and scramble symbols")
    obf.add_argument("--no-scramble", action="store_true", help="Keep readable runtime symbol names")
    obf.add_argument("--boot-banner", action="store_true", help="Print PawlObfuscator boot line at runtime")
    obf.add_argument("--no-mmu", action="store_true", help="Disable MMU constant paging")
    obf.add_argument("--no-entropy", action="store_true", help="Disable causal entropy chaining")
    obf.add_argument("--no-decoys", action="store_true", help="Disable decoy micro-blocks")
    obf.add_argument("--no-mba", action="store_true", help="Disable MBA integer synthesis")
    obf.add_argument("--no-split", action="store_true", help="Disable micro-task splitting & opaque predicates")
    obf.add_argument("--no-shard", action="store_true", help="Disable string sharding across MMU pages")
    obf.add_argument("--no-anti-hook", action="store_true", help="Disable runtime anti-hook probe")
    obf.add_argument("--no-base85", action="store_true", help="Emit raw numeric arrays instead of Base85")
    obf.add_argument("--stats", action="store_true", help="Print kernel build telemetry to stderr")

    # inspect
    insp = sub.add_parser("inspect", help="Inspect compiled PawlObfuscator kernel image")
    insp.add_argument("input", type=Path, help="Input .lua file")
    insp.add_argument("-p", "--preset", choices=sorted(PRESETS), default="kernel")
    insp.add_argument("--seed", type=int, default=42)
    insp.add_argument("--json", action="store_true", help="Output inspection report as JSON")

    # graph
    graph = sub.add_parser("graph", help="Export Mermaid CFG & Causal Entropy diagram")
    graph.add_argument("input", type=Path, help="Input .lua file")
    graph.add_argument("-o", "--output", type=Path, default=None, help="Output .md/.mmd path (default: stdout)")
    graph.add_argument("-p", "--preset", choices=sorted(PRESETS), default="kernel")
    graph.add_argument("--seed", type=int, default=42)

    # ui
    sub.add_parser("ui", aliases=["gui"], help="Launch PawlObfuscator Studio desktop GUI")

    # presets
    sub.add_parser("presets", help="List built-in obfuscation presets")

    return parser


def format_mermaid_graph(img: KernelImage) -> str:
    """Format a compiled KernelImage as a Mermaid CFG flowchart."""
    lines: List[str] = ["```mermaid", "flowchart TD"]
    for proto in img.protos:
        lines.append(
            f'  subgraph P{proto.proto_id}["Proto #{proto.proto_id}: {proto.name} (entry PID {proto.blocks[proto.entry_block].task_pid})"]'
        )
        for blk in proto.blocks.values():
            nid = f"P{proto.proto_id}_T{blk.task_pid}"
            role = " [DECOY]" if blk.is_decoy else ""
            lines.append(
                f'    {nid}["PID {blk.task_pid}{role} | {len(blk.instructions)} insts | E={blk.entry_entropy} D={blk.entry_d}"]'
            )
            term = blk.terminator
            if isinstance(term, TermJump):
                t_pid = proto.blocks[term.target].task_pid
                lines.append(f'    {nid} -->|"+E:{term.entropy_delta} +D:{term.coupled_delta}"| P{proto.proto_id}_T{t_pid}')
            elif isinstance(term, TermBranch):
                t_pid = proto.blocks[term.true_target].task_pid
                f_pid = proto.blocks[term.false_target].task_pid
                lines.append(f'    {nid} -->|"T +E:{term.true_delta} +D:{term.true_d_delta}"| P{proto.proto_id}_T{t_pid}')
                lines.append(f'    {nid} -->|"F +E:{term.false_delta} +D:{term.false_d_delta}"| P{proto.proto_id}_T{f_pid}')
            elif isinstance(term, TermReturn):
                lines.append(f'    {nid} --> P{proto.proto_id}_RET(["RETURN"])')
            elif isinstance(term, TermTailCall):
                lines.append(f'    {nid} --> P{proto.proto_id}_TAIL(["TAILCALL"])')
        lines.append("  end")
    lines.append("```")
    return "\n".join(lines) + "\n"


def _cmd_obfuscate(args: argparse.Namespace) -> int:
    if str(args.input) == "-":
        source = sys.stdin.read()
        default_out = None
    else:
        source = args.input.read_text(encoding="utf-8")
        default_out = args.input.with_suffix(".obf.lua")

    cfg = get_preset(args.preset, seed=args.seed)
    if args.minify:
        cfg.minify_runtime = True
        cfg.scramble_symbols = True
    if args.no_scramble:
        cfg.scramble_symbols = False
    if args.boot_banner:
        cfg.emit_boot_banner = True
    if args.no_mmu:
        cfg.enable_mmu_paging = False
    if args.no_entropy:
        cfg.enable_entropy_chaining = False
    if args.no_decoys:
        cfg.enable_decoy_processes = False
    if args.no_mba:
        cfg.enable_mba_synthesis = False
    if args.no_split:
        cfg.enable_micro_splitting = False
        cfg.enable_opaque_predicates = False
    if args.no_shard:
        cfg.enable_string_sharding = False
    if args.no_anti_hook:
        cfg.enable_anti_hook = False
    if args.no_base85:
        cfg.enable_base85_blocks = False

    report = obfuscate(source, cfg)

    out_path: Optional[Path] = args.output or default_out
    if out_path is None or str(out_path) == "-":
        sys.stdout.write(report.output_code)
    else:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report.output_code, encoding="utf-8")

    if args.stats:
        print(
            f"[PawlObfuscator] preset={report.preset} protos={report.protos} "
            f"tasks={report.basic_blocks} insts={report.instructions} "
            f"mmu_pages={report.mmu_pages} decoys={report.decoy_processes} "
            f"({report.input_bytes}B -> {report.output_bytes}B)",
            file=sys.stderr,
        )
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    source = args.input.read_text(encoding="utf-8")
    cfg = get_preset(args.preset, seed=args.seed)
    img = compile_to_kernel_image(source, cfg)

    payload = {
        "preset": cfg.preset,
        "build_seed": img.build_seed,
        "entry_proto_id": img.entry_proto_id,
        "constants": len(img.constants),
        "mmu_pages": [
            {
                "phys_id": pg["phys_id"],
                "salt": pg["salt"],
                "cipher_bytes": len(pg["enc_bytes"]),
            }
            for pg in img.mmu_pages
        ],
        "syscalls": img.syscall_table,
        "decoy_processes": img.decoy_tasks,
        "protos": [
            {
                "proto_id": p.proto_id,
                "name": p.name,
                "params": p.num_params,
                "vararg": p.has_vararg,
                "upvalues": len(p.upvals),
                "entry_pid": p.blocks[p.entry_block].task_pid,
                "tasks": [
                    {
                        "pid": b.task_pid,
                        "instructions": len(b.instructions),
                        "entry_entropy": b.entry_entropy,
                        "exit_entropy": b.exit_entropy,
                    }
                    for b in p.blocks.values()
                ],
            }
            for p in img.protos
        ],
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print("============================================================")
    print(f"  PawlObfuscator Kernel Image Inspector  (seed={img.build_seed})")
    print("============================================================")
    print(f"  Preset      : {cfg.preset}")
    print(f"  Protos      : {len(img.protos)}")
    print(f"  Constants   : {len(img.constants)} across {len(img.mmu_pages)} MMU pages")
    print(f"  Decoy Tasks : {len(img.decoy_tasks)}")
    print("\n  Syscall Interrupt Table:")
    for k, v in img.syscall_table.items():
        print(f"    {k:<18} -> trap #{v}")
    print("\n  Process Control Blocks (Prototypes):")
    for p in payload["protos"]:
        print(
            f"    [proto #{p['proto_id']}] {p['name']} "
            f"(params={p['params']}, upvals={p['upvalues']}, entry_pid={p['entry_pid']}, tasks={len(p['tasks'])})"
        )
    print("============================================================")
    return 0


def _cmd_graph(args: argparse.Namespace) -> int:
    source = args.input.read_text(encoding="utf-8")
    cfg = get_preset(args.preset, seed=args.seed)
    img = compile_to_kernel_image(source, cfg)
    output = format_mermaid_graph(img)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)
    return 0


def _cmd_presets() -> int:
    print("Available PawlObfuscator presets:\n")
    for name, cfg in PRESETS.items():
        print(
            f"  {name:<10} | mmu={cfg.enable_mmu_paging} (page={cfg.mmu_page_size}, tlb={cfg.mmu_tlb_capacity}) "
            f"| split={cfg.enable_micro_splitting}({cfg.micro_split_size}) | shard={cfg.enable_string_sharding} "
            f"| entropy={cfg.enable_entropy_chaining} | anti_hook={cfg.enable_anti_hook} | minify={cfg.minify_runtime}"
        )
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command in ("obfuscate", "obf", "build"):
        return _cmd_obfuscate(args)
    if args.command == "inspect":
        return _cmd_inspect(args)
    if args.command == "graph":
        return _cmd_graph(args)
    if args.command in ("ui", "gui"):
        if __package__ in (None, ""):
            from pawlobfuscator.ui import launch_gui
        else:
            from .ui import launch_gui
        return launch_gui()
    if args.command == "presets":
        return _cmd_presets()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
