<div align="center">

<picture>
  <source media="(prefers-color-scheme: light)" srcset="./assets/banner-light.svg" />
  <img src="./assets/banner.svg" width="100%" />
</picture>

<p align="center">
  <a href="https://github.com/LocoSecurity/PawlObfuscator#from-source-via-python-310"><img src="https://img.shields.io/badge/Python-3.10%2B-3B82F6?style=flat-square&labelColor=16181D&logo=python&logoColor=white" alt="Python 3.10+" height="20" /></a>
  <a href="https://github.com/LocoSecurity/PawlObfuscator/blob/main/pyproject.toml#L28"><img src="https://img.shields.io/badge/Dependencies-Zero-34D399?style=flat-square&labelColor=16181D" alt="Dependencies Zero" height="20" /></a>
  <a href="https://github.com/LocoSecurity/PawlObfuscator#how-it-works"><img src="https://img.shields.io/badge/Lua-5.1%20--%205.4%20%7C%20LuaJIT%20%7C%20Luau-3B82F6?style=flat-square&labelColor=16181D&logo=lua&logoColor=white" alt="Lua 5.1 - 5.4 | LuaJIT | Luau" height="20" /></a>
  <a href="https://github.com/LocoSecurity/PawlObfuscator/releases/tag/v0.2.0"><img src="https://img.shields.io/badge/Release-v0.2.0-262A34?style=flat-square&labelColor=16181D" alt="Release v0.2.0" height="20" /></a>
  <a href="https://github.com/LocoSecurity/PawlObfuscator/releases/latest"><img src="https://img.shields.io/badge/Windows-PawlObfuscator.exe-3B82F6?style=flat-square&labelColor=16181D" alt="Windows PawlObfuscator.exe" height="20" /></a>
  <a href="https://github.com/LocoSecurity/PawlObfuscator/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-262A34?style=flat-square&labelColor=16181D" alt="License MIT" height="20" /></a>
</p>

<p>
  <strong>Zero-dependency Lua microkernel obfuscator, compiler inspector, and native Studio workbench.</strong><br />
  Replaces predictable flat <code>while true</code> VM loops and static constant pools with encrypted micro-tasks,<br />
  code-bound virtual memory paging, coupled <code>(E, D)</code> Feistel entropy, and balanced BST dispatch.
</p>

<p>
  <a href="#quickstart">Quickstart</a> &nbsp;·&nbsp;
  <a href="#pawlobfuscator-studio-desktop-workbench">Desktop Studio</a> &nbsp;·&nbsp;
  <a href="#how-it-works">Architecture</a> &nbsp;·&nbsp;
  <a href="#presets">Presets</a> &nbsp;·&nbsp;
  <a href="#cli--python-api">CLI &amp; Python API</a> &nbsp;·&nbsp;
  <a href="./docs/SPECIFICATION.md">Binary Spec</a>
</p>

</div>

---

## Highlights

- **Zero Core & GUI Dependencies** — Runs cleanly on standard Python 3.10+ (`tkinter`/`stdlib` UI included) or as standalone Windows executables (`PawlObfuscator.exe` / `PawlObfuscator-CLI.exe`).
- **True Microkernel Execution Model** — Compiles Lua source to Micro-IR blocks, shuffles Task PIDs across a balanced BST dispatcher (`≤ 6` comparisons), and chains encrypted execution through coupled `(E, D)` Feistel state evolution.
- **Portable Pure-Lua Output** — Generated scripts run without modification across **Lua 5.1, 5.2, 5.3, 5.4, LuaJIT, and Luau**, preserving closures, upvalues, varargs, metatables, `pcall`, `coroutine.yield()`, `goto`, and `O(1)` tail calls.
- **Built-in Visual Analysis** — Inspect Process Control Blocks, randomized Syscall Trap Vectors, MMU page density, and interactive zoomable Control-Flow Graphs right inside the desktop app.

---

## Quickstart

### Windows Standalone Executables *(No Python Required)*

1. Download **`PawlObfuscator.exe`** *(Desktop Workbench)* or **`PawlObfuscator-CLI.exe`** *(Headless CLI)* from [**GitHub Releases**](https://github.com/LocoSecurity/PawlObfuscator/releases/latest).
2. Double-click **`PawlObfuscator.exe`**, open or paste any `.lua` script (or pick one from **Samples**), select a protection preset (`Light`, `Balanced`, `Kernel`, `Paranoid`), and click **`▶ Protect Kernel`** (`Ctrl+Enter` / `F5`).
3. Use **`Batch Folder…`** to obfuscate an entire directory tree of `.lua` scripts in one pass.

### From Source via Python 3.10+

```bash
git clone https://github.com/LocoSecurity/PawlObfuscator.git
cd PawlObfuscator

# Install package (zero third-party dependencies for CLI, API, and Studio UI)
pip install -e .

# Launch PawlObfuscator Studio
python -m pawlobfuscator ui
```

---

## PawlObfuscator Studio (Desktop Workbench)

Engineered with a responsive dark-graphite workspace, line-numbered Lua syntax highlighting, live kernel tuning steppers, and hardware-smooth previews even on single-line minified `Paranoid` builds.

<p align="center">
  <img src="./assets/studio-demo.gif" width="84%" />
</p>

<p align="center">
  <img src="./assets/screenshot-studio.png" width="46%" />&nbsp;&nbsp;<img src="./assets/screenshot-cfg.png" width="46%" />
</p>
<p align="center">
  <sub><b>Split Lua Workbench</b> &nbsp;·&nbsp; <b>Interactive Control-Flow Graph</b></sub>
</p>

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+Enter` / `F5` | Compile & Protect Lua script |
| `Ctrl+O` / `Ctrl+S` | Open `.lua` source / Save `.obf.lua` kernel |
| `Ctrl+Shift+C` | Copy full protected output to clipboard |
| `Ctrl+1` / `Ctrl+2` / `Ctrl+3` | Switch between Studio Editor, Architecture & CFG tabs |

---

## How It Works

Conventional Lua obfuscators rely on a monolithic `constants[]` array and a single sequential `while true do pc = pc + 1` loop—the primary target of static devirtualizers and runtime tracers. PawlObfuscator replaces that pattern across two decoupled phases:

<div align="center">
  <img src="./assets/architecture.svg" width="100%" />
</div>

| Subsystem | Traditional Flat-Loop VM | **PawlObfuscator Microkernel** |
| :--- | :--- | :--- |
| **Scheduler (`ksched`)** | Linear bytecode `pc` array | Shuffled Task PIDs, balanced BST dispatch (`≤ 6` cmps), live-register opaque splits & `O(1)` tail calls |
| **Virtual Memory (`kmmu`)** | Cleartext `constants[]` table | Sparse encrypted physical frames, 16-bit keyed MAC verification, ring-buffer TLB eviction & code-bound `page_secret`s |
| **Entropy Engine (`kentropy`)** | Static encrypted bytecode chunk | Coupled `(E, D)` 3-lane S-Box Sponge, per-IP opcode rotation, Base85 blocks & 8-word nonce terminators |
| **Syscall ABI (`ksyscall`)** | Direct `_G` / `getfenv` lookups | Sharded global/string keys (`GETENV_REG`/`SETENV_REG`) routed through randomized trap vectors |
| **Integer Synthesis (`kmba`)** | Plain constants & literal masks | Variable-coupled Mixed Boolean-Arithmetic lattice roots (`_LAT_0..3`) with zero `2^31` literal signatures |
| **Tamper Defense** | Runtime `if debug` checks | Zero-branch algebraic attestation folding hook/tamper telemetry into initial keys + CFG-entangled decoy blocks |
| **Bitwise Portability** | Version-locked `bit32` / `&` | Pure-Lua 256-entry nibble-XOR table `_X4` (`_G.bit32` spy immune) with dynamic Lua 5.3/5.4 64-bit promotion |

<details>
<summary><b>Compiler Pass Pipeline Details (7 Stages)</b></summary>

1. **Pure-Python Lua Frontend (`lexer.py`, `parser.py`, `compiler.py`):** Tokenizes Lua `5.1`–`5.4` source, validates operator precedence, scoped `goto`/`::label::` jumps, and `<const>` locals, analyzes lexical upvalue capture cells, and lowers to CFG Basic Blocks.
2. **IR Folding & Universal Sharding (`optimize.py`, `string_shard.py`):** Folds constant expressions safely and splits both string literals and global API symbol lookups across distinct MMU virtual addresses.
3. **Opaque Micro-Splitting (`micro_split.py`):** Breaks linear sequences into fine-grained micro-tasks linked by deterministic mathematical predicates tied to `OP_SAFE_INT` live registers.
4. **Entangled Decoy Fibers (`decoy_procs.py`):** Inserts live decoy basic blocks directly inside prototype CFGs so skipping or patching them desynchronizes `(E, D)` key evolution downstream.
5. **Syscall Remapping & BST Permutation (`syscall_remap.py`, `emitter.py`):** Randomizes opcode encodings across prime radices, emits fake opcode arms, and constructs a balanced BST instruction decoder.
6. **Code-Bound MMU Paging (`mmu_paging.py`):** Packs pooled constants into encrypted frames while binding `page_secret` operands exclusively inside encrypted task words.
7. **Coupled Feistel Sponge & MBA Synthesis (`entropy_chain.py`, `mba_synth.py`):** Encrypts blocks with Sponge autokey feedback, computes coupled edge deltas `(dE, dD)`, encodes payloads in Base85, and obfuscates scalar constants via MBA identities.

</details>

> Deep architectural documentation: [**Architecture**](./docs/ARCHITECTURE.md) · [**Binary & ABI Specification**](./docs/SPECIFICATION.md) · [**Benchmarks & Tradeoffs**](./docs/BENCHMARKS.md)

---

## Presets

| Preset | MMU Page / TLB | String Shard | Micro-Split | Causal Entropy + Base85 | Anti-Hook | Minify | Best For |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`light`** | 8 / 4 | Off | Off | Base85 Only | Off | Off | Latency-sensitive hot loops |
| **`balanced`** | 6 / 3 | `≥ 12 B` | 7 insts | On | Off | Off | Everyday protection & speed |
| **`kernel`** *(default)* | 4 / 2 | `≥ 8 B` | 5 insts | On | On | Off | Full microkernel hardening |
| **`paranoid`** | 2 / 1 | `≥ 6 B` | 3 insts | On | On | On | Maximum anti-analysis & density |

---

## CLI & Python API

```bash
# Protect a script with the default `kernel` profile
python -m pawlobfuscator obfuscate examples/hello_kernel.lua -o hello.obf.lua

# Compile under `paranoid` preset with deterministic seed
python -m pawlobfuscator obfuscate examples/fibonacci_closures.lua -o fib.obf.lua -p paranoid --seed 2026

# Inspect Prototype PCBs, MMU pages, Syscall Trap IDs & Causal Entropy keys
python -m pawlobfuscator inspect examples/hello_kernel.lua

# Export a Mermaid Control-Flow Graph diagram
python -m pawlobfuscator graph examples/fibonacci_closures.lua -o cfg.md

# Print preset table
python -m pawlobfuscator presets
```

```python
from pawlobfuscator import get_preset, obfuscate

with open("examples/mini_rpg_state.lua", "r", encoding="utf-8") as src_file:
    source = src_file.read()

cfg = get_preset("kernel", seed=2026)
report = obfuscate(source, cfg)

print(f"Protos={report.protos} Tasks={report.basic_blocks} Pages={report.mmu_pages}")
with open("mini_rpg_state.obf.lua", "w", encoding="utf-8") as out_file:
    out_file.write(report.output_code)
```

---

## Building Windows Executables Locally

```powershell
pip install -e ".[build]"
python -m PyInstaller --noconfirm --onefile --windowed --name PawlObfuscator --icon assets/icon.ico --add-data "assets/icon.ico;assets" pawlobfuscator/launcher.py
python -m PyInstaller --noconfirm --onefile --console --exclude-module tkinter --name PawlObfuscator-CLI --icon assets/icon.ico pawlobfuscator/cli.py
```

Pushing any `v*` tag triggers [`.github/workflows/release.yml`](./.github/workflows/release.yml) on GitHub Actions to run tests and attach `PawlObfuscator.exe` + `PawlObfuscator-CLI.exe` automatically to the GitHub Release.

---

## Repository Structure

```text
PawlObfuscator/
├── .github/workflows/      # CI test matrix (Windows/Linux/macOS) & Windows EXE release builder
├── assets/                 # Branding banners, architecture schematic, app screenshots & icon
├── docs/                   # Architecture guide, binary/ABI spec & benchmark notes
├── examples/               # Sample Lua programs & Python integration demo
├── pawlobfuscator/
│   ├── ui.py               # PawlObfuscator Studio desktop workbench GUI
│   ├── ui_widgets.py       # Syntax editor, interactive CFG canvas, telemetry tables & dark UI controls
│   ├── launcher.py         # Smart GUI/CLI binary entry point
│   ├── lexer.py            # Single-pass Lua 5.1–5.4 tokenizer
│   ├── parser.py           # Iterative precedence-climbing AST builder
│   ├── compiler.py         # CFG basic-block & Micro-IR compiler
│   ├── passes/             # Optimizer, Sharding, Micro-Split, Decoys, MMU, Sponge, MBA
│   └── runtime/            # Portable Lua 5.1–5.4 / LuaJIT / Luau microkernel emitter
└── tests/                  # Lexer, IR, pass invariants, fuzzing & adversarial attack tests
```

## Verification & Contributing

```bash
python -m unittest discover -s tests -v
```

Contributions are welcome — see [**CONTRIBUTING.md**](./CONTRIBUTING.md) and [**CHANGELOG.md**](./CHANGELOG.md). Released under the [**MIT License**](./LICENSE).
