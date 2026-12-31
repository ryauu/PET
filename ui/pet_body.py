"""Floating transparent Tkinter Canvas desktop pet body (single-threaded, no SQL)."""

from __future__ import annotations

import datetime
import random
import sys
import time
import tkinter as tk
import traceback
from collections.abc import Callable
from pathlib import Path

from tkinter import font as tkfont
from tkinter import messagebox

from core import app_paths
from core.body_state import BodyState
from core.clock import AdjustableClock
from core.engine import Engine, Reply
from sensors import screen_workarea, startup_reg
from ui import bubble_view
from ui import character_painter as cp
from ui import climb_motion
from ui import pet_canvas, pet_geometry
from ui import settings_store
from ui import skin as skin_mod
from ui import ui_config as cfg
from ui.character_dialog import CharacterDialog
from ui.context_menu import PetContextMenu
from ui.debug_panel import DebugPanel, DebugPreviewController
from ui.settings_window import SettingsWindow

DEFAULT_ERROR_LOG = Path(__file__).resolve().parent.parent / "storage" / "error.log"


def _log_error_traceback(tb_text: str, log_path: Path = DEFAULT_ERROR_LOG) -> Path:
    return app_paths.append_rotating_log(tb_text, log_path)


class PetBodyWindow:
    """Floating Tkinter desktop object implementing BodyRenderer over root.after()."""

    def __init__(
        self,
        engine: Engine,
        *,
        clock: AdjustableClock | None = None,
        is_real_db: bool = True,
        on_close: Callable[[], None] | None = None,
        error_log_path: Path | str | None = None,
        initial_greeting: str | None = None,
        config_path: Path | str | None = None,
        characters_dir: Path | str | None = None,
    ) -> None:
        self.engine = engine
        self.clock = clock
        self.is_real_db = bool(is_real_db)
        self.on_close = on_close
        self._config_path = config_path
        self._characters_dir = cp.get_characters_dir(characters_dir)
        self.error_log_path = (
            Path(error_log_path) if error_log_path is not None else app_paths.get_log_file_path()
        )
        self._last_tk_err_dialog_mono: float = -999.0
        self._closed = False
        self._hidden = False
        self._phase = 0
        self._facing = -1
        self._is_moving = False
        self._walk_ticks_left = cfg.WALK_PAUSE_MIN_TICKS
        self._tilt_offset = 0.0
        self._rng = random.Random()
        self._last_tick_mono = time.monotonic()
        self._last_floor_poll_mono = self._last_tick_mono
        self._debug_floor_override = False
        self._deferred_floor_change = False
        self._walk_taskbar = settings_store.load_walk_taskbar(
            self._config_path,
            log_path=self.error_log_path,
        )
        self._allow_window_climb = climb_motion.load_allow_window_climb(self._config_path)
        self._playful_climb = climb_motion.load_playful_climb(self._config_path)
        self._drop_fall = climb_motion.load_drop_fall(self._config_path)
        self.climb = climb_motion.ClimbController(rng=self._rng)

        self._anim_timer_id: str | None = None
        self._bubble_timer_id: str | None = None
        self._bubble_fade_timer_id: str | None = None
        self._bubble_leave_timer_id: str | None = None
        self._bubble_ctrl = bubble_view.BubbleStateController()
        self._bubble_full_text = ""
        self._bubble_display_text = ""
        self._bubble_was_truncated = False
        self._bubble_has_actions = False
        self._bubble_tail_side = "bottom"
        self._bubble_tail_anchor_ratio = 0.5
        self._bubble_w = 0
        self._bubble_h = 0
        self._bubble_actions_size: tuple[int, int] = (0, 0)
        self._input_borderless = skin_mod.load_input_borderless(self._config_path)
        requested_theme = skin_mod.load_frame_theme(self._config_path)
        self._chat_skin = skin_mod.PngWallSkin(theme=requested_theme, log_path=self.error_log_path)
        self._frame_theme = self._chat_skin.theme_name
        self._chat_history = skin_mod.ChatHistoryBuffer()
        if initial_greeting:
            self._chat_history.add(app_paths.APP_NAME, str(initial_greeting))
        self._history_expanded = False
        self._teach_open = False
        self._teach_label_text = "Câu đúng:"
        self._input_focus_timer_id: str | None = None
        self._input_w = cfg.INPUT_POPUP_WIDTH
        self._input_h = cfg.INPUT_POPUP_HEIGHT
        self._input_inner_w = 318
        self._input_inner_h = 66
        self._input_insets = skin_mod.SkinInsets(0, 0, 0, 0)
        self._input_photo_item: int | None = None
        self._input_inner_item: int | None = None
        self._input_entry_item: int | None = None
        self._input_teach_item: int | None = None
        self._input_history_item: int | None = None
        self._input_photo_ref: object | None = None
        self._input_layout_slots: dict[str, tuple[int, int, int, int]] = {}
        self._input_ui_bounds: tuple[float, float, float, float] | None = None
        self._history_scrollbar_visible: bool = False
        self._hist_sb_zone_rect: tuple[int, int, int, int] | None = None
        self._hist_sb_rect: tuple[int, int, int, int] | None = None
        self._hist_sb_track_rect: tuple[float, float, float, float] | None = None
        self._hist_sb_thumb_rect: tuple[float, float, float, float] | None = None
        self._hist_sb_thumb_color: str = ""
        self._hist_sb_drag: tuple[float, float, float] | None = None
        self._hist_sb_hover: bool = False
        self._hist_sb_expanded: bool = False
        self._hist_sb_arrow_hold: int | None = None
        self._hist_sb_arrow_timer_id: str | None = None
        self._hist_sb_leave_timer_id: str | None = None
        self._hist_prev_entries: list[tuple[str, str]] = []
        self._hist_prev_bubble_heights: list[int] = []
        self._history_bubble_items: list[dict[str, object]] = []
        self._hist_bg_photo_ref: object | None = None
        self._hist_bg_item: int | None = None
        self._hist_area_rect: tuple[int, int, int, int] | None = None
        self._hist_content_h: int = 0
        self._hist_copy_menu: tk.Menu | None = None
        self._input_btn_photo_refs: list[object] = []
        self._input_btn_rects: dict[str, tuple[float, float, float, float]] = {}
        self._hist_yview: tuple[float, float] = (0.0, 1.0)
        self._fallback_history_sb: tk.Canvas | None = None
        self.history_scroll = None
        self._drag_origin: tuple[int, int, int, int] | None = None
        self._drag_moved = False

        self.preview = DebugPreviewController()
        self.debug_panel: DebugPanel | None = None
        self.character_dialog: CharacterDialog | None = None
        self.settings_window: SettingsWindow | None = None
        requested_char = cp.load_character_selection(self._config_path)
        self.painter, self._character_id = cp.build_painter(
            requested_char,
            characters_dir=self._characters_dir,
        )
        self._current_state = self.engine.get_body_state(bubble_text=initial_greeting)

        self.root = tk.Tk()
        self.root.report_callback_exception = self._on_tk_callback_exception
        self.root.title(cfg.PET_WINDOW_TITLE)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=cfg.TRANSPARENT_KEY)
        try:
            self.root.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
        except tk.TclError:
            pass
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self._dpi_scale = screen_workarea.get_dpi_scale()
        self._pet_size = settings_store.load_pet_size(
            self._config_path,
            log_path=self.error_log_path,
        )
        self._pet_scale = float(cfg.PET_SIZE_SCALES[self._pet_size])
        self._canvas_size = pet_geometry.compute_canvas_size(self._pet_scale, self._dpi_scale)

        self.floor_tracker = climb_motion.FloorTracker(self._raw_work_area())
        work_area = self._work_area()
        wa_l, wa_t, wa_r, wa_b = work_area
        self._pet_x = wa_r - self._canvas_size - 48
        self._pet_y = wa_b - self._canvas_size
        self._pet_x, self._pet_y = pet_canvas.clamp_position(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._canvas_size,
            work_area,
        )
        self.root.geometry(
            f"{self._canvas_size}x{self._canvas_size}+{self._pet_x}+{self._pet_y}"
        )

        self.canvas = tk.Canvas(
            self.root,
            width=self._canvas_size,
            height=self._canvas_size,
            bg=cfg.TRANSPARENT_KEY,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<ButtonPress-1>", self._on_left_press)
        self.canvas.bind("<B1-Motion>", self._on_left_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_left_release)
        self.canvas.bind("<Button-3>", self._on_right_click)

        # Comic-style speech bubble Toplevel (Canvas polygon + -transparentcolor + -alpha + WS_EX_NOACTIVATE)
        self._bubble_font = tkfont.Font(
            root=self.root,
            family=cfg.BUBBLE_FONT_FAMILY,
            size=-max(10, round(cfg.BUBBLE_FONT_BASE_PX * self._dpi_scale)),
        )
        self._bubble_pill_font = tkfont.Font(
            root=self.root,
            family=cfg.BUBBLE_FONT_FAMILY,
            size=-max(9, round(cfg.BUBBLE_PILL_FONT_BASE_PX * self._dpi_scale)),
        )
        self.bubble_win = tk.Toplevel(self.root)
        self.bubble_win.withdraw()
        self.bubble_win.overrideredirect(True)
        self.bubble_win.attributes("-topmost", True)
        self.bubble_win.configure(bg=cfg.TRANSPARENT_KEY)
        try:
            self.bubble_win.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
        except tk.TclError:
            pass
        try:
            self.bubble_win.wm_attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        self.bubble_canvas = tk.Canvas(
            self.bubble_win,
            bg=cfg.TRANSPARENT_KEY,
            highlightthickness=0,
            bd=0,
        )
        self.bubble_canvas.pack(fill=tk.BOTH, expand=True)
        self.bubble_actions = tk.Frame(
            self.bubble_canvas,
            bg=cfg.COLOR_BUBBLE_BG,
            bd=0,
            highlightthickness=0,
        )
        self.bubble_canvas.bind("<Enter>", self._on_bubble_enter)
        self.bubble_canvas.bind("<Leave>", self._on_bubble_leave)
        self.bubble_win.bind("<Enter>", self._on_bubble_enter)
        self.bubble_win.bind("<Leave>", self._on_bubble_leave)
        self.bubble_win.update_idletasks()
        bubble_view.apply_noactivate(self.bubble_win)

        # Pre-rendered PNG wall-framed chat input (borderless by default; -toolwindow fallback via config)
        pal = self._chat_skin.palette
        tc = self._chat_skin.theme_colors
        _bucket_pct, self._input_scale = skin_mod.select_dpi_bucket(self._dpi_scale)
        if self._dpi_scale > (max(cfg.INPUT_FRAME_DPI_BUCKETS) / 100.0):
            try:
                _log_error_traceback(
                    f"[INFO] DPI {round(self._dpi_scale * 100)}% vượt 200%; dùng bộ ảnh khung 200% và kẹp tỉ lệ ở 2.0.\n",
                    self.error_log_path,
                )
            except OSError:
                pass

        self._input_font = tkfont.Font(
            root=self.root,
            family=cfg.BUBBLE_FONT_FAMILY,
            size=-max(10, round(cfg.INPUT_FONT_BASE_PX * self._input_scale)),
        )
        self._input_small_font = tkfont.Font(
            root=self.root,
            family=cfg.BUBBLE_FONT_FAMILY,
            size=-max(9, round(cfg.INPUT_SMALL_FONT_BASE_PX * self._input_scale)),
        )
        self._input_close_font = tkfont.Font(
            root=self.root,
            family=cfg.BUBBLE_FONT_FAMILY,
            size=-max(10, round(12 * self._input_scale)),
            weight="bold",
        )

        self.input_win = tk.Toplevel(self.root)
        self.input_win.withdraw()
        self.input_win.title(cfg.PET_WINDOW_TITLE)
        self.input_win.attributes("-topmost", True)
        self.input_win.resizable(False, False)
        self.input_win.protocol("WM_DELETE_WINDOW", self._hide_input_popup)
        self.input_win.bind("<Escape>", lambda _e: self._hide_input_popup())

        self._teach_mode: str = "sai_wrong"
        self._teach_word: str | None = None

        s_in = self._input_scale
        pad_x = max(3, round(4 * s_in))
        pad_y = max(2, round(2 * s_in))
        gap_y = max(2, round(2 * s_in))

        if self._input_borderless:
            self.input_win.overrideredirect(True)
            self.input_win.configure(bg=cfg.TRANSPARENT_KEY)
            try:
                self.input_win.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
            except tk.TclError:
                pass
            self.input_bg_canvas: tk.Canvas | None = tk.Canvas(
                self.input_win,
                bg=cfg.TRANSPARENT_KEY,
                highlightthickness=0,
                bd=0,
            )
            self.input_bg_canvas.pack(fill=tk.BOTH, expand=True)
            self.input_bg_canvas.bind("<MouseWheel>", self._on_history_mousewheel_canvas)
            self.input_bg_canvas.bind("<Motion>", self._on_input_canvas_motion)
            self.input_bg_canvas.bind("<Leave>", self._on_input_canvas_leave)
            self.input_bg_canvas.bind("<ButtonPress-1>", self._on_input_canvas_press)
            self.input_bg_canvas.bind("<B1-Motion>", self._on_hist_sb_canvas_motion)
            self.input_bg_canvas.bind("<ButtonRelease-1>", self._on_hist_sb_canvas_release)
            # NO opaque input_inner in borderless mode so textured stone PNG shows through everywhere.
            self.input_inner: tk.Frame | None = None
            self.input_header: tk.Frame | None = None
            self.history_toggle_btn: tk.Button | None = None
            self.input_close_btn: tk.Button | None = None
            self.teach_label: tk.Label | None = None
            self.teach_save_btn: tk.Button | None = None
            self.teach_cancel_btn: tk.Button | None = None
            self.input_row: tk.Frame | None = None
            self.input_send_btn: tk.Button | None = None

            self.history_frame = tk.Frame(
                self.input_bg_canvas,
                bg=tc["panel"],
                bd=0,
                highlightthickness=0,
            )
            self.history_frame.pack_propagate(False)
            self.history_scroll = None
            self.history_canvas = tk.Canvas(
                self.history_frame,
                width=1,
                height=1,
                bg=tc["panel"],
                highlightthickness=0,
                bd=0,
                yscrollcommand=self._on_history_yscroll,
            )
            self.history_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            self.history_canvas.bind("<MouseWheel>", self._on_history_mousewheel)
            self.history_frame.bind("<MouseWheel>", self._on_history_mousewheel)
            self._refresh_history_view()

            # teach_frame wraps only borderless teach_entry; Canvas draws label + Save/Cancel buttons.
            self.teach_frame = tk.Frame(
                self.input_bg_canvas,
                bg=tc["field"],
                bd=0,
                highlightthickness=0,
            )
            self.teach_entry = tk.Entry(
                self.teach_frame,
                width=8,
                bg=tc["field"],
                fg=tc["text"],
                insertbackground=tc["text"],
                font=self._input_small_font,
                relief=tk.FLAT,
                bd=0,
                highlightthickness=0,
            )
            self.teach_entry.pack(fill=tk.BOTH, expand=True)
            self.teach_entry.bind("<Return>", self._on_teach_submit)
            self.teach_entry.bind("<Escape>", lambda _e: self._cancel_teach_box())

            self.entry = tk.Entry(
                self.input_bg_canvas,
                width=10,
                bg=tc["field"],
                fg=tc["text"],
                insertbackground=tc["text"],
                font=self._input_font,
                relief=tk.FLAT,
                bd=0,
                highlightthickness=0,
            )
            self.entry.bind("<Return>", self._on_send)
            self.entry.bind("<Escape>", lambda _e: self._hide_input_popup())
            self._entry_placeholder = tk.Label(
                self.entry,
                text=cfg.INPUT_PLACEHOLDER_TEXT,
                bg=tc["field"],
                fg=tc["placeholder"],
                font=self._input_font,
                bd=0,
                highlightthickness=0,
                anchor="w",
                cursor="xterm",
            )
            self._entry_placeholder.bind("<Button-1>", self._on_placeholder_click)
            self.entry.bind("<KeyRelease>", lambda _e: self._sync_entry_placeholder())
            self.entry.bind("<FocusIn>", lambda _e: self._sync_entry_placeholder())
        else:
            try:
                self.input_win.attributes("-toolwindow", True)
            except tk.TclError:
                pass
            self.input_win.configure(bg=tc["panel"])
            self.input_bg_canvas = None
            self.input_inner = tk.Frame(
                self.input_win,
                bg=tc["panel"],
                bd=1,
                relief=tk.SOLID,
                highlightthickness=0,
            )
            self.input_inner.pack(fill=tk.BOTH, expand=True)

            # Compact header: History toggle (left) + flat × close button (right)
            self.input_header = tk.Frame(self.input_inner, bg=tc["panel"], bd=0, highlightthickness=0)
            self.input_header.pack(fill=tk.X, padx=pad_x, pady=(pad_y, 0))
            self.history_toggle_btn = tk.Button(
                self.input_header,
                text="Lịch sử ▾",
                bg=tc["button"],
                activebackground=pal.btn_hover_bg,
                fg=tc["text"],
                activeforeground=tc["text"],
                font=self._input_small_font,
                relief=tk.SOLID,
                bd=1,
                padx=max(4, round(6 * s_in)),
                pady=0,
                highlightthickness=0,
                takefocus=0,
                cursor="hand2",
                command=self._toggle_history_view,
            )
            self.history_toggle_btn.pack(side=tk.LEFT)
            self.input_close_btn = tk.Button(
                self.input_header,
                text="×",
                bg=tc["button"],
                activebackground=pal.close_hover_bg,
                fg=tc["text"],
                activeforeground=tc["text"],
                font=self._input_close_font,
                relief=tk.SOLID,
                bd=1,
                padx=max(3, round(4 * s_in)),
                pady=0,
                highlightthickness=0,
                takefocus=0,
                cursor="hand2",
                command=self._hide_input_popup,
            )
            self.input_close_btn.pack(side=tk.RIGHT)

            # Expandable RAM-only history drawer (hidden by default)
            self.history_frame = tk.Frame(
                self.input_inner,
                bg=tc["panel"],
                height=round(82 * s_in),
                bd=1,
                relief=tk.SOLID,
                highlightthickness=0,
            )
            self.history_frame.pack_propagate(False)
            self.history_scroll = None
            self._fallback_history_sb = tk.Canvas(
                self.history_frame,
                width=max(10, round(cfg.SCROLLBAR_ZONE_WIDTH_PX * s_in)),
                bg=tc["panel"],
                highlightthickness=0,
                bd=0,
            )
            self._fallback_history_sb.bind("<MouseWheel>", self._on_history_mousewheel)
            self.history_canvas = tk.Canvas(
                self.history_frame,
                width=1,
                height=1,
                bg=tc["panel"],
                highlightthickness=0,
                bd=0,
                yscrollcommand=self._on_history_yscroll,
            )
            self.history_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            self.history_canvas.bind("<MouseWheel>", self._on_history_mousewheel)
            self.history_frame.bind("<MouseWheel>", self._on_history_mousewheel)
            self._refresh_history_view()

            # Inline teach/correction row (NEVER closes history drawer!)
            self.teach_frame = tk.Frame(self.input_inner, bg=tc["panel"], bd=0, highlightthickness=0)
            self.teach_label = tk.Label(
                self.teach_frame,
                text="Câu đúng:",
                bg=tc["panel"],
                fg=tc["label"],
                font=self._input_small_font,
            )
            self.teach_label.pack(side=tk.LEFT, padx=(0, max(2, round(3 * s_in))))
            self.teach_entry = tk.Entry(
                self.teach_frame,
                width=8,
                bg=tc["field"],
                fg=tc["text"],
                insertbackground=tc["text"],
                font=self._input_small_font,
                relief=tk.SOLID,
                bd=1,
                highlightthickness=0,
            )
            self.teach_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
            self.teach_entry.bind("<Return>", self._on_teach_submit)
            self.teach_entry.bind("<Escape>", lambda _e: self._cancel_teach_box())
            self.teach_save_btn = tk.Button(
                self.teach_frame,
                text="Lưu",
                bg=tc["button"],
                activebackground=pal.btn_hover_bg,
                fg=tc["text"],
                activeforeground=tc["text"],
                font=self._input_small_font,
                relief=tk.SOLID,
                bd=1,
                padx=max(3, round(5 * s_in)),
                pady=0,
                highlightthickness=0,
                takefocus=0,
                cursor="hand2",
                command=self._on_teach_submit,
            )
            self.teach_save_btn.pack(side=tk.LEFT, padx=(max(2, round(3 * s_in)), 0))
            self.teach_cancel_btn = tk.Button(
                self.teach_frame,
                text="Hủy",
                bg=tc["button"],
                activebackground=pal.btn_hover_bg,
                fg=tc["text"],
                activeforeground=tc["text"],
                font=self._input_small_font,
                relief=tk.SOLID,
                bd=1,
                padx=max(3, round(5 * s_in)),
                pady=0,
                highlightthickness=0,
                takefocus=0,
                cursor="hand2",
                command=self._cancel_teach_box,
            )
            self.teach_cancel_btn.pack(side=tk.LEFT, padx=(max(2, round(2 * s_in)), 0))

            # Bottom compact input row
            self.input_row = tk.Frame(self.input_inner, bg=tc["panel"], bd=0, highlightthickness=0)
            self.input_row.pack(fill=tk.X, padx=pad_x, pady=(gap_y, pad_y))
            self.entry = tk.Entry(
                self.input_row,
                width=12,
                bg=tc["field"],
                fg=tc["text"],
                insertbackground=tc["text"],
                font=self._input_font,
                relief=tk.SOLID,
                bd=1,
                highlightthickness=0,
            )
            self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
            self.entry.bind("<Return>", self._on_send)
            self.entry.bind("<Escape>", lambda _e: self._hide_input_popup())
            self._entry_placeholder = tk.Label(
                self.entry,
                text=cfg.INPUT_PLACEHOLDER_TEXT,
                bg=tc["field"],
                fg=tc["placeholder"],
                font=self._input_font,
                bd=0,
                highlightthickness=0,
                anchor="w",
                cursor="xterm",
            )
            self._entry_placeholder.bind("<Button-1>", self._on_placeholder_click)
            self.entry.bind("<KeyRelease>", lambda _e: self._sync_entry_placeholder())
            self.entry.bind("<FocusIn>", lambda _e: self._sync_entry_placeholder())
            self.input_send_btn = tk.Button(
                self.input_row,
                text="Gửi",
                bg=tc["button"],
                activebackground=pal.btn_hover_bg,
                fg=tc["text"],
                activeforeground=tc["text"],
                font=self._input_small_font,
                relief=tk.SOLID,
                bd=1,
                padx=max(5, round(7 * s_in)),
                pady=0,
                highlightthickness=0,
                takefocus=0,
                cursor="hand2",
                command=self._on_send,
            )
            self.input_send_btn.pack(side=tk.LEFT, padx=(max(3, round(4 * s_in)), 0))

        self.input_win.bind("<FocusOut>", self._on_input_focus_out)
        self.entry.bind("<FocusOut>", self._on_input_focus_out_entry)
        self.teach_entry.bind("<FocusOut>", self._on_input_focus_out)
        self.entry.bind("<Prior>", lambda _e: self._on_history_page_key(-1))
        self.entry.bind("<Next>", lambda _e: self._on_history_page_key(1))
        self.teach_entry.bind("<Prior>", lambda _e: self._on_history_page_key(-1))
        self.teach_entry.bind("<Next>", lambda _e: self._on_history_page_key(1))
        self._sync_entry_placeholder()
        self._update_history_scrollbar()
        self._apply_input_frame()
        self.input_win.withdraw()

        # Floating circular restore dot (shown only when pet is hidden)
        self.restore_win = tk.Toplevel(self.root)
        self.restore_win.overrideredirect(True)
        self.restore_win.attributes("-topmost", True)
        self.restore_win.configure(bg=cfg.TRANSPARENT_KEY)
        try:
            self.restore_win.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
        except tk.TclError:
            pass
        self.restore_canvas = tk.Canvas(
            self.restore_win,
            width=cfg.RESTORE_DOT_SIZE,
            height=cfg.RESTORE_DOT_SIZE,
            bg=cfg.TRANSPARENT_KEY,
            highlightthickness=0,
            bd=0,
        )
        self.restore_canvas.pack(fill=tk.BOTH, expand=True)
        s = cfg.RESTORE_DOT_SIZE
        self.restore_canvas.create_oval(
            2,
            2,
            s - 2,
            s - 2,
            fill=cfg.COLOR_RESTORE_BG,
            outline=cfg.COLOR_RESTORE_RING,
            width=2,
        )
        self.restore_canvas.create_text(
            s // 2,
            s // 2,
            text="●",
            fill=cfg.COLOR_RESTORE_TEXT,
            font=("Segoe UI", 12, "bold"),
        )
        self.restore_canvas.bind("<Button-1>", lambda _e: self.show_pet())
        self.restore_win.withdraw()

        # Right-click context menu (slimmed for slice-4f.1; toggles live inside SettingsWindow)
        self._allow_climb_var = tk.BooleanVar(value=self._allow_window_climb)
        self._playful_climb_var = tk.BooleanVar(value=self._playful_climb)
        self._drop_fall_var = tk.BooleanVar(value=self._drop_fall)
        self._night_theme_var = tk.BooleanVar(value=(self._frame_theme == "night"))

        self.menu = PetContextMenu(
            self.root,
            skin=self._chat_skin,
            dpi_scale=self._dpi_scale,
            work_area_provider=self._work_area,
            on_reopen_request=self._reopen_menu_if_on_pet,
        )
        self.menu.add_command(label="Nói chuyện", command=self._show_input_popup)
        self.menu.add_command(label="Nhật ký", command=lambda: self._dispatch("/nhatky"))
        self.menu.add_command(label="Nhân vật...", command=self._open_character_dialog)
        self.menu.add_command(label="Cài đặt...", command=self._open_settings_window)
        self.menu.add_command(label="Ẩn pet", command=self.hide_pet)
        if self.engine.debug:
            self.menu.add_command(label="Bảng debug", command=self._open_debug_panel)
        self.menu.add_separator()
        self.menu.add_command(
            label=f"{app_paths.APP_NAME} v{app_paths.APP_VERSION}",
            state=tk.DISABLED,
        )
        self.menu.add_command(label="Thoát", command=self.close)

        self.render(self._current_state)
        self._schedule_tick()

    def _own_hwnds(self) -> set[int]:
        hwnds: set[int] = set()
        candidates: list[object] = [
            getattr(self, "root", None),
            getattr(self, "bubble_win", None),
            getattr(self, "input_win", None),
            getattr(self, "restore_win", None),
        ]
        if getattr(self, "debug_panel", None) is not None:
            candidates.append(getattr(self.debug_panel, "win", None))
        if getattr(self, "character_dialog", None) is not None:
            candidates.append(getattr(self.character_dialog, "win", None))
        for win in candidates:
            if win is None:
                continue
            try:
                hwnds.add(int(win.winfo_id()))  # type: ignore[attr-defined]
            except Exception:
                pass
            try:
                frame_hex = win.frame()  # type: ignore[attr-defined]
                if frame_hex:
                    hwnds.add(int(str(frame_hex), 16))
            except Exception:
                pass
        return hwnds

    def _raw_work_area(self) -> tuple[int, int, int, int]:
        wa = screen_workarea.get_effective_work_area(
            own_hwnds=self._own_hwnds(),
            tolerance_px=cfg.FLOOR_FULLSCREEN_TOLERANCE_PX,
        )
        if wa is not None:
            l, t, r, b = wa
            out = (
                l + cfg.WORK_AREA_MARGIN,
                t + cfg.WORK_AREA_MARGIN,
                r - cfg.WORK_AREA_MARGIN,
                b - cfg.WORK_AREA_MARGIN,
            )
        else:
            sw = max(400, int(self.root.winfo_screenwidth()))
            sh = max(300, int(self.root.winfo_screenheight()))
            out = (cfg.WORK_AREA_MARGIN, cfg.WORK_AREA_MARGIN, sw - cfg.WORK_AREA_MARGIN, sh - 48)
        if self._debug_floor_override:
            info = screen_workarea.get_primary_monitor_info()
            mon_b = (info[0][3] - cfg.WORK_AREA_MARGIN) if info is not None else out[3]
            if mon_b > out[3]:
                out = (out[0], out[1], out[2], mon_b)
            else:
                out = (out[0], out[1], out[2], out[3] + cfg.FLOOR_DEBUG_OFFSET_PX)
        return out

    def _work_area(self) -> tuple[int, int, int, int]:
        tracker = getattr(self, "floor_tracker", None)
        if tracker is not None:
            return tracker.confirmed_work_area
        return self._raw_work_area()

    def _get_input_outer_rect(self) -> tuple[int, int, int, int] | None:
        """Return outer screen bounds (including frame/titlebar) of input_win if mapped."""
        input_win = getattr(self, "input_win", None)
        if input_win is None:
            return None
        try:
            if not input_win.winfo_ismapped():
                return None
            input_win.update_idletasks()
            ix = int(input_win.winfo_x())
            iy = int(input_win.winfo_y())
            if getattr(self, "_input_borderless", False):
                iw = int(getattr(self, "_input_w", 0) or input_win.winfo_width())
                ih = int(getattr(self, "_input_h", 0) or input_win.winfo_height())
                return (ix, iy, ix + iw, iy + ih)
            iw = max(cfg.INPUT_POPUP_WIDTH, int(input_win.winfo_width()))
            ih = max(cfg.INPUT_POPUP_HEIGHT, int(input_win.winfo_height()))
            rx = int(input_win.winfo_rootx())
            ry = int(input_win.winfo_rooty())
            border_x = max(0, rx - ix) if rx >= ix else 0
            top = min(iy, ry)
            right = (rx + iw + border_x) if rx >= ix else (ix + iw)
            bottom = (ry + ih + border_x) if ry >= iy else (iy + ih)
            return (min(ix, rx), top, right, bottom)
        except Exception:
            return None

    def _reposition_popups(self) -> None:
        try:
            if self.input_win.winfo_ismapped():
                self._position_input_popup()
        except Exception:
            pass
        try:
            if self.bubble_win.winfo_ismapped():
                bw = int(getattr(self, "_bubble_w", 0) or 0) or max(120, self.bubble_win.winfo_width())
                bh = int(getattr(self, "_bubble_h", 0) or 0) or max(40, self.bubble_win.winfo_height())
                bx, by = pet_canvas.compute_bubble_position(
                    self._pet_x,
                    self._pet_y,
                    self._canvas_size,
                    self._canvas_size,
                    bw,
                    bh,
                    self._work_area(),
                    avoid_rect=self._get_input_outer_rect(),
                )
                b_canvas = getattr(self, "bubble_canvas", None)
                if b_canvas is not None:
                    new_side, new_ratio = bubble_view.compute_tail_placement(
                        self._pet_x,
                        self._pet_y,
                        self._canvas_size,
                        self._canvas_size,
                        bx,
                        by,
                        bw,
                        bh,
                    )
                    old_side = getattr(self, "_bubble_tail_side", "bottom")
                    old_ratio = float(getattr(self, "_bubble_tail_anchor_ratio", 0.5))
                    if new_side != old_side or abs(new_ratio - old_ratio) * bw >= 4.0:
                        self._bubble_tail_side = new_side
                        self._bubble_tail_anchor_ratio = new_ratio
                        self._render_bubble_canvas()
                self.bubble_win.geometry(f"{bw}x{bh}+{bx}+{by}")
        except Exception:
            pass

    def _apply_confirmed_floor(
        self,
        prev_wa: tuple[int, int, int, int],
        new_wa: tuple[int, int, int, int],
    ) -> None:
        nx, ny, new_moving, deferred = climb_motion.apply_floor_change(
            self.climb,
            prev_work_area=prev_wa,
            new_work_area=new_wa,
            pet_x=self._pet_x,
            pet_y=self._pet_y,
            canvas_size=self._canvas_size,
            is_walking=self._is_moving,
            dragging=(self._drag_origin is not None),
            hidden=self._hidden,
        )
        if deferred:
            self._deferred_floor_change = True
            return
        self._deferred_floor_change = False
        moved = (nx, ny) != (self._pet_x, self._pet_y)
        self._pet_x, self._pet_y = nx, ny
        self._is_moving = new_moving
        if not new_moving:
            self._tilt_offset = 0.0
        if moved:
            self.root.geometry(f"+{nx}+{ny}")
            self._reposition_popups()

    def render(self, state: BodyState) -> None:
        """Render BodyState onto the Canvas and optional BubblePopup."""
        if self._closed:
            return
        self._current_state = state
        shown = self.preview.resolve(state)
        blink = (self._phase % cfg.BLINK_EVERY_TICKS) == 0
        self.painter.draw(
            self.canvas,
            shown,
            phase=self._phase,
            facing=self._facing,
            blink=blink,
            tilt_offset=self._tilt_offset,
            is_moving=False,
            climb_mode=self.climb.state.mode,
            wall_side=self.climb.state.wall_side,
            climb_effect=self.climb.current_effect(),
            climb_progress=self.climb.current_progress(),
            fall_reason=self.climb.state.fall_reason,
            slip_from_mode=self.climb.state.slip_from_mode,
        )
        if shown.bubble_text:
            self._show_bubble(shown.bubble_text, shown.bubble_kind, shown.bubble_data)
        if self.debug_panel is not None:
            self.debug_panel.refresh()
        self._reschedule_tick()

    def _refresh_from_engine(self, *, clear_bubble: bool = False) -> None:
        bubble_text = None if clear_bubble else self._current_state.bubble_text
        bubble_kind = "info" if clear_bubble else self._current_state.bubble_kind
        bubble_data = None if clear_bubble else self._current_state.bubble_data
        real_state = self.engine.get_body_state(
            bubble_text=bubble_text,
            bubble_kind=bubble_kind,
            bubble_data=bubble_data,
        )
        self.render(real_state)

    def _cancel_bubble_timer(self) -> None:
        for attr in ("_bubble_timer_id", "_bubble_fade_timer_id", "_bubble_leave_timer_id"):
            tid = getattr(self, attr, None)
            if tid is not None:
                try:
                    self.root.after_cancel(tid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _set_bubble_alpha(self, alpha: float) -> None:
        try:
            self.bubble_win.wm_attributes("-alpha", max(0.0, min(1.0, float(alpha))))
        except Exception:
            pass

    def _set_bubble_close_visible(self, visible: bool) -> None:
        b_canvas = getattr(self, "bubble_canvas", None)
        if b_canvas is None:
            return
        try:
            b_canvas.itemconfigure("bubble_close_x", state=("normal" if visible else "hidden"))
        except Exception:
            pass

    def _is_pointer_inside_bubble(self) -> bool:
        try:
            px, py = self.bubble_win.winfo_pointerxy()
            hit = self.bubble_win.winfo_containing(px, py)
        except Exception:
            return False
        if hit is None:
            return False
        cur: object = hit
        while cur is not None:
            if cur is self.bubble_win:
                return True
            cur = getattr(cur, "master", None)
        return False

    def _on_bubble_enter(self, _event: object = None) -> None:
        leave_tid = getattr(self, "_bubble_leave_timer_id", None)
        if leave_tid is not None:
            try:
                self.root.after_cancel(leave_tid)
            except tk.TclError:
                pass
            self._bubble_leave_timer_id = None
        ctrl = getattr(self, "_bubble_ctrl", None)
        if ctrl is None or ctrl.state == "hidden":
            return
        for attr in ("_bubble_timer_id", "_bubble_fade_timer_id"):
            tid = getattr(self, attr, None)
            if tid is not None:
                try:
                    self.root.after_cancel(tid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        if ctrl.on_hover_enter():
            self._set_bubble_alpha(1.0)
            self._set_bubble_close_visible(True)

    def _on_bubble_leave(self, _event: object = None) -> None:
        ctrl = getattr(self, "_bubble_ctrl", None)
        if ctrl is None or ctrl.state == "hidden":
            return
        if self._bubble_leave_timer_id is not None:
            try:
                self.root.after_cancel(self._bubble_leave_timer_id)
            except tk.TclError:
                pass
        self._bubble_leave_timer_id = self.root.after(
            cfg.BUBBLE_LEAVE_DEBOUNCE_MS,
            self._confirm_bubble_leave,
        )

    def _confirm_bubble_leave(self) -> None:
        self._bubble_leave_timer_id = None
        if self._closed or self._is_pointer_inside_bubble():
            return
        ctrl = getattr(self, "_bubble_ctrl", None)
        if ctrl is None:
            return
        hold_ms = ctrl.on_hover_leave()
        if hold_ms is not None:
            self._set_bubble_close_visible(False)
            self._set_bubble_alpha(1.0)
            self._bubble_timer_id = self.root.after(hold_ms, self._begin_bubble_fade)

    def _on_bubble_close_enter(self, _event: object = None) -> None:
        b_canvas = getattr(self, "bubble_canvas", None)
        if b_canvas is not None:
            try:
                b_canvas.itemconfigure("bubble_close_x_bg", fill=cfg.BUBBLE_CLOSE_HOVER_BG)
            except Exception:
                pass
        self._on_bubble_enter()

    def _on_bubble_close_leave(self, _event: object = None) -> None:
        b_canvas = getattr(self, "bubble_canvas", None)
        if b_canvas is not None:
            try:
                b_canvas.itemconfigure("bubble_close_x_bg", fill=cfg.BUBBLE_CLOSE_BG)
            except Exception:
                pass
        self._on_bubble_leave()

    def _on_bubble_close_click(self, _event: object = None) -> str:
        ctrl = getattr(self, "_bubble_ctrl", None)
        if ctrl is None or ctrl.on_close_click():
            self._hide_bubble()
        return "break"

    def _on_bubble_body_click(self, _event: object = None) -> None:
        b_canvas = getattr(self, "bubble_canvas", None)
        if b_canvas is not None:
            try:
                tags = b_canvas.gettags("current")
                if "bubble_close_x" in tags:
                    return
            except Exception:
                pass
        ctrl = getattr(self, "_bubble_ctrl", None)
        if ctrl is not None and ctrl.on_body_click():
            self._hide_bubble()

    def _begin_bubble_fade(self) -> None:
        self._bubble_timer_id = None
        if self._closed or self._hidden:
            return
        ctrl = getattr(self, "_bubble_ctrl", None)
        if ctrl is None or not ctrl.begin_fade():
            return
        self._step_bubble_fade()

    def _step_bubble_fade(self) -> None:
        self._bubble_fade_timer_id = None
        if self._closed or self._hidden:
            return
        ctrl = getattr(self, "_bubble_ctrl", None)
        if ctrl is None:
            return
        alpha, done = ctrl.step_fade()
        if done:
            self._hide_bubble()
            return
        self._set_bubble_alpha(alpha)
        self._bubble_fade_timer_id = self.root.after(
            cfg.BUBBLE_FADE_STEP_MS,
            self._step_bubble_fade,
        )

    def _make_pill_button(
        self,
        parent: tk.Frame,
        text: str,
        command: Callable[[], None],
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            bg=cfg.BUBBLE_PILL_BG,
            activebackground=cfg.BUBBLE_PILL_HOVER_BG,
            fg=cfg.BUBBLE_PILL_FG,
            activeforeground=cfg.BUBBLE_PILL_FG,
            font=self._bubble_pill_font,
            relief=tk.SOLID,
            bd=1,
            padx=max(6, round(7 * self._dpi_scale)),
            pady=max(1, round(2 * self._dpi_scale)),
            highlightthickness=0,
            takefocus=0,
            cursor="hand2",
            command=command,
        )
        btn.bind("<Enter>", lambda _e, b=btn: (b.configure(bg=cfg.BUBBLE_PILL_HOVER_BG), self._on_bubble_enter()))
        btn.bind("<Leave>", lambda _e, b=btn: (b.configure(bg=cfg.BUBBLE_PILL_BG), self._on_bubble_leave()))
        return btn

    def _render_bubble_canvas(self) -> tuple[int, int]:
        ctrl = getattr(self, "_bubble_ctrl", None)
        show_x = bool(ctrl.show_close_x) if ctrl is not None else False
        info = bubble_view.render_comic_bubble_canvas(
            self.bubble_canvas,
            self._bubble_display_text,
            font=self._bubble_font,
            dpi_scale=self._dpi_scale,
            tail_side=self._bubble_tail_side,
            tail_anchor_ratio=self._bubble_tail_anchor_ratio,
            show_close_x=show_x,
            actions_widget=(self.bubble_actions if self._bubble_has_actions else None),
            actions_size=(self._bubble_actions_size if self._bubble_has_actions else (0, 0)),
            on_body_click=self._on_bubble_body_click,
            on_close_click=self._on_bubble_close_click,
            on_close_enter=self._on_bubble_close_enter,
            on_close_leave=self._on_bubble_close_leave,
        )
        self._bubble_w = int(info["total_w"])  # type: ignore[arg-type]
        self._bubble_h = int(info["total_h"])  # type: ignore[arg-type]
        return self._bubble_w, self._bubble_h

    def _consume_bubble_actions(self) -> None:
        """Remove all context-action pills immediately, shrink bubble to text, and revert to normal TTL."""
        for child in self.bubble_actions.winfo_children():
            child.destroy()
        self._bubble_has_actions = False
        self._bubble_actions_size = (0, 0)
        for attr in ("_bubble_timer_id", "_bubble_fade_timer_id"):
            tid = getattr(self, attr, None)
            if tid is not None:
                try:
                    self.root.after_cancel(tid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        ctrl = getattr(self, "_bubble_ctrl", None)
        new_hold = ctrl.consume_actions(self._bubble_display_text) if ctrl is not None else None
        b_canvas = getattr(self, "bubble_canvas", None)
        is_mapped = False
        try:
            is_mapped = bool(self.bubble_win.winfo_ismapped())
        except Exception:
            is_mapped = False
        if b_canvas is not None and is_mapped:
            bw, bh = self._render_bubble_canvas()
            bx, by = pet_canvas.compute_bubble_position(
                self._pet_x,
                self._pet_y,
                self._canvas_size,
                self._canvas_size,
                bw,
                bh,
                self._work_area(),
                avoid_rect=self._get_input_outer_rect(),
            )
            tail_side, tail_ratio = bubble_view.compute_tail_placement(
                self._pet_x,
                self._pet_y,
                self._canvas_size,
                self._canvas_size,
                bx,
                by,
                bw,
                bh,
            )
            if (
                tail_side != self._bubble_tail_side
                or abs(tail_ratio - self._bubble_tail_anchor_ratio) * bw >= 1.0
            ):
                self._bubble_tail_side = tail_side
                self._bubble_tail_anchor_ratio = tail_ratio
                bw, bh = self._render_bubble_canvas()
                bx, by = pet_canvas.compute_bubble_position(
                    self._pet_x,
                    self._pet_y,
                    self._canvas_size,
                    self._canvas_size,
                    bw,
                    bh,
                    self._work_area(),
                    avoid_rect=self._get_input_outer_rect(),
                )
            self._set_bubble_alpha(1.0)
            self.bubble_win.geometry(f"{bw}x{bh}+{bx}+{by}")
        if new_hold is not None and not self._hidden and not self._closed:
            self._bubble_timer_id = self.root.after(new_hold, self._begin_bubble_fade)

    def _invoke_bubble_action(self, action_cb: Callable[[], None]) -> None:
        self._consume_bubble_actions()
        action_cb()

    def _hide_bubble(self) -> None:
        self._cancel_bubble_timer()
        ctrl = getattr(self, "_bubble_ctrl", None)
        if ctrl is not None:
            ctrl.hide()
        for child in self.bubble_actions.winfo_children():
            child.destroy()
        self._bubble_has_actions = False
        self._bubble_actions_size = (0, 0)
        b_canvas = getattr(self, "bubble_canvas", None)
        if b_canvas is not None:
            try:
                b_canvas.delete("bubble_shape")
            except Exception:
                pass
        else:
            try:
                self.bubble_actions.pack_forget()
            except Exception:
                pass
        self._set_bubble_alpha(1.0)
        self.bubble_win.withdraw()

    def _show_bubble(self, text: str, kind: str, data: str | None) -> None:
        if self._hidden or self._closed:
            return
        self._cancel_bubble_timer()
        for child in self.bubble_actions.winfo_children():
            child.destroy()

        max_text_w = max(
            round(cfg.BUBBLE_MIN_WIDTH * self._dpi_scale),
            round(cfg.BUBBLE_MAX_WIDTH * self._dpi_scale),
        )
        self._bubble_full_text = str(text)
        display_text, was_truncated = bubble_view.truncate_bubble_text(
            self._bubble_full_text,
            max_lines=cfg.BUBBLE_MAX_LINES,
            max_chars=cfg.BUBBLE_MAX_CHARS,
            max_width_px=max_text_w,
            measure_fn=self._bubble_font.measure,
            approx_chars_per_line=cfg.BUBBLE_APPROX_CHARS_PER_LINE,
        )
        self._bubble_display_text = display_text
        self._bubble_was_truncated = was_truncated

        pills: list[tk.Button] = []
        if kind == "chat_reply" and data != "confirmed":
            pills = [
                self._make_pill_button(
                    self.bubble_actions,
                    "Đúng",
                    lambda: self._invoke_bubble_action(lambda: self._dispatch("/dung")),
                ),
                self._make_pill_button(
                    self.bubble_actions,
                    "Sai rồi",
                    lambda: self._invoke_bubble_action(
                        lambda: self._open_teach_box("Câu đúng:", mode="sai_wrong")
                    ),
                ),
            ]
        elif kind == "chat_unknown":
            pills = [
                self._make_pill_button(
                    self.bubble_actions,
                    "Dạy con",
                    lambda: self._invoke_bubble_action(
                        lambda: self._open_teach_box("Dạy con:", mode="teach_reply")
                    ),
                ),
            ]
        elif kind == "ask_word" and data:
            w = data
            pills = [
                self._make_pill_button(
                    self.bubble_actions,
                    "Dạy nghĩa",
                    lambda word=w: self._invoke_bubble_action(
                        lambda: self._open_teach_box(f"“{word}” nghĩa là gì:", mode="word", word=word)
                    ),
                ),
                self._make_pill_button(
                    self.bubble_actions,
                    "Là lời khen",
                    lambda word=w: self._invoke_bubble_action(lambda: self._dispatch(f"/khen {word}")),
                ),
                self._make_pill_button(
                    self.bubble_actions,
                    "Là lời chửi",
                    lambda word=w: self._invoke_bubble_action(lambda: self._dispatch(f"/chui {word}")),
                ),
            ]
        elif kind == "rule_reaction":
            pills = [
                self._make_pill_button(
                    self.bubble_actions,
                    "Giữ luật",
                    lambda: self._invoke_bubble_action(lambda: self._dispatch("/giu")),
                ),
                self._make_pill_button(
                    self.bubble_actions,
                    "Chiều",
                    lambda: self._invoke_bubble_action(lambda: self._dispatch("/chieu")),
                ),
            ]

        has_actions = bool(pills)
        if was_truncated:
            pills.append(
                self._make_pill_button(
                    self.bubble_actions,
                    "Xem đủ",
                    lambda: self._invoke_bubble_action(self._open_history_view),
                )
            )
            has_actions = True
        self._bubble_has_actions = has_actions
        if has_actions:
            gap = max(4, round(cfg.BUBBLE_PILL_GAP * self._dpi_scale))
            for idx, btn in enumerate(pills):
                btn.pack(side=tk.LEFT, padx=(0 if idx == 0 else gap, 0))
            self.bubble_actions.update_idletasks()
            self._bubble_actions_size = (
                int(self.bubble_actions.winfo_reqwidth()),
                int(self.bubble_actions.winfo_reqheight()),
            )
        else:
            self._bubble_actions_size = (0, 0)

        self._bubble_tail_side = "bottom"
        self._bubble_tail_anchor_ratio = 0.5
        hold_ms = self._bubble_ctrl.show(display_text, has_actions=has_actions)
        bw, bh = self._render_bubble_canvas()
        bx, by = pet_canvas.compute_bubble_position(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._canvas_size,
            bw,
            bh,
            self._work_area(),
            avoid_rect=self._get_input_outer_rect(),
        )
        tail_side, tail_ratio = bubble_view.compute_tail_placement(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._canvas_size,
            bx,
            by,
            bw,
            bh,
        )
        if tail_side != self._bubble_tail_side or abs(tail_ratio - self._bubble_tail_anchor_ratio) * bw >= 1.0:
            self._bubble_tail_side = tail_side
            self._bubble_tail_anchor_ratio = tail_ratio
            bw, bh = self._render_bubble_canvas()
            bx, by = pet_canvas.compute_bubble_position(
                self._pet_x,
                self._pet_y,
                self._canvas_size,
                self._canvas_size,
                bw,
                bh,
                self._work_area(),
                avoid_rect=self._get_input_outer_rect(),
            )

        self._set_bubble_alpha(1.0)
        self.bubble_win.geometry(f"{bw}x{bh}+{bx}+{by}")
        self.bubble_win.update_idletasks()
        bubble_view.apply_noactivate(self.bubble_win)
        self.bubble_win.deiconify()
        self.bubble_win.lift()
        # NOTE: NEVER call focus_force() here (condition a).

        self._bubble_timer_id = self.root.after(hold_ms, self._begin_bubble_fade)

    def _current_input_mode(self) -> str:
        hist_open = bool(getattr(self, "_history_expanded", False))
        teach_open = bool(getattr(self, "_teach_open", False))
        if hist_open and teach_open:
            return "history_teach"
        if hist_open:
            return "history"
        if teach_open:
            return "teach"
        return "compact"

    def _compute_dropped_leading_lines(
        self,
        prev_entries: list[tuple[str, str]],
        cur_entries: list[tuple[str, str]],
    ) -> int:
        if not prev_entries or not cur_entries:
            return 0
        if len(cur_entries) >= len(prev_entries) and cur_entries[: len(prev_entries)] == prev_entries:
            return 0
        max_shift = min(len(prev_entries), len(cur_entries))
        for shift in range(1, len(prev_entries) + 1):
            overlap = len(prev_entries) - shift
            if overlap <= len(cur_entries) and prev_entries[shift:] == cur_entries[:overlap]:
                dropped = prev_entries[:shift]
                return sum(max(1, str(msg).count("\n") + 1) for _spk, msg in dropped)
        return 0 if max_shift >= 0 else 0

    def _sync_history_bg_position(self) -> None:
        h_canv = getattr(self, "history_canvas", None)
        bg_item = getattr(self, "_hist_bg_item", None)
        if h_canv is None or bg_item is None:
            return
        try:
            top_y = float(h_canv.canvasy(0))
            h_canv.coords(bg_item, 0, top_y)
            h_canv.tag_lower(bg_item)
        except Exception:
            pass

    def _copy_history_message(self, text: str) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(str(text))
            self.root.update_idletasks()
        except Exception:
            pass

    def _show_bubble_copy_menu(self, event: object, text: str) -> str:
        self._cancel_input_focus_timer()
        old_menu = getattr(self, "_hist_copy_menu", None)
        if old_menu is not None:
            try:
                old_menu.destroy()
            except Exception:
                pass
        menu = tk.Menu(self.input_win, tearoff=0)
        menu.add_command(label="Sao chép", command=lambda t=text: self._copy_history_message(t))
        self._hist_copy_menu = menu
        try:
            menu.tk_popup(int(getattr(event, "x_root", 0)), int(getattr(event, "y_root", 0)))
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
        return "break"

    def _compute_dropped_leading_px(
        self,
        prev_entries: list[tuple[str, str]],
        prev_heights: list[int],
        cur_entries: list[tuple[str, str]],
    ) -> float:
        if not prev_entries or not cur_entries or len(prev_heights) != len(prev_entries):
            return 0.0
        if len(cur_entries) >= len(prev_entries) and cur_entries[: len(prev_entries)] == prev_entries:
            return 0.0
        for shift in range(1, len(prev_entries) + 1):
            overlap = len(prev_entries) - shift
            if overlap <= len(cur_entries) and prev_entries[shift:] == cur_entries[:overlap]:
                return float(sum(prev_heights[:shift]))
        return 0.0

    def _render_history_bubbles(self, *, force_bottom: bool = False) -> None:
        h_canv = getattr(self, "history_canvas", None)
        buf = getattr(self, "_chat_history", None)
        skin = getattr(self, "_chat_skin", None)
        if h_canv is None or buf is None or skin is None:
            return
        try:
            prev_items = list(getattr(self, "_history_bubble_items", []))
            was_empty = len(prev_items) == 0
            _prev_first, prev_last = h_canv.yview()
            was_at_bottom = was_empty or (float(prev_last) >= 0.995)
            saved_top_y = float(h_canv.canvasy(0))
            prev_entries = list(getattr(self, "_hist_prev_entries", []))
            prev_heights = list(getattr(self, "_hist_prev_bubble_heights", []))
            cur_entries = buf.entries()
            dropped_px = (
                self._compute_dropped_leading_px(prev_entries, prev_heights, cur_entries)
                if (not was_empty and not was_at_bottom and not force_bottom)
                else 0.0
            )

            h_canv.delete("all")
            self._hist_bg_item = None
            tc = skin.theme_colors
            pal = skin.palette
            h_canv.configure(bg=tc["panel"])
            bg_photo = getattr(self, "_hist_bg_photo_ref", None)
            if getattr(self, "_input_borderless", False) and bg_photo is not None:
                self._hist_bg_item = h_canv.create_image(0, 0, image=bg_photo, anchor="nw", tags=("hist_bg",))

            slots = getattr(self, "_input_layout_slots", {})
            if "history_widget" in slots:
                _, _, hw, hh = slots["history_widget"]
            else:
                hw = max(120, int(h_canv.winfo_width() or self.history_frame.winfo_width() or 260))
                hh = max(40, int(h_canv.winfo_height() or self.history_frame.winfo_height() or 80))

            s = float(getattr(self, "_input_scale", 1.0))
            side_pad = max(2, round(2 * s))
            top_pad = max(2, round(2 * s))
            bot_pad = max(2, round(2 * s))
            gap_y = max(3, round(cfg.CHAT_BUBBLE_GAP_Y_PX * s))
            b_pad_x = max(7, round(9 * s))
            b_pad_y = max(3, round(3 * s))
            sh = max(1, round(1.5 * s))
            lw = max(1, round(1.1 * s))
            max_bub_w = max(round(80 * s), round(hw * cfg.CHAT_BUBBLE_MAX_WIDTH_RATIO))
            max_text_w = max(round(40 * s), max_bub_w - 2 * b_pad_x)
            line_h = max(12, int(self._input_small_font.metrics("linespace")))

            y = float(top_pad)
            rendered_items: list[dict[str, object]] = []
            heights: list[int] = []

            for idx, (speaker, msg) in enumerate(cur_entries):
                is_user = speaker == "Bạn"
                wrapped_lines: list[str] = []
                for para in str(msg).splitlines() or [""]:
                    wrapped_lines.extend(
                        bubble_view._wrap_paragraph_measure(para, max_text_w, self._input_small_font.measure)
                    )
                if not wrapped_lines:
                    wrapped_lines = [""]
                text_w = max((self._input_small_font.measure(ln) for ln in wrapped_lines), default=12)
                bub_w = min(max_bub_w, text_w + 2 * b_pad_x)
                bub_h = len(wrapped_lines) * line_h + 2 * b_pad_y
                if is_user:
                    x1 = float(hw - side_pad)
                    x0 = x1 - bub_w
                    bg = pal.accent
                    fg = pal.accent_text
                else:
                    x0 = float(side_pad)
                    x1 = x0 + bub_w
                    bg = pal.bubble_pet_bg
                    fg = pal.bubble_pet_fg

                y0 = y
                y1 = y0 + bub_h
                rad = min(bub_h * 0.45, max(8.0, float(round(10 * s))))
                tag_id = f"hist_msg_{idx}"
                tags = ("hist_msg", tag_id)

                # Solid 1-2 px drop shadow (per user approval #5)
                h_canv.create_polygon(
                    skin_mod.rounded_rect_points(x0, y0 + sh, x1, y1 + sh, rad, steps=4),
                    fill=pal.bubble_shadow,
                    outline="",
                    tags=tags,
                )
                # Rounded bubble body
                h_canv.create_polygon(
                    skin_mod.rounded_rect_points(x0, y0, x1, y1, rad, steps=4),
                    fill=bg,
                    outline=pal.bubble_border,
                    width=lw,
                    tags=tags,
                )
                h_canv.create_text(
                    x0 + b_pad_x,
                    y0 + b_pad_y,
                    text="\n".join(wrapped_lines),
                    fill=fg,
                    font=self._input_small_font,
                    anchor="nw",
                    justify=tk.LEFT,
                    tags=tags,
                )
                h_canv.tag_bind(tag_id, "<Button-3>", lambda e, t=msg: self._show_bubble_copy_menu(e, t))
                rendered_items.append(
                    {
                        "index": idx,
                        "speaker": speaker,
                        "text": msg,
                        "is_user": is_user,
                        "x0": x0,
                        "y0": y0,
                        "x1": x1,
                        "y1": y1,
                        "bg": bg,
                        "fg": fg,
                        "height": bub_h + gap_y,
                    }
                )
                heights.append(int(round(bub_h + gap_y)))
                y = y1 + gap_y

            total_h = int(round(max(float(hh), (y - gap_y + bot_pad + sh) if rendered_items else float(hh))))
            self._hist_content_h = total_h
            self._history_bubble_items = rendered_items
            self._hist_prev_entries = cur_entries
            self._hist_prev_bubble_heights = heights
            h_canv.configure(scrollregion=(0, 0, hw, total_h))

            if force_bottom or was_at_bottom:
                h_canv.yview_moveto(1.0)
            else:
                new_top_y = max(0.0, saved_top_y - dropped_px)
                max_top = max(0.0, float(total_h - hh))
                new_top_y = min(new_top_y, max_top)
                h_canv.yview_moveto((new_top_y / float(total_h)) if total_h > 0 else 0.0)
            self._sync_history_bg_position()
            h_canv.update_idletasks()
        except Exception:
            pass
        self._update_history_scrollbar()

    def _refresh_history_view(self, *, force_bottom: bool = False) -> None:
        self._render_history_bubbles(force_bottom=force_bottom)

    def _on_history_yscroll(self, first_s: str, last_s: str) -> None:
        try:
            first = max(0.0, min(1.0, float(first_s)))
            last = max(first, min(1.0, float(last_s)))
        except (TypeError, ValueError):
            first, last = 0.0, 1.0
        self._hist_yview = (first, last)
        self._sync_history_bg_position()
        self._render_history_scrollbar(first, last)

    def _update_history_scrollbar(self) -> None:
        h_canv = getattr(self, "history_canvas", None)
        if h_canv is None:
            self._render_history_scrollbar(0.0, 1.0)
            return
        try:
            first, last = h_canv.yview()
            first = max(0.0, min(1.0, float(first)))
            last = max(first, min(1.0, float(last)))
        except Exception:
            first, last = 0.0, 1.0
        self._hist_yview = (first, last)
        self._sync_history_bg_position()
        self._render_history_scrollbar(first, last)

    def _cancel_hist_sb_timers(self) -> None:
        for attr in ("_hist_sb_arrow_timer_id", "_hist_sb_leave_timer_id"):
            tid = getattr(self, attr, None)
            if tid is not None:
                try:
                    self.root.after_cancel(tid)
                except Exception:
                    pass
                setattr(self, attr, None)
        self._hist_sb_arrow_hold = None

    def _set_hist_sb_hover(self, active: bool) -> None:
        leave_tid = getattr(self, "_hist_sb_leave_timer_id", None)
        if leave_tid is not None:
            try:
                self.root.after_cancel(leave_tid)
            except Exception:
                pass
            self._hist_sb_leave_timer_id = None
        want = bool(active)
        if getattr(self, "_hist_sb_hover", False) != want:
            self._hist_sb_hover = want
            self._update_history_scrollbar()

    def _is_pointer_in_hist_sb_zone(self) -> bool:
        bg_canvas = getattr(self, "input_bg_canvas", None)
        zone = getattr(self, "_hist_sb_zone_rect", None)
        if bg_canvas is None or zone is None:
            return False
        try:
            px, py = bg_canvas.winfo_pointerxy()
            rx = int(bg_canvas.winfo_rootx())
            ry = int(bg_canvas.winfo_rooty())
            lx = px - rx
            ly = py - ry
            zx0, zy0, zx1, zy1 = zone
            return (zx0 - 1) <= lx <= (zx1 + 1) and (zy0 - 1) <= ly <= (zy1 + 1)
        except Exception:
            return False

    def _compute_sb_thumb_metrics(
        self,
        y0: float,
        y1: float,
        first: float,
        last: float,
    ) -> tuple[float, float, float, float]:
        """Return (ty0, ty1, avail_h, max_first) for a DPI-scaled vertical scrollbar thumb."""
        track_h = max(12.0, float(y1 - y0))
        span = max(0.01, min(1.0, last - first))
        s = float(getattr(self, "_input_scale", 1.0))
        min_thumb = min(track_h * 0.85, max(20.0, float(round(cfg.SCROLLBAR_MIN_THUMB_PX * s))))
        thumb_h = max(min_thumb, min(track_h, track_h * span))
        avail_h = max(0.0, track_h - thumb_h)
        max_first = max(1e-6, 1.0 - span)
        ty0 = float(y0) + (min(max(0.0, first), max_first) / max_first) * avail_h
        ty1 = ty0 + thumb_h
        return ty0, ty1, avail_h, max_first

    def _render_history_scrollbar(self, first: float, last: float) -> None:
        skin = getattr(self, "_chat_skin", None)
        if skin is None:
            return
        pal = skin.palette
        panel_col = skin.theme_colors["panel"]
        overflows = bool(getattr(self, "_history_expanded", False)) and ((last - first) < 0.999)
        expanded = bool(
            getattr(self, "_hist_sb_hover", False)
            or getattr(self, "_hist_sb_drag", None) is not None
            or getattr(self, "_hist_sb_arrow_hold", None) is not None
        )
        self._hist_sb_expanded = expanded and overflows
        s = float(getattr(self, "_input_scale", 1.0))

        bg_canvas = getattr(self, "input_bg_canvas", None)
        if getattr(self, "_input_borderless", False) and bg_canvas is not None:
            bg_canvas.delete("inp_hist_sb")
            zone = getattr(self, "_hist_sb_zone_rect", None)
            if not overflows or zone is None:
                self._history_scrollbar_visible = False
                self._hist_sb_track_rect = None
                self._hist_sb_thumb_rect = None
                self._hist_sb_thumb_color = ""
                self._hist_sb_expanded = False
                return
            zx0, zy0, zx1, zy1 = zone
            cx = (zx0 + zx1) * 0.5
            self._history_scrollbar_visible = True

            # NOTE: NO opaque rect covering the stone PNG behind the scrollbar!
            # Hover & clicks across the 12*s px zone are handled by canvas <Motion> and <ButtonPress-1>.
            if not expanded:
                # Idle state: ONLY slim 4*s px muted rounded thumb (no track, no arrows)
                thumb_w = max(3.0, float(round(cfg.SCROLLBAR_THUMB_IDLE_PX * s)))
                tx0 = cx - thumb_w * 0.5
                tx1 = cx + thumb_w * 0.5
                tr_y0 = float(zy0 + max(2, round(2 * s)))
                tr_y1 = float(zy1 - max(2, round(2 * s)))
                ty0, ty1, _avail_h, _max_first = self._compute_sb_thumb_metrics(tr_y0, tr_y1, first, last)
                rad = max(1.5, thumb_w * 0.5)
                thumb_col = pal.scrollbar_thumb
                self._hist_sb_track_rect = (tx0, tr_y0, tx1, tr_y1)
                self._hist_sb_thumb_rect = (tx0, ty0, tx1, ty1)
                self._hist_sb_thumb_color = thumb_col
                bg_canvas.create_polygon(
                    skin_mod.rounded_rect_points(tx0, ty0, tx1, ty1, rad, steps=2),
                    fill=thumb_col,
                    outline="",
                    tags=("input_ui", "inp_hist_sb", "inp_hist_sb_thumb"),
                )
            else:
                # Hover / drag / arrow-hold: 7*s px bolder thumb + track + ▲/▼ arrows (transparent over stone)
                thumb_w = max(5.0, float(round(cfg.SCROLLBAR_THUMB_HOVER_PX * s)))
                tx0 = cx - thumb_w * 0.5
                tx1 = cx + thumb_w * 0.5
                arrow_h = max(9.0, float(round(cfg.SCROLLBAR_ARROW_HEIGHT_PX * s)))
                gap_a = max(2.0, float(round(2 * s)))
                tr_y0 = float(zy0) + arrow_h + gap_a
                tr_y1 = float(zy1) - arrow_h - gap_a
                ty0, ty1, _avail_h, _max_first = self._compute_sb_thumb_metrics(tr_y0, tr_y1, first, last)
                rad = max(2.0, thumb_w * 0.5)
                thumb_col = pal.scrollbar_thumb_hover
                self._hist_sb_track_rect = (tx0, tr_y0, tx1, tr_y1)
                self._hist_sb_thumb_rect = (tx0, ty0, tx1, ty1)
                self._hist_sb_thumb_color = thumb_col

                bg_canvas.create_polygon(
                    skin_mod.rounded_rect_points(tx0, tr_y0, tx1, tr_y1, rad, steps=2),
                    fill=pal.scrollbar_track,
                    outline="",
                    tags=("input_ui", "inp_hist_sb", "inp_hist_sb_track"),
                )
                bg_canvas.create_polygon(
                    skin_mod.rounded_rect_points(tx0, ty0, tx1, ty1, rad, steps=2),
                    fill=thumb_col,
                    outline="",
                    tags=("input_ui", "inp_hist_sb", "inp_hist_sb_thumb"),
                )
                tri_hw = max(3.0, min(4.0 * s, (zx1 - zx0) * 0.34))
                tri_h = max(4.0, min(5.0 * s, arrow_h * 0.45))
                up_cy = zy0 + arrow_h * 0.5
                dn_cy = zy1 - arrow_h * 0.5
                bg_canvas.create_polygon(
                    [cx, up_cy - tri_h * 0.5, cx - tri_hw, up_cy + tri_h * 0.5, cx + tri_hw, up_cy + tri_h * 0.5],
                    fill=pal.scrollbar_arrow,
                    outline="",
                    tags=("input_ui", "inp_hist_sb", "inp_hist_sb_up"),
                )
                bg_canvas.create_polygon(
                    [cx, dn_cy + tri_h * 0.5, cx - tri_hw, dn_cy - tri_h * 0.5, cx + tri_hw, dn_cy - tri_h * 0.5],
                    fill=pal.scrollbar_arrow,
                    outline="",
                    tags=("input_ui", "inp_hist_sb", "inp_hist_sb_down"),
                )
                bg_canvas.tag_bind("inp_hist_sb_up", "<ButtonPress-1>", lambda e: self._on_hist_sb_arrow_press(-1, e))
                bg_canvas.tag_bind("inp_hist_sb_up", "<ButtonRelease-1>", self._on_hist_sb_arrow_release)
                bg_canvas.tag_bind("inp_hist_sb_down", "<ButtonPress-1>", lambda e: self._on_hist_sb_arrow_press(1, e))
                bg_canvas.tag_bind("inp_hist_sb_down", "<ButtonRelease-1>", self._on_hist_sb_arrow_release)

            bg_canvas.tag_bind("inp_hist_sb", "<Enter>", self._on_hist_sb_enter)
            bg_canvas.tag_bind("inp_hist_sb_track", "<ButtonPress-1>", self._on_hist_sb_track_click)
            bg_canvas.tag_bind("inp_hist_sb_thumb", "<ButtonPress-1>", self._on_hist_sb_press)
            bg_canvas.tag_bind("inp_hist_sb_thumb", "<B1-Motion>", self._on_hist_sb_drag)
            bg_canvas.tag_bind("inp_hist_sb_thumb", "<ButtonRelease-1>", self._on_hist_sb_release)
            return

        fb_sb = getattr(self, "_fallback_history_sb", None)
        if fb_sb is None:
            self._history_scrollbar_visible = False
            self._hist_sb_track_rect = None
            self._hist_sb_thumb_rect = None
            self._hist_sb_thumb_color = ""
            self._hist_sb_expanded = False
            return
        fb_sb.delete("all")
        fb_sb.configure(bg=panel_col, width=max(10, round(cfg.SCROLLBAR_ZONE_WIDTH_PX * s)))
        if not overflows:
            self._history_scrollbar_visible = False
            self._hist_sb_track_rect = None
            self._hist_sb_thumb_rect = None
            self._hist_sb_thumb_color = ""
            self._hist_sb_expanded = False
            try:
                if fb_sb.winfo_manager() == "pack":
                    fb_sb.pack_forget()
            except Exception:
                pass
            return
        try:
            if fb_sb.winfo_manager() != "pack":
                fb_sb.pack(side=tk.RIGHT, fill=tk.Y, before=self.history_canvas)
                fb_sb.update_idletasks()
            w = max(10, int(fb_sb.winfo_width() or fb_sb.winfo_reqwidth()))
            h = max(24, int(fb_sb.winfo_height() or self.history_frame.winfo_height() or 80))
        except Exception:
            return
        cx = w * 0.5
        self._history_scrollbar_visible = True
        self._hist_sb_zone_rect = (0, 0, w, h)
        self._hist_sb_rect = self._hist_sb_zone_rect
        if not expanded:
            thumb_w = max(3.0, float(round(cfg.SCROLLBAR_THUMB_IDLE_PX * s)))
            tx0, tx1 = cx - thumb_w * 0.5, cx + thumb_w * 0.5
            tr_y0, tr_y1 = 3.0, float(h - 3)
            ty0, ty1, _avail_h, _max_first = self._compute_sb_thumb_metrics(tr_y0, tr_y1, first, last)
            thumb_col = pal.scrollbar_thumb
            self._hist_sb_track_rect = (tx0, tr_y0, tx1, tr_y1)
            self._hist_sb_thumb_rect = (tx0, ty0, tx1, ty1)
            self._hist_sb_thumb_color = thumb_col
            fb_sb.create_polygon(
                skin_mod.rounded_rect_points(tx0, ty0, tx1, ty1, thumb_w * 0.5, steps=2),
                fill=thumb_col,
                outline="",
                tags=("inp_hist_sb_thumb",),
            )
        else:
            thumb_w = max(5.0, float(round(cfg.SCROLLBAR_THUMB_HOVER_PX * s)))
            tx0, tx1 = cx - thumb_w * 0.5, cx + thumb_w * 0.5
            arrow_h = max(9.0, float(round(cfg.SCROLLBAR_ARROW_HEIGHT_PX * s)))
            gap_a = max(2.0, float(round(2 * s)))
            tr_y0, tr_y1 = arrow_h + gap_a, float(h) - arrow_h - gap_a
            ty0, ty1, _avail_h, _max_first = self._compute_sb_thumb_metrics(tr_y0, tr_y1, first, last)
            thumb_col = pal.scrollbar_thumb_hover
            self._hist_sb_track_rect = (tx0, tr_y0, tx1, tr_y1)
            self._hist_sb_thumb_rect = (tx0, ty0, tx1, ty1)
            self._hist_sb_thumb_color = thumb_col
            fb_sb.create_polygon(
                skin_mod.rounded_rect_points(tx0, tr_y0, tx1, tr_y1, thumb_w * 0.5, steps=2),
                fill=pal.scrollbar_track,
                outline="",
                tags=("inp_hist_sb_track",),
            )
            fb_sb.create_polygon(
                skin_mod.rounded_rect_points(tx0, ty0, tx1, ty1, thumb_w * 0.5, steps=2),
                fill=thumb_col,
                outline="",
                tags=("inp_hist_sb_thumb",),
            )
            tri_hw = max(3.0, min(4.0 * s, w * 0.34))
            tri_h = max(4.0, min(5.0 * s, arrow_h * 0.45))
            up_cy = arrow_h * 0.5
            dn_cy = h - arrow_h * 0.5
            fb_sb.create_polygon(
                [cx, up_cy - tri_h * 0.5, cx - tri_hw, up_cy + tri_h * 0.5, cx + tri_hw, up_cy + tri_h * 0.5],
                fill=pal.scrollbar_arrow,
                outline="",
                tags=("inp_hist_sb_up",),
            )
            fb_sb.create_polygon(
                [cx, dn_cy + tri_h * 0.5, cx - tri_hw, dn_cy - tri_h * 0.5, cx + tri_hw, dn_cy - tri_h * 0.5],
                fill=pal.scrollbar_arrow,
                outline="",
                tags=("inp_hist_sb_down",),
            )
            fb_sb.tag_bind("inp_hist_sb_up", "<ButtonPress-1>", lambda e: self._on_hist_sb_arrow_press(-1, e))
            fb_sb.tag_bind("inp_hist_sb_up", "<ButtonRelease-1>", self._on_hist_sb_arrow_release)
            fb_sb.tag_bind("inp_hist_sb_down", "<ButtonPress-1>", lambda e: self._on_hist_sb_arrow_press(1, e))
            fb_sb.tag_bind("inp_hist_sb_down", "<ButtonRelease-1>", self._on_hist_sb_arrow_release)
        fb_sb.bind("<Enter>", self._on_hist_sb_enter)
        fb_sb.bind("<Leave>", self._on_hist_sb_leave)
        fb_sb.bind("<ButtonPress-1>", self._on_hist_sb_track_click)
        fb_sb.tag_bind("inp_hist_sb_thumb", "<ButtonPress-1>", self._on_hist_sb_press)
        fb_sb.bind("<B1-Motion>", self._on_hist_sb_canvas_motion)
        fb_sb.bind("<ButtonRelease-1>", self._on_hist_sb_canvas_release)

    def _on_input_canvas_motion(self, event: object) -> None:
        if not getattr(self, "_history_scrollbar_visible", False):
            return
        zone = getattr(self, "_hist_sb_zone_rect", None)
        if zone is None:
            return
        ex = float(getattr(event, "x", -1))
        ey = float(getattr(event, "y", -1))
        zx0, zy0, zx1, zy1 = zone
        inside = (zx0 - 1) <= ex <= (zx1 + 1) and (zy0 - 1) <= ey <= (zy1 + 1)
        if inside:
            self._on_hist_sb_enter(event)
        elif getattr(self, "_hist_sb_hover", False):
            self._on_hist_sb_leave(event)

    def _on_input_canvas_leave(self, event: object = None) -> None:
        if getattr(self, "_hist_sb_hover", False):
            self._on_hist_sb_leave(event)

    def _on_input_canvas_press(self, event: object) -> None:
        if not getattr(self, "_history_scrollbar_visible", False):
            return
        zone = getattr(self, "_hist_sb_zone_rect", None)
        if zone is None:
            return
        ex = float(getattr(event, "x", -1))
        ey = float(getattr(event, "y", -1))
        zx0, zy0, zx1, zy1 = zone
        if not (zx0 <= ex <= zx1 and zy0 <= ey <= zy1):
            return
        s = float(getattr(self, "_input_scale", 1.0))
        arrow_h = max(9.0, float(round(cfg.SCROLLBAR_ARROW_HEIGHT_PX * s)))
        if getattr(self, "_hist_sb_expanded", False):
            if ey <= zy0 + arrow_h:
                self._on_hist_sb_arrow_press(-1, event)
                return
            if ey >= zy1 - arrow_h:
                self._on_hist_sb_arrow_press(1, event)
                return
        thumb = getattr(self, "_hist_sb_thumb_rect", None)
        if thumb is not None and thumb[1] <= ey <= thumb[3]:
            self._on_hist_sb_press(event)
            return
        self._on_hist_sb_track_click(event)

    def _on_history_mousewheel_canvas(self, event: object) -> str | None:
        if not getattr(self, "_history_expanded", False):
            return None
        area = getattr(self, "_hist_area_rect", None)
        if area is None:
            return None
        try:
            ex = float(getattr(event, "x", -1))
            ey = float(getattr(event, "y", -1))
            if area[0] <= ex <= area[2] and area[1] <= ey <= area[3]:
                return self._on_history_mousewheel(event)
        except Exception:
            pass
        return None

    def _on_history_mousewheel(self, event: object) -> str:
        h_canv = getattr(self, "history_canvas", None)
        if h_canv is None:
            return "break"
        try:
            first, last = h_canv.yview()
            if (float(last) - float(first)) >= 0.999:
                return "break"
            delta = int(getattr(event, "delta", 0))
            if delta == 0:
                return "break"
            steps = -int(delta / 120) if abs(delta) >= 120 else (-1 if delta > 0 else 1)
            h_canv.yview_scroll(steps, "units")
        except Exception:
            pass
        self._update_history_scrollbar()
        return "break"

    def _on_history_page_key(self, direction: int) -> str:
        if not getattr(self, "_history_expanded", False):
            return "break"
        h_canv = getattr(self, "history_canvas", None)
        if h_canv is None:
            return "break"
        try:
            first, last = h_canv.yview()
            if (float(last) - float(first)) < 0.999:
                h_canv.yview_scroll(int(direction), "pages")
                self._update_history_scrollbar()
        except Exception:
            pass
        return "break"

    def _on_hist_sb_enter(self, _event: object = None) -> None:
        leave_tid = getattr(self, "_hist_sb_leave_timer_id", None)
        if leave_tid is not None:
            try:
                self.root.after_cancel(leave_tid)
            except Exception:
                pass
            self._hist_sb_leave_timer_id = None
        if not getattr(self, "_hist_sb_hover", False):
            self._hist_sb_hover = True
            first, last = getattr(self, "_hist_yview", (0.0, 1.0))
            self._render_history_scrollbar(first, last)

    def _on_hist_sb_leave(self, _event: object = None) -> None:
        if getattr(self, "_hist_sb_drag", None) is not None or getattr(self, "_hist_sb_arrow_hold", None) is not None:
            return
        leave_tid = getattr(self, "_hist_sb_leave_timer_id", None)
        if leave_tid is not None:
            try:
                self.root.after_cancel(leave_tid)
            except Exception:
                pass
        try:
            self._hist_sb_leave_timer_id = self.root.after(25, self._confirm_hist_sb_leave)
        except Exception:
            self._hist_sb_hover = False
            first, last = getattr(self, "_hist_yview", (0.0, 1.0))
            self._render_history_scrollbar(first, last)

    def _confirm_hist_sb_leave(self) -> None:
        self._hist_sb_leave_timer_id = None
        if getattr(self, "_closed", False):
            return
        if getattr(self, "_hist_sb_drag", None) is not None or getattr(self, "_hist_sb_arrow_hold", None) is not None:
            return
        if self._is_pointer_in_hist_sb_zone():
            return
        if getattr(self, "_hist_sb_hover", False):
            self._hist_sb_hover = False
            first, last = getattr(self, "_hist_yview", (0.0, 1.0))
            self._render_history_scrollbar(first, last)

    def _on_hist_sb_press(self, event: object) -> str:
        self._cancel_input_focus_timer()
        h_canv = getattr(self, "history_canvas", None)
        if h_canv is None:
            return "break"
        try:
            first, last = h_canv.yview()
            span = max(0.01, min(1.0, float(last) - float(first)))
            self._hist_sb_hover = True
            self._hist_sb_drag = (float(getattr(event, "y", 0.0)), float(first), span)
            self._render_history_scrollbar(float(first), float(last))
        except Exception:
            pass
        return "break"

    def _on_hist_sb_canvas_motion(self, event: object) -> None:
        if getattr(self, "_hist_sb_drag", None) is not None:
            self._on_hist_sb_drag(event)

    def _on_hist_sb_canvas_release(self, _event: object = None) -> None:
        if getattr(self, "_hist_sb_arrow_hold", None) is not None:
            self._on_hist_sb_arrow_release()
        if getattr(self, "_hist_sb_drag", None) is not None:
            self._on_hist_sb_release()

    def _on_hist_sb_drag(self, event: object) -> str:
        drag = getattr(self, "_hist_sb_drag", None)
        track_rect = getattr(self, "_hist_sb_track_rect", None) or getattr(self, "_hist_sb_rect", None)
        h_canv = getattr(self, "history_canvas", None)
        if drag is None or track_rect is None or h_canv is None:
            return "break"
        start_y, start_first, span = drag
        _x0, y0, _x1, y1 = track_rect
        _ty0, _ty1, avail_h, max_first = self._compute_sb_thumb_metrics(y0, y1, start_first, start_first + span)
        if avail_h > 0:
            dy = float(getattr(event, "y", start_y)) - start_y
            new_first = max(0.0, min(max_first, start_first + (dy / avail_h) * max_first))
            try:
                h_canv.yview_moveto(new_first)
            except Exception:
                pass
        self._update_history_scrollbar()
        return "break"

    def _on_hist_sb_release(self, _event: object = None) -> str:
        self._hist_sb_drag = None
        if not self._is_pointer_in_hist_sb_zone():
            self._hist_sb_hover = False
        self._update_history_scrollbar()
        return "break"

    def _on_hist_sb_arrow_press(self, direction: int, _event: object = None) -> str:
        self._cancel_input_focus_timer()
        self._cancel_hist_sb_timers()
        h_canv = getattr(self, "history_canvas", None)
        if h_canv is None:
            return "break"
        self._hist_sb_hover = True
        self._hist_sb_arrow_hold = int(direction)
        try:
            h_canv.yview_scroll(int(direction), "units")
        except Exception:
            pass
        self._update_history_scrollbar()
        try:
            self._hist_sb_arrow_timer_id = self.root.after(
                cfg.SCROLLBAR_ARROW_INITIAL_DELAY_MS,
                self._step_hist_arrow_hold,
            )
        except Exception:
            pass
        return "break"

    def _step_hist_arrow_hold(self) -> None:
        self._hist_sb_arrow_timer_id = None
        direction = getattr(self, "_hist_sb_arrow_hold", None)
        if getattr(self, "_closed", False) or direction is None:
            return
        h_canv = getattr(self, "history_canvas", None)
        if h_canv is not None:
            try:
                h_canv.yview_scroll(int(direction), "units")
            except Exception:
                pass
        self._update_history_scrollbar()
        try:
            self._hist_sb_arrow_timer_id = self.root.after(
                cfg.SCROLLBAR_ARROW_REPEAT_MS,
                self._step_hist_arrow_hold,
            )
        except Exception:
            pass

    def _on_hist_sb_arrow_release(self, _event: object = None) -> str:
        self._cancel_hist_sb_timers()
        if not self._is_pointer_in_hist_sb_zone():
            self._hist_sb_hover = False
        self._update_history_scrollbar()
        return "break"

    def _on_hist_sb_track_click(self, event: object) -> str:
        self._cancel_input_focus_timer()
        thumb_rect = getattr(self, "_hist_sb_thumb_rect", None)
        h_canv = getattr(self, "history_canvas", None)
        if thumb_rect is None or h_canv is None:
            return "break"
        try:
            first, last = h_canv.yview()
            if (float(last) - float(first)) >= 0.999:
                return "break"
            _tx0, ty0, _tx1, ty1 = thumb_rect
            click_y = float(getattr(event, "y", 0.0))
            if click_y < ty0:
                h_canv.yview_scroll(-1, "pages")
            elif click_y > ty1:
                h_canv.yview_scroll(1, "pages")
        except Exception:
            pass
        self._update_history_scrollbar()
        return "break"

    def _on_placeholder_click(self, _event: object = None) -> str:
        """Clicking the placeholder label always focuses self.entry with caret at index 0."""
        self._cancel_input_focus_timer()
        input_win = getattr(self, "input_win", None)
        if input_win is not None:
            try:
                input_win.focus_force()
            except Exception:
                pass
        entry = getattr(self, "entry", None)
        if entry is not None:
            try:
                entry.focus_set()
                entry.icursor(0)
            except Exception:
                pass
        return "break"

    def _focus_entry_from_box(self, _event: object = None) -> str:
        self._cancel_input_focus_timer()
        input_win = getattr(self, "input_win", None)
        if input_win is not None:
            try:
                input_win.focus_force()
            except Exception:
                pass
        entry = getattr(self, "entry", None)
        if entry is not None:
            try:
                entry.focus_set()
            except Exception:
                pass
        return "break"

    def _focus_teach_from_box(self, _event: object = None) -> str:
        self._cancel_input_focus_timer()
        input_win = getattr(self, "input_win", None)
        if input_win is not None:
            try:
                input_win.focus_force()
            except Exception:
                pass
        t_entry = getattr(self, "teach_entry", None)
        if t_entry is not None:
            try:
                t_entry.focus_set()
            except Exception:
                pass
        return "break"

    def _sync_entry_placeholder(self) -> None:
        lbl = getattr(self, "_entry_placeholder", None)
        entry = getattr(self, "entry", None)
        if lbl is None or entry is None:
            return
        try:
            if entry.get() == "":
                lbl.place(x=2, rely=0.5, anchor="w")
            else:
                lbl.place_forget()
        except Exception:
            pass

    def _on_input_focus_out_entry(self, event: object = None) -> None:
        self._sync_entry_placeholder()
        self._update_history_scrollbar()
        self._on_input_focus_out(event)

    def _apply_input_theme_colors(self) -> None:
        """Apply active theme.json colors to all live input_win widgets without altering text/history."""
        skin = getattr(self, "_chat_skin", None)
        if skin is None:
            return
        tc = skin.theme_colors
        pal = skin.palette
        widget_specs = (
            (getattr(self, "entry", None), {"bg": tc["field"], "fg": tc["text"], "insertbackground": tc["text"]}),
            (getattr(self, "_entry_placeholder", None), {"bg": tc["field"], "fg": tc["placeholder"]}),
            (getattr(self, "teach_frame", None), {"bg": tc["field"] if getattr(self, "_input_borderless", False) else tc["panel"]}),
            (getattr(self, "teach_entry", None), {"bg": tc["field"], "fg": tc["text"], "insertbackground": tc["text"]}),
            (getattr(self, "history_frame", None), {"bg": tc["panel"]}),
            (getattr(self, "history_canvas", None), {"bg": tc["panel"]}),
        )
        for widget, kwargs in widget_specs:
            if widget is None:
                continue
            try:
                widget.configure(**kwargs)
            except Exception:
                pass
        if not getattr(self, "_input_borderless", False):
            fb_specs = (
                (getattr(self, "input_win", None), {"bg": tc["panel"]}),
                (getattr(self, "input_inner", None), {"bg": tc["panel"]}),
                (getattr(self, "input_header", None), {"bg": tc["panel"]}),
                (getattr(self, "input_row", None), {"bg": tc["panel"]}),
                (getattr(self, "teach_label", None), {"bg": tc["panel"], "fg": tc["label"]}),
                (getattr(self, "history_toggle_btn", None), {"bg": tc["button"], "activebackground": pal.btn_hover_bg, "fg": tc["text"], "activeforeground": tc["text"]}),
                (getattr(self, "input_close_btn", None), {"bg": tc["button"], "activebackground": pal.close_hover_bg, "fg": tc["text"], "activeforeground": tc["text"]}),
                (getattr(self, "teach_save_btn", None), {"bg": pal.accent, "activebackground": pal.accent, "fg": pal.accent_text, "activeforeground": pal.accent_text}),
                (getattr(self, "teach_cancel_btn", None), {"bg": tc["button"], "activebackground": pal.btn_hover_bg, "fg": tc["text"], "activeforeground": tc["text"]}),
                (getattr(self, "input_send_btn", None), {"bg": pal.accent, "activebackground": pal.accent, "fg": pal.accent_text, "activeforeground": pal.accent_text}),
            )
            for widget, kwargs in fb_specs:
                if widget is None:
                    continue
                try:
                    widget.configure(**kwargs)
                except Exception:
                    pass
            if getattr(self, "_history_expanded", False):
                self._render_history_bubbles(force_bottom=False)
        self._sync_entry_placeholder()
        self._update_history_scrollbar()

    def _draw_canvas_button(
        self,
        canvas: tk.Canvas,
        tag: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        radius: float,
        text: str,
        *,
        fill: str,
        hover_fill: str,
        outline: str,
        text_fill: str,
        font: tkfont.Font,
        outline_w: int,
        command: Callable[[], None],
    ) -> None:
        bg_tag = f"{tag}_bg"
        pts = skin_mod.rounded_rect_points(x0, y0, x1, y1, radius, steps=3)
        canvas.create_polygon(
            pts,
            fill=fill,
            outline=outline,
            width=outline_w,
            tags=("input_ui", tag, bg_tag),
        )
        canvas.create_text(
            (x0 + x1) * 0.5,
            (y0 + y1) * 0.5,
            text=text,
            fill=text_fill,
            font=font,
            anchor="center",
            tags=("input_ui", tag, f"{tag}_txt"),
        )

        def _enter(_e: object = None) -> None:
            try:
                canvas.itemconfigure(bg_tag, fill=hover_fill)
                canvas.configure(cursor="hand2")
            except Exception:
                pass

        def _leave(_e: object = None) -> None:
            try:
                canvas.itemconfigure(bg_tag, fill=fill)
                canvas.configure(cursor="")
            except Exception:
                pass

        def _click(_e: object = None) -> str:
            self._cancel_input_focus_timer()
            command()
            return "break"

        canvas.tag_bind(tag, "<Enter>", _enter)
        canvas.tag_bind(tag, "<Leave>", _leave)
        canvas.tag_bind(tag, "<Button-1>", _click)

    def _fit_canvas_label_text(self, text: str, max_px: int) -> str:
        raw = str(text or "")
        if self._input_small_font.measure(raw) <= max_px:
            return raw
        trimmed = raw.rstrip()
        while trimmed and self._input_small_font.measure(trimmed + "…") > max_px:
            trimmed = trimmed[:-1].rstrip()
        return (trimmed + "…") if trimmed else "…"

    def _draw_canvas_png_button(
        self,
        canvas: tk.Canvas,
        tag: str,
        btn_name: str,
        x0: float,
        y0: float,
        text: str,
        *,
        text_fill: str,
        font: tkfont.Font,
        eff_scale: float,
        fallback_w: int,
        fallback_h: int,
        fallback_fill: str,
        fallback_hover: str,
        outline: str,
        outline_w: int,
        command: Callable[[], None],
    ) -> tuple[int, int]:
        """Draw a pre-rendered pebble PNG button with optional centered body label; returns (w, body_h)."""
        img_norm, img_hover = self._chat_skin.load_button_pair(btn_name, eff_scale, master=self.input_win)
        if img_norm is None:
            self._draw_canvas_button(
                canvas,
                tag,
                x0,
                y0,
                x0 + fallback_w,
                y0 + fallback_h,
                max(4.0, fallback_h * 0.45),
                text,
                fill=fallback_fill,
                hover_fill=fallback_hover,
                outline=outline,
                text_fill=text_fill,
                font=font,
                outline_w=outline_w,
                command=command,
            )
            self._input_btn_rects[btn_name] = (x0, y0, x0 + fallback_w, y0 + fallback_h)
            return fallback_w, fallback_h

        self._input_btn_photo_refs.append(img_norm)
        if img_hover is not None and img_hover is not img_norm:
            self._input_btn_photo_refs.append(img_hover)

        w = int(img_norm.width())
        h = int(img_norm.height())
        shadow_px = max(1, round(cfg.INPUT_BUTTON_SHADOW_BASE_PX * eff_scale))
        body_h = max(10, h - shadow_px)
        img_tag = f"{tag}_img"
        canvas.create_image(x0, y0, image=img_norm, anchor="nw", tags=("input_ui", tag, img_tag))
        if text:
            canvas.create_text(
                x0 + w * 0.5,
                y0 + body_h * 0.5,
                text=text,
                fill=text_fill,
                font=font,
                anchor="center",
                tags=("input_ui", tag, f"{tag}_txt"),
            )
        self._input_btn_rects[btn_name] = (x0, y0, x0 + w, y0 + body_h)

        def _enter(_e: object = None) -> None:
            try:
                if img_hover is not None:
                    canvas.itemconfigure(img_tag, image=img_hover)
                canvas.configure(cursor="hand2")
            except Exception:
                pass

        def _leave(_e: object = None) -> None:
            try:
                canvas.itemconfigure(img_tag, image=img_norm)
                canvas.configure(cursor="")
            except Exception:
                pass

        def _click(_e: object = None) -> str:
            self._cancel_input_focus_timer()
            command()
            return "break"

        canvas.tag_bind(tag, "<Enter>", _enter)
        canvas.tag_bind(tag, "<Leave>", _leave)
        canvas.tag_bind(tag, "<Button-1>", _click)
        return w, body_h

    def _render_input_canvas_interior(
        self,
        insets: skin_mod.SkinInsets,
        inner_w: int,
        inner_h: int,
        eff_scale: float,
    ) -> None:
        """Draw pebble PNG buttons, pill fields, chat bubbles on stone & slim scrollbar."""
        bg_canvas = getattr(self, "input_bg_canvas", None)
        if bg_canvas is None:
            return

        bg_canvas.delete("input_ui")
        self._input_btn_photo_refs = []
        self._input_btn_rects = {}
        tc = self._chat_skin.theme_colors
        pal = self._chat_skin.palette
        field_bg = tc["field"]
        btn_bg = tc["button"]
        btn_hover = pal.btn_hover_bg
        text_col = tc["text"]
        label_col = tc["label"]
        border_col = pal.bubble_border
        shadow_col = pal.bubble_shadow

        s = float(eff_scale)
        ix0 = insets.left
        iy0 = insets.top
        ix1 = ix0 + inner_w
        iy1 = iy0 + inner_h

        pad_x = max(5, round(6 * s))
        pad_y = max(3, round(4 * s))
        gap_x = max(4, round(5 * s))
        lw = max(1, round(1.3 * s))
        sh = max(1, round(1.5 * s))

        # 1) Header row (same position & body size as 4e.2: history 74x21, close 21x21)
        y_hdr = iy0 + pad_y
        hist_label = "Lịch sử ▴" if getattr(self, "_history_expanded", False) else "Lịch sử ▾"
        _hw_btn, h_hdr_body = self._draw_canvas_png_button(
            bg_canvas,
            "inp_btn_hist",
            "history",
            ix0 + pad_x,
            y_hdr,
            hist_label,
            text_fill=text_col,
            font=self._input_small_font,
            eff_scale=s,
            fallback_w=round(74 * s),
            fallback_h=round(21 * s),
            fallback_fill=btn_bg,
            fallback_hover=btn_hover,
            outline=border_col,
            outline_w=lw,
            command=self._toggle_history_view,
        )
        close_norm, _close_hov = self._chat_skin.load_button_pair("close", s, master=self.input_win)
        w_close = int(close_norm.width()) if close_norm is not None else round(21 * s)
        self._draw_canvas_png_button(
            bg_canvas,
            "inp_btn_close",
            "close",
            ix1 - pad_x - w_close,
            y_hdr,
            "×",
            text_fill=text_col,
            font=self._input_close_font,
            eff_scale=s,
            fallback_w=round(21 * s),
            fallback_h=round(21 * s),
            fallback_fill=btn_bg,
            fallback_hover=pal.close_hover_bg,
            outline=border_col,
            outline_w=lw,
            command=self._hide_input_popup,
        )

        # 2) Input row (pinned cleanly to bottom; square rounded amber Send PNG 29x29 + pill entry)
        send_norm, _send_hov = self._chat_skin.load_button_pair("send", s, master=self.input_win)
        shadow_px = max(1, round(cfg.INPUT_BUTTON_SHADOW_BASE_PX * s))
        w_send = int(send_norm.width()) if send_norm is not None else round(29 * s)
        h_send_body = max(20, int(send_norm.height()) - shadow_px) if send_norm is not None else round(29 * s)
        h_inp = h_send_body
        y_inp = iy1 - pad_y - h_inp
        send_x0 = ix1 - pad_x - w_send
        self._draw_canvas_png_button(
            bg_canvas,
            "inp_btn_send",
            "send",
            send_x0,
            y_inp,
            "",
            text_fill=pal.accent_text,
            font=self._input_small_font,
            eff_scale=s,
            fallback_w=round(29 * s),
            fallback_h=round(29 * s),
            fallback_fill=pal.accent,
            fallback_hover=pal.accent,
            outline=border_col,
            outline_w=lw,
            command=self._on_send,
        )
        e_bx0 = ix0 + pad_x
        e_bx1 = send_x0 - gap_x
        r_pill = h_inp * 0.5
        bg_canvas.create_polygon(
            skin_mod.rounded_rect_points(e_bx0, y_inp + sh, e_bx1, y_inp + h_inp + sh, r_pill, steps=6),
            fill=shadow_col,
            outline="",
            tags=("input_ui", "inp_entry_shadow"),
        )
        bg_canvas.create_polygon(
            skin_mod.rounded_rect_points(e_bx0, y_inp, e_bx1, y_inp + h_inp, r_pill, steps=6),
            fill=field_bg,
            outline=border_col,
            width=lw,
            tags=("input_ui", "inp_entry_box"),
        )
        bg_canvas.tag_bind("inp_entry_box", "<Button-1>", self._focus_entry_from_box)
        ex_pad = max(10, round(12 * s))
        ey_pad = max(4, round(5 * s))
        ew = max(20, (e_bx1 - e_bx0) - 2 * ex_pad)
        eh = max(14, h_inp - 2 * ey_pad)
        ex = e_bx0 + ex_pad
        ey = y_inp + ey_pad
        if self._input_entry_item is None:
            self._input_entry_item = bg_canvas.create_window(
                ex, ey, window=self.entry, width=ew, height=eh, anchor="nw"
            )
        else:
            bg_canvas.coords(self._input_entry_item, ex, ey)
            bg_canvas.itemconfigure(self._input_entry_item, width=ew, height=eh)

        slots: dict[str, tuple[int, int, int, int]] = {
            "inner": (ix0, iy0, inner_w, inner_h),
            "entry_box": (e_bx0, y_inp, e_bx1 - e_bx0, h_inp),
            "entry_widget": (ex, ey, ew, eh),
        }

        # 3) Teach row (immediately above input row when open; pebble Lưu + Hủy PNGs + pill teach field)
        teach_open = bool(getattr(self, "_teach_open", False))
        y_teach = y_inp
        if teach_open:
            save_norm, _save_hov = self._chat_skin.load_button_pair("save", s, master=self.input_win)
            cancel_norm, _cancel_hov = self._chat_skin.load_button_pair("cancel", s, master=self.input_win)
            w_save = int(save_norm.width()) if save_norm is not None else round(40 * s)
            w_cancel = int(cancel_norm.width()) if cancel_norm is not None else round(39 * s)
            h_teach = max(18, int(save_norm.height()) - shadow_px) if save_norm is not None else round(23 * s)
            y_teach = y_inp - max(5, round(6 * s)) - h_teach
            max_lbl_w = max(round(48 * s), round(inner_w * 0.46))
            lbl_text = self._fit_canvas_label_text(getattr(self, "_teach_label_text", "Câu đúng:"), max_lbl_w)
            lbl_w = self._input_small_font.measure(lbl_text)
            bg_canvas.create_text(
                ix0 + pad_x,
                y_teach + h_teach * 0.5,
                text=lbl_text,
                fill=label_col,
                font=self._input_small_font,
                anchor="w",
                tags=("input_ui", "inp_teach_label"),
            )
            cx0 = ix1 - pad_x - w_cancel
            sx0 = cx0 - gap_x - w_save
            self._draw_canvas_png_button(
                bg_canvas,
                "inp_btn_save",
                "save",
                sx0,
                y_teach,
                "Lưu",
                text_fill=pal.accent_text,
                font=self._input_small_font,
                eff_scale=s,
                fallback_w=round(40 * s),
                fallback_h=round(23 * s),
                fallback_fill=pal.accent,
                fallback_hover=pal.accent,
                outline=border_col,
                outline_w=lw,
                command=self._on_teach_submit,
            )
            self._draw_canvas_png_button(
                bg_canvas,
                "inp_btn_cancel",
                "cancel",
                cx0,
                y_teach,
                "Hủy",
                text_fill=text_col,
                font=self._input_small_font,
                eff_scale=s,
                fallback_w=round(39 * s),
                fallback_h=round(23 * s),
                fallback_fill=btn_bg,
                fallback_hover=btn_hover,
                outline=border_col,
                outline_w=lw,
                command=self._cancel_teach_box,
            )
            t_bx0 = ix0 + pad_x + lbl_w + gap_x
            t_bx1 = sx0 - gap_x
            r_teach = h_teach * 0.5
            bg_canvas.create_polygon(
                skin_mod.rounded_rect_points(t_bx0, y_teach + sh, t_bx1, y_teach + h_teach + sh, r_teach, steps=5),
                fill=shadow_col,
                outline="",
                tags=("input_ui", "inp_teach_shadow"),
            )
            bg_canvas.create_polygon(
                skin_mod.rounded_rect_points(t_bx0, y_teach, t_bx1, y_teach + h_teach, r_teach, steps=5),
                fill=field_bg,
                outline=border_col,
                width=lw,
                tags=("input_ui", "inp_teach_box"),
            )
            bg_canvas.tag_bind("inp_teach_box", "<Button-1>", self._focus_teach_from_box)
            tx_pad = max(8, round(9 * s))
            ty_pad = max(3, round(3 * s))
            tw = max(20, (t_bx1 - t_bx0) - 2 * tx_pad)
            th = max(14, h_teach - 2 * ty_pad)
            tx = t_bx0 + tx_pad
            ty = y_teach + ty_pad
            if self._input_teach_item is None:
                self._input_teach_item = bg_canvas.create_window(
                    tx, ty, window=self.teach_frame, width=tw, height=th, anchor="nw"
                )
            else:
                bg_canvas.coords(self._input_teach_item, tx, ty)
                bg_canvas.itemconfigure(self._input_teach_item, width=tw, height=th)
            slots["teach_widget"] = (tx, ty, tw, th)
        elif self._input_teach_item is not None:
            bg_canvas.delete(self._input_teach_item)
            self._input_teach_item = None

        # 4) History area (NO outer box — chat bubbles float directly over the stone PNG!)
        hist_open = bool(getattr(self, "_history_expanded", False))
        if hist_open:
            y_hist = y_hdr + h_hdr_body + max(4, round(5 * s))
            y_hist_bottom = (y_teach if teach_open else y_inp) - max(4, round(5 * s))
            h_hist = max(round(40 * s), y_hist_bottom - y_hist)
            zone_w = max(10, round(cfg.SCROLLBAR_ZONE_WIDTH_PX * s))
            zone_x1 = ix1 - pad_x
            zone_x0 = zone_x1 - zone_w
            self._hist_sb_zone_rect = (int(zone_x0), int(y_hist), int(zone_x1), int(y_hist + h_hist))
            self._hist_sb_rect = self._hist_sb_zone_rect
            hx = ix0 + pad_x
            hy = y_hist
            hw = max(40, int(zone_x0 - max(2, round(2 * s)) - hx))
            hh = int(h_hist)
            self._hist_area_rect = (int(hx), int(hy), int(zone_x1), int(y_hist + h_hist))
            self._hist_bg_photo_ref = skin_mod.extract_wall_subphoto(
                self._input_photo_ref,
                hx,
                hy,
                hw,
                hh,
                master=self.history_canvas,
            )
            if self._input_history_item is None:
                self._input_history_item = bg_canvas.create_window(
                    hx, hy, window=self.history_frame, width=hw, height=hh, anchor="nw"
                )
            else:
                bg_canvas.coords(self._input_history_item, hx, hy)
                bg_canvas.itemconfigure(self._input_history_item, width=hw, height=hh)
            slots["history_widget"] = (hx, hy, hw, hh)
        else:
            self._cancel_hist_sb_timers()
            if self._input_history_item is not None:
                bg_canvas.delete(self._input_history_item)
                self._input_history_item = None
            bg_canvas.delete("inp_hist_sb")
            self._hist_sb_zone_rect = None
            self._hist_sb_rect = None
            self._hist_sb_track_rect = None
            self._hist_sb_thumb_rect = None
            self._hist_area_rect = None
            self._hist_bg_photo_ref = None
            self._history_scrollbar_visible = False
            self._hist_sb_expanded = False
            self._hist_sb_drag = None

        self._input_layout_slots = slots
        try:
            self._input_ui_bounds = bg_canvas.bbox("input_ui")
        except Exception:
            self._input_ui_bounds = None
        if hist_open:
            self._render_history_bubbles(force_bottom=False)
        self._apply_input_theme_colors()
        try:
            self.root.after_idle(self._update_history_scrollbar)
        except Exception:
            pass

    def _apply_input_frame(self) -> tuple[int, int]:
        """Load PNG frame for current theme/mode/DPI and lay out Canvas interior or fallback Frame."""
        mode = self._current_input_mode()
        info = self._chat_skin.load_frame(mode, self._dpi_scale, master=self.input_win)
        photo = info["photo"]
        win_w = int(info["win_w"])  # type: ignore[arg-type]
        win_h = int(info["win_h"])  # type: ignore[arg-type]
        insets = info["insets"]
        inner_w = int(info["inner_w"])  # type: ignore[arg-type]
        inner_h = int(info["inner_h"])  # type: ignore[arg-type]
        eff_scale = float(info["eff_scale"])  # type: ignore[arg-type]
        self._input_insets = insets  # type: ignore[assignment]
        self._input_inner_w = inner_w
        self._input_inner_h = inner_h

        bg_canvas = getattr(self, "input_bg_canvas", None)
        if getattr(self, "_input_borderless", False) and bg_canvas is not None:
            self._input_w = win_w
            self._input_h = win_h
            bg_canvas.configure(width=win_w, height=win_h)
            if self._input_photo_item is not None:
                bg_canvas.delete(self._input_photo_item)
                self._input_photo_item = None
            if photo is not None:
                self._input_photo_ref = photo
                self._input_photo_item = bg_canvas.create_image(0, 0, image=photo, anchor="nw")
                bg_canvas.tag_lower(self._input_photo_item)
            else:
                self._input_photo_ref = None
                self._input_photo_item = bg_canvas.create_rectangle(
                    0, 0, win_w, win_h, fill=self._chat_skin.theme_colors["panel"], outline="#111111", width=2
                )
                bg_canvas.tag_lower(self._input_photo_item)
            self._render_input_canvas_interior(
                insets,  # type: ignore[arg-type]
                inner_w,
                inner_h,
                eff_scale,
            )
            return self._input_w, self._input_h

        # Fallback -toolwindow mode uses inner dimensions directly
        self._input_w = max(cfg.INPUT_POPUP_WIDTH, inner_w)
        self._input_h = inner_h
        self._apply_input_theme_colors()
        return self._input_w, self._input_h

    def measure_input_content_fit(self) -> dict[str, object]:
        """Measure real embedded widget reqwidth/reqheight and Canvas bounds vs inner frame area."""
        mode = self._current_input_mode()
        insets = self._input_insets
        inner_w = int(self._input_inner_w)
        inner_h = int(self._input_inner_h)
        if not getattr(self, "_input_borderless", False):
            inner = getattr(self, "input_inner", None)
            reqw = int(inner.winfo_reqwidth()) if inner is not None else 0
            reqh = int(inner.winfo_reqheight()) if inner is not None else 0
            return {
                "mode": mode,
                "inner_w": inner_w,
                "inner_h": inner_h,
                "used_w": reqw,
                "used_h": reqh,
                "widgets": {"input_inner": (reqw, reqh, inner_w, inner_h)},
                "fits": (reqw <= inner_w and reqh <= inner_h),
            }

        slots = getattr(self, "_input_layout_slots", {})
        widgets_report: dict[str, tuple[int, int, int, int]] = {}
        fits = True
        for key, widget in (
            ("entry_widget", getattr(self, "entry", None)),
            ("teach_widget", getattr(self, "teach_frame", None)),
            ("history_widget", getattr(self, "history_frame", None)),
        ):
            if key not in slots or widget is None:
                continue
            _, _, sw, sh = slots[key]
            rw = int(widget.winfo_reqwidth())
            rh = int(widget.winfo_reqheight())
            widgets_report[key] = (rw, rh, sw, sh)
            if rh > sh or (key != "history_widget" and rw > sw):
                fits = False

        bounds = getattr(self, "_input_ui_bounds", None)
        used_w = 0
        used_h = 0
        if bounds is not None:
            bx0, by0, bx1, by1 = bounds
            used_w = round(bx1 - bx0)
            used_h = round(by1 - by0)
            if (
                bx0 < insets.left - 1
                or by0 < insets.top - 1
                or bx1 > insets.left + inner_w + 1
                or by1 > insets.top + inner_h + 1
            ):
                fits = False

        return {
            "mode": mode,
            "inner_w": inner_w,
            "inner_h": inner_h,
            "used_w": used_w,
            "used_h": used_h,
            "widgets": widgets_report,
            "fits": fits,
        }

    def set_frame_theme(self, theme_name: str, *, persist: bool = True) -> str:
        """Switch chat frame theme ('light' | 'night') live, preserving typed text & RAM history."""
        resolved = self._chat_skin.set_theme(theme_name)
        self._frame_theme = resolved
        var = getattr(self, "_night_theme_var", None)
        if var is not None:
            var.set(resolved == "night")
        if persist:
            try:
                skin_mod.save_frame_theme(resolved, self._config_path)
            except Exception:
                pass
        if not getattr(self, "_closed", False):
            self._apply_input_frame()
            try:
                if self.input_win.winfo_ismapped():
                    self._position_input_popup()
                    self._reposition_popups()
            except Exception:
                pass
            sw = getattr(self, "settings_window", None)
            if sw is not None:
                try:
                    sw.set_value("frame_theme", resolved == "night")
                    sw.apply_theme(resolved)
                except Exception:
                    pass
            menu = getattr(self, "menu", None)
            if menu is not None and hasattr(menu, "apply_theme"):
                try:
                    menu.apply_theme(resolved)
                except Exception:
                    pass
        return resolved

    def _on_toggle_night_theme(self) -> None:
        want_night = bool(self._night_theme_var.get())
        self.set_frame_theme("night" if want_night else "light", persist=True)

    def _toggle_history_view(self) -> None:
        self._history_expanded = not bool(getattr(self, "_history_expanded", False))
        if self._history_expanded:
            self._refresh_history_view()
        if getattr(self, "_input_borderless", False):
            self._apply_input_frame()
        else:
            s_in = float(getattr(self, "_input_scale", 1.0))
            pad_x = max(3, round(4 * s_in))
            gap_y = max(2, round(2 * s_in))
            if self._history_expanded:
                anchor_before = self.teach_frame if getattr(self, "_teach_open", False) else self.input_row
                self.history_frame.pack(fill=tk.X, padx=pad_x, pady=(gap_y, 0), before=anchor_before)
                if self.history_toggle_btn is not None:
                    self.history_toggle_btn.configure(text="Lịch sử ▴")
            else:
                self.history_frame.pack_forget()
                if self.history_toggle_btn is not None:
                    self.history_toggle_btn.configure(text="Lịch sử ▾")
        try:
            if self.input_win.winfo_ismapped():
                self._position_input_popup()
                self._reposition_popups()
                self.entry.focus_set()
        except Exception:
            pass

    def _open_history_view(self) -> None:
        if self._hidden or self._closed:
            return
        if not getattr(self, "_history_expanded", False):
            self._history_expanded = True
            if not getattr(self, "_input_borderless", False):
                s_in = float(getattr(self, "_input_scale", 1.0))
                pad_x = max(3, round(4 * s_in))
                gap_y = max(2, round(2 * s_in))
                anchor_before = self.teach_frame if getattr(self, "_teach_open", False) else self.input_row
                self.history_frame.pack(fill=tk.X, padx=pad_x, pady=(gap_y, 0), before=anchor_before)
                if self.history_toggle_btn is not None:
                    self.history_toggle_btn.configure(text="Lịch sử ▴")
        self._refresh_history_view()
        self._show_input_popup()

    def _cancel_input_focus_timer(self) -> None:
        tid = getattr(self, "_input_focus_timer_id", None)
        if tid is not None:
            try:
                self.root.after_cancel(tid)
            except Exception:
                pass
            self._input_focus_timer_id = None

    def _is_widget_in_own_chat_windows(self, widget: object) -> bool:
        if widget is None:
            return False
        targets = (
            getattr(self, "input_win", None),
            getattr(self, "bubble_win", None),
            getattr(self, "root", None),
        )
        cur = widget
        while cur is not None:
            if cur in targets:
                return True
            cur = getattr(cur, "master", None)
        return False

    def _on_input_focus_out(self, _event: object = None) -> None:
        self._cancel_input_focus_timer()
        if getattr(self, "_closed", False):
            return
        self._input_focus_timer_id = self.root.after(
            cfg.INPUT_FOCUS_OUT_DELAY_MS,
            self._check_input_focus_out,
        )

    def _check_input_focus_out(self) -> None:
        self._input_focus_timer_id = None
        if getattr(self, "_closed", False) or getattr(self, "_teach_open", False):
            return
        try:
            if not self.input_win.winfo_ismapped():
                return
            if self.entry.get().strip() != "":
                return
            focused = self.root.focus_get()
        except Exception:
            return
        if self._is_widget_in_own_chat_windows(focused):
            return
        self._hide_input_popup()

    def _restore_entry_focus_if_open(self) -> None:
        input_win = getattr(self, "input_win", None)
        if input_win is None or getattr(self, "_teach_open", False):
            return
        try:
            if input_win.winfo_ismapped():
                input_win.focus_force()
                self.entry.focus_set()
        except Exception:
            pass

    def _hide_teach_box(self) -> None:
        self._teach_mode = "sai_wrong"
        self._teach_word = None
        self._teach_open = False
        self.teach_entry.delete(0, tk.END)
        if getattr(self, "_input_borderless", False):
            bg_canvas = getattr(self, "input_bg_canvas", None)
            t_item = getattr(self, "_input_teach_item", None)
            if bg_canvas is not None and t_item is not None:
                try:
                    bg_canvas.delete(t_item)
                except Exception:
                    pass
                self._input_teach_item = None
        else:
            self.teach_frame.pack_forget()
        input_win = getattr(self, "input_win", None)
        is_mapped = False
        if input_win is not None:
            try:
                is_mapped = bool(input_win.winfo_ismapped())
            except Exception:
                is_mapped = False
        if is_mapped:
            try:
                self._position_input_popup()
                self._reposition_popups()
            except Exception:
                pass
            try:
                input_win.focus_force()
            except Exception:
                pass
            entry = getattr(self, "entry", None)
            if entry is not None:
                entry.focus_set()

    def _cancel_teach_box(self) -> None:
        self._hide_teach_box()
        self.entry.focus_set()

    def _open_teach_box(
        self,
        label_text: str,
        *,
        mode: str,
        word: str | None = None,
    ) -> None:
        self._teach_mode = mode
        self._teach_word = word
        self._teach_open = True
        self._teach_label_text = label_text
        if not getattr(self, "_input_borderless", False):
            if getattr(self, "teach_label", None) is not None:
                self.teach_label.configure(text=label_text)
            s_in = float(getattr(self, "_input_scale", 1.0))
            pad_x = max(3, round(4 * s_in))
            gap_y = max(2, round(2 * s_in))
            if not self.teach_frame.winfo_ismapped():
                self.teach_frame.pack(fill=tk.X, padx=pad_x, pady=(gap_y, 0), before=self.input_row)
        self.teach_entry.delete(0, tk.END)
        self._show_input_popup()
        self.teach_entry.focus_set()

    def _position_input_popup(self) -> None:
        if hasattr(self, "_chat_skin") and (
            getattr(self, "input_bg_canvas", None) is not None or getattr(self, "input_inner", None) is not None
        ):
            iw, ih = self._apply_input_frame()
        else:
            self.input_win.update_idletasks()
            iw = cfg.INPUT_POPUP_WIDTH
            ih = max(cfg.INPUT_POPUP_HEIGHT, self.input_win.winfo_reqheight())
        ix, iy = pet_canvas.compute_input_position(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._canvas_size,
            iw,
            ih,
            self._work_area(),
        )
        self.input_win.geometry(f"{iw}x{ih}+{ix}+{iy}")

    def _show_input_popup(self) -> None:
        if self._hidden or self._closed:
            return
        self._cancel_input_focus_timer()
        self._position_input_popup()
        self.input_win.deiconify()
        self.input_win.lift()
        try:
            if self.bubble_win.winfo_ismapped():
                self._reposition_popups()
        except Exception:
            pass
        self.input_win.focus_force()
        if getattr(self, "_teach_open", False) or self.teach_frame.winfo_ismapped():
            self.teach_entry.focus_set()
        else:
            self.entry.focus_set()

    def _hide_input_popup(self) -> None:
        self._cancel_input_focus_timer()
        cancel_sb = getattr(self, "_cancel_hist_sb_timers", None)
        if callable(cancel_sb):
            cancel_sb()
        self.input_win.withdraw()
        self._hide_teach_box()
        self._reposition_popups()

    def _toggle_input_popup(self) -> None:
        if self.input_win.winfo_ismapped():
            self._hide_input_popup()
        else:
            self._show_input_popup()

    def _on_left_press(self, event: tk.Event[tk.Misc]) -> None:
        self._close_context_menu()
        self._drag_origin = (event.x_root, event.y_root, self._pet_x, self._pet_y)
        self._drag_moved = False

    def _on_left_drag(self, event: tk.Event[tk.Misc]) -> None:
        if self._drag_origin is None:
            return
        sx, sy, ox, oy = self._drag_origin
        dx = event.x_root - sx
        dy = event.y_root - sy
        if (
            abs(dx) >= cfg.PET_DRAG_THRESHOLD_PX
            or abs(dy) >= cfg.PET_DRAG_THRESHOLD_PX
        ):
            self._drag_moved = True
            self._is_moving = False
            self._tilt_offset = 0.0
            self.climb.cancel_for_drag()
            nx, ny = pet_canvas.clamp_position(
                ox + dx,
                oy + dy,
                self._canvas_size,
                self._canvas_size,
                self._work_area(),
            )
            self._pet_x, self._pet_y = nx, ny
            self.root.geometry(f"+{nx}+{ny}")
            self._reposition_popups()

    def _on_left_release(self, _event: tk.Event[tk.Misc]) -> None:
        moved = self._drag_moved
        self._drag_origin = None
        self._drag_moved = False
        wa = self._work_area()
        new_floor_y = max(wa[1], wa[3] - self._canvas_size)
        if self._deferred_floor_change:
            self._deferred_floor_change = False
            if self._pet_y > new_floor_y:
                self._pet_y = new_floor_y
                self.root.geometry(f"+{self._pet_x}+{self._pet_y}")
                self._reposition_popups()
        if not moved:
            self._toggle_input_popup()
            return
        if self._pet_y > new_floor_y:
            self._pet_y = new_floor_y
            self.root.geometry(f"+{self._pet_x}+{self._pet_y}")
            self._reposition_popups()
            return
        drop_h = new_floor_y - self._pet_y
        if drop_h <= 0:
            return
        if drop_h < cfg.DROP_FALL_MIN_HEIGHT_PX:
            self._pet_y = new_floor_y
            self.root.geometry(f"+{self._pet_x}+{self._pet_y}")
            self._reposition_popups()
            return
        self._is_moving = False
        self._tilt_offset = 0.0
        if getattr(self, "_drop_fall", True):
            nx, ny = self.climb.start_drop_fall(self._pet_x, self._pet_y, self._canvas_size, wa)
        else:
            nx, ny = self.climb.start_gentle_glide(self._pet_x, self._pet_y, self._canvas_size, wa)
        self._pet_x, self._pet_y = nx, ny
        self.root.geometry(f"+{nx}+{ny}")
        self._reposition_popups()
        self.render(self._current_state)

    def _is_context_menu_open(self) -> bool:
        menu = getattr(self, "menu", None)
        if menu is not None and hasattr(menu, "is_open"):
            try:
                return bool(menu.is_open())
            except Exception:
                return False
        return False

    def _close_context_menu(self) -> None:
        menu = getattr(self, "menu", None)
        if menu is not None and hasattr(menu, "close"):
            try:
                menu.close()
            except Exception:
                pass

    def _reopen_menu_if_on_pet(self, x_root: int, y_root: int) -> None:
        if self._hidden or self._closed:
            return
        if (
            self._pet_x <= int(x_root) <= self._pet_x + self._canvas_size
            and self._pet_y <= int(y_root) <= self._pet_y + self._canvas_size
        ):
            self._is_moving = False
            self._tilt_offset = 0.0
            self.menu.tk_popup(int(x_root), int(y_root))

    def _on_right_click(self, event: tk.Event[tk.Misc]) -> None:
        self._is_moving = False
        self._tilt_offset = 0.0
        self.menu.tk_popup(int(event.x_root), int(event.y_root))

    def hide_pet(self) -> None:
        """Hide pet + bubble + input and show floating circular restore button."""
        if self._hidden or self._closed:
            return
        self._hidden = True
        self._close_context_menu()
        self.climb.cancel_for_drag()
        self._hide_bubble()
        self._hide_input_popup()
        self.root.withdraw()
        rx, ry = pet_canvas.compute_restore_dot_position(self._work_area())
        self.restore_win.geometry(f"{cfg.RESTORE_DOT_SIZE}x{cfg.RESTORE_DOT_SIZE}+{rx}+{ry}")
        self.restore_win.deiconify()
        self.restore_win.lift()

    def show_pet(self) -> None:
        """Restore hidden pet body from floating restore button."""
        if not self._hidden or self._closed:
            return
        self._hidden = False
        self.restore_win.withdraw()
        self.root.deiconify()
        self.root.lift()
        self._refresh_from_engine(clear_bubble=True)

    def set_character(self, pack_id: str, *, persist: bool = True) -> bool:
        """Hot-swap character painter between Pebble and a custom sprite pack."""
        new_painter, resolved_id = cp.build_painter(
            pack_id,
            characters_dir=self._characters_dir,
        )
        old_painter = self.painter
        self.painter = new_painter
        self._character_id = resolved_id
        old_painter.cleanup()
        if persist:
            try:
                cp.save_character_selection(resolved_id, self._config_path)
            except Exception:
                pass
        if not self._closed:
            self.render(self._current_state)
        return resolved_id == (pack_id or cfg.CHARACTER_DEFAULT_ID)

    def _open_character_dialog(self) -> None:
        if self._closed:
            return
        if self.character_dialog is not None:
            try:
                if self.character_dialog.win.winfo_exists():
                    self.character_dialog.win.deiconify()
                    self.character_dialog.win.lift()
                    return
            except tk.TclError:
                pass

        def _clear_dialog() -> None:
            self.character_dialog = None

        self.character_dialog = CharacterDialog(
            self.root,
            current_id=self._character_id,
            characters_dir=self._characters_dir,
            on_pick=lambda pid: self.set_character(pid, persist=True),
            on_close=_clear_dialog,
        )

    def _sync_autostart_window_state(self, sw: SettingsWindow | None) -> dict[str, object]:
        status = startup_reg.get_autostart_status()
        if sw is not None:
            try:
                sw.set_value("autostart_windows", bool(status["enabled"]))
                sw.set_row_note("autostart_windows", str(status.get("note") or ""))
            except Exception:
                pass
        return status

    def _settings_values_dict(self) -> dict[str, bool]:
        return {
            "walk_taskbar": bool(getattr(self, "_walk_taskbar", True)),
            "allow_window_climb": bool(getattr(self, "_allow_window_climb", True)),
            "playful_climb": bool(getattr(self, "_playful_climb", True)),
            "drop_fall": bool(getattr(self, "_drop_fall", True)),
            "frame_theme": (getattr(self, "_frame_theme", "light") == "night"),
            "input_borderless": bool(getattr(self, "_input_borderless", True)),
            "autostart_windows": bool(startup_reg.get_autostart_status()["enabled"]),
        }

    def _on_setting_toggle(self, key: str, value: bool) -> None:
        if key == "walk_taskbar":
            self.set_walk_taskbar(value, persist=True)
        elif key == "allow_window_climb":
            self.set_allow_window_climb(value, persist=True)
        elif key == "playful_climb":
            self.set_playful_climb(value, persist=True)
        elif key == "drop_fall":
            self.set_drop_fall(value, persist=True)
        elif key == "frame_theme":
            self.set_frame_theme("night" if value else "light", persist=True)
        elif key == "input_borderless":
            self.set_input_borderless(value, persist=True)
        elif key == "autostart_windows":
            self.set_autostart_windows(value)

    def _open_settings_window(self) -> None:
        if self._closed:
            return
        existing = getattr(self, "settings_window", None)
        if existing is not None:
            try:
                if existing.win.winfo_exists():
                    self._sync_autostart_window_state(existing)
                    existing.set_pet_size(self._pet_size)
                    existing.bring_to_front()
                    return
            except tk.TclError:
                pass

        def _clear_settings() -> None:
            self.settings_window = None

        status = startup_reg.get_autostart_status()
        locked = bool(status["locked"])
        note = str(status.get("note") or "")
        initial_vals = self._settings_values_dict()
        initial_vals["autostart_windows"] = bool(status["enabled"])
        self.settings_window = SettingsWindow(
            self.root,
            skin=self._chat_skin,
            dpi_scale=self._dpi_scale,
            borderless=bool(getattr(self, "_input_borderless", True)),
            work_area=self._work_area(),
            initial_values=initial_vals,
            on_toggle=self._on_setting_toggle,
            on_close=_clear_settings,
            anchor_rect=(self._pet_x, self._pet_y, self._canvas_size, self._canvas_size),
            disabled_keys=(frozenset({"autostart_windows"}) if locked else frozenset()),
            disabled_notes=({"autostart_windows": note} if locked else {}),
            row_notes=({"autostart_windows": note} if (not locked and note) else {}),
            pet_size=self._pet_size,
            on_pet_size_change=lambda sz: self.set_pet_size(sz, persist=True),
        )

    def set_pet_size(self, size_key: str, *, persist: bool = True) -> str:
        """Apply pet size preset immediately, anchoring feet/wall and repositioning popups."""
        resolved = str(
            settings_store.validate_setting("pet_size", size_key, log_path=self.error_log_path)
        )
        if persist:
            try:
                settings_store.save_pet_size(resolved, self._config_path, log_path=self.error_log_path)
            except Exception:
                pass

        new_scale = float(cfg.PET_SIZE_SCALES[resolved])
        new_size = pet_geometry.compute_canvas_size(new_scale, self._dpi_scale)
        old_size = int(self._canvas_size)
        wa = self._work_area()
        wa_l, _wa_t, wa_r, _wa_b = wa
        old_cx = self._pet_x + old_size / 2.0
        old_cy = self._pet_y + old_size / 2.0
        old_bottom = self._pet_y + old_size

        climb_mode = self.climb.state.mode
        if climb_mode in ("climb_up", "climb_down"):
            nx = wa_l if self.climb.state.wall_side == "left" else max(wa_l, wa_r - new_size)
            ny = round(old_cy - new_size / 2.0)
        elif climb_mode == "fall":
            nx = round(old_cx - new_size / 2.0)
            ny = round(old_cy - new_size / 2.0)
        else:
            nx = round(old_cx - new_size / 2.0)
            ny = old_bottom - new_size

        nx, ny = pet_canvas.clamp_position(nx, ny, new_size, new_size, wa)
        self._pet_size = resolved
        self._pet_scale = new_scale
        self._canvas_size = new_size
        self._pet_x = nx
        self._pet_y = ny

        if not getattr(self, "_closed", False):
            try:
                self.canvas.configure(width=new_size, height=new_size)
                self.root.geometry(f"{new_size}x{new_size}+{self._pet_x}+{self._pet_y}")
            except tk.TclError:
                pass
            clear_fn = getattr(self.painter, "clear_cache", None)
            if callable(clear_fn):
                clear_fn()
            self.render(self._current_state)
            self._reposition_popups()
            sw = getattr(self, "settings_window", None)
            if sw is not None:
                try:
                    sw.set_pet_size(resolved)
                except Exception:
                    pass
        return resolved

    def set_walk_taskbar(self, enabled: bool, *, persist: bool = True) -> None:
        flag = bool(enabled)
        self._walk_taskbar = flag
        if persist:
            try:
                settings_store.save_walk_taskbar(flag, self._config_path, log_path=self.error_log_path)
            except Exception:
                pass
        if not flag:
            self._is_moving = False
            self._tilt_offset = 0.0
            self._walk_ticks_left = cfg.WALK_PAUSE_MIN_TICKS

    def set_allow_window_climb(self, allowed: bool, *, persist: bool = True) -> None:
        flag = bool(allowed)
        self._allow_window_climb = flag
        var = getattr(self, "_allow_climb_var", None)
        if var is not None:
            var.set(flag)
        if persist:
            try:
                settings_store.save_setting("allow_window_climb", flag, self._config_path, log_path=self.error_log_path)
            except Exception:
                pass
        if not flag:
            self.climb.state.debug_forced = False
            self.climb.state.debug_slip_after_sec = 0.0
            if self.preview.is_active and self.climb.state.mode != "idle":
                self.climb.cancel_for_drag()
            elif self.climb.state.mode in ("climb_up", "climb_down"):
                self.climb.start_fall(reason="blocked")
            elif self.climb.state.mode in ("land", "recover"):
                self.climb.cancel_for_drag()

    def set_playful_climb(self, playful: bool, *, persist: bool = True) -> None:
        flag = bool(playful)
        self._playful_climb = flag
        var = getattr(self, "_playful_climb_var", None)
        if var is not None:
            var.set(flag)
        if persist:
            try:
                settings_store.save_setting("playful_climb", flag, self._config_path, log_path=self.error_log_path)
            except Exception:
                pass
        if not flag and self.climb.state.mode in ("land", "recover"):
            self.climb.cancel_for_drag()

    def set_drop_fall(self, enabled: bool, *, persist: bool = True) -> None:
        flag = bool(enabled)
        self._drop_fall = flag
        var = getattr(self, "_drop_fall_var", None)
        if var is not None:
            var.set(flag)
        if persist:
            try:
                settings_store.save_setting("drop_fall", flag, self._config_path, log_path=self.error_log_path)
            except Exception:
                pass
        if not flag and self.climb.state.fall_reason == "drop" and self.climb.state.mode != "idle":
            self.climb.state.debug_forced = False
            if self.climb.state.mode == "fall":
                self.climb.start_gentle_glide(self._pet_x, self._pet_y, self._canvas_size, self._work_area())
            else:
                self.climb.cancel_for_drag()

    def set_input_borderless(self, enabled: bool, *, persist: bool = True) -> None:
        """Persist input_borderless setting (applied on next app restart)."""
        flag = bool(enabled)
        if persist:
            try:
                settings_store.save_setting("input_borderless", flag, self._config_path, log_path=self.error_log_path)
            except Exception:
                pass

    def set_autostart_windows(self, enabled: bool) -> bool:
        """Toggle Windows HKCU Run entry when running as a frozen executable."""
        if not startup_reg.is_supported_runtime():
            return False
        ok = startup_reg.set_autostart_enabled(bool(enabled))
        self._sync_autostart_window_state(getattr(self, "settings_window", None))
        return ok

    def _on_toggle_window_climb(self) -> None:
        self.set_allow_window_climb(bool(self._allow_climb_var.get()), persist=True)

    def _on_toggle_playful_climb(self) -> None:
        self.set_playful_climb(bool(self._playful_climb_var.get()), persist=True)

    def _on_toggle_drop_fall(self) -> None:
        self.set_drop_fall(bool(self._drop_fall_var.get()), persist=True)

    def _on_tk_callback_exception(self, exc_type, exc_val, exc_tb) -> None:
        tb_text = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
        app_paths.safe_write_stderr(tb_text)
        written_path = self.error_log_path
        try:
            written_path = _log_error_traceback(tb_text, self.error_log_path)
        except OSError:
            pass
        now_mono = time.monotonic()
        if (now_mono - getattr(self, "_last_tk_err_dialog_mono", -999.0)) >= 60.0:
            self._last_tk_err_dialog_mono = now_mono
            try:
                messagebox.showerror(
                    f"{app_paths.APP_NAME} - Lỗi",
                    f"{app_paths.APP_NAME} gặp lỗi ngoài ý muốn.\nĐã ghi log tại: {written_path}",
                )
            except Exception:
                pass

    def _is_debug_action_allowed(self) -> bool:
        if app_paths.is_frozen() and not app_paths.is_dev_override_enabled():
            return False
        engine = getattr(self, "engine", None)
        if engine is not None and not engine.debug:
            return False
        return True

    def trigger_debug_drop(self) -> str | None:
        """Force a drop fall from height for ANY emotion (including negatives & preview_active)."""
        if not self._is_debug_action_allowed():
            return "Chế độ debug đang tắt."
        if self._closed:
            return "Cửa sổ đã đóng."
        if self._hidden:
            return "Pet đang ẩn."
        if not getattr(self, "_drop_fall", True):
            return "Đã tắt Cho phép té khi thả."
        self._is_moving = False
        self._tilt_offset = 0.0
        nx, ny = self.climb.start_debug_drop(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._work_area(),
        )
        self._pet_x, self._pet_y = nx, ny
        self.root.geometry(f"+{nx}+{ny}")
        self._reposition_popups()
        self.render(self._current_state)
        return None

    def trigger_debug_slip(self) -> str | None:
        """Force a climb-then-slip sequence right away (bypasses preview & cooldown; respects allow & blocks)."""
        if not self._is_debug_action_allowed():
            return "Chế độ debug đang tắt."
        if self._closed:
            return "Cửa sổ đã đóng."
        if self._hidden:
            return "Pet đang ẩn."
        if not self._allow_window_climb:
            return "Đã tắt Cho phép leo/treo cửa sổ."
        active_state = self.preview.resolve(self._current_state)
        reason = climb_motion.describe_climb_block_reason(active_state)
        if reason is not None:
            return reason
        self._is_moving = False
        self._tilt_offset = 0.0
        nx, ny = self.climb.start_debug_climb_then_slip(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._work_area(),
        )
        self._pet_x, self._pet_y = nx, ny
        self.root.geometry(f"+{nx}+{ny}")
        self.render(self._current_state)
        return None

    def trigger_debug_slip_down(self) -> str | None:
        """Force a climb_down-then-slip sequence right away (bypasses preview & cooldown; respects allow & blocks)."""
        if not self._is_debug_action_allowed():
            return "Chế độ debug đang tắt."
        if self._closed:
            return "Cửa sổ đã đóng."
        if self._hidden:
            return "Pet đang ẩn."
        if not self._allow_window_climb:
            return "Đã tắt Cho phép leo/treo cửa sổ."
        active_state = self.preview.resolve(self._current_state)
        reason = climb_motion.describe_climb_block_reason(active_state)
        if reason is not None:
            return reason
        cur_wall = (
            self.climb.state.wall_side
            if self.climb.state.mode in ("climb_up", "climb_down")
            else None
        )
        self._is_moving = False
        self._tilt_offset = 0.0
        nx, ny = self.climb.start_debug_climb_then_slip(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._work_area(),
            wall_side=cur_wall,
            mode="climb_down",
        )
        self._pet_x, self._pet_y = nx, ny
        self.root.geometry(f"+{nx}+{ny}")
        self.render(self._current_state)
        return None

    def trigger_debug_climb(self) -> str | None:
        """Force a screen-edge climb right away (bypasses preview & cooldown; respects allow & blocks)."""
        if not self._is_debug_action_allowed():
            return "Chế độ debug đang tắt."
        if self._closed:
            return "Cửa sổ đã đóng."
        if self._hidden:
            return "Pet đang ẩn."
        if not self._allow_window_climb:
            return "Đã tắt Cho phép leo/treo cửa sổ."
        active_state = self.preview.resolve(self._current_state)
        reason = climb_motion.describe_climb_block_reason(active_state)
        if reason is not None:
            return reason
        self._is_moving = False
        self._tilt_offset = 0.0
        nx, ny = self.climb.start_climb(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._work_area(),
            debug_forced=True,
        )
        self._pet_x, self._pet_y = nx, ny
        self.root.geometry(f"+{nx}+{ny}")
        self.render(self._current_state)
        return None

    def toggle_debug_floor(self) -> str:
        """Toggle simulated floor between system taskbar and monitor bottom (works in preview)."""
        if not self._is_debug_action_allowed():
            return "Chế độ debug đang tắt."
        self._debug_floor_override = not self._debug_floor_override
        new_raw = self._raw_work_area()
        changed, prev_wa, new_wa = self.floor_tracker.force_apply(new_raw)
        if changed:
            self._apply_confirmed_floor(prev_wa, new_wa)
        if not self._closed:
            self.render(self._current_state)
        return (
            "Sàn giả lập: Mép dưới màn hình"
            if self._debug_floor_override
            else "Sàn: Theo hệ thống (Taskbar)"
        )

    def reset_debug_floor(self) -> None:
        """Reset simulated floor override back to system floor."""
        if not self._debug_floor_override:
            return
        self._debug_floor_override = False
        if self._closed:
            return
        new_raw = self._raw_work_area()
        changed, prev_wa, new_wa = self.floor_tracker.force_apply(new_raw)
        if changed:
            self._apply_confirmed_floor(prev_wa, new_wa)
        self.render(self._current_state)

    def _open_debug_panel(self) -> None:
        if not self._is_debug_action_allowed() or self._closed:
            return
        if self.debug_panel is not None:
            try:
                if self.debug_panel.win.winfo_exists():
                    self.debug_panel.win.deiconify()
                    self.debug_panel.win.lift()
                    self.debug_panel.refresh()
                    return
            except tk.TclError:
                pass
        self.debug_panel = DebugPanel(
            self.root,
            self.engine,
            self.preview,
            clock=self.clock,
            is_real_db=self.is_real_db,
            on_refresh=lambda: self._refresh_from_engine(clear_bubble=False),
            on_trigger_climb=self.trigger_debug_climb,
            on_trigger_slip=self.trigger_debug_slip,
            on_trigger_slip_down=self.trigger_debug_slip_down,
            on_trigger_drop=self.trigger_debug_drop,
            on_toggle_floor=self.toggle_debug_floor,
            on_panel_close=self.reset_debug_floor,
        )

    def _dispatch(self, command: str, *, from_user: bool = False) -> None:
        cleaned = command.strip()
        if not cleaned or self._closed:
            return
        self.preview.clear_preview()
        self._hide_teach_box()

        try:
            reply = self.engine.handle(cleaned)
        except Exception:
            tb_text = traceback.format_exc()
            app_paths.safe_write_stderr(tb_text)
            try:
                _log_error_traceback(tb_text, self.error_log_path)
            except OSError:
                pass
            reply = Reply("(lỗi nội bộ, xem log)")

        if reply.exit:
            self.close()
            return

        buf = getattr(self, "_chat_history", None)
        if buf is not None:
            if not cleaned.startswith("/") or cleaned.startswith("/nhatky") or cleaned.startswith("/sai"):
                buf.add("Bạn", cleaned)
            if reply.text:
                buf.add(app_paths.APP_NAME, reply.text)
            self._refresh_history_view(force_bottom=from_user)

        new_state = self.engine.get_body_state(
            bubble_text=reply.text or None,
            bubble_kind=reply.kind,
            bubble_data=reply.data,
        )
        self.render(new_state)
        self._restore_entry_focus_if_open()

    def _on_send(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        text = self.entry.get()
        self.entry.delete(0, tk.END)
        self._sync_entry_placeholder()
        self._update_history_scrollbar()
        self._dispatch(text, from_user=True)

    def _on_teach_submit(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        content = self.teach_entry.get().strip()
        if not content:
            return
        mode = self._teach_mode
        word = self._teach_word
        if mode == "word" and word:
            self._dispatch(f"{word} là {content}")
        else:
            self._dispatch(f"/sai {content}")

    def _sync_facing_after_slip_recover(
        self,
        prev_mode: str,
        prev_reason: str,
        prev_from: str,
        prev_wall: str,
    ) -> None:
        if (
            prev_mode == "recover"
            and self.climb.state.mode == "idle"
            and prev_reason in ("slip", "blocked")
            and prev_from in ("climb_up", "climb_down")
        ):
            _, end_fac = climb_motion.compute_climb_pose(prev_from, prev_wall)
            self._facing = end_fac

    def _step_animation(self) -> None:
        self._anim_timer_id = None
        if self._closed:
            return
        now_mono = time.monotonic()
        dt_sec = min(2.0, max(0.0, now_mono - self._last_tick_mono))
        self._last_tick_mono = now_mono
        self._phase = (self._phase + 1) % 10000

        if (now_mono - self._last_floor_poll_mono) >= cfg.FLOOR_POLL_INTERVAL_SEC:
            self._last_floor_poll_mono = now_mono
            changed, prev_wa, new_wa = self.floor_tracker.observe(self._raw_work_area())
            if changed:
                self._apply_confirmed_floor(prev_wa, new_wa)

        if not self._hidden and self._drag_origin is None:
            menu_open = self._is_context_menu_open()
            if menu_open:
                self._is_moving = False
                self._tilt_offset = 0.0
            input_blocked = bool(self.input_win.winfo_ismapped()) or menu_open
            if self.preview.is_active:
                shown = self.preview.resolve(self._current_state)
                blink = (self._phase % cfg.BLINK_EVERY_TICKS) == 0
                is_active_override = (
                    self.climb.state.debug_forced
                    or self.climb.state.fall_reason in ("drop", "floor_drop")
                    or self.climb.state.mode == "glide"
                )
                if is_active_override and self.climb.state.mode != "idle":
                    wa = self._work_area()
                    if not (menu_open and self.climb.state.mode in ("climb_up", "climb_down")):
                        prev_m = self.climb.state.mode
                        prev_r = self.climb.state.fall_reason
                        prev_f = self.climb.state.slip_from_mode
                        prev_w = self.climb.state.wall_side
                        nx, ny = self.climb.step(
                            dt_sec,
                            pet_x=self._pet_x,
                            pet_y=self._pet_y,
                            canvas_size=self._canvas_size,
                            work_area=wa,
                            state=shown,
                            allow_climb=self._allow_window_climb,
                            playful_climb=self._playful_climb,
                            is_walking=False,
                            preview_active=True,
                            input_open=input_blocked,
                            hidden=self._hidden,
                            dragging=False,
                        )
                        self._sync_facing_after_slip_recover(prev_m, prev_r, prev_f, prev_w)
                        if (nx, ny) != (self._pet_x, self._pet_y):
                            self._pet_x, self._pet_y = nx, ny
                            self.root.geometry(f"+{nx}+{ny}")
                            self._reposition_popups()
                    self.painter.draw(
                        self.canvas,
                        shown,
                        phase=self._phase,
                        facing=self._facing,
                        blink=blink,
                        tilt_offset=0.0,
                        is_moving=False,
                        climb_mode=self.climb.state.mode,
                        wall_side=self.climb.state.wall_side,
                        climb_effect=self.climb.current_effect(),
                        climb_progress=self.climb.current_progress(),
                        fall_reason=self.climb.state.fall_reason,
                        slip_from_mode=self.climb.state.slip_from_mode,
                    )
                else:
                    if self.climb.state.mode != "idle":
                        self.climb.cancel_for_drag()
                    self.painter.draw(
                        self.canvas,
                        shown,
                        phase=self._phase,
                        facing=self._facing,
                        blink=blink,
                        tilt_offset=0.0,
                        is_moving=False,
                        climb_mode="idle",
                        wall_side=self.climb.state.wall_side,
                    )
                if self.debug_panel is not None and (self._phase % 5 == 0):
                    self.debug_panel.refresh()
            else:
                wa = self._work_area()
                if not (menu_open and self.climb.state.mode in ("climb_up", "climb_down")):
                    prev_m = self.climb.state.mode
                    prev_r = self.climb.state.fall_reason
                    prev_f = self.climb.state.slip_from_mode
                    prev_w = self.climb.state.wall_side
                    nx, ny = self.climb.step(
                        dt_sec,
                        pet_x=self._pet_x,
                        pet_y=self._pet_y,
                        canvas_size=self._canvas_size,
                        work_area=wa,
                        state=self._current_state,
                        allow_climb=self._allow_window_climb,
                        playful_climb=self._playful_climb,
                        is_walking=self._is_moving,
                        preview_active=self.preview.is_active,
                        input_open=input_blocked,
                        hidden=self._hidden,
                        dragging=(self._drag_origin is not None),
                    )
                    self._sync_facing_after_slip_recover(prev_m, prev_r, prev_f, prev_w)
                else:
                    nx, ny = self._pet_x, self._pet_y
                if self.climb.state.mode != "idle":
                    self._is_moving = False
                    self._tilt_offset = 0.0
                    if (nx, ny) != (self._pet_x, self._pet_y):
                        self._pet_x, self._pet_y = nx, ny
                        self.root.geometry(f"+{nx}+{ny}")
                        self._reposition_popups()
                elif menu_open or not getattr(self, "_walk_taskbar", True):
                    self._is_moving = False
                    self._tilt_offset = 0.0
                else:
                    self._walk_ticks_left -= 1
                    if self._walk_ticks_left <= 0:
                        if self._is_moving:
                            stride_phase = (self._phase // max(1, cfg.WALK_FRAMES_PER_PHASE)) % 4
                            if stride_phase in (1, 3):
                                self._is_moving = False
                                self._tilt_offset = 0.0
                                self._walk_ticks_left = self._rng.randint(
                                    cfg.WALK_PAUSE_MIN_TICKS,
                                    cfg.WALK_PAUSE_MAX_TICKS,
                                )
                            else:
                                # Wait for landing phase so paws return cleanly without jerking.
                                self._walk_ticks_left = 1
                        else:
                            # Only stroll when calm enough (not cowering or sleeping/tired)
                            if self._current_state.posture not in ("cower", "turned_away"):
                                self._is_moving = True
                                self._facing = self._rng.choice((-1, 1))
                                self._walk_ticks_left = self._rng.randint(
                                    cfg.WALK_MOVE_MIN_TICKS,
                                    cfg.WALK_MOVE_MAX_TICKS,
                                )
                            else:
                                self._walk_ticks_left = cfg.WALK_PAUSE_MAX_TICKS

                    if self._is_moving:
                        step = cfg.WALK_STEP_PX * self._facing
                        wx = self._pet_x + step
                        clamped_x, clamped_y = pet_canvas.clamp_position(
                            wx,
                            self._pet_y,
                            self._canvas_size,
                            self._canvas_size,
                            wa,
                        )
                        if clamped_x != wx:
                            self._facing *= -1
                        self._pet_x, self._pet_y = clamped_x, clamped_y
                        self._tilt_offset = 5.0 * self._facing
                        self.root.geometry(f"+{clamped_x}+{clamped_y}")

                shown = self.engine.get_body_state(
                    bubble_text=self._current_state.bubble_text,
                    bubble_kind=self._current_state.bubble_kind,
                    bubble_data=self._current_state.bubble_data,
                )
                self._current_state = shown
                blink = (self._phase % cfg.BLINK_EVERY_TICKS) == 0
                self.painter.draw(
                    self.canvas,
                    shown,
                    phase=self._phase,
                    facing=self._facing,
                    blink=blink,
                    tilt_offset=self._tilt_offset,
                    is_moving=self._is_moving,
                    climb_mode=self.climb.state.mode,
                    wall_side=self.climb.state.wall_side,
                    climb_effect=self.climb.current_effect(),
                    climb_progress=self.climb.current_progress(),
                    fall_reason=self.climb.state.fall_reason,
                    slip_from_mode=self.climb.state.slip_from_mode,
                )
                if self.debug_panel is not None and (self._phase % 5 == 0):
                    self.debug_panel.refresh()

        self._schedule_tick()

    def _reschedule_tick(self) -> None:
        if self._anim_timer_id is not None:
            try:
                self.root.after_cancel(self._anim_timer_id)
            except tk.TclError:
                pass
            self._anim_timer_id = None
        self._schedule_tick()

    def _schedule_tick(self) -> None:
        if self._closed:
            return
        shown = self.preview.resolve(self._current_state)
        delay = pet_canvas.select_frame_interval_ms(
            shown,
            self._is_moving,
            is_preview=self.preview.is_active,
            climb_mode=self.climb.state.mode,
        )
        self._anim_timer_id = self.root.after(delay, self._step_animation)

    def close(self) -> None:
        """Close windows and DB cleanly once."""
        if self._closed:
            return
        self._closed = True
        self._debug_floor_override = False
        self.climb.cancel_for_drag()
        if self._anim_timer_id is not None:
            try:
                self.root.after_cancel(self._anim_timer_id)
            except tk.TclError:
                pass
            self._anim_timer_id = None
        self._cancel_bubble_timer()
        self._cancel_input_focus_timer()
        self._cancel_hist_sb_timers()
        self._close_context_menu()
        if self.debug_panel is not None:
            self.debug_panel.close()
        if self.character_dialog is not None:
            self.character_dialog.close()
        sw = getattr(self, "settings_window", None)
        if sw is not None:
            sw.close()
        self.painter.cleanup()
        if self.on_close is not None:
            self.on_close()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        """Run Tkinter main event loop."""
        self.root.mainloop()
