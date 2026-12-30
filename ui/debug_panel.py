"""Debug panel and RAM-only expression preview controller (only when debug=True, no SQL)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from core.body_state import BodyState
from core.clock import AdjustableClock
from core.engine import Engine
from mind import expressions
from ui import ui_config as cfg


def build_preview_body_state(primary: str, tags: tuple[str, ...] = ()) -> BodyState:
    """Build a pure RAM-only BodyState preset without touching DB or diary."""
    expr = expressions.get_expression(primary, tags)
    return BodyState.from_expression_dict(expr, bubble_text=None)


class DebugPreviewController:
    """Manages transient RAM-only expression preview without any DB writes."""

    def __init__(self) -> None:
        self._preview_state: BodyState | None = None

    @property
    def is_active(self) -> bool:
        return self._preview_state is not None

    @property
    def preview_state(self) -> BodyState | None:
        return self._preview_state

    def set_preview(self, primary: str, tags: tuple[str, ...] = ()) -> BodyState:
        """Activate a RAM-only preset state."""
        self._preview_state = build_preview_body_state(primary, tags)
        return self._preview_state

    def clear_preview(self) -> None:
        """Exit preview mode back to live engine state."""
        self._preview_state = None

    def resolve(self, real_state: BodyState) -> BodyState:
        """Return preview state if active, otherwise the real engine BodyState."""
        return self._preview_state if self._preview_state is not None else real_state


class DebugPanel:
    """Separate debug Toplevel window opened ONLY when engine.debug is True."""

    def __init__(
        self,
        parent: tk.Misc,
        engine: Engine,
        preview: DebugPreviewController,
        *,
        clock: AdjustableClock | None = None,
        is_real_db: bool = True,
        on_refresh: Callable[[], None] | None = None,
        on_trigger_climb: Callable[[], str | None] | None = None,
        on_trigger_slip: Callable[[], str | None] | None = None,
        on_trigger_slip_down: Callable[[], str | None] | None = None,
        on_trigger_drop: Callable[[], str | None] | None = None,
        on_toggle_floor: Callable[[], str] | None = None,
        on_panel_close: Callable[[], None] | None = None,
    ) -> None:
        if not engine.debug:
            raise RuntimeError("DebugPanel cannot open when debug=False")

        self.engine = engine
        self.preview = preview
        self.clock = clock
        self.is_real_db = bool(is_real_db)
        self.on_refresh = on_refresh
        self.on_trigger_climb = on_trigger_climb
        self.on_trigger_slip = on_trigger_slip
        self.on_trigger_slip_down = on_trigger_slip_down
        self.on_trigger_drop = on_trigger_drop
        self.on_toggle_floor = on_toggle_floor
        self.on_panel_close = on_panel_close
        self._closed = False

        self.win = tk.Toplevel(parent)
        self.win.title("Pebble Debug")
        self.win.geometry("460x470")
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        self.preview_banner = tk.Label(
            self.win,
            text="",
            fg="#b22222",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        self.preview_banner.pack(fill=tk.X, padx=10, pady=(8, 2))

        self.status_text = tk.Text(
            self.win,
            height=9,
            wrap=tk.WORD,
            font=("Consolas", 9),
            state=tk.DISABLED,
        )
        self.status_text.pack(fill=tk.X, padx=10, pady=(2, 8))

        # Section 1: Time warp (blocked on real mind.db)
        warp_frame = tk.LabelFrame(self.win, text="Tua thời gian (AdjustableClock)")
        warp_frame.pack(fill=tk.X, padx=10, pady=4)
        warp_allowed = (not self.is_real_db) and (self.clock is not None and self.clock.allow_warp)
        btn_state = tk.NORMAL if warp_allowed else tk.DISABLED

        row_w = tk.Frame(warp_frame)
        row_w.pack(fill=tk.X, padx=6, pady=4)
        tk.Button(
            row_w,
            text="+10 phút",
            state=btn_state,
            command=lambda: self._warp(cfg.DEBUG_TIME_STEP_SHORT_SEC),
        ).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(
            row_w,
            text="+6 giờ",
            state=btn_state,
            command=lambda: self._warp(cfg.DEBUG_TIME_STEP_MEDIUM_SEC),
        ).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(
            row_w,
            text="+1 ngày",
            state=btn_state,
            command=lambda: self._warp(cfg.DEBUG_TIME_STEP_LONG_SEC),
        ).pack(side=tk.LEFT)

        note = (
            "Sẵn sàng tua (DB tạm/bản sao)"
            if warp_allowed
            else "Đã khóa tua thời gian trên storage/mind.db thật (dùng --db <file tạm> để thử)"
        )
        tk.Label(warp_frame, text=note, anchor="w", font=("Segoe UI", 8)).pack(
            fill=tk.X, padx=6, pady=(0, 4)
        )

        # Section 2: RAM-only expression preset viewer
        preset_frame = tk.LabelFrame(self.win, text="Đặt trạng thái mẫu (chỉ đổi RAM)")
        preset_frame.pack(fill=tk.X, padx=10, pady=4)

        primaries = list(expressions.EMOTION_EXPRESSIONS.keys())
        for r_idx in range(0, len(primaries), 3):
            row_p = tk.Frame(preset_frame)
            row_p.pack(fill=tk.X, padx=6, pady=2)
            for name in primaries[r_idx : r_idx + 3]:
                tk.Button(
                    row_p,
                    text=name,
                    width=13,
                    command=lambda n=name: self._set_preset(n),
                ).pack(side=tk.LEFT, padx=2)

        row_p_ctrl = tk.Frame(preset_frame)
        row_p_ctrl.pack(fill=tk.X, padx=6, pady=(4, 6))
        tk.Button(
            row_p_ctrl,
            text="binh_thuong + [met]",
            command=lambda: self._set_preset("binh_thuong", ("met",)),
        ).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(
            row_p_ctrl,
            text="Về trạng thái thật",
            command=self._clear_preset,
        ).pack(side=tk.LEFT)

        # Section 3: Motion tests & reset formed personality (2 clean rows, never clipped)
        motion_frame = tk.Frame(self.win)
        motion_frame.pack(fill=tk.X, padx=10, pady=(6, 2))
        if self.on_trigger_climb is not None:
            tk.Button(
                motion_frame,
                text="Thử leo tường",
                command=self._on_click_climb,
            ).pack(side=tk.LEFT, padx=(0, 6))
        if self.on_trigger_slip is not None:
            tk.Button(
                motion_frame,
                text="Thử té",
                command=self._on_click_slip,
            ).pack(side=tk.LEFT, padx=(0, 6))
        if self.on_trigger_slip_down is not None:
            tk.Button(
                motion_frame,
                text="Thử té khi xuống",
                command=self._on_click_slip_down,
            ).pack(side=tk.LEFT, padx=(0, 6))
        if self.on_trigger_drop is not None:
            tk.Button(
                motion_frame,
                text="Thử thả rơi",
                command=self._on_click_drop,
            ).pack(side=tk.LEFT)

        reset_frame = tk.Frame(self.win)
        reset_frame.pack(fill=tk.X, padx=10, pady=(2, 4))
        tk.Button(
            reset_frame,
            text="Đặt lại tính cách (/tinhcach reset)",
            command=self._reset_personality,
        ).pack(side=tk.LEFT, padx=(0, 6))
        if self.on_toggle_floor is not None:
            tk.Button(
                reset_frame,
                text="Sàn: Taskbar ↔ Mép dưới",
                command=self._on_click_toggle_floor,
            ).pack(side=tk.LEFT)

        self.action_msg_label = tk.Label(
            self.win,
            text="",
            fg="#b22222",
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.action_msg_label.pack(fill=tk.X, padx=10, pady=(0, 6))

        self.refresh()
        self.win.update_idletasks()
        req_w = max(480, self.win.winfo_reqwidth() + 20)
        max_h = max(520, self.win.winfo_screenheight() - 80)
        req_h = min(max(520, self.win.winfo_reqheight() + 20), max_h)
        self.win.minsize(480, min(req_h, 520))
        self.win.geometry(f"{req_w}x{req_h}")
        self.win.resizable(True, True)

    def _warp(self, seconds: float) -> None:
        if self.is_real_db or self.clock is None:
            return
        if self.clock.advance(seconds):
            self.refresh()
            if self.on_refresh is not None:
                self.on_refresh()

    def _on_click_climb(self) -> None:
        if self.on_trigger_climb is None:
            return
        msg = self.on_trigger_climb()
        self.action_msg_label.configure(text=msg or "")

    def _on_click_slip(self) -> None:
        if self.on_trigger_slip is None:
            return
        msg = self.on_trigger_slip()
        self.action_msg_label.configure(text=msg or "")

    def _on_click_slip_down(self) -> None:
        if self.on_trigger_slip_down is None:
            return
        msg = self.on_trigger_slip_down()
        self.action_msg_label.configure(text=msg or "")

    def _on_click_drop(self) -> None:
        if self.on_trigger_drop is None:
            return
        msg = self.on_trigger_drop()
        self.action_msg_label.configure(text=msg or "")

    def _on_click_toggle_floor(self) -> None:
        if self.on_toggle_floor is None:
            return
        msg = self.on_toggle_floor()
        self.action_msg_label.configure(text=msg or "")

    def _set_preset(self, primary: str, tags: tuple[str, ...] = ()) -> None:
        self.action_msg_label.configure(text="")
        self.preview.set_preview(primary, tags)
        self.refresh()
        if self.on_refresh is not None:
            self.on_refresh()

    def _clear_preset(self) -> None:
        self.action_msg_label.configure(text="")
        self.preview.clear_preview()
        self.refresh()
        if self.on_refresh is not None:
            self.on_refresh()

    def _reset_personality(self) -> None:
        self.engine.handle("/tinhcach reset")
        self.refresh()
        if self.on_refresh is not None:
            self.on_refresh()

    def refresh(self) -> None:
        if self._closed:
            return
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return

        if self.preview.is_active:
            p = self.preview.preview_state
            assert p is not None
            self.preview_banner.configure(
                text=f"[XEM THỬ - chỉ trong RAM] primary={p.primary}, tags={list(p.tags)}"
            )
            shown_state = p
        else:
            self.preview_banner.configure(text="")
            shown_state = self.engine.get_body_state()

        status_line = self.engine.format_debug_status()
        text_body = (
            f"{status_line}\n\n"
            f"BodyState:\n"
            f"  expression={shown_state.expression} | eyes={shown_state.eyes} | "
            f"mouth={shown_state.mouth}\n"
            f"  posture={shown_state.posture} | brow={shown_state.brow} | aura={shown_state.aura}"
        )
        self.status_text.configure(state=tk.NORMAL)
        self.status_text.delete("1.0", tk.END)
        self.status_text.insert("1.0", text_body)
        self.status_text.configure(state=tk.DISABLED)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.on_panel_close is not None:
            try:
                self.on_panel_close()
            except Exception:
                pass
        try:
            if self.win.winfo_exists():
                self.win.destroy()
        except tk.TclError:
            pass
