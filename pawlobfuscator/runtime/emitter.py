"""PawlObfuscator Microkernel Runtime Emitter.

Emits a single, self-contained pure-Lua file featuring:
  1. Pure-Lua 4-bit nibble XOR table (_X4) & per-build 256-entry S-Box (_SBOX)
     with optional native Lua 5.3/5.4 64-bit bitwise/idiv promotion
  2. Virtual MMU with code-bound page secrets, 3-lane S-Box Sponge decryption,
     16-bit keyed MAC verification, and ring-buffer TLB eviction (no `pairs` leak)
  3. Zero-branch algebraic environment & anti-debug attestation (H_env)
  4. Coupled (E, D) Feistel Causal Entropy engine with dynamic opcode rotation,
     Base85 block payloads, autokey Sponge decryption, and entangled decoy tasks
  5. Balanced Binary Search Tree (BST) dispatcher with randomized decoy handlers
  6. Array-encoded PCB prototypes and randomized non-sequential symbol scrambling
"""

from __future__ import annotations

import random
import re
from typing import Dict, Iterable, List, Optional, Tuple

from ..config import ObfuscationConfig
from ..ir import KernelImage, Op
from ..passes.entropy_chain import BASE85_ALPHABET, MOD31, encode_base85_words
from ..passes.mba_synth import create_lattice_roots, synthesize_lua_int


_LUA_BYTE_MAP: Tuple[str, ...] = tuple(
    chr(b) if (32 <= b <= 126 and b not in (34, 92) and not (48 <= b <= 57)) else f"\\{b:03d}"
    for b in range(256)
)


def _lua_byte_literal(raw_bytes: Iterable[int]) -> str:
    """Encode arbitrary bytes as a universal 3-digit escaped Lua string literal."""
    return '"' + "".join(map(_LUA_BYTE_MAP.__getitem__, raw_bytes)) + '"'


class _IdentifierObfuscator:
    """Renames internal runtime symbols to non-sequential random identifiers."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.mapping: Dict[str, str] = {}
        self._used: set[str] = set()

    def name(self, logical: str) -> str:
        if logical not in self.mapping:
            while True:
                p = self.rng.choice(["_k", "_o", "_v", "_x", "_q", "_z"])
                tag = "".join(self.rng.choices("0123456789abcdefABCDEF", k=4))
                cand = f"{p}{tag}"
                if cand not in self._used:
                    self._used.add(cand)
                    self.mapping[logical] = cand
                    break
        return self.mapping[logical]


def _handler_bodies() -> Dict[str, str]:
    """Return mapping of logical OP_* name -> Lua handler statement."""
    return {
        "OP_NOP": "-- nop",
        "OP_LOADK": "regs[a] = _mmu_read(b, c)",
        "OP_LOADNIL": "for _li = a, a + b - 1 do regs[_li] = nil end",
        "OP_LOADBOOL": "regs[a] = (b ~= 0)",
        "OP_MOVE": "regs[a] = regs[b]",
        "OP_NEWCELL": "regs[a] = { regs[b] }",
        "OP_GETCELL": "regs[a] = regs[b][1]",
        "OP_SETCELL": "regs[a][1] = regs[b]",
        "OP_GETUPVAL": "regs[a] = upvals[b][1]",
        "OP_SETUPVAL": "upvals[a][1] = regs[b]",
        "OP_GETENV": "regs[a] = _sys_env_get(_mmu_read(b, c))",
        "OP_SETENV": "_sys_env_set(_mmu_read(b, c), regs[a])",
        "OP_GETENV_REG": "regs[a] = _sys_env_get(regs[b])",
        "OP_SETENV_REG": "_sys_env_set(regs[a], regs[b])",
        "OP_NEWTABLE": "regs[a] = {}",
        "OP_GETTABLE": "regs[a] = regs[b][regs[c]]",
        "OP_SETTABLE": "regs[a][regs[b]] = regs[c]",
        "OP_SETLIST": (
            "local _cv = _floor(w0 / _OP_RADIX) % _SETLIST_CRADIX - 1; "
            "local _av = _floor(w0 / _SETLIST_ARADIX) - 1; "
            "local _bv = w1 - 1; "
            "local _tbl = regs[_av]; "
            "local _lr = (_cv == -1) and top or (_bv + _cv - 1); "
            "for _ri = _bv, _lr do _tbl[w2 + (_ri - _bv) + 1] = regs[_ri] end"
        ),
        "OP_ADD": "regs[a] = regs[b] + regs[c]",
        "OP_SUB": "regs[a] = regs[b] - regs[c]",
        "OP_MUL": "regs[a] = regs[b] * regs[c]",
        "OP_DIV": "regs[a] = regs[b] / regs[c]",
        "OP_IDIV": "regs[a] = _idiv_fn(regs[b], regs[c])",
        "OP_MOD": "regs[a] = regs[b] % regs[c]",
        "OP_POW": "regs[a] = regs[b] ^ regs[c]",
        "OP_CONCAT": "regs[a] = regs[b] .. regs[c]",
        "OP_EQ": "regs[a] = (regs[b] == regs[c])",
        "OP_NE": "regs[a] = (regs[b] ~= regs[c])",
        "OP_LT": "regs[a] = (regs[b] < regs[c])",
        "OP_LE": "regs[a] = (regs[b] <= regs[c])",
        "OP_BAND": "regs[a] = _band_fn(regs[b], regs[c])",
        "OP_BOR": "regs[a] = _bor_fn(regs[b], regs[c])",
        "OP_BXOR": "regs[a] = _bxor_fn(regs[b], regs[c])",
        "OP_SHL": "regs[a] = _shl_fn(regs[b], regs[c])",
        "OP_SHR": "regs[a] = _shr_fn(regs[b], regs[c])",
        "OP_UNM": "regs[a] = -regs[b]",
        "OP_NOT": "regs[a] = not regs[b]",
        "OP_LEN": "regs[a] = #regs[b]",
        "OP_BNOT": "regs[a] = _bnot_fn(regs[b])",
        "OP_CLOSURE": "regs[a] = _make_closure(b, regs, upvals)",
        "OP_VARARG": (
            "local _vn = varargs.n; "
            "if b == -1 then "
            "for _k = 1, _vn do regs[a + _k - 1] = varargs[_k] end; "
            "top = a + _vn - 1 "
            "else "
            "for _k = 1, b do regs[a + _k - 1] = varargs[_k] end "
            "end"
        ),
        "OP_CALL": (
            "local _fn = regs[a]; "
            "local _la = (b == -1) and top or (a + b); "
            "if c == 0 then "
            "_sys_call(_fn, _unpack(regs, a + 1, _la)) "
            "elseif c == 1 then "
            "regs[a] = _sys_call(_fn, _unpack(regs, a + 1, _la)) "
            "else "
            "local _res = _pack(_sys_call(_fn, _unpack(regs, a + 1, _la))); "
            "if c == -1 then "
            "for _k = 1, _res.n do regs[a + _k - 1] = _res[_k] end; "
            "top = a + _res.n - 1 "
            "else "
            "for _k = 1, c do regs[a + _k - 1] = _res[_k] end "
            "end end"
        ),
        "OP_FORPREP": (
            "local _rs, _rl, _rst = regs[a], regs[a + 1], regs[a + 2]; "
            "local _s, _l, _st = _tonumber(_rs), _tonumber(_rl), _tonumber(_rst); "
            "if not (_s and _l and _st) then _error(_mmu_read(b, c), 2) end; "
            'if _mtype and _st == 0 and _VER == "Lua 5.4" then _error("\'for\' step is zero", 2) end; '
            'if _mtype and (_mtype(_s) == "float" or _mtype(_st) == "float" or _type(_rs) == "string" or _type(_rst) == "string") then '
            "_s = _s + 0.0; _st = _st + 0.0 end; "
            "regs[a], regs[a + 1], regs[a + 2] = _s, _l, _st"
        ),
        "OP_SAFE_INT": (
            "local _sv = regs[b]; "
            'if _type(_sv) == "number" and _sv == _sv and _sv >= -100000000 and _sv <= 100000000 then '
            "regs[a] = _floor(_sv) % 65536 else regs[a] = 0 end"
        ),
    }


def _emit_bst_dispatcher(
    items: List[Tuple[int, str, str]],
    indent: str = "        ",
) -> str:
    """Emit a balanced binary search tree over sorted (phys_val, sym_name, body)."""
    if len(items) == 1:
        _, sym, body = items[0]
        if body.startswith("--"):
            return f"{indent}if op == {sym} then end"
        return f"{indent}if op == {sym} then\n{indent}  {body}\n{indent}end"

    if len(items) == 2:
        _, s0, b0 = items[0]
        _, s1, b1 = items[1]
        return (
            f"{indent}if op == {s0} then\n{indent}  {b0}\n"
            f"{indent}elseif op == {s1} then\n{indent}  {b1}\n{indent}end"
        )

    mid = len(items) // 2
    _, pivot_sym, _ = items[mid]
    left_code = _emit_bst_dispatcher(items[:mid], indent + "  ")
    right_code = _emit_bst_dispatcher(items[mid:], indent + "  ")
    return (
        f"{indent}if op < {pivot_sym} then\n"
        f"{left_code}\n"
        f"{indent}else\n"
        f"{right_code}\n"
        f"{indent}end"
    )


def emit_pawl_script(image: KernelImage, config: ObfuscationConfig) -> str:
    """Serialize a transformed KernelImage into standalone executable Lua code."""
    rng = random.Random((image.build_seed or 1) ^ 0x5A5A5A5A)
    use_mba = config.enable_mba_synthesis

    scramble_active = config.scramble_symbols or config.minify_runtime
    sym_set: Dict[str, str] = {}
    if scramble_active:
        sym_rng = random.Random((image.build_seed or 1) ^ 0x73317331)
        obf = _IdentifierObfuscator(rng=sym_rng)
        sym_set = {sym: obf.name(sym) for sym in _RUNTIME_INTERNALS}
    mod31_sym = sym_set.get("_MOD31", "_MOD31")
    sbox_sym = sym_set.get("_SBOX", "_SBOX")
    compact = config.minify_runtime
    salt_bias = rng.randrange(10_000_000, 900_000_000) if config.enable_entropy_chaining else 0

    lattice_roots = create_lattice_roots(rng) if use_mba else []
    lattice_map = {sym_set.get(name, name): val for name, val, _ in lattice_roots}

    def mba(val: int) -> str:
        return synthesize_lua_int(
            val,
            rng,
            enabled=use_mba,
            lattice_map=lattice_map,
            sbox=image.sbox,
            mod31_name=mod31_sym,
            sbox_name=sbox_sym,
        )

    op_map = image.opcode_map
    syscalls = image.syscall_table
    addr_xor = int(image.metadata.get("mmu_addr_xor", 0))
    mmu_stride = int(image.metadata.get("mmu_stride", 1024))
    mmu_mul_a = int(image.metadata.get("mmu_mul_a", 1664525))
    mmu_inc_a = int(image.metadata.get("mmu_inc_a", 1013904223))
    mmu_mul_b = int(image.metadata.get("mmu_mul_b", 1103515))
    mmu_inc_b = int(image.metadata.get("mmu_inc_b", 12345))
    mmu_bias = int(image.metadata.get("mmu_bias", 987654321))
    ent_mul1 = int(image.metadata.get("ent_mul1", 1664525))
    ent_inc1 = int(image.metadata.get("ent_inc1", 1013904223))
    ent_mul2 = int(image.metadata.get("ent_mul2", 1103515))
    ent_inc2 = int(image.metadata.get("ent_inc2", 12345))
    ks_mul1 = int(image.metadata.get("ks_mul1", 1664525))
    ks_inc1 = int(image.metadata.get("ks_inc1", 1013904223))
    ks_mul2 = int(image.metadata.get("ks_mul2", 1103515))
    ks_inc2 = int(image.metadata.get("ks_inc2", 12345))
    ks_bias = int(image.metadata.get("ks_bias", 123456789))
    op_radix = int(image.metadata.get("op_radix", 128))
    setlist_cradix = int(image.metadata.get("setlist_cradix", 64))
    setlist_aradix = op_radix * setlist_cradix
    term_tags = dict(image.metadata.get("term_tags", {"jump": 1, "branch": 2, "return": 3, "tailcall": 4}))

    tlb_cap = max(1, config.mmu_tlb_capacity)
    entropy_flag = "true" if config.enable_entropy_chaining else "false"
    use_b85 = config.enable_base85_blocks
    anti_hook_flag = "true" if config.enable_anti_hook else "false"
    poison_val = rng.randrange(100_000, 999_999_999)

    # Zero-branch algebraic attestation weights: clean env produces sum(W_i) % MOD31
    n_checks = 17
    good_weights = [rng.randrange(10_000, 50_000_000) for _ in range(n_checks)]
    bad_weights = [
        (gw + rng.randrange(1_000_000, 50_000_000)) % MOD31 for gw in good_weights
    ]
    h_expected = sum(good_weights) % MOD31 if (config.enable_anti_hook and config.enable_entropy_chaining) else 0

    # Build encrypted MMU page table literal
    page_entries: List[str] = []
    for pg in image.mmu_pages:
        pid_expr = mba(int(pg["phys_id"]))
        salt_expr = mba(int(pg["salt"]))
        blob_lit = _lua_byte_literal(pg["enc_bytes"])  # type: ignore[arg-type]
        if compact:
            page_entries.append(f"[{pid_expr}]={{{salt_expr},{blob_lit}}}")
        else:
            page_entries.append(f"[{pid_expr}] = {{ {salt_expr}, {blob_lit} }}")
    if not page_entries:
        pages_lua = "{}"
    elif compact:
        pages_lua = "{" + ",".join(page_entries) + "}"
    else:
        pages_lua = "{\n    " + ",\n    ".join(page_entries) + "\n  }"

    # Build array-encoded proto table literal (zero readable field names)
    # proto = { [1]=np, [2]=va, [3]=cap, [4]=uv, [5]=ep, [6]=ee_masked, [7]=ed_masked, [8]=blks }
    proto_entries: List[str] = []
    cap_sep = "," if compact else ", "
    for proto in image.protos:
        cap_list = cap_sep.join("true" if c else "false" for c in proto.param_is_captured)
        uv_list = cap_sep.join(
            f"{{{'true' if uv.is_local else 'false'},{uv.index}}}"
            if compact
            else f"{{ {'true' if uv.is_local else 'false'}, {uv.index} }}"
            for uv in proto.upvals
        )
        block_list: List[str] = []
        blocks = list(proto.blocks.values())
        if config.enable_task_shuffling:
            rng.shuffle(blocks)
        for blk in blocks:
            if use_b85:
                payload_lit = '"' + encode_base85_words(blk.encrypted_words) + '"'
            elif compact:
                payload_lit = "{" + ",".join(str(w) for w in blk.encrypted_words) + "}"
            else:
                payload_lit = "{ " + ", ".join(str(w) for w in blk.encrypted_words) + " }"
            masked_salt = (blk.block_salt - salt_bias) & 0x7FFFFFFF
            if compact:
                block_list.append(
                    f"[{blk.task_pid}]={{{masked_salt},{payload_lit}}}"
                )
            else:
                block_list.append(
                    f"[{blk.task_pid}] = {{ {masked_salt}, {payload_lit} }}"
                )
        if compact:
            blocks_lua = "{" + ",".join(block_list) + "}"
        else:
            blocks_lua = "{ " + ", ".join(block_list) + " }"
        entry_pid = proto.blocks[proto.entry_block].task_pid
        ee_masked = (proto.entry_entropy - h_expected) % MOD31
        ed_masked = (proto.entry_d - h_expected) % MOD31
        if compact:
            proto_entries.append(
                f"[{proto.proto_id}]={{{proto.num_params},"
                f"{'true' if proto.has_vararg else 'false'},"
                f"{{{cap_list}}},{{{uv_list}}},"
                f"{mba(entry_pid)},{mba(ee_masked)},{mba(ed_masked)},{blocks_lua}}}"
            )
        else:
            proto_entries.append(
                f"[{proto.proto_id}] = {{\n"
                f"      {proto.num_params},\n"
                f"      {'true' if proto.has_vararg else 'false'},\n"
                f"      {{ {cap_list} }},\n"
                f"      {{ {uv_list} }},\n"
                f"      {mba(entry_pid)},\n"
                f"      {mba(ee_masked)},\n"
                f"      {mba(ed_masked)},\n"
                f"      {blocks_lua}\n"
                f"    }}"
            )
    if compact:
        protos_lua = "{" + ",".join(proto_entries) + "}"
    else:
        protos_lua = "{\n    " + ",\n    ".join(proto_entries) + "\n  }"

    # Shuffle op declarations and build balanced BST dispatcher (with fake decoy opcodes)
    bodies = _handler_bodies()
    used_phys = set(op_map.values())
    fake_pool = [x for x in range(0, op_radix) if x not in used_phys]
    rng.shuffle(fake_pool)
    fake_vals = fake_pool[: min(8, len(fake_pool))]
    fake_ops = [(f"OP_FAKE_{i}", val) for i, val in enumerate(fake_vals)]
    fake_bodies = [
        "regs[a] = (regs[b] or 0) + (w2 % 17)",
        "regs[a] = _bxor_fn(w1, w2)",
        "if regs[b] then regs[a] = _floor((w1 + w2) % _MOD31) end",
        "regs[a] = _mmu_read(b, c)",
        "top = a; regs[a] = (w0 % 256)",
        "regs[a] = not regs[b]",
        "regs[a] = _band_fn(w0, w1)",
        "regs[a] = _SBOX[(w1 % 256) + 1]",
    ]

    op_decls_list = [f"  local OP_{op.name} = {mba(op_map[int(op)])}" for op in Op]
    bst_items: List[Tuple[int, str, str]] = [
        (op_map[int(op)], f"OP_{op.name}", bodies[f"OP_{op.name}"]) for op in Op
    ]
    if config.enable_syscall_remap:
        for idx, (fname, fval) in enumerate(fake_ops):
            op_decls_list.append(f"  local {fname} = {mba(fval)}")
            bst_items.append((fval, fname, fake_bodies[idx % len(fake_bodies)]))

    rng.shuffle(op_decls_list)
    op_decls = "\n".join(op_decls_list)
    bst_items.sort(key=lambda item: item[0])
    dispatcher_lua = _emit_bst_dispatcher(bst_items, indent="        ")

    lattice_decls = "\n".join(f"  local {lname} = {lexpr}" for lname, _, lexpr in lattice_roots)
    sbox_lit = _lua_byte_literal(image.sbox)

    if use_b85:
        decrypt_block_lua = """  local _b85_abc = \"""" + BASE85_ALPHABET + """\"
  local _b85 = {}
  for _bi = 1, 85 do
    _b85[_byte(_b85_abc, _bi)] = _bi - 1
  end

  local function _decrypt_block(blk, e_st, d_st, out_buf)
    local enc_tbl = blk[3]
    local n
    if not enc_tbl then
      local s = blk[2]
      n = _floor(#s / 5)
      enc_tbl = {}
      local p = 1
      for _i = 1, n do
        local c1, c2, c3, c4, c5 = _byte(s, p, p + 4)
        enc_tbl[_i] = _b85[c1] + _b85[c2] * 85 + _b85[c3] * 7225 + _b85[c4] * 614125 + _b85[c5] * 52200625
        p = p + 5
      end
      blk[3] = enc_tbl
    else
      n = #enc_tbl
    end
    if not _ENTROPY_ON then
      for _i = 1, n do out_buf[_i] = enc_tbl[_i] end
      return out_buf, n
    end
    local salt = (blk[1] + _SALT_BIAS) % _MOD31
    local s0 = (e_st + ((salt * 131071) % _MOD31)) % _MOD31
    local s1 = (d_st + ((salt * 65537) % _MOD31) + _KS_BIAS) % _MOD31
    local s2 = (e_st + d_st + _SBOX[(salt % 256) + 1] * 65536) % _MOD31
    for _i = 1, n do
      s0 = (s0 * _KS_MUL1 + s1 + _SBOX[(s2 % 256) + 1] * 65536 + _KS_INC1) % _MOD31
      s1 = (s1 * _KS_MUL2 + s2 + _SBOX[(s0 % 256) + 1] * 256 + _KS_INC2) % _MOD31
      s2 = (s2 + _floor(s0 / 65536) + _SBOX[(s1 % 256) + 1]) % _MOD31
      local ks = (s0 + _SBOX[(s1 % 256) + 1] * 65536 + _SBOX[(s2 % 256) + 1] * 256) % _MOD31
      local pw = (enc_tbl[_i] - ks) % _MOD31
      out_buf[_i] = pw
      s2 = (s2 + pw) % _MOD31
    end
    return out_buf, n
  end"""
    else:
        decrypt_block_lua = """  local function _decrypt_block(blk, e_st, d_st, out_buf)
    local enc_tbl = blk[2]
    local n = #enc_tbl
    if not _ENTROPY_ON then
      for _i = 1, n do out_buf[_i] = enc_tbl[_i] end
      return out_buf, n
    end
    local salt = (blk[1] + _SALT_BIAS) % _MOD31
    local s0 = (e_st + ((salt * 131071) % _MOD31)) % _MOD31
    local s1 = (d_st + ((salt * 65537) % _MOD31) + _KS_BIAS) % _MOD31
    local s2 = (e_st + d_st + _SBOX[(salt % 256) + 1] * 65536) % _MOD31
    for _i = 1, n do
      s0 = (s0 * _KS_MUL1 + s1 + _SBOX[(s2 % 256) + 1] * 65536 + _KS_INC1) % _MOD31
      s1 = (s1 * _KS_MUL2 + s2 + _SBOX[(s0 % 256) + 1] * 256 + _KS_INC2) % _MOD31
      s2 = (s2 + _floor(s0 / 65536) + _SBOX[(s1 % 256) + 1]) % _MOD31
      local ks = (s0 + _SBOX[(s1 % 256) + 1] * 65536 + _SBOX[(s2 % 256) + 1] * 256) % _MOD31
      local pw = (enc_tbl[_i] - ks) % _MOD31
      out_buf[_i] = pw
      s2 = (s2 + pw) % _MOD31
    end
    return out_buf, n
  end"""

    # Shuffled attestation check lines
    attest_pairs = [
        ("(not _sdump and _is_luau) or (_sdump and _pcall(_sdump, _p1) and _pcall(_sdump, _p2) and _sdump(_p1) ~= _sdump(_p2))", good_weights[0], bad_weights[0]),
        ("(not _sdump and _is_luau) or (_sdump and _byte(_sdump(_p1), 1) == 27 and _byte(_sdump(_p1), 2) == 76)", good_weights[1], bad_weights[1]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _sdump)))", good_weights[2], bad_weights[2]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _floor)))", good_weights[3], bad_weights[3]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _byte)))", good_weights[4], bad_weights[4]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _char)))", good_weights[5], bad_weights[5]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _concat)))", good_weights[6], bad_weights[6]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _unpack)))", good_weights[7], bad_weights[7]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _select)))", good_weights[8], bad_weights[8]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _tonumber)))", good_weights[9], bad_weights[9]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _setmetatable)))", good_weights[10], bad_weights[10]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _pcall)))", good_weights[11], bad_weights[11]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _error)))", good_weights[12], bad_weights[12]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _type)))", good_weights[13], bad_weights[13]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _pairs)))", good_weights[14], bad_weights[14]),
        ("(not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _rawget)))", good_weights[15], bad_weights[15]),
        (
            "(not _debug) or (_type(_debug) == \"table\" and ((not _debug.gethook) or (_debug.gethook() == nil and ((not _sdump and _is_luau) or (_sdump and (not _pcall(_sdump, _debug.gethook)))))))",
            good_weights[16],
            bad_weights[16],
        ),
    ]
    rng.shuffle(attest_pairs)
    attest_lines = "\n".join(
        f"    _ah = (_ah + (({cond}) and {mba(gw)} or {mba(bw)})) % _MOD31"
        for cond, gw, bw in attest_pairs
    )

    banner_code = ""
    if config.emit_boot_banner:
        banner_code = (
            f'  if _ENV_REF and _ENV_REF.print then\n'
            f'    _ENV_REF.print("[PawlObfuscator] Booting microkernel image '
            f'(preset={config.preset}, protos={len(image.protos)}, pages={len(image.mmu_pages)})")\n'
            f'  end\n'
        )

    header_comment = (
        ""
        if (config.scramble_symbols or config.minify_runtime)
        else (
            f"--[=[\n"
            f"  Protected by PawlObfuscator Microkernel Engine\n"
            f"  Preset: {config.preset} | Protos: {len(image.protos)} | MMU Pages: {len(image.mmu_pages)} | Entangled Decoys: {len(image.decoy_tasks)}\n"
            f"]=]\n"
        )
    )

    lines = f"""{header_comment}return (function(...)
  local _unpack = table.unpack or unpack
  local _select = select
  local _floor = math.floor
  local _char = string.char
  local _byte = string.byte
  local _sdump = string.dump
  local _concat = table.concat
  local _tonumber = tonumber
  local _type = type
  local _mtype = math.type
  local _error = error
  local _pcall = pcall
  local _pairs = pairs
  local _rawget = rawget
  local _setmetatable = setmetatable
  local _remove = table.remove
  local _load = load or loadstring
  local _debug = debug
  local _getfenv = getfenv
  local _bit32_ref = bit32
  local _tbl_lib = table
  local _VER = _VERSION
  local _ENV_REF = _ENV or (_getfenv and _getfenv(1)) or _G

  local _MOD31 = 65536 * 32768
{lattice_decls}
  local _sbox_raw = {sbox_lit}
  local _SBOX = {{}}
  for _si = 1, 256 do
    _SBOX[_si] = _byte(_sbox_raw, _si)
  end

  local _ADDR_XOR = {mba(addr_xor)}
  local _MMU_STRIDE = {mba(mmu_stride)}
  local _MMU_MUL_A = {mba(mmu_mul_a)}
  local _MMU_INC_A = {mba(mmu_inc_a)}
  local _MMU_MUL_B = {mba(mmu_mul_b)}
  local _MMU_INC_B = {mba(mmu_inc_b)}
  local _MMU_BIAS = {mba(mmu_bias)}
  local _ENT_MUL1 = {mba(ent_mul1)}
  local _ENT_INC1 = {mba(ent_inc1)}
  local _ENT_MUL2 = {mba(ent_mul2)}
  local _ENT_INC2 = {mba(ent_inc2)}
  local _KS_MUL1 = {mba(ks_mul1)}
  local _KS_INC1 = {mba(ks_inc1)}
  local _KS_MUL2 = {mba(ks_mul2)}
  local _KS_INC2 = {mba(ks_inc2)}
  local _KS_BIAS = {mba(ks_bias)}
  local _SALT_BIAS = {mba(salt_bias)}
  local _OP_RADIX = {mba(op_radix)}
  local _SETLIST_CRADIX = {mba(setlist_cradix)}
  local _SETLIST_ARADIX = {mba(setlist_aradix)}

  local _TLB_CAP = {tlb_cap}
  local _ENTROPY_ON = {entropy_flag}
  local _ANTI_HOOK = {anti_hook_flag}
  local _POISON_KEY = {mba(poison_val)}
  local _ENTRY_PROTO = {image.entry_proto_id}

  local _TERM_JUMP = {mba(term_tags['jump'])}
  local _TERM_BRANCH = {mba(term_tags['branch'])}
  local _TERM_RETURN = {mba(term_tags['return'])}
  local _TERM_TAILCALL = {mba(term_tags['tailcall'])}

  local _SYS_ENV_GET = {mba(syscalls['SYS_ENV_GET'])}
  local _SYS_ENV_SET = {mba(syscalls['SYS_ENV_SET'])}
  local _SYS_CALL = {mba(syscalls['SYS_CALL'])}
  local _SYS_TAILCALL = {mba(syscalls['SYS_TAILCALL'])}
  local _SYS_MMU_READ = {mba(syscalls['SYS_MMU_READ'])}

{op_decls}

  -- Pure-Lua 4-bit nibble XOR lookup table (zero bit32/bit spy surface)
  local _X4 = {{}}
  for _xi = 0, 15 do
    for _xj = 0, 15 do
      local _xa, _xb, _xr, _xp = _xi, _xj, 0, 1
      while _xa > 0 or _xb > 0 do
        local _rx, _ry = _xa % 2, _xb % 2
        if _rx ~= _ry then _xr = _xr + _xp end
        _xa, _xb, _xp = (_xa - _rx) / 2, (_xb - _ry) / 2, _xp * 2
      end
      _X4[_xi * 16 + _xj + 1] = _xr
    end
  end

  local function _bxor8(a, b)
    local ah, al = _floor(a / 16), a % 16
    local bh, bl = _floor(b / 16), b % 16
    return _X4[ah * 16 + bh + 1] * 16 + _X4[al * 16 + bl + 1]
  end

  local function _pack(...)
    return {{ n = _select("#", ...), ... }}
  end

  local function _band32(a, b)
    a, b = _floor(a) % 4294967296, _floor(b) % 4294967296
    local r, p = 0, 1
    while a > 0 and b > 0 do
      local ra, rb = a % 2, b % 2
      if ra == 1 and rb == 1 then r = r + p end
      a, b, p = (a - ra) / 2, (b - rb) / 2, p * 2
    end
    return r
  end

  local function _bor32(a, b)
    a, b = _floor(a) % 4294967296, _floor(b) % 4294967296
    local r, p = 0, 1
    while a > 0 or b > 0 do
      local ra, rb = a % 2, b % 2
      if ra == 1 or rb == 1 then r = r + p end
      a, b, p = (a - ra) / 2, (b - rb) / 2, p * 2
    end
    return r
  end

  local function _bxor32(a, b)
    a, b = _floor(a) % 4294967296, _floor(b) % 4294967296
    local r, p = 0, 1
    while a > 0 or b > 0 do
      local ra, rb = a % 2, b % 2
      if ra ~= rb then r = r + p end
      a, b, p = (a - ra) / 2, (b - rb) / 2, p * 2
    end
    return r
  end

  local function _bnot32(a)
    return 4294967295 - (_floor(a) % 4294967296)
  end

  local function _shl32(a, s)
    if s < 0 then return _floor((_floor(a) % 4294967296) / (2 ^ (-s))) end
    if s >= 32 then return 0 end
    return _floor((_floor(a) % 4294967296 * _floor(2 ^ s)) % 4294967296)
  end

  local function _shr32(a, s)
    if s < 0 then return _shl32(a, -s) end
    if s >= 32 then return 0 end
    return _floor((_floor(a) % 4294967296) / (2 ^ s))
  end

  -- Promote to native 64-bit Lua 5.3/5.4 operators (with metamethods) when available
  local _idiv_fn = function(x, y) return _floor(x / y) end
  local _band_fn, _bor_fn, _bxor_fn, _shl_fn, _shr_fn, _bnot_fn = _band32, _bor32, _bxor32, _shl32, _shr32, _bnot32
  if _mtype and _load then
    local _ok_n, _native_ops = _pcall(function()
      return _load("return {{function(x,y) return x//y end, function(x,y) return x&y end, function(x,y) return x|y end, function(x,y) return x~y end, function(x,y) return x<<y end, function(x,y) return x>>y end, function(x) return ~x end}}")()
    end)
    if _ok_n and _native_ops then
      _idiv_fn = _native_ops[1]
      _band_fn = _native_ops[2]
      _bor_fn = _native_ops[3]
      _bxor_fn = _native_ops[4]
      _shl_fn = _native_ops[5]
      _shr_fn = _native_ops[6]
      _bnot_fn = _native_ops[7]
    end
  end

  local _mmu_pages = __PAWL_PAGES_LUA__
  local _tlb_frames = {{}}
  local _tlb_queue = {{}}
  local _poison_latch = 0

  local function _decode_page(phys_id, page_secret)
    local page = _mmu_pages[phys_id]
    if not page then
      _poison_latch = _POISON_KEY
      return {{ n = 0 }}
    end
    local salt, blob = page[1], page[2]
    local blen = #blob
    local s0 = (phys_id * 1103515 + salt * 131071 + _MMU_BIAS) % _MOD31
    local s1 = (page_secret + phys_id * 65537 + salt) % _MOD31
    local s2 = (_SBOX[(phys_id % 256) + 1] * 65536 + _SBOX[(page_secret % 256) + 1] * 256 + salt) % _MOD31
    local plain = {{}}
    for _i = 1, blen do
      s0 = (s0 * _MMU_MUL_A + s1 + _SBOX[(s2 % 256) + 1] * 65536 + _MMU_INC_A) % _MOD31
      s1 = (s1 * _MMU_MUL_B + s2 + _SBOX[(s0 % 256) + 1] * 256 + _MMU_INC_B) % _MOD31
      s2 = (s2 + _floor(s0 / 65536) + _SBOX[(s1 % 256) + 1]) % _MOD31
      local kb = _bxor8(_bxor8(_SBOX[_floor(s0 / 65536) % 256 + 1], _SBOX[(s1 % 256) + 1]), s2 % 256)
      plain[_i] = _bxor8(_byte(blob, _i), kb)
    end
    if blen < 4 then
      _poison_latch = _POISON_KEY
      return {{ n = 0 }}
    end
    local mac = page_secret % 65536
    for _i = 1, blen - 2 do
      mac = (mac * 131 + plain[_i] + 17) % 65536
    end
    local expected_mac = plain[blen - 1] + plain[blen] * 256
    if mac ~= expected_mac then
      _poison_latch = _POISON_KEY
      return {{ n = 0 }}
    end
    local count = plain[1] + plain[2] * 256
    local cur = 3
    local frame = {{ n = count }}
    for slot = 1, count do
      local tag = plain[cur]
      cur = cur + 1
      if tag == 0 then
        frame[slot] = nil
      elseif tag == 1 then
        frame[slot] = false
      elseif tag == 2 then
        frame[slot] = true
      elseif tag == 3 then
        local slen = plain[cur] + plain[cur + 1] * 256
        cur = cur + 2
        local str_num = _char(_unpack(plain, cur, cur + slen - 1))
        cur = cur + slen
        frame[slot] = _tonumber(str_num)
      elseif tag == 4 then
        frame[slot] = 1 / 0
      elseif tag == 5 then
        frame[slot] = -1 / 0
      elseif tag == 6 then
        frame[slot] = 0 / 0
      elseif tag == 7 then
        local slen = plain[cur] + plain[cur + 1] * 256 + plain[cur + 2] * 65536 + plain[cur + 3] * 16777216
        cur = cur + 4
        if slen == 0 then
          frame[slot] = ""
        else
          local chunks = {{}}
          local cidx = 1
          local end_pos = cur + slen - 1
          local pos = cur
          while pos <= end_pos do
            local stop = pos + 199
            if stop > end_pos then stop = end_pos end
            chunks[cidx] = _char(_unpack(plain, pos, stop))
            cidx = cidx + 1
            pos = stop + 1
          end
          cur = end_pos + 1
          frame[slot] = _concat(chunks)
        end
      end
    end
    return frame
  end

  local _tlb_last_id = -1
  local _tlb_last_frame = nil

  local function _mmu_read(vaddr, page_secret)
    local raw = vaddr - _ADDR_XOR
    local slot_idx = raw % _MMU_STRIDE
    local phys_id = (raw - slot_idx) / _MMU_STRIDE
    if phys_id == _tlb_last_id then
      return _tlb_last_frame[slot_idx]
    end
    local frame = _tlb_frames[phys_id]
    if not frame then
      if #_tlb_queue >= _TLB_CAP then
        local victim = _remove(_tlb_queue, 1)
        if victim == _tlb_last_id then
          _tlb_last_id = -1
          _tlb_last_frame = nil
        end
        local old = _tlb_frames[victim]
        if old then
          for _fi = 1, (old.n or 0) do old[_fi] = nil end
        end
        _tlb_frames[victim] = nil
      end
      frame = _decode_page(phys_id, page_secret)
      _tlb_frames[phys_id] = frame
      _tlb_queue[#_tlb_queue + 1] = phys_id
    end
    _tlb_last_id = phys_id
    _tlb_last_frame = frame
    return frame[slot_idx]
  end

  local _syscalls = {{
    [_SYS_ENV_GET] = function(key)
      if key == "_ENV" then return _ENV_REF end
      return _ENV_REF[key]
    end,
    [_SYS_ENV_SET] = function(key, val)
      if key == "_ENV" then
        _ENV_REF = val
      else
        _ENV_REF[key] = val
      end
    end,
    [_SYS_CALL] = function(fn, ...)
      return fn(...)
    end,
    [_SYS_TAILCALL] = function(fn, ...)
      return fn(...)
    end,
    [_SYS_MMU_READ] = _mmu_read,
  }}

  local _sys_env_get = _syscalls[_SYS_ENV_GET]
  local _sys_env_set = _syscalls[_SYS_ENV_SET]
  local _sys_call = _syscalls[_SYS_CALL]
  local _sys_tailcall = _syscalls[_SYS_TAILCALL]

  local _protos = __PAWL_PROTOS_LUA__
  local _closure_meta = _setmetatable({{}}, {{ __mode = "k" }})
  local _EMPTY_VA = {{ n = 0 }}

  local function _p1() return 11 end
  local function _p2() return 22 end

  local function _env_attest()
    if not (_ANTI_HOOK and _ENTROPY_ON) then return 0 end
    local _is_luau = (_sdump == nil) and (_bit32_ref ~= nil) and (_getfenv ~= nil) and (_tbl_lib ~= nil and (_tbl_lib.create ~= nil or _tbl_lib.freeze ~= nil))
    local _ah = 0
{attest_lines}
    return _ah
  end

  local _BOOT_H = _env_attest()

{decrypt_block_lua}

  local function _boot_pcb(proto, args, nargs)
    local regs = {{}}
    local np = proto[1]
    local cap = proto[3]
    for _i = 1, np do
      local v = args[_i]
      if cap[_i] then
        regs[_i] = {{ v }}
      else
        regs[_i] = v
      end
    end
    local varargs = _EMPTY_VA
    if proto[2] and nargs > np then
      local vn = nargs - np
      varargs = {{ n = vn }}
      for _i = 1, vn do
        varargs[_i] = args[np + _i]
      end
    end
    local e_init = (proto[6] + _BOOT_H + _poison_latch) % _MOD31
    local d_init = (proto[7] + _BOOT_H + _poison_latch) % _MOD31
    return regs, varargs, proto[5], e_init, d_init, 0
  end

  local _kexec

  local function _make_closure(proto_id, parent_regs, parent_uv)
    local proto = _protos[proto_id]
    local uv_spec = proto[4]
    local bound = {{}}
    for _i = 1, #uv_spec do
      local sp = uv_spec[_i]
      if sp[1] then
        bound[_i] = parent_regs[sp[2]]
      else
        bound[_i] = parent_uv[sp[2]]
      end
    end
    local function fn(...)
      local nargs = _select("#", ...)
      local args = {{ ... }}
      return _kexec(proto_id, bound, args, nargs)
    end
    _closure_meta[fn] = {{ proto_id, bound }}
    return fn
  end

  _kexec = function(proto_id, upvals, args, nargs)
    local proto = _protos[proto_id]
    local regs, varargs, task_pid, E, D, top = _boot_pcb(proto, args, nargs)
    local plain_buf = {{}}
    local tick = 0

    while true do
      tick = tick + 1
      E = (E + (((_ANTI_HOOK and (tick % 128 == 0) and _debug and _debug.gethook and _debug.gethook() ~= nil) and _POISON_KEY) or 0)) % _MOD31

      local blk = proto[8][task_pid]
      local plain, nwords = _decrypt_block(blk, E, D, plain_buf)
      local body_end = nwords - 8

      local ip = 1
      while ip <= body_end do
        local w0, w1, w2 = plain[ip], plain[ip + 1], plain[ip + 2]
        ip = ip + 3

        local raw_op = w0 % _OP_RADIX
        local op = _ENTROPY_ON and ((raw_op - ((E + _SBOX[((E + D) % 256) + 1]) % _OP_RADIX)) % _OP_RADIX) or raw_op
        if _ENTROPY_ON then
          local _en = (E + w0 + _SBOX[(D % 256) + 1] * 65536) % _MOD31
          E = (_en * _ENT_MUL1 + _ENT_INC1) % _MOD31
          local _dn = (D + w1 + w2 + _SBOX[(E % 256) + 1] * 256) % _MOD31
          D = (_dn * _ENT_MUL2 + _ENT_INC2) % _MOD31
        end

        local a = _floor(w0 / _OP_RADIX) - 1
        local b = w1 - 1
        local c = w2 - 1

{dispatcher_lua}
      end

      -- 8-word nonce-filled IPC Terminator Dispatch
      local t0 = body_end + 1
      local ttype = plain[t0]
      if ttype == _TERM_JUMP then
        task_pid = plain[t0 + 1]
        if _ENTROPY_ON then
          E = (E + plain[t0 + 2]) % _MOD31
          D = (D + plain[t0 + 3]) % _MOD31
        end
      elseif ttype == _TERM_BRANCH then
        local cond = regs[plain[t0 + 1]]
        if cond ~= nil and cond ~= false then
          task_pid = plain[t0 + 2]
          if _ENTROPY_ON then
            E = (E + plain[t0 + 4]) % _MOD31
            D = (D + plain[t0 + 6]) % _MOD31
          end
        else
          task_pid = plain[t0 + 3]
          if _ENTROPY_ON then
            E = (E + plain[t0 + 5]) % _MOD31
            D = (D + plain[t0 + 7]) % _MOD31
          end
        end
      elseif ttype == _TERM_RETURN then
        local src = plain[t0 + 1]
        local cnt = plain[t0 + 2] - 1
        if cnt == 0 then return end
        if cnt == -1 then
          if top < src then return end
          return _unpack(regs, src, top)
        end
        return _unpack(regs, src, src + cnt - 1)
      elseif ttype == _TERM_TAILCALL then
        local fn_reg = plain[t0 + 1]
        local arg_cnt = plain[t0 + 2] - 1
        local fn = regs[fn_reg]
        local last_a = (arg_cnt == -1) and top or (fn_reg + arg_cnt)
        local tmeta = _closure_meta[fn]
        if tmeta then
          local na = last_a - fn_reg
          if na < 0 then na = 0 end
          local new_args = {{}}
          for _i = 1, na do new_args[_i] = regs[fn_reg + _i] end
          proto = _protos[tmeta[1]]
          upvals = tmeta[2]
          regs, varargs, task_pid, E, D, top = _boot_pcb(proto, new_args, na)
        else
          return _sys_tailcall(fn, _unpack(regs, fn_reg + 1, last_a))
        end
      else
        return
      end
    end
  end

{banner_code}  local _init_n = _select("#", ...)
  local _init_args = {{ ... }}
  return _kexec(_ENTRY_PROTO, {{}}, _init_args, _init_n)
end)(...)
"""

    if scramble_active:
        lines = _transform_runtime(
            lines,
            rng,
            scramble=True,
            minify=config.minify_runtime,
            sym_set=sym_set,
        )
    lines = lines.replace("__PAWL_PAGES_LUA__", pages_lua, 1)
    lines = lines.replace("__PAWL_PROTOS_LUA__", protos_lua, 1)
    return lines


_RUNTIME_INTERNALS = [
    "_unpack",
    "_select",
    "_floor",
    "_char",
    "_byte",
    "_sdump",
    "_concat",
    "_tonumber",
    "_type",
    "_mtype",
    "_error",
    "_pcall",
    "_pairs",
    "_rawget",
    "_setmetatable",
    "_remove",
    "_load",
    "_debug",
    "_getfenv",
    "_bit32_ref",
    "_tbl_lib",
    "_VER",
    "_ENV_REF",
    "_MOD31",
    "_LAT_0",
    "_LAT_1",
    "_LAT_2",
    "_LAT_3",
    "_ADDR_XOR",
    "_MMU_STRIDE",
    "_MMU_MUL_A",
    "_MMU_INC_A",
    "_MMU_MUL_B",
    "_MMU_INC_B",
    "_MMU_BIAS",
    "_ENT_MUL1",
    "_ENT_INC1",
    "_ENT_MUL2",
    "_ENT_INC2",
    "_KS_MUL1",
    "_KS_INC1",
    "_KS_MUL2",
    "_KS_INC2",
    "_KS_BIAS",
    "_SALT_BIAS",
    "_OP_RADIX",
    "_SETLIST_CRADIX",
    "_SETLIST_ARADIX",
    "_TLB_CAP",
    "_ENTROPY_ON",
    "_ANTI_HOOK",
    "_POISON_KEY",
    "_ENTRY_PROTO",
    "_TERM_JUMP",
    "_TERM_BRANCH",
    "_TERM_RETURN",
    "_TERM_TAILCALL",
    "_SYS_ENV_GET",
    "_SYS_ENV_SET",
    "_SYS_CALL",
    "_SYS_TAILCALL",
    "_SYS_MMU_READ",
    "_X4",
    "_sbox_raw",
    "_SBOX",
    "_bxor8",
    "_pack",
    "_band32",
    "_bor32",
    "_bxor32",
    "_bnot32",
    "_shl32",
    "_shr32",
    "_idiv_fn",
    "_band_fn",
    "_bor_fn",
    "_bxor_fn",
    "_shl_fn",
    "_shr_fn",
    "_bnot_fn",
    "_ok_n",
    "_native_ops",
    "_mmu_pages",
    "_tlb_frames",
    "_tlb_queue",
    "_tlb_last_id",
    "_tlb_last_frame",
    "_poison_latch",
    "_decode_page",
    "_mmu_read",
    "_syscalls",
    "_sys_env_get",
    "_sys_env_set",
    "_sys_call",
    "_sys_tailcall",
    "_protos",
    "_closure_meta",
    "_EMPTY_VA",
    "_p1",
    "_p2",
    "_env_attest",
    "_is_luau",
    "_ah",
    "_BOOT_H",
    "_b85_abc",
    "_b85",
    "_decrypt_block",
    "_boot_pcb",
    "_kexec",
    "_make_closure",
    "_init_n",
    "_init_args",
    # Inner runtime locals & parameters (careful not to include stdlib names or `.n`)
    "regs",
    "varargs",
    "task_pid",
    "plain",
    "plain_buf",
    "frame",
    "tmeta",
    "bound",
    "body_end",
    "enc_tbl",
    "nwords",
    "raw_op",
    "new_args",
    "upvals",
    "args",
    "nargs",
    "proto",
    "proto_id",
    "phys_id",
    "page_secret",
    "vaddr",
    "e_st",
    "d_st",
    "out_buf",
    "e_init",
    "d_init",
    "tick",
    "ip",
    "w0",
    "w1",
    "w2",
    "op",
    "top",
    "cond",
    "ttype",
    "t0",
    "src",
    "cnt",
    "fn_reg",
    "arg_cnt",
    "last_a",
    "salt",
    "blob",
    "blen",
    "mac",
    "expected_mac",
    "victim",
    "old",
    "_xi",
    "_xj",
    "_xa",
    "_xb",
    "_xr",
    "_xp",
    "_rx",
    "_ry",
    "_si",
    "_bi",
    "_fi",
    "_li",
    "_en",
    "_dn",
    "_cv",
    "_av",
    "_bv",
    "_tbl",
    "_lr",
    "_ri",
    "_vn",
    "_fn",
    "_la",
    "_res",
    "_rs",
    "_rl",
    "_rst",
    "_s",
    "_l",
    "_st",
    "_sv",
    "_k",
    "_i",
] + [f"OP_{op.name}" for op in Op] + [f"OP_FAKE_{i}" for i in range(8)]


def _transform_runtime(
    code: str,
    rng: random.Random,
    *,
    scramble: bool,
    minify: bool,
    sym_set: Optional[Dict[str, str]] = None,
) -> str:
    """Strip comments and optionally scramble internal symbols or collapse whitespace."""
    out_lines: List[str] = []
    in_long_comment = False
    for raw_line in code.splitlines():
        s = raw_line.strip()
        if s.startswith("--[=["):
            in_long_comment = True
            continue
        if in_long_comment:
            if s.endswith("]=]"):
                in_long_comment = False
            continue
        if s.startswith("--"):
            continue
        if raw_line.strip():
            out_lines.append(s if minify else raw_line)

    result = "\n".join(out_lines) + "\n"

    if scramble:
        if sym_set is None:
            obf = _IdentifierObfuscator(rng=rng)
            sym_set = {sym: obf.name(sym) for sym in _RUNTIME_INTERNALS}
        # Non-backtracking string-preserving pattern covering both "..." and '...'
        token_re = re.compile(
            r'"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\'|\b(?:'
            + "|".join(re.escape(k) for k in sym_set)
            + r")\b"
        )

        def _sub(m: re.Match[str]) -> str:
            text = m.group(0)
            if text[0] in ('"', "'"):
                return text
            return sym_set.get(text, text)

        result = token_re.sub(_sub, result)

    if minify:
        return " ".join(result.splitlines()) + "\n"
    return result
