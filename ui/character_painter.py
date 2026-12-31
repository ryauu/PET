"""Abstract CharacterPainter protocol, PebblePainter, and Pillow-backed SpritePainter (no SQL)."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from core import app_paths
from core.body_state import BodyState
from ui import climb_motion
from ui import pet_canvas
from ui import ui_config as cfg

if TYPE_CHECKING:
    import tkinter as tk

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_DIR / "config.json"

_PACK_ID_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
_TRANSPARENT_RGB = (255, 0, 254)  # Matches cfg.TRANSPARENT_KEY "#ff00fe"
_SAFE_REPLACEMENT_RGB = (255, 0, 253)


def is_pillow_available() -> bool:
    """Return True if Pillow (PIL.Image, PIL.ImageTk) is importable."""
    try:
        import PIL.Image  # noqa: F401
        import PIL.ImageTk  # noqa: F401

        return True
    except ImportError:
        return False


def _load_pillow() -> tuple[Any, Any]:
    """Soft-import Pillow only when a custom sprite is requested."""
    try:
        from PIL import Image, ImageTk
    except ImportError as exc:
        raise RuntimeError(
            "Cần cài đặt Pillow (pip install pillow) để dùng nhân vật ảnh tùy biến."
        ) from exc
    return Image, ImageTk


@runtime_checkable
class CharacterPainter(Protocol):
    """Painter interface shared by PebblePainter and SpritePainter inside PetBodyWindow."""

    def draw(
        self,
        canvas: tk.Canvas,
        state: BodyState,
        *,
        phase: int = 0,
        facing: int = 1,
        blink: bool = False,
        tilt_offset: float = 0.0,
        is_moving: bool = False,
        climb_mode: str = "idle",
        wall_side: str = "left",
        climb_effect: str = "",
        climb_progress: float = 0.0,
        fall_reason: str = "",
        slip_from_mode: str = "",
    ) -> None: ...

    def cleanup(self) -> None: ...


class PebblePainter:
    """Default procedural Tkinter Canvas painter for Pebble."""

    def draw(
        self,
        canvas: tk.Canvas,
        state: BodyState,
        *,
        phase: int = 0,
        facing: int = 1,
        blink: bool = False,
        tilt_offset: float = 0.0,
        is_moving: bool = False,
        climb_mode: str = "idle",
        wall_side: str = "left",
        climb_effect: str = "",
        climb_progress: float = 0.0,
        fall_reason: str = "",
        slip_from_mode: str = "",
    ) -> None:
        pet_canvas.render_pet_frame(
            canvas,
            state,
            phase=phase,
            facing=facing,
            blink=blink,
            tilt_offset=tilt_offset,
            is_moving=is_moving,
            climb_mode=climb_mode,
            wall_side=wall_side,
            climb_effect=climb_effect,
            climb_progress=climb_progress,
            fall_reason=fall_reason,
            slip_from_mode=slip_from_mode,
        )

    def cleanup(self) -> None:
        return None


@dataclass(frozen=True)
class CharacterPack:
    """Metadata describing an installed custom character sprite pack."""

    pack_id: str
    name: str
    root_dir: Path
    default_facing: int
    anchor_feet: tuple[float, float]
    anchor_mouth: tuple[float, float]
    allow_overlay_effects: bool
    images: dict[str, str]

    def manifest_path(self) -> Path:
        return self.root_dir / "manifest.json"

    def resolve_image_path(self, key: str = "binh_thuong") -> Path:
        rel = self.images.get(key) or self.images.get("binh_thuong", "binh_thuong.png")
        return _safe_pack_file(self.root_dir, rel)


def get_characters_dir(base_dir: Path | str | None = None) -> Path:
    """Return directory storing custom character packs."""
    if base_dir is not None:
        return Path(base_dir)
    return app_paths.get_characters_dir()


def load_character_selection(config_path: Path | str | None = None) -> str:
    """Read selected character_pack ID from config.json (defaults to 'pebble')."""
    cfg_file = Path(config_path) if config_path is not None else app_paths.get_config_path()
    try:
        raw = json.loads(cfg_file.read_text(encoding="utf-8"))
        val = str(raw.get("character_pack", cfg.CHARACTER_DEFAULT_ID)).strip()
        return val or cfg.CHARACTER_DEFAULT_ID
    except Exception:
        return cfg.CHARACTER_DEFAULT_ID


def save_character_selection(pack_id: str, config_path: Path | str | None = None) -> None:
    """Persist selected character_pack ID into config.json while preserving other keys."""
    cfg_file = Path(config_path) if config_path is not None else app_paths.get_config_path()
    data: dict[str, object] = {}
    if cfg_file.exists():
        try:
            loaded = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    data["character_pack"] = str(pack_id).strip() or cfg.CHARACTER_DEFAULT_ID
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sanitize_pack_id(raw: str) -> str:
    """Normalize arbitrary display name into a safe filesystem folder ID (never 'pebble')."""
    decomposed = unicodedata.normalize("NFKD", raw.replace("Đ", "D").replace("đ", "d"))
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9_-]+", "_", ascii_only.lower()).strip("_-")
    if not slug or slug == cfg.CHARACTER_DEFAULT_ID:
        slug = "sprite"
    slug = slug[:40]
    if not _PACK_ID_RE.match(slug):
        return "sprite"
    return slug


def _clamp_anchor(pt: tuple[float, float]) -> tuple[float, float]:
    u = round(min(0.95, max(0.05, float(pt[0]))), 3)
    v = round(min(0.95, max(0.05, float(pt[1]))), 3)
    return (u, v)


def _safe_pack_file(pack_dir: Path, rel_name: str) -> Path:
    if not rel_name or "\\" in rel_name or "/" in rel_name or ".." in rel_name:
        raise ValueError(f"Tên file ảnh không hợp lệ: {rel_name!r}")
    root_resolved = pack_dir.resolve()
    target = (root_resolved / rel_name).resolve()
    if not target.is_relative_to(root_resolved):
        raise ValueError(f"Đường dẫn ảnh thoát khỏi thư mục gói: {rel_name!r}")
    return target


def _write_manifest(pack: CharacterPack) -> None:
    payload = {
        "schema_version": 1,
        "name": pack.name,
        "default_facing": -1 if pack.default_facing < 0 else 1,
        "anchor_feet": [pack.anchor_feet[0], pack.anchor_feet[1]],
        "anchor_mouth": [pack.anchor_mouth[0], pack.anchor_mouth[1]],
        "allow_overlay_effects": bool(pack.allow_overlay_effects),
        "images": dict(pack.images),
    }
    pack.root_dir.mkdir(parents=True, exist_ok=True)
    pack.manifest_path().write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _apply_hard_alpha_and_key_guard(img: Any, *, alpha_threshold: int) -> Any:
    """Enforce hard alpha edge and shift opaque #ff00fe pixels using Pillow C ops."""
    Image, _ = _load_pillow()
    rgba = img if img.mode == "RGBA" else img.convert("RGBA")
    hard_a = rgba.getchannel("A").point(lambda px: 255 if px >= alpha_threshold else 0)
    rgb = rgba.convert("RGB")
    rgb_bytes = rgb.tobytes()
    if b"\xff\x00\xfe" in rgb_bytes:
        buf = bytearray(rgb_bytes)
        tr, tg, tb = _TRANSPARENT_RGB
        sr, sg, sb = _SAFE_REPLACEMENT_RGB
        for i in range(0, len(buf), 3):
            if buf[i] == tr and buf[i + 1] == tg and buf[i + 2] == tb:
                buf[i] = sr
                buf[i + 1] = sg
                buf[i + 2] = sb
        rgb = Image.frombytes("RGB", rgba.size, bytes(buf))
    opaque = rgb.convert("RGBA")
    opaque.putalpha(hard_a)
    zero = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    return Image.composite(opaque, zero, hard_a)


def normalize_rgba_image(
    img: Any,
    *,
    max_dim: int = cfg.CHARACTER_MAX_IMPORT_DIM,
    alpha_threshold: int = cfg.CHARACTER_ALPHA_THRESHOLD,
) -> Any:
    """Convert to RGBA, downscale preserving ratio, harden alpha, and guard TRANSPARENT_KEY."""
    Image, _ = _load_pillow()
    rgba = img.convert("RGBA")
    w, h = rgba.size
    if max(w, h) > max_dim and max_dim > 0:
        ratio = float(max_dim) / float(max(w, h))
        new_w = max(1, round(w * ratio))
        new_h = max(1, round(h * ratio))
        rgba = rgba.resize((new_w, new_h), Image.Resampling.LANCZOS)
    return _apply_hard_alpha_and_key_guard(rgba, alpha_threshold=alpha_threshold)


def import_single_sprite(
    src_image_path: Path | str,
    *,
    name: str | None = None,
    default_facing: int = -1,
    characters_dir: Path | str | None = None,
) -> CharacterPack:
    """Validate, normalize, and import one PNG/image file as a custom character pack."""
    Image, _ = _load_pillow()
    src = Path(src_image_path)
    if not src.exists() or not src.is_file():
        raise ValueError("Không tìm thấy file ảnh đã chọn.")

    max_bytes = int(cfg.CHARACTER_MAX_FILE_MB * 1024 * 1024)
    if src.stat().st_size > max_bytes:
        raise ValueError(f"Ảnh vượt quá giới hạn dung lượng {cfg.CHARACTER_MAX_FILE_MB:g} MB.")

    Image.MAX_IMAGE_PIXELS = cfg.CHARACTER_MAX_PIXELS
    try:
        with Image.open(src) as probe:
            probe.verify()
        with Image.open(src) as opened:
            w, h = opened.size
            if w <= 0 or h <= 0:
                raise ValueError("Kích thước ảnh không hợp lệ.")
            if w > cfg.CHARACTER_MAX_SRC_DIM or h > cfg.CHARACTER_MAX_SRC_DIM:
                raise ValueError(
                    f"Độ phân giải ảnh ({w}x{h}) vượt giới hạn {cfg.CHARACTER_MAX_SRC_DIM}x{cfg.CHARACTER_MAX_SRC_DIM}."
                )
            normalized = normalize_rgba_image(opened)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"File ảnh lỗi hoặc không đọc được: {exc}") from exc

    display_name = (name or src.stem).strip() or "Nhân vật mới"
    root = get_characters_dir(characters_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    base_id = sanitize_pack_id(display_name)
    pack_id = base_id
    counter = 2
    while (root / pack_id).exists():
        suffix = f"_{counter}"
        pack_id = f"{base_id[: 40 - len(suffix)]}{suffix}"
        counter += 1

    pack_dir = (root / pack_id).resolve()
    if not pack_dir.is_relative_to(root):
        raise ValueError("Không thể tạo thư mục gói nhân vật hợp lệ.")
    pack_dir.mkdir(parents=True, exist_ok=True)

    target_img = pack_dir / "binh_thuong.png"
    normalized.save(target_img, format="PNG")
    normalized.close()

    pack = CharacterPack(
        pack_id=pack_id,
        name=display_name,
        root_dir=pack_dir,
        default_facing=-1 if default_facing < 0 else 1,
        anchor_feet=_clamp_anchor(cfg.CHARACTER_DEFAULT_ANCHOR_FEET),
        anchor_mouth=_clamp_anchor(cfg.CHARACTER_DEFAULT_ANCHOR_MOUTH),
        allow_overlay_effects=True,
        images={"binh_thuong": "binh_thuong.png"},
    )
    _write_manifest(pack)
    return pack


def load_character_pack(pack_id: str, *, characters_dir: Path | str | None = None) -> CharacterPack:
    """Load and validate an installed character pack from characters/<pack_id>/."""
    pid = str(pack_id).strip()
    if not _PACK_ID_RE.match(pid) or pid == cfg.CHARACTER_DEFAULT_ID:
        raise ValueError(f"Mã nhân vật không hợp lệ: {pack_id!r}")
    root = get_characters_dir(characters_dir).resolve()
    pack_dir = (root / pid).resolve()
    if not pack_dir.is_relative_to(root) or not pack_dir.is_dir():
        raise ValueError(f"Không tìm thấy gói nhân vật: {pid!r}")

    manifest_file = pack_dir / "manifest.json"
    if not manifest_file.exists():
        raise ValueError(f"Thiếu manifest.json trong gói {pid!r}")
    raw = json.loads(manifest_file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("manifest.json không hợp lệ.")

    images_raw = raw.get("images")
    if not isinstance(images_raw, dict) or "binh_thuong" not in images_raw:
        raise ValueError("manifest.json thiếu ảnh bắt buộc 'binh_thuong'.")
    images: dict[str, str] = {}
    for k, v in images_raw.items():
        rel = str(v)
        img_path = _safe_pack_file(pack_dir, rel)
        if not img_path.exists():
            raise ValueError(f"Thiếu file ảnh {rel!r} trong gói {pid!r}")
        images[str(k)] = rel

    af_raw = raw.get("anchor_feet", list(cfg.CHARACTER_DEFAULT_ANCHOR_FEET))
    am_raw = raw.get("anchor_mouth", list(cfg.CHARACTER_DEFAULT_ANCHOR_MOUTH))
    anchor_feet = _clamp_anchor((float(af_raw[0]), float(af_raw[1])))
    anchor_mouth = _clamp_anchor((float(am_raw[0]), float(am_raw[1])))
    default_facing = -1 if int(raw.get("default_facing", -1)) < 0 else 1

    return CharacterPack(
        pack_id=pid,
        name=str(raw.get("name", pid)).strip() or pid,
        root_dir=pack_dir,
        default_facing=default_facing,
        anchor_feet=anchor_feet,
        anchor_mouth=anchor_mouth,
        allow_overlay_effects=bool(raw.get("allow_overlay_effects", True)),
        images=images,
    )


def update_pack_metadata(
    pack_id: str,
    *,
    anchor_feet: tuple[float, float] | None = None,
    anchor_mouth: tuple[float, float] | None = None,
    default_facing: int | None = None,
    characters_dir: Path | str | None = None,
) -> CharacterPack:
    """Persist edited anchors or default_facing in manifest.json."""
    pack = load_character_pack(pack_id, characters_dir=characters_dir)
    updated_pack = CharacterPack(
        pack_id=pack.pack_id,
        name=pack.name,
        root_dir=pack.root_dir,
        default_facing=pack.default_facing if default_facing is None else (-1 if default_facing < 0 else 1),
        anchor_feet=pack.anchor_feet if anchor_feet is None else _clamp_anchor(anchor_feet),
        anchor_mouth=pack.anchor_mouth if anchor_mouth is None else _clamp_anchor(anchor_mouth),
        allow_overlay_effects=pack.allow_overlay_effects,
        images=dict(pack.images),
    )
    _write_manifest(updated_pack)
    return updated_pack


def list_character_packs(*, characters_dir: Path | str | None = None) -> list[CharacterPack]:
    """Return all valid custom character packs sorted by pack_id."""
    root = get_characters_dir(characters_dir)
    if not root.is_dir():
        return []
    packs: list[CharacterPack] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        try:
            packs.append(load_character_pack(child.name, characters_dir=root))
        except Exception:
            continue
    return packs


def _quantize(val: float, step: float) -> float:
    if step <= 0.0:
        return val
    return round(val / step) * step


def compute_sprite_motion(
    state: BodyState,
    *,
    phase: int,
    facing: int,
    tilt_offset: float,
    is_moving: bool,
    default_facing: int = -1,
    canvas_size: int = cfg.PET_BASE_SIZE,
) -> dict[str, object]:
    """Compute pure sprite motion parameters (squash, quantized tilt, hop, shadow, shake, mirror)."""
    scale = float(canvas_size) / float(cfg.PET_BASE_SIZE)
    tf = pet_canvas.compute_posture_transform(
        state.posture,
        phase=phase,
        facing=facing,
        tilt_offset=tilt_offset,
    )
    dx = float(tf["dx"]) * scale
    dy = float(tf["dy"]) * scale
    tilt_deg = math.degrees(float(tf["tilt_rad"]))
    squish_y = float(tf["squish_y"])
    mirror = (1 if facing >= 0 else -1) != (1 if default_facing >= 0 else -1)

    walk_active = is_moving and (state.posture not in ("cower", "turned_away"))
    shadow_scale = 0.0
    if walk_active:
        stride_phase = (int(phase) // max(1, cfg.WALK_FRAMES_PER_PHASE)) % 4
        if stride_phase in (0, 2):
            dy -= cfg.CHARACTER_WALK_HOP_PX * scale
            squish_y *= cfg.CHARACTER_WALK_AIR_SQUISH
            tilt_deg += 3.0 if stride_phase == 0 else -3.0
            shadow_scale = 0.78
        else:
            squish_y *= cfg.CHARACTER_WALK_LAND_SQUISH
            shadow_scale = 1.05

    if state.eyes == "wide_shaky":
        dx += (2.0 if (phase % 2 == 0) else -2.0) * scale
        dy += (-1.0 if ((phase // 2) % 2 == 0) else 1.0) * scale

    q_angle = _quantize(tilt_deg, cfg.CHARACTER_ANGLE_STEP_DEG)
    q_squish = max(0.70, min(1.30, _quantize(squish_y, cfg.CHARACTER_SQUISH_STEP)))
    return {
        "dx": dx,
        "dy": dy,
        "angle_deg": q_angle,
        "squish_y": q_squish,
        "mirror": mirror,
        "shadow_scale": shadow_scale,
    }


def _draw_shared_overlays(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    pack: CharacterPack,
    canvas_size: int,
    dx: float,
    dy: float,
    mirror: bool,
) -> None:
    """Draw reusable Canvas effects (sparkle, ?, tear) over any sprite."""
    size = float(canvas_size)
    scale = size / float(cfg.PET_BASE_SIZE)
    stroke_w = max(2, round(2.5 * scale))

    if state.expression == "excited":
        for su, sv, sr in ((0.80, 0.16, 0.036), (0.87, 0.27, 0.024)):
            cx = su * size + dx * 0.3
            cy = sv * size + dy * 0.3
            r = sr * size
            canvas.create_line(cx - r, cy, cx + r, cy, fill=cfg.COLOR_SPARKLE, width=stroke_w)
            canvas.create_line(cx, cy - r, cx, cy + r, fill=cfg.COLOR_SPARKLE, width=stroke_w)
    elif state.expression == "curious":
        pts = [
            ((0.78 * size) + dx * 0.2, (0.11 * size) + dy * 0.2),
            ((0.81 * size) + dx * 0.2, (0.08 * size) + dy * 0.2),
            ((0.84 * size) + dx * 0.2, (0.11 * size) + dy * 0.2),
            ((0.81 * size) + dx * 0.2, (0.14 * size) + dy * 0.2),
            ((0.81 * size) + dx * 0.2, (0.165 * size) + dy * 0.2),
        ]
        flat: list[float] = []
        for px, py in pts:
            flat.extend((px, py))
        canvas.create_line(flat, fill=cfg.COLOR_OUTLINE, width=stroke_w)
        r = max(2.0, 2.0 * scale)
        qx = 0.81 * size + dx * 0.2
        qy = 0.195 * size + dy * 0.2
        canvas.create_oval(qx - r, qy - r, qx + r, qy + r, fill=cfg.COLOR_OUTLINE, outline="")

    if state.eyes == "teary":
        pad = size * cfg.PET_PADDING_RATIO
        inner = size - 2.0 * pad
        au, av = pack.anchor_mouth
        if mirror:
            au = 1.0 - au
        tx = pad + au * inner + (-22.0 if mirror else 22.0) * scale + dx
        ty = pad + min(0.85, av + 0.04) * inner + dy
        tr = 5.0 * scale
        canvas.create_polygon(
            tx,
            ty - tr * 1.4,
            tx - tr,
            ty + tr * 0.6,
            tx,
            ty + tr * 1.5,
            tx + tr,
            ty + tr * 0.6,
            fill=cfg.COLOR_TEAR,
            outline=cfg.COLOR_OUTLINE,
            width=max(1, round(scale)),
        )


def _draw_climb_effect_overlays(
    canvas: tk.Canvas,
    *,
    effect: str,
    progress: float,
    phase: int,
    pack: CharacterPack,
    canvas_size: int,
    wall_side: str,
    has_curious_motif: bool = False,
    dust_scale: float = 1.0,
    fall_mark: str = "bang",
    recover_subphase: str = "react",
    sub_progress: float = 0.0,
) -> None:
    """Draw reusable Canvas slip/land/recover overlays over any sprite strictly inside bounds."""
    s = float(canvas_size)
    scale = s / float(cfg.PET_BASE_SIZE)
    line_w = max(2, round(2.2 * scale))
    thin_w = max(1, round(1.5 * scale))
    p = max(0.0, min(1.0, float(progress)))

    def _cl(val: float, margin: float = 2.0) -> float:
        return max(margin, min(max(margin, s - margin), val))

    if effect == "slip":
        shift = 0.015 if ((phase // 2) % 2 == 0) else -0.015
        for u, v0, v1 in ((0.30, 0.04, 0.14), (0.50, 0.02, 0.12), (0.70, 0.05, 0.15)):
            x = _cl((u + shift) * s)
            canvas.create_line(x, _cl(v0 * s), x, _cl(v1 * s), fill=cfg.COLOR_MOTION_LINE, width=line_w)
        if fall_mark == "bang":
            ex = _cl(0.84 * s)
            canvas.create_line(ex, _cl(0.08 * s), ex, _cl(0.16 * s), fill=cfg.COLOR_OUTLINE, width=line_w)
            r = max(2.0, 2.0 * scale)
            ey = _cl(0.20 * s, margin=r + 2.0)
            canvas.create_oval(ex - r, ey - r, ex + r, ey + r, fill=cfg.COLOR_OUTLINE, outline="")
        elif fall_mark == "sparkle":
            for su, sv, sr in ((0.80, 0.09, 0.028), (0.89, 0.18, 0.022)):
                r = sr * s
                cx = _cl(su * s, margin=r + 2.0)
                cy = _cl(sv * s, margin=r + 2.0)
                canvas.create_line(cx - r, cy, cx + r, cy, fill=cfg.COLOR_SPARKLE, width=line_w)
                canvas.create_line(cx, cy - r, cx, cy + r, fill=cfg.COLOR_SPARKLE, width=line_w)
        elif fall_mark == "question" and not has_curious_motif:
            qu = 0.85
            pts = [
                _cl((qu - 0.022) * s), _cl(0.09 * s),
                _cl(qu * s), _cl(0.065 * s),
                _cl((qu + 0.022) * s), _cl(0.09 * s),
                _cl(qu * s), _cl(0.115 * s),
                _cl(qu * s), _cl(0.135 * s),
            ]
            canvas.create_line(pts, fill=cfg.COLOR_OUTLINE, width=line_w)
            r = max(2.0, 1.8 * scale)
            canvas.create_oval(qu * s - r, 0.16 * s - r, qu * s + r, 0.16 * s + r, fill=cfg.COLOR_OUTLINE, outline="")
    elif effect == "land":
        pad = s * cfg.PET_PADDING_RATIO
        inner = max(16.0, s - 2.0 * pad)
        base_y = pad + pack.anchor_feet[1] * inner
        spread = (0.14 + 0.16 * p) * s
        r = max(2.5, (11.0 * dust_scale * (1.0 - 0.65 * p)) * scale)
        ry = max(2.0, r * 0.62)
        cy = _cl(base_y - ry, margin=ry + 2.0)
        for sign in (-1.0, 1.0):
            cx = _cl(0.50 * s + sign * spread, margin=r + 2.0)
            canvas.create_oval(
                cx - r,
                cy - ry,
                cx + r,
                cy + ry,
                fill=cfg.COLOR_DUST_FILL,
                outline=cfg.COLOR_DUST_OUTLINE,
                width=thin_w,
            )
    elif effect.startswith("recover_") and recover_subphase == "down":
        r = max(2.0, (4.0 * dust_scale * (1.0 - 0.5 * sub_progress)) * scale)
        for sign, v_pos in ((-1.0, 0.86), (1.0, 0.88)):
            cx = _cl(0.50 * s + sign * (0.26 + 0.06 * sub_progress) * s, margin=r + 2.0)
            cy = _cl(v_pos * s, margin=r + 2.0)
            canvas.create_oval(
                cx - r, cy - r * 0.7, cx + r, cy + r * 0.7,
                fill=cfg.COLOR_DUST_FILL, outline=cfg.COLOR_DUST_OUTLINE, width=thin_w,
            )
    elif effect.startswith("recover_") and recover_subphase == "get_up":
        return
    elif effect == "recover_laugh_bounce":
        for su, sv, sr in ((0.22, 0.16, 0.032), (0.78, 0.14, 0.038)):
            r = sr * s
            cx = _cl(su * s, margin=r + 2.0)
            cy = _cl(sv * s, margin=r + 2.0)
            canvas.create_line(cx - r, cy, cx + r, cy, fill=cfg.COLOR_SPARKLE, width=line_w)
            canvas.create_line(cx, cy - r, cx, cy + r, fill=cfg.COLOR_SPARKLE, width=line_w)
    elif effect == "recover_look_up":
        if has_curious_motif:
            return
        qu = 0.22 if wall_side == "left" else 0.78
        pts = [
            _cl((qu - 0.025) * s), _cl(0.11 * s),
            _cl(qu * s), _cl(0.08 * s),
            _cl((qu + 0.025) * s), _cl(0.11 * s),
            _cl(qu * s), _cl(0.14 * s),
            _cl(qu * s), _cl(0.165 * s),
        ]
        canvas.create_line(pts, fill=cfg.COLOR_OUTLINE, width=line_w)
        r = max(2.0, 2.0 * scale)
        qx = _cl(qu * s, margin=r + 2.0)
        qy = _cl(0.195 * s, margin=r + 2.0)
        canvas.create_oval(qx - r, qy - r, qx + r, qy + r, fill=cfg.COLOR_OUTLINE, outline="")
    elif effect == "recover_brush_off":
        pad = s * cfg.PET_PADDING_RATIO
        inner = max(16.0, s - 2.0 * pad)
        base_y = pad + pack.anchor_feet[1] * inner
        drift = (0.04 + 0.10 * sub_progress) * s
        r = max(2.0, 3.2 * (1.0 - 0.4 * sub_progress) * scale)
        for sign, dy_off in ((-1.0, -6.0), (1.0, -3.0)):
            cx = _cl(0.50 * s + sign * (0.20 * s + drift), margin=r + 2.0)
            cy = _cl(base_y + dy_off * scale, margin=r + 2.0)
            canvas.create_oval(
                cx - r,
                cy - r,
                cx + r,
                cy + r,
                fill=cfg.COLOR_DUST_FILL,
                outline=cfg.COLOR_DUST_OUTLINE,
                width=thin_w,
            )


class SpritePainter:
    """Pillow-backed sprite painter with LRU PhotoImage cache and common motion/overlays."""

    def __init__(self, pack: CharacterPack, *, cache_size: int = cfg.CHARACTER_CACHE_SIZE) -> None:
        Image, _ = _load_pillow()
        self.pack = pack
        self._cache_size = max(1, int(cache_size))
        self._cache_evictions: int = 0
        self._cache: OrderedDict[tuple[object, ...], Any] = OrderedDict()
        self._current_photo: Any = None
        img_path = pack.resolve_image_path("binh_thuong")
        with Image.open(img_path) as opened:
            self._base_images: dict[str, Any] = {"binh_thuong": opened.convert("RGBA").copy()}
        self._fitted_cache: dict[tuple[str, int], Any] = {}

    def clear_cache(self) -> None:
        """Drop cached PhotoImage and fitted PIL surfaces (e.g., after live pet resize)."""
        self._cache.clear()
        self._fitted_cache.clear()
        self._current_photo = None

    def _get_transformed_photo(
        self,
        *,
        image_key: str,
        canvas_size: int,
        mirror: bool,
        squish_y: float,
        angle_deg: float,
    ) -> Any:
        cache_key = (image_key, int(canvas_size), bool(mirror), round(squish_y, 2), round(angle_deg, 1))
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._cache.move_to_end(cache_key)
            return cached

        Image, ImageTk = _load_pillow()
        src = self._base_images.get(image_key) or self._base_images["binh_thuong"]
        pad = canvas_size * cfg.PET_PADDING_RATIO
        inner = max(16, round(canvas_size - 2.0 * pad))

        fit_key = (image_key, int(canvas_size))
        fitted = self._fitted_cache.get(fit_key)
        if fitted is None:
            sw, sh = src.size
            fit_ratio = float(inner) / float(max(sw, sh))
            base_w = max(1, round(sw * fit_ratio))
            base_h = max(1, round(sh * fit_ratio))
            fitted = src.resize((base_w, base_h), Image.Resampling.LANCZOS)
            self._fitted_cache[fit_key] = fitted
        base_w, base_h = fitted.size
        work = fitted.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if mirror else fitted

        stretch_x = 1.0 / math.sqrt(max(0.5, squish_y))
        sq_w = max(1, round(base_w * stretch_x))
        sq_h = max(1, round(base_h * squish_y))
        work = (
            fitted
            if (sq_w == base_w and sq_h == base_h and not mirror)
            else work.resize((sq_w, sq_h), Image.Resampling.NEAREST)
        )

        center_pivot = abs(angle_deg) >= 45.0
        au, av = self.pack.anchor_feet
        if mirror:
            au = 1.0 - au
        target_fx = round(canvas_size * 0.5)
        target_fy = round(canvas_size * 0.5) if center_pivot else round(pad + av * inner)
        paste_x = round(target_fx - sq_w * 0.5) if center_pivot else round(target_fx - au * sq_w)
        paste_y = round(target_fy - sq_h * 0.5) if center_pivot else round(target_fy - av * sq_h)

        stage = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        stage.alpha_composite(work, dest=(paste_x, paste_y))
        if abs(angle_deg) >= 0.5:
            # NEAREST preserves hard 0/255 alpha & key guard from import without costly post-pass.
            stage = stage.rotate(
                -angle_deg,
                resample=Image.Resampling.NEAREST,
                center=(target_fx, target_fy),
            )
        photo = ImageTk.PhotoImage(stage)

        self._cache[cache_key] = photo
        self._cache.move_to_end(cache_key)
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
            self._cache_evictions += 1
        return photo

    def prebuild_rotation_cache(
        self,
        canvas_size: int,
        *,
        mirror: bool = False,
        step_deg: float = cfg.CLIMB_ANGLE_STEP_DEG,
        image_key: str = "binh_thuong",
    ) -> int:
        """Pre-build 23 NEAREST-rotated angles (-20..+20 step 2 deg + -90/+90) for climb/hang."""
        step = max(1.0, float(step_deg))
        angles: list[float] = []
        ang = -20.0
        while ang <= 20.0 + 1e-6:
            angles.append(round(ang, 1))
            ang += step
        angles.extend((-90.0, 90.0))
        if self._cache_size < len(angles):
            self._cache_size = len(angles)
        for a in angles:
            self._get_transformed_photo(
                image_key=image_key,
                canvas_size=int(canvas_size),
                mirror=mirror,
                squish_y=1.0,
                angle_deg=a,
            )
        return len(angles)

    def draw(
        self,
        canvas: tk.Canvas,
        state: BodyState,
        *,
        phase: int = 0,
        facing: int = 1,
        blink: bool = False,
        tilt_offset: float = 0.0,
        is_moving: bool = False,
        climb_mode: str = "idle",
        wall_side: str = "left",
        climb_effect: str = "",
        climb_progress: float = 0.0,
        fall_reason: str = "",
        slip_from_mode: str = "",
    ) -> None:
        _ = blink
        _ = slip_from_mode
        canvas.delete("all")
        canvas_size = pet_canvas._read_canvas_size(canvas)
        scale = float(canvas_size) / float(cfg.PET_BASE_SIZE)
        profile = pet_canvas.compute_fall_visual_profile(state)
        recover_subphase = "react"
        recover_sub_p = 0.0
        if climb_effect.startswith("recover_"):
            recover_subphase, recover_sub_p = climb_motion.get_recover_subphase(climb_progress)
        use_facing = fall_reason in ("drop", "floor_drop")
        overlay_wall_side = wall_side

        if climb_mode in ("climb_up", "climb_down"):
            climb_rot, eff_facing = climb_motion.compute_climb_pose(climb_mode, wall_side)
            mirror = (1 if eff_facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            stride_phase = (int(phase) // max(1, cfg.WALK_FRAMES_PER_PHASE)) % 4
            dx = (
                -3.0 * scale
                if (wall_side == "left" and stride_phase in (0, 2))
                else (3.0 * scale if (wall_side == "right" and stride_phase in (0, 2)) else 0.0)
            )
            dy = (-2.0 if stride_phase in (0, 2) else 2.0) * scale
            angle_deg = climb_rot
            squish_y = _quantize(
                cfg.CHARACTER_WALK_AIR_SQUISH if stride_phase in (0, 2) else cfg.CHARACTER_WALK_LAND_SQUISH,
                cfg.CHARACTER_SQUISH_STEP,
            )
            shadow_scale = 0.0
        elif climb_effect == "slip":
            sign = 1.0 if ((phase // 2) % 2 == 0) else -1.0
            dx = (3.0 if (phase % 2 == 0) else -3.0) * scale if bool(profile.get("fall_shake", False)) else 0.0
            dy = 0.0
            angle_deg = _quantize(sign * float(profile["fall_tilt"]), cfg.CLIMB_ANGLE_STEP_DEG)  # type: ignore[arg-type]
            squish_y = 1.0
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect == "land":
            dx = 0.0
            squish_y = _quantize(
                pet_canvas._land_squish_for_progress(climb_progress),
                cfg.CHARACTER_SQUISH_STEP,
            )
            dy = (1.0 - squish_y) * 18.0 * scale
            angle_deg = 0.0
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect.startswith("recover_") and recover_subphase == "down":
            dx = (
                (2.5 if (phase % 2 == 0) else -2.5) * scale
                if state.primary in ("so_set", "doi")
                else 0.0
            )
            dy = 0.0
            dir_sign = (1.0 if facing >= 0 else -1.0) if use_facing else (1.0 if wall_side == "left" else -1.0)
            angle_deg = _quantize(
                float(profile["down_angle"]) * dir_sign,  # type: ignore[arg-type]
                cfg.CLIMB_ANGLE_STEP_DEG,
            )
            squish_y = _quantize(0.84 if state.primary == "so_set" else 0.94, cfg.CHARACTER_SQUISH_STEP)
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect.startswith("recover_") and recover_subphase == "get_up":
            steps: tuple[float, ...] = profile["getup_steps"]  # type: ignore[assignment]
            dx = 0.0
            dy = 0.0
            dir_sign = (1.0 if facing >= 0 else -1.0) if use_facing else (1.0 if wall_side == "left" else -1.0)
            angle_deg = _quantize(
                pet_canvas._step_angle_from_progress(steps, recover_sub_p) * dir_sign,
                cfg.CLIMB_ANGLE_STEP_DEG,
            )
            squish_y = _quantize(0.94 if recover_sub_p < 0.5 else 1.02, cfg.CHARACTER_SQUISH_STEP)
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect == "recover_laugh_bounce":
            hop_px = -11.0 if state.primary == "phan_khich" else -8.0
            beat = int(round(recover_sub_p * 7.0)) % 4
            dx = 0.0
            dy = hop_px * scale if beat in (0, 2) else 0.0
            squish_y = _quantize(1.04 if beat in (0, 2) else 0.94, cfg.CHARACTER_SQUISH_STEP)
            angle_deg = 0.0
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.78 if beat in (0, 2) else 1.05
        elif climb_effect == "recover_look_up":
            if use_facing:
                eff_facing = 1 if facing >= 0 else -1
                tilt_raw = (12.0 if eff_facing > 0 else -12.0) * (1.0 if (phase // 4) % 2 == 0 else 0.75)
                overlay_wall_side = "left" if eff_facing < 0 else "right"
            else:
                eff_facing = -1 if wall_side == "left" else 1
                tilt_raw = (-12.0 if wall_side == "left" else 12.0) * (1.0 if (phase // 4) % 2 == 0 else 0.75)
            dx = 0.0
            dy = 0.0
            angle_deg = _quantize(tilt_raw, cfg.CLIMB_ANGLE_STEP_DEG)
            squish_y = 1.0
            mirror = (1 if eff_facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect == "recover_sulk_recover":
            eff_facing = (1 if facing >= 0 else -1) if use_facing else (1 if wall_side == "left" else -1)
            dx = 0.0
            dy = 0.0
            angle_deg = -8.0 if eff_facing > 0 else 8.0
            squish_y = 1.0
            mirror = (1 if eff_facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect == "recover_cower_recover":
            dx = (2.0 if (phase % 2 == 0) else -2.0) * scale
            dy = 0.0
            angle_deg = 0.0
            squish_y = _quantize(0.86, cfg.CHARACTER_SQUISH_STEP)
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect == "recover_tired_recover":
            dx = 0.0
            dy = 4.0 * scale
            angle_deg = 0.0
            squish_y = _quantize(0.90, cfg.CHARACTER_SQUISH_STEP)
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect == "recover_sit_quiet":
            dx = 0.0
            dy = 3.0 * scale
            angle_deg = 0.0
            squish_y = _quantize(0.92, cfg.CHARACTER_SQUISH_STEP)
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        elif climb_effect == "recover_brush_off":
            even = int(round(recover_sub_p * 10.0)) % 2 == 0
            dx = (4.0 if even else -4.0) * scale
            dy = 0.0
            angle_deg = 4.0 if even else -4.0
            squish_y = 1.0
            mirror = (1 if facing >= 0 else -1) != (1 if self.pack.default_facing >= 0 else -1)
            shadow_scale = 0.0
        else:
            motion = compute_sprite_motion(
                state,
                phase=phase,
                facing=facing,
                tilt_offset=tilt_offset,
                is_moving=is_moving,
                default_facing=self.pack.default_facing,
                canvas_size=canvas_size,
            )
            dx = float(motion["dx"])  # type: ignore[arg-type]
            dy = float(motion["dy"])  # type: ignore[arg-type]
            angle_deg = float(motion["angle_deg"])  # type: ignore[arg-type]
            squish_y = float(motion["squish_y"])  # type: ignore[arg-type]
            mirror = bool(motion["mirror"])
            shadow_scale = float(motion["shadow_scale"])  # type: ignore[arg-type]

        if state.aura == "warm_calm":
            outline_w = max(2, round(canvas_size / 66.0))
            m = canvas_size * 0.05
            canvas.create_oval(
                m,
                m,
                canvas_size - m,
                canvas_size - m,
                fill="",
                outline=cfg.COLOR_AURA_WARM,
                width=outline_w,
                dash=(6, 4),
            )

        if shadow_scale > 0.0:
            pad = canvas_size * cfg.PET_PADDING_RATIO
            inner = max(16.0, canvas_size - 2.0 * pad)
            sy = min(canvas_size - 5.0, pad + self.pack.anchor_feet[1] * inner)
            rx = inner * 0.24 * shadow_scale
            ry = max(3.0, inner * 0.038 * shadow_scale)
            cx = canvas_size * 0.5 + dx
            canvas.create_oval(
                cx - rx,
                sy - ry,
                cx + rx,
                sy + ry,
                fill=cfg.CHARACTER_SHADOW_COLOR,
                outline="",
            )

        photo = self._get_transformed_photo(
            image_key="binh_thuong",
            canvas_size=canvas_size,
            mirror=mirror,
            squish_y=squish_y,
            angle_deg=angle_deg,
        )
        self._current_photo = photo
        canvas.create_image(canvas_size * 0.5 + dx, canvas_size * 0.5 + dy, image=photo)

        if self.pack.allow_overlay_effects:
            _draw_shared_overlays(
                canvas,
                state,
                pack=self.pack,
                canvas_size=canvas_size,
                dx=dx,
                dy=dy,
                mirror=mirror,
            )
            if climb_effect:
                _draw_climb_effect_overlays(
                    canvas,
                    effect=climb_effect,
                    progress=climb_progress,
                    phase=phase,
                    pack=self.pack,
                    canvas_size=canvas_size,
                    wall_side=overlay_wall_side,
                    has_curious_motif=(state.expression == "curious"),
                    dust_scale=float(profile["dust_scale"]),  # type: ignore[arg-type]
                    fall_mark=str(profile["fall_mark"]),
                    recover_subphase=recover_subphase,
                    sub_progress=recover_sub_p,
                )

    def cleanup(self) -> None:
        self._cache.clear()
        self._current_photo = None
        for im in self._fitted_cache.values():
            try:
                im.close()
            except Exception:
                pass
        self._fitted_cache.clear()
        for im in self._base_images.values():
            try:
                im.close()
            except Exception:
                pass
        self._base_images.clear()


def build_painter(
    pack_id: str,
    *,
    characters_dir: Path | str | None = None,
) -> tuple[CharacterPainter, str]:
    """Build painter for pack_id; gracefully fall back to PebblePainter on default/missing/error."""
    pid = str(pack_id or cfg.CHARACTER_DEFAULT_ID).strip()
    if pid == cfg.CHARACTER_DEFAULT_ID or not is_pillow_available():
        return PebblePainter(), cfg.CHARACTER_DEFAULT_ID
    try:
        pack = load_character_pack(pid, characters_dir=characters_dir)
        return SpritePainter(pack), pack.pack_id
    except Exception:
        return PebblePainter(), cfg.CHARACTER_DEFAULT_ID
