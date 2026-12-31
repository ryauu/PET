"""Custom borderless rounded Tkinter context menu (Style A, 1 px border, no shadow, no SQL)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from tkinter import font as tkfont

from ui import skin as skin_mod
from ui import ui_config as cfg


@dataclass(frozen=True)
class MenuItemSpec:
    """One row entry in PetContextMenu."""

    kind: str  # "command" | "separator"
    label: str = ""
    command: Callable[[], object] | None = None
    state: str = tk.NORMAL


def compute_menu_position(
    anchor_x: int,
    anchor_y: int,
    menu_w: int,
    menu_h: int,
    work_area: tuple[int, int, int, int],
    *,
    margin: int = cfg.WORK_AREA_MARGIN,
) -> tuple[int, int]:
    """Place menu bottom-right of cursor, flipping left/up near edges and clamping inside work_area."""
    left, top, right, bottom = work_area
    m = max(0, int(margin))
    x = int(anchor_x)
    y = int(anchor_y)
    if x + menu_w > right - m:
        x = int(anchor_x) - menu_w
    if y + menu_h > bottom - m:
        y = int(anchor_y) - menu_h
    max_x = max(left + m, right - m - menu_w)
    max_y = max(top + m, bottom - m - menu_h)
    x = max(left + m, min(x, max_x))
    y = max(top + m, min(y, max_y))
    return x, y


def menu_colors_from_palette(palette: skin_mod.SkinPalette, *, is_night: bool) -> dict[str, str]:
    """Derive Style A borderless menu colors from the active SkinPalette."""
    bg = skin_mod._blend_hex_color(
        palette.inner_bg,
        palette.entry_bg,
        0.16 if is_night else 0.30,
    )
    border = skin_mod._blend_hex_color(
        palette.inner_bg,
        palette.entry_border,
        0.38,
    )
    separator = skin_mod._blend_hex_color(
        palette.inner_bg,
        palette.entry_border,
        0.28,
    )
    disabled_fg = skin_mod._blend_hex_color(
        palette.muted_fg,
        palette.text_fg,
        0.28 if is_night else 0.30,
    )
    return {
        "bg": bg,
        "border": border,
        "separator": separator,
        "text": palette.text_fg,
        "disabled": disabled_fg,
        "hover_bg": palette.accent,
        "hover_fg": palette.accent_text,
    }


class PetContextMenu:
    """Borderless rounded Canvas context menu compatible with tk.Menu inspection APIs."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        skin: skin_mod.PngWallSkin | None = None,
        dpi_scale: float = 1.0,
        work_area_provider: Callable[[], tuple[int, int, int, int]] | None = None,
        on_reopen_request: Callable[[int, int], None] | None = None,
    ) -> None:
        self._master = master
        self._skin = skin
        self._dpi_scale = max(0.5, float(dpi_scale))
        self._work_area_provider = work_area_provider
        self._on_reopen_request = on_reopen_request
        self._items: list[MenuItemSpec] = []

        self._theme_name: str = skin.theme_name if skin is not None else cfg.FRAME_THEME_DEFAULT
        self._palette: skin_mod.SkinPalette = (
            skin.palette if skin is not None else skin_mod.DEFAULT_WALL_PALETTE
        )
        self._colors: dict[str, str] = menu_colors_from_palette(
            self._palette,
            is_night=(self._theme_name == "night"),
        )

        self._win: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None
        self._menu_rect: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._item_rects: dict[int, tuple[int, int, int, int]] = {}
        self._text_ids: dict[int, int] = {}
        self._hover_pill_id: int | None = None
        self._border_poly_id: int | None = None
        self._hover_idx: int | None = None
        self._got_focus_on_open: bool = False
        self._focus_out_timer_id: str | None = None
        self._focus_poll_timer_id: str | None = None

        self._font: tkfont.Font | None = None
        self._font_bold: tkfont.Font | None = None
        self._ver_font: tkfont.Font | None = None
        self._metrics: dict[str, int] = {}

    @property
    def colors(self) -> dict[str, str]:
        return dict(self._colors)

    @property
    def theme_name(self) -> str:
        return self._theme_name

    @property
    def hover_index(self) -> int | None:
        return self._hover_idx

    def add_command(
        self,
        *,
        label: str,
        command: Callable[[], object] | None = None,
        state: str = tk.NORMAL,
    ) -> None:
        self._items.append(
            MenuItemSpec(kind="command", label=str(label), command=command, state=str(state))
        )

    def add_separator(self) -> None:
        self._items.append(MenuItemSpec(kind="separator"))

    def index(self, spec: str | int) -> int | None:
        if spec == "end":
            return len(self._items) - 1 if self._items else None
        if isinstance(spec, int):
            if 0 <= spec < len(self._items):
                return spec
            return None
        return None

    def entrycget(self, idx: int, option: str) -> str:
        if not (0 <= idx < len(self._items)):
            raise tk.TclError(f"bad menu entry index {idx!r}")
        item = self._items[idx]
        if item.kind == "separator":
            if option == "label":
                raise tk.TclError("unknown option '-label' for separator")
            raise tk.TclError(f"unknown option '-{option}'")
        if option == "label":
            return item.label
        if option == "state":
            return item.state
        raise tk.TclError(f"unknown option '-{option}'")

    def is_open(self) -> bool:
        win = self._win
        if win is None:
            return False
        try:
            return bool(win.winfo_exists())
        except tk.TclError:
            return False

    def apply_theme(self, theme_name: str) -> None:
        resolved = skin_mod.normalize_frame_theme(theme_name)
        self._theme_name = resolved
        if self._skin is not None:
            self._palette = self._skin.palette
        else:
            is_night = resolved == "night"
            base_colors = dict(skin_mod.LIGHT_THEME_DEFAULTS)
            if is_night:
                base_colors.update(
                    {
                        "panel": "#30343e",
                        "line": "#868e9c",
                        "field": "#464c5a",
                        "button": "#5c6476",
                        "text": "#eceef2",
                        "label": "#eceef2",
                        "placeholder": "#999da6",
                        "accent": cfg.FRAME_ACCENT_DEFAULT,
                    }
                )
            self._palette = skin_mod.palette_from_theme_colors(base_colors, is_night=is_night)
        self._colors = menu_colors_from_palette(
            self._palette,
            is_night=(resolved == "night"),
        )
        if self.is_open():
            self._redraw()

    def _ensure_fonts(self) -> None:
        s = self._dpi_scale
        font_px = -max(11, round(cfg.MENU_FONT_BASE_PX * s))
        ver_font_px = -max(10, round(cfg.MENU_VERSION_FONT_BASE_PX * s))
        if self._font is None:
            self._font = tkfont.Font(root=self._master, family=cfg.BUBBLE_FONT_FAMILY, size=font_px)
            self._font_bold = tkfont.Font(
                root=self._master,
                family=cfg.BUBBLE_FONT_FAMILY,
                size=font_px,
                weight="bold",
            )
            self._ver_font = tkfont.Font(
                root=self._master,
                family=cfg.BUBBLE_FONT_FAMILY,
                size=ver_font_px,
            )
        else:
            self._font.configure(size=font_px)
            if self._font_bold is not None:
                self._font_bold.configure(size=font_px)
            if self._ver_font is not None:
                self._ver_font.configure(size=ver_font_px)

    def compute_layout(self) -> tuple[int, int, dict[int, tuple[int, int, int, int]]]:
        """Compute DPI-scaled menu width, height, and row bounds with zero text clipping."""
        self._ensure_fonts()
        s = self._dpi_scale
        pad_x = max(6, round(cfg.MENU_PAD_X_PX * s))
        pad_y = max(5, round(cfg.MENU_PAD_Y_PX * s))
        inner_pad_x = max(10, round(12 * s))
        cmd_h = max(24, round(cfg.MENU_ROW_HEIGHT_PX * s))
        sep_h = max(8, round(cfg.MENU_SEPARATOR_HEIGHT_PX * s))
        radius = max(6, round(cfg.MENU_CORNER_RADIUS_PX * s))

        max_text_w = 0
        assert self._font_bold is not None and self._ver_font is not None
        for item in self._items:
            if item.kind == "separator":
                continue
            fnt = self._ver_font if item.state == tk.DISABLED else self._font_bold
            w_px = int(fnt.measure(item.label))
            if w_px > max_text_w:
                max_text_w = w_px

        min_w = round(cfg.MENU_MIN_WIDTH_PX * s)
        menu_w = max(min_w, max_text_w + (pad_x + inner_pad_x) * 2)

        cur_y = pad_y
        rects: dict[int, tuple[int, int, int, int]] = {}
        for idx, item in enumerate(self._items):
            row_h = sep_h if item.kind == "separator" else cmd_h
            rects[idx] = (pad_x, cur_y, menu_w - pad_x, cur_y + row_h)
            cur_y += row_h
        menu_h = cur_y + pad_y
        self._metrics = {
            "width": menu_w,
            "height": menu_h,
            "pad_x": pad_x,
            "pad_y": pad_y,
            "inner_pad_x": inner_pad_x,
            "cmd_h": cmd_h,
            "sep_h": sep_h,
            "radius": radius,
        }
        return menu_w, menu_h, rects

    def _default_work_area(self) -> tuple[int, int, int, int]:
        if self._work_area_provider is not None:
            try:
                wa = self._work_area_provider()
                if len(wa) == 4:
                    return (int(wa[0]), int(wa[1]), int(wa[2]), int(wa[3]))
            except Exception:
                pass
        try:
            sw = int(self._master.winfo_screenwidth())
            sh = int(self._master.winfo_screenheight())
            return (0, 0, sw, sh)
        except Exception:
            return (0, 0, 1920, 1080)

    def tk_popup(self, x_root: int, y_root: int) -> None:
        self.open_at(int(x_root), int(y_root))

    def open_at(self, x_root: int, y_root: int) -> None:
        """Open menu at screen coordinates; closes any existing instance first (no stacking)."""
        self.close()
        menu_w, menu_h, rects = self.compute_layout()
        wa = self._default_work_area()
        wx, wy = compute_menu_position(int(x_root), int(y_root), menu_w, menu_h, wa)

        win = tk.Toplevel(self._master)
        win.withdraw()
        win.overrideredirect(True)
        try:
            win.wm_attributes("-topmost", True)
        except tk.TclError:
            pass
        win.configure(bg=cfg.TRANSPARENT_KEY)
        try:
            win.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
        except tk.TclError:
            pass
        win.protocol("WM_DELETE_WINDOW", self.close)

        canvas = tk.Canvas(
            win,
            width=menu_w,
            height=menu_h,
            bg=cfg.TRANSPARENT_KEY,
            highlightthickness=0,
            bd=0,
            takefocus=1,
        )
        canvas.pack(fill=tk.BOTH, expand=True)

        self._win = win
        self._canvas = canvas
        self._item_rects = rects
        self._menu_rect = (wx, wy, wx + menu_w, wy + menu_h)
        self._hover_idx = None

        self._redraw()

        win.geometry(f"{menu_w}x{menu_h}+{wx}+{wy}")
        win.deiconify()
        win.lift()
        try:
            win.update_idletasks()
        except tk.TclError:
            pass

        # Windows overrideredirect windows do not receive focus automatically;
        # force focus so Escape, FocusOut, and keyboard navigation work reliably.
        try:
            win.focus_force()
            canvas.focus_set()
        except tk.TclError:
            pass
        try:
            win.grab_set()
        except tk.TclError:
            pass

        try:
            self._got_focus_on_open = win.focus_displayof() is not None
        except tk.TclError:
            self._got_focus_on_open = False

        win.bind("<Escape>", self._on_escape)
        canvas.bind("<Escape>", self._on_escape)
        win.bind("<Up>", self._on_key_up)
        win.bind("<Down>", self._on_key_down)
        win.bind("<Return>", self._on_key_return)
        win.bind("<space>", self._on_key_return)
        canvas.bind("<Up>", self._on_key_up)
        canvas.bind("<Down>", self._on_key_down)
        canvas.bind("<Return>", self._on_key_return)
        canvas.bind("<space>", self._on_key_return)

        win.bind("<FocusOut>", self._on_focus_out)
        win.bind("<Deactivate>", self._on_focus_out)
        win.bind("<ButtonPress-1>", self._on_button_press_1)
        win.bind("<ButtonPress-3>", self._on_button_press_3)
        canvas.bind("<Motion>", self._on_motion)
        canvas.bind("<Leave>", self._on_leave)
        canvas.bind("<ButtonRelease-1>", self._on_button_release_1)

        if self._got_focus_on_open:
            self._schedule_focus_poll()

    def _redraw(self) -> None:
        canvas = self._canvas
        if canvas is None:
            return
        try:
            canvas.delete("all")
        except tk.TclError:
            return
        self._text_ids.clear()
        self._hover_pill_id = None
        self._border_poly_id = None

        w = int(self._metrics.get("width", 168))
        h = int(self._metrics.get("height", 120))
        radius = int(self._metrics.get("radius", 10))
        inner_pad_x = int(self._metrics.get("inner_pad_x", 12))
        s = self._dpi_scale

        # Style A (Q-M1): flat rounded rect, 1 px subtle border, ZERO shadow
        bg_pts = skin_mod.rounded_rect_points(1, 1, w - 2, h - 2, radius, steps=5)
        self._border_poly_id = canvas.create_polygon(
            bg_pts,
            fill=self._colors["bg"],
            outline=self._colors["border"],
            width=1,
            tags=("menu_bg",),
        )

        # Hover pill drawn behind text (Q-M2: uniform amber for every enabled item including Thoát)
        pill_r = max(4, round(6 * s))
        hi = self._hover_idx
        if hi is not None and hi in self._item_rects and self._is_enabled_command(hi):
            rx0, ry0, rx1, ry1 = self._item_rects[hi]
            pill_pts = skin_mod.rounded_rect_points(rx0, ry0 + 1, rx1, ry1 - 1, pill_r, steps=4)
            self._hover_pill_id = canvas.create_polygon(
                pill_pts,
                fill=self._colors["hover_bg"],
                outline="",
                width=0,
                tags=("menu_hover",),
            )

        assert self._font is not None and self._font_bold is not None and self._ver_font is not None
        for idx, item in enumerate(self._items):
            rx0, ry0, rx1, ry1 = self._item_rects[idx]
            mid_y = (ry0 + ry1) * 0.5
            if item.kind == "separator":
                line_y = round(mid_y)
                canvas.create_line(
                    rx0 + round(4 * s),
                    line_y,
                    rx1 - round(4 * s),
                    line_y,
                    fill=self._colors["separator"],
                    width=1,
                    tags=("menu_sep",),
                )
                continue
            is_disabled = item.state == tk.DISABLED
            is_hover = (idx == hi) and (not is_disabled)
            if is_disabled:
                fill = self._colors["disabled"]
                fnt = self._ver_font
            elif is_hover:
                fill = self._colors["hover_fg"]
                fnt = self._font_bold
            else:
                fill = self._colors["text"]
                fnt = self._font
            tid = canvas.create_text(
                rx0 + inner_pad_x,
                mid_y,
                text=item.label,
                fill=fill,
                font=fnt,
                anchor="w",
                tags=("menu_item", f"menu_item_{idx}"),
            )
            self._text_ids[idx] = tid

    def _is_enabled_command(self, idx: int) -> bool:
        if not (0 <= idx < len(self._items)):
            return False
        it = self._items[idx]
        return it.kind == "command" and it.state != tk.DISABLED

    def _hit_test_local(self, x: float, y: float) -> int | None:
        for idx, (rx0, ry0, rx1, ry1) in self._item_rects.items():
            if rx0 <= x <= rx1 and ry0 <= y <= ry1 and self._is_enabled_command(idx):
                return idx
        return None

    def _is_screen_point_inside(self, x_root: int, y_root: int) -> bool:
        x0, y0, x1, y1 = self._menu_rect
        return x0 <= int(x_root) <= x1 and y0 <= int(y_root) <= y1

    def set_hover_index(self, idx: int | None) -> None:
        target = idx if (idx is not None and self._is_enabled_command(idx)) else None
        if target == self._hover_idx:
            return
        self._hover_idx = target
        if self.is_open():
            self._redraw()

    def trigger_index(self, idx: int) -> bool:
        if not self._is_enabled_command(idx):
            return False
        cmd = self._items[idx].command
        self.close()
        if cmd is not None:
            cmd()
        return True

    def _on_motion(self, event: tk.Event[tk.Misc]) -> None:
        self.set_hover_index(self._hit_test_local(float(event.x), float(event.y)))

    def _on_leave(self, _event: tk.Event[tk.Misc]) -> None:
        self.set_hover_index(None)

    def _on_escape(self, _event: tk.Event[tk.Misc]) -> str:
        self.close()
        return "break"

    def _move_focus_step(self, delta: int) -> None:
        enabled = [i for i in range(len(self._items)) if self._is_enabled_command(i)]
        if not enabled:
            return
        if self._hover_idx not in enabled:
            self.set_hover_index(enabled[0] if delta >= 0 else enabled[-1])
            return
        pos = enabled.index(self._hover_idx)
        self.set_hover_index(enabled[(pos + delta) % len(enabled)])

    def _on_key_up(self, _event: tk.Event[tk.Misc]) -> str:
        self._move_focus_step(-1)
        return "break"

    def _on_key_down(self, _event: tk.Event[tk.Misc]) -> str:
        self._move_focus_step(1)
        return "break"

    def _on_key_return(self, _event: tk.Event[tk.Misc]) -> str:
        if self._hover_idx is not None and self._is_enabled_command(self._hover_idx):
            self.trigger_index(self._hover_idx)
        return "break"

    def _on_button_press_1(self, event: tk.Event[tk.Misc]) -> str | None:
        if not self._is_screen_point_inside(int(event.x_root), int(event.y_root)):
            self.close()
            return "break"
        return None

    def _on_button_release_1(self, event: tk.Event[tk.Misc]) -> str | None:
        if not self._is_screen_point_inside(int(event.x_root), int(event.y_root)):
            self.close()
            return "break"
        idx = self._hit_test_local(float(event.x), float(event.y))
        if idx is not None:
            self.trigger_index(idx)
            return "break"
        return None

    def _on_button_press_3(self, event: tk.Event[tk.Misc]) -> str:
        rx = int(event.x_root)
        ry = int(event.y_root)
        if not self._is_screen_point_inside(rx, ry):
            cb = self._on_reopen_request
            self.close()
            if cb is not None:
                cb(rx, ry)
        return "break"

    def _on_focus_out(self, _event: tk.Event[tk.Misc]) -> None:
        if not self.is_open():
            return
        self._cancel_focus_out_timer()
        try:
            self._focus_out_timer_id = self._master.after(
                cfg.MENU_FOCUS_OUT_DELAY_MS,
                self._check_focus_lost,
            )
        except tk.TclError:
            self.close()

    def _has_own_focus(self) -> bool:
        win = self._win
        if win is None:
            return False
        try:
            fw = win.focus_displayof()
            if fw is None:
                return False
            return fw is win or fw is self._canvas
        except tk.TclError:
            return False

    def _check_focus_lost(self) -> None:
        self._focus_out_timer_id = None
        if not self.is_open():
            return
        if not self._has_own_focus():
            self.close()

    def _schedule_focus_poll(self) -> None:
        self._cancel_focus_poll_timer()
        if not self.is_open():
            return
        try:
            self._focus_poll_timer_id = self._master.after(
                cfg.MENU_FOCUS_POLL_MS,
                self._poll_focus,
            )
        except tk.TclError:
            pass

    def _poll_focus(self) -> None:
        self._focus_poll_timer_id = None
        if not self.is_open():
            return
        if not self._has_own_focus():
            self.close()
            return
        self._schedule_focus_poll()

    def _cancel_focus_out_timer(self) -> None:
        if self._focus_out_timer_id is not None:
            try:
                self._master.after_cancel(self._focus_out_timer_id)
            except tk.TclError:
                pass
            self._focus_out_timer_id = None

    def _cancel_focus_poll_timer(self) -> None:
        if self._focus_poll_timer_id is not None:
            try:
                self._master.after_cancel(self._focus_poll_timer_id)
            except tk.TclError:
                pass
            self._focus_poll_timer_id = None

    def grab_release(self) -> None:
        win = self._win
        if win is None:
            return
        try:
            win.grab_release()
        except tk.TclError:
            pass

    def close(self) -> None:
        """Close the menu safely, releasing grab and canceling focus timers."""
        self._cancel_focus_out_timer()
        self._cancel_focus_poll_timer()
        win = self._win
        self._win = None
        self._canvas = None
        self._hover_idx = None
        self._hover_pill_id = None
        self._border_poly_id = None
        self._text_ids.clear()
        self._got_focus_on_open = False
        if win is not None:
            try:
                win.grab_release()
            except tk.TclError:
                pass
            try:
                win.destroy()
            except tk.TclError:
                pass
