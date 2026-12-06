"""Recursive-descent Lua parser producing a clean AST."""

from __future__ import annotations

from typing import List, Optional, Tuple

from .lexer import LuaLexer, LuaSyntaxError, Token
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
    TableField,
    UnaryOp,
    VarArgExpr,
    WhileStmt,
)


BLOCK_END_TOKENS = frozenset({"else", "elseif", "end", "until", "EOF"})

BINARY_PRECEDENCE: dict[str, Tuple[int, int]] = {
    "or": (1, 2),
    "and": (3, 4),
    "<": (5, 6),
    ">": (5, 6),
    "<=": (5, 6),
    ">=": (5, 6),
    "~=": (5, 6),
    "==": (5, 6),
    "|": (7, 8),
    "~": (9, 10),
    "&": (11, 12),
    "<<": (13, 14),
    ">>": (13, 14),
    "..": (15, 15),  # right-associative
    "+": (17, 18),
    "-": (17, 18),
    "*": (19, 20),
    "/": (19, 20),
    "//": (19, 20),
    "%": (19, 20),
    "^": (23, 22),  # right-associative (unary is 21)
}

UNARY_OPS = frozenset({"not", "#", "-", "~"})
UNARY_PRECEDENCE = 21


class LuaParser:
    """Recursive-descent parser for Lua source code."""

    def __init__(self, tokens: List[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def _cur(self) -> Token:
        return self.tokens[self.pos]

    def _peek(self, offset: int = 1) -> Token:
        idx = self.pos + offset
        if idx < len(self.tokens):
            return self.tokens[idx]
        return self.tokens[-1]

    def _advance(self) -> Token:
        tok = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def _check(self, kind: str) -> bool:
        return self._cur().kind == kind

    def _match(self, kind: str) -> Optional[Token]:
        if self._cur().kind == kind:
            return self._advance()
        return None

    def _expect(self, kind: str, msg: str | None = None) -> Token:
        tok = self._cur()
        if tok.kind != kind:
            detail = msg or f"expected '{kind}', got '{tok.kind}'"
            raise LuaSyntaxError(detail, tok.line, tok.col)
        return self._advance()

    def parse(self) -> Block:
        block = self._parse_block()
        if not self._check("EOF"):
            tok = self._cur()
            raise LuaSyntaxError(f"unexpected token '{tok.kind}'", tok.line, tok.col)
        return block

    def _parse_block(self) -> Block:
        tok = self._cur()
        stmts: List[Stmt] = []
        while not self._check("EOF") and self._cur().kind not in BLOCK_END_TOKENS:
            if self._match(";"):
                continue
            stmt = self._parse_stmt()
            stmts.append(stmt)
            if isinstance(stmt, ReturnStmt):
                self._match(";")
                break
        return Block(line=tok.line, col=tok.col, stmts=stmts)

    def _parse_stmt(self) -> Stmt:
        tok = self._cur()
        kind = tok.kind

        if kind == "if":
            return self._parse_if()
        if kind == "while":
            return self._parse_while()
        if kind == "do":
            return self._parse_do()
        if kind == "for":
            return self._parse_for()
        if kind == "repeat":
            return self._parse_repeat()
        if kind == "function":
            return self._parse_func_decl()
        if kind == "local":
            return self._parse_local()
        if kind == "return":
            return self._parse_return()
        if kind == "break":
            self._advance()
            return BreakStmt(line=tok.line, col=tok.col)
        if kind == "::":
            return self._parse_label()
        if kind == "goto":
            self._advance()
            name_tok = self._expect("NAME", "expected label name after 'goto'")
            return GotoStmt(line=tok.line, col=tok.col, name=str(name_tok.value))

        return self._parse_expr_stmt()

    def _parse_label(self) -> LabelStmt:
        tok = self._expect("::")
        name_tok = self._expect("NAME", "expected label name")
        self._expect("::")
        return LabelStmt(line=tok.line, col=tok.col, name=str(name_tok.value))

    def _parse_if(self) -> IfStmt:
        tok = self._expect("if")
        branches: List[Tuple[Expr, Block]] = []
        cond = self._parse_expr()
        self._expect("then")
        body = self._parse_block()
        branches.append((cond, body))

        while self._match("elseif"):
            e_cond = self._parse_expr()
            self._expect("then")
            e_body = self._parse_block()
            branches.append((e_cond, e_body))

        else_body: Optional[Block] = None
        if self._match("else"):
            else_body = self._parse_block()

        self._expect("end", "expected 'end' to close 'if'")
        return IfStmt(line=tok.line, col=tok.col, branches=branches, else_body=else_body)

    def _parse_while(self) -> WhileStmt:
        tok = self._expect("while")
        cond = self._parse_expr()
        self._expect("do")
        body = self._parse_block()
        self._expect("end", "expected 'end' to close 'while'")
        return WhileStmt(line=tok.line, col=tok.col, cond=cond, body=body)

    def _parse_do(self) -> DoStmt:
        tok = self._expect("do")
        body = self._parse_block()
        self._expect("end", "expected 'end' to close 'do'")
        return DoStmt(line=tok.line, col=tok.col, body=body)

    def _parse_repeat(self) -> RepeatStmt:
        tok = self._expect("repeat")
        body = self._parse_block()
        self._expect("until", "expected 'until' to close 'repeat'")
        cond = self._parse_expr()
        return RepeatStmt(line=tok.line, col=tok.col, body=body, cond=cond)

    def _parse_for(self) -> Stmt:
        tok = self._expect("for")
        first_name = self._expect("NAME", "expected loop variable name")
        if self._match("="):
            start = self._parse_expr()
            self._expect(",")
            limit = self._parse_expr()
            step = self._parse_expr() if self._match(",") else None
            self._expect("do")
            body = self._parse_block()
            self._expect("end", "expected 'end' to close 'for'")
            return NumericForStmt(
                line=tok.line,
                col=tok.col,
                var=str(first_name.value),
                start=start,
                limit=limit,
                step=step,
                body=body,
            )

        names = [str(first_name.value)]
        while self._match(","):
            names.append(str(self._expect("NAME").value))
        self._expect("in")
        iterators = self._parse_expr_list()
        self._expect("do")
        body = self._parse_block()
        self._expect("end", "expected 'end' to close generic 'for'")
        return GenericForStmt(
            line=tok.line,
            col=tok.col,
            names=names,
            iterators=iterators,
            body=body,
        )

    def _parse_func_decl(self) -> FuncDeclStmt:
        tok = self._expect("function")
        first = self._expect("NAME", "expected function name")
        target: Expr = NameExpr(line=first.line, col=first.col, name=str(first.value))
        while self._match("."):
            field_tok = self._expect("NAME")
            target = IndexExpr(
                line=field_tok.line,
                col=field_tok.col,
                table=target,
                key=StringLiteral(
                    line=field_tok.line,
                    col=field_tok.col,
                    value=str(field_tok.value).encode("utf-8"),
                ),
            )
        is_method = False
        if self._match(":"):
            is_method = True
            method_tok = self._expect("NAME")
            target = IndexExpr(
                line=method_tok.line,
                col=method_tok.col,
                table=target,
                key=StringLiteral(
                    line=method_tok.line,
                    col=method_tok.col,
                    value=str(method_tok.value).encode("utf-8"),
                ),
            )
        func_expr = self._parse_func_body(is_method=is_method)
        return FuncDeclStmt(line=tok.line, col=tok.col, target=target, func=func_expr)

    def _parse_local(self) -> Stmt:
        tok = self._expect("local")
        if self._match("function"):
            name_tok = self._expect("NAME")
            func_expr = self._parse_func_body(is_method=False)
            return LocalFuncStmt(
                line=tok.line,
                col=tok.col,
                name=str(name_tok.value),
                func=func_expr,
            )

        names: List[str] = []
        attribs: List[Optional[str]] = []
        while True:
            name_tok = self._expect("NAME", "expected local variable name")
            names.append(str(name_tok.value))
            attrib: Optional[str] = None
            if self._match("<"):
                attr_tok = self._expect("NAME", "expected variable attribute name")
                attrib = str(attr_tok.value)
                if attrib not in ("const", "close"):
                    raise LuaSyntaxError(f"unknown attribute '{attrib}'", attr_tok.line, attr_tok.col)
                self._expect(">")
            attribs.append(attrib)
            if not self._match(","):
                break

        values: List[Expr] = []
        if self._match("="):
            values = self._parse_expr_list()
        return LocalAssignStmt(line=tok.line, col=tok.col, names=names, values=values, attribs=attribs)

    def _parse_return(self) -> ReturnStmt:
        tok = self._expect("return")
        values: List[Expr] = []
        if not (self._check(";") or self._cur().kind in BLOCK_END_TOKENS):
            values = self._parse_expr_list()
        return ReturnStmt(line=tok.line, col=tok.col, values=values)

    def _parse_expr_stmt(self) -> Stmt:
        tok = self._cur()
        expr = self._parse_suffixed_expr()
        if self._check("=") or self._check(","):
            if not isinstance(expr, (NameExpr, IndexExpr)):
                raise LuaSyntaxError("invalid assignment target", tok.line, tok.col)
            targets: List[Expr] = [expr]
            while self._match(","):
                t_tok = self._cur()
                rhs_target = self._parse_suffixed_expr()
                if not isinstance(rhs_target, (NameExpr, IndexExpr)):
                    raise LuaSyntaxError("invalid assignment target", t_tok.line, t_tok.col)
                targets.append(rhs_target)
            self._expect("=")
            values = self._parse_expr_list()
            return AssignStmt(line=tok.line, col=tok.col, targets=targets, values=values)

        if not isinstance(expr, (CallExpr, MethodCallExpr)):
            raise LuaSyntaxError("syntax error: expected function call or assignment", tok.line, tok.col)
        return CallStmt(line=tok.line, col=tok.col, call=expr)

    def _parse_func_body(self, *, is_method: bool) -> FunctionExpr:
        tok = self._expect("(")
        params: List[str] = ["self"] if is_method else []
        has_vararg = False
        if not self._check(")"):
            while True:
                if self._match("..."):
                    has_vararg = True
                    break
                p_tok = self._expect("NAME", "expected parameter name or '...'")
                params.append(str(p_tok.value))
                if not self._match(","):
                    break
        self._expect(")")
        body = self._parse_block()
        self._expect("end", "expected 'end' to close function body")
        return FunctionExpr(
            line=tok.line,
            col=tok.col,
            params=params,
            has_vararg=has_vararg,
            body=body,
        )

    def _parse_expr_list(self) -> List[Expr]:
        exprs = [self._parse_expr()]
        while self._match(","):
            exprs.append(self._parse_expr())
        return exprs

    def _parse_expr(self, min_prec: int = 1) -> Expr:
        # Iterative precedence climbing prevents RecursionError on 500+ chained '..' or '+' ops.
        stack: List[tuple[int, Optional[Expr], Optional[Token], Optional[Token]]] = []
        cur_min = min_prec

        while True:
            tok = self._cur()
            if tok.kind in UNARY_OPS:
                self._advance()
                stack.append((cur_min, None, None, tok))
                cur_min = UNARY_PRECEDENCE
                continue
            val: Expr = self._parse_simple_expr()

            while True:
                op_tok = self._cur()
                prec = BINARY_PRECEDENCE.get(op_tok.kind)
                if prec is not None and prec[0] >= cur_min:
                    self._advance()
                    stack.append((cur_min, val, op_tok, None))
                    cur_min = prec[1]
                    break

                if not stack:
                    return val
                prev_min, prev_lhs, prev_op, prev_unary = stack.pop()
                if prev_unary is not None:
                    val = UnaryOp(
                        line=prev_unary.line,
                        col=prev_unary.col,
                        op=prev_unary.kind,
                        operand=val,
                    )
                else:
                    assert prev_op is not None and prev_lhs is not None
                    val = BinaryOp(
                        line=prev_op.line,
                        col=prev_op.col,
                        op=prev_op.kind,
                        left=prev_lhs,
                        right=val,
                    )
                cur_min = prev_min

    def _parse_simple_expr(self) -> Expr:
        tok = self._cur()
        kind = tok.kind
        if kind == "nil":
            self._advance()
            return NilLiteral(line=tok.line, col=tok.col)
        if kind == "true":
            self._advance()
            return BoolLiteral(line=tok.line, col=tok.col, value=True)
        if kind == "false":
            self._advance()
            return BoolLiteral(line=tok.line, col=tok.col, value=False)
        if kind == "NUMBER":
            self._advance()
            val, is_int = tok.value  # type: ignore[misc]
            return NumberLiteral(line=tok.line, col=tok.col, value=val, is_int=is_int)
        if kind == "STRING":
            self._advance()
            return StringLiteral(line=tok.line, col=tok.col, value=bytes(tok.value))  # type: ignore[arg-type]
        if kind == "...":
            self._advance()
            return VarArgExpr(line=tok.line, col=tok.col)
        if kind == "function":
            self._advance()
            return self._parse_func_body(is_method=False)
        if kind == "{":
            return self._parse_table_constructor()
        return self._parse_suffixed_expr()

    def _parse_primary_expr(self) -> Expr:
        tok = self._cur()
        if tok.kind == "(":
            self._advance()
            inner = self._parse_expr()
            self._expect(")")
            return ParenExpr(line=tok.line, col=tok.col, expr=inner)
        if tok.kind == "NAME":
            self._advance()
            return NameExpr(line=tok.line, col=tok.col, name=str(tok.value))
        raise LuaSyntaxError(f"unexpected symbol '{tok.kind}'", tok.line, tok.col)

    def _parse_suffixed_expr(self) -> Expr:
        expr = self._parse_primary_expr()
        while True:
            tok = self._cur()
            if tok.kind == ".":
                self._advance()
                field_tok = self._expect("NAME", "expected field name after '.'")
                expr = IndexExpr(
                    line=field_tok.line,
                    col=field_tok.col,
                    table=expr,
                    key=StringLiteral(
                        line=field_tok.line,
                        col=field_tok.col,
                        value=str(field_tok.value).encode("utf-8"),
                    ),
                )
            elif tok.kind == "[":
                self._advance()
                key = self._parse_expr()
                self._expect("]")
                expr = IndexExpr(line=tok.line, col=tok.col, table=expr, key=key)
            elif tok.kind == ":":
                self._advance()
                method_tok = self._expect("NAME", "expected method name after ':'")
                args = self._parse_call_args()
                expr = MethodCallExpr(
                    line=method_tok.line,
                    col=method_tok.col,
                    obj=expr,
                    method=str(method_tok.value),
                    args=args,
                )
            elif tok.kind in ("(", "{", "STRING"):
                args = self._parse_call_args()
                expr = CallExpr(line=tok.line, col=tok.col, func=expr, args=args)
            else:
                break
        return expr

    def _parse_call_args(self) -> List[Expr]:
        tok = self._cur()
        if tok.kind == "(":
            self._advance()
            args: List[Expr] = []
            if not self._check(")"):
                args = self._parse_expr_list()
            self._expect(")")
            return args
        if tok.kind == "{":
            return [self._parse_table_constructor()]
        if tok.kind == "STRING":
            self._advance()
            return [StringLiteral(line=tok.line, col=tok.col, value=bytes(tok.value))]  # type: ignore[arg-type]
        raise LuaSyntaxError("function arguments expected", tok.line, tok.col)

    def _parse_table_constructor(self) -> TableConstructor:
        tok = self._expect("{")
        fields: List[TableField] = []
        while not self._check("}"):
            f_tok = self._cur()
            if self._match("["):
                key = self._parse_expr()
                self._expect("]")
                self._expect("=")
                val = self._parse_expr()
                fields.append(TableField(line=f_tok.line, col=f_tok.col, key=key, value=val))
            elif f_tok.kind == "NAME" and self._peek().kind == "=":
                name_tok = self._advance()
                self._expect("=")
                val = self._parse_expr()
                fields.append(
                    TableField(
                        line=f_tok.line,
                        col=f_tok.col,
                        key=StringLiteral(
                            line=name_tok.line,
                            col=name_tok.col,
                            value=str(name_tok.value).encode("utf-8"),
                        ),
                        value=val,
                    )
                )
            else:
                val = self._parse_expr()
                fields.append(TableField(line=f_tok.line, col=f_tok.col, key=None, value=val))

            if not (self._match(",") or self._match(";")):
                break
        self._expect("}", "expected '}' to close table constructor")
        return TableConstructor(line=tok.line, col=tok.col, fields=fields)


def parse_lua(source: str) -> Block:
    """Lex and parse a Lua source string into an AST Block."""
    tokens = LuaLexer(source).tokenize()
    return LuaParser(tokens).parse()
