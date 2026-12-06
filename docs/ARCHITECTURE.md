# PawlObfuscator Architecture & Design Principles

> **Core Thesis:** Traditional Lua VM obfuscators compile scripts into a single flat `while true do` instruction-pointer (`pc`) dispatch loop backed by a static `constants[]` array. Static and dynamic devirtualizers exploit this predictable structure by tracing `pc` and dumping `constants[]`. **PawlObfuscator** replaces that flat VM with a self-contained **microkernel runtime** embedded directly inside portable Lua.

---

## 1. Cooperative Fiber Scheduler (`ksched`) & Balanced BST Dispatch

In `PawlObfuscator`, every compiled Lua function (`FunctionProto`) is partitioned into Control-Flow Graph (CFG) basic blocks (`BasicBlock`), and each block is assigned a **randomized per-build Process ID (`task_pid`)** and stored out of order inside the prototype's array-encoded task table.

When a function executes:
1. `_boot_pcb` allocates a **Process Control Block (PCB)** containing private virtual registers (`regs`), vararg packet (`varargs`), initial `task_pid`, and the **coupled Feistel state `(E, D)`**.
2. Each scheduler tick decrypts one task frame and executes its micro-instructions through a **balanced Binary Search Tree (BST)** dispatcher ($\le 6$ comparisons per instruction) populated with both real shuffled opcodes and interleaved decoy opcode handlers across `[0 .. OP_RADIX - 1]`.
3. **Stackless Trampoline Fibers:** Wrapping functions in `coroutine.create` breaks scripts using `coroutine.yield()` and interferes with host C-to-Lua callbacks (`table.sort`, `pcall`, metamethods). PawlObfuscator's stackless PCB trampoline preserves native `coroutine.yield()` and host callbacks seamlessly while enabling **O(1)-stack tail calls** across protected closures.
4. **Cryptographically Entangled Decoy Micro-Blocks:** Instead of inert background ticks that static dead-store slicers can drop, `decoy_procs.py` injects encrypted decoy blocks directly into `proto.blocks` along CFG edges (`real_A -> decoy -> real_B`) advancing the coupled Feistel state `(E, D)`.

---

## 2. Virtual Memory Management Unit (`kmmu`) with Code-Bound Key Shares

Traditional encrypted constant pools fail if an attacker statically simulates `_decode_page(phys_id)` over the constant table alone.

In PawlObfuscator:
1. **Universal String Sharding (`string_shard.py`):** Both string literals (`LOADK`) and global variable/API names (`GETENV`, `SETENV`) are partitioned into shuffled fragments across distinct MMU pages and reassembled dynamically in registers (`GETENV_REG`, `SETENV_REG`).
2. **Code-Bound Page Key Shares (`page_secret`):** Each sparse physical frame (`phys_id ∈ [100..]`) is encrypted under a **3-lane S-Box Sponge** keystream mixed with a random 31-bit `page_secret` that is **absent from `_mmu_pages`**. Instead, `page_secret` lives inside the encrypted `c` operand of the instructions (`LOADK`, `GETENV`, `SETENV`, `FORPREP`) that reference that page—making static MMU extraction impossible without first breaking Causal Entropy to decrypt the code blocks.
3. **Keyed 16-Bit Page MAC & Bounded L0/L1 TLB Eviction:** `_decode_page` verifies a `page_secret`-bound 16-bit MAC before parsing records (latching `_poison_latch` on tamper) and uses an L0 hot-page fast path backed by a ring-buffer TLB + localized `_X4` nibble-XOR table (no global `pairs` or `bit32` spy surface).

---

## 3. Coupled Feistel Causal Entropy Chaining & Dynamic Opcode Rotation (`kentropy`)

Each basic block $B_i$ is assigned an independent random 62-bit entry key pair $(K_{in,E}(B_i), K_{in,D}(B_i))$ and a random `block_salt`.
Its instructions and its **8-word nonce-filled IPC terminator** (zero `[0, 0, 0]` padding) are encrypted with a **93-bit 3-lane nonlinear S-Box Sponge** with plaintext autokey feedback.

1. **Dual-State Non-Linear S-Box Opcode Rotation:** Before packing instruction $k$, its physical opcode is shifted non-linearly through both coupled Feistel lanes $(E, D)$ and the per-build `_SBOX`:
   $$\text{shift} = \big(E + S[(E + D) \bmod 256]\big) \bmod R$$
   $$\text{op} = \big((w_0 \bmod R) - \text{shift}\big) \bmod R$$
2. **Coupled Feistel State Progression:** Each instruction advances `(E, D)` nonlinearly through the per-build shuffled 256-entry `_SBOX`:
   $$E' = \big((E + w_0 + S[D \bmod 256] \cdot 2^{16}) \cdot m_1 + c_1\big) \bmod 2^{31}$$
   $$D' = \big((D + w_1 + w_2 + S[E' \bmod 256] \cdot 2^8) \cdot m_2 + c_2\big) \bmod 2^{31}$$
3. **Dual Edge Convergence Deltas:** For every CFG edge $B_i \to B_j$, `entropy_chain.py` computes $(\Delta_E, \Delta_D)$ so branches and loops converge mathematically to $(K_{in,E}(B_j), K_{in,D}(B_j))$.

---

## 4. Zero-Branch Algebraic Environment & Anti-Debug Attestation (`H_env`)

Instead of an `if hooked then error(...) end` check that an attacker can trivially patch:
- `_env_attest()` accumulates a per-build weighted sum $H_{\text{env}}$ across 17 randomized runtime invariants (native C non-dumpability across localized stdlib primitives, Lua closure `string.dump` verification + `"\x1BL"` header magic, `debug.gethook() == nil`, and anti-`Luau` spoof checks).
- At compile time, prototypes store masked entry keys $(K_{in,E} - H_{\text{expected}}) \bmod 2^{31}$ and $(K_{in,D} - H_{\text{expected}}) \bmod 2^{31}$, adding `_BOOT_H` cleanly on boot—so any tampered or hooked environment silently diverges without any conditional poison branch.
- Inside `_kexec`, branchless periodic `debug.gethook()` key-folding detects hooks attached mid-execution without introducing an explicit patchable conditional trap branch.

---

## 5. S-Box Coupled MBA Lattice & Live-Register Opaque Predicates (`kmba` / `micro_split`)

- **Non-Linear S-Box MBA (`mba_synth.py`):** Emits runtime lattice roots `_LAT_0..3` alongside per-build 256-entry `_SBOX` lookups so kernel constants resist both constant folding and linear SMT/Z3 algebraic simplification, with zero literal `2147483648` giveaways.
- **Live-Register Opaque Predicates (`micro_split.py`):** Coerces live registers safely via `OP_SAFE_INT` and branches on number-theoretic/MBA identities (`(x*(x+1)) % 2 == 0`, `(x*(x+1)*(x+2)) % 6 == k`, `((x^y) + 2*(x&y)) == x + y`) that static constant propagation cannot fold.
