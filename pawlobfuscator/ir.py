"""Intermediate Representation (IR) for the PawlObfuscator microkernel compiler."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Dict, List


class Op(IntEnum):
    """Logical Micro-IR opcodes (permuted & rotated per build)."""

    NOP = 0           # Entropy-advancing inert instruction
    LOADK = 1         # a=dst, b=const_idx -> (vaddr, c=page_secret)
    LOADNIL = 2       # a=dst, b=count
    LOADBOOL = 3      # a=dst, b=0|1
    MOVE = 4          # a=dst, b=src
    NEWCELL = 5       # a=dst, b=src  (regs[a] = {regs[b]})
    GETCELL = 6       # a=dst, b=cell_reg
    SETCELL = 7       # a=cell_reg, b=val_reg
    GETUPVAL = 8      # a=dst, b=upval_idx (1-based in emitted Lua)
    SETUPVAL = 9      # a=upval_idx, b=src
    GETENV = 10       # a=dst, b=const_idx -> (vaddr, c=page_secret)
    SETENV = 11       # a=src, b=const_idx -> (vaddr, c=page_secret)
    NEWTABLE = 12     # a=dst
    GETTABLE = 13     # a=dst, b=tbl_reg, c=key_reg
    SETTABLE = 14     # a=tbl_reg, b=key_reg, c=val_reg
    SETLIST = 15      # a=tbl_reg, b=start_reg, c=count (-1=top), aux=array_offset

    # Binary arithmetic / comparison / bitwise / string ops (a=dst, b=lhs, c=rhs)
    ADD = 16
    SUB = 17
    MUL = 18
    DIV = 19
    IDIV = 20
    MOD = 21
    POW = 22
    CONCAT = 23
    EQ = 24
    NE = 25
    LT = 26
    LE = 27
    BAND = 28
    BOR = 29
    BXOR = 30
    SHL = 31
    SHR = 32

    # Unary ops (a=dst, b=src)
    UNM = 33
    NOT = 34
    LEN = 35
    BNOT = 36

    # Functions, varargs, numeric-for prep, dynamic env & live-register witness
    CLOSURE = 37      # a=dst, b=proto_idx
    VARARG = 38       # a=dst, b=n_results (-1=open)
    CALL = 39         # a=fn_reg, b=arg_count (-1=open), c=n_results (-1=open)
    FORPREP = 40      # a=base_reg, b=err_const_idx -> (vaddr, c=page_secret)
    GETENV_REG = 41   # a=dst, b=key_reg
    SETENV_REG = 42   # a=key_reg, b=src_reg
    SAFE_INT = 43     # a=dst, b=src_reg (deterministic 16-bit integer witness)


@dataclass
class Instruction:
    op: Op
    a: int = 0
    b: int = 0
    c: int = 0
    aux: int = 0


# ---------------------------------------------------------------------------
# Basic Block Terminators (executed as IPC / Scheduler Transitions)
# ---------------------------------------------------------------------------


@dataclass
class Terminator:
    pass


@dataclass
class TermJump(Terminator):
    target: int
    entropy_delta: int = 0
    coupled_delta: int = 0


@dataclass
class TermBranch(Terminator):
    cond_reg: int
    true_target: int
    false_target: int
    true_delta: int = 0
    false_delta: int = 0
    true_d_delta: int = 0
    false_d_delta: int = 0


@dataclass
class TermReturn(Terminator):
    src_reg: int
    count: int  # -1 => up to pcb.top


@dataclass
class TermTailCall(Terminator):
    fn_reg: int
    arg_count: int  # -1 => up to pcb.top


@dataclass
class BasicBlock:
    """A Kernel Task Frame inside a FunctionProto's CFG."""

    block_id: int
    task_pid: int = 0
    instructions: List[Instruction] = field(default_factory=list)
    terminator: Terminator = field(default_factory=lambda: TermReturn(0, 0))
    entry_entropy: int = 0
    exit_entropy: int = 0
    entry_d: int = 0
    exit_d: int = 0
    encrypted_words: List[int] = field(default_factory=list)
    block_salt: int = 0
    is_decoy: bool = False


@dataclass
class ConstantValue:
    """Typed constant stored in MMU virtual memory pages."""

    kind: str  # "nil" | "bool" | "int" | "float" | "str"
    value: Any


@dataclass
class UpvalSpec:
    """Describes how a closure captures one upvalue cell."""

    is_local: bool
    index: int  # 1-based register or parent upval index in Lua runtime


@dataclass
class FunctionProto:
    """Compiled function unit scheduled as a Kernel Process (PCB)."""

    proto_id: int
    name: str
    num_params: int
    has_vararg: bool
    param_is_captured: List[bool] = field(default_factory=list)
    upvals: List[UpvalSpec] = field(default_factory=list)
    blocks: Dict[int, BasicBlock] = field(default_factory=dict)
    entry_block: int = 0
    entry_entropy: int = 0
    entry_d: int = 0
    max_regs: int = 0


@dataclass
class KernelImage:
    """Complete compiled kernel image ready for pass transforms & emission."""

    protos: List[FunctionProto] = field(default_factory=list)
    constants: List[ConstantValue] = field(default_factory=list)
    entry_proto_id: int = 0

    # Populated by compiler passes:
    mmu_pages: List[dict] = field(default_factory=list)
    const_to_vaddr: List[int] = field(default_factory=list)
    const_to_page_secret: List[int] = field(default_factory=list)
    opcode_map: Dict[int, int] = field(default_factory=dict)
    syscall_table: Dict[str, int] = field(default_factory=dict)
    decoy_tasks: List[dict] = field(default_factory=list)
    sbox: List[int] = field(default_factory=list)
    build_seed: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)
