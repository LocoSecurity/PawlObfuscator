"""Reusable dark-graphite workbench widgets and visualizations for PawlObfuscator Studio."""

from __future__ import annotations

from bisect import bisect_right
from collections import deque
import re
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from .ir import FunctionProto, KernelImage, TermBranch, TermJump, TermReturn, TermTailCall

# Calibrated neutral carbon/graphite palette (replaces generic neon-slate themes)
THEME: Dict[str, str] = {
    "bg_deep": "#101114",
    "bg_panel": "#16181D",
    "bg_header": "#191C22",
    "bg_elevated": "#1E2129",
    "bg_hover": "#262A34",
    "bg_active": "#2D323E",
    "bg_cur_line": "#171A21",
    "bg_selection": "#263B59",
    "border": "#262A34",
    "border_strong": "#373D4C",
    "text": "#E6E8EE",
    "text_dim": "#9CA3B0",
    "text_muted": "#626877",
    "accent": "#3B82F6",
    "accent_hover": "#5392FA",
    "accent_tint": "#1B283E",
    "accent_border": "#2E4E80",
    "ok": "#34D399",
    "warn": "#F59E0B",
    "err": "#F87171",
    # Lua syntax palette (One Dark / Zed balanced contrast)
    "syn_kw": "#C678DD",
    "syn_fn": "#E5C07B",
    "syn_lib": "#56B6C2",
    "syn_str": "#98C379",
    "syn_num": "#D19A66",
    "syn_com": "#5C6370",
    "syn_op": "#8A92A3",
}

_LUA_KEYWORDS = {
    "and", "break", "do", "else", "elseif", "end", "false", "for",
    "function", "goto", "if", "in", "local", "nil", "not", "or",
    "repeat", "return", "then", "true", "until", "while",
}

_LUA_BUILTINS = {
    "_ENV", "_G", "_VERSION", "assert", "bit", "bit32", "collectgarbage",
    "coroutine", "debug", "dofile", "error", "getfenv", "getmetatable",
    "io", "ipairs", "load", "loadfile", "loadstring", "math", "next",
    "os", "package", "pairs", "pcall", "print", "rawequal", "rawget",
    "rawlen", "rawset", "require", "select", "setfenv", "setmetatable",
    "string", "table", "tonumber", "tostring", "type", "unpack",
    "utf8", "xpcall",
}

_SYN_PATTERN = re.compile(
    r"(?P<longcom>--\[(?P<lceq>=*)\[[\s\S]*?\](?P=lceq)\])"
    r"|(?P<comment>--[^\n]*)"
    r"|(?P<longstr>\[(?P<lseq>=*)\[[\s\S]*?\](?P=lseq)\])"
    r"|(?P<dqstr>\"(?:\\[\s\S]|[^\"\\\n])*\")"
    r"|(?P<sqstr>'(?:\\[\s\S]|[^'\\\n])*')"
    r"|(?P<hexnum>0[xX][0-9a-fA-F]+(?:\.[0-9a-fA-F]+)?(?:[pP][+-]?\d+)?)"
    r"|(?P<num>\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)"
    r"|(?P<ident>\b[A-Za-z_][A-Za-z0-9_]*\b)"
    r"|(?P<op>[=<>~+\-*/%^#&|]+|::|\.\.\.|\.\.)"
)


def pick_font_family(candidates: Iterable[str], fallback: str) -> str:
    """Pick the first installed font family from candidates."""
    try:
        installed = {f.lower(): f for f in tkfont.families()}
    except Exception:
        return fallback
    for cand in candidates:
        match = installed.get(cand.lower())
        if match:
            return match
    return fallback


def format_byte_size(num_bytes: int) -> str:
    """Format byte counts concisely (B / KB / MB)."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024.0:.1f} KB"
    return f"{num_bytes / (1024.0 * 1024.0):.2f} MB"


class DarkScrollbar(tk.Canvas):
    """Minimal flat 8px scrollbar rendered cleanly on Canvas (avoids gray Win32 chrome)."""

    def __init__(
        self,
        parent: tk.Misc,
        orient: str = "vertical",
        command: Optional[Callable[..., None]] = None,
        bg: str = THEME["bg_deep"],
    ) -> None:
        size = 9
        kwargs: Dict[str, object] = {
            "bg": bg,
            "bd": 0,
            "highlightthickness": 0,
            "width": size if orient == "vertical" else 10,
            "height": size if orient == "horizontal" else 10,
        }
        super().__init__(parent, **kwargs)
        self._orient = orient
        self._command = command
        self._first = 0.0
        self._last = 1.0
        self._hover = False
        self._dragging = False
        self._drag_anchor = 0
        self._drag_start_first = 0.0

        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, first: object, last: object) -> None:
        try:
            self._first = max(0.0, min(1.0, float(first)))
            self._last = max(self._first, min(1.0, float(last)))
        except (TypeError, ValueError):
            self._first, self._last = 0.0, 1.0
        self._redraw()

    def _on_enter(self, _e: tk.Event) -> None:
        self._hover = True
        self._redraw()

    def _on_leave(self, _e: tk.Event) -> None:
        self._hover = False
        self._redraw()

    def _on_press(self, event: tk.Event) -> None:
        if self._last - self._first >= 0.999 or not self._command:
            return
        span = max(1, self.winfo_height() if self._orient == "vertical" else self.winfo_width())
        coord = event.y if self._orient == "vertical" else event.x
        t0, t1 = self._first * span, self._last * span
        if t0 <= coord <= t1:
            self._dragging = True
            self._drag_anchor = coord
            self._drag_start_first = self._first
        else:
            frac = max(0.0, min(1.0, (coord - (t1 - t0) / 2.0) / span))
            self._command("moveto", f"{frac:.6f}")

    def _on_drag(self, event: tk.Event) -> None:
        if not self._dragging or not self._command:
            return
        span = max(1, self.winfo_height() if self._orient == "vertical" else self.winfo_width())
        coord = event.y if self._orient == "vertical" else event.x
        delta = (coord - self._drag_anchor) / span
        max_first = max(0.0, 1.0 - (self._last - self._first))
        new_first = max(0.0, min(max_first, self._drag_start_first + delta))
        self._command("moveto", f"{new_first:.6f}")

    def _on_release(self, _e: tk.Event) -> None:
        self._dragging = False
        self._redraw()

    def _redraw(self) -> None:
        self.delete("all")
        w = max(1, self.winfo_width())
        h = max(1, self.winfo_height())
        if self._last - self._first >= 0.999:
            return
        color = "#4B5263" if (self._hover or self._dragging) else "#2C313D"
        if self._orient == "vertical":
            y0 = int(self._first * h)
            y1 = max(y0 + 18, int(self._last * h))
            if y1 > h:
                y0 = max(0, h - (y1 - y0))
                y1 = h
            self.create_rectangle(2, y0 + 1, w - 2, y1 - 1, fill=color, outline="")
        else:
            x0 = int(self._first * w)
            x1 = max(x0 + 18, int(self._last * w))
            if x1 > w:
                x0 = max(0, w - (x1 - x0))
                x1 = w
            self.create_rectangle(x0 + 1, 2, x1 - 1, h - 2, fill=color, outline="")


class FlatButton(tk.Label):
    """Crisp flat button with hover feedback and optional border/accent fill."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Optional[Callable[[], None]] = None,
        *,
        accent: bool = False,
        font: Optional[Tuple[object, ...]] = None,
        padx: int = 11,
        pady: int = 5,
        bg: Optional[str] = None,
        fg: Optional[str] = None,
    ) -> None:
        self._command = command
        self._disabled = False
        self._base_bg = bg or (THEME["accent"] if accent else THEME["bg_elevated"])
        self._hover_bg = THEME["accent_hover"] if accent else THEME["bg_hover"]
        self._fg = fg or ("#FFFFFF" if accent else THEME["text"])
        self._border_idle = THEME["accent"] if accent else THEME["border"]
        self._border_hover = THEME["accent_hover"] if accent else THEME["border_strong"]
        super().__init__(
            parent,
            text=text,
            font=font,
            bg=self._base_bg,
            fg=self._fg,
            padx=padx,
            pady=pady,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=self._border_idle,
        )
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)

    def set_enabled(self, enabled: bool, text: Optional[str] = None) -> None:
        self._disabled = not enabled
        if text is not None:
            self.configure(text=text)
        if enabled:
            self.configure(bg=self._base_bg, fg=self._fg, cursor="hand2")
        else:
            self.configure(bg=THEME["bg_elevated"], fg=THEME["text_muted"], cursor="")

    def _on_enter(self, _e: tk.Event) -> None:
        if not self._disabled:
            self.configure(bg=self._hover_bg, highlightbackground=self._border_hover)

    def _on_leave(self, _e: tk.Event) -> None:
        if not self._disabled:
            self.configure(bg=self._base_bg, highlightbackground=self._border_idle)

    def _on_press(self, _e: tk.Event) -> None:
        if not self._disabled and self._command:
            self._command()


class SegmentedBar(tk.Frame):
    """Quiet dark segmented control for switching presets or prototype views."""

    def __init__(
        self,
        parent: tk.Misc,
        items: List[str],
        initial: str,
        command: Callable[[str], None],
        font: Tuple[object, ...],
    ) -> None:
        super().__init__(
            parent,
            bg=THEME["bg_deep"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
            padx=2,
            pady=2,
        )
        self._command = command
        self._selected = initial
        self._labels: Dict[str, tk.Label] = {}
        for idx, item in enumerate(items):
            self.grid_columnconfigure(idx, weight=1, uniform="seg")
            lbl = tk.Label(
                self,
                text=item,
                font=font,
                pady=5,
                cursor="hand2",
                bd=0,
            )
            lbl.grid(row=0, column=idx, sticky="ew", padx=1)
            lbl.bind("<ButtonPress-1>", lambda _e, val=item: self.select(val, notify=True))
            lbl.bind("<Enter>", lambda _e, val=item: self._on_hover(val, True))
            lbl.bind("<Leave>", lambda _e, val=item: self._on_hover(val, False))
            self._labels[item] = lbl
        self._sync_styles()

    def select(self, value: str, *, notify: bool = False) -> None:
        if value not in self._labels:
            return
        self._selected = value
        self._sync_styles()
        if notify:
            self._command(value)

    def _on_hover(self, item: str, inside: bool) -> None:
        if item == self._selected:
            return
        self._labels[item].configure(
            bg=THEME["bg_elevated"] if inside else THEME["bg_deep"],
            fg=THEME["text"] if inside else THEME["text_dim"],
        )

    def _sync_styles(self) -> None:
        for item, lbl in self._labels.items():
            if item == self._selected:
                lbl.configure(bg=THEME["bg_active"], fg=THEME["text"])
            else:
                lbl.configure(bg=THEME["bg_deep"], fg=THEME["text_dim"])


class ToggleRow(tk.Frame):
    """Crisp IDE checklist row with vector checkbox indicator and secondary caption."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        subtitle: str,
        variable: tk.BooleanVar,
        ui_font: Tuple[object, ...],
        sub_font: Tuple[object, ...],
        on_change: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(parent, bg=THEME["bg_panel"], cursor="hand2", pady=2, padx=6)
        self._var = variable
        self._on_change = on_change
        self.grid_columnconfigure(1, weight=1)

        self._box = tk.Canvas(
            self,
            width=16,
            height=16,
            bg=THEME["bg_panel"],
            bd=0,
            highlightthickness=0,
        )
        self._box.grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, 8), pady=(2, 0))

        self._title_lbl = tk.Label(
            self,
            text=title,
            font=ui_font,
            bg=THEME["bg_panel"],
            fg=THEME["text"],
            anchor="w",
        )
        self._title_lbl.grid(row=0, column=1, sticky="ew")

        self._sub_lbl = tk.Label(
            self,
            text=subtitle,
            font=sub_font,
            bg=THEME["bg_panel"],
            fg=THEME["text_muted"],
            anchor="w",
        )
        self._sub_lbl.grid(row=1, column=1, sticky="ew")

        for widget in (self, self._box, self._title_lbl, self._sub_lbl):
            widget.bind("<ButtonPress-1>", self._toggle)
            widget.bind("<Enter>", lambda _e: self._set_bg(THEME["bg_header"]))
            widget.bind("<Leave>", lambda _e: self._set_bg(THEME["bg_panel"]))

        self._var.trace_add("write", lambda *_args: self._draw_box())
        self._draw_box()

    def _set_bg(self, color: str) -> None:
        self.configure(bg=color)
        self._box.configure(bg=color)
        self._title_lbl.configure(bg=color)
        self._sub_lbl.configure(bg=color)

    def _toggle(self, _e: tk.Event) -> None:
        self._var.set(not self._var.get())
        if self._on_change:
            self._on_change()

    def _draw_box(self) -> None:
        self._box.delete("all")
        if self._var.get():
            self._box.create_rectangle(
                1, 1, 14, 14,
                fill=THEME["accent"],
                outline=THEME["accent_hover"],
                width=1,
            )
            self._box.create_line(
                4, 8, 7, 11, 12, 4,
                fill="#FFFFFF",
                width=1.8,
                capstyle="round",
                joinstyle="round",
            )
        else:
            self._box.create_rectangle(
                1, 1, 14, 14,
                fill=THEME["bg_deep"],
                outline=THEME["border_strong"],
                width=1,
            )


class TuningStepper(tk.Frame):
    """Compact inline integer stepper (- val +) for kernel tuning constants."""

    def __init__(
        self,
        parent: tk.Misc,
        label: str,
        variable: tk.IntVar,
        minimum: int,
        maximum: int,
        unit: str,
        ui_font: Tuple[object, ...],
        mono_font: Tuple[object, ...],
    ) -> None:
        super().__init__(parent, bg=THEME["bg_panel"], pady=2)
        self._var = variable
        self._min = minimum
        self._max = maximum
        self._unit = unit
        self.grid_columnconfigure(0, weight=1)

        tk.Label(
            self,
            text=label,
            font=ui_font,
            bg=THEME["bg_panel"],
            fg=THEME["text_dim"],
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctrl = tk.Frame(
            self,
            bg=THEME["bg_deep"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        ctrl.grid(row=0, column=1, sticky="e")

        minus = tk.Label(
            ctrl,
            text="-",
            font=mono_font,
            bg=THEME["bg_deep"],
            fg=THEME["text_dim"],
            width=2,
            cursor="hand2",
        )
        minus.pack(side="left")
        minus.bind("<ButtonPress-1>", lambda _e: self._step(-1))

        self._val_lbl = tk.Label(
            ctrl,
            text="",
            font=mono_font,
            bg=THEME["bg_deep"],
            fg=THEME["text"],
            width=7,
            anchor="center",
        )
        self._val_lbl.pack(side="left")

        plus = tk.Label(
            ctrl,
            text="+",
            font=mono_font,
            bg=THEME["bg_deep"],
            fg=THEME["text_dim"],
            width=2,
            cursor="hand2",
        )
        plus.pack(side="left")
        plus.bind("<ButtonPress-1>", lambda _e: self._step(1))

        for btn in (minus, plus):
            btn.bind("<Enter>", lambda _e, w=btn: w.configure(bg=THEME["bg_elevated"], fg=THEME["text"]))
            btn.bind("<Leave>", lambda _e, w=btn: w.configure(bg=THEME["bg_deep"], fg=THEME["text_dim"]))

        self._var.trace_add("write", lambda *_a: self._refresh())
        self._refresh()

    def _step(self, delta: int) -> None:
        cur = self._var.get()
        nxt = max(self._min, min(self._max, cur + delta))
        if nxt != cur:
            self._var.set(nxt)

    def _refresh(self) -> None:
        try:
            v = self._var.get()
        except tk.TclError:
            return
        self._val_lbl.configure(text=f"{v} {self._unit}".strip())


class LuaCodePane(tk.Frame):
    """Line-numbered Lua editor/viewer with syntax highlighting and smooth scrollbars."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        badge: str,
        *,
        code_font: Tuple[object, ...],
        ui_font: Tuple[object, ...],
        small_font: Tuple[object, ...],
        editable: bool = True,
        default_wrap: str = "none",
        on_cursor: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        super().__init__(parent, bg=THEME["bg_deep"])
        self._editable = editable
        self._code_font = code_font
        self._on_cursor = on_cursor
        self._hl_after_id: Optional[str] = None
        self._meta_after_id: Optional[str] = None
        self._gutter_after_id: Optional[str] = None
        self._curline_line: Optional[str] = None
        self._hl_end_idx: str = "1.0"
        self._full_text: str = ""
        self._wrap_mode = tk.StringVar(value=default_wrap)

        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # Clean 30px pane header
        self.header = tk.Frame(self, bg=THEME["bg_header"], height=30)
        self.header.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.header.grid_propagate(False)

        tk.Frame(self, height=1, bg=THEME["border"]).grid(row=1, column=0, columnspan=3, sticky="ew")

        self._title_lbl = tk.Label(
            self.header,
            text=title,
            font=ui_font,
            bg=THEME["bg_header"],
            fg=THEME["text"],
            padx=10,
        )
        self._title_lbl.pack(side="left", fill="y")

        self._badge_lbl = tk.Label(
            self.header,
            text=badge,
            font=small_font,
            bg=THEME["bg_elevated"],
            fg=THEME["text_dim"],
            padx=6,
            pady=1,
        )
        self._badge_lbl.pack(side="left", pady=6)

        self._header_right = tk.Frame(self.header, bg=THEME["bg_header"])
        self._header_right.pack(side="right", fill="y", padx=6)

        self._meta_lbl = tk.Label(
            self._header_right,
            text="0 lines · 0 B",
            font=small_font,
            bg=THEME["bg_header"],
            fg=THEME["text_muted"],
            padx=6,
        )
        self._meta_lbl.pack(side="left")

        # Line-number gutter
        self._gutter = tk.Canvas(
            self,
            width=46,
            bg="#121418",
            bd=0,
            highlightthickness=0,
        )
        self._gutter.grid(row=2, column=0, sticky="ns")

        # Code Text widget
        self.text = tk.Text(
            self,
            bg=THEME["bg_deep"],
            fg=THEME["text"],
            insertbackground="#F3F4F6",
            selectbackground=THEME["bg_selection"],
            selectforeground=THEME["text"],
            font=code_font,
            bd=0,
            highlightthickness=0,
            padx=10,
            pady=8,
            wrap=default_wrap,
            undo=editable,
            maxundo=200,
            tabs=("28",),
        )
        self.text.grid(row=2, column=1, sticky="nsew")

        self._vscroll = DarkScrollbar(self, orient="vertical", command=self._on_vscroll, bg=THEME["bg_deep"])
        self._vscroll.grid(row=2, column=2, sticky="ns")

        self._hscroll = DarkScrollbar(self, orient="horizontal", command=self.text.xview, bg=THEME["bg_deep"])
        self._hscroll.grid(row=3, column=1, sticky="ew")

        self.text.configure(
            yscrollcommand=self._on_text_yview,
            xscrollcommand=self._hscroll.set,
        )

        # Configure Lua syntax tags
        bold_font = (code_font[0], code_font[1], "bold")
        italic_font = (code_font[0], code_font[1], "italic")
        self.text.tag_configure("curline", background=THEME["bg_cur_line"])
        self.text.tag_configure("kw", foreground=THEME["syn_kw"], font=bold_font)
        self.text.tag_configure("fn", foreground=THEME["syn_fn"])
        self.text.tag_configure("lib", foreground=THEME["syn_lib"])
        self.text.tag_configure("str", foreground=THEME["syn_str"])
        self.text.tag_configure("num", foreground=THEME["syn_num"])
        self.text.tag_configure("com", foreground=THEME["syn_com"], font=italic_font)
        self.text.tag_configure("op", foreground=THEME["syn_op"])
        self.text.tag_lower("curline")

        if not editable:
            self.text.bind("<Key>", self._readonly_key_filter)
        else:
            self.text.bind("<Tab>", self._insert_spaces)

        self.text.bind("<KeyRelease>", self._on_content_event)
        self.text.bind("<ButtonRelease-1>", self._on_cursor_event)
        self.text.bind("<Configure>", lambda _e: self._schedule_gutter())

    def add_header_button(self, text: str, command: Callable[[], None], small_font: Tuple[object, ...]) -> FlatButton:
        btn = FlatButton(
            self._header_right,
            text=text,
            command=command,
            font=small_font,
            padx=8,
            pady=2,
            bg=THEME["bg_elevated"],
        )
        btn.pack(side="left", padx=(4, 0), pady=4)
        return btn

    def set_title(self, title: str, badge: Optional[str] = None) -> None:
        self._title_lbl.configure(text=title)
        if badge is not None:
            self._badge_lbl.configure(text=badge)

    def toggle_wrap(self) -> str:
        nxt = "word" if self._wrap_mode.get() == "none" else "none"
        self._wrap_mode.set(nxt)
        self.text.configure(wrap=nxt)
        self._schedule_gutter()
        return nxt

    def get_text(self) -> str:
        return self.text.get("1.0", "end-1c")

    def get_full_text(self) -> str:
        return self._full_text if not self._editable else self.get_text()

    def set_text(self, content: str) -> None:
        self._full_text = "" if self._editable else content
        if self._editable:
            self.text.configure(undo=False)
        try:
            self.text.delete("1.0", "end")
            if len(content) > 8000 and "\n" not in content[:8000] and self._wrap_mode.get() == "none":
                self._wrap_mode.set("char")
                self.text.configure(wrap="char")
            if content:
                self.text.insert("1.0", content)
            self.text.edit_reset()
        finally:
            if self._editable:
                self.text.configure(undo=True)
        self.text.mark_set("insert", "1.0")
        self.text.see("1.0")
        nbytes = len(content) if content.isascii() else len(content.encode("utf-8"))
        nlines = content.count("\n") + (1 if content else 0)
        self._meta_lbl.configure(text=f"{nlines} ln · {format_byte_size(nbytes)}")
        self._highlight_syntax()
        self._draw_gutter()

    def set_output_code(self, full_code: str) -> None:
        """Display large or minified Lua output smoothly while preserving exact full text for export."""
        self._full_text = ""
        self._full_text = full_code
        full_bytes = len(full_code) if full_code.isascii() else len(full_code.encode("utf-8"))
        full_lines = full_code.count("\n") + (1 if full_code else 0)

        head = full_code[:20000]
        wrapped_lines: List[str] = []
        for raw_ln in head.splitlines():
            if len(raw_ln) > 140:
                for pos in range(0, len(raw_ln), 140):
                    wrapped_lines.append(raw_ln[pos : pos + 140])
            else:
                wrapped_lines.append(raw_ln)
        preview = "\n".join(wrapped_lines)
        if len(full_code) > 20000:
            preview += (
                f"\n\n-- [Showing 20.0 KB preview of {format_byte_size(full_bytes)} — "
                f"'Copy Output' and 'Save .lua' export the full kernel.]"
            )

        self.text.delete("1.0", "end")
        if preview:
            self.text.insert("1.0", preview)
        self.text.edit_reset()
        self.text.mark_set("insert", "1.0")
        self.text.see("1.0")
        self._meta_lbl.configure(text=f"{full_lines} ln · {format_byte_size(full_bytes)}")
        self._highlight_syntax()
        self._draw_gutter()

    def _readonly_key_filter(self, event: tk.Event) -> Optional[str]:
        # Allow copy/select/navigation shortcuts on read-only pane, block edits
        ctrl = (event.state & 0x4) != 0
        if ctrl and event.keysym.lower() in {"c", "a"}:
            return None
        if event.keysym in {
            "Up", "Down", "Left", "Right", "Prior", "Next", "Home", "End",
        }:
            return None
        return "break"

    def _insert_spaces(self, _e: tk.Event) -> str:
        self.text.insert("insert", "  ")
        self._on_content_event()
        return "break"

    def _on_vscroll(self, *args: object) -> None:
        self.text.yview(*args)
        self._draw_gutter()

    def _on_text_yview(self, first: str, last: str) -> None:
        self._vscroll.set(first, last)
        self._schedule_gutter()

    def _on_content_event(self, _e: Optional[tk.Event] = None) -> None:
        self._highlight_cur_line()
        self._schedule_gutter()
        if self._meta_after_id is not None:
            self.after_cancel(self._meta_after_id)
        self._meta_after_id = self.after(180, self._refresh_meta)
        if self._hl_after_id is not None:
            self.after_cancel(self._hl_after_id)
        self._hl_after_id = self.after(80, self._highlight_syntax)

    def _on_cursor_event(self, _e: Optional[tk.Event] = None) -> None:
        self._highlight_cur_line()
        self._schedule_gutter()

    def _refresh_meta(self) -> None:
        self._meta_after_id = None
        if self.text.compare("1.0", "==", "end-1c"):
            self._meta_lbl.configure(text="0 ln · 0 B")
            return
        nlines = int(self.text.index("end-1c").split(".")[0])
        raw = self.get_text()
        nbytes = len(raw) if raw.isascii() else len(raw.encode("utf-8"))
        self._meta_lbl.configure(text=f"{nlines} ln · {format_byte_size(nbytes)}")

    def _highlight_cur_line(self) -> None:
        if self._curline_line is not None:
            self.text.tag_remove("curline", f"{self._curline_line}.0", f"{self._curline_line}.end+1c")
        idx = self.text.index("insert")
        line_str, col_str = idx.split(".")
        self._curline_line = line_str
        if self._editable:
            self.text.tag_add("curline", f"{line_str}.0", f"{line_str}.end+1c")
        if self._on_cursor:
            self._on_cursor(int(line_str), int(col_str) + 1)

    def _schedule_gutter(self) -> None:
        if self._gutter_after_id is not None:
            self.after_cancel(self._gutter_after_id)
        self._gutter_after_id = self.after_idle(self._draw_gutter)

    def _draw_gutter(self) -> None:
        self._gutter_after_id = None
        self._gutter.delete("all")
        cur_line = self.text.index("insert").split(".")[0]
        i = self.text.index("@0,0")
        gutter_h = max(1, self._gutter.winfo_height())
        w = max(40, self._gutter.winfo_width())
        self._gutter.create_line(w - 1, 0, w - 1, gutter_h, fill=THEME["border"])

        while True:
            dline = self.text.dlineinfo(i)
            if dline is None:
                break
            y = dline[1]
            linenum = i.split(".")[0]
            fg = THEME["text"] if linenum == cur_line else "#4C5260"
            self._gutter.create_text(
                w - 10,
                y,
                anchor="ne",
                text=linenum,
                font=self._code_font,
                fill=fg,
            )
            nxt = self.text.index(f"{i}+1line")
            if self.text.compare(nxt, "==", i):
                break
            i = nxt

    def _highlight_syntax(self) -> None:
        self._hl_after_id = None
        clear_end = self._hl_end_idx if self._hl_end_idx != "1.0" else "1.0+15000c"
        for tag in ("kw", "fn", "lib", "str", "num", "com", "op"):
            self.text.tag_remove(tag, "1.0", clear_end)

        sample = self.text.get("1.0", "1.0+12000c")
        if not sample:
            self._hl_end_idx = "1.0"
            return
        line_starts = [0]
        idx = sample.find("\n")
        while idx != -1:
            line_starts.append(idx + 1)
            idx = sample.find("\n", idx + 1)

        def to_tk_index(offset: int) -> str:
            ln = bisect_right(line_starts, offset)
            col = offset - line_starts[ln - 1]
            return f"{ln}.{col}"

        self._hl_end_idx = to_tk_index(len(sample))

        prev_was_func = False
        for match in _SYN_PATTERN.finditer(sample):
            kind = match.lastgroup
            start_off, end_off = match.span()
            if end_off - start_off > 600:
                continue
            start_idx = to_tk_index(start_off)
            end_idx = to_tk_index(end_off)

            if kind in ("longcom", "comment"):
                self.text.tag_add("com", start_idx, end_idx)
                prev_was_func = False
            elif kind in ("longstr", "dqstr", "sqstr"):
                self.text.tag_add("str", start_idx, end_idx)
                prev_was_func = False
            elif kind in ("hexnum", "num"):
                self.text.tag_add("num", start_idx, end_idx)
                prev_was_func = False
            elif kind == "op":
                self.text.tag_add("op", start_idx, end_idx)
            elif kind == "ident":
                word = match.group(0)
                if word in _LUA_KEYWORDS:
                    self.text.tag_add("kw", start_idx, end_idx)
                    prev_was_func = word == "function"
                elif prev_was_func:
                    self.text.tag_add("fn", start_idx, end_idx)
                    prev_was_func = False
                elif word in _LUA_BUILTINS:
                    self.text.tag_add("lib", start_idx, end_idx)
                else:
                    prev_was_func = False


class TelemetryDashboard(tk.Frame):
    """Structured kernel architecture inspector (PCBs, Syscalls, MMU & Decoy digest)."""

    def __init__(
        self,
        parent: tk.Misc,
        ui_font: Tuple[object, ...],
        ui_bold: Tuple[object, ...],
        mono_font: Tuple[object, ...],
        small_font: Tuple[object, ...],
        on_copy_json: Callable[[], None],
    ) -> None:
        super().__init__(parent, bg=THEME["bg_deep"], padx=14, pady=12)
        self._json_text = "{}"
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2)
        self.grid_rowconfigure(1, weight=1)

        # Configure dark clam ttk.Treeview style cleanly
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.layout("Pawl.Treeview", [("Pawl.Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "Pawl.Treeview",
            background=THEME["bg_deep"],
            fieldbackground=THEME["bg_deep"],
            foreground=THEME["text"],
            bordercolor=THEME["border"],
            lightcolor=THEME["bg_deep"],
            darkcolor=THEME["bg_deep"],
            borderwidth=0,
            relief="flat",
            rowheight=26,
            font=mono_font,
        )
        style.configure(
            "Pawl.Treeview.Heading",
            background=THEME["bg_header"],
            foreground=THEME["text_dim"],
            bordercolor=THEME["border"],
            lightcolor=THEME["bg_header"],
            darkcolor=THEME["bg_header"],
            borderwidth=0,
            relief="flat",
            font=small_font,
            padding=(8, 5),
        )
        style.map(
            "Pawl.Treeview",
            background=[("selected", THEME["bg_selection"])],
            foreground=[("selected", "#FFFFFF")],
        )
        style.map(
            "Pawl.Treeview.Heading",
            background=[("active", THEME["bg_elevated"])],
        )

        # Top 4 KPI Strip
        kpi_strip = tk.Frame(self, bg=THEME["bg_deep"])
        kpi_strip.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        self._kpis: Dict[str, Tuple[tk.Label, tk.Label]] = {}
        kpi_defs = [
            ("protos", "PROTOTYPES"),
            ("tasks", "KERNEL TASKS"),
            ("mmu", "MMU PAGES & POOL"),
            ("delta", "BUILD FOOTPRINT"),
        ]
        for idx, (key, title) in enumerate(kpi_defs):
            kpi_strip.grid_columnconfigure(idx, weight=1, uniform="kpi")
            card = tk.Frame(
                kpi_strip,
                bg=THEME["bg_panel"],
                highlightthickness=1,
                highlightbackground=THEME["border"],
                padx=12,
                pady=10,
            )
            pad_r = 0 if idx == len(kpi_defs) - 1 else 8
            card.grid(row=0, column=idx, sticky="ew", padx=(0, pad_r))
            tk.Label(card, text=title, font=small_font, bg=THEME["bg_panel"], fg=THEME["text_muted"], anchor="w").pack(fill="x")
            val_lbl = tk.Label(card, text="--", font=(ui_bold[0], 15, "bold"), bg=THEME["bg_panel"], fg=THEME["text"], anchor="w")
            val_lbl.pack(fill="x", pady=(2, 0))
            sub_lbl = tk.Label(card, text="Waiting for build", font=small_font, bg=THEME["bg_panel"], fg=THEME["text_dim"], anchor="w")
            sub_lbl.pack(fill="x", pady=(2, 0))
            self._kpis[key] = (val_lbl, sub_lbl)

        # Left Table: Process Control Blocks (Protos)
        left_box = tk.Frame(
            self,
            bg=THEME["bg_panel"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        left_box.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        left_box.grid_rowconfigure(1, weight=1)
        left_box.grid_columnconfigure(0, weight=1)

        lhdr = tk.Frame(left_box, bg=THEME["bg_header"], height=32)
        lhdr.grid(row=0, column=0, columnspan=2, sticky="ew")
        lhdr.grid_propagate(False)
        tk.Label(lhdr, text="Process Control Blocks (Prototypes)", font=ui_bold, bg=THEME["bg_header"], fg=THEME["text"], padx=10).pack(side="left", fill="y")

        self._proto_tree = ttk.Treeview(
            left_box,
            style="Pawl.Treeview",
            columns=("id", "name", "params", "upvals", "entry", "tasks"),
            show="headings",
        )
        for col, hdr, w, anch in [
            ("id", "ID", 38, "center"),
            ("name", "Function", 130, "w"),
            ("params", "Args", 52, "center"),
            ("upvals", "Upvals", 54, "center"),
            ("entry", "Entry PID", 68, "center"),
            ("tasks", "Tasks", 52, "center"),
        ]:
            self._proto_tree.heading(col, text=hdr)
            self._proto_tree.column(col, width=w, minwidth=36, anchor=anch, stretch=(col == "name"))
        self._proto_tree.grid(row=1, column=0, sticky="nsew")
        p_scroll = DarkScrollbar(left_box, orient="vertical", command=self._proto_tree.yview, bg=THEME["bg_deep"])
        p_scroll.grid(row=1, column=1, sticky="ns")
        self._proto_tree.configure(yscrollcommand=p_scroll.set)

        # Right Stack: Syscall Table + Decoys & Digest
        right_stack = tk.Frame(self, bg=THEME["bg_deep"])
        right_stack.grid(row=1, column=1, sticky="nsew")
        right_stack.grid_columnconfigure(0, weight=1)
        right_stack.grid_rowconfigure(0, weight=1)
        right_stack.grid_rowconfigure(1, weight=1)

        sys_box = tk.Frame(
            right_stack,
            bg=THEME["bg_panel"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        sys_box.grid(row=0, column=0, sticky="nsew", pady=(0, 8))
        sys_box.grid_rowconfigure(1, weight=1)
        sys_box.grid_columnconfigure(0, weight=1)

        shdr = tk.Frame(sys_box, bg=THEME["bg_header"], height=32)
        shdr.grid(row=0, column=0, columnspan=2, sticky="ew")
        shdr.grid_propagate(False)
        tk.Label(shdr, text="Syscall Interrupt Vectors", font=ui_bold, bg=THEME["bg_header"], fg=THEME["text"], padx=10).pack(side="left", fill="y")

        self._sys_tree = ttk.Treeview(
            sys_box,
            style="Pawl.Treeview",
            columns=("name", "trap"),
            show="headings",
        )
        self._sys_tree.heading("name", text="Syscall Vector")
        self._sys_tree.heading("trap", text="Trap ID")
        self._sys_tree.column("name", width=180, anchor="w", stretch=True)
        self._sys_tree.column("trap", width=100, anchor="center", stretch=False)
        self._sys_tree.grid(row=1, column=0, sticky="nsew")
        s_scroll = DarkScrollbar(sys_box, orient="vertical", command=self._sys_tree.yview, bg=THEME["bg_deep"])
        s_scroll.grid(row=1, column=1, sticky="ns")
        self._sys_tree.configure(yscrollcommand=s_scroll.set)

        # Bottom Right: Decoy Fibers & JSON Trigger
        dec_box = tk.Frame(
            right_stack,
            bg=THEME["bg_panel"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        dec_box.grid(row=1, column=0, sticky="nsew")
        dec_box.grid_rowconfigure(1, weight=1)
        dec_box.grid_columnconfigure(0, weight=1)

        dhdr = tk.Frame(dec_box, bg=THEME["bg_header"], height=32)
        dhdr.grid(row=0, column=0, sticky="ew")
        dhdr.grid_propagate(False)
        tk.Label(dhdr, text="Entangled Decoy Fibers & Seed", font=ui_bold, bg=THEME["bg_header"], fg=THEME["text"], padx=10).pack(side="left", fill="y")
        FlatButton(dhdr, text="Copy JSON", command=on_copy_json, font=small_font, padx=8, pady=2).pack(side="right", padx=6, pady=4)

        self._digest_lbl = tk.Text(
            dec_box,
            bg=THEME["bg_deep"],
            fg=THEME["text_dim"],
            font=mono_font,
            bd=0,
            highlightthickness=0,
            padx=12,
            pady=10,
            wrap="word",
            state="disabled",
        )
        self._digest_lbl.grid(row=1, column=0, sticky="nsew")

    def get_json(self) -> str:
        return self._json_text

    def update_image(
        self,
        image: KernelImage,
        *,
        preset: str,
        input_bytes: int,
        output_bytes: int,
        compile_ms: float,
        json_dump: str,
    ) -> None:
        self._json_text = json_dump
        total_tasks = sum(len(p.blocks) for p in image.protos)
        total_insts = sum(len(b.instructions) for p in image.protos for b in p.blocks.values())
        ratio = (output_bytes / input_bytes) if input_bytes > 0 else 0.0

        self._set_kpi("protos", str(len(image.protos)), f"Entry proto #{image.entry_proto_id} · {preset.title()}")
        self._set_kpi("tasks", str(total_tasks), f"{total_insts} micro-IR instructions")
        self._set_kpi("mmu", str(len(image.mmu_pages)), f"{len(image.constants)} pooled constants")
        self._set_kpi("delta", format_byte_size(output_bytes), f"{ratio:.1f}x expansion · {compile_ms:.1f} ms")

        max_proto_rows = 300
        for item in self._proto_tree.get_children():
            self._proto_tree.delete(item)
        for p in image.protos[:max_proto_rows]:
            entry_blk = p.blocks.get(p.entry_block)
            entry_pid = entry_blk.task_pid if entry_blk else 0
            va = "+..." if p.has_vararg else ""
            self._proto_tree.insert(
                "",
                "end",
                values=(
                    f"#{p.proto_id}",
                    p.name or f"<anon_{p.proto_id}>",
                    f"{p.num_params}{va}",
                    len(p.upvals),
                    entry_pid,
                    len(p.blocks),
                ),
            )
        if len(image.protos) > max_proto_rows:
            self._proto_tree.insert(
                "",
                "end",
                values=("...", f"+{len(image.protos) - max_proto_rows} more protos", "", "", "", ""),
            )

        for item in self._sys_tree.get_children():
            self._sys_tree.delete(item)
        for sname, trap_id in image.syscall_table.items():
            self._sys_tree.insert("", "end", values=(sname, f"#{trap_id}"))

        lines = [
            f"Build Seed      : {image.build_seed}",
            f"Preset Profile  : {preset}",
            f"Decoy Tasks     : {len(image.decoy_tasks)} independent fibers",
            f"S-Box Size      : {len(image.sbox)} bytes",
            "",
        ]
        for idx, dec in enumerate(image.decoy_tasks[:8]):
            pid_idx = int(dec.get("proto_id", -1))
            blk_idx = int(dec.get("block_id", -1))
            role = str(dec.get("role", "decoy"))
            task_pid = "?"
            if 0 <= pid_idx < len(image.protos) and blk_idx in image.protos[pid_idx].blocks:
                task_pid = str(image.protos[pid_idx].blocks[blk_idx].task_pid)
            lines.append(f"  [{idx}] proto=#{pid_idx:<2d} PID={task_pid:<5s} {role}")
        if len(image.decoy_tasks) > 8:
            lines.append(f"  ... (+{len(image.decoy_tasks) - 8} additional decoy tasks)")

        self._digest_lbl.configure(state="normal")
        self._digest_lbl.delete("1.0", "end")
        self._digest_lbl.insert("1.0", "\n".join(lines))
        self._digest_lbl.configure(state="disabled")

    def _set_kpi(self, key: str, value: str, sub: str) -> None:
        val_lbl, sub_lbl = self._kpis[key]
        val_lbl.configure(text=value)
        sub_lbl.configure(text=sub)


class CfgGraphCanvas(tk.Frame):
    """Interactive zoomable & pannable architectural Control-Flow Graph viewer."""

    def __init__(
        self,
        parent: tk.Misc,
        ui_font: Tuple[object, ...],
        mono_font: Tuple[object, ...],
        small_font: Tuple[object, ...],
        on_copy_mermaid: Callable[[], None],
    ) -> None:
        super().__init__(parent, bg=THEME["bg_deep"])
        self._ui_font = ui_font
        self._mono_font = mono_font
        self._small_font = small_font
        self._image: Optional[KernelImage] = None
        self._proto_idx = 0
        self._scale = 1.0
        self._needs_center = False
        self._pan_x = 0
        self._pan_y = 0
        self._cfg_mono = tkfont.Font(family=mono_font[0], size=9)
        self._cfg_small = tkfont.Font(family=small_font[0], size=8)

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Toolbar
        bar = tk.Frame(self, bg=THEME["bg_header"], height=36)
        bar.grid(row=0, column=0, columnspan=2, sticky="ew")
        bar.grid_propagate(False)

        tk.Label(bar, text="Prototype:", font=small_font, bg=THEME["bg_header"], fg=THEME["text_dim"], padx=10).pack(side="left", fill="y")
        self._proto_pills = tk.Frame(bar, bg=THEME["bg_header"])
        self._proto_pills.pack(side="left", fill="y", pady=4)

        right = tk.Frame(bar, bg=THEME["bg_header"])
        right.pack(side="right", fill="y", padx=8, pady=4)
        self._hint_lbl = tk.Label(right, text="Drag to pan · Wheel to zoom", font=small_font, bg=THEME["bg_header"], fg=THEME["text_muted"], padx=8)
        self._hint_lbl.pack(side="left")
        FlatButton(right, text="1:1 Reset", command=lambda: self.render_proto(self._proto_idx), font=small_font, padx=8, pady=2).pack(side="left", padx=2)
        FlatButton(right, text="Fit View", command=self.fit_view, font=small_font, padx=8, pady=2).pack(side="left", padx=2)
        FlatButton(right, text="Copy Mermaid", command=on_copy_mermaid, font=small_font, padx=8, pady=2).pack(side="left", padx=(4, 0))

        self.canvas = tk.Canvas(self, bg=THEME["bg_deep"], bd=0, highlightthickness=0, cursor="fleur")
        self.canvas.grid(row=1, column=0, sticky="nsew")

        vscroll = DarkScrollbar(self, orient="vertical", command=self.canvas.yview, bg=THEME["bg_deep"])
        vscroll.grid(row=1, column=1, sticky="ns")
        hscroll = DarkScrollbar(self, orient="horizontal", command=self.canvas.xview, bg=THEME["bg_deep"])
        hscroll.grid(row=2, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)

        self.canvas.bind("<Configure>", self._on_configure)
        self.canvas.bind("<ButtonPress-1>", self._start_pan)
        self.canvas.bind("<B1-Motion>", self._do_pan)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._zoom_at(e.x, e.y, 1.12))
        self.canvas.bind("<Button-5>", lambda e: self._zoom_at(e.x, e.y, 0.89))

    def set_image(self, image: KernelImage) -> None:
        self._image = image
        self._proto_idx = 0 if image.protos else -1
        self._rebuild_proto_pills()
        self.render_proto(0)

    def center_top(self) -> None:
        if self.canvas.winfo_width() < 80 or self.canvas.winfo_height() < 80:
            self._needs_center = True
            return
        bbox = self.canvas.bbox("node")
        if not bbox:
            return
        self._needs_center = False
        nx0, ny0, nx1, _ny1 = bbox
        dx = (self.canvas.winfo_width() - (nx1 - nx0)) / 2 - nx0
        dy = 28.0 - ny0
        self.canvas.move("graph", dx, dy)
        self._update_scrollregion()
        self._draw_dot_grid()

    def fit_view(self) -> None:
        if self.canvas.winfo_width() < 80 or self.canvas.winfo_height() < 80:
            self._needs_center = True
            return
        bbox = self.canvas.bbox("node")
        if not bbox:
            return
        self._needs_center = False
        x0, y0, x1, y1 = bbox
        cw = max(120, self.canvas.winfo_width() - 56)
        ch = max(120, self.canvas.winfo_height() - 48)
        bw = max(1, x1 - x0)
        bh = max(1, y1 - y0)
        factor = min(1.2, min(cw / bw, ch / bh))
        self.canvas.scale("graph", x0, y0, factor, factor)
        self._scale = self._scale * factor
        self._sync_node_fonts()
        new_bbox = self.canvas.bbox("node")
        if new_bbox:
            nx0, ny0, nx1, ny1 = new_bbox
            dx = (self.canvas.winfo_width() - (nx1 - nx0)) / 2 - nx0
            dy = max(24.0, (self.canvas.winfo_height() - (ny1 - ny0)) / 2 - ny0)
            self.canvas.move("graph", dx, dy)
        self._update_scrollregion()
        self._draw_dot_grid()

    def _sync_node_fonts(self) -> None:
        self._cfg_mono.configure(size=max(5, min(16, round(9 * self._scale))))
        self._cfg_small.configure(size=max(5, min(14, round(8 * self._scale))))

    def _update_scrollregion(self) -> None:
        bbox = self.canvas.bbox("graph")
        if bbox:
            x0, y0, x1, y1 = bbox
            cw = max(x1 - x0 + 160, self.canvas.winfo_width())
            ch = max(y1 - y0 + 120, self.canvas.winfo_height())
            self.canvas.configure(scrollregion=(min(0, x0 - 80), min(0, y0 - 40), max(cw, x1 + 80), max(ch, y1 + 80)))

    def _rebuild_proto_pills(self) -> None:
        for w in self._proto_pills.winfo_children():
            w.destroy()
        if not self._image:
            return
        for idx, p in enumerate(self._image.protos[:6]):
            name = p.name if len(p.name) <= 14 else p.name[:13] + "..."
            active = idx == self._proto_idx
            btn = FlatButton(
                self._proto_pills,
                text=f"#{idx} {name}",
                command=lambda i=idx: self.render_proto(i),
                font=self._small_font,
                padx=8,
                pady=2,
                bg=THEME["accent_tint"] if active else THEME["bg_elevated"],
                fg=THEME["text"] if active else THEME["text_dim"],
            )
            btn.pack(side="left", padx=2)
        if len(self._image.protos) > 6:
            tk.Label(
                self._proto_pills,
                text=f"+{len(self._image.protos) - 6} more",
                font=self._small_font,
                bg=THEME["bg_header"],
                fg=THEME["text_muted"],
                padx=4,
            ).pack(side="left")

    def render_proto(self, proto_idx: int) -> None:
        self._proto_idx = proto_idx
        self._scale = 1.0
        self._sync_node_fonts()
        self._needs_center = True
        self._rebuild_proto_pills()
        self.canvas.delete("all")
        self._draw_dot_grid()
        if not self._image or proto_idx < 0 or proto_idx >= len(self._image.protos):
            return
        proto: FunctionProto = self._image.protos[proto_idx]
        if not proto.blocks:
            return

        positions, visible_bids = self._compute_dag_layout(proto, max_nodes=96)
        if len(visible_bids) < len(proto.blocks):
            self._hint_lbl.configure(
                text=f"Showing {len(visible_bids)}/{len(proto.blocks)} PIDs · Drag/Zoom · Copy Mermaid for full graph"
            )
        else:
            self._hint_lbl.configure(text="Drag to pan · Wheel to zoom")
        node_w, node_h = 236, 68

        # Draw edges first so nodes render crisp on top
        for bid in visible_bids:
            blk = proto.blocks[bid]
            if bid not in positions:
                continue
            sx, sy = positions[bid]
            cx = sx + node_w / 2
            by = sy + node_h
            term = blk.terminator
            if isinstance(term, TermJump) and term.target in positions:
                self._draw_edge(cx, by, positions[term.target][0] + node_w / 2, positions[term.target][1], "#596070", "")
            elif isinstance(term, TermBranch):
                if term.true_target in positions:
                    self._draw_edge(
                        cx - 24,
                        by,
                        positions[term.true_target][0] + node_w / 2,
                        positions[term.true_target][1],
                        THEME["ok"],
                        "T",
                    )
                if term.false_target in positions:
                    self._draw_edge(
                        cx + 24,
                        by,
                        positions[term.false_target][0] + node_w / 2,
                        positions[term.false_target][1],
                        THEME["warn"],
                        "F",
                    )

        # Draw task block cards
        for bid in visible_bids:
            blk = proto.blocks[bid]
            if bid not in positions:
                continue
            x, y = positions[bid]
            is_entry = bid == proto.entry_block
            top_color = THEME["accent"] if is_entry else (THEME["warn"] if blk.is_decoy else THEME["border_strong"])
            outline = THEME["accent_border"] if is_entry else THEME["border_strong"]
            self.canvas.create_rectangle(
                x, y, x + node_w, y + node_h,
                fill=THEME["bg_panel"],
                outline=outline,
                width=1,
                tags=("graph", "node"),
            )
            self.canvas.create_rectangle(
                x, y, x + node_w, y + 3,
                fill=top_color,
                outline="",
                tags=("graph", "node"),
            )

            if is_entry:
                kind_tag, kind_col = "ENTRY", THEME["accent"]
            elif isinstance(blk.terminator, TermReturn):
                kind_tag, kind_col = "RET", "#A78BFA"
            elif isinstance(blk.terminator, TermTailCall):
                kind_tag, kind_col = "TAIL", "#60A5FA"
            elif isinstance(blk.terminator, TermBranch):
                kind_tag, kind_col = "BR", THEME["ok"]
            elif blk.is_decoy:
                kind_tag, kind_col = "DECOY", THEME["warn"]
            else:
                kind_tag, kind_col = "JMP", THEME["text_muted"]

            self.canvas.create_text(
                x + 12, y + 17,
                anchor="w",
                text=f"PID {blk.task_pid}",
                font=self._cfg_mono,
                fill=THEME["text"],
                tags=("graph", "node"),
            )
            self.canvas.create_text(
                x + node_w - 12, y + 17,
                anchor="e",
                text=kind_tag,
                font=self._cfg_small,
                fill=kind_col,
                tags=("graph", "node"),
            )
            self.canvas.create_text(
                x + 12, y + 37,
                anchor="w",
                text=f"{len(blk.instructions)} insts · blk #{bid}",
                font=self._cfg_small,
                fill=THEME["text_dim"],
                tags=("graph", "node"),
            )
            self.canvas.create_text(
                x + 12, y + 53,
                anchor="w",
                text=f"E=0x{blk.entry_entropy & 0xFFFFFFFF:08x}  D=0x{blk.entry_d & 0xFFFFFFFF:08x}",
                font=self._cfg_small,
                fill=THEME["text_muted"],
                tags=("graph", "node"),
            )

        if self.canvas.winfo_width() >= 80:
            self.after_idle(self.center_top)

    def _compute_dag_layout(self, proto: FunctionProto, max_nodes: int = 96) -> Tuple[Dict[int, Tuple[float, float]], List[int]]:
        layers: Dict[int, int] = {}
        ordered: List[int] = []
        queue = deque([proto.entry_block])
        layers[proto.entry_block] = 0
        ordered.append(proto.entry_block)
        while queue and len(ordered) < max_nodes:
            cur = queue.popleft()
            blk = proto.blocks[cur]
            succs: List[int] = []
            if isinstance(blk.terminator, TermJump):
                succs.append(blk.terminator.target)
            elif isinstance(blk.terminator, TermBranch):
                succs.extend([blk.terminator.true_target, blk.terminator.false_target])
            for nxt in succs:
                if nxt in proto.blocks and nxt not in layers:
                    layers[nxt] = layers[cur] + 1
                    ordered.append(nxt)
                    queue.append(nxt)
                    if len(ordered) >= max_nodes:
                        break

        # Include any isolated blocks up to cap
        max_layer = max(layers.values()) if layers else 0
        for bid in proto.blocks:
            if len(ordered) >= max_nodes:
                break
            if bid not in layers:
                max_layer += 1
                layers[bid] = max_layer
                ordered.append(bid)

        by_layer: Dict[int, List[int]] = {}
        for bid, lay in layers.items():
            by_layer.setdefault(lay, []).append(bid)

        col_gap = 270
        row_gap = 108
        coords: Dict[int, Tuple[float, float]] = {}
        for lay, bids in sorted(by_layer.items()):
            bids.sort(key=lambda b: proto.blocks[b].task_pid)
            width = (len(bids) - 1) * col_gap
            start_x = -width / 2.0
            for idx, bid in enumerate(bids):
                coords[bid] = (start_x + idx * col_gap, lay * row_gap)
        return coords, ordered

    def _draw_edge(self, x0: float, y0: float, x1: float, y1: float, color: str, tag: str) -> None:
        if y1 > y0 + 16:
            mid_y = (y0 + y1) / 2.0
            pts = (x0, y0, x0, mid_y, x1, mid_y, x1, y1 - 3)
            self.canvas.create_line(
                *pts,
                smooth=True,
                fill=color,
                width=1.4,
                arrow="last",
                arrowshape=(7, 9, 3),
                tags=("graph", "edge"),
            )
            if tag:
                self.canvas.create_text(
                    (x0 + x1) / 2 + 8,
                    mid_y - 8,
                    text=tag,
                    font=self._small_font,
                    fill=color,
                    tags=("graph", "edge"),
                )
        else:
            # Back-edge (loop arc routed nicely on side)
            arc_x = max(x0, x1) + 128
            self.canvas.create_line(
                x0, y0, x0, y0 + 18, arc_x, y0 + 18, arc_x, y1 - 16, x1, y1 - 16, x1, y1 - 3,
                smooth=True,
                dash=(4, 3),
                fill=color,
                width=1.2,
                arrow="last",
                arrowshape=(6, 8, 3),
                tags=("graph", "edge"),
            )

    def _on_configure(self, _e: tk.Event) -> None:
        if self._needs_center and self._image and self.canvas.winfo_width() >= 80:
            self.center_top()
        else:
            self._draw_dot_grid()

    def _draw_dot_grid(self) -> None:
        self.canvas.delete("grid")
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 10 or h < 10:
            return
        step = 36
        for gx in range(18, w, step):
            for gy in range(18, h, step):
                self.canvas.create_rectangle(gx, gy, gx + 1, gy + 1, fill="#1D2028", outline="", tags="grid")
        self.canvas.tag_lower("grid")

    def _start_pan(self, event: tk.Event) -> None:
        self._pan_x = event.x
        self._pan_y = event.y

    def _do_pan(self, event: tk.Event) -> None:
        dx = event.x - self._pan_x
        dy = event.y - self._pan_y
        self._pan_x = event.x
        self._pan_y = event.y
        self.canvas.move("graph", dx, dy)

    def _on_wheel(self, event: tk.Event) -> None:
        factor = 1.12 if event.delta > 0 else 0.89
        self._zoom_at(event.x, event.y, factor)

    def _zoom_at(self, cx: float, cy: float, factor: float) -> None:
        nxt = self._scale * factor
        if not (0.35 <= nxt <= 2.2):
            return
        self._scale = nxt
        self._sync_node_fonts()
        self.canvas.scale("graph", self.canvas.canvasx(cx), self.canvas.canvasy(cy), factor, factor)
        self._update_scrollregion()
