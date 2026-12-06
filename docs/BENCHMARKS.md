# PawlObfuscator Performance & Size Characteristics

## Architectural Tradeoffs

PawlObfuscator replaces flat linear VM bytecode with a multi-layered encrypted microkernel runtime:

- **Base85 Block Compression:** Every 31-bit instruction/terminator word is encoded in 5 printable Base85 characters, decoded lazily into an encrypted word array on first block access (`blk[3]`).
- **Balanced BST Opcode Dispatch:** Instead of a linear 48-branch `if/elseif` chain (~24 comparisons avg), PawlObfuscator emits a balanced binary search tree over per-build randomized opcode numbers ($\le 6$ comparisons per instruction).
- **Zero-Allocation Hot-Path Specializations:**
  - `OP_CALL` skips `_pack` table allocation for `0`-result and `1`-result calls.
  - `_kexec` reuses one `plain_buf` scratch table across all basic-block transitions inside a call.
  - Non-vararg functions share one immutable `_EMPTY_VA = { n = 0 }`.
  - `_bxor8` uses a 256-entry pure-Lua nibble lookup table `_X4` ($O(1)$ per byte) rather than an 8-iteration bit loop.

## Preset Guidance

| Use Case | Recommended Preset | Notes |
|---|---|---|
| Game loops / high-frequency callbacks | `light` or `balanced` | Keeps TLB cache larger (`4`/`3`) and larger micro-split slices (`7` insts) |
| General scripts / licensing / logic | `kernel` *(default)* | Full sponge cipher, code-bound MMU secrets, sharded strings & globals, zero-branch attestation |
| Maximum hardening / secret protection | `paranoid` | Smallest MMU pages (`2` items, TLB cap `1`), `3`-instruction micro-splits, minified + scrambled output |

## Running Local Checks

To benchmark or verify obfuscated output against your installed Lua runtime (`lua5.4`, `lua`, or `luajit`):

```bash
python -m unittest discover -s tests -v
```
