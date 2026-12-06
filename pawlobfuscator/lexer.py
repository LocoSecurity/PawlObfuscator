"""Full Lua lexer supporting Lua 5.1 through 5.4 syntax."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple


KEYWORDS = frozenset(
    {
        "and",
        "break",
        "do",
        "else",
        "elseif",
        "end",
        "false",
        "for",
        "function",
        "goto",
        "if",
        "in",
        "local",
        "nil",
        "not",
        "or",
        "repeat",
        "return",
        "then",
        "true",
        "until",
        "while",
    }
)

_HEX_CHARS = frozenset("0123456789abcdefABCDEF")


def _is_ascii_digit(ch: str) -> bool:
    return "0" <= ch <= "9"


def _is_ascii_ident_start(ch: str) -> bool:
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ch == "_"


def _is_ascii_ident_cont(ch: str) -> bool:
    return _is_ascii_ident_start(ch) or _is_ascii_digit(ch)


def _encode_lua_utf8(cp: int) -> bytes:
    """Encode a Lua \\u{...} code point (0 .. 0x7FFFFFFF) to UTF-8 bytes."""
    if cp < 0x80:
        return bytes((cp,))
    if cp < 0x800:
        return bytes((0xC0 | (cp >> 6), 0x80 | (cp & 0x3F)))
    if cp < 0x10000:
        return bytes((0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F)))
    if cp < 0x200000:
        return bytes(
            (
                0xF0 | (cp >> 18),
                0x80 | ((cp >> 12) & 0x3F),
                0x80 | ((cp >> 6) & 0x3F),
                0x80 | (cp & 0x3F),
            )
        )
    if cp < 0x4000000:
        return bytes(
            (
                0xF8 | (cp >> 24),
                0x80 | ((cp >> 18) & 0x3F),
                0x80 | ((cp >> 12) & 0x3F),
                0x80 | ((cp >> 6) & 0x3F),
                0x80 | (cp & 0x3F),
            )
        )
    return bytes(
        (
            0xFC | (cp >> 30),
            0x80 | ((cp >> 24) & 0x3F),
            0x80 | ((cp >> 18) & 0x3F),
            0x80 | ((cp >> 12) & 0x3F),
            0x80 | ((cp >> 6) & 0x3F),
            0x80 | (cp & 0x3F),
        )
    )


class LuaSyntaxError(SyntaxError):
    """Syntax error raised by the PawlObfuscator lexer or parser."""

    def __init__(self, message: str, line: int, col: int) -> None:
        super().__init__(f"Line {line}:{col}: {message}")
        self.line = line
        self.col = col


@dataclass(frozen=True)
class Token:
    kind: str
    value: object
    line: int
    col: int


class LuaLexer:
    """Single-pass Lua lexer producing typed Token instances."""

    def __init__(self, source: str) -> None:
        if source.startswith("\ufeff"):
            source = source[1:]
        self.src = source
        self.n = len(source)
        self.pos = 0
        self.line = 1
        self.col = 1

    def _peek(self, offset: int = 0) -> str:
        idx = self.pos + offset
        if idx < self.n:
            return self.src[idx]
        return ""

    def _advance(self, count: int = 1) -> str:
        out = self.src[self.pos : self.pos + count]
        for ch in out:
            if ch == "\n":
                self.line += 1
                self.col = 1
            else:
                self.col += 1
        self.pos += count
        return out

    def _match_long_bracket_open(self) -> int | None:
        """If current position starts `[=*[` return number of `=`, else None."""
        if self._peek(0) != "[":
            return None
        eq = 0
        while self._peek(1 + eq) == "=":
            eq += 1
        if self._peek(1 + eq) == "[":
            return eq
        return None

    def _read_long_string(self, eq: int, start_line: int, start_col: int) -> str:
        self._advance(eq + 2)
        if self._peek() == "\r" and self._peek(1) == "\n":
            self._advance(2)
        elif self._peek() in ("\n", "\r"):
            self._advance(1)

        buf: List[str] = []
        closing = "]" + ("=" * eq) + "]"
        clen = len(closing)
        while self.pos < self.n:
            if self.src.startswith(closing, self.pos):
                self._advance(clen)
                return "".join(buf)
            ch = self._advance(1)
            if ch == "\r":
                if self._peek() == "\n":
                    self._advance(1)
                buf.append("\n")
            else:
                buf.append(ch)
        raise LuaSyntaxError("unfinished long string or comment", start_line, start_col)

    def _read_short_string(self, quote: str, start_line: int, start_col: int) -> bytes:
        self._advance(1)
        out = bytearray()
        while self.pos < self.n:
            ch = self._peek()
            if ch == quote:
                self._advance(1)
                return bytes(out)
            if ch in ("\n", "\r"):
                raise LuaSyntaxError("unfinished string", self.line, self.col)
            if ch != "\\":
                self._advance(1)
                out.extend(ch.encode("utf-8"))
                continue

            self._advance(1)
            esc = self._peek()
            if not esc:
                raise LuaSyntaxError("unfinished escape sequence", self.line, self.col)
            simple = {
                "a": 7,
                "b": 8,
                "f": 12,
                "n": 10,
                "r": 13,
                "t": 9,
                "v": 11,
                "\\": 92,
                '"': 34,
                "'": 39,
            }
            if esc in simple:
                self._advance(1)
                out.append(simple[esc])
            elif esc == "\r":
                self._advance(1)
                if self._peek() == "\n":
                    self._advance(1)
                out.append(10)
            elif esc == "\n":
                self._advance(1)
                out.append(10)
            elif esc == "z":
                self._advance(1)
                while self.pos < self.n and self._peek() in " \t\r\n\f\v":
                    self._advance(1)
            elif esc == "x":
                self._advance(1)
                h1, h2 = self._peek(0), self._peek(1)
                if not (h1 and h2 and h1 in _HEX_CHARS and h2 in _HEX_CHARS):
                    raise LuaSyntaxError("hexadecimal digit expected", self.line, self.col)
                self._advance(2)
                out.append(int(h1 + h2, 16))
            elif esc == "u":
                self._advance(1)
                if self._peek() != "{":
                    raise LuaSyntaxError("missing '{' in \\u escape", self.line, self.col)
                self._advance(1)
                hex_digits: List[str] = []
                while self.pos < self.n and self._peek() in _HEX_CHARS:
                    hex_digits.append(self._advance(1))
                if self._peek() != "}" or not hex_digits:
                    raise LuaSyntaxError("invalid \\u{...} escape", self.line, self.col)
                self._advance(1)
                cp = int("".join(hex_digits), 16)
                if cp > 0x7FFFFFFF:
                    raise LuaSyntaxError("UTF-8 value too large", self.line, self.col)
                out.extend(_encode_lua_utf8(cp))
            elif _is_ascii_digit(esc):
                digits: List[str] = []
                for _ in range(3):
                    if _is_ascii_digit(self._peek()):
                        digits.append(self._advance(1))
                    else:
                        break
                val = int("".join(digits), 10)
                if val > 255:
                    raise LuaSyntaxError("decimal escape too large", self.line, self.col)
                out.append(val)
            else:
                raise LuaSyntaxError(f"invalid escape sequence '\\{esc}'", self.line, self.col)

        raise LuaSyntaxError("unfinished string", start_line, start_col)

    def _read_number(self, start_line: int, start_col: int) -> Tuple[int | float, bool]:
        start = self.pos
        is_float = False
        if self._peek() == "0" and self._peek(1) in ("x", "X"):
            self._advance(2)
            has_digits = False
            while self._peek() in _HEX_CHARS:
                self._advance(1)
                has_digits = True
            if self._peek() == "." and self._peek(1) != ".":
                is_float = True
                self._advance(1)
                while self._peek() in _HEX_CHARS:
                    self._advance(1)
                    has_digits = True
            if self._peek() in ("p", "P"):
                is_float = True
                self._advance(1)
                if self._peek() in ("+", "-"):
                    self._advance(1)
                exp_digits = False
                while _is_ascii_digit(self._peek()):
                    self._advance(1)
                    exp_digits = True
                if not exp_digits:
                    raise LuaSyntaxError("malformed hex float exponent", start_line, start_col)
            if not has_digits:
                raise LuaSyntaxError("malformed hex number", start_line, start_col)
            if _is_ascii_ident_start(self._peek()):
                raise LuaSyntaxError("malformed number", start_line, start_col)
            raw = self.src[start : self.pos]
            if is_float:
                try:
                    return float.fromhex(raw), False
                except OverflowError:
                    return float("inf"), False
            ival = int(raw, 16)
            # Lua 5.3+ treats unsigned 64-bit hex literals modulo 2^64 as signed 64-bit ints
            if ival > (1 << 63) - 1:
                ival = ((ival + (1 << 63)) % (1 << 64)) - (1 << 63)
            return ival, True

        while _is_ascii_digit(self._peek()):
            self._advance(1)
        if self._peek() == "." and self._peek(1) != ".":
            is_float = True
            self._advance(1)
            while _is_ascii_digit(self._peek()):
                self._advance(1)
        if self._peek() in ("e", "E"):
            is_float = True
            self._advance(1)
            if self._peek() in ("+", "-"):
                self._advance(1)
            if not _is_ascii_digit(self._peek()):
                raise LuaSyntaxError("malformed number exponent", start_line, start_col)
            while _is_ascii_digit(self._peek()):
                self._advance(1)
        if _is_ascii_ident_start(self._peek()):
            raise LuaSyntaxError("malformed number", start_line, start_col)
        raw = self.src[start : self.pos]
        if is_float:
            return float(raw), False
        ival = int(raw, 10)
        # Decimal integer overflowing signed 64-bit range becomes float in Lua 5.3+
        if ival > (1 << 63) - 1:
            return float(ival), False
        return ival, True

    def tokenize(self) -> List[Token]:
        tokens: List[Token] = []

        if self.src.startswith("#!"):
            while self.pos < self.n and self._peek() != "\n":
                self._advance(1)

        while self.pos < self.n:
            ch = self._peek()

            if ch in " \t\r\n\f\v":
                self._advance(1)
                continue

            line, col = self.line, self.col

            if ch == "-" and self._peek(1) == "-":
                self._advance(2)
                eq = self._match_long_bracket_open()
                if eq is not None:
                    self._read_long_string(eq, line, col)
                else:
                    while self.pos < self.n and self._peek() not in ("\n", "\r"):
                        self._advance(1)
                continue

            if ch == "[":
                eq = self._match_long_bracket_open()
                if eq is not None:
                    text = self._read_long_string(eq, line, col)
                    tokens.append(Token("STRING", text.encode("utf-8"), line, col))
                    continue

            if ch in ('"', "'"):
                raw_bytes = self._read_short_string(ch, line, col)
                tokens.append(Token("STRING", raw_bytes, line, col))
                continue

            if _is_ascii_digit(ch) or (ch == "." and _is_ascii_digit(self._peek(1))):
                val, is_int = self._read_number(line, col)
                tokens.append(Token("NUMBER", (val, is_int), line, col))
                continue

            if _is_ascii_ident_start(ch):
                start = self.pos
                while self.pos < self.n and _is_ascii_ident_cont(self._peek()):
                    self._advance(1)
                ident = self.src[start : self.pos]
                if ident in KEYWORDS:
                    tokens.append(Token(ident, ident, line, col))
                else:
                    tokens.append(Token("NAME", ident, line, col))
                continue

            if self.src.startswith("...", self.pos):
                self._advance(3)
                tokens.append(Token("...", "...", line, col))
                continue

            two = self.src[self.pos : self.pos + 2]
            if two in ("..", "==", "~=", "<=", ">=", "//", "<<", ">>", "::"):
                self._advance(2)
                tokens.append(Token(two, two, line, col))
                continue

            if ch in "+-*/%^#&~|<>=(){}[];:,.":
                self._advance(1)
                tokens.append(Token(ch, ch, line, col))
                continue

            raise LuaSyntaxError(f"unexpected character {ch!r}", line, col)

        tokens.append(Token("EOF", "", self.line, self.col))
        return tokens
