"""Quick Python API demonstration for PawlObfuscator."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pawlobfuscator import get_preset, obfuscate


def main() -> None:
    examples_dir = Path(__file__).resolve().parent
    source = (examples_dir / "fibonacci_closures.lua").read_text(encoding="utf-8")

    cfg = get_preset("kernel", seed=2026)
    cfg.emit_boot_banner = True

    report = obfuscate(source, cfg)
    out_file = examples_dir / "fibonacci_closures.obf.lua"
    out_file.write_text(report.output_code, encoding="utf-8")

    print(f"Wrote {out_file.name}:")
    print(f"  Preset      : {report.preset}")
    print(f"  Protos      : {report.protos}")
    print(f"  Kernel Tasks: {report.basic_blocks}")
    print(f"  Instructions: {report.instructions}")
    print(f"  MMU Pages   : {report.mmu_pages}")
    print(f"  Decoys      : {report.decoy_processes}")
    print(f"  Size        : {report.input_bytes} B -> {report.output_bytes} B")


if __name__ == "__main__":
    main()
