# PawlObfuscator Binary & ABI Specification

## 1. Instruction Word Packing (3 × 31-bit Words)

All encrypted integers in `PawlObfuscator` operate modulo $M = 2^{31} = 2{,}147{,}483{,}648$ with intermediate products strictly bounded below $2^{52} < 2^{53}$ for universal IEEE-754 double and Lua 5.4 integer compatibility.

### Dynamic Opcode Rotation
Before packing instruction $k$ under coupled causal state $(E, D)$ and per-build `_SBOX`:
```text
op_shift   = (E + SBOX[(E + D) & 255]) % OP_RADIX
op_rotated = (phys_op + op_shift) % OP_RADIX
```
At runtime:
```text
op_shift = (E + SBOX[((E + D) % 256) + 1]) % OP_RADIX
op       = ((w0 % OP_RADIX) - op_shift) % OP_RADIX
```

### Standard Instructions
| Word | Layout | Range |
|---|---|---|
| `w0` | `op_rotated + (a + 1) * OP_RADIX` | `op_rotated ∈ [0, OP_RADIX - 1]`, `OP_RADIX ∈ {131..251}` |
| `w1` | `b + 1` | `b ∈ [-1, 2,147,483,646]` (`LOADK`/`GETENV`/`SETENV`/`FORPREP` carry `vaddr`) |
| `w2` | `c + 1` | `c ∈ [-1, 2,147,483,646]` (`LOADK`/`GETENV`/`SETENV`/`FORPREP` carry `page_secret`) |

### `OP_SETLIST` Instruction
| Word | Layout | Semantics |
|---|---|---|
| `w0` | `op_rotated + (c + 1) * OP_RADIX + (a + 1) * (OP_RADIX * CRADIX)` | `a` = table register, `c` = item count (`-1` for `pcb.top`), `CRADIX ∈ {41..61}` |
| `w1` | `b + 1` | `b` = start register |
| `w2` | `aux` | `aux` = 0-based array offset |

### Base85 Block Packing
Each 31-bit encrypted word $w \in [0, 2^{31}-1]$ is encoded into 5 little-endian Base85 characters from ASCII `[35..91] ∪ [93..120]` (avoiding `"` and `\`).

---

## 2. Encrypted Terminator Format (8 × 31-bit Words, Zero Constant Padding)

The final 8 decrypted words of every basic block encode its IPC transition using per-build randomized terminator tags (`_TERM_JUMP`, `_TERM_BRANCH`, `_TERM_RETURN`, `_TERM_TAILCALL`) and CSPRNG nonces `n*` in unused slots:

| Tag Variable | Name | Fields (`t0 .. t0+7`) |
|---|---|---|
| `_TERM_JUMP` | `JUMP` | `[tag, target_pid, delta_E, delta_D, n1, n2, n3, n4]` |
| `_TERM_BRANCH` | `BRANCH` | `[tag, cond_reg, true_pid, false_pid, t_dE, f_dE, t_dD, f_dD]` |
| `_TERM_RETURN` | `RETURN` | `[tag, src_reg, count + 1, n1, n2, n3, n4, n5]` (`count = -1` uses `pcb.top`) |
| `_TERM_TAILCALL` | `TAILCALL` | `[tag, fn_reg, arg_count + 1, n1, n2, n3, n4, n5]` |

---

## 3. MMU Page Format & 3-Lane Sponge Encryption

Each MMU physical frame stores `{ page_salt, encrypted_byte_string }` keyed by sparse `phys_id`:

```text
Plaintext Page Header:
  [slot_count : uint16 LE]
  Followed by `slot_count` sequential records:
    0x00                     -> nil
    0x01                     -> false
    0x02                     -> true
    0x03 [len:u16] [ascii]   -> finite int/float parsed via tonumber()
    0x04                     -> +inf (1/0)
    0x05                     -> -inf (-1/0)
    0x06                     -> NaN (0/0)
    0x07 [len:u32] [bytes]   -> arbitrary binary/UTF-8 string

Page Trailer:
  [mac : uint16 LE]  where mac = rolling polynomial checksum initialized with (page_secret % 65536)
```

`page_secret` is **never stored inside `_mmu_pages`**; it is delivered at runtime exclusively via the decrypted `c` operand of instructions referencing that page.

---

## 4. Syscall Traps

- `SYS_ENV_GET(key)` — Resolves sharded or MMU-decoded global key against `_ENV_REF` (returning `_ENV_REF` itself for `"_ENV"`).
- `SYS_ENV_SET(key, val)` — Assigns into `_ENV_REF[key]` (or rebinds `_ENV_REF` when `key == "_ENV"`).
- `SYS_CALL(fn, ...)` — Dispatches standard function invocations.
- `SYS_TAILCALL(fn, ...)` — Dispatches host tail invocations when callee is external.
- `SYS_MMU_READ(vaddr, page_secret)` — Reads a constant via the TLB-cached MMU decoder.
