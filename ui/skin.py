"""Window skin contract, themed pre-rendered PNG wall frame loader (no Pillow), and RAM-only chat history."""

from __future__ import annotations

import json
import math
import re
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from core import app_paths
from ui import ui_config as cfg

if TYPE_CHECKING:
    import tkinter as tk

WALL_FRAME_MODES = ("compact", "teach", "history", "history_teach")
BUTTON_NAMES = ("send", "save", "cancel", "history", "close")
REQUIRED_THEME_KEYS = ("panel", "line", "field", "button", "text", "label", "placeholder")
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

LIGHT_THEME_DEFAULTS: dict[str, str] = {
    "panel": "#c4c7c8",
    "line": "#3e424a",
    "field": "#e8eaea",
    "button": "#969ca4",
    "text": "#1a1c22",
    "label": "#1e1a16",
    "placeholder": "#818386",
    "accent": cfg.FRAME_ACCENT_DEFAULT,
}

_FALLBACK_INNER_SIZES_100: dict[str, tuple[int, int]] = {
    "compact": (318, 66),
    "teach": (318, 94),
    "history": (318, 156),
    "history_teach": (318, 184),
}


@dataclass(frozen=True)
class SkinInsets:
    """Padding between outer window bounds and usable inner content area."""

    top: int
    right: int
    bottom: int
    left: int


@dataclass(frozen=True)
class SkinPalette:
    """Shared color palette for chat input (4e.2) and settings window (4f)."""

    inner_bg: str = "#c4c7c8"
    text_fg: str = "#1a1c22"
    muted_fg: str = "#818386"
    label_fg: str = "#1e1a16"
    entry_bg: str = "#e8eaea"
    entry_border: str = "#3e424a"
    btn_bg: str = "#969ca4"
    btn_hover_bg: str = "#828890"
    btn_border: str = "#3e424a"
    btn_fg: str = "#1a1c22"
    close_bg: str = "#969ca4"
    close_hover_bg: str = "#b97e78"
    history_bg: str = "#e8eaea"
    history_border: str = "#3e424a"
    scrollbar_track: str = "#d0d3d4"
    scrollbar_thumb: str = "#adb0b3"
    scrollbar_thumb_hover: str = "#6e7177"
    scrollbar_arrow: str = "#60636a"
    # Reserved for slice-4f settings window
    switch_on_bg: str = "#5f8a5f"
    switch_off_bg: str = "#b5b0a6"
    switch_knob: str = "#fbf7ec"
    row_divider: str = "#ddd6c6"
    badge_new_bg: str = "#e8c66b"
    badge_new_fg: str = "#111111"
    title_fg: str = "#1a1c22"
    accent: str = "#f2b03c"
    accent_text: str = "#1a1c22"
    bubble_pet_bg: str = "#f4f5f6"
    bubble_pet_fg: str = "#1a1c22"
    bubble_border: str = "#1a1c22"
    bubble_shadow: str = "#8a8d90"
    # High-contrast typography for slice-4f settings window
    section_fg: str = "#2c313a"
    subtext_fg: str = "#3f4550"
    footer_fg: str = "#363c46"
    locked_fg: str = "#636973"


def _shift_hex_color(hex_color: str, delta: int) -> str:
    """Shift an #RRGGBB color channel-wise by delta (clamped 0..255)."""
    raw = str(hex_color or "").strip()
    if not _HEX_COLOR_RE.match(raw):
        return hex_color
    r = max(0, min(255, int(raw[1:3], 16) + delta))
    g = max(0, min(255, int(raw[3:5], 16) + delta))
    b = max(0, min(255, int(raw[5:7], 16) + delta))
    return f"#{r:02x}{g:02x}{b:02x}"


def _blend_hex_color(hex_a: str, hex_b: str, t: float) -> str:
    """Blend two #RRGGBB colors with factor t in [0, 1]."""
    if not (_HEX_COLOR_RE.match(hex_a) and _HEX_COLOR_RE.match(hex_b)):
        return hex_a
    f = max(0.0, min(1.0, float(t)))
    ar, ag, ab = int(hex_a[1:3], 16), int(hex_a[3:5], 16), int(hex_a[5:7], 16)
    br, bg, bb = int(hex_b[1:3], 16), int(hex_b[3:5], 16), int(hex_b[5:7], 16)
    r = round(ar + (br - ar) * f)
    g = round(ag + (bg - ag) * f)
    b = round(ab + (bb - ab) * f)
    return f"#{r:02x}{g:02x}{b:02x}"


def palette_from_theme_colors(colors: dict[str, str], *, is_night: bool = False) -> SkinPalette:
    """Build SkinPalette derived strictly from a validated 7-key theme.json dict."""
    panel = colors["panel"]
    line = colors["line"]
    field = colors["field"]
    button = colors["button"]
    text = colors["text"]
    label = colors["label"]
    placeholder = colors["placeholder"]
    hover_delta = 18 if is_night else -18
    btn_hover = _shift_hex_color(button, hover_delta)
    close_hover = _blend_hex_color(button, "#c85a53", 0.50 if is_night else 0.42)
    sb_track = _blend_hex_color(field, line, 0.14)
    sb_thumb = _blend_hex_color(field, line, 0.36 if is_night else 0.35)
    sb_thumb_hover = _blend_hex_color(field, line, 0.88 if is_night else 0.72)
    sb_arrow = line if is_night else _blend_hex_color(field, line, 0.80)
    raw_accent = colors.get("accent", cfg.FRAME_ACCENT_DEFAULT)
    accent = raw_accent if isinstance(raw_accent, str) and _HEX_COLOR_RE.match(raw_accent) else cfg.FRAME_ACCENT_DEFAULT
    accent_text = "#1a1c22"
    bubble_pet_bg = "#4e5566" if is_night else "#f4f5f6"
    bubble_border = "#14161c" if is_night else "#1a1c22"
    bubble_shadow = _blend_hex_color(panel, "#000000", 0.50 if is_night else 0.34)
    section_fg = "#d2d8e4" if is_night else "#2c313a"
    subtext_fg = "#bfc6d4" if is_night else "#3f4550"
    footer_fg = "#c8cedb" if is_night else "#363c46"
    locked_fg = "#838a99" if is_night else "#636973"
    return SkinPalette(
        inner_bg=panel,
        text_fg=text,
        muted_fg=placeholder,
        label_fg=label,
        entry_bg=field,
        entry_border=line,
        btn_bg=button,
        btn_hover_bg=btn_hover,
        btn_border=line,
        btn_fg=text,
        close_bg=button,
        close_hover_bg=close_hover,
        history_bg=field,
        history_border=line,
        scrollbar_track=sb_track,
        scrollbar_thumb=sb_thumb,
        scrollbar_thumb_hover=sb_thumb_hover,
        scrollbar_arrow=sb_arrow,
        title_fg=label,
        accent=accent,
        accent_text=accent_text,
        bubble_pet_bg=bubble_pet_bg,
        bubble_pet_fg=text,
        bubble_border=bubble_border,
        bubble_shadow=bubble_shadow,
        row_divider=line,
        section_fg=section_fg,
        subtext_fg=subtext_fg,
        footer_fg=footer_fg,
        locked_fg=locked_fg,
    )


DEFAULT_WALL_PALETTE = palette_from_theme_colors(LIGHT_THEME_DEFAULTS, is_night=False)


def normalize_frame_theme(value: object) -> str:
    """Normalize frame_theme config value ('light' or 'night'; anything else -> 'light')."""
    raw = str(value or "").strip().lower()
    if raw in cfg.FRAME_THEMES:
        return raw
    return cfg.FRAME_THEME_DEFAULT


def _append_theme_log(message: str, log_path: Path | str | None = None) -> None:
    """Append a warning line to pebble.log without ever crashing the app."""
    target: Path | None = None
    if log_path is not None:
        target = Path(log_path)
    else:
        try:
            target = app_paths.get_log_path()
        except Exception:
            target = None
    if target is None:
        return
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as fh:
            fh.write(f"[WARN] {message}\n")
    except OSError:
        pass


def _read_and_validate_theme_json(path: Path) -> tuple[dict[str, str] | None, str | None]:
    """Read theme.json and verify all 7 required #RRGGBB color entries."""
    if not path.is_file():
        return None, f"missing file: {path}"
    try:
        raw_text = path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except Exception as exc:
        return None, f"invalid JSON in {path}: {exc}"
    if not isinstance(data, dict):
        return None, f"theme JSON root is not an object: {path}"
    validated: dict[str, str] = {}
    for key in REQUIRED_THEME_KEYS:
        val = data.get(key)
        if not isinstance(val, str) or not _HEX_COLOR_RE.match(val.strip()):
            return None, f"invalid or missing key '{key}' in {path}: {val!r}"
        validated[key] = val.strip().lower()
    raw_accent = data.get("accent")
    if isinstance(raw_accent, str) and _HEX_COLOR_RE.match(raw_accent.strip()):
        validated["accent"] = raw_accent.strip().lower()
    else:
        validated["accent"] = cfg.FRAME_ACCENT_DEFAULT.lower()
    return validated, None


def load_theme_colors(
    frames_dir: Path | str,
    theme_name: object,
    *,
    log_path: Path | str | None = None,
) -> tuple[str, dict[str, str], bool]:
    """Load validated colors for theme_name; fall back to 'light' (and built-in defaults) with log."""
    base_dir = Path(frames_dir)
    requested = normalize_frame_theme(theme_name)
    raw_str = str(theme_name if theme_name is not None else "").strip().lower()
    invalid_name = bool(raw_str) and raw_str not in cfg.FRAME_THEMES
    if invalid_name:
        _append_theme_log(
            f"frame_theme không hợp lệ ({theme_name!r}) -> fallback về '{cfg.FRAME_THEME_DEFAULT}'",
            log_path,
        )

    colors, err = _read_and_validate_theme_json(base_dir / requested / "theme.json")
    if colors is not None:
        return requested, colors, invalid_name

    if requested != cfg.FRAME_THEME_DEFAULT:
        _append_theme_log(
            f"theme.json lỗi/thiếu cho theme='{requested}' ({err}) -> fallback về 'light'",
            log_path,
        )
        light_colors, light_err = _read_and_validate_theme_json(
            base_dir / cfg.FRAME_THEME_DEFAULT / "theme.json"
        )
        if light_colors is not None:
            return cfg.FRAME_THEME_DEFAULT, light_colors, True
        _append_theme_log(
            f"theme.json của 'light' cũng lỗi/thiếu ({light_err}) -> dùng màu mặc định nội bộ",
            log_path,
        )
    else:
        _append_theme_log(
            f"theme.json lỗi/thiếu cho theme='light' ({err}) -> dùng màu mặc định nội bộ",
            log_path,
        )

    return cfg.FRAME_THEME_DEFAULT, dict(LIGHT_THEME_DEFAULTS), True


def rounded_rect_points(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    *,
    steps: int = 3,
) -> list[float]:
    """Return flat polygon coordinates for a crisp flat rounded rectangle on Tk Canvas."""
    w = max(2.0, float(x1) - float(x0))
    h = max(2.0, float(y1) - float(y0))
    r = max(0.0, min(float(radius), w * 0.5, h * 0.5))
    n = max(1, int(steps))
    if r <= 0.5:
        return [x0, y0, x1, y0, x1, y1, x0, y1]
    corners = (
        (x1 - r, y0 + r, -90.0, 0.0),
        (x1 - r, y1 - r, 0.0, 90.0),
        (x0 + r, y1 - r, 90.0, 180.0),
        (x0 + r, y0 + r, 180.0, 270.0),
    )
    pts: list[float] = []
    for cx, cy, start_deg, end_deg in corners:
        for i in range(n + 1):
            ang = math.radians(start_deg + (end_deg - start_deg) * (i / n))
            pts.append(cx + math.cos(ang) * r)
            pts.append(cy + math.sin(ang) * r)
    return pts


def select_dpi_bucket(
    dpi_scale: float,
    buckets: tuple[int, ...] = cfg.INPUT_FRAME_DPI_BUCKETS,
) -> tuple[int, float]:
    """Pick exact DPI bucket or smallest larger bucket; cap at max bucket (>200% -> 200%)."""
    ordered = tuple(sorted(int(b) for b in buckets))
    pct = round(max(0.5, float(dpi_scale)) * 100.0)
    for bucket in ordered:
        if bucket >= pct:
            return bucket, bucket / 100.0
    max_bucket = ordered[-1]
    return max_bucket, max_bucket / 100.0


def extract_wall_subphoto(
    wall_photo: object,
    x0: int,
    y0: int,
    w: int,
    h: int,
    *,
    master: tk.Misc | None = None,
) -> tk.PhotoImage | None:
    """Crop a region from a Tk PhotoImage using native Tk copy -from (zero Pillow)."""
    import tkinter as tk_mod

    if wall_photo is None or w <= 0 or h <= 0:
        return None
    try:
        src_w = int(wall_photo.width())  # type: ignore[attr-defined]
        src_h = int(wall_photo.height())  # type: ignore[attr-defined]
        sx0 = max(0, min(src_w - 1, int(x0)))
        sy0 = max(0, min(src_h - 1, int(y0)))
        sx1 = max(sx0 + 1, min(src_w, int(x0 + w)))
        sy1 = max(sy0 + 1, min(src_h, int(y0 + h)))
        sub = tk_mod.PhotoImage(master=master)
        sub.tk.call(sub.name, "copy", wall_photo.name, "-from", sx0, sy0, sx1, sy1)  # type: ignore[attr-defined]
        return sub
    except Exception:
        return None


def compute_wall_insets(bucket_pct: int, base_inset_px: int = cfg.INPUT_FRAME_BASE_INSET_PX) -> SkinInsets:
    """Compute symmetric wall frame insets: round(28 * bucket_scale)."""
    margin = round(int(base_inset_px) * (float(bucket_pct) / 100.0))
    return SkinInsets(top=margin, right=margin, bottom=margin, left=margin)


def stitch_vertical_frame_photo(
    photo: object,
    target_h: int,
    inset: int,
    *,
    master: tk.Misc | None = None,
) -> tk.PhotoImage | None:
    """Shorten a pre-rendered wall frame vertically without stretching stones (native Tk copy -from)."""
    import tkinter as tk_mod

    if photo is None:
        return None
    try:
        src_w = int(photo.width())  # type: ignore[attr-defined]
        src_h = int(photo.height())  # type: ignore[attr-defined]
        safe_inset = max(4, min(int(inset), src_h // 2 - 1))
        dst_h = max(safe_inset * 2 + 2, min(src_h, int(target_h)))
        if dst_h >= src_h:
            return photo  # type: ignore[return-value]
        top_h = dst_h - safe_inset
        out = tk_mod.PhotoImage(width=src_w, height=dst_h, master=master)
        out.tk.call(out.name, "copy", photo.name, "-from", 0, 0, src_w, top_h, "-to", 0, 0)  # type: ignore[attr-defined]
        out.tk.call(out.name, "copy", photo.name, "-from", 0, src_h - safe_inset, src_w, src_h, "-to", 0, top_h)  # type: ignore[attr-defined]
        return out
    except Exception:
        return None


class PngWallSkin:
    """Loads themed pre-rendered wall frame PNGs using stdlib tk.PhotoImage (zero Pillow)."""

    name = "wall_a"
    needs_transparent_mask = True

    def __init__(
        self,
        frames_dir: Path | str | None = None,
        theme: str = cfg.FRAME_THEME_DEFAULT,
        palette: SkinPalette | None = None,
        log_path: Path | str | None = None,
    ) -> None:
        self.frames_dir = Path(frames_dir) if frames_dir is not None else app_paths.get_frames_dir()
        self.log_path = Path(log_path) if log_path is not None else None
        self._photo_cache: dict[tuple[str, int, str], tk.PhotoImage] = {}
        self._button_cache: dict[tuple[str, int, str, bool], tk.PhotoImage] = {}
        self.theme_name: str = cfg.FRAME_THEME_DEFAULT
        self.theme_colors: dict[str, str] = dict(LIGHT_THEME_DEFAULTS)
        self.palette: SkinPalette = palette if palette is not None else DEFAULT_WALL_PALETTE
        self.used_theme_fallback: bool = False
        self.set_theme(theme)
        if palette is not None:
            self.palette = palette

    def set_theme(self, theme_name: object) -> str:
        """Switch active theme, validate theme.json (falling back to 'light' with log on error)."""
        eff_theme, colors, fell_back = load_theme_colors(
            self.frames_dir,
            theme_name,
            log_path=self.log_path,
        )
        self.theme_name = eff_theme
        self.theme_colors = colors
        self.palette = palette_from_theme_colors(colors, is_night=(eff_theme == "night"))
        self.used_theme_fallback = fell_back
        return self.theme_name

    def clear_cache(self) -> None:
        self._photo_cache.clear()
        self._button_cache.clear()

    def _load_button_photo(
        self,
        name: str,
        bucket_pct: int,
        hover: bool,
        *,
        master: tk.Misc | None = None,
    ) -> tk.PhotoImage | None:
        import tkinter as tk_mod

        if name not in BUTTON_NAMES:
            return None
        key = (self.theme_name, bucket_pct, name, hover)
        cached = self._button_cache.get(key)
        if cached is not None:
            return cached
        suffix = "_hover" if hover else ""
        fname = f"btn_{name}{suffix}.png"
        candidates = (
            self.frames_dir / self.theme_name / str(bucket_pct) / fname,
            self.frames_dir / cfg.FRAME_THEME_DEFAULT / str(bucket_pct) / fname,
            self.frames_dir / cfg.FRAME_THEME_DEFAULT / "100" / fname,
        )
        for path in candidates:
            if path.is_file():
                try:
                    photo = tk_mod.PhotoImage(file=str(path), master=master)
                    self._button_cache[key] = photo
                    return photo
                except tk_mod.TclError:
                    continue
        return None

    def load_button_pair(
        self,
        name: str,
        dpi_scale: float,
        *,
        master: tk.Misc | None = None,
    ) -> tuple[tk.PhotoImage | None, tk.PhotoImage | None]:
        """Load (normal, hover) pre-rendered button PhotoImages for active theme & DPI bucket."""
        bucket_pct, _eff = select_dpi_bucket(dpi_scale)
        normal = self._load_button_photo(name, bucket_pct, False, master=master)
        hover = self._load_button_photo(name, bucket_pct, True, master=master)
        return normal, (hover if hover is not None else normal)

    def resolve_frame_path(self, mode: str, dpi_scale: float) -> tuple[Path, int, float, bool]:
        """Return (png_path, chosen_bucket_pct, eff_scale, capped_over_200)."""
        if mode not in WALL_FRAME_MODES:
            mode = "compact"
        bucket_pct, eff_scale = select_dpi_bucket(dpi_scale)
        capped = float(dpi_scale) > (max(cfg.INPUT_FRAME_DPI_BUCKETS) / 100.0)
        candidates = (
            (self.frames_dir / self.theme_name / str(bucket_pct) / f"{mode}.png", bucket_pct, eff_scale),
            (self.frames_dir / cfg.FRAME_THEME_DEFAULT / str(bucket_pct) / f"{mode}.png", bucket_pct, eff_scale),
            (self.frames_dir / cfg.FRAME_THEME_DEFAULT / "100" / f"{mode}.png", 100, 1.0),
        )
        for path, b_pct, sc in candidates:
            if path.is_file():
                return path, b_pct, sc, capped
        return candidates[-1][0], 100, 1.0, capped

    def load_frame(
        self,
        mode: str,
        dpi_scale: float,
        *,
        master: tk.Misc | None = None,
    ) -> dict[str, object]:
        """Load PhotoImage for (theme, mode, dpi_scale) and compute window/inner rects from PNG size."""
        import tkinter as tk_mod

        safe_mode = mode if mode in WALL_FRAME_MODES else "compact"
        path, bucket_pct, eff_scale, capped = self.resolve_frame_path(safe_mode, dpi_scale)
        cache_key = (self.theme_name, bucket_pct, safe_mode)

        photo = self._photo_cache.get(cache_key)
        if photo is None and path.is_file():
            try:
                photo = tk_mod.PhotoImage(file=str(path), master=master)
                self._photo_cache[cache_key] = photo
            except tk_mod.TclError:
                photo = None

        if photo is not None:
            win_w = int(photo.width())
            win_h = int(photo.height())
            insets = compute_wall_insets(bucket_pct)
            inner_w = max(1, win_w - insets.left - insets.right)
            inner_h = max(1, win_h - insets.top - insets.bottom)
            return {
                "photo": photo,
                "win_w": win_w,
                "win_h": win_h,
                "insets": insets,
                "inner_w": inner_w,
                "inner_h": inner_h,
                "bucket_pct": bucket_pct,
                "eff_scale": eff_scale,
                "capped_over_200": capped,
                "path": path,
                "theme": self.theme_name,
            }

        # Safe flat fallback if PNG asset is missing or corrupted
        base_w, base_h = _FALLBACK_INNER_SIZES_100[safe_mode]
        insets = SkinInsets(top=4, right=4, bottom=4, left=4)
        inner_w = round(base_w * eff_scale)
        inner_h = round(base_h * eff_scale)
        return {
            "photo": None,
            "win_w": inner_w + insets.left + insets.right,
            "win_h": inner_h + insets.top + insets.bottom,
            "insets": insets,
            "inner_w": inner_w,
            "inner_h": inner_h,
            "bucket_pct": bucket_pct,
            "eff_scale": eff_scale,
            "capped_over_200": capped,
            "path": path,
            "theme": self.theme_name,
        }

    def load_settings_frame(
        self,
        dpi_scale: float,
        *,
        max_height: int | None = None,
        settings_dir: Path | str | None = None,
        master: tk.Misc | None = None,
    ) -> dict[str, object]:
        """Load PhotoImage for settings.png (active theme & DPI bucket), optionally shortened without distortion."""
        import tkinter as tk_mod

        base_dir = Path(settings_dir) if settings_dir is not None else app_paths.get_settings_frames_dir()
        bucket_pct, eff_scale = select_dpi_bucket(dpi_scale)
        capped = float(dpi_scale) > (max(cfg.INPUT_FRAME_DPI_BUCKETS) / 100.0)
        candidates = (
            (base_dir / self.theme_name / str(bucket_pct) / "settings.png", bucket_pct, eff_scale),
            (base_dir / cfg.FRAME_THEME_DEFAULT / str(bucket_pct) / "settings.png", bucket_pct, eff_scale),
            (base_dir / cfg.FRAME_THEME_DEFAULT / "100" / "settings.png", 100, 1.0),
        )
        chosen_path, chosen_bucket, chosen_scale = candidates[-1]
        for path, b_pct, sc in candidates:
            if path.is_file():
                chosen_path, chosen_bucket, chosen_scale = path, b_pct, sc
                break

        cache_key = (self.theme_name, chosen_bucket, "settings")
        photo = self._photo_cache.get(cache_key)
        if photo is None and chosen_path.is_file():
            try:
                photo = tk_mod.PhotoImage(file=str(chosen_path), master=master)
                self._photo_cache[cache_key] = photo
            except tk_mod.TclError:
                photo = None

        insets = compute_wall_insets(chosen_bucket) if photo is not None else SkinInsets(4, 4, 4, 4)
        if photo is not None:
            raw_w = int(photo.width())
            raw_h = int(photo.height())
            if max_height is not None and int(max_height) < raw_h:
                stitched = stitch_vertical_frame_photo(
                    photo,
                    max(insets.top + insets.bottom + 20, int(max_height)),
                    insets.top,
                    master=master,
                )
                if stitched is not None:
                    photo = stitched
            win_w = int(photo.width())
            win_h = int(photo.height())
            return {
                "photo": photo,
                "win_w": win_w,
                "win_h": win_h,
                "insets": insets,
                "inner_w": max(1, win_w - insets.left - insets.right),
                "inner_h": max(1, win_h - insets.top - insets.bottom),
                "bucket_pct": chosen_bucket,
                "eff_scale": chosen_scale,
                "capped_over_200": capped,
                "path": chosen_path,
                "theme": self.theme_name,
            }

        inner_w = round(318 * chosen_scale)
        inner_h = round(364 * chosen_scale)
        if max_height is not None:
            inner_h = max(120, min(inner_h, int(max_height) - insets.top - insets.bottom))
        return {
            "photo": None,
            "win_w": inner_w + insets.left + insets.right,
            "win_h": inner_h + insets.top + insets.bottom,
            "insets": insets,
            "inner_w": inner_w,
            "inner_h": inner_h,
            "bucket_pct": chosen_bucket,
            "eff_scale": chosen_scale,
            "capped_over_200": capped,
            "path": chosen_path,
            "theme": self.theme_name,
        }


class ChatHistoryBuffer:
    """In-memory-only session chat history buffer (never persisted to SQLite or disk)."""

    def __init__(self, maxlen: int = cfg.CHAT_HISTORY_MAX_ITEMS) -> None:
        self._items: deque[tuple[str, str]] = deque(maxlen=max(1, int(maxlen)))

    def add(self, speaker: str, text: str) -> None:
        cleaned = str(text or "").strip()
        if not cleaned:
            return
        self._items.append((str(speaker or ""), cleaned))

    def entries(self) -> list[tuple[str, str]]:
        return list(self._items)

    def clear(self) -> None:
        self._items.clear()

    def format_text(self) -> str:
        return "\n".join(f"{spk}: {msg}" if spk else msg for spk, msg in self._items)


def load_input_borderless(config_path: Path | str | None = None) -> bool:
    """Read input_borderless flag from config.json (defaults to True)."""
    path = Path(config_path) if config_path is not None else app_paths.get_config_path()
    try:
        if not path.is_file():
            return cfg.INPUT_BORDERLESS_DEFAULT
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return cfg.INPUT_BORDERLESS_DEFAULT
        raw = data.get("input_borderless", cfg.INPUT_BORDERLESS_DEFAULT)
        return bool(raw)
    except Exception:
        return cfg.INPUT_BORDERLESS_DEFAULT


def load_frame_theme(config_path: Path | str | None = None) -> str:
    """Read frame_theme from config.json ('light' | 'night'; missing/unknown -> 'light')."""
    path = Path(config_path) if config_path is not None else app_paths.get_config_path()
    try:
        if not path.is_file():
            return cfg.FRAME_THEME_DEFAULT
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return cfg.FRAME_THEME_DEFAULT
        return normalize_frame_theme(data.get("frame_theme", cfg.FRAME_THEME_DEFAULT))
    except Exception:
        return cfg.FRAME_THEME_DEFAULT


def save_frame_theme(theme: str, config_path: Path | str | None = None) -> None:
    """Persist normalized frame_theme to config.json while preserving all other keys."""
    path = Path(config_path) if config_path is not None else app_paths.get_config_path()
    data: dict[str, object] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    data["frame_theme"] = normalize_frame_theme(theme)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
