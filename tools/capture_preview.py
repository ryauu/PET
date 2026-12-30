"""Stdlib-only Tkinter Canvas preview & 4x4 expression grid tool (no SQL)."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import struct
import sys
import time
import tkinter as tk
import zlib
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from core.body_state import BodyState  # noqa: E402
from mind import expressions  # noqa: E402
from ui import pet_canvas  # noqa: E402
from ui import ui_config as cfg  # noqa: E402

CELL_SPEC_4X4: list[tuple[str, str, tuple[str, ...]]] = [
    ("binh_thuong", "binh_thuong", ()),
    ("vui", "vui", ()),
    ("to_mo", "to_mo", ()),
    ("hanh_dien", "hanh_dien", ()),
    ("phan_khich", "phan_khich", ()),
    ("buon", "buon", ()),
    ("tui", "tui", ()),
    ("doi", "doi", ()),
    ("so_set", "so_set", ()),
    ("+met", "binh_thuong", ("met",)),
    ("+canh_giac", "binh_thuong", ("canh_giac",)),
    ("+dang_nguoi", "binh_thuong", ("dang_nguoi",)),
    ("+yen_tam", "binh_thuong", ("yen_tam",)),
]


def write_png(path: Path, width: int, height: int, rgb_rows: list[bytes]) -> None:
    """Write an RGB 8-bit PNG using stdlib struct + zlib."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    raw = b"".join(b"\x00" + row for row in rgb_rows)
    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw, level=6)
    png_bytes = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_bytes)


def write_apng(
    path: Path,
    width: int,
    height: int,
    frames_rgb: list[list[bytes]],
    *,
    delay_ms: int,
) -> None:
    """Write a looping 8-bit RGB APNG using stdlib struct + zlib (num_plays=0)."""
    if not frames_rgb:
        raise ValueError("frames_rgb must not be empty")

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    seq = 0

    def fctl_chunk() -> bytes:
        nonlocal seq
        data = struct.pack(
            "!IIIIIHHBB",
            seq,
            width,
            height,
            0,
            0,
            max(1, int(delay_ms)),
            1000,
            0,
            0,
        )
        seq += 1
        return chunk(b"fcTL", data)

    parts = [
        b"\x89PNG\r\n\x1a\n",
        chunk(b"IHDR", struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)),
        chunk(b"acTL", struct.pack("!II", len(frames_rgb), 0)),
    ]
    for idx, rgb_rows in enumerate(frames_rgb):
        raw = b"".join(b"\x00" + row for row in rgb_rows)
        comp = zlib.compress(raw, level=6)
        parts.append(fctl_chunk())
        if idx == 0:
            parts.append(chunk(b"IDAT", comp))
        else:
            parts.append(chunk(b"fdAT", struct.pack("!I", seq) + comp))
            seq += 1
    parts.append(chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(parts))


def capture_hwnd_rgb(hwnd: int, width: int, height: int) -> list[bytes]:
    """Capture client pixels on Windows via PrintWindow + GetDIBits."""
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    hdc_win = user32.GetDC(hwnd)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_win, width, height)
    old_bmp = gdi32.SelectObject(hdc_mem, hbmp)

    ok = user32.PrintWindow(hwnd, hdc_mem, 3)
    if not ok:
        user32.PrintWindow(hwnd, hdc_mem, 0)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = width
    bmi.biHeight = -height
    bmi.biPlanes = 1
    bmi.biBitCount = 24
    bmi.biCompression = 0

    stride = ((width * 3 + 3) // 4) * 4
    buf = (ctypes.c_ubyte * (stride * height))()
    gdi32.GetDIBits(hdc_mem, hbmp, 0, height, buf, ctypes.byref(bmi), 0)

    gdi32.SelectObject(hdc_mem, old_bmp)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(hwnd, hdc_win)

    raw_bytes = bytes(buf)
    rows: list[bytes] = []
    for y in range(height):
        row_bgr = raw_bytes[y * stride : y * stride + width * 3]
        rgb = bytearray(width * 3)
        rgb[0::3] = row_bgr[2::3]
        rgb[1::3] = row_bgr[1::3]
        rgb[2::3] = row_bgr[0::3]
        rows.append(bytes(rgb))
    return rows


def _find_ref_path(project_dir: Path) -> Path | None:
    for name in ("pebble_ref.png", "Pebble.png"):
        p = project_dir / "design" / name
        if p.exists():
            return p
    return None


def _compose_grid_png(
    slots: list[tuple[str, Path | None, bool]],
    *,
    grid_cols: int,
    grid_rows: int,
    cell_w: int,
    cell_h: int,
    label_h: int,
    ref_path: Path | None,
    out_path: Path,
) -> Path:
    row_h = label_h + cell_h
    sheet_w = grid_cols * cell_w
    chunk_rows = 2
    max_chunk_h = min(chunk_rows, grid_rows) * row_h

    g_root = tk.Tk()
    g_root.overrideredirect(True)
    g_root.geometry(f"{sheet_w}x{max_chunk_h}+40+40")
    g_root.attributes("-topmost", True)
    g_canvas = tk.Canvas(g_root, width=sheet_w, height=max_chunk_h, bg="#ffffff", highlightthickness=0, bd=0)
    g_canvas.pack(fill=tk.BOTH, expand=True)

    ref_photo: tk.PhotoImage | None = None
    if ref_path is not None:
        raw_ref = tk.PhotoImage(file=str(ref_path))
        sub = max(1, (max(raw_ref.width(), raw_ref.height()) + cell_w - 1) // cell_w)
        ref_photo = raw_ref.subsample(sub, sub) if sub > 1 else raw_ref

    all_rows: list[bytes] = []
    for r_start in range(0, grid_rows, chunk_rows):
        cur_rows = min(chunk_rows, grid_rows - r_start)
        chunk_h = cur_rows * row_h
        g_canvas.delete("all")
        g_canvas.config(height=chunk_h)
        g_root.geometry(f"{sheet_w}x{chunk_h}+40+40")
        keep_imgs: list[tk.PhotoImage] = []

        for r_off in range(cur_rows):
            r_idx = r_start + r_off
            y0 = r_off * row_h
            for c_idx in range(grid_cols):
                idx = r_idx * grid_cols + c_idx
                title, img_path, is_ref = slots[idx]
                x0 = c_idx * cell_w
                g_canvas.create_rectangle(x0, y0, x0 + cell_w, y0 + label_h, fill="#ececec", outline="#d0d0d0")
                if title:
                    g_canvas.create_text(
                        x0 + cell_w // 2,
                        y0 + label_h // 2,
                        text=title,
                        font=("Segoe UI", 9, "bold"),
                        fill="#111111",
                    )
                g_canvas.create_rectangle(
                    x0,
                    y0 + label_h,
                    x0 + cell_w,
                    y0 + row_h,
                    fill="#f4f4f4",
                    outline="#d0d0d0",
                )
                cx = x0 + cell_w // 2
                cy = y0 + label_h + cell_h // 2
                if is_ref and ref_photo is not None:
                    g_canvas.create_image(cx, cy, image=ref_photo)
                elif img_path is not None and img_path.exists():
                    img = tk.PhotoImage(file=str(img_path))
                    keep_imgs.append(img)
                    g_canvas.create_image(cx, cy, image=img)

        g_root.update_idletasks()
        g_root.update()
        time.sleep(0.12)
        g_root.update_idletasks()
        g_root.update()
        all_rows.extend(capture_hwnd_rgb(g_canvas.winfo_id(), sheet_w, chunk_h))

    g_root.destroy()
    write_png(out_path, sheet_w, grid_rows * row_h, all_rows)
    print(f"saved {out_path} ({sheet_w}x{grid_rows * row_h})")
    return out_path


def _crop_and_scale_rgb(
    rows: list[bytes],
    *,
    x0: int,
    y0: int,
    w: int,
    h: int,
    scale: int,
) -> list[bytes]:
    out: list[bytes] = []
    for y in range(y0, y0 + h):
        src = rows[y]
        scaled_row = bytearray()
        for x in range(x0, x0 + w):
            px = src[x * 3 : x * 3 + 3]
            scaled_row.extend(px * scale)
        row_bytes = bytes(scaled_row)
        for _ in range(scale):
            out.append(row_bytes)
    return out


def _write_snout_zoom_3x(
    primary_rows: list[tuple[str, list[bytes]]],
    *,
    out_path: Path,
    crop_x0: int = 20,
    crop_y0: int = 8,
    crop_w: int = 72,
    crop_h: int = 68,
    scale: int = 3,
    label_h: int = 24,
) -> Path:
    panel_w = crop_w * scale
    body_h = crop_h * scale
    panel_h = label_h + body_h

    p_root = tk.Tk()
    p_root.overrideredirect(True)
    p_root.geometry(f"{panel_w}x{panel_h}+60+60")
    p_root.attributes("-topmost", True)
    p_canvas = tk.Canvas(p_root, width=panel_w, height=panel_h, bg="#f4f4f4", highlightthickness=0, bd=0)
    p_canvas.pack(fill=tk.BOTH, expand=True)

    panel_blocks: list[list[bytes]] = []
    temp_tile = out_path.parent / "_tmp_zoom_panel.png"
    try:
        for label, rows in primary_rows:
            zoomed_rows = _crop_and_scale_rgb(rows, x0=crop_x0, y0=crop_y0, w=crop_w, h=crop_h, scale=scale)
            write_png(temp_tile, panel_w, body_h, zoomed_rows)
            img = tk.PhotoImage(file=str(temp_tile))
            p_canvas.delete("all")
            p_canvas.create_rectangle(0, 0, panel_w, label_h, fill="#ececec", outline="#d0d0d0")
            p_canvas.create_text(
                panel_w // 2,
                label_h // 2,
                text=label,
                font=("Segoe UI", 9, "bold"),
                fill="#111111",
            )
            p_canvas.create_image(0, label_h, anchor=tk.NW, image=img)
            p_canvas.create_rectangle(0, label_h, panel_w - 1, panel_h - 1, outline="#d0d0d0")
            p_root.update_idletasks()
            p_root.update()
            time.sleep(0.04)
            p_root.update_idletasks()
            p_root.update()
            panel_blocks.append(capture_hwnd_rgb(p_canvas.winfo_id(), panel_w, panel_h))
    finally:
        p_root.destroy()
        if temp_tile.exists():
            temp_tile.unlink()

    merged_rows = [b"".join(block[y] for block in panel_blocks) for y in range(panel_h)]
    total_w = panel_w * len(panel_blocks)
    write_png(out_path, total_w, panel_h, merged_rows)
    print(f"saved {out_path} ({total_w}x{panel_h})")
    return out_path


def generate_sheet16(
    slice_name: str,
    out_root: Path | None = None,
    snout_zoom: bool = False,
) -> Path:
    """Render 4x4 full-expression sheet (and optional 3x snout zoom strip) into SEND_ME.png."""
    root_dir = out_root if out_root is not None else (PROJECT_DIR / "design" / "preview")
    slice_dir = root_dir / slice_name
    detail_dir = slice_dir / "detail"
    detail_dir.mkdir(parents=True, exist_ok=True)

    cell_w = cfg.PET_CANVAS_WIDTH
    cell_h = cfg.PET_CANVAS_HEIGHT
    label_h = 24

    # Step 1: Render individual 200x200 tiles via get_expression() -> BodyState -> draw_pet()
    tk_root = tk.Tk()
    tk_root.overrideredirect(True)
    tk_root.geometry(f"{cell_w}x{cell_h}+80+80")
    tk_root.attributes("-topmost", True)
    canvas = tk.Canvas(tk_root, width=cell_w, height=cell_h, bg="#f4f4f4", highlightthickness=0, bd=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    tk_root.update_idletasks()
    tk_root.update()
    time.sleep(0.12)
    tk_root.update_idletasks()
    tk_root.update()

    tile_paths: dict[str, Path] = {}
    primary_rows: list[tuple[str, list[bytes]]] = []
    for label, primary, tags in CELL_SPEC_4X4:
        expr = expressions.get_expression(primary, tags)
        state = BodyState.from_expression_dict(expr, bubble_text=None)
        pet_canvas.draw_pet(canvas, state, phase=1, facing=-1, blink=False, tilt_offset=0.0)
        tk_root.update_idletasks()
        tk_root.update()
        rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)
        safe_name = label.replace("+", "tag_")
        tile_path = detail_dir / f"{safe_name}.png"
        write_png(tile_path, cell_w, cell_h, rows)
        tile_paths[label] = tile_path
        if not tags:
            primary_rows.append((label, rows))
        print(f"saved {tile_path}")
    tk_root.destroy()

    if snout_zoom:
        _write_snout_zoom_3x(primary_rows, out_path=detail_dir / "snout_zoom_3x.png")

    # Step 2: Compose 4 cols x 4 rows grid
    ref_path = _find_ref_path(PROJECT_DIR)
    slots: list[tuple[str, Path | None, bool]] = [
        ("Ref (binh_thuong)", ref_path, True),
        ("binh_thuong", tile_paths["binh_thuong"], False),
        ("vui", tile_paths["vui"], False),
        ("to_mo", tile_paths["to_mo"], False),
        ("hanh_dien", tile_paths["hanh_dien"], False),
        ("phan_khich", tile_paths["phan_khich"], False),
        ("buon", tile_paths["buon"], False),
        ("tui", tile_paths["tui"], False),
        ("doi", tile_paths["doi"], False),
        ("so_set", tile_paths["so_set"], False),
        ("+met (binh_thuong)", tile_paths["+met"], False),
        ("+canh_giac (binh_thuong)", tile_paths["+canh_giac"], False),
        ("+dang_nguoi (binh_thuong)", tile_paths["+dang_nguoi"], False),
        ("+yen_tam (binh_thuong)", tile_paths["+yen_tam"], False),
        ("", None, False),
        ("", None, False),
    ]

    send_me_path = slice_dir / "SEND_ME.png"
    return _compose_grid_png(
        slots,
        grid_cols=4,
        grid_rows=4,
        cell_w=cell_w,
        cell_h=cell_h,
        label_h=label_h,
        ref_path=ref_path,
        out_path=send_me_path,
    )


def generate_walk4(slice_name: str, out_root: Path | None = None) -> Path:
    """Render 4-phase strolling stride sheet (SEND_ME.png) + 8-frame default & 4fpp comparison APNGs."""
    root_dir = out_root if out_root is not None else (PROJECT_DIR / "design" / "preview")
    slice_dir = root_dir / slice_name
    detail_dir = slice_dir / "detail"
    detail_dir.mkdir(parents=True, exist_ok=True)

    cell_w = cfg.PET_CANVAS_WIDTH
    cell_h = cfg.PET_CANVAS_HEIGHT
    label_h = 24
    expr = expressions.get_expression("binh_thuong")
    state = BodyState.from_expression_dict(expr, bubble_text=None)

    tk_root = tk.Tk()
    tk_root.overrideredirect(True)
    tk_root.geometry(f"{cell_w}x{cell_h}+80+80")
    tk_root.attributes("-topmost", True)
    canvas = tk.Canvas(tk_root, width=cell_w, height=cell_h, bg="#f4f4f4", highlightthickness=0, bd=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    tk_root.update_idletasks()
    tk_root.update()
    time.sleep(0.12)
    tk_root.update_idletasks()
    tk_root.update()

    phase_paths: list[Path] = []
    phase_frames: list[list[bytes]] = []
    try:
        for sp in range(4):
            ph = sp * cfg.WALK_FRAMES_PER_PHASE
            pet_canvas.render_pet_frame(
                canvas,
                state,
                phase=ph,
                facing=-1,
                blink=False,
                tilt_offset=-5.0,
                is_moving=True,
            )
            tk_root.update_idletasks()
            tk_root.update()
            rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)
            tile_path = detail_dir / f"walk_phase_{sp}.png"
            write_png(tile_path, cell_w, cell_h, rows)
            phase_paths.append(tile_path)
            phase_frames.append(rows)
            print(f"saved {tile_path}")
    finally:
        tk_root.destroy()

    # Default 2 frames/phase (8 frames = 480ms cycle) and comparison 4 frames/phase (16 frames = 960ms cycle)
    apng_default = detail_dir / "walk.apng"
    write_apng(
        apng_default,
        cell_w,
        cell_h,
        phase_frames,
        delay_ms=cfg.WALK_FRAMES_PER_PHASE * cfg.ACTIVE_FRAME_MS,
    )
    print(f"saved {apng_default} (default {cfg.WALK_FRAMES_PER_PHASE}fpp, {4 * cfg.WALK_FRAMES_PER_PHASE * cfg.ACTIVE_FRAME_MS}ms cycle)")

    apng_4fpp = detail_dir / "walk_4fpp.apng"
    write_apng(
        apng_4fpp,
        cell_w,
        cell_h,
        phase_frames,
        delay_ms=4 * cfg.ACTIVE_FRAME_MS,
    )
    print(f"saved {apng_4fpp} (comparison 4fpp, {16 * cfg.ACTIVE_FRAME_MS}ms cycle)")

    slots: list[tuple[str, Path | None, bool]] = [
        (f"phase {sp} (f{sp * cfg.WALK_FRAMES_PER_PHASE}-{sp * cfg.WALK_FRAMES_PER_PHASE + cfg.WALK_FRAMES_PER_PHASE - 1})", p, False)
        for sp, p in enumerate(phase_paths)
    ]
    return _compose_grid_png(
        slots,
        grid_cols=4,
        grid_rows=1,
        cell_w=cell_w,
        cell_h=cell_h,
        label_h=label_h,
        ref_path=None,
        out_path=slice_dir / "SEND_ME.png",
    )


def _create_sample_sprite_png(path: Path) -> Path:
    """Generate a cute original pastel cat-blob RGBA sprite via Pillow for 4d.1 previews."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Ears
    draw.polygon([(54, 96), (68, 30), (112, 74)], fill=(252, 224, 198, 255), outline=(45, 38, 38, 255), width=6)
    draw.polygon([(186, 96), (172, 30), (128, 74)], fill=(252, 224, 198, 255), outline=(45, 38, 38, 255), width=6)
    draw.polygon([(68, 86), (76, 48), (102, 76)], fill=(244, 168, 178, 255))
    draw.polygon([(172, 86), (164, 48), (138, 76)], fill=(244, 168, 178, 255))
    # Tail (right side -> default_facing = -1 faces left)
    draw.rounded_rectangle((176, 152, 222, 194), radius=18, fill=(252, 224, 198, 255), outline=(45, 38, 38, 255), width=6)
    # Plump body
    draw.rounded_rectangle((42, 66, 198, 212), radius=68, fill=(255, 241, 224, 255), outline=(45, 38, 38, 255), width=6)
    # Paws
    draw.ellipse((68, 194, 108, 224), fill=(255, 241, 224, 255), outline=(45, 38, 38, 255), width=6)
    draw.ellipse((128, 194, 168, 224), fill=(255, 241, 224, 255), outline=(45, 38, 38, 255), width=6)
    # Blush cheeks
    draw.ellipse((54, 134, 80, 152), fill=(255, 175, 185, 255))
    draw.ellipse((142, 134, 168, 152), fill=(255, 175, 185, 255))
    # Eyes (shifted slightly left so facing=-1 reads clearly)
    draw.ellipse((74, 106, 98, 136), fill=(45, 38, 38, 255))
    draw.ellipse((124, 106, 148, 136), fill=(45, 38, 38, 255))
    draw.ellipse((78, 111, 88, 121), fill=(255, 255, 255, 255))
    draw.ellipse((128, 111, 138, 121), fill=(255, 255, 255, 255))
    # Tiny smile
    draw.arc((98, 122, 116, 138), start=0, end=180, fill=(45, 38, 38, 255), width=4)
    draw.arc((112, 122, 130, 138), start=0, end=180, fill=(45, 38, 38, 255), width=4)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")
    return path


def generate_sprite13(slice_name: str, out_root: Path | None = None) -> Path:
    """Render 1 sample uploaded sprite across all 13 states + 2 walk-hop frames into SEND_ME.png."""
    import tempfile

    from ui import character_painter as cp

    root_dir = out_root if out_root is not None else (PROJECT_DIR / "design" / "preview")
    slice_dir = root_dir / slice_name
    detail_dir = slice_dir / "detail"
    detail_dir.mkdir(parents=True, exist_ok=True)

    sample_png = _create_sample_sprite_png(detail_dir / "sample_sprite.png")
    print(f"saved {sample_png}")

    cell_w = cfg.PET_CANVAS_WIDTH
    cell_h = cfg.PET_CANVAS_HEIGHT
    label_h = 24

    with tempfile.TemporaryDirectory() as tmp_chars:
        pack = cp.import_single_sprite(sample_png, name="Mèo Mẫu", default_facing=-1, characters_dir=tmp_chars)
        painter = cp.SpritePainter(pack)

        tk_root = tk.Tk()
        tk_root.overrideredirect(True)
        tk_root.geometry(f"{cell_w}x{cell_h}+80+80")
        tk_root.attributes("-topmost", True)
        canvas = tk.Canvas(tk_root, width=cell_w, height=cell_h, bg="#f4f4f4", highlightthickness=0, bd=0)
        canvas.pack(fill=tk.BOTH, expand=True)
        tk_root.update_idletasks()
        tk_root.update()
        time.sleep(0.12)
        tk_root.update_idletasks()
        tk_root.update()

        tile_paths: dict[str, Path] = {}
        try:
            for label, primary, tags in CELL_SPEC_4X4:
                expr = expressions.get_expression(primary, tags)
                state = BodyState.from_expression_dict(expr, bubble_text=None)
                painter.draw(canvas, state, phase=1, facing=-1, blink=False, tilt_offset=0.0, is_moving=False)
                tk_root.update_idletasks()
                tk_root.update()
                safe_name = label.replace("+", "tag_")
                tile_path = detail_dir / f"{safe_name}.png"
                write_png(tile_path, cell_w, cell_h, capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h))
                tile_paths[label] = tile_path
                print(f"saved {tile_path}")

            # 2 walk-hop frames (air phase=0, land phase=2) mirrored right (facing=+1) to verify mirror + shadow
            neutral_state = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
            for key, ph, f_dir, fname in (
                ("walk_hop", 0, -1, "walk_hop_0.png"),
                ("walk_land", 2, 1, "walk_land_1.png"),
            ):
                painter.draw(
                    canvas,
                    neutral_state,
                    phase=ph,
                    facing=f_dir,
                    blink=False,
                    tilt_offset=5.0 * f_dir,
                    is_moving=True,
                )
                tk_root.update_idletasks()
                tk_root.update()
                out_tile = detail_dir / fname
                write_png(out_tile, cell_w, cell_h, capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h))
                tile_paths[key] = out_tile
                print(f"saved {out_tile}")
        finally:
            painter.cleanup()
            tk_root.destroy()

    slots: list[tuple[str, Path | None, bool]] = [
        ("Ảnh gốc (upload)", sample_png, False),
        ("binh_thuong", tile_paths["binh_thuong"], False),
        ("vui", tile_paths["vui"], False),
        ("to_mo", tile_paths["to_mo"], False),
        ("hanh_dien", tile_paths["hanh_dien"], False),
        ("phan_khich", tile_paths["phan_khich"], False),
        ("buon", tile_paths["buon"], False),
        ("tui", tile_paths["tui"], False),
        ("doi", tile_paths["doi"], False),
        ("so_set", tile_paths["so_set"], False),
        ("+met", tile_paths["+met"], False),
        ("+canh_giac", tile_paths["+canh_giac"], False),
        ("+dang_nguoi", tile_paths["+dang_nguoi"], False),
        ("+yen_tam", tile_paths["+yen_tam"], False),
        ("walk hop (trái)", tile_paths["walk_hop"], False),
        ("walk land (mirror phải)", tile_paths["walk_land"], False),
    ]
    return _compose_grid_png(
        slots,
        grid_cols=4,
        grid_rows=4,
        cell_w=cell_w,
        cell_h=cell_h,
        label_h=label_h,
        ref_path=None,
        out_path=slice_dir / "SEND_ME.png",
    )


def generate_climb4c1(slice_name: str, out_root: Path | None = None) -> Path:
    """Render 4x4 climb_up/climb_down preview sheet (Pebble & sample sprite) + 4 APNGs."""
    import tempfile

    from ui import character_painter as cp

    root_dir = out_root if out_root is not None else (PROJECT_DIR / "design" / "preview")
    slice_dir = root_dir / slice_name
    detail_dir = slice_dir / "detail"
    detail_dir.mkdir(parents=True, exist_ok=True)

    cell_w = cfg.PET_CANVAS_WIDTH
    cell_h = cfg.PET_CANVAS_HEIGHT
    label_h = 24
    state = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
    sample_png = _create_sample_sprite_png(detail_dir / "sample_sprite.png")

    slots: list[tuple[str, Path | None, bool]] = []
    row_specs = (
        ("pebble", "climb_up", "Pebble up"),
        ("pebble", "climb_down", "Pebble down"),
        ("sprite", "climb_up", "Sprite up"),
        ("sprite", "climb_down", "Sprite down"),
    )

    with tempfile.TemporaryDirectory() as tmp_chars:
        pack = cp.import_single_sprite(sample_png, name="Mèo Mẫu", default_facing=-1, characters_dir=tmp_chars)
        pebble_painter = cp.PebblePainter()
        sprite_painter = cp.SpritePainter(pack)

        tk_root = tk.Tk()
        tk_root.overrideredirect(True)
        tk_root.geometry(f"{cell_w}x{cell_h}+80+80")
        tk_root.attributes("-topmost", True)
        canvas = tk.Canvas(tk_root, width=cell_w, height=cell_h, bg="#f4f4f4", highlightthickness=0, bd=0)
        canvas.pack(fill=tk.BOTH, expand=True)
        tk_root.update_idletasks()
        tk_root.update()
        time.sleep(0.12)
        tk_root.update_idletasks()
        tk_root.update()

        try:
            for who, mode, title_prefix in row_specs:
                painter = pebble_painter if who == "pebble" else sprite_painter
                frames_rgb: list[list[bytes]] = []
                for sp in range(4):
                    ph = sp * cfg.WALK_FRAMES_PER_PHASE
                    painter.draw(
                        canvas,
                        state,
                        phase=ph,
                        facing=-1,
                        blink=False,
                        tilt_offset=0.0,
                        is_moving=True,
                        climb_mode=mode,
                        wall_side="left",
                    )
                    tk_root.update_idletasks()
                    tk_root.update()
                    rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)
                    tile_path = detail_dir / f"{who}_{mode}_p{sp}.png"
                    write_png(tile_path, cell_w, cell_h, rows)
                    frames_rgb.append(rows)
                    slots.append((f"{title_prefix} p{sp}", tile_path, False))
                    print(f"saved {tile_path}")
                apng_path = detail_dir / f"{who}_{mode}.apng"
                write_apng(
                    apng_path,
                    cell_w,
                    cell_h,
                    frames_rgb,
                    delay_ms=cfg.WALK_FRAMES_PER_PHASE * cfg.ACTIVE_FRAME_MS,
                )
                print(f"saved {apng_path}")
        finally:
            sprite_painter.cleanup()
            tk_root.destroy()

    return _compose_grid_png(
        slots,
        grid_cols=4,
        grid_rows=4,
        cell_w=cell_w,
        cell_h=cell_h,
        label_h=label_h,
        ref_path=None,
        out_path=slice_dir / "SEND_ME.png",
    )


def generate_climb4c11(slice_name: str, out_root: Path | None = None) -> Path:
    """Render 4x4 slip/land/recover preview sheet (Pebble & sample sprite) + 4 APNGs."""
    import tempfile

    from ui import character_painter as cp

    root_dir = out_root if out_root is not None else (PROJECT_DIR / "design" / "preview")
    slice_dir = root_dir / slice_name
    detail_dir = slice_dir / "detail"
    detail_dir.mkdir(parents=True, exist_ok=True)

    cell_w = cfg.PET_CANVAS_WIDTH
    cell_h = cfg.PET_CANVAS_HEIGHT
    label_h = 24
    st_neutral = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
    st_happy = BodyState.from_expression_dict(expressions.get_expression("vui"))
    st_curious = BodyState.from_expression_dict(expressions.get_expression("to_mo"))
    st_sad = BodyState.from_expression_dict(expressions.get_expression("buon"))
    sample_png = _create_sample_sprite_png(detail_dir / "sample_sprite.png")

    grid_specs = (
        ("slip_p0", "slip p0", st_neutral, "fall", "slip", 0.0, 0),
        ("slip_p1", "slip p1", st_neutral, "fall", "slip", 0.5, 2),
        ("land_p0", "land p0", st_neutral, "land", "land", 0.15, 0),
        ("land_p1", "land p1", st_neutral, "land", "land", 0.55, 1),
        ("laugh", "laugh", st_happy, "recover", "recover_laugh_bounce", 0.0, 0),
        ("look_up", "look_up", st_curious, "recover", "recover_look_up", 0.25, 0),
        ("sit_quiet", "sit_quiet", st_sad, "recover", "recover_sit_quiet", 0.5, 0),
        ("brush_off", "brush_off", st_neutral, "recover", "recover_brush_off", 0.4, 1),
    )

    slots: list[tuple[str, Path | None, bool]] = []
    with tempfile.TemporaryDirectory() as tmp_chars:
        pack = cp.import_single_sprite(sample_png, name="Mèo Mẫu", default_facing=-1, characters_dir=tmp_chars)
        pebble_painter = cp.PebblePainter()
        sprite_painter = cp.SpritePainter(pack)

        tk_root = tk.Tk()
        tk_root.overrideredirect(True)
        tk_root.geometry(f"{cell_w}x{cell_h}+80+80")
        tk_root.attributes("-topmost", True)
        canvas = tk.Canvas(tk_root, width=cell_w, height=cell_h, bg="#f4f4f4", highlightthickness=0, bd=0)
        canvas.pack(fill=tk.BOTH, expand=True)
        tk_root.update_idletasks()
        tk_root.update()
        time.sleep(0.12)
        tk_root.update_idletasks()
        tk_root.update()

        try:
            for who, label_prefix, painter in (
                ("pebble", "Pebble", pebble_painter),
                ("sprite", "Sprite", sprite_painter),
            ):
                for key, short_lbl, st, mode, eff, prog, ph in grid_specs:
                    painter.draw(
                        canvas,
                        st,
                        phase=ph,
                        facing=-1,
                        blink=False,
                        tilt_offset=0.0,
                        is_moving=False,
                        climb_mode=mode,
                        wall_side="left",
                        climb_effect=eff,
                        climb_progress=prog,
                    )
                    tk_root.update_idletasks()
                    tk_root.update()
                    rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)
                    tile_path = detail_dir / f"{who}_{key}.png"
                    write_png(tile_path, cell_w, cell_h, rows)
                    slots.append((f"{label_prefix} {short_lbl}", tile_path, False))
                    print(f"saved {tile_path}")

                # Animated APNG 1: slip -> land
                slip_land_seq = (
                    ("fall", "slip", 0.0, 0),
                    ("fall", "slip", 0.2, 2),
                    ("fall", "slip", 0.4, 4),
                    ("fall", "slip", 0.6, 6),
                    ("land", "land", 0.10, 0),
                    ("land", "land", 0.45, 1),
                    ("land", "land", 0.75, 2),
                    ("land", "land", 0.95, 3),
                )
                sl_frames: list[list[bytes]] = []
                for mode, eff, prog, ph in slip_land_seq:
                    painter.draw(
                        canvas,
                        st_neutral,
                        phase=ph,
                        facing=-1,
                        blink=False,
                        tilt_offset=0.0,
                        is_moving=False,
                        climb_mode=mode,
                        wall_side="left",
                        climb_effect=eff,
                        climb_progress=prog,
                    )
                    tk_root.update_idletasks()
                    tk_root.update()
                    sl_frames.append(capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h))
                sl_apng = detail_dir / f"{who}_slip_land.apng"
                write_apng(sl_apng, cell_w, cell_h, sl_frames, delay_ms=140)
                print(f"saved {sl_apng}")

                # Animated APNG 2: 4 recover styles showcase
                rec_seq = (
                    (st_happy, "recover_laugh_bounce", 0.0, 0),
                    (st_happy, "recover_laugh_bounce", 0.2, 1),
                    (st_happy, "recover_laugh_bounce", 0.4, 2),
                    (st_curious, "recover_look_up", 0.2, 0),
                    (st_curious, "recover_look_up", 0.6, 4),
                    (st_sad, "recover_sit_quiet", 0.3, 0),
                    (st_sad, "recover_sit_quiet", 0.7, 1),
                    (st_neutral, "recover_brush_off", 0.2, 0),
                    (st_neutral, "recover_brush_off", 0.5, 1),
                    (st_neutral, "recover_brush_off", 0.8, 2),
                )
                rec_frames: list[list[bytes]] = []
                for st, eff, prog, ph in rec_seq:
                    painter.draw(
                        canvas,
                        st,
                        phase=ph,
                        facing=-1,
                        blink=False,
                        tilt_offset=0.0,
                        is_moving=False,
                        climb_mode="recover",
                        wall_side="left",
                        climb_effect=eff,
                        climb_progress=prog,
                    )
                    tk_root.update_idletasks()
                    tk_root.update()
                    rec_frames.append(capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h))
                rec_apng = detail_dir / f"{who}_recover.apng"
                write_apng(rec_apng, cell_w, cell_h, rec_frames, delay_ms=220)
                print(f"saved {rec_apng}")
        finally:
            sprite_painter.cleanup()
            tk_root.destroy()

    return _compose_grid_png(
        slots,
        grid_cols=4,
        grid_rows=4,
        cell_w=cell_w,
        cell_h=cell_h,
        label_h=label_h,
        ref_path=None,
        out_path=slice_dir / "SEND_ME.png",
    )


def generate_drop4c13(slice_name: str, out_root: Path | None = None) -> Path:
    """Render 5x4 drop/down/get_up/react preview sheet (all 10 Pebble emotions + Sprite) + 5 APNGs."""
    import tempfile

    from ui import character_painter as cp

    root_dir = out_root if out_root is not None else (PROJECT_DIR / "design" / "preview")
    slice_dir = root_dir / slice_name
    detail_dir = slice_dir / "detail"
    detail_dir.mkdir(parents=True, exist_ok=True)

    cell_w = cfg.PET_CANVAS_WIDTH
    cell_h = cfg.PET_CANVAS_HEIGHT
    label_h = 24
    sample_png = _create_sample_sprite_png(detail_dir / "sample_sprite.png")

    def _bs(primary: str, tags: tuple[str, ...] = ()) -> BodyState:
        return BodyState.from_expression_dict(expressions.get_expression(primary, tags))

    tiles = (
        # Row 1: Pebble fall (positive / neutral)
        ("pebble", "p_fall_vui", "fall vui", _bs("vui"), "fall", "slip", 0.0, 0),
        ("pebble", "p_fall_pk", "fall phan_khich", _bs("phan_khich"), "fall", "slip", 0.0, 0),
        ("pebble", "p_fall_hd", "fall hanh_dien", _bs("hanh_dien"), "fall", "slip", 0.0, 0),
        ("pebble", "p_fall_tm", "fall to_mo", _bs("to_mo"), "fall", "slip", 0.0, 0),
        ("pebble", "p_fall_bt", "fall binh_thuong", _bs("binh_thuong"), "fall", "slip", 0.0, 0),
        # Row 2: Pebble fall (negative / +met)
        ("pebble", "p_fall_doi", "fall doi", _bs("doi"), "fall", "slip", 0.0, 0),
        ("pebble", "p_fall_buon", "fall buon", _bs("buon"), "fall", "slip", 0.0, 0),
        ("pebble", "p_fall_tui", "fall tui", _bs("tui"), "fall", "slip", 0.0, 0),
        ("pebble", "p_fall_so", "fall so_set", _bs("so_set"), "fall", "slip", 0.0, 0),
        ("pebble", "p_fall_met", "fall +met", _bs("binh_thuong", ("met",)), "fall", "slip", 0.0, 0),
        # Row 3: Pebble down / get_up / react
        ("pebble", "p_down_60", "down 60 (bt)", _bs("binh_thuong"), "recover", "recover_brush_off", 0.12, 0),
        ("pebble", "p_getup_30", "get_up 30 (bt)", _bs("binh_thuong"), "recover", "recover_brush_off", 0.36, 0),
        ("pebble", "p_doi_sulk", "doi sulk", _bs("doi"), "recover", "recover_sulk_recover", 0.80, 0),
        ("pebble", "p_so_cower", "so_set cower", _bs("so_set"), "recover", "recover_cower_recover", 0.80, 0),
        ("pebble", "p_met_75", "met down 75", _bs("binh_thuong", ("met",)), "recover", "recover_tired_recover", 0.12, 0),
        # Row 4: Sprite fall / down / get_up / react
        ("sprite", "s_fall_vui", "Sprite vui", _bs("vui"), "fall", "slip", 0.0, 0),
        ("sprite", "s_fall_so", "Sprite so_set", _bs("so_set"), "fall", "slip", 0.0, 0),
        ("sprite", "s_down_60", "Sprite down 60", _bs("binh_thuong"), "recover", "recover_brush_off", 0.12, 0),
        ("sprite", "s_getup_30", "Sprite get_up 30", _bs("binh_thuong"), "recover", "recover_brush_off", 0.36, 0),
        ("sprite", "s_met_75", "Sprite met 75", _bs("binh_thuong", ("met",)), "recover", "recover_tired_recover", 0.12, 0),
    )

    slots: list[tuple[str, Path | None, bool]] = []
    with tempfile.TemporaryDirectory() as tmp_chars:
        pack = cp.import_single_sprite(sample_png, name="Mèo Mẫu", default_facing=-1, characters_dir=tmp_chars)
        pebble_painter = cp.PebblePainter()
        sprite_painter = cp.SpritePainter(pack)

        tk_root = tk.Tk()
        tk_root.overrideredirect(True)
        tk_root.geometry(f"{cell_w}x{cell_h}+80+80")
        tk_root.attributes("-topmost", True)
        canvas = tk.Canvas(tk_root, width=cell_w, height=cell_h, bg="#f4f4f4", highlightthickness=0, bd=0)
        canvas.pack(fill=tk.BOTH, expand=True)
        tk_root.update_idletasks()
        tk_root.update()
        time.sleep(0.12)
        tk_root.update_idletasks()
        tk_root.update()

        try:
            for who, fname, lbl, st, mode, eff, prog, ph in tiles:
                painter = pebble_painter if who == "pebble" else sprite_painter
                painter.draw(
                    canvas,
                    st,
                    phase=ph,
                    facing=-1,
                    blink=False,
                    tilt_offset=0.0,
                    is_moving=False,
                    climb_mode=mode,
                    wall_side="left",
                    climb_effect=eff,
                    climb_progress=prog,
                )
                tk_root.update_idletasks()
                tk_root.update()
                rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)
                tile_path = detail_dir / f"{fname}.png"
                write_png(tile_path, cell_w, cell_h, rows)
                slots.append((lbl, tile_path, False))
                print(f"saved {tile_path}")

            # 5 looping APNGs showing full fall -> land -> down -> get_up -> react
            apng_specs = (
                ("pebble", "pebble_drop_vui.apng", _bs("vui"), "recover_laugh_bounce"),
                ("pebble", "pebble_drop_so_set.apng", _bs("so_set"), "recover_cower_recover"),
                ("pebble", "pebble_drop_met.apng", _bs("binh_thuong", ("met",)), "recover_tired_recover"),
                ("sprite", "sprite_drop_vui.apng", _bs("vui"), "recover_laugh_bounce"),
                ("sprite", "sprite_drop_buon.apng", _bs("buon"), "recover_sit_quiet"),
            )
            seq = (
                ("fall", "slip", 0.0, 0),
                ("fall", "slip", 0.5, 2),
                ("land", "land", 0.15, 0),
                ("land", "land", 0.65, 1),
                ("recover", "REC", 0.12, 0),
                ("recover", "REC", 0.24, 2),
                ("recover", "REC", 0.36, 0),
                ("recover", "REC", 0.48, 2),
                ("recover", "REC", 0.65, 0),
                ("recover", "REC", 0.85, 2),
            )
            for who, apng_name, st, rec_eff in apng_specs:
                painter = pebble_painter if who == "pebble" else sprite_painter
                frames: list[list[bytes]] = []
                for mode, eff, prog, ph in seq:
                    painter.draw(
                        canvas,
                        st,
                        phase=ph,
                        facing=-1,
                        blink=False,
                        tilt_offset=0.0,
                        is_moving=False,
                        climb_mode=mode,
                        wall_side="left",
                        climb_effect=(rec_eff if eff == "REC" else eff),
                        climb_progress=prog,
                    )
                    tk_root.update_idletasks()
                    tk_root.update()
                    frames.append(capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h))
                out_apng = detail_dir / apng_name
                write_apng(out_apng, cell_w, cell_h, frames, delay_ms=190)
                print(f"saved {out_apng}")
        finally:
            sprite_painter.cleanup()
            tk_root.destroy()

    return _compose_grid_png(
        slots,
        grid_cols=5,
        grid_rows=4,
        cell_w=cell_w,
        cell_h=cell_h,
        label_h=label_h,
        ref_path=None,
        out_path=slice_dir / "SEND_ME.png",
    )


def generate_drop4c131(slice_name: str, out_root: Path | None = None) -> Path:
    """Render 6-frame continuity strip (fall -> land 1-2-3 -> down 1 -> down mid) x 4 emotions x 2 facings."""
    from ui import character_painter as cp
    from ui import pet_geometry as geo

    root_dir = out_root if out_root is not None else (PROJECT_DIR / "design" / "preview")
    slice_dir = root_dir / slice_name
    detail_dir = slice_dir / "detail"
    detail_dir.mkdir(parents=True, exist_ok=True)
    for old_png in detail_dir.glob("*.png"):
        old_png.unlink()

    cell_w = cfg.PET_CANVAS_WIDTH
    cell_h = cfg.PET_CANVAS_HEIGHT
    half_w = geo.compute_outline_width(cell_w) / 2.0
    label_h = 24
    pebble = cp.PebblePainter()

    def _bs(primary: str, tags: tuple[str, ...] = ()) -> BodyState:
        return BodyState.from_expression_dict(expressions.get_expression(primary, tags))

    tiles: list[tuple[str, str, BodyState, int, str, str, float]] = []
    # 8 rows: vui/bt/doi/+met x L(-1)/R(+1); 6 cols: fall, land1, land2, land3, dn1, dnMid
    for emo_lbl, primary, tags, rec in (
        ("vui", "vui", (), "recover_laugh_bounce"),
        ("bt", "binh_thuong", (), "recover_brush_off"),
        ("doi", "doi", (), "recover_sulk_recover"),
        ("+met", "binh_thuong", ("met",), "recover_tired_recover"),
    ):
        st = _bs(primary, tags)
        key = f"{primary}_{'_'.join(tags)}" if tags else primary
        for fac, flbl in ((-1, "L"), (1, "R")):
            tiles.extend([
                (f"{key}_{flbl}_0_fall", f"{emo_lbl} {flbl} fall", st, fac, "fall", "slip", 0.0),
                (f"{key}_{flbl}_1_l1", f"{emo_lbl} {flbl} land1", st, fac, "land", "land", 0.0),
                (f"{key}_{flbl}_2_l2", f"{emo_lbl} {flbl} land2", st, fac, "land", "land", 0.50),
                (f"{key}_{flbl}_3_l3", f"{emo_lbl} {flbl} land3", st, fac, "land", "land", 0.85),
                (f"{key}_{flbl}_4_dn1", f"{emo_lbl} {flbl} dn1", st, fac, "recover", rec, 0.0),
                (f"{key}_{flbl}_5_dnM", f"{emo_lbl} {flbl} dnMid", st, fac, "recover", rec, 0.14),
            ])

    slots: list[tuple[str, Path | None, bool]] = []
    tk_root = tk.Tk()
    tk_root.overrideredirect(True)
    tk_root.geometry(f"{cell_w}x{cell_h}+80+80")
    tk_root.attributes("-topmost", True)
    canvas = tk.Canvas(tk_root, width=cell_w, height=cell_h, bg="#f4f4f4", highlightthickness=0, bd=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    tk_root.update_idletasks()
    tk_root.update()
    time.sleep(0.12)
    tk_root.update_idletasks()
    tk_root.update()

    met_0_rows: list[bytes] = []
    met_75_rows: list[bytes] = []
    try:
        for fname, lbl, st, fac, mode, eff, prog in tiles:
            pebble.draw(
                canvas,
                st,
                phase=0,
                facing=fac,
                blink=False,
                tilt_offset=0.0,
                is_moving=False,
                climb_mode=mode,
                wall_side="left",
                climb_effect=eff,
                climb_progress=prog,
                fall_reason="drop",
            )
            xs: list[float] = []
            ys: list[float] = []
            for item_id in canvas.find_all():
                if canvas.type(item_id) in ("polygon", "line"):
                    coords = canvas.coords(item_id)
                    for i in range(0, len(coords), 2):
                        xs.append(float(coords[i]))
                        ys.append(float(coords[i + 1]))
            if xs and ys:
                sx0 = max(0.0, min(xs) - half_w)
                sy0 = max(0.0, min(ys) - half_w)
                sx1 = min(float(cell_w - 1), max(xs) + half_w)
                sy1 = min(float(cell_h - 1), max(ys) + half_w)
                canvas.create_rectangle(
                    sx0, sy0, sx1, sy1,
                    outline="#e02020", width=1,
                )
                lbl = f"{lbl} [{round(min(xs)-half_w)}..{round(max(xs)+half_w)}]"
            tk_root.update_idletasks()
            tk_root.update()
            rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)
            tile_path = detail_dir / f"{fname}.png"
            write_png(tile_path, cell_w, cell_h, rows)
            slots.append((lbl, tile_path, False))
            print(f"saved {tile_path}")

        # Keep 4x zoom verification for +met PA-B main eye
        st_met = _bs("binh_thuong", ("met",))
        canvas.delete("all")
        pet_canvas._draw_main_eye(
            canvas,
            st_met,
            canvas_size=cell_w,
            facing=-1,
            tf={"dx": 0.0, "dy": 0.0, "tilt_rad": 0.0, "squish_y": 1.0},
            outline_w=geo.compute_outline_width(cell_w),
            blink=False,
            phase=0,
            shrink_pupil=True,
        )
        tk_root.update_idletasks()
        tk_root.update()
        met_0_rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)

        pebble.draw(
            canvas,
            st_met,
            phase=0,
            facing=-1,
            blink=False,
            tilt_offset=0.0,
            is_moving=False,
            climb_mode="recover",
            wall_side="left",
            climb_effect="recover_tired_recover",
            climb_progress=0.12,
            fall_reason="drop",
        )
        tk_root.update_idletasks()
        tk_root.update()
        met_75_rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)
    finally:
        tk_root.destroy()

    z0 = _crop_and_scale_rgb(met_0_rows, x0=64, y0=22, w=72, h=72, scale=4)
    z75 = _crop_and_scale_rgb(met_75_rows, x0=24, y0=48, w=72, h=72, scale=4)
    sep = b"\xe0\x20\x20" * 4
    zoom_rows = [r0 + sep + r75 for r0, r75 in zip(z0, z75)]
    zoom_path = detail_dir / "met_zoom_4x.png"
    write_png(zoom_path, 72 * 4 * 2 + 4, 72 * 4, zoom_rows)
    print(f"saved {zoom_path}")

    return _compose_grid_png(
        slots,
        grid_cols=6,
        grid_rows=8,
        cell_w=cell_w,
        cell_h=cell_h,
        label_h=label_h,
        ref_path=None,
        out_path=slice_dir / "SEND_ME.png",
    )


def generate_slip4c132(slice_name: str, out_root: Path | None = None) -> Path:
    """Render 9-frame wall-slip strip (climb -> 3 fall -> 3 land -> down -> get_up) x 4 emotions x 2 walls x 2 modes."""
    from ui import character_painter as cp
    from ui import pet_geometry as geo

    root_dir = out_root if out_root is not None else (PROJECT_DIR / "design" / "preview")
    slice_dir = root_dir / slice_name
    detail_dir = slice_dir / "detail"
    detail_dir.mkdir(parents=True, exist_ok=True)
    for old_png in detail_dir.glob("*.png"):
        old_png.unlink()

    cell_w = cfg.PET_CANVAS_WIDTH
    cell_h = cfg.PET_CANVAS_HEIGHT
    half_w = geo.compute_outline_width(cell_w) / 2.0
    label_h = 24
    pebble = cp.PebblePainter()

    def _bs(primary: str) -> BodyState:
        return BodyState.from_expression_dict(expressions.get_expression(primary))

    tiles: list[tuple[str, str, BodyState, str, str, str, str, float, int]] = []
    # (fname, lbl, state, wall, from_mode, climb_mode, eff, prog, ph)
    for emo_lbl, pr, rec in (
        ("bt", "binh_thuong", "recover_brush_off"),
        ("vui", "vui", "recover_laugh_bounce"),
        ("tm", "to_mo", "recover_look_up"),
        ("pk", "phan_khich", "recover_laugh_bounce"),
    ):
        st = _bs(pr)
        for wall, wl in (("left", "L"), ("right", "R")):
            for from_mode, flbl in (("climb_up", "up"), ("climb_down", "dn")):
                base = f"{pr}_{wl}_{flbl}"
                tag = f"{emo_lbl} {wl}/{flbl}"
                tiles.extend([
                    (f"{base}_0_cl", f"{tag} climb", st, wall, from_mode, from_mode, "", 0.0, 0),
                    (f"{base}_1_f1", f"{tag} fall1", st, wall, from_mode, "fall", "slip", 0.0, 0),
                    (f"{base}_2_f2", f"{tag} fall2", st, wall, from_mode, "fall", "slip", 0.0, 2),
                    (f"{base}_3_f3", f"{tag} fall3", st, wall, from_mode, "fall", "slip", 0.0, 4),
                    (f"{base}_4_l1", f"{tag} land1", st, wall, from_mode, "land", "land", 0.0, 0),
                    (f"{base}_5_l2", f"{tag} land2", st, wall, from_mode, "land", "land", 0.50, 0),
                    (f"{base}_6_l3", f"{tag} land3", st, wall, from_mode, "land", "land", 0.85, 0),
                    (f"{base}_7_dn", f"{tag} down", st, wall, from_mode, "recover", rec, 0.12, 0),
                    (f"{base}_8_up", f"{tag} get_up", st, wall, from_mode, "recover", rec, 0.36, 0),
                ])

    slots: list[tuple[str, Path | None, bool]] = []
    tk_root = tk.Tk()
    tk_root.overrideredirect(True)
    tk_root.geometry(f"{cell_w}x{cell_h}+80+80")
    tk_root.attributes("-topmost", True)
    canvas = tk.Canvas(tk_root, width=cell_w, height=cell_h, bg="#f4f4f4", highlightthickness=0, bd=0)
    canvas.pack(fill=tk.BOTH, expand=True)
    tk_root.update_idletasks()
    tk_root.update()
    time.sleep(0.12)
    tk_root.update_idletasks()
    tk_root.update()

    try:
        for fname, lbl, st, wall, from_mode, mode, eff, prog, ph in tiles:
            is_climb = mode in ("climb_up", "climb_down")
            pebble.draw(
                canvas,
                st,
                phase=ph,
                facing=-1,
                blink=False,
                tilt_offset=0.0,
                is_moving=False,
                climb_mode=mode,
                wall_side=wall,
                climb_effect=eff,
                climb_progress=prog,
                fall_reason=("" if is_climb else "slip"),
                slip_from_mode=("" if is_climb else from_mode),
            )
            xs: list[float] = []
            ys: list[float] = []
            for item_id in canvas.find_all():
                if canvas.type(item_id) in ("polygon", "line"):
                    coords = canvas.coords(item_id)
                    for i in range(0, len(coords), 2):
                        xs.append(float(coords[i]))
                        ys.append(float(coords[i + 1]))
            if xs and ys:
                sx0 = max(0.0, min(xs) - half_w)
                sy0 = max(0.0, min(ys) - half_w)
                sx1 = min(float(cell_w - 1), max(xs) + half_w)
                sy1 = min(float(cell_h - 1), max(ys) + half_w)
                canvas.create_rectangle(sx0, sy0, sx1, sy1, outline="#e02020", width=1)
                lbl = f"{lbl} [{round(min(xs)-half_w)}..{round(max(xs)+half_w)}]"
            tk_root.update_idletasks()
            tk_root.update()
            rows = capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h)
            tile_path = detail_dir / f"{fname}.png"
            write_png(tile_path, cell_w, cell_h, rows)
            slots.append((lbl, tile_path, False))
    finally:
        tk_root.destroy()

    print(f"saved {len(slots)} tiles into {detail_dir}")
    # Stitch in-memory via Pillow so 9 columns (1800 px) never clip at the 1366 px Windows screen edge.
    from PIL import Image, ImageDraw

    cols, rows_n = 9, 16
    sheet_w = cols * cell_w
    sheet_h = rows_n * (cell_h + label_h)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (244, 244, 244))
    draw = ImageDraw.Draw(sheet)
    for idx, (lbl, tile_path, _is_ref) in enumerate(slots):
        r, col_i = divmod(idx, cols)
        x0 = col_i * cell_w
        y0 = r * (cell_h + label_h)
        draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + label_h - 1), fill=(236, 236, 236), outline=(208, 208, 208))
        draw.text((x0 + 6, y0 + 6), lbl, fill=(17, 17, 17))
        if tile_path is not None:
            tile_im = Image.open(tile_path).convert("RGB")
            sheet.paste(tile_im, (x0, y0 + label_h))
        draw.rectangle((x0, y0 + label_h, x0 + cell_w - 1, y0 + label_h + cell_h - 1), outline=(208, 208, 208))
    out_path = slice_dir / "SEND_ME.png"
    sheet.save(out_path, format="PNG")
    print(f"saved {out_path} ({sheet_w}x{sheet_h})")
    return out_path


def generate_bubble4e11(slice_name: str = "4e.1.1") -> Path:
    """Render BEFORE vs AFTER one-shot action pills for all 4 kinds + open teach_frame panel."""
    from tkinter import font as tkfont

    from PIL import Image, ImageDraw, ImageFont

    from ui import bubble_view

    slice_dir = PROJECT_DIR / "design" / "preview" / slice_name
    detail_dir = slice_dir / "detail"
    slice_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)

    bg_rgb = (224, 228, 234)
    cell_w, cell_h, label_h = 430, 175, 28
    try:
        pil_label_font = ImageFont.truetype("segoeui.ttf", 13)
    except Exception:
        pil_label_font = ImageFont.load_default()
    try:
        pil_small_font = ImageFont.truetype("segoeui.ttf", 12)
    except Exception:
        pil_small_font = ImageFont.load_default()

    root = tk.Tk()
    root.withdraw()
    b_font = tkfont.Font(root=root, family=cfg.BUBBLE_FONT_FAMILY, size=-cfg.BUBBLE_FONT_BASE_PX)
    p_font = tkfont.Font(root=root, family=cfg.BUBBLE_FONT_FAMILY, size=-cfg.BUBBLE_PILL_FONT_BASE_PX)

    def render_bubble(text: str, pill_labels: list[str] | None):
        top = tk.Toplevel(root)
        top.overrideredirect(True)
        top.configure(bg=cfg.TRANSPARENT_KEY)
        top.geometry("+60+60")
        canv = tk.Canvas(top, bg=cfg.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        canv.pack()
        act_frame = tk.Frame(canv, bg=cfg.COLOR_BUBBLE_BG, bd=0, highlightthickness=0)
        act_size = (0, 0)
        if pill_labels:
            for idx, plbl in enumerate(pill_labels):
                tk.Button(
                    act_frame,
                    text=plbl,
                    bg=cfg.BUBBLE_PILL_BG,
                    fg=cfg.BUBBLE_PILL_FG,
                    font=p_font,
                    relief=tk.SOLID,
                    bd=1,
                    padx=7,
                    pady=2,
                    highlightthickness=0,
                ).pack(side=tk.LEFT, padx=(0 if idx == 0 else cfg.BUBBLE_PILL_GAP, 0))
            act_frame.update_idletasks()
            act_size = (int(act_frame.winfo_reqwidth()), int(act_frame.winfo_reqheight()))
        disp, _ = bubble_view.truncate_bubble_text(
            text,
            max_lines=cfg.BUBBLE_MAX_LINES,
            max_chars=cfg.BUBBLE_MAX_CHARS,
            max_width_px=cfg.BUBBLE_MAX_WIDTH,
            measure_fn=b_font.measure,
        )
        info = bubble_view.render_comic_bubble_canvas(
            canv,
            disp,
            font=b_font,
            dpi_scale=1.0,
            tail_side="bottom",
            tail_anchor_ratio=0.5,
            show_close_x=False,
            actions_widget=(act_frame if pill_labels else None),
            actions_size=act_size,
        )
        bw, bh = int(info["total_w"]), int(info["total_h"])
        top.geometry(f"{bw}x{bh}+60+60")
        top.update_idletasks()
        top.update()
        time.sleep(0.06)
        top.update()
        raw_im = _rgb_rows_to_pil(capture_hwnd_rgb(top.winfo_id(), bw, bh), bw, bh)
        comp = _composite_colorkey_alpha(raw_im, bg_rgb, 1.0)
        top.destroy()
        return comp, bh

    cases = [
        ("chat_reply", "Dạ, con chào bạn ạ!", ["Đúng", "Sai rồi"]),
        ("chat_unknown", "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>", ["Dạy con"]),
        ("ask_word", "Từ \"dễ thương\" là gì ạ?", ["Dạy nghĩa", "Là lời khen", "Là lời chửi"]),
        ("rule_reaction", "Mình giữ luật đi ngủ sớm nhé?", ["Giữ luật", "Chiều"]),
    ]

    rows_data: list[tuple[str, Image.Image]] = []
    try:
        for idx, (kind, text, pills) in enumerate(cases, 1):
            im_before, h_before = render_bubble(text, pills)
            im_after, h_after = render_bubble(text, None)
            dur_ms = bubble_view.compute_bubble_duration_ms(text, has_actions=False)

            c_bef = Image.new("RGB", (cell_w, cell_h), bg_rgb)
            c_bef.paste(im_before, ((cell_w - im_before.width) // 2, (cell_h - im_before.height) // 2))
            c_bef.save(detail_dir / f"0{idx}_before_{kind}.png")
            rows_data.append((f"{idx}A. TRƯỚC ({kind}) — h={h_before}px, giữ 30 s", c_bef))

            c_aft = Image.new("RGB", (cell_w, cell_h), bg_rgb)
            c_aft.paste(im_after, ((cell_w - im_after.width) // 2, (cell_h - im_after.height) // 2))
            c_aft.save(detail_dir / f"0{idx}_after_{kind}.png")
            delta = h_before - h_after
            rows_data.append((f"{idx}B. SAU bấm ({kind}) — h={h_after}px (-{delta}px), về {dur_ms/1000:.1f} s", c_aft))

        # Row 5: Combined teach_frame open view (left: Sai rồi clicked; right: Dạy nghĩa clicked)
        for j, (tag, b_text, teach_lbl) in enumerate(
            [
                ("5A. Đã bấm 'Sai rồi': bong bóng co lại, hết nút Đúng!", "Dạ, con chào bạn ạ!", "Câu đúng:"),
                ("5B. Đã bấm 'Dạy nghĩa': ẩn hết 3 nút ngay (Q-B)", "Từ \"dễ thương\" là gì ạ?", "dễ thương là:"),
            ]
        ):
            im_shrunk, _ = render_bubble(b_text, None)
            cell = Image.new("RGB", (cell_w, cell_h), bg_rgb)
            d = ImageDraw.Draw(cell)
            inp_w, inp_h = 340, 88
            ix = (cell_w - inp_w) // 2
            iy = cell_h - inp_h - 6
            bx = (cell_w - im_shrunk.width) // 2
            by = max(4, iy - im_shrunk.height - cfg.BUBBLE_GAP_PX)
            cell.paste(im_shrunk, (bx, by))
            # Draw mock -toolwindow input_win with teach_frame open
            d.rectangle((ix, iy, ix + inp_w, iy + inp_h), fill=(240, 240, 240), outline=(120, 120, 120))
            d.rectangle((ix, iy, ix + inp_w, iy + 20), fill=(255, 255, 255), outline=(160, 160, 160))
            d.text((ix + 8, iy + 2), "Pebble", fill=(30, 30, 30), font=pil_small_font)
            # teach_frame row
            d.text((ix + 8, iy + 28), teach_lbl, fill=(17, 17, 17), font=pil_small_font)
            lx = ix + 8 + len(teach_lbl) * 6 + 6
            d.rectangle((lx, iy + 26, ix + inp_w - 86, iy + 48), fill=(255, 255, 255), outline=(130, 130, 130))
            d.rectangle((ix + inp_w - 80, iy + 26, ix + inp_w - 44, iy + 48), fill=(225, 225, 225), outline=(130, 130, 130))
            d.text((ix + inp_w - 72, iy + 28), "Lưu", fill=(17, 17, 17), font=pil_small_font)
            d.rectangle((ix + inp_w - 40, iy + 26, ix + inp_w - 6, iy + 48), fill=(225, 225, 225), outline=(130, 130, 130))
            d.text((ix + inp_w - 34, iy + 28), "Hủy", fill=(17, 17, 17), font=pil_small_font)
            # input row
            d.rectangle((ix + 8, iy + 56, ix + inp_w - 116, iy + 80), fill=(255, 255, 255), outline=(130, 130, 130))
            d.rectangle((ix + inp_w - 110, iy + 56, ix + inp_w - 62, iy + 80), fill=(225, 225, 225), outline=(130, 130, 130))
            d.text((ix + inp_w - 96, iy + 59), "Gửi", fill=(17, 17, 17), font=pil_small_font)
            d.rectangle((ix + inp_w - 56, iy + 56, ix + inp_w - 6, iy + 80), fill=(225, 225, 225), outline=(130, 130, 130))
            d.text((ix + inp_w - 52, iy + 59), "Nhật ký", fill=(17, 17, 17), font=pil_small_font)
            d.line((ix + 10, by + im_shrunk.height, ix + 10, iy), fill=(30, 140, 60), width=2)
            cell.save(detail_dir / f"05_{j}_teach_open.png")
            rows_data.append((tag, cell))
    finally:
        root.destroy()

    cols, rows_n = 2, 5
    sheet_w = cols * cell_w
    sheet_h = rows_n * (cell_h + label_h)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (244, 244, 244))
    draw = ImageDraw.Draw(sheet)
    for idx, (lbl, cell) in enumerate(rows_data):
        r, c = divmod(idx, cols)
        x0 = c * cell_w
        y0 = r * (cell_h + label_h)
        draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + label_h - 1), fill=(236, 236, 236), outline=(198, 198, 198))
        draw.text((x0 + 8, y0 + 5), lbl, fill=(17, 17, 17), font=pil_label_font)
        sheet.paste(cell, (x0, y0 + label_h))
        draw.rectangle((x0, y0 + label_h, x0 + cell_w - 1, y0 + label_h + cell_h - 1), outline=(198, 198, 198))

    out_path = slice_dir / "SEND_ME.png"
    sheet.save(out_path, format="PNG")
    print(f"saved {out_path} ({sheet_w}x{sheet_h})")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Render my_pet expression previews into design/preview/<slice>/")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p16 = sub.add_parser("sheet16", help="Render 4x4 full expression sheet into design/preview/<slice>/SEND_ME.png")
    p16.add_argument("--slice", default="4a.1.2", help="Target slice subfolder name under design/preview/")
    p16.add_argument(
        "--snout-zoom",
        action="store_true",
        help="Also save 3x nearest-neighbor snout zoom strip for the 9 primaries into detail/snout_zoom_3x.png",
    )
    pw4 = sub.add_parser("walk4", help="Render 4-phase strolling stride sheet + APNGs into design/preview/<slice>/")
    pw4.add_argument("--slice", default="4a.5", help="Target slice subfolder name under design/preview/")
    ps13 = sub.add_parser("sprite13", help="Render 1 sample sprite across 13 states + walk hop/mirror")
    ps13.add_argument("--slice", default="4d.1", help="Target slice subfolder name under design/preview/")
    pc1 = sub.add_parser("climb4c1", help="Render 4x4 climb_up/climb_down preview sheet + 4 APNGs")
    pc1.add_argument("--slice", default="4c.1", help="Target slice subfolder name under design/preview/")
    pc11 = sub.add_parser("climb4c11", help="Render 4x4 slip/land/recover preview sheet + 4 APNGs")
    pc11.add_argument("--slice", default="4c.1.1", help="Target slice subfolder name under design/preview/")
    pd13 = sub.add_parser("drop4c13", help="Render 5x4 drop/down/get_up/react preview sheet + 5 APNGs")
    pd13.add_argument("--slice", default="4c.1.3", help="Target slice subfolder name under design/preview/")
    pd131 = sub.add_parser("drop4c131", help="Render 6x8 drop-fall mirror & eye PA-A/PA-B preview sheet")
    pd131.add_argument("--slice", default="4c.1.3.1", help="Target slice subfolder name under design/preview/")
    ps132 = sub.add_parser("slip4c132", help="Render 9x16 wall-slip continuity strip preview sheet")
    ps132.add_argument("--slice", default="4c.1.3.2", help="Target slice subfolder name under design/preview/")
    pb4e1 = sub.add_parser("bubble4e1", help="Render 4x2 comic speech bubble states preview sheet (slice-4e.1)")
    pb4e1.add_argument("--slice", default="4e.1", help="Target slice subfolder name under design/preview/")
    pb4e11 = sub.add_parser("bubble4e11", help="Render before/after one-shot action pills preview (slice-4e.1.1)")
    pb4e11.add_argument("--slice", default="4e.1.1", help="Target slice subfolder name under design/preview/")
    args = parser.parse_args()
    if args.cmd == "sheet16":
        generate_sheet16(args.slice, snout_zoom=args.snout_zoom)
    elif args.cmd == "walk4":
        generate_walk4(args.slice)
    elif args.cmd == "sprite13":
        generate_sprite13(args.slice)
    elif args.cmd == "climb4c1":
        generate_climb4c1(args.slice)
    elif args.cmd == "climb4c11":
        generate_climb4c11(args.slice)
    elif args.cmd == "drop4c13":
        generate_drop4c13(args.slice)
    elif args.cmd == "drop4c131":
        generate_drop4c131(args.slice)
    elif args.cmd == "slip4c132":
        generate_slip4c132(args.slice)
    elif args.cmd == "bubble4e1":
        generate_bubble4e1(args.slice)
    elif args.cmd == "bubble4e11":
        generate_bubble4e11(args.slice)


def _rgb_rows_to_pil(rows: list[bytes], width: int, height: int):
    from PIL import Image

    return Image.frombytes("RGB", (width, height), b"".join(rows))


def _composite_colorkey_alpha(bubble_im, bg_rgb: tuple[int, int, int], alpha: float):
    """Replace TRANSPARENT_KEY pixels with alpha=0 and blend remaining bubble at given alpha."""
    from PIL import Image

    key_rgb = tuple(int(cfg.TRANSPARENT_KEY.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    rgba = bubble_im.convert("RGBA")
    px = rgba.load()
    w, h = rgba.size
    a_val = max(0, min(255, round(255.0 * float(alpha))))
    for y in range(h):
        for x in range(w):
            r, g, b, _a = px[x, y]
            # Exact colorkey (allow tiny +/-2 GDI rounding margin on magenta key)
            if abs(r - key_rgb[0]) <= 2 and abs(g - key_rgb[1]) <= 2 and abs(b - key_rgb[2]) <= 2:
                px[x, y] = (0, 0, 0, 0)
            else:
                px[x, y] = (r, g, b, a_val)
    bg = Image.new("RGBA", (w, h), (*bg_rgb, 255))
    return Image.alpha_composite(bg, rgba).convert("RGB")


def generate_bubble4e1(slice_name: str = "4e.1") -> Path:
    """Render 8 labeled comic bubble preview cells for slice-4e.1 into design/preview/<slice>/SEND_ME.png."""
    from tkinter import font as tkfont

    from PIL import Image, ImageDraw, ImageFont

    from ui import bubble_view

    slice_dir = PROJECT_DIR / "design" / "preview" / slice_name
    detail_dir = slice_dir / "detail"
    slice_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)

    bg_rgb = (224, 228, 234)
    cell_w, cell_h, label_h = 440, 290, 28
    pet_size = 128

    try:
        pil_label_font = ImageFont.truetype("segoeui.ttf", 14)
    except Exception:
        pil_label_font = ImageFont.load_default()
    try:
        pil_input_font = ImageFont.truetype("segoeui.ttf", 13)
    except Exception:
        pil_input_font = ImageFont.load_default()

    root = tk.Tk()
    root.configure(bg=cfg.TRANSPARENT_KEY)
    root.overrideredirect(True)
    root.geometry("460x320+40+40")
    try:
        root.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
    except tk.TclError:
        pass

    b_font = tkfont.Font(root=root, family=cfg.BUBBLE_FONT_FAMILY, size=-cfg.BUBBLE_FONT_BASE_PX)
    p_font = tkfont.Font(root=root, family=cfg.BUBBLE_FONT_FAMILY, size=-cfg.BUBBLE_PILL_FONT_BASE_PX)

    # Helper to render Pebble sprite on neutral bg (no colorkey on preview pet canvas)
    pet_bg_hex = f"#{bg_rgb[0]:02x}{bg_rgb[1]:02x}{bg_rgb[2]:02x}"
    pet_top = tk.Toplevel(root)
    pet_top.overrideredirect(True)
    pet_top.geometry(f"{pet_size}x{pet_size}+40+40")
    pet_canvas_w = tk.Canvas(pet_top, width=pet_size, height=pet_size, bg=pet_bg_hex, highlightthickness=0, bd=0)
    pet_canvas_w.pack()
    pet_state = BodyState.from_expression_dict(expressions.get_expression("vui"))
    pet_canvas.draw_pet(pet_canvas_w, pet_state, phase=2, facing=1, blink=False)
    pet_top.update_idletasks()
    pet_top.update()
    pet_im = _rgb_rows_to_pil(capture_hwnd_rgb(pet_canvas_w.winfo_id(), pet_size, pet_size), pet_size, pet_size)
    pet_top.destroy()

    def render_bubble_tile(
        text: str,
        *,
        tail_side: str = "bottom",
        tail_ratio: float = 0.5,
        show_x: bool = False,
        alpha: float = 1.0,
        pill_labels: list[str] | None = None,
    ):
        top = tk.Toplevel(root)
        top.overrideredirect(True)
        top.configure(bg=cfg.TRANSPARENT_KEY)
        top.geometry("+60+60")
        canv = tk.Canvas(top, bg=cfg.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        canv.pack()
        act_frame = tk.Frame(canv, bg=cfg.COLOR_BUBBLE_BG, bd=0, highlightthickness=0)
        act_size = (0, 0)
        if pill_labels:
            for idx, plbl in enumerate(pill_labels):
                tk.Button(
                    act_frame,
                    text=plbl,
                    bg=cfg.BUBBLE_PILL_BG,
                    fg=cfg.BUBBLE_PILL_FG,
                    font=p_font,
                    relief=tk.SOLID,
                    bd=1,
                    padx=7,
                    pady=2,
                    highlightthickness=0,
                ).pack(side=tk.LEFT, padx=(0 if idx == 0 else cfg.BUBBLE_PILL_GAP, 0))
            act_frame.update_idletasks()
            act_size = (int(act_frame.winfo_reqwidth()), int(act_frame.winfo_reqheight()))
        disp, was_trunc = bubble_view.truncate_bubble_text(
            text,
            max_lines=cfg.BUBBLE_MAX_LINES,
            max_chars=cfg.BUBBLE_MAX_CHARS,
            max_width_px=cfg.BUBBLE_MAX_WIDTH,
            measure_fn=b_font.measure,
            approx_chars_per_line=cfg.BUBBLE_APPROX_CHARS_PER_LINE,
        )
        info = bubble_view.render_comic_bubble_canvas(
            canv,
            disp,
            font=b_font,
            dpi_scale=1.0,
            tail_side=tail_side,
            tail_anchor_ratio=tail_ratio,
            show_close_x=show_x,
            actions_widget=(act_frame if pill_labels else None),
            actions_size=act_size,
        )
        bw, bh = int(info["total_w"]), int(info["total_h"])
        top.geometry(f"{bw}x{bh}+60+60")
        top.update_idletasks()
        top.update()
        # Ensure PrintWindow captures full embedded buttons cleanly
        time.sleep(0.05)
        top.update()
        rows = capture_hwnd_rgb(top.winfo_id(), bw, bh)
        raw_im = _rgb_rows_to_pil(rows, bw, bh)
        comp = _composite_colorkey_alpha(raw_im, bg_rgb, alpha)
        top.destroy()
        return comp, was_trunc

    def draw_mock_input_win(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int) -> None:
        # Mock existing -toolwindow input_win strictly for non-overlap visual check
        draw.rectangle((x, y, x + w, y + h), fill=(240, 240, 240), outline=(120, 120, 120), width=1)
        draw.rectangle((x, y, x + w, y + 22), fill=(255, 255, 255), outline=(160, 160, 160), width=1)
        draw.text((x + 8, y + 3), "Pebble", fill=(30, 30, 30), font=pil_input_font)
        draw.rectangle((x + 8, y + 32, x + w - 122, y + 58), fill=(255, 255, 255), outline=(140, 140, 140), width=1)
        draw.text((x + 14, y + 37), "Gõ tin nhắn...", fill=(130, 130, 130), font=pil_input_font)
        draw.rectangle((x + w - 116, y + 32, x + w - 64, y + 58), fill=(225, 225, 225), outline=(140, 140, 140), width=1)
        draw.text((x + w - 102, y + 37), "Gửi", fill=(20, 20, 20), font=pil_input_font)
        draw.rectangle((x + w - 58, y + 32, x + w - 8, y + 58), fill=(225, 225, 225), outline=(140, 140, 140), width=1)
        draw.text((x + w - 54, y + 37), "Nhật ký", fill=(20, 20, 20), font=pil_input_font)

    long_vn = (
        "Ẩ Ở Ứ Ế Ổ! ẨM THỰC Ở ĐÂY ỔN ÁP QUÁ! Hôm nay con học được nhiều từ mới lắm, "
        "ví dụ như con mèo, quyển sách, bầu trời xanh và tiếng mưa rơi ngoài cửa sổ buổi chiều. "
        "Bạn muốn kể thêm chuyện gì cho con nghe hôm nay nữa không nào?"
    )

    specs = [
        (
            "1. Đủ chữ — đuôi dưới (trên pet)",
            "01_bottom_tail",
            "Chào bạn! Hôm nay trời đẹp quá nè.",
            dict(tail_side="bottom", tail_ratio=0.5, show_x=False, alpha=1.0),
            "above_pet",
        ),
        (
            "2. Đủ chữ — đuôi trên (dưới pet)",
            "02_top_tail",
            "Pebble đang ở gần mép trên nên đuôi lật lên chỉ về pet!",
            dict(tail_side="top", tail_ratio=0.5, show_x=False, alpha=1.0),
            "below_pet",
        ),
        (
            "3. Đang mờ (alpha = 0.65)",
            "03_fade_065",
            "Bong bóng đang mờ dần ở giây cuối...",
            dict(tail_side="bottom", tail_ratio=0.5, show_x=False, alpha=0.65),
            "above_pet",
        ),
        (
            "4. Đang mờ (alpha = 0.30)",
            "04_fade_030",
            "Bong bóng đang mờ dần ở giây cuối...",
            dict(tail_side="bottom", tail_ratio=0.5, show_x=False, alpha=0.30),
            "above_pet",
        ),
        (
            "5. Cắt \"…\" (>4 dòng/>160 ký tự, dấu Ẩ Ở Ứ Ế Ổ)",
            "05_truncated_vn",
            long_vn,
            dict(tail_side="bottom", tail_ratio=0.5, show_x=False, alpha=1.0),
            "above_pet",
        ),
        (
            "6. Hover: sáng 100% + hiện nút × ở góc",
            "06_hover_close_x",
            "Rê chuột vào sẽ dừng mờ và hiện nút × góc trên phải!",
            dict(tail_side="bottom", tail_ratio=0.5, show_x=True, alpha=1.0),
            "above_pet",
        ),
        (
            "7. Nút ngữ cảnh (Đúng/Sai rồi) + ô chat mở dưới",
            "07_actions_reply_input",
            "Hôm nay bạn vui không? Câu này con trả lời ổn chưa?",
            dict(tail_side="bottom", tail_ratio=0.5, show_x=True, alpha=1.0, pill_labels=["Đúng", "Sai rồi"]),
            "with_input",
        ),
        (
            "8. Nút ngữ cảnh (Dạy nghĩa/Khen/Chửi) + ô chat dưới",
            "08_actions_askword_input",
            "Từ \"dễ thương\" là gì ạ?",
            dict(
                tail_side="bottom",
                tail_ratio=0.5,
                show_x=True,
                alpha=1.0,
                pill_labels=["Dạy nghĩa", "Là lời khen", "Là lời chửi"],
            ),
            "with_input",
        ),
    ]

    tiles = []
    try:
        for lbl, fname, text, opts, layout in specs:
            b_im, was_trunc = render_bubble_tile(text, **opts)
            if fname == "05_truncated_vn" and not was_trunc:
                raise RuntimeError("Expected 05_truncated_vn to be truncated")
            cell = Image.new("RGB", (cell_w, cell_h), bg_rgb)
            draw = ImageDraw.Draw(cell)
            bw, bh = b_im.size
            if layout == "above_pet":
                px = (cell_w - pet_size) // 2
                py = cell_h - pet_size - 8
                bx = (cell_w - bw) // 2
                by = max(8, py - bh - 4)
                cell.paste(pet_im, (px, py))
                cell.paste(b_im, (bx, by))
            elif layout == "below_pet":
                px = (cell_w - pet_size) // 2
                py = 10
                bx = (cell_w - bw) // 2
                by = min(cell_h - bh - 8, py + pet_size + 4)
                cell.paste(pet_im, (px, py))
                cell.paste(b_im, (bx, by))
            elif layout == "with_input":
                inp_w, inp_h = 340, 72
                ix = (cell_w - inp_w) // 2
                iy = cell_h - inp_h - 10
                # Put small pet peek above right or center-left to illustrate avoid_rect
                bx = (cell_w - bw) // 2
                by = max(8, iy - bh - cfg.BUBBLE_GAP_PX)
                cell.paste(b_im, (bx, by))
                draw_mock_input_win(draw, ix, iy, inp_w, inp_h)
                # Label gap clearance
                draw.line((ix + 10, by + bh, ix + 10, iy), fill=(30, 140, 60), width=2)
                draw.text((ix + 16, by + bh - 6), f"khe {iy - (by + bh)}px", fill=(20, 110, 45), font=pil_input_font)

            tile_path = detail_dir / f"{fname}.png"
            cell.save(tile_path, format="PNG")
            tiles.append((lbl, cell))
    finally:
        root.destroy()

    cols, rows_n = 2, 4
    sheet_w = cols * cell_w
    sheet_h = rows_n * (cell_h + label_h)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (244, 244, 244))
    draw = ImageDraw.Draw(sheet)
    for idx, (lbl, cell) in enumerate(tiles):
        r, c = divmod(idx, cols)
        x0 = c * cell_w
        y0 = r * (cell_h + label_h)
        draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + label_h - 1), fill=(236, 236, 236), outline=(198, 198, 198))
        draw.text((x0 + 10, y0 + 5), lbl, fill=(17, 17, 17), font=pil_label_font)
        sheet.paste(cell, (x0, y0 + label_h))
        draw.rectangle((x0, y0 + label_h, x0 + cell_w - 1, y0 + label_h + cell_h - 1), outline=(198, 198, 198))

    out_path = slice_dir / "SEND_ME.png"
    sheet.save(out_path, format="PNG")
    print(f"saved {out_path} ({sheet_w}x{sheet_h})")
    return out_path


def generate_bubble4e11(slice_name: str = "4e.1.1") -> Path:
    """Render BEFORE vs AFTER one-shot action pills for all 4 kinds + open teach_frame panel."""
    from tkinter import font as tkfont

    from PIL import Image, ImageDraw, ImageFont

    from ui import bubble_view

    slice_dir = PROJECT_DIR / "design" / "preview" / slice_name
    detail_dir = slice_dir / "detail"
    slice_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)

    bg_rgb = (224, 228, 234)
    cell_w, cell_h, label_h = 430, 175, 28
    try:
        pil_label_font = ImageFont.truetype("segoeui.ttf", 13)
    except Exception:
        pil_label_font = ImageFont.load_default()
    try:
        pil_small_font = ImageFont.truetype("segoeui.ttf", 12)
    except Exception:
        pil_small_font = ImageFont.load_default()

    root = tk.Tk()
    root.withdraw()
    b_font = tkfont.Font(root=root, family=cfg.BUBBLE_FONT_FAMILY, size=-cfg.BUBBLE_FONT_BASE_PX)
    p_font = tkfont.Font(root=root, family=cfg.BUBBLE_FONT_FAMILY, size=-cfg.BUBBLE_PILL_FONT_BASE_PX)

    def render_bubble(text: str, pill_labels: list[str] | None):
        top = tk.Toplevel(root)
        top.overrideredirect(True)
        top.configure(bg=cfg.TRANSPARENT_KEY)
        top.geometry("+60+60")
        canv = tk.Canvas(top, bg=cfg.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        canv.pack()
        act_frame = tk.Frame(canv, bg=cfg.COLOR_BUBBLE_BG, bd=0, highlightthickness=0)
        act_size = (0, 0)
        if pill_labels:
            for idx, plbl in enumerate(pill_labels):
                tk.Button(
                    act_frame,
                    text=plbl,
                    bg=cfg.BUBBLE_PILL_BG,
                    fg=cfg.BUBBLE_PILL_FG,
                    font=p_font,
                    relief=tk.SOLID,
                    bd=1,
                    padx=7,
                    pady=2,
                    highlightthickness=0,
                ).pack(side=tk.LEFT, padx=(0 if idx == 0 else cfg.BUBBLE_PILL_GAP, 0))
            act_frame.update_idletasks()
            act_size = (int(act_frame.winfo_reqwidth()), int(act_frame.winfo_reqheight()))
        disp, _ = bubble_view.truncate_bubble_text(
            text,
            max_lines=cfg.BUBBLE_MAX_LINES,
            max_chars=cfg.BUBBLE_MAX_CHARS,
            max_width_px=cfg.BUBBLE_MAX_WIDTH,
            measure_fn=b_font.measure,
        )
        info = bubble_view.render_comic_bubble_canvas(
            canv,
            disp,
            font=b_font,
            dpi_scale=1.0,
            tail_side="bottom",
            tail_anchor_ratio=0.5,
            show_close_x=False,
            actions_widget=(act_frame if pill_labels else None),
            actions_size=act_size,
        )
        bw, bh = int(info["total_w"]), int(info["total_h"])
        top.geometry(f"{bw}x{bh}+60+60")
        top.update_idletasks()
        top.update()
        time.sleep(0.06)
        top.update()
        raw_im = _rgb_rows_to_pil(capture_hwnd_rgb(top.winfo_id(), bw, bh), bw, bh)
        comp = _composite_colorkey_alpha(raw_im, bg_rgb, 1.0)
        top.destroy()
        return comp, bh

    cases = [
        ("chat_reply", "Dạ, con chào bạn ạ!", ["Đúng", "Sai rồi"]),
        ("chat_unknown", "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>", ["Dạy con"]),
        ("ask_word", "Từ \"dễ thương\" là gì ạ?", ["Dạy nghĩa", "Là lời khen", "Là lời chửi"]),
        ("rule_reaction", "Mình giữ luật đi ngủ sớm nhé?", ["Giữ luật", "Chiều"]),
    ]

    rows_data: list[tuple[str, Image.Image]] = []
    try:
        for idx, (kind, text, pills) in enumerate(cases, 1):
            im_before, h_before = render_bubble(text, pills)
            im_after, h_after = render_bubble(text, None)
            dur_ms = bubble_view.compute_bubble_duration_ms(text, has_actions=False)

            c_bef = Image.new("RGB", (cell_w, cell_h), bg_rgb)
            c_bef.paste(im_before, ((cell_w - im_before.width) // 2, (cell_h - im_before.height) // 2))
            c_bef.save(detail_dir / f"0{idx}_before_{kind}.png")
            rows_data.append((f"{idx}A. TRƯỚC ({kind}) — h={h_before}px, giữ 30 s", c_bef))

            c_aft = Image.new("RGB", (cell_w, cell_h), bg_rgb)
            c_aft.paste(im_after, ((cell_w - im_after.width) // 2, (cell_h - im_after.height) // 2))
            c_aft.save(detail_dir / f"0{idx}_after_{kind}.png")
            delta = h_before - h_after
            rows_data.append((f"{idx}B. SAU bấm ({kind}) — h={h_after}px (-{delta}px), về {dur_ms/1000:.1f} s", c_aft))

        # Row 5: Combined teach_frame open view (left: Sai rồi clicked; right: Dạy nghĩa clicked)
        for j, (tag, b_text, teach_lbl) in enumerate(
            [
                ("5A. Đã bấm 'Sai rồi': bong bóng co lại, hết nút Đúng!", "Dạ, con chào bạn ạ!", "Câu đúng:"),
                ("5B. Đã bấm 'Dạy nghĩa': ẩn hết 3 nút ngay (Q-B)", "Từ \"dễ thương\" là gì ạ?", "dễ thương là:"),
            ]
        ):
            im_shrunk, _ = render_bubble(b_text, None)
            cell = Image.new("RGB", (cell_w, cell_h), bg_rgb)
            d = ImageDraw.Draw(cell)
            inp_w, inp_h = 340, 88
            ix = (cell_w - inp_w) // 2
            iy = cell_h - inp_h - 6
            bx = (cell_w - im_shrunk.width) // 2
            by = max(4, iy - im_shrunk.height - cfg.BUBBLE_GAP_PX)
            cell.paste(im_shrunk, (bx, by))
            # Draw mock -toolwindow input_win with teach_frame open
            d.rectangle((ix, iy, ix + inp_w, iy + inp_h), fill=(240, 240, 240), outline=(120, 120, 120))
            d.rectangle((ix, iy, ix + inp_w, iy + 20), fill=(255, 255, 255), outline=(160, 160, 160))
            d.text((ix + 8, iy + 2), "Pebble", fill=(30, 30, 30), font=pil_small_font)
            # teach_frame row
            d.text((ix + 8, iy + 28), teach_lbl, fill=(17, 17, 17), font=pil_small_font)
            lx = ix + 8 + len(teach_lbl) * 6 + 6
            d.rectangle((lx, iy + 26, ix + inp_w - 86, iy + 48), fill=(255, 255, 255), outline=(130, 130, 130))
            d.rectangle((ix + inp_w - 80, iy + 26, ix + inp_w - 44, iy + 48), fill=(225, 225, 225), outline=(130, 130, 130))
            d.text((ix + inp_w - 72, iy + 28), "Lưu", fill=(17, 17, 17), font=pil_small_font)
            d.rectangle((ix + inp_w - 40, iy + 26, ix + inp_w - 6, iy + 48), fill=(225, 225, 225), outline=(130, 130, 130))
            d.text((ix + inp_w - 34, iy + 28), "Hủy", fill=(17, 17, 17), font=pil_small_font)
            # input row
            d.rectangle((ix + 8, iy + 56, ix + inp_w - 116, iy + 80), fill=(255, 255, 255), outline=(130, 130, 130))
            d.rectangle((ix + inp_w - 110, iy + 56, ix + inp_w - 62, iy + 80), fill=(225, 225, 225), outline=(130, 130, 130))
            d.text((ix + inp_w - 96, iy + 59), "Gửi", fill=(17, 17, 17), font=pil_small_font)
            d.rectangle((ix + inp_w - 56, iy + 56, ix + inp_w - 6, iy + 80), fill=(225, 225, 225), outline=(130, 130, 130))
            d.text((ix + inp_w - 52, iy + 59), "Nhật ký", fill=(17, 17, 17), font=pil_small_font)
            d.line((ix + 10, by + im_shrunk.height, ix + 10, iy), fill=(30, 140, 60), width=2)
            cell.save(detail_dir / f"05_{j}_teach_open.png")
            rows_data.append((tag, cell))
    finally:
        root.destroy()

    cols, rows_n = 2, 5
    sheet_w = cols * cell_w
    sheet_h = rows_n * (cell_h + label_h)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (244, 244, 244))
    draw = ImageDraw.Draw(sheet)
    for idx, (lbl, cell) in enumerate(rows_data):
        r, c = divmod(idx, cols)
        x0 = c * cell_w
        y0 = r * (cell_h + label_h)
        draw.rectangle((x0, y0, x0 + cell_w - 1, y0 + label_h - 1), fill=(236, 236, 236), outline=(198, 198, 198))
        draw.text((x0 + 8, y0 + 5), lbl, fill=(17, 17, 17), font=pil_label_font)
        sheet.paste(cell, (x0, y0 + label_h))
        draw.rectangle((x0, y0 + label_h, x0 + cell_w - 1, y0 + label_h + cell_h - 1), outline=(198, 198, 198))

    out_path = slice_dir / "SEND_ME.png"
    sheet.save(out_path, format="PNG")
    print(f"saved {out_path} ({sheet_w}x{sheet_h})")
    return out_path


if __name__ == "__main__":
    main()
