"""Abstract Syntax Tree (AST) node definitions for Lua (5.1 - 5.4 / Luau subset)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class ASTNode:
    line: int = 0
    col: int = 0


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------


@dataclass
class Expr(ASTNode):
    pass


@dataclass
class NilLiteral(Expr):
    pass


@dataclass
class BoolLiteral(Expr):
    value: bool = False


@dataclass
class NumberLiteral(Expr):
    value: int | float = 0
    is_int: bool = True


@dataclass
class StringLiteral(Expr):
    value: bytes = b""


@dataclass
class VarArgExpr(Expr):
    pass


@dataclass
class NameExpr(Expr):
    name: str = ""


@dataclass
class ParenExpr(Expr):
    """Explicit parenthesized expression (forces single-return truncation in Lua)."""
    expr: Expr = field(default_factory=NilLiteral)


@dataclass
class UnaryOp(Expr):
    op: str = ""
    operand: Expr = field(default_factory=NilLiteral)


@dataclass
class BinaryOp(Expr):
    op: str = ""
    left: Expr = field(default_factory=NilLiteral)
    right: Expr = field(default_factory=NilLiteral)


@dataclass
class IndexExpr(Expr):
    table: Expr = field(default_factory=NilLiteral)
    key: Expr = field(default_factory=NilLiteral)


@dataclass
class CallExpr(Expr):
    func: Expr = field(default_factory=NilLiteral)
    args: List[Expr] = field(default_factory=list)


@dataclass
class MethodCallExpr(Expr):
    obj: Expr = field(default_factory=NilLiteral)
    method: str = ""
    args: List[Expr] = field(default_factory=list)


@dataclass
class TableField(ASTNode):
    key: Optional[Expr] = None  # None => positional array entry
    value: Expr = field(default_factory=NilLiteral)


@dataclass
class TableConstructor(Expr):
    fields: List[TableField] = field(default_factory=list)


@dataclass
class FunctionExpr(Expr):
    params: List[str] = field(default_factory=list)
    has_vararg: bool = False
    body: "Block" = field(default_factory=lambda: Block())


# ---------------------------------------------------------------------------
# Statements & Blocks
# ---------------------------------------------------------------------------


@dataclass
class Stmt(ASTNode):
    pass


@dataclass
class Block(ASTNode):
    stmts: List[Stmt] = field(default_factory=list)


@dataclass
class DoStmt(Stmt):
    body: Block = field(default_factory=Block)


@dataclass
class AssignStmt(Stmt):
    targets: List[Expr] = field(default_factory=list)
    values: List[Expr] = field(default_factory=list)


@dataclass
class LocalAssignStmt(Stmt):
    names: List[str] = field(default_factory=list)
    values: List[Expr] = field(default_factory=list)
    attribs: List[Optional[str]] = field(default_factory=list)  # None | "const" | "close"


@dataclass
class LocalFuncStmt(Stmt):
    name: str = ""
    func: FunctionExpr = field(default_factory=FunctionExpr)


@dataclass
class FuncDeclStmt(Stmt):
    target: Expr = field(default_factory=NameExpr)
    func: FunctionExpr = field(default_factory=FunctionExpr)


@dataclass
class CallStmt(Stmt):
    call: Expr = field(default_factory=NilLiteral)  # CallExpr or MethodCallExpr


@dataclass
class IfStmt(Stmt):
    branches: List[Tuple[Expr, Block]] = field(default_factory=list)
    else_body: Optional[Block] = None


@dataclass
class WhileStmt(Stmt):
    cond: Expr = field(default_factory=NilLiteral)
    body: Block = field(default_factory=Block)


@dataclass
class RepeatStmt(Stmt):
    body: Block = field(default_factory=Block)
    cond: Expr = field(default_factory=NilLiteral)


@dataclass
class NumericForStmt(Stmt):
    var: str = ""
    start: Expr = field(default_factory=NilLiteral)
    limit: Expr = field(default_factory=NilLiteral)
    step: Optional[Expr] = None
    body: Block = field(default_factory=Block)


@dataclass
class GenericForStmt(Stmt):
    names: List[str] = field(default_factory=list)
    iterators: List[Expr] = field(default_factory=list)
    body: Block = field(default_factory=Block)


@dataclass
class BreakStmt(Stmt):
    pass


@dataclass
class ReturnStmt(Stmt):
    values: List[Expr] = field(default_factory=list)


@dataclass
class LabelStmt(Stmt):
    name: str = ""


@dataclass
class GotoStmt(Stmt):
    name: str = ""
