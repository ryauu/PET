"""Stone-themed borderless Settings window (stdlib Tkinter only, no Pillow runtime, no SQL)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass

from ui import skin as skin_mod
from ui import ui_config as cfg


@dataclass(frozen=True)
class SettingSpec:
    """One toggle row inside the Settings window (user-facing Vietnamese copy only)."""

    key: str
    group: str
    label: str
    description: str = ""
    badge: str = ""
    requires_key: str = ""
    locked_note: str = ""
    apply_on_restart: bool = False
    default: bool = True


@dataclass(frozen=True)
class UpcomingFeatureSpec:
    """Read-only upcoming feature preview item (no toggle, no dates, no slice codes)."""

    label: str
    description: str = ""


UPCOMING_GROUP_TITLE = "SẮP CÓ"
PET_SIZE_OPTIONS: tuple[tuple[str, str], ...] = tuple(
    (k, cfg.PET_SIZE_LABELS[k]) for k in cfg.PET_SIZE_ORDER
)
UPCOMING_FEATURES: tuple[UpcomingFeatureSpec, ...] = (
    UpcomingFeatureSpec(
        label="Nhắc việc",
        description="Nhắc hạn bài tập.",
    ),
    UpcomingFeatureSpec(
        label="Mở ứng dụng",
        description="Mở nhanh phần mềm hoặc game bằng câu gõ.",
    ),
    UpcomingFeatureSpec(
        label="Thẻ ghi nhớ",
        description="Tạo và ôn nhanh các khái niệm cần nhớ.",
    ),
    UpcomingFeatureSpec(
        label="Cho ăn tài liệu",
        description="Tìm và trích dẫn đoạn gốc từ tài liệu của bạn.",
    ),
)

SETTINGS_GROUPS: tuple[str, ...] = (
    "DI CHUYỂN & HÀNH VI",
    "GIAO DIỆN",
    "HỆ THỐNG",
    UPCOMING_GROUP_TITLE,
)

SETTINGS_REGISTRY: tuple[SettingSpec, ...] = (
    SettingSpec(
        key="walk_taskbar",
        group="DI CHUYỂN & HÀNH VI",
        label="Đi dạo trên thanh taskbar",
        badge="Mới",
    ),
    SettingSpec(
        key="allow_window_climb",
        group="DI CHUYỂN & HÀNH VI",
        label="Leo cạnh màn hình",
    ),
    SettingSpec(
        key="playful_climb",
        group="DI CHUYỂN & HÀNH VI",
        label="Nghịch và té khi leo",
        description="Trượt ngã vui khi đang leo.",
        requires_key="allow_window_climb",
        locked_note="Cần bật Leo cạnh màn hình.",
    ),
    SettingSpec(
        key="drop_fall",
        group="DI CHUYỂN & HÀNH VI",
        label="Té khi bị thả",
    ),
    SettingSpec(
        key="frame_theme",
        group="GIAO DIỆN",
        label="Nền đá đêm",
        default=False,
    ),
    SettingSpec(
        key="input_borderless",
        group="GIAO DIỆN",
        label="Ô chat không viền",
        description="Tắt nếu lỗi bộ gõ (mở lại app).",
        apply_on_restart=True,
    ),
    SettingSpec(
        key="autostart_windows",
        group="HỆ THỐNG",
        label="Khởi động cùng Windows",
        description="Tự mở Pebble khi đăng nhập máy.",
        default=False,
    ),
)


class SettingsWindow:
    """Single-instance themed Settings popup matching the stone chat frame."""

    def __init__(
        self,
        master: tk.Tk | tk.Toplevel,
        *,
        skin: skin_mod.PngWallSkin,
        dpi_scale: float = 1.0,
        borderless: bool = True,
        work_area: tuple[int, int, int, int] = (0, 0, 1366, 728),
        initial_values: dict[str, bool] | None = None,
        on_toggle: Callable[[str, bool], None] | None = None,
        on_close: Callable[[], None] | None = None,
        anchor_rect: tuple[int, int, int, int] | None = None,
        disabled_keys: set[str] | frozenset[str] | None = None,
        disabled_notes: dict[str, str] | None = None,
        row_notes: dict[str, str] | None = None,
        pet_size: str = cfg.PET_SIZE_DEFAULT,
        on_pet_size_change: Callable[[str], None] | None = None,
    ) -> None:
        self.master = master
        self.skin = skin
        self._dpi_scale = max(0.75, float(dpi_scale))
        self._borderless = bool(borderless)
        self._work_area = work_area
        self._values: dict[str, bool] = {
            spec.key: bool((initial_values or {}).get(spec.key, spec.default))
            for spec in SETTINGS_REGISTRY
        }
        self._disabled_keys: frozenset[str] = frozenset(disabled_keys or ())
        self._disabled_notes: dict[str, str] = dict(disabled_notes or {})
        self._row_notes: dict[str, str] = dict(row_notes or {})
        self._pet_size: str = (
            pet_size if pet_size in cfg.PET_SIZE_SCALES else cfg.PET_SIZE_DEFAULT
        )
        self._on_pet_size_change = on_pet_size_change
        self._on_toggle = on_toggle
        self._on_close = on_close
        self._closed = False

        self._hovered_key: str | None = None
        self._hovered_pet_size: str | None = None
        self._close_hovered = False
        self._drag_origin: tuple[int, int, int, int] | None = None

        self._row_rects: dict[str, tuple[int, int, int, int]] = {}
        self._pet_size_rects: dict[str, tuple[int, int, int, int]] = {}
        self._content_h = 0
        self._viewport_h = 1
        self._viewport_w = 1
        self._list_x = 0
        self._list_y = 0
        self._header_h = 0
        self._footer_h = 0
        self._insets = skin_mod.SkinInsets(0, 0, 0, 0)
        self.win_w = 374
        self.win_h = 420
        self._eff_scale = 1.0

        # Slim Canvas scrollbar state (identical behavior across light & night)
        self.scrollbar_visible = False
        self._sb_expanded = False
        self._sb_dragging = False
        self._sb_drag_offset_y = 0.0
        self._sb_zone_rect: tuple[int, int, int, int] | None = None
        self._sb_track_rect: tuple[int, int, int, int] | None = None
        self._sb_thumb_rect: tuple[int, int, int, int] | None = None
        self._sb_up_rect: tuple[int, int, int, int] | None = None
        self._sb_down_rect: tuple[int, int, int, int] | None = None
        self._sb_arrow_hold: int | None = None
        self._sb_arrow_timer_id: str | None = None
        self._sb_leave_timer_id: str | None = None

        # Photo refs kept alive for Tkinter
        self._bg_photo: tk.PhotoImage | None = None
        self._list_bg_photo: tk.PhotoImage | None = None
        self._close_normal_photo: tk.PhotoImage | None = None
        self._close_hover_photo: tk.PhotoImage | None = None
        self._close_rect: tuple[int, int, int, int] = (0, 0, 0, 0)

        self.win = tk.Toplevel(master)
        self.win.title(cfg.SETTINGS_WINDOW_TITLE)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        if self._borderless:
            self.win.overrideredirect(True)
            self.win.wm_attributes("-topmost", True)
            self.win.configure(bg=cfg.TRANSPARENT_KEY)
            try:
                self.win.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
            except tk.TclError:
                pass
        else:
            try:
                self.win.wm_attributes("-toolwindow", True)
            except tk.TclError:
                pass
            self.win.wm_attributes("-topmost", True)
            self.win.configure(bg=self.skin.palette.inner_bg)

        self.bg_canvas = tk.Canvas(
            self.win,
            highlightthickness=0,
            bd=0,
            bg=(cfg.TRANSPARENT_KEY if self._borderless else self.skin.palette.inner_bg),
        )
        self.bg_canvas.place(x=0, y=0)

        self.list_canvas = tk.Canvas(
            self.win,
            highlightthickness=0,
            bd=0,
            bg=self.skin.palette.inner_bg,
            yscrollincrement=12,
        )
        self._list_bg_item: int | None = None

        # Bindings
        self.win.bind("<Escape>", lambda _e: self.close())
        self.win.bind("<Prior>", lambda _e: self._on_page_key(-1))
        self.win.bind("<Next>", lambda _e: self._on_page_key(1))
        self.list_canvas.bind("<Motion>", self._on_list_motion)
        self.list_canvas.bind("<Leave>", self._on_list_leave)
        self.list_canvas.bind("<Button-1>", self._on_list_click)
        self.list_canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.bg_canvas.bind("<Motion>", self._on_bg_motion)
        self.bg_canvas.bind("<Leave>", self._on_bg_leave)
        self.bg_canvas.bind("<Button-1>", self._on_bg_press)
        self.bg_canvas.bind("<B1-Motion>", self._on_bg_drag)
        self.bg_canvas.bind("<ButtonRelease-1>", self._on_bg_release)

        self._rebuild_layout(reset_scroll=True)
        self._place_initial(anchor_rect)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def bring_to_front(self) -> None:
        if self._closed:
            return
        try:
            self.win.deiconify()
            self.win.lift()
            self.win.focus_set()
        except tk.TclError:
            pass

    def set_value(self, key: str, value: bool) -> None:
        if key in self._values:
            self._values[key] = bool(value)
            if not self._closed:
                self._render_rows()

    def set_row_note(self, key: str, note: str | None) -> None:
        """Set or clear a dynamic subtitle note for an unlocked setting row."""
        cleaned = str(note or "").strip()
        if cleaned:
            self._row_notes[key] = cleaned
        else:
            self._row_notes.pop(key, None)
        if not self._closed:
            self._render_rows()

    def set_pet_size(self, size_key: str) -> None:
        """Update active pet size highlight without firing change callback."""
        if size_key in cfg.PET_SIZE_SCALES and size_key != self._pet_size:
            self._pet_size = size_key
            if not self._closed:
                self._render_rows()

    def trigger_pet_size_choice(self, size_key: str) -> bool:
        """Pick a pet size preset; returns True if value changed."""
        if self._closed or size_key not in cfg.PET_SIZE_SCALES:
            return False
        if size_key == self._pet_size:
            return False
        self._pet_size = size_key
        if self._on_pet_size_change is not None:
            self._on_pet_size_change(size_key)
        if not self._closed:
            self._render_rows()
        return True

    def is_row_locked(self, key: str) -> bool:
        if key in self._disabled_keys:
            return True
        for spec in SETTINGS_REGISTRY:
            if spec.key == key:
                return bool(spec.requires_key) and not bool(self._values.get(spec.requires_key, True))
        return False

    def set_hovered_row(self, key: str | None) -> None:
        if key is not None and self.is_row_locked(key):
            key = None
        if key != self._hovered_key:
            self._hovered_key = key
            if not self._closed:
                self._render_rows()

    def apply_theme(self, theme_name: str) -> None:
        if self._closed:
            return
        self.skin.set_theme(theme_name)
        self._rebuild_layout(reset_scroll=False)

    def update_work_area(self, work_area: tuple[int, int, int, int]) -> None:
        if self._closed:
            return
        self._work_area = work_area
        self._rebuild_layout(reset_scroll=False)

    def trigger_row_click(self, key: str) -> bool:
        """Toggle a setting row by key unless it is locked; returns True if value changed."""
        if self._closed or self.is_row_locked(key):
            return False
        if key not in self._values:
            return False
        new_val = not bool(self._values[key])
        self._values[key] = new_val
        if self._on_toggle is not None:
            self._on_toggle(key, new_val)
        if not self._closed:
            self._render_rows()
        return True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._cancel_sb_timers()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self._on_close is not None:
            self._on_close()

    # ------------------------------------------------------------------
    # Layout & rendering
    # ------------------------------------------------------------------
    def _max_window_height(self) -> int:
        _wx0, wy0, _wx1, wy1 = self._work_area
        wa_h = max(120, int(wy1 - wy0))
        return max(120, wa_h - 2 * cfg.WORK_AREA_MARGIN)

    def _place_initial(self, anchor_rect: tuple[int, int, int, int] | None) -> None:
        wx0, wy0, wx1, wy1 = self._work_area
        if anchor_rect is not None:
            ax, ay, aw, ah = anchor_rect
            cx = ax + aw // 2 - self.win_w // 2
            cy = ay + ah // 2 - self.win_h // 2
        else:
            cx = (wx0 + wx1 - self.win_w) // 2
            cy = (wy0 + wy1 - self.win_h) // 2
        x = max(wx0 + cfg.WORK_AREA_MARGIN, min(cx, wx1 - self.win_w - cfg.WORK_AREA_MARGIN))
        y = max(wy0 + cfg.WORK_AREA_MARGIN, min(cy, wy1 - self.win_h - cfg.WORK_AREA_MARGIN))
        self.win.geometry(f"{self.win_w}x{self.win_h}+{x}+{y}")

    def _rebuild_layout(self, *, reset_scroll: bool) -> None:
        max_h = self._max_window_height()
        if self._borderless:
            info = self.skin.load_settings_frame(
                self._dpi_scale,
                max_height=max_h,
                master=self.win,
            )
            self._bg_photo = info["photo"]  # type: ignore[assignment]
            self.win_w = int(info["win_w"])
            self.win_h = int(info["win_h"])
            self._insets = info["insets"]  # type: ignore[assignment]
            self._eff_scale = float(info["eff_scale"])
        else:
            bucket_pct, eff = skin_mod.select_dpi_bucket(self._dpi_scale)
            self._bg_photo = None
            self._eff_scale = eff
            self._insets = skin_mod.SkinInsets(8, 8, 8, 8)
            self.win_w = round(334 * eff)
            self.win_h = min(max_h, round(380 * eff))
            _ = bucket_pct

        s = self._eff_scale
        pal = self.skin.palette
        bg_outer = cfg.TRANSPARENT_KEY if self._borderless else pal.inner_bg
        self.win.configure(bg=bg_outer)
        self.bg_canvas.configure(width=self.win_w, height=self.win_h, bg=bg_outer)
        self.bg_canvas.delete("all")

        if self._borderless and self._bg_photo is not None:
            self.bg_canvas.create_image(0, 0, anchor="nw", image=self._bg_photo, tags=("settings_bg",))
        else:
            self.bg_canvas.create_rectangle(
                0,
                0,
                self.win_w,
                self.win_h,
                fill=pal.inner_bg,
                outline=pal.entry_border,
                width=max(1, round(2 * s)),
                tags=("settings_bg",),
            )

        pad_x = round(12 * s)
        sb_zone_w = max(8, round(cfg.SCROLLBAR_ZONE_WIDTH_PX * s))
        self._header_h = round(38 * s)
        self._footer_h = round(22 * s)
        inner_x0 = self._insets.left
        inner_y0 = self._insets.top
        inner_w = max(1, self.win_w - self._insets.left - self._insets.right)
        inner_h = max(1, self.win_h - self._insets.top - self._insets.bottom)

        # Header title + close button + divider
        title_px = max(12, round(15 * s))
        self.bg_canvas.create_text(
            inner_x0 + pad_x,
            inner_y0 + round(10 * s),
            anchor="nw",
            text=cfg.SETTINGS_WINDOW_TITLE,
            fill=pal.label_fg,
            font=(cfg.BUBBLE_FONT_FAMILY, -title_px, "bold"),
            tags=("settings_hdr",),
        )

        self._close_normal_photo, self._close_hover_photo = self.skin.load_button_pair(
            "close",
            self._eff_scale,
            master=self.win,
        )
        if self._close_normal_photo is not None:
            cw = int(self._close_normal_photo.width())
            ch = int(self._close_normal_photo.height())
            cx = self.win_w - self._insets.right - round(8 * s) - cw
            cy = inner_y0 + round(8 * s)
            self._close_rect = (cx, cy, cx + cw, cy + ch)
            shadow_h = round(cfg.INPUT_BUTTON_SHADOW_BASE_PX * s)
            self.bg_canvas.create_image(
                cx,
                cy,
                anchor="nw",
                image=(self._close_hover_photo if self._close_hovered else self._close_normal_photo),
                tags=("settings_close", "settings_close_img"),
            )
            self.bg_canvas.create_text(
                cx + cw / 2.0,
                cy + (ch - shadow_h) / 2.0 - 0.5,
                text="×",
                fill=pal.btn_fg,
                font=(cfg.BUBBLE_FONT_FAMILY, -max(11, round(13 * s)), "bold"),
                tags=("settings_close",),
            )
        else:
            cw = ch = round(22 * s)
            cx = self.win_w - self._insets.right - round(8 * s) - cw
            cy = inner_y0 + round(8 * s)
            self._close_rect = (cx, cy, cx + cw, cy + ch)
            self.bg_canvas.create_rectangle(
                cx,
                cy,
                cx + cw,
                cy + ch,
                fill=(pal.close_hover_bg if self._close_hovered else pal.close_bg),
                outline=pal.btn_border,
                width=1,
                tags=("settings_close",),
            )
            self.bg_canvas.create_text(
                cx + cw / 2.0,
                cy + ch / 2.0 - 0.5,
                text="×",
                fill=pal.btn_fg,
                font=(cfg.BUBBLE_FONT_FAMILY, -max(11, round(13 * s)), "bold"),
                tags=("settings_close",),
            )

        div_y = inner_y0 + self._header_h - round(4 * s)
        self.bg_canvas.create_line(
            inner_x0 + pad_x,
            div_y,
            self.win_w - self._insets.right - pad_x,
            div_y,
            fill=skin_mod._blend_hex_color(pal.inner_bg, pal.entry_border, 0.45),
            width=1,
        )

        # Footer hint (high contrast on both themes)
        hint_px = max(9, round(10 * s))
        self.bg_canvas.create_text(
            inner_x0 + pad_x,
            self.win_h - self._insets.bottom - round(16 * s),
            anchor="nw",
            text="Thay đổi lưu ngay  •  Esc hoặc × để đóng",
            fill=pal.footer_fg,
            font=(cfg.BUBBLE_FONT_FAMILY, -hint_px),
        )

        # Viewport for scrollable list
        self._list_x = inner_x0 + round(6 * s)
        self._list_y = inner_y0 + self._header_h
        self._viewport_w = max(80, inner_w - round(12 * s) - sb_zone_w)
        self._viewport_h = max(48, inner_h - self._header_h - self._footer_h)
        self.list_canvas.configure(
            width=self._viewport_w,
            height=self._viewport_h,
            bg=pal.inner_bg,
        )
        self.list_canvas.place(x=self._list_x, y=self._list_y)

        # Scrollbar zone directly on bg_canvas beside list_canvas
        zx0 = self._list_x + self._viewport_w + round(2 * s)
        zx1 = self.win_w - self._insets.right - round(2 * s)
        self._sb_zone_rect = (zx0, self._list_y, max(zx0 + sb_zone_w, zx1), self._list_y + self._viewport_h)

        # Crop seamless stone background for list_canvas
        if self._borderless and self._bg_photo is not None:
            self._list_bg_photo = skin_mod.extract_wall_subphoto(
                self._bg_photo,
                self._list_x,
                self._list_y,
                self._viewport_w,
                self._viewport_h,
                master=self.win,
            )
        else:
            self._list_bg_photo = None

        self.win.geometry(f"{self.win_w}x{self.win_h}")
        if reset_scroll:
            self.list_canvas.yview_moveto(0.0)
        self._render_rows()

    def _render_rows(self) -> None:
        if self._closed:
            return
        s = self._eff_scale
        pal = self.skin.palette
        is_night = self.skin.theme_name == "night"
        cv = self.list_canvas
        cv.delete("all")
        self._row_rects.clear()
        self._pet_size_rects.clear()

        if self._list_bg_photo is not None:
            self._list_bg_item = cv.create_image(
                0,
                round(cv.canvasy(0)),
                anchor="nw",
                image=self._list_bg_photo,
                tags=("settings_list_bg",),
            )
        else:
            self._list_bg_item = None

        pad_x = round(8 * s)
        x0 = pad_x
        x1 = self._viewport_w - pad_x
        y = round(2 * s)

        sec_px = max(9, round(10 * s))
        row_px = max(10, round(12 * s))
        sub_px = max(9, round(10 * s))
        badge_px = max(8, round(9 * s))
        sw_w = round(cfg.SETTINGS_SWITCH_WIDTH_PX * s)
        sw_h = round(cfg.SETTINGS_SWITCH_HEIGHT_PX * s)

        hover_bg = skin_mod._blend_hex_color(pal.inner_bg, pal.entry_bg, 0.65 if is_night else 0.58)
        hover_border = skin_mod._blend_hex_color(pal.inner_bg, pal.entry_border, 0.58)
        divider_col = skin_mod._blend_hex_color(pal.inner_bg, pal.entry_border, 0.20 if is_night else 0.24)

        for gi, group_name in enumerate(SETTINGS_GROUPS):
            if group_name == UPCOMING_GROUP_TITLE:
                if gi > 0:
                    y += round(8 * s)
                cv.create_text(
                    x0 + round(2 * s),
                    y,
                    anchor="nw",
                    text=UPCOMING_GROUP_TITLE,
                    fill=pal.section_fg,
                    font=(cfg.BUBBLE_FONT_FAMILY, -sec_px, "bold"),
                    tags=("settings_group",),
                )
                y += round(17 * s)
                text_max_w = max(80, (x1 - x0) - round(16 * s))
                item_fg = skin_mod._blend_hex_color(pal.text_fg, pal.subtext_fg, 0.45)
                for ri, item in enumerate(UPCOMING_FEATURES):
                    if ri > 0:
                        cv.create_line(
                            x0 + round(2 * s),
                            y - round(2 * s),
                            x1 - round(2 * s),
                            y - round(2 * s),
                            fill=divider_col,
                            width=1,
                        )
                    cv.create_text(
                        x0 + round(4 * s),
                        y + round(5 * s),
                        anchor="nw",
                        text="•",
                        fill=pal.subtext_fg,
                        font=(cfg.BUBBLE_FONT_FAMILY, -row_px, "bold"),
                        tags=("settings_upcoming",),
                    )
                    lbl_id = cv.create_text(
                        x0 + round(14 * s),
                        y + round(5 * s),
                        anchor="nw",
                        text=item.label,
                        fill=item_fg,
                        font=(cfg.BUBBLE_FONT_FAMILY, -row_px, "bold"),
                        width=text_max_w,
                        tags=("settings_upcoming", "settings_upcoming_label"),
                    )
                    lbl_bb = cv.bbox(lbl_id)
                    sub_y = (lbl_bb[3] + round(2 * s)) if lbl_bb else (y + round(22 * s))
                    sub_id = cv.create_text(
                        x0 + round(14 * s),
                        sub_y,
                        anchor="nw",
                        text=item.description,
                        fill=pal.subtext_fg,
                        font=(cfg.BUBBLE_FONT_FAMILY, -sub_px),
                        width=text_max_w,
                        tags=("settings_upcoming", "settings_upcoming_sub"),
                    )
                    sub_bb = cv.bbox(sub_id)
                    min_bottom = y + round(cfg.SETTINGS_ROW_SUB_HEIGHT_PX * s)
                    row_bottom = max(min_bottom, (sub_bb[3] + round(5 * s)) if sub_bb else min_bottom)
                    y = row_bottom + round(2 * s)
                continue

            group_specs = [sp for sp in SETTINGS_REGISTRY if sp.group == group_name]
            if not group_specs:
                continue
            if gi > 0:
                y += round(8 * s)
            cv.create_text(
                x0 + round(2 * s),
                y,
                anchor="nw",
                text=group_name,
                fill=pal.section_fg,
                font=(cfg.BUBBLE_FONT_FAMILY, -sec_px, "bold"),
                tags=("settings_group",),
            )
            y += round(17 * s)

            for ri, spec in enumerate(group_specs):
                locked = self.is_row_locked(spec.key)
                hovered = (self._hovered_key == spec.key) and not locked
                is_on = bool(self._values.get(spec.key, False))
                if spec.key in self._disabled_keys:
                    sub_text = (
                        self._disabled_notes.get(spec.key)
                        or spec.locked_note
                        or spec.description
                    )
                elif locked and spec.locked_note:
                    sub_text = f"Đã khóa • {spec.locked_note}"
                else:
                    sub_text = self._row_notes.get(spec.key) or spec.description
                row_h = round((cfg.SETTINGS_ROW_SUB_HEIGHT_PX if sub_text else cfg.SETTINGS_ROW_HEIGHT_PX) * s)

                if hovered:
                    pts = skin_mod.rounded_rect_points(
                        x0 - round(3 * s),
                        y - round(1 * s),
                        x1 + round(3 * s),
                        y + row_h - round(3 * s),
                        round(8 * s),
                        steps=3,
                    )
                    cv.create_polygon(
                        pts,
                        fill=hover_bg,
                        outline=hover_border,
                        width=1,
                        tags=("settings_row_hover", f"row_{spec.key}"),
                    )
                elif ri > 0:
                    cv.create_line(
                        x0 + round(2 * s),
                        y - round(2 * s),
                        x1 - round(2 * s),
                        y - round(2 * s),
                        fill=divider_col,
                        width=1,
                    )

                label_y = y + (round(5 * s) if sub_text else round(9 * s))
                lbl_fg = pal.locked_fg if locked else pal.text_fg
                tid = cv.create_text(
                    x0 + round(4 * s),
                    label_y,
                    anchor="nw",
                    text=spec.label,
                    fill=lbl_fg,
                    font=(cfg.BUBBLE_FONT_FAMILY, -row_px, "bold"),
                    tags=("settings_row_label", f"row_{spec.key}"),
                )

                if spec.badge:
                    bbox = cv.bbox(tid)
                    bx = (bbox[2] + round(7 * s)) if bbox else (x0 + round(140 * s))
                    by = label_y + round(1 * s)
                    self._draw_badge(cv, bx, by, spec.badge, badge_px, locked=locked)

                if sub_text:
                    sub_fg = pal.locked_fg if locked else pal.subtext_fg
                    cv.create_text(
                        x0 + round(4 * s),
                        label_y + round(17 * s),
                        anchor="nw",
                        text=sub_text,
                        fill=sub_fg,
                        font=(cfg.BUBBLE_FONT_FAMILY, -sub_px),
                        tags=("settings_row_sub", f"row_{spec.key}"),
                    )

                sw_x = x1 - sw_w - round(2 * s)
                sw_y = y + (row_h - round(2 * s) - sw_h) // 2
                self._draw_switch(
                    cv,
                    sw_x,
                    sw_y,
                    sw_w,
                    sw_h,
                    is_on=is_on,
                    hovered=hovered,
                    locked=locked,
                    tag=f"row_{spec.key}",
                )

                self._row_rects[spec.key] = (x0 - round(3 * s), y - round(1 * s), x1 + round(3 * s), y + row_h - round(3 * s))
                y += row_h + round(2 * s)

            if group_name == "GIAO DIỆN":
                cv.create_line(
                    x0 + round(2 * s),
                    y - round(1 * s),
                    x1 - round(2 * s),
                    y - round(1 * s),
                    fill=divider_col,
                    width=1,
                )
                cv.create_text(
                    x0 + round(4 * s),
                    y + round(5 * s),
                    anchor="nw",
                    text="Kích thước pet",
                    fill=pal.text_fg,
                    font=(cfg.BUBBLE_FONT_FAMILY, -row_px, "bold"),
                    tags=("settings_pet_size_title",),
                )
                bx0 = x0 + round(2 * s)
                bx1 = x1 - round(2 * s)
                by0 = y + round(25 * s)
                bar_h = round(26 * s)
                by1 = by0 + bar_h
                bar_w = max(40, bx1 - bx0)
                cv.create_polygon(
                    skin_mod.rounded_rect_points(bx0, by0, bx1, by1, round(7 * s), steps=3),
                    fill=pal.btn_bg,
                    outline=pal.entry_border,
                    width=1,
                    tags=("settings_pet_size_bar",),
                )
                n_opts = len(PET_SIZE_OPTIONS)
                opt_px = max(9, round(10.5 * s))
                seg_hover_bg = skin_mod._blend_hex_color(
                    pal.btn_bg,
                    "#ffffff" if is_night else "#000000",
                    0.12 if is_night else 0.08,
                )
                for oi, (opt_key, opt_label) in enumerate(PET_SIZE_OPTIONS):
                    sx0 = bx0 + round(oi * bar_w / n_opts)
                    sx1 = bx0 + round((oi + 1) * bar_w / n_opts)
                    active = opt_key == self._pet_size
                    opt_hov = (opt_key == self._hovered_pet_size) and not active
                    if active:
                        pad_seg = max(2, round(2 * s))
                        cv.create_polygon(
                            skin_mod.rounded_rect_points(
                                sx0 + pad_seg,
                                by0 + pad_seg,
                                sx1 - pad_seg,
                                by1 - pad_seg,
                                round(5 * s),
                                steps=3,
                            ),
                            fill=pal.accent,
                            outline=pal.entry_border,
                            width=1,
                            tags=("settings_pet_size_active", f"pet_size_{opt_key}"),
                        )
                        txt_col = "#1a1c22"
                    elif opt_hov:
                        pad_seg = max(2, round(2 * s))
                        cv.create_polygon(
                            skin_mod.rounded_rect_points(
                                sx0 + pad_seg,
                                by0 + pad_seg,
                                sx1 - pad_seg,
                                by1 - pad_seg,
                                round(5 * s),
                                steps=3,
                            ),
                            fill=seg_hover_bg,
                            outline="",
                            tags=("settings_pet_size_hover", f"pet_size_{opt_key}"),
                        )
                        txt_col = pal.text_fg
                    else:
                        txt_col = pal.text_fg
                    cv.create_text(
                        (sx0 + sx1) / 2.0,
                        (by0 + by1) / 2.0 - 0.5,
                        text=opt_label,
                        fill=txt_col,
                        font=(cfg.BUBBLE_FONT_FAMILY, -opt_px, "bold" if active else "normal"),
                        tags=("settings_pet_size_opt", f"pet_size_{opt_key}"),
                    )
                    self._pet_size_rects[opt_key] = (sx0, by0, sx1, by1)
                y = by1 + round(6 * s)

        self._content_h = max(y + round(2 * s), 1)
        scroll_h = max(self._content_h, self._viewport_h)
        cv.configure(scrollregion=(0, 0, self._viewport_w, scroll_h))
        self._sync_list_bg_y()
        self._update_scrollbar()

    def _draw_badge(
        self,
        cv: tk.Canvas,
        x: int,
        y: int,
        label: str,
        font_px: int,
        *,
        locked: bool,
    ) -> None:
        s = self._eff_scale
        pal = self.skin.palette
        is_night = self.skin.theme_name == "night"
        if locked:
            bg = skin_mod._blend_hex_color(pal.inner_bg, pal.entry_border, 0.22)
            fg = pal.locked_fg
            border = pal.locked_fg
        elif label == "Mới":
            bg = pal.accent
            fg = "#1a1c22"
            border = pal.entry_border
        else:  # "Riêng tư"
            bg = "#7a4d50" if is_night else "#f2d6d4"
            fg = "#fdecea" if is_night else "#6b2320"
            border = "#b37376" if is_night else "#c98b88"

        tid = cv.create_text(
            x + round(6 * s),
            y + round(2 * s),
            anchor="nw",
            text=label,
            fill=fg,
            font=(cfg.BUBBLE_FONT_FAMILY, -font_px, "bold"),
        )
        bb = cv.bbox(tid)
        if bb is None:
            return
        bh = (bb[3] - bb[1]) + round(4 * s)
        bx0 = x
        by0 = y
        bx1 = bb[2] + round(6 * s)
        by1 = y + bh
        pts = skin_mod.rounded_rect_points(bx0, by0, bx1, by1, bh / 2.0, steps=3)
        poly = cv.create_polygon(pts, fill=bg, outline=border, width=1)
        cv.tag_lower(poly, tid)

    def _draw_switch(
        self,
        cv: tk.Canvas,
        x: int,
        y: int,
        w: int,
        h: int,
        *,
        is_on: bool,
        hovered: bool,
        locked: bool,
        tag: str,
    ) -> None:
        s = self._eff_scale
        pal = self.skin.palette
        is_night = self.skin.theme_name == "night"
        r = h / 2.0
        if locked:
            track = skin_mod._blend_hex_color(pal.inner_bg, pal.btn_bg, 0.35 if is_night else 0.45)
            outline = skin_mod._blend_hex_color(pal.inner_bg, pal.entry_border, 0.55)
            knob_fill = skin_mod._blend_hex_color(pal.inner_bg, "#dce0e8" if is_night else "#f2f4f6", 0.42)
            label_col = pal.locked_fg
        elif is_on:
            track = skin_mod._blend_hex_color(pal.accent, "#ffffff", 0.16) if hovered else pal.accent
            outline = skin_mod._blend_hex_color(pal.entry_border, "#111111", 0.25) if hovered else pal.entry_border
            knob_fill = "#fffcf5"
            label_col = "#1a1c22"
        else:
            off_base = skin_mod._blend_hex_color(pal.btn_bg, pal.entry_bg, 0.25 if is_night else 0.15)
            track = (
                skin_mod._blend_hex_color(off_base, "#ffffff" if is_night else "#000000", 0.10)
                if hovered
                else off_base
            )
            outline = (
                skin_mod._blend_hex_color(pal.entry_border, "#ffffff" if is_night else "#111111", 0.25)
                if hovered
                else pal.entry_border
            )
            knob_fill = "#e6e8ec" if is_night else "#f6f7f8"
            label_col = "#eceef2" if is_night else "#1a1c22"

        if not locked:
            sh = max(1, round(1.5 * s))
            sh_col = skin_mod._blend_hex_color(pal.inner_bg, "#000000", 0.45 if is_night else 0.28)
            cv.create_polygon(
                skin_mod.rounded_rect_points(x, y + sh, x + w, y + h + sh, r, steps=4),
                fill=sh_col,
                outline="",
                tags=("settings_switch", tag),
            )
        cv.create_polygon(
            skin_mod.rounded_rect_points(x, y, x + w, y + h, r, steps=4),
            fill=track,
            outline=outline,
            width=max(1, round(1.3 * s)),
            tags=("settings_switch", tag),
        )

        pad = max(2, round(3 * s))
        kd = h - 2 * pad
        kx0 = (x + w - pad - kd) if is_on else (x + pad)
        ky0 = y + pad
        cv.create_oval(
            kx0,
            ky0,
            kx0 + kd,
            ky0 + kd,
            fill=knob_fill,
            outline=outline,
            width=1,
            tags=("settings_switch", tag),
        )

        sw_px = max(7, round(8.5 * s))
        if is_on:
            tx = (x + round(3 * s) + kx0) / 2.0
            txt = "ON"
        else:
            tx = (kx0 + kd + x + w - round(3 * s)) / 2.0
            txt = "OFF"
        cv.create_text(
            tx,
            y + h / 2.0,
            text=txt,
            fill=label_col,
            font=(cfg.BUBBLE_FONT_FAMILY, -sw_px, "bold"),
            tags=("settings_switch", tag),
        )

    # ------------------------------------------------------------------
    # Scrollbar (slim Canvas, ONLY shown when content_h > viewport_h)
    # ------------------------------------------------------------------
    def _sync_list_bg_y(self) -> None:
        if self._list_bg_item is not None:
            try:
                self.list_canvas.coords(self._list_bg_item, 0, round(self.list_canvas.canvasy(0)))
                self.list_canvas.tag_lower(self._list_bg_item)
            except tk.TclError:
                pass

    def _update_scrollbar(self) -> None:
        cv = self.bg_canvas
        cv.delete("settings_sb")
        cv.delete("settings_sb_track")
        cv.delete("settings_sb_up")
        cv.delete("settings_sb_down")
        self._sb_track_rect = None
        self._sb_thumb_rect = None
        self._sb_up_rect = None
        self._sb_down_rect = None

        overflows = self._content_h > self._viewport_h + 1
        self.scrollbar_visible = overflows
        if not overflows or self._sb_zone_rect is None:
            self._sb_expanded = False
            return

        s = self._eff_scale
        pal = self.skin.palette
        zx0, zy0, zx1, zy1 = self._sb_zone_rect
        expanded = bool(self._sb_expanded or self._sb_dragging)
        arrow_h = round(cfg.SCROLLBAR_ARROW_HEIGHT_PX * s) if expanded else 0
        tr_y0 = zy0 + arrow_h
        tr_y1 = zy1 - arrow_h
        tr_h = max(12, tr_y1 - tr_y0)

        first, last = self.list_canvas.yview()
        frac = max(0.05, min(1.0, float(last - first)))
        min_thumb = round(cfg.SCROLLBAR_MIN_THUMB_PX * s)
        thumb_h = max(min_thumb, min(tr_h, round(tr_h * frac)))
        avail = max(0, tr_h - thumb_h)
        denom = max(1e-6, 1.0 - frac)
        top_y = tr_y0 + round(avail * max(0.0, min(1.0, float(first) / denom)))

        thumb_w = round((cfg.SCROLLBAR_THUMB_HOVER_PX if expanded else cfg.SCROLLBAR_THUMB_IDLE_PX) * s)
        cx = (zx0 + zx1) / 2.0
        tx0 = round(cx - thumb_w / 2.0)
        tx1 = tx0 + thumb_w
        self._sb_track_rect = (zx0, tr_y0, zx1, tr_y1)
        self._sb_thumb_rect = (tx0, top_y, tx1, top_y + thumb_h)

        if expanded:
            cv.create_polygon(
                skin_mod.rounded_rect_points(tx0 - 1, tr_y0, tx1 + 1, tr_y1, thumb_w / 2.0, steps=2),
                fill=pal.scrollbar_track,
                outline="",
                tags=("settings_sb", "settings_sb_track"),
            )
            self._sb_up_rect = (zx0, zy0, zx1, tr_y0)
            self._sb_down_rect = (zx0, tr_y1, zx1, zy1)
            tri = max(3, round(3.5 * s))
            uy = (zy0 + tr_y0) / 2.0
            dy = (tr_y1 + zy1) / 2.0
            cv.create_polygon(
                [cx, uy - tri, cx - tri, uy + tri - 1, cx + tri, uy + tri - 1],
                fill=pal.scrollbar_arrow,
                outline="",
                tags=("settings_sb", "settings_sb_up"),
            )
            cv.create_polygon(
                [cx, dy + tri, cx - tri, dy - tri + 1, cx + tri, dy - tri + 1],
                fill=pal.scrollbar_arrow,
                outline="",
                tags=("settings_sb", "settings_sb_down"),
            )

        is_night = self.skin.theme_name == "night"
        idle_thumb_col = skin_mod._blend_hex_color(pal.inner_bg, pal.entry_border, 0.58 if is_night else 0.62)
        thumb_col = pal.scrollbar_thumb_hover if expanded else idle_thumb_col
        cv.create_polygon(
            skin_mod.rounded_rect_points(tx0, top_y, tx1, top_y + thumb_h, thumb_w / 2.0, steps=3),
            fill=thumb_col,
            outline="",
            tags=("settings_sb",),
        )

    def _cancel_sb_timers(self) -> None:
        for attr in ("_sb_arrow_timer_id", "_sb_leave_timer_id"):
            tid = getattr(self, attr, None)
            if tid is not None:
                try:
                    self.win.after_cancel(tid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _scroll_to_y(self, y_px: float) -> None:
        if not self._sb_track_rect or not self._sb_thumb_rect:
            return
        _x0, tr_y0, _x1, tr_y1 = self._sb_track_rect
        _tx0, ty0, _tx1, ty1 = self._sb_thumb_rect
        thumb_h = ty1 - ty0
        avail = max(1.0, (tr_y1 - tr_y0) - thumb_h)
        first, last = self.list_canvas.yview()
        frac = max(0.05, min(1.0, float(last - first)))
        pos = max(0.0, min(1.0, (y_px - self._sb_drag_offset_y - tr_y0) / avail))
        self.list_canvas.yview_moveto(pos * (1.0 - frac))
        self._sync_list_bg_y()
        self._update_scrollbar()

    # ------------------------------------------------------------------
    # Mouse / keyboard handlers
    # ------------------------------------------------------------------
    def _row_at_canvas_y(self, event_y: int) -> str | None:
        cy = float(self.list_canvas.canvasy(event_y))
        for key, (_rx0, ry0, _rx1, ry1) in self._row_rects.items():
            if ry0 <= cy <= ry1:
                return key
        return None

    def _pet_size_at_canvas_xy(self, event_x: int, event_y: int) -> str | None:
        cx = float(self.list_canvas.canvasx(event_x))
        cy = float(self.list_canvas.canvasy(event_y))
        for key, (sx0, sy0, sx1, sy1) in self._pet_size_rects.items():
            if sx0 <= cx <= sx1 and sy0 <= cy <= sy1:
                return key
        return None

    def _on_list_motion(self, event: tk.Event[tk.Misc]) -> None:
        if self._sb_expanded and not self._sb_dragging:
            self._sb_expanded = False
            self._update_scrollbar()
        ex, ey = int(event.x), int(event.y)
        size_hov = self._pet_size_at_canvas_xy(ex, ey)
        if size_hov != self._hovered_pet_size:
            self._hovered_pet_size = size_hov
            if size_hov is not None:
                self._hovered_key = None
            if not self._closed:
                self._render_rows()
            return
        if size_hov is None:
            self.set_hovered_row(self._row_at_canvas_y(ey))

    def _on_list_leave(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        need_render = self._hovered_pet_size is not None
        self._hovered_pet_size = None
        if need_render and not self._closed:
            self._hovered_key = None
            self._render_rows()
        else:
            self.set_hovered_row(None)

    def _on_list_click(self, event: tk.Event[tk.Misc]) -> None:
        ex, ey = int(event.x), int(event.y)
        size_choice = self._pet_size_at_canvas_xy(ex, ey)
        if size_choice is not None:
            self.trigger_pet_size_choice(size_choice)
            return
        key = self._row_at_canvas_y(ey)
        if key is not None:
            self.trigger_row_click(key)

    def _on_mousewheel(self, event: tk.Event[tk.Misc]) -> None:
        if not self.scrollbar_visible:
            return
        delta = int(getattr(event, "delta", 0))
        steps = -1 if delta > 0 else 1
        self.list_canvas.yview_scroll(steps * 3, "units")
        self._sync_list_bg_y()
        self._update_scrollbar()

    def _on_page_key(self, direction: int) -> None:
        if not self.scrollbar_visible:
            return
        self.list_canvas.yview_scroll(int(direction), "pages")
        self._sync_list_bg_y()
        self._update_scrollbar()

    def _point_in(self, rect: tuple[int, int, int, int] | None, x: int, y: int) -> bool:
        return rect is not None and rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]

    def _on_bg_motion(self, event: tk.Event[tk.Misc]) -> None:
        x, y = int(event.x), int(event.y)
        hov_close = self._point_in(self._close_rect, x, y)
        if hov_close != self._close_hovered:
            self._close_hovered = hov_close
            if self._close_normal_photo is not None:
                self.bg_canvas.itemconfigure(
                    "settings_close_img",
                    image=(self._close_hover_photo if hov_close else self._close_normal_photo),
                )
        in_sb = self.scrollbar_visible and self._point_in(self._sb_zone_rect, x, y)
        if in_sb != self._sb_expanded and not self._sb_dragging:
            self._sb_expanded = in_sb
            self._update_scrollbar()

    def _on_bg_leave(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        if self._close_hovered:
            self._close_hovered = False
            if self._close_normal_photo is not None:
                self.bg_canvas.itemconfigure("settings_close_img", image=self._close_normal_photo)
        if self._sb_expanded and not self._sb_dragging:
            self._sb_expanded = False
            self._update_scrollbar()

    def _step_sb_arrow_hold(self) -> None:
        self._sb_arrow_timer_id = None
        if self._closed or self._sb_arrow_hold is None:
            return
        self.list_canvas.yview_scroll(self._sb_arrow_hold * 2, "units")
        self._sync_list_bg_y()
        self._update_scrollbar()
        self._sb_arrow_timer_id = self.win.after(cfg.SCROLLBAR_ARROW_REPEAT_MS, self._step_sb_arrow_hold)

    def _on_bg_press(self, event: tk.Event[tk.Misc]) -> None:
        x, y = int(event.x), int(event.y)
        if self._point_in(self._close_rect, x, y):
            self.close()
            return
        if self.scrollbar_visible and self._point_in(self._sb_zone_rect, x, y):
            if not self._sb_expanded:
                self._sb_expanded = True
                self._update_scrollbar()
            if self._point_in(self._sb_up_rect, x, y):
                self._sb_arrow_hold = -1
                self.list_canvas.yview_scroll(-2, "units")
                self._sync_list_bg_y()
                self._update_scrollbar()
                self._sb_arrow_timer_id = self.win.after(cfg.SCROLLBAR_ARROW_INITIAL_DELAY_MS, self._step_sb_arrow_hold)
                return
            if self._point_in(self._sb_down_rect, x, y):
                self._sb_arrow_hold = 1
                self.list_canvas.yview_scroll(2, "units")
                self._sync_list_bg_y()
                self._update_scrollbar()
                self._sb_arrow_timer_id = self.win.after(cfg.SCROLLBAR_ARROW_INITIAL_DELAY_MS, self._step_sb_arrow_hold)
                return
            if self._point_in(self._sb_thumb_rect, x, y) and self._sb_thumb_rect is not None:
                self._sb_dragging = True
                self._sb_drag_offset_y = float(y - self._sb_thumb_rect[1])
                return
            if self._sb_thumb_rect is not None:
                self._on_page_key(-1 if y < self._sb_thumb_rect[1] else 1)
                return
        # Allow dragging window from top header area
        if y <= self._insets.top + self._header_h:
            self._drag_origin = (
                int(event.x_root),
                int(event.y_root),
                int(self.win.winfo_x()),
                int(self.win.winfo_y()),
            )

    def _on_bg_drag(self, event: tk.Event[tk.Misc]) -> None:
        if self._sb_dragging:
            self._scroll_to_y(float(event.y))
            return
        if self._drag_origin is not None:
            sx, sy, wx, wy = self._drag_origin
            nx = wx + (int(event.x_root) - sx)
            ny = wy + (int(event.y_root) - sy)
            self.win.geometry(f"+{nx}+{ny}")

    def _on_bg_release(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        self._drag_origin = None
        if self._sb_arrow_hold is not None:
            self._sb_arrow_hold = None
            self._cancel_sb_timers()
        if self._sb_dragging:
            self._sb_dragging = False
            self._update_scrollbar()
