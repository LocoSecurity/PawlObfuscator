"""PawlObfuscator Studio — Crisp dark-graphite workbench GUI for the PawlObfuscator Lua Obfuscator."""

from __future__ import annotations

import json
import queue
import random
import sys
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any, Dict, Optional

if __package__ in (None, ""):
    from pawlobfuscator import __version__, compile_to_kernel_image, obfuscate
    from pawlobfuscator.cli import format_mermaid_graph
    from pawlobfuscator.config import ObfuscationConfig, get_preset
    from pawlobfuscator.ui_widgets import (
        CfgGraphCanvas,
        DarkScrollbar,
        FlatButton,
        LuaCodePane,
        SegmentedBar,
        THEME,
        TelemetryDashboard,
        ToggleRow,
        TuningStepper,
        format_byte_size,
        pick_font_family,
    )
else:
    from . import __version__, compile_to_kernel_image, obfuscate
    from .cli import format_mermaid_graph
    from .config import ObfuscationConfig, get_preset
    from .ui_widgets import (
        CfgGraphCanvas,
        DarkScrollbar,
        FlatButton,
        LuaCodePane,
        SegmentedBar,
        THEME,
        TelemetryDashboard,
        ToggleRow,
        TuningStepper,
        format_byte_size,
        pick_font_family,
    )

SAMPLES: Dict[str, tuple[str, str]] = {
    "vault_auth.lua": (
        "Vault Auth",
        """-- Sample 1: Stateful closure authentication & upvalue capture
local Vault = {}
Vault.__index = Vault

function Vault.new(owner, pin)
  local attempts = 0
  local self = setmetatable({ owner = owner }, Vault)

  function self:unlock(guess)
    attempts = attempts + 1
    if guess == pin then
      return true, "ACCESS_GRANTED_TO_" .. self.owner
    end
    return false, "DENIED_ATTEMPT_" .. attempts
  end

  return self
end

local v = Vault.new("PawlObfuscator", 4242)
print(v:unlock(1234))
print(v:unlock(4242))
""",
    ),
    "mini_rpg_state.lua": (
        "RPG Entity",
        """-- Sample 2: Metatables, methods, varargs, and host callbacks
local Entity = {}
Entity.__index = Entity

function Entity.new(name, hp)
  return setmetatable({ name = name, hp = hp, log = {} }, Entity)
end

function Entity:damage(amount, source)
  self.hp = math.max(0, self.hp - amount)
  self.log[#self.log + 1] = string.format("%s took %d from %s", self.name, amount, source)
  return self.hp
end

function Entity:__tostring()
  return string.format("<Entity %s hp=%d>", self.name, self.hp)
end

local hero = Entity.new("Aegis", 100)
hero:damage(25, "Trap")
hero:damage(15, "Sentinel")
print(tostring(hero))
for i, entry in ipairs(hero.log) do
  print(i, entry)
end
""",
    ),
    "fibonacci_closures.lua": (
        "Closures & Memo",
        """-- Sample 3: Lexical closures, mutual state & recursion
local function make_memo_fib()
  local cache = { [0] = 0, [1] = 1 }
  local function fib(n)
    if cache[n] ~= nil then
      return cache[n]
    end
    local val = fib(n - 1) + fib(n - 2)
    cache[n] = val
    return val
  end
  return fib
end

local fib = make_memo_fib()
for i = 0, 12 do
  print(string.format("fib(%d) = %d", i, fib(i)))
end
""",
    ),
    "hello_kernel.lua": (
        "Hello Kernel",
        """-- Sample 4: Minimal PawlObfuscator microkernel smoke test
local function greet(target)
  return "PawlObfuscator microkernel online -> " .. tostring(target)
end

print(greet("Lua 5.1-5.4 / LuaJIT / Luau"))
""",
    ),
}

PRESET_DETAILS: Dict[str, tuple[int, str, str]] = {
    "light": (1, "Low Overhead", "Fastest runtime: basic MMU paging + Base85 encoding."),
    "balanced": (2, "Balanced Shield", "Coupled (E, D) entropy + sharded strings + micro-split."),
    "kernel": (3, "Kernel Hardened", "Full sponge, sharding, opaque predicates & anti-hook."),
    "paranoid": (4, "Maximum Paranoid", "2-item MMU pages, TLB cap 1, 4 decoys & minified glue."),
}


def _find_icon_path() -> Optional[Path]:
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "icon.ico")
    candidates.append(Path(__file__).resolve().parent.parent / "assets" / "icon.ico")
    for p in candidates:
        if p.exists():
            return p
    return None


def _enable_windows_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _apply_windows_dark_chrome(root: tk.Tk) -> None:
    """Apply dark immersive titlebar + seamless graphite caption on Windows 10/11."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        if not hwnd:
            hwnd = root.winfo_id()
        dwm = ctypes.windll.dwmapi
        val_dark = ctypes.c_int(1)
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Win 10 2004+ / Win 11), 19 = older Win 10
        for attr in (20, 19):
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val_dark), ctypes.sizeof(val_dark))
        # DWMWA_CAPTION_COLOR (35), DWMWA_BORDER_COLOR (34), DWMWA_TEXT_COLOR (36) in 0x00BBGGRR
        caption_col = ctypes.c_int(0x001D1816)  # #16181D
        border_col = ctypes.c_int(0x00342A26)   # #262A34
        text_col = ctypes.c_int(0x00EEE8E6)     # #E6E8EE
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption_col), ctypes.sizeof(caption_col))
        dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border_col), ctypes.sizeof(border_col))
        dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(text_col), ctypes.sizeof(text_col))
    except Exception:
        pass


class PawlObfuscatorWorkbench:
    """Main desktop workbench window for PawlObfuscator Studio."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"PawlObfuscator Studio — v{__version__}")
        self.root.geometry("1360x880")
        self.root.minsize(980, 620)
        self.root.configure(bg=THEME["bg_deep"])

        icon_path = _find_icon_path()
        if icon_path is not None:
            try:
                self.root.iconbitmap(str(icon_path))
            except Exception:
                pass

        _apply_windows_dark_chrome(self.root)

        ui_family = pick_font_family(["Segoe UI Variable Text", "Segoe UI", "Inter", "DejaVu Sans"], "Segoe UI")
        mono_family = pick_font_family(["Cascadia Code", "Cascadia Mono", "JetBrains Mono", "Consolas"], "Consolas")

        self._f_ui = (ui_family, 10)
        self._f_ui_bold = (ui_family, 10, "bold")
        self._f_small = (ui_family, 9)
        self._f_section = (ui_family, 8, "bold")
        self._f_mono = (mono_family, 9)
        self._f_code = (mono_family, 10)

        # Reactive State Variables
        self._preset = "kernel"
        self._current_file: Optional[Path] = None
        self._sidebar_visible = True
        self._building = False
        self._seed_is_placeholder = True
        self._last_mermaid = ""
        self._last_image: Optional[Any] = None
        self._build_queue: queue.Queue[tuple[Any, ...]] = queue.Queue()
        self._active_workers = 0
        self._poll_after_id: Optional[str] = None

        self._v_mmu = tk.BooleanVar(value=True)
        self._v_shard = tk.BooleanVar(value=True)
        self._v_split = tk.BooleanVar(value=True)
        self._v_antihook = tk.BooleanVar(value=True)
        self._v_b85 = tk.BooleanVar(value=True)
        self._v_minify = tk.BooleanVar(value=False)

        self._v_page_size = tk.IntVar(value=4)
        self._v_tlb_cap = tk.IntVar(value=2)
        self._v_split_size = tk.IntVar(value=5)
        self._v_decoys = tk.IntVar(value=2)

        self._build_layout()
        self._bind_shortcuts()

        # Load initial sample & populate telemetry/CFG asynchronously
        self.load_sample("vault_auth.lua")
        self.root.after(120, self._compile_initial_preview)

    # ------------------------------------------------------------------
    # Window Skeleton
    # ------------------------------------------------------------------

    def _build_layout(self) -> None:
        self.root.grid_rowconfigure(0, weight=0)
        self.root.grid_rowconfigure(1, weight=0)
        self.root.grid_rowconfigure(2, weight=1)
        self.root.grid_rowconfigure(3, weight=0)
        self.root.grid_columnconfigure(0, weight=1)

        self._build_topbar()
        tk.Frame(self.root, height=1, bg=THEME["border"]).grid(row=1, column=0, sticky="ew")

        # Main horizontal body: Left Inspector Rail + Right Workspace
        self._body = tk.Frame(self.root, bg=THEME["bg_deep"])
        self._body.grid(row=2, column=0, sticky="nsew")
        self._body.grid_rowconfigure(0, weight=1)
        self._body.grid_columnconfigure(1, weight=1)

        self._build_sidebar()
        self._build_workspace()
        self._build_statusbar()

    def _build_topbar(self) -> None:
        bar = tk.Frame(self.root, bg=THEME["bg_panel"], height=48)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)

        # Left Brand + File Actions
        left = tk.Frame(bar, bg=THEME["bg_panel"])
        left.pack(side="left", fill="y", padx=14)

        logo = tk.Canvas(left, width=22, height=22, bg=THEME["bg_panel"], bd=0, highlightthickness=0)
        logo.pack(side="left", pady=13)
        logo.create_polygon(11, 2, 20, 7, 11, 12, 2, 7, fill=THEME["accent"], outline="")
        logo.create_polygon(2, 9, 11, 14, 11, 20, 2, 15, fill="#2563EB", outline="")
        logo.create_polygon(20, 9, 11, 14, 11, 20, 20, 15, fill="#1E3A8A", outline="")

        tk.Label(
            left,
            text="PawlObfuscator",
            font=(self._f_ui_bold[0], 11, "bold"),
            bg=THEME["bg_panel"],
            fg=THEME["text"],
        ).pack(side="left", padx=(8, 4))

        tk.Label(
            left,
            text=f"v{__version__}",
            font=self._f_small,
            bg=THEME["bg_elevated"],
            fg=THEME["text_dim"],
            padx=5,
            pady=1,
        ).pack(side="left", padx=(2, 10))

        tk.Frame(left, width=1, height=20, bg=THEME["border"]).pack(side="left", padx=(0, 10), pady=14)

        # Sample Switcher Dropdown
        self._sample_btn = FlatButton(
            left,
            text="Samples  ▾",
            command=self._show_samples_menu,
            font=self._f_small,
            padx=9,
            pady=4,
        )
        self._sample_btn.pack(side="left", padx=(0, 6))

        self._samples_menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=THEME["bg_elevated"],
            fg=THEME["text"],
            activebackground=THEME["accent_tint"],
            activeforeground=THEME["text"],
            bd=0,
            relief="flat",
        )
        for fname, (label, _src) in SAMPLES.items():
            self._samples_menu.add_command(
                label=f"{label}  ({fname})",
                command=lambda k=fname: self.load_sample(k),
            )

        FlatButton(left, text="Open…", command=self.open_file, font=self._f_small, padx=9, pady=4).pack(side="left", padx=(0, 6))
        FlatButton(left, text="Batch Folder…", command=self.batch_folder, font=self._f_small, padx=9, pady=4).pack(side="left")

        # Right Seed + Build + Export Actions
        right = tk.Frame(bar, bg=THEME["bg_panel"])
        right.pack(side="right", fill="y", padx=14)

        # Seed Capsule
        seed_box = tk.Frame(
            right,
            bg=THEME["bg_deep"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        seed_box.pack(side="left", pady=9, padx=(0, 10))
        tk.Label(
            seed_box,
            text="SEED",
            font=self._f_section,
            bg=THEME["bg_deep"],
            fg=THEME["text_muted"],
            padx=7,
        ).pack(side="left")

        self._seed_entry = tk.Entry(
            seed_box,
            width=10,
            bg=THEME["bg_deep"],
            fg=THEME["text_muted"],
            insertbackground=THEME["text"],
            font=self._f_mono,
            bd=0,
            highlightthickness=0,
        )
        self._seed_entry.insert(0, "auto")
        self._seed_entry.pack(side="left", ipady=4)
        self._seed_entry.bind("<FocusIn>", self._on_seed_focus_in)
        self._seed_entry.bind("<FocusOut>", self._on_seed_focus_out)

        dice_lbl = tk.Label(
            seed_box,
            text="↻",
            font=(self._f_ui_bold[0], 11),
            bg=THEME["bg_deep"],
            fg=THEME["text_dim"],
            padx=7,
            cursor="hand2",
        )
        dice_lbl.pack(side="left")
        dice_lbl.bind("<ButtonPress-1>", lambda _e: self._randomize_seed())
        dice_lbl.bind("<Enter>", lambda _e: dice_lbl.configure(fg=THEME["text"], bg=THEME["bg_elevated"]))
        dice_lbl.bind("<Leave>", lambda _e: dice_lbl.configure(fg=THEME["text_dim"], bg=THEME["bg_deep"]))

        FlatButton(right, text="Save .lua", command=self.save_file, font=self._f_small, padx=10, pady=4).pack(side="left", padx=(0, 6))
        FlatButton(right, text="Copy Output", command=self.copy_output, font=self._f_small, padx=10, pady=4).pack(side="left", padx=(0, 8))

        self._btn_protect = FlatButton(
            right,
            text="▶  Protect Kernel",
            command=self.run_protect,
            accent=True,
            font=self._f_ui_bold,
            padx=14,
            pady=5,
        )
        self._btn_protect.pack(side="left")

    def _build_sidebar(self) -> None:
        self._sidebar_outer = tk.Frame(self._body, bg=THEME["bg_panel"], width=278)
        self._sidebar_outer.grid(row=0, column=0, sticky="nsew")
        self._sidebar_outer.grid_propagate(False)
        self._sidebar_outer.grid_rowconfigure(0, weight=1)
        self._sidebar_outer.grid_columnconfigure(0, weight=1)

        # Scrollable canvas inside sidebar so smaller laptops still reach every option cleanly
        self._side_canvas = tk.Canvas(self._sidebar_outer, bg=THEME["bg_panel"], bd=0, highlightthickness=0)
        self._side_canvas.grid(row=0, column=0, sticky="nsew")

        side_scroll = DarkScrollbar(self._sidebar_outer, orient="vertical", command=self._side_canvas.yview, bg=THEME["bg_panel"])
        side_scroll.grid(row=0, column=1, sticky="ns")
        self._side_canvas.configure(yscrollcommand=side_scroll.set)

        # Hairline right divider
        tk.Frame(self._sidebar_outer, width=1, bg=THEME["border"]).grid(row=0, column=2, sticky="ns")

        rail = tk.Frame(self._side_canvas, bg=THEME["bg_panel"], padx=14, pady=8)
        self._side_win = self._side_canvas.create_window((0, 0), window=rail, anchor="nw")
        rail.bind("<Configure>", lambda _e: self._side_canvas.configure(scrollregion=self._side_canvas.bbox("all")))
        self._side_canvas.bind(
            "<Configure>",
            lambda e: self._side_canvas.itemconfigure(self._side_win, width=e.width),
        )
        self._side_canvas.bind_all(
            "<MouseWheel>",
            lambda e: self._side_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
            if self._pointer_over_widget(e, self._sidebar_outer)
            else None,
            add="+",
        )

        # 1. Preset Section
        self._section_label(rail, "PROTECTION PROFILE")
        self._preset_bar = SegmentedBar(
            rail,
            items=["Light", "Balanced", "Kernel", "Paranoid"],
            initial="Kernel",
            command=self._on_preset_selected,
            font=self._f_small,
        )
        self._preset_bar.pack(fill="x", pady=(6, 8))

        # Strength meter bar (4 segments)
        meter_row = tk.Frame(rail, bg=THEME["bg_panel"])
        meter_row.pack(fill="x", pady=(0, 4))
        self._meter_canvas = tk.Canvas(meter_row, width=116, height=6, bg=THEME["bg_panel"], bd=0, highlightthickness=0)
        self._meter_canvas.pack(side="left", pady=4)
        self._strength_lbl = tk.Label(meter_row, text="", font=self._f_small, bg=THEME["bg_panel"], fg=THEME["text"])
        self._strength_lbl.pack(side="right")

        self._preset_desc_lbl = tk.Label(
            rail,
            text="",
            font=self._f_small,
            bg=THEME["bg_panel"],
            fg=THEME["text_muted"],
            wraplength=238,
            justify="left",
            anchor="w",
        )
        self._preset_desc_lbl.pack(fill="x", pady=(0, 10))
        self._update_strength_meter()

        self._divider(rail)

        # 2. Subsystems Checklist
        self._section_label(rail, "KERNEL SUBSYSTEMS")
        subsystems = [
            ("MMU Paging + MAC", "Sparse frames + 16-bit MAC", self._v_mmu),
            ("String & Global Shard", "Split literals & _ENV symbol keys", self._v_shard),
            ("Opaque Micro-Split", "Split blocks + live-reg predicates", self._v_split),
            ("Zero-Branch Anti-Hook", "Trap integrity & debug tamper guard", self._v_antihook),
            ("Base85 Compression", "Compact ASCII85 encoded payload", self._v_b85),
            ("Minify Runtime Output", "Strip whitespace & compact glue", self._v_minify),
        ]
        for title, sub, var in subsystems:
            ToggleRow(rail, title, sub, var, self._f_ui, self._f_small).pack(fill="x", pady=1)

        self._divider(rail)

        # 3. Kernel Tuning Parameters
        self._section_label(rail, "MICROKERNEL PARAMETERS")
        TuningStepper(rail, "MMU Page Size", self._v_page_size, 2, 16, "items", self._f_small, self._f_mono).pack(fill="x")
        TuningStepper(rail, "TLB Frame Cap", self._v_tlb_cap, 1, 8, "slots", self._f_small, self._f_mono).pack(fill="x")
        TuningStepper(rail, "Micro-Split Max", self._v_split_size, 2, 16, "ops", self._f_small, self._f_mono).pack(fill="x")
        TuningStepper(rail, "Entangled Decoys", self._v_decoys, 0, 8, "procs", self._f_small, self._f_mono).pack(fill="x")

        self._divider(rail)

        # 4. Quiet Summary Card
        self._section_label(rail, "BUILD TELEMETRY")
        summary_card = tk.Frame(
            rail,
            bg=THEME["bg_deep"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
            padx=10,
            pady=6,
        )
        summary_card.pack(fill="x", pady=(4, 2))
        summary_card.grid_columnconfigure(0, weight=1)
        summary_card.grid_columnconfigure(1, weight=1)

        self._sum_labels: Dict[str, tk.Label] = {}
        metrics = [
            ("delta", "SIZE DELTA", "--"),
            ("time", "COMPILE TIME", "--"),
            ("tasks", "KERNEL TASKS", "--"),
            ("mmu", "MMU PAGES", "--"),
        ]
        for idx, (key, title, default) in enumerate(metrics):
            r, c = divmod(idx, 2)
            cell = tk.Frame(summary_card, bg=THEME["bg_deep"], pady=3)
            cell.grid(row=r, column=c, sticky="ew", padx=(0 if c == 0 else 8, 0))
            tk.Label(cell, text=title, font=(self._f_section[0], 7, "bold"), bg=THEME["bg_deep"], fg=THEME["text_muted"], anchor="w").pack(fill="x")
            lbl = tk.Label(cell, text=default, font=self._f_mono, bg=THEME["bg_deep"], fg=THEME["text"], anchor="w")
            lbl.pack(fill="x")
            self._sum_labels[key] = lbl

    def _build_workspace(self) -> None:
        ws = tk.Frame(self._body, bg=THEME["bg_deep"])
        ws.grid(row=0, column=1, sticky="nsew")
        ws.grid_rowconfigure(2, weight=1)
        ws.grid_columnconfigure(0, weight=1)

        # Clean flat IDE Tab Strip (36px)
        tabbar = tk.Frame(ws, bg=THEME["bg_panel"], height=36)
        tabbar.grid(row=0, column=0, sticky="ew")
        tabbar.grid_propagate(False)
        tk.Frame(ws, height=1, bg=THEME["border"]).grid(row=1, column=0, sticky="ew")

        self._active_tab = "studio"
        self._tab_buttons: Dict[str, tuple[tk.Frame, tk.Label, tk.Frame]] = {}
        tab_defs = [
            ("studio", "Studio Editor"),
            ("arch", "Architecture"),
            ("cfg", "Control-Flow Graph"),
        ]
        for key, label in tab_defs:
            wrap = tk.Frame(tabbar, bg=THEME["bg_panel"], cursor="hand2")
            wrap.pack(side="left", fill="y", padx=(4, 0))
            lbl = tk.Label(
                wrap,
                text=label,
                font=self._f_small,
                bg=THEME["bg_panel"],
                fg=THEME["text_dim"],
                padx=14,
            )
            lbl.pack(fill="both", expand=True)
            underline = tk.Frame(wrap, height=2, bg=THEME["bg_panel"])
            underline.pack(fill="x", side="bottom")
            for w in (wrap, lbl):
                w.bind("<ButtonPress-1>", lambda _e, k=key: self._select_tab(k))
            self._tab_buttons[key] = (wrap, lbl, underline)

        # Right tab strip utilities
        util = tk.Frame(tabbar, bg=THEME["bg_panel"])
        util.pack(side="right", fill="y", padx=10)
        self._sidebar_btn = FlatButton(
            util,
            text="Hide Config",
            command=self._toggle_sidebar,
            font=self._f_small,
            padx=8,
            pady=2,
            bg=THEME["bg_header"],
        )
        self._sidebar_btn.pack(side="right", pady=6)
        tk.Label(
            util,
            text="Ctrl+Enter to Protect",
            font=self._f_small,
            bg=THEME["bg_panel"],
            fg=THEME["text_muted"],
            padx=10,
        ).pack(side="right", fill="y")

        # Content Stack
        self._stack = tk.Frame(ws, bg=THEME["bg_deep"])
        self._stack.grid(row=2, column=0, sticky="nsew")
        self._stack.grid_rowconfigure(0, weight=1)
        self._stack.grid_columnconfigure(0, weight=1)

        # View 1: Draggable Split Studio Editor
        self._view_studio = tk.Frame(self._stack, bg=THEME["bg_deep"])
        self._view_studio.grid(row=0, column=0, sticky="nsew")
        self._view_studio.grid_rowconfigure(0, weight=1)
        self._view_studio.grid_columnconfigure(0, weight=1)

        self._paned = tk.PanedWindow(
            self._view_studio,
            orient="horizontal",
            bg=THEME["border"],
            sashwidth=4,
            sashpad=0,
            sashrelief="flat",
            bd=0,
            showhandle=False,
        )
        self._paned.grid(row=0, column=0, sticky="nsew")

        self._in_pane = LuaCodePane(
            self._paned,
            title="vault_auth.lua",
            badge="Source Lua",
            code_font=self._f_code,
            ui_font=self._f_small,
            small_font=self._f_small,
            editable=True,
            default_wrap="none",
            on_cursor=self._on_cursor_moved,
        )
        self._in_pane.add_header_button("Clear", self._clear_input, self._f_small)

        self._out_pane = LuaCodePane(
            self._paned,
            title="protected_kernel.lua",
            badge="Ready",
            code_font=self._f_code,
            ui_font=self._f_small,
            small_font=self._f_small,
            editable=False,
            default_wrap="word",
        )
        self._out_wrap_btn = self._out_pane.add_header_button("Wrap: On", self._toggle_out_wrap, self._f_small)
        self._out_pane.add_header_button("Copy", self.copy_output, self._f_small)
        self._out_pane.set_text("-- Click 'Protect Kernel' (Ctrl+Enter) to compile a PawlObfuscator microkernel image.\n")

        self._paned.add(self._in_pane, minsize=280, stretch="always")
        self._paned.add(self._out_pane, minsize=280, stretch="always")

        # View 2: Structured Architecture Dashboard
        self._view_arch = TelemetryDashboard(
            self._stack,
            ui_font=self._f_ui,
            ui_bold=self._f_ui_bold,
            mono_font=self._f_mono,
            small_font=self._f_small,
            on_copy_json=self._copy_telemetry_json,
        )
        self._view_arch.grid(row=0, column=0, sticky="nsew")

        # View 3: Interactive Vector CFG Canvas
        self._view_cfg = CfgGraphCanvas(
            self._stack,
            ui_font=self._f_ui,
            mono_font=self._f_mono,
            small_font=self._f_small,
            on_copy_mermaid=self._copy_mermaid,
        )
        self._view_cfg.grid(row=0, column=0, sticky="nsew")

        self._select_tab("studio")

    def _build_statusbar(self) -> None:
        tk.Frame(self.root, height=1, bg=THEME["border"]).grid(row=2, column=0, sticky="sew")
        bar = tk.Frame(self.root, bg=THEME["bg_panel"], height=25)
        bar.grid(row=3, column=0, sticky="ew")
        bar.grid_propagate(False)

        self._led = tk.Canvas(bar, width=10, height=10, bg=THEME["bg_panel"], bd=0, highlightthickness=0)
        self._led.pack(side="left", padx=(12, 6), pady=7)
        self._led_id = self._led.create_oval(1, 1, 9, 9, fill=THEME["ok"], outline="")

        self._status_lbl = tk.Label(
            bar,
            text="Ready · Kernel preset",
            font=self._f_small,
            bg=THEME["bg_panel"],
            fg=THEME["text_dim"],
            anchor="w",
        )
        self._status_lbl.pack(side="left", fill="y")

        self._cursor_lbl = tk.Label(
            bar,
            text="Ln 1, Col 1  ·  Lua 5.1-5.4 / Luau  ·  UTF-8",
            font=self._f_small,
            bg=THEME["bg_panel"],
            fg=THEME["text_muted"],
            padx=12,
        )
        self._cursor_lbl.pack(side="right", fill="y")

    # ------------------------------------------------------------------
    # Helpers & Bindings
    # ------------------------------------------------------------------

    def _section_label(self, parent: tk.Misc, text: str) -> None:
        tk.Label(
            parent,
            text=text,
            font=self._f_section,
            bg=THEME["bg_panel"],
            fg=THEME["text_muted"],
            anchor="w",
        ).pack(fill="x", pady=(2, 4))

    def _divider(self, parent: tk.Misc) -> None:
        tk.Frame(parent, height=1, bg=THEME["border"]).pack(fill="x", pady=5)

    def _pointer_over_widget(self, event: tk.Event, container: tk.Misc) -> bool:
        try:
            x0 = container.winfo_rootx()
            y0 = container.winfo_rooty()
            return x0 <= event.x_root <= x0 + container.winfo_width() and y0 <= event.y_root <= y0 + container.winfo_height()
        except Exception:
            return False

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-Return>", lambda _e: self.run_protect())
        self.root.bind("<F5>", lambda _e: self.run_protect())
        self.root.bind("<Control-o>", lambda _e: self.open_file())
        self.root.bind("<Control-s>", lambda _e: self.save_file())
        self.root.bind("<Control-Shift-C>", lambda _e: self.copy_output())
        self.root.bind("<Control-Key-1>", lambda _e: self._select_tab("studio"))
        self.root.bind("<Control-Key-2>", lambda _e: self._select_tab("arch"))
        self.root.bind("<Control-Key-3>", lambda _e: self._select_tab("cfg"))

    def _set_status(self, message: str, tone: str = "ok") -> None:
        dot = {"ok": THEME["ok"], "busy": THEME["accent"], "err": THEME["err"], "warn": THEME["warn"]}.get(tone, THEME["ok"])
        self._led.itemconfigure(self._led_id, fill=dot)
        self._status_lbl.configure(text=message)

    def _on_cursor_moved(self, line: int, col: int) -> None:
        self._cursor_lbl.configure(text=f"Ln {line}, Col {col}  ·  Lua 5.1-5.4 / Luau  ·  UTF-8")

    def _select_tab(self, key: str) -> None:
        self._active_tab = key
        views = {"studio": self._view_studio, "arch": self._view_arch, "cfg": self._view_cfg}
        for k, (wrap, lbl, underline) in self._tab_buttons.items():
            active = k == key
            lbl.configure(
                fg=THEME["text"] if active else THEME["text_dim"],
                font=self._f_ui_bold if active else self._f_small,
            )
            underline.configure(bg=THEME["accent"] if active else THEME["bg_panel"])
        views[key].tkraise()

    def _toggle_sidebar(self) -> None:
        if self._sidebar_visible:
            self._sidebar_outer.grid_remove()
            self._sidebar_btn.configure(text="Show Config")
            self._sidebar_visible = False
        else:
            self._sidebar_outer.grid()
            self._sidebar_btn.configure(text="Hide Config")
            self._sidebar_visible = True

    def _toggle_out_wrap(self) -> None:
        mode = self._out_pane.toggle_wrap()
        self._out_wrap_btn.configure(text="Wrap: On" if mode != "none" else "Wrap: Off")

    def _on_seed_focus_in(self, _e: tk.Event) -> None:
        if self._seed_is_placeholder:
            self._seed_entry.delete(0, "end")
            self._seed_entry.configure(fg=THEME["text"])
            self._seed_is_placeholder = False

    def _on_seed_focus_out(self, _e: tk.Event) -> None:
        if not self._seed_entry.get().strip():
            self._seed_entry.delete(0, "end")
            self._seed_entry.insert(0, "auto")
            self._seed_entry.configure(fg=THEME["text_muted"])
            self._seed_is_placeholder = True

    def _randomize_seed(self) -> None:
        self._seed_is_placeholder = False
        self._seed_entry.delete(0, "end")
        self._seed_entry.insert(0, str(random.randint(1000, 999999)))
        self._seed_entry.configure(fg=THEME["text"])

    def _get_seed_value(self) -> Optional[int]:
        if self._seed_is_placeholder:
            return None
        raw = self._seed_entry.get().strip()
        if not raw or raw.lower() == "auto":
            return None
        return int(raw)

    def _on_preset_selected(self, label: str) -> None:
        self._preset = label.lower()
        cfg = get_preset(self._preset)
        self._v_mmu.set(cfg.enable_mmu_paging)
        self._v_shard.set(cfg.enable_string_sharding)
        self._v_split.set(cfg.enable_micro_splitting)
        self._v_antihook.set(cfg.enable_anti_hook)
        self._v_b85.set(cfg.enable_base85_blocks)
        self._v_minify.set(cfg.minify_runtime)
        self._v_page_size.set(cfg.mmu_page_size)
        self._v_tlb_cap.set(cfg.mmu_tlb_capacity)
        self._v_split_size.set(cfg.micro_split_size)
        self._v_decoys.set(cfg.decoy_process_count)
        self._update_strength_meter()
        self._set_status(f"Switched profile to {label}", "ok")

    def _update_strength_meter(self) -> None:
        level, title, desc = PRESET_DETAILS.get(self._preset, PRESET_DETAILS["kernel"])
        self._meter_canvas.delete("all")
        fill_colors = {1: "#64748B", 2: THEME["accent"], 3: THEME["ok"], 4: THEME["warn"]}
        active_col = fill_colors.get(level, THEME["accent"])
        seg_w, gap = 25, 4
        for idx in range(4):
            x0 = idx * (seg_w + gap)
            col = active_col if idx < level else THEME["bg_active"]
            self._meter_canvas.create_rectangle(x0, 1, x0 + seg_w, 5, fill=col, outline="")
        self._strength_lbl.configure(text=title)
        self._preset_desc_lbl.configure(text=desc)

    # ------------------------------------------------------------------
    # File / Sample / Compilation Workflows
    # ------------------------------------------------------------------

    def _show_samples_menu(self) -> None:
        x = self._sample_btn.winfo_rootx()
        y = self._sample_btn.winfo_rooty() + self._sample_btn.winfo_height() + 2
        self._samples_menu.tk_popup(x, y)

    def load_sample(self, filename: str) -> None:
        entry = SAMPLES.get(filename)
        if not entry:
            return
        _title, src = entry
        self._current_file = None
        self._in_pane.set_title(filename, "Sample")
        self._in_pane.set_text(src)
        self._set_status(f"Loaded sample {filename}", "ok")

    def _clear_input(self) -> None:
        self._in_pane.set_text("")
        self._set_status("Input buffer cleared", "ok")

    def build_config(self) -> ObfuscationConfig:
        seed_val = self._get_seed_value()
        cfg = get_preset(self._preset, seed=seed_val)
        cfg.enable_mmu_paging = bool(self._v_mmu.get())
        cfg.enable_string_sharding = bool(self._v_shard.get())
        cfg.enable_micro_splitting = bool(self._v_split.get())
        cfg.enable_opaque_predicates = bool(self._v_split.get())
        cfg.enable_anti_hook = bool(self._v_antihook.get())
        cfg.enable_base85_blocks = bool(self._v_b85.get())
        cfg.minify_runtime = bool(self._v_minify.get())
        cfg.mmu_page_size = int(self._v_page_size.get())
        cfg.mmu_tlb_capacity = int(self._v_tlb_cap.get())
        cfg.micro_split_size = int(self._v_split_size.get())
        decoys = int(self._v_decoys.get())
        cfg.enable_decoy_processes = decoys > 0
        cfg.decoy_process_count = decoys
        return cfg

    def _compile_initial_preview(self) -> None:
        try:
            src = self._in_pane.get_text()
            if not src.strip():
                return
            t0 = time.perf_counter()
            img = compile_to_kernel_image(src, get_preset("kernel", seed=42))
            ms = (time.perf_counter() - t0) * 1000.0
            self._last_image = img
            self._last_mermaid = ""
            self._view_cfg.set_image(img)
            self._view_arch.update_image(
                img,
                preset="kernel",
                input_bytes=len(src.encode("utf-8")),
                output_bytes=0,
                compile_ms=ms,
                json_dump=json.dumps({"preset": "kernel", "build_seed": img.build_seed, "protos": len(img.protos)}, indent=2),
            )
        except Exception:
            pass

    def run_protect(self) -> None:
        if self._building:
            return
        source = self._in_pane.get_text()
        if not source.strip():
            messagebox.showwarning("PawlObfuscator Studio", "Source Lua input is empty.")
            return
        try:
            cfg = self.build_config()
        except ValueError:
            messagebox.showerror("PawlObfuscator Studio", "Seed must be a valid integer or left blank for random.")
            return

        self._building = True
        self._active_workers += 1
        self._btn_protect.set_enabled(False, "Compiling…")
        self._set_status("Compiling Lua AST -> Micro-IR -> 7-Stage Kernel Passes…", "busy")

        def worker() -> None:
            t0 = time.perf_counter()
            try:
                report = obfuscate(source, cfg)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                telemetry = {
                    "preset": report.preset,
                    "build_seed": report.image.build_seed,
                    "compile_ms": round(elapsed_ms, 2),
                    "protos": report.protos,
                    "kernel_tasks": report.basic_blocks,
                    "instructions": report.instructions,
                    "constants": report.constants,
                    "mmu_pages": report.mmu_pages,
                    "entangled_decoys": report.decoy_processes,
                    "input_bytes": report.input_bytes,
                    "output_bytes": report.output_bytes,
                    "syscalls": report.syscalls,
                    "decoy_blocks": report.image.decoy_tasks,
                }
                telemetry_json = json.dumps(telemetry, indent=2)
                self._build_queue.put(("ok", report, elapsed_ms, telemetry_json))
            except Exception as exc:
                self._build_queue.put(("err", str(exc)))

        self._ensure_queue_polling()
        threading.Thread(target=worker, daemon=True).start()

    def _ensure_queue_polling(self) -> None:
        if self._poll_after_id is None:
            self._poll_after_id = self.root.after(25, self._poll_build_queue)

    def _poll_build_queue(self) -> None:
        self._poll_after_id = None
        while True:
            try:
                item = self._build_queue.get_nowait()
            except queue.Empty:
                break
            kind = item[0]
            if kind == "ok":
                _, report, elapsed_ms, telemetry_json = item
                self._active_workers = max(0, self._active_workers - 1)
                self._building = False
                self._btn_protect.set_enabled(True, "▶  Protect Kernel")
                self._last_image = report.image
                self._last_mermaid = ""
                out_name = "protected_kernel.lua"
                if self._current_file is not None:
                    out_name = self._current_file.with_suffix(".obf.lua").name
                self._out_pane.set_title(out_name, f"{report.preset.title()} · Seed {report.image.build_seed}")
                self._out_pane.set_output_code(report.output_code)

                self._sum_labels["delta"].configure(
                    text=f"{format_byte_size(report.input_bytes)} -> {format_byte_size(report.output_bytes)}"
                )
                self._sum_labels["time"].configure(text=f"{elapsed_ms:.1f} ms")
                self._sum_labels["tasks"].configure(text=f"{report.basic_blocks} ({report.protos}p)")
                self._sum_labels["mmu"].configure(text=f"{report.mmu_pages} ({report.constants}c)")

                self._view_arch.update_image(
                    report.image,
                    preset=report.preset,
                    input_bytes=report.input_bytes,
                    output_bytes=report.output_bytes,
                    compile_ms=elapsed_ms,
                    json_dump=telemetry_json,
                )
                self._view_cfg.set_image(report.image)
                self._set_status(
                    f"Kernel built ({report.preset}, seed={report.image.build_seed}) in {elapsed_ms:.1f} ms · "
                    f"{report.basic_blocks} tasks · {report.mmu_pages} MMU pages",
                    "ok",
                )
            elif kind == "err":
                _, err_msg = item
                self._active_workers = max(0, self._active_workers - 1)
                self._building = False
                self._btn_protect.set_enabled(True, "▶  Protect Kernel")
                self._set_status(f"Build error: {err_msg}", "err")
                messagebox.showerror("PawlObfuscator Compile Error", err_msg)
            elif kind == "batch":
                _, ok_count, total_count, errors, dst_root = item
                self._active_workers = max(0, self._active_workers - 1)
                self._set_status(f"Batch complete: {ok_count}/{total_count} scripts protected", "ok")
                if errors:
                    messagebox.showwarning("Batch Warnings", "\n".join(errors[:8]))
                else:
                    messagebox.showinfo("PawlObfuscator Studio", f"Protected {ok_count} script(s) into:\n{dst_root}")

        if self._active_workers > 0:
            self._poll_after_id = self.root.after(25, self._poll_build_queue)

    def open_file(self) -> None:
        path_str = filedialog.askopenfilename(
            title="Open Lua Script",
            filetypes=[("Lua Scripts", "*.lua *.luau"), ("All Files", "*.*")],
        )
        if not path_str:
            return
        p = Path(path_str)
        self._current_file = p
        self._in_pane.set_title(p.name, "File")
        self._in_pane.set_text(p.read_text(encoding="utf-8", errors="replace"))
        self._set_status(f"Opened {p.name}", "ok")

    def save_file(self) -> None:
        code = self._out_pane.get_full_text()
        if not code.strip() or code.startswith("-- Click 'Protect Kernel'"):
            messagebox.showinfo("PawlObfuscator Studio", "Run Protect Kernel before saving output.")
            return
        initial = "protected_kernel.obf.lua"
        if self._current_file is not None:
            initial = self._current_file.with_suffix(".obf.lua").name
        path_str = filedialog.asksaveasfilename(
            title="Save Protected Lua Script",
            initialfile=initial,
            defaultextension=".lua",
            filetypes=[("Lua Scripts", "*.lua"), ("All Files", "*.*")],
        )
        if not path_str:
            return
        Path(path_str).write_text(code, encoding="utf-8")
        self._set_status(f"Saved {Path(path_str).name}", "ok")

    def _set_clipboard(self, text: str) -> bool:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            return True
        except tk.TclError:
            self._set_status("Clipboard copy failed (payload too large or locked) — use Save .lua", "err")
            return False

    def copy_output(self) -> None:
        code = self._out_pane.get_full_text().strip()
        if not code:
            return
        if self._set_clipboard(code):
            nbytes = len(code) if code.isascii() else len(code.encode("utf-8"))
            self._set_status(f"Copied {format_byte_size(nbytes)} to clipboard", "ok")

    def _copy_telemetry_json(self) -> None:
        txt = self._view_arch.get_json()
        if txt and self._set_clipboard(txt):
            self._set_status("Copied telemetry JSON to clipboard", "ok")

    def _copy_mermaid(self) -> None:
        if not self._last_mermaid.strip():
            if self._last_image is None:
                return
            self._last_mermaid = format_mermaid_graph(self._last_image)
        if not self._last_mermaid.strip():
            return
        if self._set_clipboard(self._last_mermaid):
            self._set_status("Copied Mermaid CFG diagram to clipboard", "ok")

    def batch_folder(self) -> None:
        in_dir = filedialog.askdirectory(title="Select Folder Containing .lua Scripts")
        if not in_dir:
            return
        out_dir = filedialog.askdirectory(title="Select Output Folder for Protected .lua Scripts")
        if not out_dir:
            return
        try:
            cfg = self.build_config()
        except ValueError:
            messagebox.showerror("PawlObfuscator Studio", "Seed must be a valid integer.")
            return

        src_root = Path(in_dir)
        dst_root = Path(out_dir)
        lua_files = [f for f in src_root.rglob("*.lua") if not f.name.endswith(".obf.lua")]
        if not lua_files:
            messagebox.showinfo("PawlObfuscator Studio", "No .lua files found in selected folder.")
            return

        def batch_worker() -> None:
            ok_count = 0
            errors = []
            for f in lua_files:
                rel = f.relative_to(src_root)
                target = dst_root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    rep = obfuscate(f.read_text(encoding="utf-8"), cfg)
                    target.write_text(rep.output_code, encoding="utf-8")
                    ok_count += 1
                except Exception as exc:
                    errors.append(f"{rel}: {exc}")

            self._build_queue.put(("batch", ok_count, len(lua_files), errors, dst_root))

        self._active_workers += 1
        self._ensure_queue_polling()
        self._set_status(f"Batch protecting {len(lua_files)} scripts…", "busy")
        threading.Thread(target=batch_worker, daemon=True).start()


def launch_gui() -> int:
    """Launch the zero-dependency PawlObfuscator Studio Desktop Workbench."""
    _enable_windows_dpi_awareness()
    root = tk.Tk()
    PawlObfuscatorWorkbench(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(launch_gui())
