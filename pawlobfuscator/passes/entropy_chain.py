"""Causal Entropy Chaining, Coupled (E, D) Feistel State, Dynamic Opcode Rotation & Sponge Cipher."""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

from ..config import ObfuscationConfig
from ..ir import (
    KernelImage,
    Op,
    TermBranch,
    TermJump,
    TermReturn,
    TermTailCall,
)

MOD31 = 2147483648  # 2^31

BASE85_ALPHABET = "".join(chr(c) for c in range(35, 92)) + "".join(chr(c) for c in range(93, 121))
assert len(BASE85_ALPHABET) == 85

_B85_LSB_PAIR = tuple(
    BASE85_ALPHABET[i % 85] + BASE85_ALPHABET[i // 85]
    for i in range(7225)
)


def encode_base85_words(words: List[int]) -> str:
    """Encode a list of 31-bit integers into compact 5-char Base85 chunks."""
    pairs = _B85_LSB_PAIR
    alpha = BASE85_ALPHABET
    out: List[str] = []
    out_append = out.append
    for w in words:
        v = w & 0x7FFFFFFF
        q1, r01 = divmod(v, 7225)
        q2, r23 = divmod(q1, 7225)
        out_append(pairs[r01] + pairs[r23] + alpha[q2])
    return "".join(out)


def pack_instruction(
    op_rotated: int,
    logical_op: Op,
    a: int,
    b: int,
    c: int,
    aux: int,
    *,
    op_radix: int,
    setlist_cradix: int,
) -> Tuple[int, int, int]:
    """Encode an instruction into three 31-bit-safe integers (w0, w1, w2)."""
    if logical_op == Op.SETLIST:
        w0 = op_rotated + ((c + 1) * op_radix) + ((a + 1) * (op_radix * setlist_cradix))
        w1 = b + 1
        w2 = aux
        return w0, w1, w2

    w0 = op_rotated + ((a + 1) * op_radix)
    w1 = b + 1
    w2 = c + 1
    return w0, w1, w2


def step_coupled_entropy(
    e_state: int,
    d_state: int,
    w0: int,
    w1: int,
    w2: int,
    *,
    sbox: List[int],
    mul1: int,
    inc1: int,
    mul2: int,
    inc2: int,
) -> Tuple[int, int]:
    """Coupled 2-word Feistel transition matching the Lua microkernel."""
    e_next = (e_state + w0 + (sbox[d_state & 255] << 16)) & 0x7FFFFFFF
    e_next = (e_next * mul1 + inc1) & 0x7FFFFFFF
    d_next = (d_state + w1 + w2 + (sbox[e_next & 255] << 8)) & 0x7FFFFFFF
    d_next = (d_next * mul2 + inc2) & 0x7FFFFFFF
    return e_next, d_next


def encrypt_block_sponge(
    plain_words: List[int],
    entry_e: int,
    entry_d: int,
    block_salt: int,
    *,
    sbox: List[int],
    mul1: int,
    inc1: int,
    mul2: int,
    inc2: int,
    bias: int,
) -> List[int]:
    """3-lane nonlinear S-Box Sponge with plaintext autokey chaining."""
    s0 = (entry_e + block_salt * 131071) & 0x7FFFFFFF
    s1 = (entry_d + block_salt * 65537 + bias) & 0x7FFFFFFF
    s2 = (entry_e + entry_d + (sbox[block_salt & 255] << 16)) & 0x7FFFFFFF

    out: List[int] = []
    out_append = out.append
    for pw in plain_words:
        s0 = (s0 * mul1 + s1 + (sbox[s2 & 255] << 16) + inc1) & 0x7FFFFFFF
        s1 = (s1 * mul2 + s2 + (sbox[s0 & 255] << 8) + inc2) & 0x7FFFFFFF
        s2 = (s2 + (s0 >> 16) + sbox[s1 & 255]) & 0x7FFFFFFF
        ks = (s0 + (sbox[s1 & 255] << 16) + (sbox[s2 & 255] << 8)) & 0x7FFFFFFF
        out_append((pw + ks) & 0x7FFFFFFF)
        s2 = (s2 + pw) & 0x7FFFFFFF
    return out


def apply_entropy_chaining(
    image: KernelImage,
    config: ObfuscationConfig,
    rng: random.Random,
) -> None:
    """Assign shuffled PIDs, compute coupled (E, D) convergence, rotate opcodes, and sponge-encrypt."""
    ent_mul1 = (rng.randrange(125000, 500000) * 4) + 1
    ent_inc1 = rng.randrange(50_000_000, 900_000_000) | 1
    ent_mul2 = (rng.randrange(125000, 500000) * 4) + 1
    ent_inc2 = rng.randrange(10_000_000, 900_000_000) | 1

    ks_mul1 = (rng.randrange(125000, 500000) * 4) + 1
    ks_inc1 = rng.randrange(50_000_000, 900_000_000) | 1
    ks_mul2 = (rng.randrange(125000, 500000) * 4) + 1
    ks_inc2 = rng.randrange(50_000_000, 900_000_000) | 1
    ks_bias = rng.randrange(10_000_000, 900_000_000)

    op_radix = int(image.metadata.get("op_radix", 128))
    setlist_cradix = int(image.metadata.get("setlist_cradix", 64))

    term_pool = rng.sample(range(100, 999), 4)
    term_tags = {
        "jump": term_pool[0],
        "branch": term_pool[1],
        "return": term_pool[2],
        "tailcall": term_pool[3],
    }

    image.metadata.update(
        {
            "ent_mul1": ent_mul1,
            "ent_inc1": ent_inc1,
            "ent_mul2": ent_mul2,
            "ent_inc2": ent_inc2,
            "ks_mul1": ks_mul1,
            "ks_inc1": ks_inc1,
            "ks_mul2": ks_mul2,
            "ks_inc2": ks_inc2,
            "ks_bias": ks_bias,
            "term_tags": term_tags,
        }
    )

    opcode_map = image.opcode_map
    const_vaddrs = image.const_to_vaddr
    const_secrets = image.const_to_page_secret
    sbox = image.sbox

    randbits = rng.getrandbits
    use_entropy = config.enable_entropy_chaining
    for proto in image.protos:
        block_ids = list(proto.blocks.keys())
        if config.enable_task_shuffling:
            pid_pool = rng.sample(range(100, 100 + max(1000, len(block_ids) * 10)), len(block_ids))
        else:
            pid_pool = [bid + 1 for bid in block_ids]

        bid_to_pid: Dict[int, int] = {bid: pid_pool[i] for i, bid in enumerate(block_ids)}

        for bid in block_ids:
            blk = proto.blocks[bid]
            blk.task_pid = bid_to_pid[bid]
            if use_entropy:
                blk.block_salt = randbits(31) or 1
                blk.entry_entropy = randbits(31) or 1
                blk.entry_d = randbits(31) or 1
            else:
                blk.block_salt = 0
                blk.entry_entropy = 0
                blk.entry_d = 0

        entry_blk = proto.blocks[proto.entry_block]
        proto.entry_entropy = entry_blk.entry_entropy
        proto.entry_d = entry_blk.entry_d

        # Pass 1: pack instructions with per-step opcode rotation & simulate coupled (E, D)
        block_packed: Dict[int, List[int]] = {}
        for bid in block_ids:
            blk = proto.blocks[bid]
            cur_e = blk.entry_entropy
            cur_d = blk.entry_d
            plain_words: List[int] = []

            for inst in blk.instructions:
                op_phys = opcode_map[int(inst.op)]
                if use_entropy:
                    op_shift = (cur_e + sbox[(cur_e + cur_d) & 255]) % op_radix
                    op_rot = (op_phys + op_shift) % op_radix
                else:
                    op_rot = op_phys

                a, b, c, aux = inst.a, inst.b, inst.c, inst.aux
                if inst.op in (Op.LOADK, Op.GETENV, Op.SETENV, Op.FORPREP):
                    c = const_secrets[b]
                    b = const_vaddrs[b]

                w0, w1, w2 = pack_instruction(
                    op_rot,
                    inst.op,
                    a,
                    b,
                    c,
                    aux,
                    op_radix=op_radix,
                    setlist_cradix=setlist_cradix,
                )
                plain_words.extend((w0, w1, w2))
                if config.enable_entropy_chaining:
                    cur_e, cur_d = step_coupled_entropy(
                        cur_e,
                        cur_d,
                        w0,
                        w1,
                        w2,
                        sbox=sbox,
                        mul1=ent_mul1,
                        inc1=ent_inc1,
                        mul2=ent_mul2,
                        inc2=ent_inc2,
                    )

            blk.exit_entropy = cur_e
            blk.exit_d = cur_d
            block_packed[bid] = plain_words

        # Pass 2: encode 8-word nonce-filled IPC terminators & encrypt with 3-lane Sponge
        for bid in block_ids:
            blk = proto.blocks[bid]
            term = blk.terminator

            if isinstance(term, TermJump):
                tgt = proto.blocks[term.target]
                d_e = (tgt.entry_entropy - blk.exit_entropy) & 0x7FFFFFFF if use_entropy else 0
                d_d = (tgt.entry_d - blk.exit_d) & 0x7FFFFFFF if use_entropy else 0
                term.entropy_delta = d_e
                term.coupled_delta = d_d
                term_words = [
                    term_tags["jump"],
                    tgt.task_pid,
                    d_e,
                    d_d,
                    randbits(31) or 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                ]
            elif isinstance(term, TermBranch):
                t_blk = proto.blocks[term.true_target]
                f_blk = proto.blocks[term.false_target]
                t_de = (t_blk.entry_entropy - blk.exit_entropy) & 0x7FFFFFFF if use_entropy else 0
                f_de = (f_blk.entry_entropy - blk.exit_entropy) & 0x7FFFFFFF if use_entropy else 0
                t_dd = (t_blk.entry_d - blk.exit_d) & 0x7FFFFFFF if use_entropy else 0
                f_dd = (f_blk.entry_d - blk.exit_d) & 0x7FFFFFFF if use_entropy else 0
                term.true_delta = t_de
                term.false_delta = f_de
                term.true_d_delta = t_dd
                term.false_d_delta = f_dd
                term_words = [
                    term_tags["branch"],
                    term.cond_reg,
                    t_blk.task_pid,
                    f_blk.task_pid,
                    t_de,
                    f_de,
                    t_dd,
                    f_dd,
                ]
            elif isinstance(term, TermReturn):
                term_words = [
                    term_tags["return"],
                    term.src_reg,
                    term.count + 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                ]
            elif isinstance(term, TermTailCall):
                term_words = [
                    term_tags["tailcall"],
                    term.fn_reg,
                    term.arg_count + 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                    randbits(31) or 1,
                ]
            else:
                raise TypeError(f"Unknown terminator: {type(term)}")

            all_plain = block_packed[bid] + term_words
            if config.enable_entropy_chaining:
                blk.encrypted_words = encrypt_block_sponge(
                    all_plain,
                    blk.entry_entropy,
                    blk.entry_d,
                    blk.block_salt,
                    sbox=sbox,
                    mul1=ks_mul1,
                    inc1=ks_inc1,
                    mul2=ks_mul2,
                    inc2=ks_inc2,
                    bias=ks_bias,
                )
            else:
                blk.encrypted_words = all_plain
