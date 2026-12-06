# Changelog

All notable changes to **PawlObfuscator** are documented in this file.

## [0.2.0] - 2026-12-06
### Added
- **PawlObfuscator Studio Desktop Workbench** (`pawlobfuscator/ui.py`, `pawlobfuscator/ui_widgets.py`) built natively on zero-dependency standard-library `tkinter`/`Canvas`/`ttk` with Windows High-DPI support and dark DWM titlebar integration.
- Resizable split-pane Lua code editor with line-number gutters, active-line highlighting, debounced `O(log L)` syntax highlighting, keyboard shortcuts (`Ctrl+Enter`/`F5`, `Ctrl+O`, `Ctrl+S`, `Ctrl+Shift+C`, `Ctrl+1/2/3`), sample switcher, and batch folder obfuscation.
- **Architecture & Telemetry Dashboard** showing KPI metrics, Process Control Blocks table, Syscall Interrupt Vector table, entangled decoy fiber details, and JSON export.
- **Interactive Vector Control-Flow Graph** (`CfgGraphCanvas`) with drag-to-pan, mouse-wheel zoom, `1:1 Reset` / `Fit View`, Feistel `(E, D)` block inspection, and Mermaid export.
- Standalone PyInstaller packaging (`PawlObfuscator.exe` & `PawlObfuscator-CLI.exe`) plus automated Windows GitHub Releases workflow (`.github/workflows/release.yml`).
- Redesigned graphite-and-cobalt visual identity (`assets/banner.png`, `assets/banner.svg`, `assets/architecture.svg`, `assets/icon.ico`, and live Studio screenshots).

### Fixed
- Eliminated UI freezes/crashes on large single-line minified **`Paranoid`** builds via smooth soft-wrapped `20 KB` editor previews (while preserving the complete unmodified output for clipboard copy and file export), `O(log L)` syntax tagging, and a 96-node BFS cap in the interactive CFG viewer.

## [0.1.0] - 2026-12-05
### Added
- Pure-Python zero-dependency Lua lexer, recursive-descent AST parser, and lexical capture analyzer (`Lua 5.1 – 5.4` syntax).
- Register-based Micro-IR & CFG basic-block compiler supporting closures, shared upvalues, per-iteration loop captures, varargs, multi-returns, metatables, numeric/generic `for`, `repeat..until`, `break`, `goto`/`::label::`, custom `local _ENV`, and `O(1)`-stack tail calls.
- **PawlObfuscator Microkernel Architecture**:
  - `ksched`: Cooperative fiber scheduler with shuffled Task PIDs, balanced BST opcode dispatch, micro-task splitting, live-register mathematical opaque predicates, and array-encoded prototypes.
  - `kmmu`: Virtual Memory Management Unit with universal string & global-name sharding, code-bound `page_secret`s, 16-bit keyed page MAC verification, 3-lane S-Box Sponge encryption, and ring-buffer TLB eviction.
  - `kentropy`: Coupled `(E, D)` Feistel Causal Entropy Chaining with dynamic per-instruction opcode rotation, autokey Sponge decryption, Base85 block packing, nonce-filled 8-word terminators, CFG-entangled decoy blocks, and zero-branch algebraic anti-hook/anti-debug attestation.
  - `ksyscall`: Per-build randomized Syscall Interrupt Vector Table, prime packing radices, and decoy handlers.
  - `kmba`: Variable-coupled MBA lattice constant synthesis (zero `2^31` literal giveaways).
  - Pure-Lua 4-bit nibble-XOR table (`_X4`) and per-build 256-entry `_SBOX` with automatic Lua 5.3/5.4 64-bit operator promotion.
- CLI (`pawlobfuscator obfuscate`, `pawlobfuscator inspect`, `pawlobfuscator graph`, `pawlobfuscator presets`) and Python API (`obfuscate`, `compile_to_kernel_image`).
- Built-in presets: `light`, `balanced`, `kernel`, and `paranoid`.
