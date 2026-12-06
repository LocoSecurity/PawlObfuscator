"""Standalone executable launcher for PawlObfuscator (GUI by default, CLI with args)."""

from __future__ import annotations

import sys

if __package__ in (None, ""):
    from pawlobfuscator.cli import main as cli_main
    from pawlobfuscator.ui import launch_gui
else:
    from .cli import main as cli_main
    from .ui import launch_gui


def main() -> int:
    if len(sys.argv) <= 1 or sys.argv[1].lower() in ("ui", "gui"):
        return launch_gui()
    return cli_main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
