"""AST -> Register-based Micro-IR & Control-Flow Graph (CFG) compiler for Lua."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from .ir import (
    BasicBlock,
    ConstantValue,
    FunctionProto,
    Instruction,
    KernelImage,
    Op,
    TermBranch,
    TermJump,
    TermReturn,
    TermTailCall,
    UpvalSpec,
)
from .lexer import LuaSyntaxError
from .lua_ast import (
    AssignStmt,
    BinaryOp,
    Block,
    BoolLiteral,
    BreakStmt,
    CallExpr,
    CallStmt,
    DoStmt,
    Expr,
    FuncDeclStmt,
    FunctionExpr,
    GenericForStmt,
    GotoStmt,
    IfStmt,
    IndexExpr,
    LabelStmt,
    LocalAssignStmt,
    LocalFuncStmt,
    MethodCallExpr,
    NameExpr,
    NilLiteral,
    NumberLiteral,
    NumericForStmt,
    ParenExpr,
    RepeatStmt,
    ReturnStmt,
    Stmt,
    StringLiteral,
    TableConstructor,
    UnaryOp,
    VarArgExpr,
    WhileStmt,
)


BINARY_OP_MAP: Dict[str, Op] = {
    "+": Op.ADD,
    "-": Op.SUB,
    "*": Op.MUL,
    "/": Op.DIV,
    "//": Op.IDIV,
    "%": Op.MOD,
    "^": Op.POW,
    "..": Op.CONCAT,
    "==": Op.EQ,
    "~=": Op.NE,
    "<": Op.LT,
    "<=": Op.LE,
    "&": Op.BAND,
    "|": Op.BOR,
    "~": Op.BXOR,
    "<<": Op.SHL,
    ">>": Op.SHR,
}

UNARY_OP_MAP: Dict[str, Op] = {
    "-": Op.UNM,
    "not": Op.NOT,
    "#": Op.LEN,
    "~": Op.BNOT,
}


@dataclass
class LocalVar:
    name: str
    reg: int  # 1-based Lua register index
    captured: bool = False
    is_const: bool = False


@dataclass
class LoopContext:
    break_block: int


@dataclass
class _LabelInfo:
    block_id: int
    local_count: int
    line: int
    col: int


@dataclass
class _PendingGoto:
    block_id: int
    name: str
    local_count: int
    line: int
    col: int


class FuncCompiler:
    """Compiles a single Lua FunctionExpr into BasicBlocks & Instructions."""

    def __init__(
        self,
        module_compiler: "ModuleCompiler",
        proto_id: int,
        name: str,
        parent: Optional["FuncCompiler"] = None,
    ) -> None:
        self.mod = module_compiler
        self.proto_id = proto_id
        self.name = name
        self.parent = parent

        self.scopes: List[List[LocalVar]] = [[]]
        self.scope_labels: List[Dict[str, _LabelInfo]] = [{}]
        self.scope_gotos: List[List[_PendingGoto]] = [[]]

        self.upvals: List[UpvalSpec] = []
        self.upval_names: List[str] = []
        self.upval_is_const: List[bool] = []

        self.next_reg = 1  # 1-based registers in Lua
        self.max_regs = 1

        self.blocks: Dict[int, BasicBlock] = {}
        self.next_block_id = 0
        self.cur_block: BasicBlock = self._new_block()
        self.entry_block_id = self.cur_block.block_id

        self.loops: List[LoopContext] = []

        self.num_params = 0
        self.has_vararg = False
        self.param_vars: List[LocalVar] = []

    # ------------------------------------------------------------------
    # Register & Scope Helpers
    # ------------------------------------------------------------------

    def _alloc_reg(self, count: int = 1) -> int:
        base = self.next_reg
        self.next_reg += count
        if self.next_reg - 1 > self.max_regs:
            self.max_regs = self.next_reg - 1
        return base

    def _free_to(self, reg: int) -> None:
        self.next_reg = reg

    def _push_scope(self) -> None:
        self.scopes.append([])
        self.scope_labels.append({})
        self.scope_gotos.append([])

    def _pop_scope(self) -> None:
        labels = self.scope_labels.pop()
        gotos = self.scope_gotos.pop()
        remaining: List[_PendingGoto] = []
        for g in gotos:
            if g.name in labels:
                lbl = labels[g.name]
                if g.local_count < lbl.local_count:
                    raise LuaSyntaxError(
                        f"<goto {g.name}> jumps into the scope of local variable",
                        g.line,
                        g.col,
                    )
                self.blocks[g.block_id].terminator = TermJump(target=lbl.block_id)
            else:
                remaining.append(g)

        scope = self.scopes.pop()
        if scope:
            self.next_reg = scope[0].reg

        if remaining:
            parent_locals = len(self.scopes[-1])
            for g in remaining:
                # Leaving this scope resets visible local count to the parent scope's current count
                g.local_count = parent_locals
                self.scope_gotos[-1].append(g)

    def _declare_local(self, name: str, captured: bool = False, is_const: bool = False) -> LocalVar:
        reg = self._alloc_reg(1)
        var = LocalVar(name=name, reg=reg, captured=captured, is_const=is_const)
        self.scopes[-1].append(var)
        return var

    def _find_local(self, name: str) -> Optional[LocalVar]:
        for scope in reversed(self.scopes):
            for var in reversed(scope):
                if var.name == name:
                    return var
        return None

    def _resolve_upvalue(self, name: str) -> Optional[Tuple[int, bool]]:
        """Search parent functions for `name`, marking it captured and returning (1-based idx, is_const)."""
        if self.parent is None:
            return None
        for idx, uname in enumerate(self.upval_names):
            if uname == name:
                return idx + 1, self.upval_is_const[idx]

        local = self.parent._find_local(name)
        if local is not None:
            local.captured = True
            self.upvals.append(UpvalSpec(is_local=True, index=local.reg))
            self.upval_names.append(name)
            self.upval_is_const.append(local.is_const)
            return len(self.upvals), local.is_const

        parent_uv = self.parent._resolve_upvalue(name)
        if parent_uv is not None:
            p_idx, p_const = parent_uv
            self.upvals.append(UpvalSpec(is_local=False, index=p_idx))
            self.upval_names.append(name)
            self.upval_is_const.append(p_const)
            return len(self.upvals), p_const

        return None

    # ------------------------------------------------------------------
    # Block & Instruction Helpers
    # ------------------------------------------------------------------

    def _new_block(self) -> BasicBlock:
        bid = self.next_block_id
        self.next_block_id += 1
        blk = BasicBlock(block_id=bid)
        self.blocks[bid] = blk
        return blk

    def _switch_block(self, blk: BasicBlock) -> None:
        self.cur_block = blk

    def _emit(self, op: Op, a: int = 0, b: int = 0, c: int = 0, aux: int = 0) -> None:
        self.cur_block.instructions.append(Instruction(op=op, a=a, b=b, c=c, aux=aux))

    def _finish_block_with_jump(self, target_id: int) -> None:
        self.cur_block.terminator = TermJump(target=target_id)

    def _finish_block_with_branch(self, cond_reg: int, true_id: int, false_id: int) -> None:
        self.cur_block.terminator = TermBranch(
            cond_reg=cond_reg,
            true_target=true_id,
            false_target=false_id,
        )

    def _const_str(self, text: bytes) -> int:
        return self.mod.intern_constant("str", text)

    def _const_num(self, val: int | float, is_int: bool) -> int:
        return self.mod.intern_constant("int" if is_int else "float", val)

    # ------------------------------------------------------------------
    # Top-level function compilation
    # ------------------------------------------------------------------

    def compile_function(self, func_expr: FunctionExpr) -> FunctionProto:
        self.num_params = len(func_expr.params)
        self.has_vararg = func_expr.has_vararg

        for p_name in func_expr.params:
            cap = self.mod.is_captured(func_expr, p_name)
            var = self._declare_local(p_name, captured=cap)
            self.param_vars.append(var)

        self._compile_block(func_expr.body, new_scope=False)

        if not isinstance(self.cur_block.terminator, (TermReturn, TermTailCall)):
            self.cur_block.terminator = TermReturn(src_reg=0, count=0)

        # Resolve top-level function gotos
        top_labels = self.scope_labels[0]
        for g in self.scope_gotos[0]:
            if g.name not in top_labels:
                raise LuaSyntaxError(f"no visible label '{g.name}' for <goto>", g.line, g.col)
            lbl = top_labels[g.name]
            if g.local_count < lbl.local_count:
                raise LuaSyntaxError(
                    f"<goto {g.name}> jumps into the scope of local variable",
                    g.line,
                    g.col,
                )
            self.blocks[g.block_id].terminator = TermJump(target=lbl.block_id)

        # Prune unreachable basic blocks
        reachable: set[int] = set()
        stack = [self.entry_block_id]
        while stack:
            bid = stack.pop()
            if bid in reachable or bid not in self.blocks:
                continue
            reachable.add(bid)
            term = self.blocks[bid].terminator
            if isinstance(term, TermJump):
                stack.append(term.target)
            elif isinstance(term, TermBranch):
                stack.append(term.true_target)
                stack.append(term.false_target)
        pruned_blocks = {bid: blk for bid, blk in self.blocks.items() if bid in reachable}

        return FunctionProto(
            proto_id=self.proto_id,
            name=self.name,
            num_params=self.num_params,
            has_vararg=self.has_vararg,
            param_is_captured=[v.captured for v in self.param_vars],
            upvals=list(self.upvals),
            blocks=pruned_blocks,
            entry_block=self.entry_block_id,
            max_regs=self.max_regs,
        )

    # ------------------------------------------------------------------
    # Statements
    # ------------------------------------------------------------------

    def _compile_block(self, block: Block, new_scope: bool = True) -> None:
        if new_scope:
            self._push_scope()

        stmts = block.stmts
        # Identify trailing void labels (only LabelStmts follow them to block end)
        n_stmts = len(stmts)
        trailing_start = n_stmts
        while trailing_start > 0 and isinstance(stmts[trailing_start - 1], LabelStmt):
            trailing_start -= 1

        for idx, stmt in enumerate(stmts):
            if isinstance(stmt, LabelStmt) and idx >= trailing_start:
                self._compile_label(stmt, trailing_void=True)
            else:
                self._compile_stmt(stmt)
            if isinstance(stmt, (ReturnStmt, BreakStmt, GotoStmt)):
                dead = self._new_block()
                self._switch_block(dead)

        if new_scope:
            self._pop_scope()

    def _compile_label(self, stmt: LabelStmt, *, trailing_void: bool = False) -> None:
        cur_labels = self.scope_labels[-1]
        if stmt.name in cur_labels:
            raise LuaSyntaxError(f"label '{stmt.name}' already defined", stmt.line, stmt.col)
        lbl_blk = self._new_block()
        self._finish_block_with_jump(lbl_blk.block_id)
        self._switch_block(lbl_blk)
        local_cnt = 0 if trailing_void else len(self.scopes[-1])
        cur_labels[stmt.name] = _LabelInfo(
            block_id=lbl_blk.block_id,
            local_count=local_cnt,
            line=stmt.line,
            col=stmt.col,
        )

    def _compile_stmt(self, stmt: Stmt) -> None:
        if isinstance(stmt, DoStmt):
            self._compile_block(stmt.body, new_scope=True)
            return

        if isinstance(stmt, LocalAssignStmt):
            self._compile_local_assign(stmt)
            return

        if isinstance(stmt, LocalFuncStmt):
            cap = self.mod.is_captured(stmt, stmt.name)
            var = self._declare_local(stmt.name, captured=cap)
            if cap:
                tmp = self._alloc_reg(1)
                self._emit(Op.LOADNIL, tmp, 1)
                self._emit(Op.NEWCELL, var.reg, tmp)
                self._free_to(tmp)
                child_id = self.mod.compile_child(stmt.func, stmt.name, parent=self)
                fn_reg = self._alloc_reg(1)
                self._emit(Op.CLOSURE, fn_reg, child_id)
                self._emit(Op.SETCELL, var.reg, fn_reg)
                self._free_to(fn_reg)
            else:
                child_id = self.mod.compile_child(stmt.func, stmt.name, parent=self)
                self._emit(Op.CLOSURE, var.reg, child_id)
            return

        if isinstance(stmt, FuncDeclStmt):
            child_id = self.mod.compile_child(stmt.func, self._target_name(stmt.target), parent=self)
            base = self.next_reg
            if isinstance(stmt.target, NameExpr):
                val_reg = self._alloc_reg(1)
                self._emit(Op.CLOSURE, val_reg, child_id)
                self._store_name(stmt.target.name, val_reg, stmt.line, stmt.col)
                self._free_to(base)
            elif isinstance(stmt.target, IndexExpr):
                tbl_reg = self._alloc_reg(1)
                self._compile_expr_one(stmt.target.table, tbl_reg)
                key_reg = self._alloc_reg(1)
                self._compile_expr_one(stmt.target.key, key_reg)
                val_reg = self._alloc_reg(1)
                self._emit(Op.CLOSURE, val_reg, child_id)
                self._emit(Op.SETTABLE, tbl_reg, key_reg, val_reg)
                self._free_to(base)
            return

        if isinstance(stmt, AssignStmt):
            self._compile_assign(stmt)
            return

        if isinstance(stmt, CallStmt):
            saved = self.next_reg
            self._compile_call_or_method(stmt.call, saved, n_results=0)
            self._free_to(saved)
            return

        if isinstance(stmt, IfStmt):
            self._compile_if(stmt)
            return

        if isinstance(stmt, WhileStmt):
            self._compile_while(stmt)
            return

        if isinstance(stmt, RepeatStmt):
            self._compile_repeat(stmt)
            return

        if isinstance(stmt, NumericForStmt):
            self._compile_numeric_for(stmt)
            return

        if isinstance(stmt, GenericForStmt):
            self._compile_generic_for(stmt)
            return

        if isinstance(stmt, BreakStmt):
            if not self.loops:
                raise LuaSyntaxError("<break> not inside a loop", stmt.line, stmt.col)
            self._finish_block_with_jump(self.loops[-1].break_block)
            return

        if isinstance(stmt, ReturnStmt):
            self._compile_return(stmt)
            return

        if isinstance(stmt, LabelStmt):
            self._compile_label(stmt, trailing_void=False)
            return

        if isinstance(stmt, GotoStmt):
            self.scope_gotos[-1].append(
                _PendingGoto(
                    block_id=self.cur_block.block_id,
                    name=stmt.name,
                    local_count=len(self.scopes[-1]),
                    line=stmt.line,
                    col=stmt.col,
                )
            )
            return

    def _target_name(self, target: Expr) -> str:
        if isinstance(target, NameExpr):
            return target.name
        if isinstance(target, IndexExpr) and isinstance(target.key, StringLiteral):
            return target.key.value.decode("utf-8", errors="replace")
        return "<anonymous>"

    def _compile_local_assign(self, stmt: LocalAssignStmt) -> None:
        saved = self.next_reg
        n_names = len(stmt.names)
        n_vals = len(stmt.values)
        rhs_base = self._alloc_reg(n_names)
        if n_vals == 0:
            self._emit(Op.LOADNIL, rhs_base, n_names)
        else:
            self._compile_expr_list_to(stmt.values, rhs_base, n_names)

        self._free_to(saved)
        for idx, name in enumerate(stmt.names):
            cap = self.mod.is_captured(stmt, name)
            attrib = stmt.attribs[idx] if idx < len(stmt.attribs) else None
            is_const = attrib in ("const", "close")
            var = self._declare_local(name, captured=cap, is_const=is_const)
            if cap:
                self._emit(Op.NEWCELL, var.reg, var.reg)

    def _compile_assign(self, stmt: AssignStmt) -> None:
        saved = self.next_reg
        resolved_targets: List[Tuple[str, object, int, int]] = []
        for t in stmt.targets:
            if isinstance(t, NameExpr):
                resolved_targets.append(("name", t.name, t.line, t.col))
            elif isinstance(t, IndexExpr):
                t_reg = self._alloc_reg(1)
                self._compile_expr_one(t.table, t_reg)
                k_reg = self._alloc_reg(1)
                self._compile_expr_one(t.key, k_reg)
                resolved_targets.append(("index", (t_reg, k_reg), t.line, t.col))

        n_targets = len(stmt.targets)
        rhs_base = self._alloc_reg(n_targets)
        self._compile_expr_list_to(stmt.values, rhs_base, n_targets)

        for i in range(n_targets - 1, -1, -1):
            kind, info, line, col = resolved_targets[i]
            val_reg = rhs_base + i
            if kind == "name":
                self._store_name(str(info), val_reg, line, col)
            else:
                t_reg, k_reg = info  # type: ignore[misc]
                self._emit(Op.SETTABLE, t_reg, k_reg, val_reg)

        self._free_to(saved)

    def _compile_if(self, stmt: IfStmt) -> None:
        end_blk = self._new_block()
        for cond, body in stmt.branches:
            saved = self.next_reg
            c_reg = self._alloc_reg(1)
            self._compile_expr_one(cond, c_reg)
            self._free_to(saved)

            then_blk = self._new_block()
            next_blk = self._new_block()
            self._finish_block_with_branch(c_reg, then_blk.block_id, next_blk.block_id)

            self._switch_block(then_blk)
            self._compile_block(body, new_scope=True)
            self._finish_block_with_jump(end_blk.block_id)

            self._switch_block(next_blk)

        if stmt.else_body is not None:
            self._compile_block(stmt.else_body, new_scope=True)
        self._finish_block_with_jump(end_blk.block_id)
        self._switch_block(end_blk)

    def _compile_while(self, stmt: WhileStmt) -> None:
        cond_blk = self._new_block()
        body_blk = self._new_block()
        exit_blk = self._new_block()

        self._finish_block_with_jump(cond_blk.block_id)
        self._switch_block(cond_blk)

        saved = self.next_reg
        c_reg = self._alloc_reg(1)
        self._compile_expr_one(stmt.cond, c_reg)
        self._free_to(saved)
        self._finish_block_with_branch(c_reg, body_blk.block_id, exit_blk.block_id)

        self._switch_block(body_blk)
        self.loops.append(LoopContext(break_block=exit_blk.block_id))
        self._compile_block(stmt.body, new_scope=True)
        self.loops.pop()
        self._finish_block_with_jump(cond_blk.block_id)

        self._switch_block(exit_blk)

    def _compile_repeat(self, stmt: RepeatStmt) -> None:
        body_blk = self._new_block()
        exit_blk = self._new_block()

        self._finish_block_with_jump(body_blk.block_id)
        self._switch_block(body_blk)

        self._push_scope()
        self.loops.append(LoopContext(break_block=exit_blk.block_id))
        self._compile_block(stmt.body, new_scope=False)
        self.loops.pop()

        saved = self.next_reg
        c_reg = self._alloc_reg(1)
        self._compile_expr_one(stmt.cond, c_reg)
        self._free_to(saved)
        self._pop_scope()

        self._finish_block_with_branch(c_reg, exit_blk.block_id, body_blk.block_id)
        self._switch_block(exit_blk)

    def _compile_numeric_for(self, stmt: NumericForStmt) -> None:
        self._push_scope()
        base = self._alloc_reg(3)
        self._compile_expr_one(stmt.start, base)
        self._compile_expr_one(stmt.limit, base + 1)
        if stmt.step is not None:
            self._compile_expr_one(stmt.step, base + 2)
        else:
            self._emit(Op.LOADK, base + 2, self._const_num(1, True))

        err_k = self._const_str(b"bad 'for' initial, limit, or step value")
        self._emit(Op.FORPREP, base, err_k)

        cap = self.mod.is_captured(stmt, stmt.var)
        loop_var = self._declare_local(stmt.var, captured=cap)

        cond_blk = self._new_block()
        body_blk = self._new_block()
        step_blk = self._new_block()
        exit_blk = self._new_block()

        self._finish_block_with_jump(cond_blk.block_id)
        self._switch_block(cond_blk)

        tmp_base = self.next_reg
        zero_reg = self._alloc_reg(1)
        self._emit(Op.LOADK, zero_reg, self._const_num(0, True))
        cmp_pos = self._alloc_reg(1)
        self._emit(Op.LT, cmp_pos, zero_reg, base + 2)  # 0 < step => step > 0

        pos_check_blk = self._new_block()
        neg_check_blk = self._new_block()
        self._finish_block_with_branch(cmp_pos, pos_check_blk.block_id, neg_check_blk.block_id)

        self._switch_block(pos_check_blk)
        ok_pos = self._alloc_reg(1)
        self._emit(Op.LE, ok_pos, base, base + 1)  # idx <= limit
        self._finish_block_with_branch(ok_pos, body_blk.block_id, exit_blk.block_id)

        self._switch_block(neg_check_blk)
        ok_neg = self._alloc_reg(1)
        self._emit(Op.LE, ok_neg, base + 1, base)  # limit <= idx (matches Lua lvm.c)
        self._finish_block_with_branch(ok_neg, body_blk.block_id, exit_blk.block_id)

        self._free_to(tmp_base)

        self._switch_block(body_blk)
        if cap:
            self._emit(Op.NEWCELL, loop_var.reg, base)
        else:
            self._emit(Op.MOVE, loop_var.reg, base)

        self.loops.append(LoopContext(break_block=exit_blk.block_id))
        self._compile_block(stmt.body, new_scope=True)
        self.loops.pop()
        self._finish_block_with_jump(step_blk.block_id)

        self._switch_block(step_blk)
        self._emit(Op.ADD, base, base, base + 2)
        self._finish_block_with_jump(cond_blk.block_id)

        self._switch_block(exit_blk)
        self._pop_scope()
        self._free_to(base)

    def _compile_generic_for(self, stmt: GenericForStmt) -> None:
        self._push_scope()
        base = self._alloc_reg(3)
        self._compile_expr_list_to(stmt.iterators, base, 3)

        loop_vars: List[LocalVar] = []
        for name in stmt.names:
            cap = self.mod.is_captured(stmt, name)
            loop_vars.append(self._declare_local(name, captured=cap))

        cond_blk = self._new_block()
        body_blk = self._new_block()
        exit_blk = self._new_block()

        self._finish_block_with_jump(cond_blk.block_id)
        self._switch_block(cond_blk)

        n_vars = len(loop_vars)
        call_base = self._alloc_reg(max(3, n_vars))
        self._emit(Op.MOVE, call_base, base)
        self._emit(Op.MOVE, call_base + 1, base + 1)
        self._emit(Op.MOVE, call_base + 2, base + 2)
        self._emit(Op.CALL, call_base, 2, n_vars)

        nil_reg = self._alloc_reg(1)
        self._emit(Op.LOADNIL, nil_reg, 1)
        is_nil = self._alloc_reg(1)
        self._emit(Op.EQ, is_nil, call_base, nil_reg)
        self._finish_block_with_branch(is_nil, exit_blk.block_id, body_blk.block_id)

        self._switch_block(body_blk)
        self._emit(Op.MOVE, base + 2, call_base)
        for idx, lv in enumerate(loop_vars):
            if lv.captured:
                self._emit(Op.NEWCELL, lv.reg, call_base + idx)
            else:
                self._emit(Op.MOVE, lv.reg, call_base + idx)
        self._free_to(call_base)

        self.loops.append(LoopContext(break_block=exit_blk.block_id))
        self._compile_block(stmt.body, new_scope=True)
        self.loops.pop()
        self._finish_block_with_jump(cond_blk.block_id)

        self._switch_block(exit_blk)
        self._pop_scope()
        self._free_to(base)

    def _compile_return(self, stmt: ReturnStmt) -> None:
        if not stmt.values:
            self.cur_block.terminator = TermReturn(src_reg=0, count=0)
            return

        if len(stmt.values) == 1 and isinstance(stmt.values[0], (CallExpr, MethodCallExpr)):
            saved = self.next_reg
            fn_reg = self._alloc_reg(1)
            arg_count = self._prepare_call_args(stmt.values[0], fn_reg)
            self.cur_block.terminator = TermTailCall(fn_reg=fn_reg, arg_count=arg_count)
            self._free_to(saved)
            return

        saved = self.next_reg
        base = self.next_reg
        last = stmt.values[-1]
        is_open = _is_multi_expr(last)
        if not is_open:
            n = len(stmt.values)
            self._alloc_reg(n)
            for i, expr in enumerate(stmt.values):
                self._compile_expr_one(expr, base + i)
            self.cur_block.terminator = TermReturn(src_reg=base, count=n)
        else:
            fixed = len(stmt.values) - 1
            self._alloc_reg(fixed + 1)
            for i in range(fixed):
                self._compile_expr_one(stmt.values[i], base + i)
            self._compile_expr_multi(last, base + fixed)
            self.cur_block.terminator = TermReturn(src_reg=base, count=-1)
        self._free_to(saved)

    # ------------------------------------------------------------------
    # Expressions
    # ------------------------------------------------------------------

    def _access_custom_env(self, name: str, reg: int, *, is_load: bool) -> bool:
        """Emit GETTABLE/SETTABLE against a lexical local/upvalue `_ENV`, if present."""
        if name == "_ENV":
            return False
        env_local = self._find_local("_ENV")
        if env_local is not None:
            saved = self.next_reg
            k_reg = self._alloc_reg(1)
            self._emit(Op.LOADK, k_reg, self._const_str(name.encode("utf-8")))
            if env_local.captured:
                e_reg = self._alloc_reg(1)
                self._emit(Op.GETCELL, e_reg, env_local.reg)
            else:
                e_reg = env_local.reg
            self._emit(
                Op.GETTABLE if is_load else Op.SETTABLE,
                reg if is_load else e_reg,
                e_reg if is_load else k_reg,
                k_reg if is_load else reg,
            )
            self._free_to(saved)
            return True

        env_uv = self._resolve_upvalue("_ENV")
        if env_uv is not None:
            uv_idx, _ = env_uv
            saved = self.next_reg
            e_reg = self._alloc_reg(1)
            k_reg = self._alloc_reg(1)
            self._emit(Op.GETUPVAL, e_reg, uv_idx)
            self._emit(Op.LOADK, k_reg, self._const_str(name.encode("utf-8")))
            self._emit(
                Op.GETTABLE if is_load else Op.SETTABLE,
                reg if is_load else e_reg,
                e_reg if is_load else k_reg,
                k_reg if is_load else reg,
            )
            self._free_to(saved)
            return True
        return False

    def _load_name(self, name: str, dst: int) -> None:
        local = self._find_local(name)
        if local is not None:
            if local.captured:
                self._emit(Op.GETCELL, dst, local.reg)
            elif dst != local.reg:
                self._emit(Op.MOVE, dst, local.reg)
            return

        uv = self._resolve_upvalue(name)
        if uv is not None:
            self._emit(Op.GETUPVAL, dst, uv[0])
            return

        if self._access_custom_env(name, dst, is_load=True):
            return

        k_idx = self._const_str(name.encode("utf-8"))
        self._emit(Op.GETENV, dst, k_idx)

    def _store_name(self, name: str, src: int, line: int = 0, col: int = 0) -> None:
        local = self._find_local(name)
        if local is not None:
            if local.is_const:
                raise LuaSyntaxError(f"attempt to assign to constant variable '{name}'", line, col)
            if local.captured:
                self._emit(Op.SETCELL, local.reg, src)
            elif local.reg != src:
                self._emit(Op.MOVE, local.reg, src)
            return

        uv = self._resolve_upvalue(name)
        if uv is not None:
            uv_idx, is_const = uv
            if is_const:
                raise LuaSyntaxError(f"attempt to assign to constant variable '{name}'", line, col)
            self._emit(Op.SETUPVAL, uv_idx, src)
            return

        if self._access_custom_env(name, src, is_load=False):
            return

        k_idx = self._const_str(name.encode("utf-8"))
        self._emit(Op.SETENV, src, k_idx)

    def _compile_expr_list_to(self, exprs: List[Expr], base: int, target_count: int) -> None:
        if not exprs:
            self._emit(Op.LOADNIL, base, target_count)
            return

        n_exprs = len(exprs)
        fixed_fill = min(n_exprs - 1, target_count)
        for i in range(fixed_fill):
            self._compile_expr_one(exprs[i], base + i)

        if n_exprs - 1 > target_count:
            tmp = self._alloc_reg(1)
            for i in range(target_count, n_exprs - 1):
                self._compile_expr_one(exprs[i], tmp)
            self._free_to(tmp)

        last = exprs[-1]
        if n_exprs - 1 >= target_count:
            tmp = self._alloc_reg(1)
            self._compile_expr_one(last, tmp)
            self._free_to(tmp)
            return

        remaining = target_count - (n_exprs - 1)
        last_dst = base + (n_exprs - 1)
        if _is_multi_expr(last):
            self._compile_expr_n(last, last_dst, remaining)
        else:
            self._compile_expr_one(last, last_dst)
            if remaining > 1:
                self._emit(Op.LOADNIL, last_dst + 1, remaining - 1)

    def _compile_expr_one(self, expr: Expr, dst: int) -> None:
        self._compile_expr_n(expr, dst, 1)

    def _compile_expr_multi(self, expr: Expr, dst: int) -> None:
        self._compile_expr_n(expr, dst, -1)

    def _compile_expr_n(self, expr: Expr, dst: int, n_results: int) -> None:
        if isinstance(expr, ParenExpr):
            self._compile_expr_one(expr.expr, dst)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, NilLiteral):
            self._emit(Op.LOADNIL, dst, max(1, n_results))
            return

        if isinstance(expr, BoolLiteral):
            self._emit(Op.LOADBOOL, dst, 1 if expr.value else 0)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, NumberLiteral):
            k_idx = self._const_num(expr.value, expr.is_int)
            self._emit(Op.LOADK, dst, k_idx)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, StringLiteral):
            k_idx = self._const_str(expr.value)
            self._emit(Op.LOADK, dst, k_idx)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, VarArgExpr):
            if not self.has_vararg:
                raise LuaSyntaxError("cannot use '...' outside a vararg function", expr.line, expr.col)
            self._emit(Op.VARARG, dst, n_results)
            return

        if isinstance(expr, NameExpr):
            self._load_name(expr.name, dst)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, FunctionExpr):
            child_id = self.mod.compile_child(expr, "<closure>", parent=self)
            self._emit(Op.CLOSURE, dst, child_id)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, IndexExpr):
            saved = self.next_reg
            t_reg = self._alloc_reg(1)
            self._compile_expr_one(expr.table, t_reg)
            k_reg = self._alloc_reg(1)
            self._compile_expr_one(expr.key, k_reg)
            self._emit(Op.GETTABLE, dst, t_reg, k_reg)
            self._free_to(saved)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, UnaryOp):
            saved = self.next_reg
            op_reg = self._alloc_reg(1)
            self._compile_expr_one(expr.operand, op_reg)
            self._emit(UNARY_OP_MAP[expr.op], dst, op_reg)
            self._free_to(saved)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, BinaryOp):
            if expr.op in ("and", "or"):
                self._compile_logical(expr, dst)
            else:
                self._compile_binary(expr, dst)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        if isinstance(expr, (CallExpr, MethodCallExpr)):
            self._compile_call_or_method(expr, dst, n_results=n_results)
            return

        if isinstance(expr, TableConstructor):
            self._compile_table(expr, dst)
            if n_results > 1:
                self._emit(Op.LOADNIL, dst + 1, n_results - 1)
            return

        raise NotImplementedError(f"Unsupported AST expression: {type(expr).__name__}")

    def _compile_binary(self, root: BinaryOp, target_dst: int) -> None:
        """Iteratively compile nested BinaryOp chains without hitting Python stack limits."""
        stack: list[list[object]] = [[root, target_dst, 0, self.next_reg, -1, -1]]
        while stack:
            frame = stack[-1]
            node = frame[0]
            assert isinstance(node, BinaryOp)
            dst = int(frame[1])  # type: ignore[arg-type]
            phase = int(frame[2])  # type: ignore[arg-type]
            if phase == 0:
                l_reg = self._alloc_reg()
                frame[4] = l_reg
                frame[2] = 1
                left = node.left
                if isinstance(left, BinaryOp) and left.op not in ("and", "or"):
                    stack.append([left, l_reg, 0, self.next_reg, -1, -1])
                else:
                    self._compile_expr_one(left, l_reg)
            elif phase == 1:
                r_reg = self._alloc_reg()
                frame[5] = r_reg
                frame[2] = 2
                right = node.right
                if isinstance(right, BinaryOp) and right.op not in ("and", "or"):
                    stack.append([right, r_reg, 0, self.next_reg, -1, -1])
                else:
                    self._compile_expr_one(right, r_reg)
            else:
                stack.pop()
                saved = int(frame[3])  # type: ignore[arg-type]
                l_reg = int(frame[4])  # type: ignore[arg-type]
                r_reg = int(frame[5])  # type: ignore[arg-type]
                op_str = node.op
                if op_str == ">":
                    self._emit(Op.LT, dst, r_reg, l_reg)
                elif op_str == ">=":
                    self._emit(Op.LE, dst, r_reg, l_reg)
                else:
                    self._emit(BINARY_OP_MAP[op_str], dst, l_reg, r_reg)
                self._free_to(saved)

    def _compile_logical(self, expr: BinaryOp, dst: int) -> None:
        """Iteratively compile short-circuit 'and'/'or' chains."""
        stack: list[list[object]] = [[expr, 0, None]]
        while stack:
            frame = stack[-1]
            node = frame[0]
            assert isinstance(node, BinaryOp)
            phase = int(frame[1])  # type: ignore[arg-type]
            if phase == 0:
                frame[1] = 1
                if isinstance(node.left, BinaryOp) and node.left.op in ("and", "or"):
                    stack.append([node.left, 0, None])
                else:
                    self._compile_expr_one(node.left, dst)
            elif phase == 1:
                rhs_blk = self._new_block()
                end_blk = self._new_block()
                frame[1] = 2
                frame[2] = end_blk
                if node.op == "and":
                    self._finish_block_with_branch(dst, rhs_blk.block_id, end_blk.block_id)
                else:
                    self._finish_block_with_branch(dst, end_blk.block_id, rhs_blk.block_id)
                self._switch_block(rhs_blk)
                if isinstance(node.right, BinaryOp) and node.right.op in ("and", "or"):
                    stack.append([node.right, 0, None])
                else:
                    self._compile_expr_one(node.right, dst)
            else:
                stack.pop()
                end_blk = frame[2]
                self._finish_block_with_jump(end_blk.block_id)  # type: ignore[union-attr]
                self._switch_block(end_blk)  # type: ignore[arg-type]

    def _prepare_call_args(self, expr: CallExpr | MethodCallExpr, fn_reg: int) -> int:
        """Compile callee + arguments into fn_reg.. and return arg_count (-1 if open)."""
        if isinstance(expr, CallExpr):
            self._compile_expr_one(expr.func, fn_reg)
            arg_base = fn_reg + 1
            args = expr.args
            if self.next_reg < arg_base:
                self.next_reg = arg_base
                if self.next_reg - 1 > self.max_regs:
                    self.max_regs = self.next_reg - 1
        else:
            arg_base = fn_reg + 2
            if self.next_reg < arg_base:
                self.next_reg = arg_base
                if self.next_reg - 1 > self.max_regs:
                    self.max_regs = self.next_reg - 1
            self._compile_expr_one(expr.obj, fn_reg + 1)
            k_reg = self._alloc_reg(1)
            self._emit(Op.LOADK, k_reg, self._const_str(expr.method.encode("utf-8")))
            self._emit(Op.GETTABLE, fn_reg, fn_reg + 1, k_reg)
            self._free_to(arg_base)
            args = expr.args

        if not args:
            return 0 if isinstance(expr, CallExpr) else 1

        prefix_offset = 0 if isinstance(expr, CallExpr) else 1
        last = args[-1]
        is_open = _is_multi_expr(last)

        for i in range(len(args) - 1):
            a_reg = self._alloc_reg(1)
            self._compile_expr_one(args[i], a_reg)

        last_reg = self._alloc_reg(1)
        if is_open:
            self._compile_expr_multi(last, last_reg)
            return -1
        self._compile_expr_one(last, last_reg)
        return prefix_offset + len(args)

    def _compile_call_or_method(
        self,
        expr: CallExpr | MethodCallExpr,
        dst: int,
        *,
        n_results: int,
    ) -> None:
        saved = self.next_reg
        if dst >= saved - 1 and n_results == -1:
            fn_reg = dst
        elif dst >= saved:
            fn_reg = dst
        else:
            fn_reg = self._alloc_reg(1)

        if self.next_reg <= fn_reg:
            self.next_reg = fn_reg + 1
            if self.next_reg - 1 > self.max_regs:
                self.max_regs = self.next_reg - 1

        arg_count = self._prepare_call_args(expr, fn_reg)
        # Ensure multi-return slots written by CALL are accounted for in max_regs
        needed_top = fn_reg + max(1, n_results) - 1
        if needed_top > self.max_regs:
            self.max_regs = needed_top

        self._emit(Op.CALL, fn_reg, arg_count, n_results)

        if fn_reg != dst:
            if n_results == 1:
                self._emit(Op.MOVE, dst, fn_reg)
            elif n_results > 1:
                for i in range(n_results):
                    self._emit(Op.MOVE, dst + i, fn_reg + i)
        self._free_to(saved)

    def _compile_table(self, expr: TableConstructor, dst: int) -> None:
        saved = self.next_reg
        t_reg = dst if dst >= saved else self._alloc_reg(1)
        if self.next_reg <= t_reg:
            self.next_reg = t_reg + 1
            if self.next_reg - 1 > self.max_regs:
                self.max_regs = self.next_reg - 1

        self._emit(Op.NEWTABLE, t_reg)

        array_offset = 0
        pending_array: List[Expr] = []

        def flush_array(is_last_open: bool = False) -> None:
            nonlocal array_offset, pending_array
            if not pending_array:
                return
            arr_saved = self.next_reg
            start_reg = self.next_reg
            if is_last_open:
                for i in range(len(pending_array) - 1):
                    r = self._alloc_reg(1)
                    self._compile_expr_one(pending_array[i], r)
                r_last = self._alloc_reg(1)
                self._compile_expr_multi(pending_array[-1], r_last)
                self._emit(Op.SETLIST, t_reg, start_reg, -1, array_offset)
            else:
                for item in pending_array:
                    r = self._alloc_reg(1)
                    self._compile_expr_one(item, r)
                self._emit(Op.SETLIST, t_reg, start_reg, len(pending_array), array_offset)
                array_offset += len(pending_array)
            self._free_to(arr_saved)
            pending_array = []

        fields = expr.fields
        for idx, fld in enumerate(fields):
            if fld.key is None:
                pending_array.append(fld.value)
                is_last = idx == len(fields) - 1
                if is_last and _is_multi_expr(fld.value):
                    flush_array(is_last_open=True)
                elif len(pending_array) >= 32:
                    flush_array(is_last_open=False)
            else:
                flush_array(is_last_open=False)
                f_saved = self.next_reg
                k_reg = self._alloc_reg(1)
                self._compile_expr_one(fld.key, k_reg)
                v_reg = self._alloc_reg(1)
                self._compile_expr_one(fld.value, v_reg)
                self._emit(Op.SETTABLE, t_reg, k_reg, v_reg)
                self._free_to(f_saved)

        flush_array(is_last_open=False)

        if t_reg != dst:
            self._emit(Op.MOVE, dst, t_reg)
        self._free_to(saved)


def _is_multi_expr(expr: Expr) -> bool:
    return isinstance(expr, (CallExpr, MethodCallExpr, VarArgExpr))


# ---------------------------------------------------------------------------
# AST Lexical Capture Analyzer
# ---------------------------------------------------------------------------


class _CaptureAnalyzer:
    """Determines which local declarations are captured by inner closures."""

    def __init__(self) -> None:
        self.captured: set[Tuple[int, str]] = set()

    def _lookup(
        self,
        name: str,
        scope_stack: List[Dict[str, Tuple[int, int]]],
        cur_depth: int,
    ) -> Optional[Tuple[int, int, int]]:
        for scope in reversed(scope_stack):
            if name in scope:
                decl_id, decl_depth = scope[name]
                return decl_id, decl_depth, cur_depth
        return None

    def analyze(self, root: Block) -> set[Tuple[int, str]]:
        scope_stack: List[Dict[str, Tuple[int, int]]] = [{}]
        work: List[Tuple[str, Any, int]] = [("block", root, 0)]
        lookup = self._lookup
        captured = self.captured

        while work:
            kind, payload, depth = work.pop()
            if kind == "expr":
                expr = payload
                if isinstance(expr, NameExpr):
                    hit = lookup(expr.name, scope_stack, depth)
                    if hit is None and expr.name != "_ENV":
                        hit = lookup("_ENV", scope_stack, depth)
                        target_name = "_ENV"
                    else:
                        target_name = expr.name
                    if hit is not None:
                        decl_id, decl_depth, cur_depth = hit
                        if cur_depth > decl_depth:
                            captured.add((decl_id, target_name))
                elif isinstance(expr, ParenExpr):
                    work.append(("expr", expr.expr, depth))
                elif isinstance(expr, UnaryOp):
                    work.append(("expr", expr.operand, depth))
                elif isinstance(expr, BinaryOp):
                    work.append(("expr", expr.right, depth))
                    work.append(("expr", expr.left, depth))
                elif isinstance(expr, IndexExpr):
                    work.append(("expr", expr.key, depth))
                    work.append(("expr", expr.table, depth))
                elif isinstance(expr, CallExpr):
                    for a in reversed(expr.args):
                        work.append(("expr", a, depth))
                    work.append(("expr", expr.func, depth))
                elif isinstance(expr, MethodCallExpr):
                    for a in reversed(expr.args):
                        work.append(("expr", a, depth))
                    work.append(("expr", expr.obj, depth))
                elif isinstance(expr, TableConstructor):
                    for fld in reversed(expr.fields):
                        work.append(("expr", fld.value, depth))
                        if fld.key is not None:
                            work.append(("expr", fld.key, depth))
                elif isinstance(expr, FunctionExpr):
                    work.append(("func", expr, depth + 1))
            elif kind == "stmt":
                stmt = payload
                if isinstance(stmt, DoStmt):
                    work.append(("block", stmt.body, depth))
                elif isinstance(stmt, LocalAssignStmt):
                    work.append(("bind_locals", stmt, depth))
                    for val in reversed(stmt.values):
                        work.append(("expr", val, depth))
                elif isinstance(stmt, LocalFuncStmt):
                    scope_stack[-1][stmt.name] = (id(stmt), depth)
                    work.append(("func", stmt.func, depth + 1))
                elif isinstance(stmt, FuncDeclStmt):
                    work.append(("func", stmt.func, depth + 1))
                    work.append(("expr", stmt.target, depth))
                elif isinstance(stmt, AssignStmt):
                    for v in reversed(stmt.values):
                        work.append(("expr", v, depth))
                    for t in reversed(stmt.targets):
                        work.append(("expr", t, depth))
                elif isinstance(stmt, CallStmt):
                    work.append(("expr", stmt.call, depth))
                elif isinstance(stmt, IfStmt):
                    if stmt.else_body is not None:
                        work.append(("block", stmt.else_body, depth))
                    for cond, body in reversed(stmt.branches):
                        work.append(("block", body, depth))
                        work.append(("expr", cond, depth))
                elif isinstance(stmt, WhileStmt):
                    work.append(("block", stmt.body, depth))
                    work.append(("expr", stmt.cond, depth))
                elif isinstance(stmt, RepeatStmt):
                    scope_stack.append({})
                    work.append(("pop_scope", None, depth))
                    work.append(("expr", stmt.cond, depth))
                    for s in reversed(stmt.body.stmts):
                        work.append(("stmt", s, depth))
                elif isinstance(stmt, NumericForStmt):
                    work.append(("pop_scope", None, depth))
                    work.append(("block", stmt.body, depth))
                    work.append(("push_scope", {stmt.var: (id(stmt), depth)}, depth))
                    if stmt.step is not None:
                        work.append(("expr", stmt.step, depth))
                    work.append(("expr", stmt.limit, depth))
                    work.append(("expr", stmt.start, depth))
                elif isinstance(stmt, GenericForStmt):
                    work.append(("pop_scope", None, depth))
                    work.append(("block", stmt.body, depth))
                    work.append(
                        ("push_scope", {n: (id(stmt), depth) for n in stmt.names}, depth)
                    )
                    for it in reversed(stmt.iterators):
                        work.append(("expr", it, depth))
                elif isinstance(stmt, ReturnStmt):
                    for v in reversed(stmt.values):
                        work.append(("expr", v, depth))
            elif kind == "block":
                scope_stack.append({})
                work.append(("pop_scope", None, depth))
                for s in reversed(payload.stmts):
                    work.append(("stmt", s, depth))
            elif kind == "func":
                fn = payload
                scope_stack.append({p: (id(fn), depth) for p in fn.params})
                work.append(("pop_scope", None, depth))
                work.append(("block", fn.body, depth))
            elif kind == "bind_locals":
                for name in payload.names:
                    scope_stack[-1][name] = (id(payload), depth)
            elif kind == "push_scope":
                scope_stack.append(payload)
            elif kind == "pop_scope":
                scope_stack.pop()

        return captured


def constant_key(kind: str, value: object) -> Tuple[str, object]:
    """Build a collision-free dict key preserving -0.0 vs 0.0 and NaN vs float."""
    if kind == "float":
        fval = float(value)  # type: ignore[arg-type]
        if math.isnan(fval):
            return (kind, ("nan",))
        return (kind, (float, fval, math.copysign(1.0, fval)))
    return (kind, (type(value), value))


class ModuleCompiler:
    """Compiles a parsed Lua module Block into a KernelImage."""

    def __init__(self, root: Block) -> None:
        self.root = root
        self.protos: List[FunctionProto] = []
        self.constants: List[ConstantValue] = []
        self._const_map: Dict[Tuple[str, object], int] = {}
        self.captured_vars = _CaptureAnalyzer().analyze(root)

    def is_captured(self, decl_node: object, name: str) -> bool:
        return (id(decl_node), name) in self.captured_vars

    def intern_constant(self, kind: str, value: object) -> int:
        key = constant_key(kind, value)
        if key in self._const_map:
            return self._const_map[key]
        idx = len(self.constants)
        self.constants.append(ConstantValue(kind=kind, value=value))
        self._const_map[key] = idx
        return idx

    def compile_child(
        self,
        func_expr: FunctionExpr,
        name: str,
        parent: Optional[FuncCompiler],
    ) -> int:
        proto_id = len(self.protos)
        self.protos.append(None)  # type: ignore[arg-type]
        fc = FuncCompiler(self, proto_id=proto_id, name=name, parent=parent)
        proto = fc.compile_function(func_expr)
        self.protos[proto_id] = proto
        return proto_id

    def compile(self) -> KernelImage:
        main_fn = FunctionExpr(params=[], has_vararg=True, body=self.root)
        entry_id = self.compile_child(main_fn, "<kernel_init>", parent=None)
        return KernelImage(
            protos=self.protos,
            constants=self.constants,
            entry_proto_id=entry_id,
        )


def compile_ast(root: Block) -> KernelImage:
    """Compile a parsed Lua AST Block into a KernelImage."""
    return ModuleCompiler(root).compile()
