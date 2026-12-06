"""Virtual Memory Management Unit (MMU) Paging with Code-Bound Key Shares & Sponge Encryption."""

from __future__ import annotations

import math
import random
import struct
from typing import Dict, List

from ..config import ObfuscationConfig
from ..ir import ConstantValue, KernelImage

MOD31 = 2147483648


def _encode_constant_bytes(c: ConstantValue) -> bytes:
    """Serialize a typed Lua constant into a 100% portable tagged byte stream."""
    if c.kind == "nil":
        return b"\x00"
    if c.kind == "bool":
        return b"\x02" if c.value else b"\x01"
    if c.kind == "int":
        raw = str(int(c.value)).encode("ascii")
        return b"\x03" + struct.pack("<H", len(raw)) + raw
    if c.kind == "float":
        fval = float(c.value)
        if math.isnan(fval):
            return b"\x06"
        if math.isinf(fval):
            return b"\x04" if fval > 0 else b"\x05"
        raw = repr(fval).encode("ascii")
        return b"\x03" + struct.pack("<H", len(raw)) + raw
    if c.kind == "str":
        raw = bytes(c.value)
        return b"\x07" + struct.pack("<I", len(raw)) + raw
    raise ValueError(f"Unsupported constant kind: {c.kind}")


def _sponge_keystream_bytes(
    phys_id: int,
    salt: int,
    page_secret: int,
    length: int,
    *,
    sbox: List[int],
    mul_a: int,
    inc_a: int,
    mul_b: int,
    inc_b: int,
    bias: int,
) -> bytearray:
    """3-lane nonlinear S-Box Sponge byte stream coupled to `page_secret`."""
    sb = sbox
    s0 = (phys_id * 1103515 + salt * 131071 + bias) & 0x7FFFFFFF
    s1 = (page_secret + phys_id * 65537 + salt) & 0x7FFFFFFF
    s2 = ((sb[phys_id & 255] << 16) + (sb[page_secret & 255] << 8) + salt) & 0x7FFFFFFF

    out = bytearray(length)
    for i in range(length):
        s0 = (s0 * mul_a + s1 + (sb[s2 & 255] << 16) + inc_a) & 0x7FFFFFFF
        s1 = (s1 * mul_b + s2 + (sb[s0 & 255] << 8) + inc_b) & 0x7FFFFFFF
        s2 = (s2 + (s0 >> 16) + sb[s1 & 255]) & 0x7FFFFFFF
        out[i] = (sb[(s0 >> 16) & 0xFF] ^ sb[s1 & 0xFF] ^ s2) & 0xFF
    return out


def build_mmu_pages(
    image: KernelImage,
    config: ObfuscationConfig,
    rng: random.Random,
) -> None:
    """Partition constants into sparse, code-key-bound encrypted Virtual Memory Pages."""
    mmu_mul_a = (rng.randrange(125000, 500000) * 4) + 1
    mmu_inc_a = rng.randrange(50_000_000, 900_000_000) | 1
    mmu_mul_b = (rng.randrange(125000, 500000) * 4) + 1
    mmu_inc_b = rng.randrange(50_000_000, 900_000_000) | 1
    mmu_bias = rng.randrange(10_000_000, 999_999_999)

    image.metadata.update(
        {
            "mmu_mul_a": mmu_mul_a,
            "mmu_inc_a": mmu_inc_a,
            "mmu_mul_b": mmu_mul_b,
            "mmu_inc_b": mmu_inc_b,
            "mmu_bias": mmu_bias,
        }
    )

    n_consts = len(image.constants)
    if n_consts == 0:
        image.mmu_pages = []
        image.const_to_vaddr = []
        image.const_to_page_secret = []
        image.metadata["mmu_page_size"] = config.mmu_page_size
        image.metadata["mmu_stride"] = 1024
        image.metadata["mmu_addr_xor"] = rng.randrange(1000, 500000)
        return

    page_size = max(1, config.mmu_page_size if config.enable_mmu_paging else min(n_consts, 1023))
    stride = 1024
    while stride <= page_size + 2:
        stride *= 2

    addr_xor = rng.randrange(10000, 500000) if config.enable_mmu_paging else 0

    logical_pages: List[List[int]] = [
        list(range(i, min(i + page_size, n_consts))) for i in range(0, n_consts, page_size)
    ]

    # Sparse randomized physical frame IDs (never sequential 1..N!)
    if config.enable_mmu_paging:
        phys_ids = rng.sample(range(100, 100 + max(5000, len(logical_pages) * 16)), len(logical_pages))
    else:
        phys_ids = list(range(1, len(logical_pages) + 1))

    const_to_vaddr = [0] * n_consts
    const_to_page_secret = [0] * n_consts
    pages_data: List[Dict[str, object]] = []
    sbox = image.sbox

    for logical_idx, const_indices in enumerate(logical_pages):
        phys_id = phys_ids[logical_idx]
        salt = rng.randrange(1, MOD31)
        # Code-bound key share: NOT stored in _mmu_pages; embedded inside encrypted block instructions!
        page_secret = rng.randrange(1, MOD31)

        slot_order = list(range(len(const_indices)))
        if config.enable_mmu_paging:
            rng.shuffle(slot_order)

        records: List[bytes] = []
        for slot_pos, orig_offset in enumerate(slot_order):
            c_idx = const_indices[orig_offset]
            records.append(_encode_constant_bytes(image.constants[c_idx]))
            raw_vaddr = phys_id * stride + (slot_pos + 1)
            const_to_vaddr[c_idx] = raw_vaddr + addr_xor
            const_to_page_secret[c_idx] = page_secret

        plain_body = struct.pack("<H", len(records)) + b"".join(records)
        # Keyed 16-bit MAC bound to page_secret
        mac = page_secret & 0xFFFF
        for byte_val in plain_body:
            mac = (mac * 131 + byte_val + 17) & 0xFFFF
        plain_blob = plain_body + struct.pack("<H", mac)

        ks = _sponge_keystream_bytes(
            phys_id,
            salt,
            page_secret,
            len(plain_blob),
            sbox=sbox,
            mul_a=mmu_mul_a,
            inc_a=mmu_inc_a,
            mul_b=mmu_mul_b,
            inc_b=mmu_inc_b,
            bias=mmu_bias,
        )
        n_blob = len(plain_blob)
        enc_int = int.from_bytes(plain_blob, "little") ^ int.from_bytes(ks, "little")
        enc_blob = enc_int.to_bytes(n_blob, "little")

        pages_data.append(
            {
                "phys_id": phys_id,
                "salt": salt,
                "enc_bytes": enc_blob,
            }
        )

    if config.enable_mmu_paging:
        rng.shuffle(pages_data)

    image.mmu_pages = pages_data
    image.const_to_vaddr = const_to_vaddr
    image.const_to_page_secret = const_to_page_secret
    image.metadata["mmu_page_size"] = page_size
    image.metadata["mmu_stride"] = stride
    image.metadata["mmu_addr_xor"] = addr_xor
