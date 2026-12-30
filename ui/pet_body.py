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
from sensors import screen_workarea
from ui import bubble_view
from ui import character_painter as cp
from ui import climb_motion
from ui import pet_canvas, pet_geometry
from ui import ui_config as cfg
from ui.character_dialog import CharacterDialog
from ui.debug_panel import DebugPanel, DebugPreviewController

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
        self._drag_origin: tuple[int, int, int, int] | None = None
        self._drag_moved = False

        self.preview = DebugPreviewController()
        self.debug_panel: DebugPanel | None = None
        self.character_dialog: CharacterDialog | None = None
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
        self._canvas_size = pet_geometry.compute_canvas_size(cfg.PET_SCALE, self._dpi_scale)

        self.floor_tracker = climb_motion.FloorTracker(self._raw_work_area())
        work_area = self._work_area()
        wa_l, wa_t, wa_r, wa_b = work_area
        self._pet_x = wa_r - self._canvas_size - 48
        self._pet_y = wa_b - self._canvas_size - 24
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

        # Mini input Toplevel (-toolwindow, NO overrideredirect -> reliable focus + Vietnamese IME)
        self.input_win = tk.Toplevel(self.root)
        self.input_win.title(cfg.PET_WINDOW_TITLE)
        self.input_win.attributes("-topmost", True)
        try:
            self.input_win.attributes("-toolwindow", True)
        except tk.TclError:
            pass
        self.input_win.resizable(False, False)
        self.input_win.protocol("WM_DELETE_WINDOW", self._hide_input_popup)
        self.input_win.bind("<Escape>", lambda _e: self._hide_input_popup())

        self._teach_mode: str = "sai_wrong"
        self._teach_word: str | None = None

        self.teach_frame = tk.Frame(self.input_win)
        self.teach_label = tk.Label(self.teach_frame, text="Câu đúng:", font=("Segoe UI", 9))
        self.teach_label.pack(side=tk.LEFT, padx=(0, 4))
        self.teach_entry = tk.Entry(self.teach_frame, font=("Segoe UI", 9))
        self.teach_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.teach_entry.bind("<Return>", self._on_teach_submit)
        self.teach_entry.bind("<Escape>", lambda _e: self._cancel_teach_box())
        tk.Button(
            self.teach_frame,
            text="Lưu",
            width=5,
            command=self._on_teach_submit,
        ).pack(side=tk.LEFT, padx=(4, 0))
        tk.Button(
            self.teach_frame,
            text="Hủy",
            width=5,
            command=self._cancel_teach_box,
        ).pack(side=tk.LEFT, padx=(2, 0))

        self.input_row = tk.Frame(self.input_win)
        self.input_row.pack(fill=tk.X, padx=8, pady=8)
        self.entry = tk.Entry(self.input_row, font=("Segoe UI", 10))
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entry.bind("<Return>", self._on_send)
        tk.Button(self.input_row, text="Gửi", width=6, command=self._on_send).pack(
            side=tk.LEFT, padx=(4, 0)
        )
        tk.Button(
            self.input_row,
            text="Nhật ký",
            width=7,
            command=lambda: self._dispatch("/nhatky"),
        ).pack(side=tk.LEFT, padx=(4, 0))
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

        # Right-click context menu
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Nói chuyện", command=self._show_input_popup)
        self.menu.add_command(label="Nhật ký", command=lambda: self._dispatch("/nhatky"))
        self.menu.add_command(label="Nhân vật...", command=self._open_character_dialog)
        self.menu.add_command(
            label="Về Pebble mặc định",
            command=lambda: self.set_character(cfg.CHARACTER_DEFAULT_ID),
        )
        self._allow_climb_var = tk.BooleanVar(value=self._allow_window_climb)
        self.menu.add_checkbutton(
            label="Cho phép leo/treo cửa sổ",
            variable=self._allow_climb_var,
            command=self._on_toggle_window_climb,
        )
        self._playful_climb_var = tk.BooleanVar(value=self._playful_climb)
        self.menu.add_checkbutton(
            label="Cho phép té/nghịch khi leo",
            variable=self._playful_climb_var,
            command=self._on_toggle_playful_climb,
        )
        self._drop_fall_var = tk.BooleanVar(value=self._drop_fall)
        self.menu.add_checkbutton(
            label="Cho phép té khi thả",
            variable=self._drop_fall_var,
            command=self._on_toggle_drop_fall,
        )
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
        if kind == "chat_reply":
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
                        lambda: self._open_teach_box(f"{word} là:", mode="word", word=word)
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

    def _hide_teach_box(self) -> None:
        self._teach_mode = "sai_wrong"
        self._teach_word = None
        self.teach_entry.delete(0, tk.END)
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
        self.teach_label.configure(text=label_text)
        if not self.teach_frame.winfo_ismapped():
            self.teach_frame.pack(fill=tk.X, padx=8, pady=(8, 0), before=self.input_row)
        self.teach_entry.delete(0, tk.END)
        self._show_input_popup()
        self.teach_entry.focus_set()

    def _position_input_popup(self) -> None:
        self.input_win.update_idletasks()
        req_h = max(cfg.INPUT_POPUP_HEIGHT, self.input_win.winfo_reqheight())
        ix, iy = pet_canvas.compute_input_position(
            self._pet_x,
            self._pet_y,
            self._canvas_size,
            self._canvas_size,
            cfg.INPUT_POPUP_WIDTH,
            req_h,
            self._work_area(),
        )
        self.input_win.geometry(f"{cfg.INPUT_POPUP_WIDTH}x{req_h}+{ix}+{iy}")

    def _show_input_popup(self) -> None:
        if self._hidden or self._closed:
            return
        self._position_input_popup()
        self.input_win.deiconify()
        self.input_win.lift()
        try:
            if self.bubble_win.winfo_ismapped():
                self._reposition_popups()
        except Exception:
            pass
        self.input_win.focus_force()
        if self.teach_frame.winfo_ismapped():
            self.teach_entry.focus_set()
        else:
            self.entry.focus_set()

    def _hide_input_popup(self) -> None:
        self.input_win.withdraw()
        self._hide_teach_box()
        self._reposition_popups()

    def _toggle_input_popup(self) -> None:
        if self.input_win.winfo_ismapped():
            self._hide_input_popup()
        else:
            self._show_input_popup()

    def _on_left_press(self, event: tk.Event[tk.Misc]) -> None:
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

    def _on_right_click(self, event: tk.Event[tk.Misc]) -> None:
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def hide_pet(self) -> None:
        """Hide pet + bubble + input and show floating circular restore button."""
        if self._hidden or self._closed:
            return
        self._hidden = True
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

    def _on_toggle_window_climb(self) -> None:
        allowed = bool(self._allow_climb_var.get())
        self._allow_window_climb = allowed
        try:
            climb_motion.save_allow_window_climb(allowed, self._config_path)
        except Exception:
            pass
        if not allowed:
            self.climb.state.debug_forced = False
            self.climb.state.debug_slip_after_sec = 0.0
            if self.preview.is_active and self.climb.state.mode != "idle":
                self.climb.cancel_for_drag()
            elif self.climb.state.mode in ("climb_up", "climb_down"):
                self.climb.start_fall(reason="blocked")
            elif self.climb.state.mode in ("land", "recover"):
                self.climb.cancel_for_drag()

    def _on_toggle_playful_climb(self) -> None:
        playful = bool(self._playful_climb_var.get())
        self._playful_climb = playful
        try:
            climb_motion.save_playful_climb(playful, self._config_path)
        except Exception:
            pass
        if not playful and self.climb.state.mode in ("land", "recover"):
            self.climb.cancel_for_drag()

    def _on_toggle_drop_fall(self) -> None:
        enabled = bool(self._drop_fall_var.get())
        self._drop_fall = enabled
        try:
            climb_motion.save_drop_fall(enabled, self._config_path)
        except Exception:
            pass
        if not enabled and self.climb.state.fall_reason == "drop" and self.climb.state.mode != "idle":
            self.climb.state.debug_forced = False
            if self.climb.state.mode == "fall":
                self.climb.start_gentle_glide(self._pet_x, self._pet_y, self._canvas_size, self._work_area())
            else:
                self.climb.cancel_for_drag()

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

    def _dispatch(self, command: str) -> None:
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

        new_state = self.engine.get_body_state(
            bubble_text=reply.text or None,
            bubble_kind=reply.kind,
            bubble_data=reply.data,
        )
        self.render(new_state)

    def _on_send(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        text = self.entry.get()
        self.entry.delete(0, tk.END)
        self._dispatch(text)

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
                        input_open=bool(self.input_win.winfo_ismapped()),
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
                    input_open=bool(self.input_win.winfo_ismapped()),
                    hidden=self._hidden,
                    dragging=(self._drag_origin is not None),
                )
                self._sync_facing_after_slip_recover(prev_m, prev_r, prev_f, prev_w)
                if self.climb.state.mode != "idle":
                    self._is_moving = False
                    self._tilt_offset = 0.0
                    if (nx, ny) != (self._pet_x, self._pet_y):
                        self._pet_x, self._pet_y = nx, ny
                        self.root.geometry(f"+{nx}+{ny}")
                        self._reposition_popups()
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
        if self.debug_panel is not None:
            self.debug_panel.close()
        if self.character_dialog is not None:
            self.character_dialog.close()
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
