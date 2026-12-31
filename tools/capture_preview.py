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
    ps4e2 = sub.add_parser("stone4e2plan", help="Render smooth rounded cobblestone stone skin v2 mockup (4e.2-plan)")
    ps4e2.add_argument("--slice", default="4e.2-plan", help="Target slice subfolder name under design/preview/")
    ps4f = sub.add_parser("settings4fplan", help="Render cleaned slice-4f settings window mockup (4f-plan)")
    ps4f.add_argument("--slice", default="4f-plan", help="Target slice subfolder name under design/preview/")
    pf4e2 = sub.add_parser("frames4e2", help="Render 6 distinct WindowSkin frame styles S1..S6 (stdlib only)")
    pf4e2.add_argument("--slice", default="4e.2-frames", help="Target slice subfolder name under design/preview/")
    pi4e2 = sub.add_parser("input4e2", help="Capture real PetBodyWindow input_win 4 modes on light & dark bg")
    pi4e2.add_argument("--slice", default="4e.2", help="Target slice subfolder name under design/preview/")
    pi4e21 = sub.add_parser("input4e21", help="Capture slice-4e.2.1 chat bubbles & pebble PNG buttons")
    pi4e21.add_argument("--slice", default="4e.2.1", help="Target slice subfolder name under design/preview/")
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
    elif args.cmd == "stone4e2plan":
        generate_stone4e2plan(args.slice)
    elif args.cmd == "settings4fplan":
        generate_settings4fplan(args.slice)
    elif args.cmd == "frames4e2":
        generate_frames4e2(args.slice)
    elif args.cmd == "input4e2":
        generate_input4e2(args.slice)
    elif args.cmd == "input4e21":
        generate_input4e21(args.slice)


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


def _edge_rng_v2(base_seed: int, tag: str):
    import hashlib
    import random

    h = hashlib.sha256(f"{base_seed}:{tag}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


def _chaikin_closed(pts: list[tuple[float, float]], iterations: int = 2) -> list[tuple[float, float]]:
    cur = list(pts)
    for _ in range(max(0, iterations)):
        nxt: list[tuple[float, float]] = []
        n = len(cur)
        for i in range(n):
            p0 = cur[i]
            p1 = cur[(i + 1) % n]
            nxt.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
            nxt.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
        cur = nxt
    return cur


def _is_convex_with_min_angle(pts: list[tuple[float, float]], min_angle_deg: float = 120.0) -> bool:
    """Return True iff closed polygon is strictly convex and every interior angle > min_angle_deg."""
    import math

    n = len(pts)
    if n < 3:
        return False
    sign = 0
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        v1x, v1y = p0[0] - p1[0], p0[1] - p1[1]
        v2x, v2y = p2[0] - p1[0], p2[1] - p1[1]
        cross = v1x * v2y - v1y * v2x
        if abs(cross) < 1e-6:
            return False
        cur_s = 1 if cross > 0 else -1
        if sign == 0:
            sign = cur_s
        elif cur_s != sign:
            return False
        l1 = math.hypot(v1x, v1y)
        l2 = math.hypot(v2x, v2y)
        if l1 < 1e-6 or l2 < 1e-6:
            return False
        cos_a = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (l1 * l2)))
        ang = math.degrees(math.acos(cos_a))
        if ang <= min_angle_deg:
            return False
    return True


def _superellipse_point(theta: float, rx: float, ry: float, exponent: float) -> tuple[float, float]:
    import math

    c = math.cos(theta)
    s = math.sin(theta)
    inv_p = 2.0 / max(1.5, float(exponent))
    x = math.copysign(abs(c) ** inv_p, c) * rx
    y = math.copysign(abs(s) ** inv_p, s) * ry
    return x, y


def _make_smooth_pebble(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    rot_deg: float,
    rng,
    *,
    exponent: float = 2.4,
    n_ctrl: int | None = None,
) -> dict[str, object]:
    """Generate a convex smooth river-pebble polygon (Chaikin 2 passes, min angle > 120°)."""
    import math

    rot_rad = math.radians(rot_deg)
    cos_r = math.cos(rot_rad)
    sin_r = math.sin(rot_rad)
    ctrl_n = n_ctrl if n_ctrl is not None else rng.randint(8, 10)

    def _transform(local_pts: list[tuple[float, float]], scale_x: float = 1.0, scale_y: float = 1.0, ox: float = 0.0, oy: float = 0.0) -> list[float]:
        out: list[float] = []
        for lx, ly in local_pts:
            sx = lx * scale_x + ox
            sy = ly * scale_y + oy
            px = cx + sx * cos_r - sy * sin_r
            py = cy + sx * sin_r + sy * cos_r
            out.append(round(px, 2))
            out.append(round(py, 2))
        return out

    # Retry deterministically from same RNG, damping low-freq harmonic amplitude if needed.
    chosen_local: list[tuple[float, float]] | None = None
    for attempt in range(18):
        amp_scale = max(0.0, 1.0 - attempt * 0.08)
        a1 = rng.uniform(0.015, 0.032) * amp_scale
        a2 = rng.uniform(0.010, 0.025) * amp_scale
        a3 = rng.uniform(0.004, 0.012) * amp_scale
        p1 = rng.uniform(0.0, math.tau)
        p2 = rng.uniform(0.0, math.tau)
        p3 = rng.uniform(0.0, math.tau)
        # Keep superellipse gentle on retries so interior angles remain > 120 deg
        cur_exp = exponent if attempt < 8 else min(exponent, 2.3)
        ctrl: list[tuple[float, float]] = []
        for i in range(ctrl_n):
            theta = (i / ctrl_n) * math.tau
            bx, by = _superellipse_point(theta, rx, ry, cur_exp)
            mod = 1.0 + (
                a1 * math.sin(theta + p1)
                + a2 * math.sin(2.0 * theta + p2)
                + a3 * math.sin(3.0 * theta + p3)
            )
            mod = max(0.94, min(1.06, mod))
            ctrl.append((bx * mod, by * mod))
        smooth = _chaikin_closed(ctrl, iterations=2)
        if _is_convex_with_min_angle(smooth, min_angle_deg=120.0):
            chosen_local = smooth
            break

    if chosen_local is None:
        # Guaranteed convex fallback oval (2 passes Chaikin)
        ctrl = [_superellipse_point((i / 10) * math.tau, rx, ry, 2.0) for i in range(10)]
        chosen_local = _chaikin_closed(ctrl, iterations=2)

    base_flat = _transform(chosen_local)
    # Top-left rounded highlight = ~0.58 scaled copy of the EXACT same pebble polygon
    hi_flat = _transform(chosen_local, scale_x=0.56, scale_y=0.52, ox=-rx * 0.16, oy=-ry * 0.18)
    # Subtle lower dark crescent = smooth squashed oval nestled cleanly inside lower belly
    cres_ctrl = [_superellipse_point((i / 10) * math.tau, rx * 0.68, ry * 0.28, 2.0) for i in range(10)]
    cres_smooth = _chaikin_closed(cres_ctrl, iterations=1)
    sh_flat = _transform(cres_smooth, ox=rx * 0.04, oy=ry * 0.44)

    # 2-3 tiny mineral speckles (1-2 px) strictly inside central area
    speckles: list[tuple[float, float, float, bool]] = []
    n_sp = rng.randint(2, 3)
    for _ in range(n_sp):
        sx = rng.uniform(-rx * 0.45, rx * 0.45)
        sy = rng.uniform(-ry * 0.35, ry * 0.35)
        px = cx + sx * cos_r - sy * sin_r
        py = cy + sx * sin_r + sy * cos_r
        sr = rng.uniform(0.65, 1.05)
        speckles.append((round(px, 1), round(py, 1), round(sr, 2), bool(rng.random() < 0.5)))

    return {
        "base": base_flat,
        "highlight": hi_flat,
        "shadow": sh_flat,
        "speckles": speckles,
        "min_angle_ok": _is_convex_with_min_angle(chosen_local, min_angle_deg=120.0),
    }


def _build_smooth_stone_frame_v2(
    inner_w: int,
    inner_h: int,
    *,
    seed: int = 42,
    variant: str = "A",
    scale: float = 1.0,
    exponent: float = 2.4,
) -> dict[str, object]:
    """Pure v2 smooth rounded cobblestone frame builder (no Tk required)."""
    import math
    import random

    tones = [
        ("#8b8b8b", "#a1a1a1", "#767676"),
        ("#7e7e7e", "#969696", "#6a6a6a"),
        ("#979797", "#adadad", "#808080"),
        ("#858585", "#9d9d9d", "#707070"),
        ("#909090", "#a7a7a7", "#797979"),
    ]
    corner_tones = [
        ("#9b9b9b", "#b2b2b2", "#838383"),
        ("#929292", "#a9a9a9", "#7b7b7b"),
    ]
    mortar_color = "#4a4a4a"
    outline_color = "#111111"

    band = round(18 * scale)
    extra_top = round(14 * scale) if variant == "B" else round(7 * scale)
    protrude_pad = round(7 * scale)
    inset_l = protrude_pad + band
    inset_r = protrude_pad + band
    inset_t = protrude_pad + extra_top + band
    inset_b = protrude_pad + band
    total_w = int(inner_w + inset_l + inset_r)
    total_h = int(inner_h + inset_t + inset_b)
    ix0, iy0 = inset_l, inset_t
    ix1, iy1 = inset_l + inner_w, inset_t + inner_h
    outline_w = max(1, round(2.0 * scale))

    # Rounded mortar band polygon backing the entire frame (lighter than outline #111111)
    mr = _edge_rng_v2(seed, f"mortar_{variant}")
    m_ctrl = [
        (ix0 - band * 0.90, iy0 - band * 0.88),
        ((ix0 + ix1) * 0.5, iy0 - band * (1.06 if variant == "B" else 0.90)),
        (ix1 + band * 0.90, iy0 - band * 0.88),
        (ix1 + band * 0.90, iy1 + band * 0.88),
        (ix0 - band * 0.90, iy1 + band * 0.88),
    ]
    mortar_pts = [round(c, 1) for p in _chaikin_closed(m_ctrl, 1) for c in p]
    _ = mr

    stones: list[dict[str, object]] = []

    def add_pebble(cx, cy, rx, ry, rot_deg, rng_s, pal=tones, ow=outline_w):
        # Clamp center softly so smooth Chaikin oval stays inside [2, total_w-2] x [2, total_h-2]
        cx = max(rx + 2.0, min(total_w - rx - 2.0, cx))
        cy = max(ry + 2.0, min(total_h - ry - 2.0, cy))
        bc, hc, sc = rng_s.choice(pal)
        peb = _make_smooth_pebble(cx, cy, rx, ry, rot_deg, rng_s, exponent=exponent)
        peb.update({"base_col": bc, "hi_col": hc, "sh_col": sc, "outline_w": ow})
        stones.append(peb)

    # Top edge (per-edge SHA-256 RNG -> invariant when inner_h changes!)
    rt = _edge_rng_v2(seed, f"top_{variant}")
    nom_w = 34.0 * scale
    x = ix0 + 8 * scale
    while x < ix1 - 10 * scale:
        sw = nom_w * rt.uniform(0.70, 1.40)
        sh = band * rt.uniform(0.80, 1.18)
        ratio = max(1.1, min(1.7, sw / max(1.0, sh)))
        rx = (sh * ratio) * 0.50
        ry = sh * 0.50
        cx = x + rx * 0.92
        if cx > ix1 - 8 * scale:
            break
        t_pos = (cx - ix0) / max(1.0, float(inner_w))
        if variant == "B" and abs(t_pos - 0.5) < 0.085:
            x += rx * 1.45
            continue
        perp = rt.uniform(-0.22, 0.20) * band
        cy = min(iy0 - ry * 0.72, (iy0 - band * 0.55) + perp)
        add_pebble(cx, cy, rx, ry, rt.uniform(-10.0, 10.0), rt)
        x += rx * rt.uniform(1.42, 1.72)

    # Bottom edge (per-edge SHA-256 RNG -> invariant when inner_h changes!)
    rb = _edge_rng_v2(seed, "bottom")
    x = ix0 + 8 * scale
    while x < ix1 - 10 * scale:
        sw = nom_w * rb.uniform(0.70, 1.40)
        sh = band * rb.uniform(0.80, 1.18)
        ratio = max(1.1, min(1.7, sw / max(1.0, sh)))
        rx = (sh * ratio) * 0.50
        ry = sh * 0.50
        cx = x + rx * 0.92
        if cx > ix1 - 8 * scale:
            break
        perp = rb.uniform(-0.20, 0.22) * band
        cy = max(iy1 + ry * 0.72, (iy1 + band * 0.55) + perp)
        add_pebble(cx, cy, rx, ry, rb.uniform(-10.0, 10.0), rb)
        x += rx * rb.uniform(1.42, 1.72)

    # Left edge (top-anchored deterministic RNG)
    rl = _edge_rng_v2(seed, "left")
    y = iy0 + 10 * scale
    while y < iy1 - 8 * scale:
        sw = band * rl.uniform(0.80, 1.18)
        sh = sw * rl.uniform(1.12, 1.62)
        rx = sw * 0.50
        ry = sh * 0.50
        cy = y + ry * 0.85
        if cy > iy1 - 4 * scale:
            break
        perp = rl.uniform(-0.22, 0.22) * band
        cx = min(ix0 - rx * 0.70, (ix0 - band * 0.55) + perp)
        add_pebble(cx, cy, rx, ry, rl.uniform(-10.0, 10.0), rl)
        y += ry * rl.uniform(1.40, 1.70)

    # Right edge (top-anchored deterministic RNG)
    rr = _edge_rng_v2(seed, "right")
    y = iy0 + 10 * scale
    while y < iy1 - 8 * scale:
        sw = band * rr.uniform(0.80, 1.18)
        sh = sw * rr.uniform(1.12, 1.62)
        rx = sw * 0.50
        ry = sh * 0.50
        cy = y + ry * 0.85
        if cy > iy1 - 4 * scale:
            break
        perp = rr.uniform(-0.22, 0.22) * band
        cx = max(ix1 + rx * 0.70, (ix1 + band * 0.55) + perp)
        add_pebble(cx, cy, rx, ry, rr.uniform(-10.0, 10.0), rr)
        y += ry * rr.uniform(1.40, 1.70)

    # Four larger rounder corner boulders
    for cname, ccx, ccy in (
        ("tl", ix0 - band * 0.45, iy0 - band * 0.45),
        ("tr", ix1 + band * 0.45, iy0 - band * 0.45),
        ("bl", ix0 - band * 0.45, iy1 + band * 0.45),
        ("br", ix1 + band * 0.45, iy1 + band * 0.45),
    ):
        rc = _edge_rng_v2(seed, f"corner_{cname}")
        rx = band * rc.uniform(0.64, 0.74)
        ry = band * rc.uniform(0.60, 0.70)
        add_pebble(
            ccx + rc.uniform(-1.5, 1.5) * scale,
            ccy + rc.uniform(-1.5, 1.5) * scale,
            rx,
            ry,
            rc.uniform(-10.0, 10.0),
            rc,
            pal=corner_tones,
            ow=max(2, round(2.2 * scale)),
        )

    # Variant B crown pebble centered on top edge
    if variant == "B":
        rk = _edge_rng_v2(seed, "crown")
        add_pebble(
            total_w * 0.5 + rk.uniform(-2.0, 2.0) * scale,
            iy0 - band * 0.80,
            band * 1.15 * rk.uniform(0.92, 1.08),
            band * 0.80 * rk.uniform(0.92, 1.06),
            rk.uniform(-6.0, 6.0),
            rk,
            pal=corner_tones,
            ow=max(2, round(2.3 * scale)),
        )

    return {
        "total_w": total_w,
        "total_h": total_h,
        "inner": (ix0, iy0, ix1, iy1),
        "mortar_pts": mortar_pts,
        "mortar_color": mortar_color,
        "outline_color": outline_color,
        "stones": stones,
        "outline_w": outline_w,
    }


def _draw_smooth_stone_on_canvas(canv: tk.Canvas, frame: dict[str, object], *, scale: float = 1.0) -> None:
    outline_col = str(frame["outline_color"])
    mortar_col = str(frame["mortar_color"])
    ow_mortar = max(1, round(2.0 * scale))
    canv.create_polygon(*frame["mortar_pts"], fill=mortar_col, outline=outline_col, width=ow_mortar, joinstyle="round")  # type: ignore[arg-type]
    for st in frame["stones"]:  # type: ignore[index]
        bf = st["base"]
        hf = st["highlight"]
        sf = st["shadow"]
        bc = st["base_col"]
        hc = st["hi_col"]
        sc = st["sh_col"]
        ow = st["outline_w"]
        canv.create_polygon(*bf, fill=bc, outline="", joinstyle="round")
        canv.create_polygon(*sf, fill=sc, outline="", joinstyle="round")
        canv.create_polygon(*hf, fill=hc, outline="", joinstyle="round")
        for sx, sy, sr, is_dark in st["speckles"]:
            sp_col = "#5a5a5a" if is_dark else "#b4b4b4"
            canv.create_oval(sx - sr, sy - sr, sx + sr, sy + sr, fill=sp_col, outline="")
        canv.create_polygon(*bf, fill="", outline=outline_col, width=ow, joinstyle="round")


def _composite_colorkey_rgb(raw_im, bg_rgb: tuple[int, int, int]):
    from PIL import Image

    rgba = raw_im.convert("RGBA")
    px = rgba.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            r, g, b, _ = px[x, y]
            if r > 246 and g < 10 and b > 244:
                px[x, y] = (0, 0, 0, 0)
            else:
                px[x, y] = (r, g, b, 255)
    return Image.alpha_composite(Image.new("RGBA", rgba.size, (*bg_rgb, 255)), rgba).convert("RGB")


def generate_stone4e2plan(slice_name: str = "4e.2-plan") -> Path:
    """Render smooth rounded cobblestone v2 mockup sheet (A & B x 3 seeds, stability, 2x zoom, p=2.2 vs 3.0)."""
    from tkinter import font as tkfont

    from PIL import Image, ImageDraw, ImageFont

    slice_dir = PROJECT_DIR / "design" / "preview" / slice_name
    detail_dir = slice_dir / "detail"
    slice_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)

    light_bg = (224, 228, 234)
    dark_bg = (36, 40, 48)
    inner_bg = "#fffdf7"
    hist_bg = "#f5f1e6"
    btn_bg = "#e8e2d3"
    outline = "#111111"

    root = tk.Tk()
    root.withdraw()

    def render_tile(mode: str, *, seed: int, variant: str, scale: float = 1.0, exponent: float = 2.4, bg_rgb=light_bg):
        inner_w = round(300 * scale)
        if mode == "compact":
            inner_h = round(58 * scale)
        elif mode == "teach":
            inner_h = round(84 * scale)
        else:
            inner_h = round(142 * scale)
        frame = _build_smooth_stone_frame_v2(inner_w, inner_h, seed=seed, variant=variant, scale=scale, exponent=exponent)
        w = int(frame["total_w"])  # type: ignore[arg-type]
        h = int(frame["total_h"])  # type: ignore[arg-type]
        ix0, iy0, ix1, iy1 = frame["inner"]  # type: ignore[misc]
        # Verify strict convexity > 120° for every stone
        all_ok = all(bool(s["min_angle_ok"]) for s in frame["stones"])  # type: ignore[index]
        if not all_ok:
            raise RuntimeError(f"Non-convex stone found for seed={seed}, variant={variant}, exp={exponent}")

        top = tk.Toplevel(root)
        top.overrideredirect(True)
        top.configure(bg=cfg.TRANSPARENT_KEY)
        top.geometry(f"{w}x{h}+40+40")
        canv = tk.Canvas(top, width=w, height=h, bg=cfg.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        canv.pack()
        _draw_smooth_stone_on_canvas(canv, frame, scale=scale)
        canv.create_rectangle(ix0, iy0, ix1, iy1, fill=inner_bg, outline=outline, width=max(1, round(1.8 * scale)))

        f_sm = tkfont.Font(root=root, family="Segoe UI", size=-max(9, round(10 * scale)))
        f_b = tkfont.Font(root=root, family="Segoe UI", size=-max(10, round(12 * scale)), weight="bold")
        s = scale
        y = iy0 + round(5 * s)
        canv.create_rectangle(ix0 + round(5 * s), y, ix0 + round(66 * s), y + round(18 * s), fill=btn_bg, outline=outline, width=max(1, round(s)))
        canv.create_text(ix0 + round(35.5 * s), y + round(9 * s), text=("Lịch sử ▴" if mode == "history" else "Lịch sử ▾"), font=f_sm, fill="#111111")
        canv.create_rectangle(ix1 - round(23 * s), y, ix1 - round(5 * s), y + round(18 * s), fill="#efe7d2", outline=outline, width=max(1, round(s)))
        canv.create_text(ix1 - round(14 * s), y + round(8.5 * s), text="×", font=f_b, fill="#111111")
        y += round(23 * s)
        if mode == "history":
            hh = round(84 * s)
            canv.create_rectangle(ix0 + round(5 * s), y, ix1 - round(5 * s), y + hh, fill=hist_bg, outline="#b8b0a0", width=max(1, round(s)))
            for li, ln in enumerate(("Bạn: Hôm nay vui không?", "Pebble: Dạ vui lắm! Con học được", "nhiều từ mới ở đây nè.")):
                canv.create_text(ix0 + round(10 * s), y + round((7 + li * 18) * s), text=ln, anchor="nw", font=f_sm, fill="#222222")
            y += hh + round(6 * s)
        elif mode == "teach":
            canv.create_text(ix0 + round(6 * s), y + round(10 * s), text="Sửa:", anchor="w", font=f_sm, fill="#111111")
            canv.create_rectangle(ix0 + round(36 * s), y, ix1 - round(74 * s), y + round(20 * s), fill="#ffffff", outline="#666666", width=1)
            canv.create_rectangle(ix1 - round(70 * s), y, ix1 - round(39 * s), y + round(20 * s), fill=btn_bg, outline=outline, width=1)
            canv.create_text(ix1 - round(54.5 * s), y + round(10 * s), text="Lưu", font=f_sm, fill="#111111")
            canv.create_rectangle(ix1 - round(35 * s), y, ix1 - round(5 * s), y + round(20 * s), fill=btn_bg, outline=outline, width=1)
            canv.create_text(ix1 - round(20 * s), y + round(10 * s), text="Hủy", font=f_sm, fill="#111111")
            y += round(25 * s)
        canv.create_rectangle(ix0 + round(5 * s), y, ix1 - round(50 * s), y + round(23 * s), fill="#ffffff", outline="#555555", width=1)
        canv.create_text(ix0 + round(10 * s), y + round(11.5 * s), text="Nhắn cho Pebble...", anchor="w", font=f_sm, fill="#777777")
        canv.create_rectangle(ix1 - round(45 * s), y, ix1 - round(5 * s), y + round(23 * s), fill=btn_bg, outline=outline, width=1)
        canv.create_text(ix1 - round(25 * s), y + round(11.5 * s), text="Gửi", font=f_sm, fill="#111111")

        top.update_idletasks()
        top.update()
        time.sleep(0.05)
        top.update()
        raw_im = _rgb_rows_to_pil(capture_hwnd_rgb(canv.winfo_id(), w, h), w, h)
        top.destroy()
        return _composite_colorkey_rgb(raw_im, bg_rgb)

    row_items: list[tuple[str, list[tuple[str, Image.Image, tuple[int, int, int]]]]] = []
    try:
        modes = ["compact", "teach", "history"]
        seeds = [11, 42, 77]
        for v_code, v_title in (("A", "A (đề xuất): chữ nhật gồ ghề"), ("B", "B: gồ ghề + đá đỉnh lớn")):
            r_tiles = []
            for idx, sd in enumerate(seeds):
                bg = dark_bg if idx == 1 else light_bg
                bg_t = "nền tối" if bg == dark_bg else "nền sáng"
                im = render_tile(modes[idx], seed=sd, variant=v_code, scale=1.0, exponent=2.4, bg_rgb=bg)
                im.save(detail_dir / f"{v_code}_seed{sd}_{modes[idx]}.png")
                r_tiles.append((f"{v_title} | seed={sd} | {modes[idx]} | {bg_t} (100%)", im, bg))
            row_items.append((v_title, r_tiles))

        # Row 3: Stability at 100% (A, seed=42: compact -> teach -> history)
        stab_tiles = []
        for md in modes:
            im = render_tile(md, seed=42, variant="A", scale=1.0, exponent=2.4, bg_rgb=light_bg)
            im.save(detail_dir / f"stab_A42_{md}.png")
            stab_tiles.append((f"Ổn định cạnh 100% | A | seed=42 | {md}", im, light_bg))
        row_items.append(("Ổn định cạnh", stab_tiles))

        # Row 4: 2x zoom detail + superellipse exponent 2.2 vs 3.0 comparison (seed=42)
        im_zoom_a = render_tile("compact", seed=42, variant="A", scale=2.0, exponent=2.4, bg_rgb=light_bg)
        im_p22 = render_tile("compact", seed=42, variant="A", scale=1.0, exponent=2.2, bg_rgb=light_bg)
        im_p30 = render_tile("compact", seed=42, variant="A", scale=1.0, exponent=3.0, bg_rgb=light_bg)
        # Crop top-left + center strip at 2x so viewer inspects pebble curves closely
        z_crop = im_zoom_a.crop((0, 0, min(im_zoom_a.width, 390), min(im_zoom_a.height, 210)))
        z22 = im_p22.resize((round(im_p22.width * 1.05), round(im_p22.height * 1.05)), Image.Resampling.NEAREST)
        z30 = im_p30.resize((round(im_p30.width * 1.05), round(im_p30.height * 1.05)), Image.Resampling.NEAREST)
        z_crop.save(detail_dir / "zoom2x_A42.png")
        im_p22.save(detail_dir / "cmp_exp22_A42.png")
        im_p30.save(detail_dir / "cmp_exp30_A42.png")
        row_items.append(
            (
                "Chi tiết & độ tròn",
                [
                    ("Phóng 2× (góc trái trên A/seed=42, p=2.4, viền 2px, vữa #4a4a4a)", z_crop, light_bg),
                    ("Độ tròn: siêu elip p = 2.2 (tròn mềm hơn, seed=42)", z22, light_bg),
                    ("Độ tròn: siêu elip p = 3.0 (hơi vuông hơn, seed=42)", z30, light_bg),
                ],
            )
        )
    finally:
        root.destroy()

    try:
        f_lbl = ImageFont.truetype("segoeui.ttf", 12)
        f_hdr = ImageFont.truetype("segoeui.ttf", 14)
    except Exception:
        f_lbl = ImageFont.load_default()
        f_hdr = ImageFont.load_default()

    cw, lh = 410, 24
    row_heights = [225, 232, 225, 228]
    hdr_h = 30
    sheet_w = cw * 3
    sheet_h = hdr_h + sum(rh + lh for rh in row_heights)
    sheet = Image.new("RGB", (sheet_w, sheet_h), (244, 244, 244))
    d = ImageDraw.Draw(sheet)
    d.rectangle((0, 0, sheet_w, hdr_h), fill=(228, 232, 238))
    d.text((12, 6), "PLAN 4e.2 v2 — Đá cuội TRÒN NHẴN KHÔNG ĐỀU (Chaikin 2 vòng, góc >120°, viền 2px, vữa #4a4a4a, 2 tầng bóng mềm)", fill=(17, 17, 17), font=f_hdr)

    cur_y = hdr_h
    for r_idx, (_rname, tiles) in enumerate(row_items):
        rh = row_heights[r_idx]
        for c_idx, (lbl, im, bg) in enumerate(tiles):
            x0 = c_idx * cw
            d.rectangle((x0, cur_y, x0 + cw - 1, cur_y + lh - 1), fill=(236, 236, 236), outline=(196, 196, 196))
            d.text((x0 + 8, cur_y + 4), lbl, fill=(17, 17, 17), font=f_lbl)
            d.rectangle((x0, cur_y + lh, x0 + cw - 1, cur_y + lh + rh - 1), fill=bg, outline=(196, 196, 196))
            sheet.paste(im, (x0 + (cw - im.width) // 2, cur_y + lh + (rh - im.height) // 2))
        cur_y += lh + rh

    out_path = slice_dir / "SEND_ME.png"
    sheet.save(out_path, format="PNG")
    print(f"saved {out_path} ({sheet.width}x{sheet.height})")
    return out_path


def generate_settings4fplan(slice_name: str = "4f-plan") -> Path:
    """Render cleaned slice-4f settings window mockup using smooth rounded stone v2 frame."""
    from tkinter import font as tkfont

    from PIL import Image, ImageDraw, ImageFont

    slice_dir = PROJECT_DIR / "design" / "preview" / slice_name
    detail_dir = slice_dir / "detail"
    slice_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)

    bg_rgb = (224, 228, 234)
    inner_bg = "#fffdf7"
    outline = "#111111"
    row_div = "#ddd6c6"
    sw_on = "#5f8a5f"
    sw_off = "#b5b0a6"
    sw_knob = "#fffdf7"
    badge_new_bg = "#e8c66b"
    badge_priv_bg = "#f2d6d0"
    btn_bg = "#e8e2d3"
    accent = "#4a4a4a"

    root = tk.Tk()
    root.withdraw()

    def draw_switch(c, x, y, on: bool, f_tiny):
        sw, sh = 46, 22
        c.create_rectangle(x, y, x + sw, y + sh, fill=(sw_on if on else sw_off), outline=outline, width=1.6)
        if on:
            c.create_rectangle(x + sw - 18, y + 3, x + sw - 3, y + sh - 3, fill=sw_knob, outline=outline, width=1.2)
            c.create_text(x + 14, y + sh * 0.5, text="ON", font=f_tiny, fill="#ffffff")
        else:
            c.create_rectangle(x + 3, y + 3, x + 18, y + sh - 3, fill=sw_knob, outline=outline, width=1.2)
            c.create_text(x + 31, y + sh * 0.5, text="OFF", font=f_tiny, fill="#222222")

    def render_panel(mode: str):
        inner_w, inner_h = 376, 404
        frame = _build_smooth_stone_frame_v2(inner_w, inner_h, seed=42, variant="A", scale=1.0, exponent=2.4)
        w = int(frame["total_w"])  # type: ignore[arg-type]
        h = int(frame["total_h"])  # type: ignore[arg-type]
        ix0, iy0, ix1, iy1 = frame["inner"]  # type: ignore[misc]

        top = tk.Toplevel(root)
        top.overrideredirect(True)
        top.configure(bg=cfg.TRANSPARENT_KEY)
        top.geometry(f"{w}x{h}+50+50")
        c = tk.Canvas(top, width=w, height=h, bg=cfg.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        c.pack()
        _draw_smooth_stone_on_canvas(c, frame, scale=1.0)
        c.create_rectangle(ix0, iy0, ix1, iy1, fill=inner_bg, outline=outline, width=2)

        f_title = tkfont.Font(root=root, family="Segoe UI", size=-15, weight="bold")
        f_sub = tkfont.Font(root=root, family="Segoe UI", size=-11)
        f_grp = tkfont.Font(root=root, family="Segoe UI", size=-10, weight="bold")
        f_name = tkfont.Font(root=root, family="Segoe UI", size=-12, weight="bold")
        f_desc = tkfont.Font(root=root, family="Segoe UI", size=-10)
        f_tiny = tkfont.Font(root=root, family="Segoe UI", size=-9, weight="bold")

        if mode == "first_run":
            title, sub, cta = "Chào mừng đến với Pebble!", "Chọn các hoạt động bạn muốn cho phép.", "Bắt đầu"
        elif mode == "new_features":
            title, sub, cta = "Có tính năng mới!", "Bản cập nhật vừa thêm quyền mới để bạn chọn.", "Xong"
        else:
            title, sub, cta = "Cài đặt Pebble", "Thay đổi được áp dụng và lưu ngay.", "Xong"

        c.create_text(ix0 + 14, iy0 + 18, text=title, anchor="w", font=f_title, fill="#111111")
        c.create_text(ix0 + 14, iy0 + 36, text=sub, anchor="w", font=f_sub, fill="#555555")
        c.create_rectangle(ix1 - 28, iy0 + 10, ix1 - 10, iy0 + 28, fill="#efe7d2", outline=outline, width=1.5)
        c.create_text(ix1 - 19, iy0 + 18.5, text="×", font=f_title, fill="#111111")
        c.create_line(ix0 + 10, iy0 + 48, ix1 - 10, iy0 + 48, fill=row_div, width=1.5)

        # ONLY implemented capabilities + 1 clearly labeled mockup row for badge illustration
        rows = [
            ("DI CHUYỂN & TƯƠNG TÁC", None, None, False, False, False),
            ("Đi dạo trên thanh taskbar", "Tự bước qua lại khi đứng yên.", True, False, False, False),
            ("Leo cạnh màn hình", "Tự leo mép trái/phải khi rảnh.", True, False, False, False),
            ("Nghịch và té khi leo", "Có thể trượt chân ngã vui khi đang leo.", (mode != "settings"), False, False, False),
            ("Té khi bị thả", "Kéo lên cao rồi thả sẽ rơi và ngã.", True, False, False, False),
        ]
        if mode == "new_features":
            rows.append(("MINH HỌA TÍNH NĂNG TƯƠNG LAI (MOCKUP)", None, None, False, False, True))
            rows.append(("Tự bắt chuyện khi rảnh", "Ví dụ minh họa nhãn 'Mới' (mockup).", True, True, False, True))
            rows.append(("Đọc tên cửa sổ đang mở", "Ví dụ minh họa nhãn 'Riêng tư' (mockup).", False, False, True, True))
        else:
            rows.append(("MINH HỌA TÍNH NĂNG TƯƠNG LAI (MOCKUP)", None, None, False, False, True))
            rows.append(("Đọc tên cửa sổ đang mở", "Ví dụ minh họa quyền nhạy cảm (mockup).", False, False, True, True))

        y = iy0 + 58
        for name, desc, state, is_new, is_sens, is_mock in rows:
            if desc is None:
                c.create_text(ix0 + 14, y + 10, text=name, anchor="w", font=f_grp, fill=("#7a5c20" if is_mock else "#666666"))
                y += 22
                continue
            row_h = 40
            if is_new:
                c.create_rectangle(ix0 + 8, y, ix1 - 16, y + row_h - 3, fill="#fbf3da", outline="#d8c07a", width=1)
            elif is_mock:
                c.create_rectangle(ix0 + 8, y, ix1 - 16, y + row_h - 3, fill="#f6f3ee", outline="#d6cfc2", width=1, dash=(3, 2))
            nx = ix0 + 14
            c.create_text(nx, y + 12, text=name, anchor="w", font=f_name, fill="#111111")
            tx_end = nx + f_name.measure(name)
            if is_new:
                bx = tx_end + 6
                c.create_rectangle(bx, y + 5, bx + 32, y + 19, fill=badge_new_bg, outline=outline, width=1)
                c.create_text(bx + 16, y + 12, text="Mới", font=f_tiny, fill="#111111")
            elif is_sens:
                bx = tx_end + 6
                c.create_rectangle(bx, y + 5, bx + 52, y + 19, fill=badge_priv_bg, outline=outline, width=1)
                c.create_text(bx + 26, y + 12, text="Riêng tư", font=f_tiny, fill="#7a1f16")
            c.create_text(nx, y + 27, text=desc, anchor="w", font=f_desc, fill="#555555")
            draw_switch(c, ix1 - 68, y + 9, bool(state), f_tiny)
            c.create_line(ix0 + 14, y + row_h - 1, ix1 - 18, y + row_h - 1, fill=row_div, width=1)
            y += row_h

        # Footer note explaining future features stay hidden until ready
        c.create_text(
            ix0 + 14,
            iy1 - 58,
            text="Lưu ý: tính năng chưa có sẽ ẩn khỏi bản người dùng.",
            anchor="w",
            font=f_desc,
            fill="#666666",
        )
        fy = iy1 - 44
        c.create_line(ix0 + 10, fy - 4, ix1 - 10, fy - 4, fill=row_div, width=1.5)
        if mode == "settings":
            c.create_rectangle(ix0 + 14, fy + 4, ix0 + 178, fy + 34, fill=btn_bg, outline=outline, width=1.5)
            c.create_text(ix0 + 96, fy + 19, text="Tạo lối tắt trên Desktop", font=f_sub, fill="#111111")
        c.create_rectangle(ix1 - 106, fy + 4, ix1 - 14, fy + 34, fill=accent, outline=outline, width=2)
        c.create_text(ix1 - 60, fy + 19, text=cta, font=f_name, fill="#ffffff")

        top.update_idletasks()
        top.update()
        time.sleep(0.06)
        top.update()
        raw = _rgb_rows_to_pil(capture_hwnd_rgb(c.winfo_id(), w, h), w, h)
        top.destroy()
        return _composite_colorkey_rgb(raw, bg_rgb)

    specs = []
    try:
        for lbl, fn, md in (
            ("1. Lần đầu mở Pebble (khung đá cuội v2)", "01_first_run", "first_run"),
            ("2. Cài đặt Pebble (một số tắt + nút lối tắt)", "02_settings", "settings"),
            ("3. Minh họa nhãn 'Mới' và 'Riêng tư' (mockup)", "03_new_features", "new_features"),
        ):
            im = render_panel(md)
            im.save(detail_dir / f"{fn}.png")
            specs.append((lbl, im))
    finally:
        root.destroy()

    cw, ch, lh = 450, 496, 28
    try:
        f_lbl = ImageFont.truetype("segoeui.ttf", 14)
    except Exception:
        f_lbl = ImageFont.load_default()
    sheet = Image.new("RGB", (cw * 3, ch + lh), (244, 244, 244))
    d = ImageDraw.Draw(sheet)
    for i, (lbl, im) in enumerate(specs):
        x0 = i * cw
        d.rectangle((x0, 0, x0 + cw - 1, lh - 1), fill=(236, 236, 236), outline=(196, 196, 196))
        d.text((x0 + 10, 5), lbl, fill=(17, 17, 17), font=f_lbl)
        d.rectangle((x0, lh, x0 + cw - 1, lh + ch - 1), fill=bg_rgb, outline=(196, 196, 196))
        sheet.paste(im, (x0 + (cw - im.width) // 2, lh + (ch - im.height) // 2))
    out_path = slice_dir / "SEND_ME.png"
    sheet.save(out_path, format="PNG")
    print(f"saved {out_path} ({sheet.width}x{sheet.height})")
    return out_path


def _stdlib_make_rows(width: int, height: int, rgb: tuple[int, int, int]) -> list[bytearray]:
    row = bytes(rgb) * width
    return [bytearray(row) for _ in range(height)]


def _stdlib_fill_rect(
    rows: list[bytearray],
    dst_w: int,
    dst_h: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    rgb: tuple[int, int, int],
) -> None:
    rx0 = max(0, x0)
    rx1 = min(dst_w, x1)
    ry0 = max(0, y0)
    ry1 = min(dst_h, y1)
    if rx0 >= rx1 or ry0 >= ry1:
        return
    seg = bytes(rgb) * (rx1 - rx0)
    b0 = rx0 * 3
    b1 = rx1 * 3
    for y in range(ry0, ry1):
        rows[y][b0:b1] = seg


def _stdlib_blit_rgb(
    dst_rows: list[bytearray],
    dst_w: int,
    dst_h: int,
    src_rows: list[bytes],
    src_w: int,
    src_h: int,
    ox: int,
    oy: int,
) -> None:
    for sy in range(src_h):
        dy = oy + sy
        if dy < 0 or dy >= dst_h:
            continue
        sx0 = max(0, -ox)
        sx1 = min(src_w, dst_w - ox)
        if sx0 >= sx1:
            continue
        dx0 = (ox + sx0) * 3
        dx1 = (ox + sx1) * 3
        dst_rows[dy][dx0:dx1] = src_rows[sy][sx0 * 3 : sx1 * 3]


def _stdlib_composite_key(
    raw_rows: list[bytes],
    width: int,
    height: int,
    left_rgb: tuple[int, int, int],
    right_rgb: tuple[int, int, int] | None = None,
) -> list[bytes]:
    out: list[bytes] = []
    half_x = width // 2
    r_bg = left_rgb if right_rgb is None else right_rgb
    for row in raw_rows:
        buf = bytearray(row)
        for x in range(width):
            idx = x * 3
            r = buf[idx]
            g = buf[idx + 1]
            b = buf[idx + 2]
            if r > 246 and g < 10 and b > 244:
                bg = left_rgb if x < half_x else r_bg
                buf[idx] = bg[0]
                buf[idx + 1] = bg[1]
                buf[idx + 2] = bg[2]
        out.append(bytes(buf))
    return out


def _stdlib_capture_safe(root: tk.Tk, top: tk.Toplevel, canv: tk.Canvas, w: int, h: int) -> list[bytes]:
    for _ in range(3):
        top.update_idletasks()
        top.update()
        time.sleep(0.06)
        top.update()
        rows = capture_hwnd_rgb(canv.winfo_id(), w, h)
        # Retry if PrintWindow returned an empty all-black buffer
        if any(any(row) for row in rows[:: max(1, h // 12)]):
            return rows
        root.update()
    return rows


def _stdlib_render_label(
    root: tk.Tk,
    width: int,
    height: int,
    text: str,
    *,
    bg_hex: str = "#eceef2",
    fg_hex: str = "#111111",
    font_px: int = 12,
    bold: bool = False,
) -> list[bytes]:
    from tkinter import font as tkfont

    top = tk.Toplevel(root)
    top.overrideredirect(True)
    top.geometry(f"{width}x{height}+20+20")
    canv = tk.Canvas(top, width=width, height=height, bg=bg_hex, highlightthickness=0, bd=0)
    canv.pack()
    fnt = tkfont.Font(
        root=root,
        family="Segoe UI",
        size=-font_px,
        weight=("bold" if bold else "normal"),
    )
    canv.create_text(8, height * 0.5, text=text, anchor="w", font=fnt, fill=fg_hex)
    rows = _stdlib_capture_safe(root, top, canv, width, height)
    top.destroy()
    return rows


def _f4e2_rounded_rect_pts(x0: float, y0: float, x1: float, y1: float, r: float, steps: int = 4) -> list[tuple[float, float]]:
    import math

    rad = max(1.0, min(r, (x1 - x0) * 0.45, (y1 - y0) * 0.45))
    pts: list[tuple[float, float]] = []
    for cx, cy, a0, a1 in (
        (x0 + rad, y0 + rad, 180.0, 270.0),
        (x1 - rad, y0 + rad, 270.0, 360.0),
        (x1 - rad, y1 - rad, 0.0, 90.0),
        (x0 + rad, y1 - rad, 90.0, 180.0),
    ):
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * (i / steps))
            pts.append((cx + math.cos(a) * rad, cy + math.sin(a) * rad))
    return pts


def _f4e2_flat(pts: list[tuple[float, float]]) -> list[float]:
    out: list[float] = []
    for px, py in pts:
        out.append(round(px, 2))
        out.append(round(py, 2))
    return out


def _f4e2_oval_stone(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    rot_deg: float,
    rng,
    *,
    n_ctrl: int = 8,
    smooth_iter: int = 2,
    wobble: float = 0.08,
) -> tuple[list[float], list[float], list[float]]:
    import math

    rot = math.radians(rot_deg)
    cr, sr = math.cos(rot), math.sin(rot)
    p1 = rng.uniform(0.0, math.tau)
    p2 = rng.uniform(0.0, math.tau)
    ctrl: list[tuple[float, float]] = []
    for i in range(n_ctrl):
        t = (i / n_ctrl) * math.tau
        m = 1.0 + wobble * (0.65 * math.sin(2.0 * t + p1) + 0.35 * math.cos(3.0 * t + p2))
        ctrl.append((math.cos(t) * rx * m, math.sin(t) * ry * m))
    sm = _chaikin_closed(ctrl, iterations=smooth_iter)

    def _xf(lpts: list[tuple[float, float]], sx: float = 1.0, sy: float = 1.0, ox: float = 0.0, oy: float = 0.0) -> list[float]:
        out: list[float] = []
        for lx, ly in lpts:
            x = lx * sx + ox
            y = ly * sy + oy
            out.append(round(cx + x * cr - y * sr, 2))
            out.append(round(cy + x * sr + y * cr, 2))
        return out

    base = _xf(sm)
    hi = _xf(sm, 0.56, 0.50, -rx * 0.16, -ry * 0.17)
    sh_ctrl = [(math.cos((i / 8) * math.tau) * rx * 0.66, math.sin((i / 8) * math.tau) * ry * 0.25) for i in range(8)]
    sh = _xf(_chaikin_closed(sh_ctrl, 1), 1.0, 1.0, rx * 0.04, ry * 0.44)
    return base, hi, sh


def _f4e2_draw_stone(
    canv: tk.Canvas,
    base: list[float],
    hi: list[float],
    sh: list[float],
    bc: str,
    hc: str,
    sc: str,
    ow: float,
    outline_col: str = "#111111",
) -> None:
    canv.create_polygon(*base, fill=bc, outline="", joinstyle="round")
    canv.create_polygon(*sh, fill=sc, outline="", joinstyle="round")
    canv.create_polygon(*hi, fill=hc, outline="", joinstyle="round")
    canv.create_polygon(*base, fill="", outline=outline_col, width=ow, joinstyle="round")


def _f4e2_inner_metrics(mode: str, scale: float) -> dict[str, int]:
    inner_w = round(312 * scale)
    pad = max(8, round(9 * scale))  # >= 8 px on all 4 sides at 100% DPI
    h_hdr = round(20 * scale)
    gap = round(6 * scale)
    h_hist = round(84 * scale) if mode == "history" else 0
    h_teach = round(22 * scale) if mode == "teach" else 0
    h_inp = round(24 * scale)
    inner_h = pad + h_hdr + gap + h_inp + pad
    if mode == "history":
        inner_h += h_hist + gap
    if mode == "teach":
        inner_h += h_teach + gap
    return {
        "inner_w": inner_w,
        "inner_h": inner_h,
        "pad": pad,
        "h_hdr": h_hdr,
        "gap": gap,
        "h_hist": h_hist,
        "h_teach": h_teach,
        "h_inp": h_inp,
    }


def _f4e2_insets(style: str, scale: float) -> tuple[int, int, int, int]:
    """Return (top, right, bottom, left) insets in pixels."""
    if style == "S1":
        return (round(24 * scale), round(24 * scale), round(24 * scale), round(24 * scale))
    if style == "S2":
        return (round(14 * scale), round(14 * scale), round(14 * scale), round(14 * scale))
    if style == "S3":
        return (round(22 * scale), round(22 * scale), round(22 * scale), round(22 * scale))
    if style == "S4":
        return (round(38 * scale), round(27 * scale), round(20 * scale), round(27 * scale))
    if style == "S5":
        return (round(28 * scale), round(26 * scale), round(25 * scale), round(26 * scale))
    if style == "S6":
        return (round(13 * scale), round(13 * scale), round(13 * scale), round(13 * scale))
    raise ValueError(style)


def _f4e2_draw_frame(
    canv: tk.Canvas,
    style: str,
    inner_w: int,
    inner_h: int,
    scale: float,
    seed: int,
) -> tuple[int, int, int, int]:
    """Draw one of 6 distinct frame styles S1..S6 on canv and return inner_rect (ix0, iy0, ix1, iy1)."""
    import math

    it, ir, ib, il = _f4e2_insets(style, scale)
    total_w = inner_w + il + ir
    total_h = inner_h + it + ib
    ix0, iy0 = il, it
    ix1, iy1 = il + inner_w, it + inner_h
    outline = "#111111"
    inner_bg = "#fffdf7"
    ow = max(1.5, round(2.0 * scale, 1))
    tones = [
        ("#8b8b8b", "#a3a3a3", "#737373"),
        ("#777777", "#909090", "#616161"),
        ("#9c9c9c", "#b4b4b4", "#848484"),
        ("#6d6d6d", "#858585", "#585858"),
    ]
    corner_tones = [
        ("#a4a4a4", "#bcbcbc", "#888888"),
        ("#919191", "#ababab", "#777777"),
    ]

    if style == "S1":
        # Tight-fitted mixed-size masonry (BIG boulders + SMALL wedges). NO outer rectangular mortar!
        # Recessed thin crevice ring strictly INSIDE stone centers so zero holes & zero corners poke out.
        ring_pad = round(14 * scale)
        canv.create_rectangle(
            ix0 - ring_pad, iy0 - ring_pad, ix1 + ring_pad, iy1 + ring_pad,
            fill="#474747", outline="#474747", width=0,
        )

        def pack_h(y_center: float, edge_tag: str, is_top: bool):
            rng = _edge_rng_v2(seed, f"S1_{edge_tag}")
            x = ix0 + round(2 * scale)
            big_next = is_top
            while x < ix1 - round(4 * scale):
                if big_next:
                    sw = rng.uniform(44, 62) * scale
                    sh = rng.uniform(19, 22) * scale
                else:
                    sw = rng.uniform(17, 25) * scale
                    sh = rng.uniform(15, 19) * scale
                big_next = not big_next
                if x + sw > ix1 + round(4 * scale):
                    sw = max(14 * scale, (ix1 + round(4 * scale)) - x)
                rx = sw * 0.54
                ry = sh * 0.50
                cx = max(rx + 2 * scale, min(total_w - rx - 2 * scale, x + sw * 0.5))
                cy = max(ry + 2 * scale, min(total_h - ry - 2 * scale, y_center + rng.uniform(-1.5, 1.5) * scale))
                bc, hc, sc = rng.choice(tones)
                b, h_p, s_p = _f4e2_oval_stone(cx, cy, rx, ry, rng.uniform(-5, 5), rng, n_ctrl=8, smooth_iter=2, wobble=0.10)
                _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)
                x += sw * 0.88

        def pack_v(x_center: float, edge_tag: str, big_first: bool):
            rng = _edge_rng_v2(seed, f"S1_{edge_tag}")
            y = iy0 + round(2 * scale)
            big_next = big_first
            while y < iy1 - round(4 * scale):
                if big_next:
                    sh = rng.uniform(36, 52) * scale
                    sw = rng.uniform(19, 22) * scale
                else:
                    sh = rng.uniform(16, 22) * scale
                    sw = rng.uniform(15, 19) * scale
                big_next = not big_next
                if y + sh > iy1 + round(4 * scale):
                    sh = max(14 * scale, (iy1 + round(4 * scale)) - y)
                rx = sw * 0.50
                ry = sh * 0.55
                cy = max(ry + 2 * scale, min(total_h - ry - 2 * scale, y + sh * 0.5))
                cx = max(rx + 2 * scale, min(total_w - rx - 2 * scale, x_center + rng.uniform(-1.5, 1.5) * scale))
                bc, hc, sc = rng.choice(tones)
                b, h_p, s_p = _f4e2_oval_stone(cx, cy, rx, ry, rng.uniform(-5, 5), rng, n_ctrl=8, smooth_iter=2, wobble=0.10)
                _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)
                y += sh * 0.86

        pack_h(iy0 - round(11 * scale), "top", True)
        pack_h(iy1 + round(11 * scale), "bottom", False)
        pack_v(ix0 - round(11 * scale), "left", True)
        pack_v(ix1 + round(11 * scale), "right", False)
        for cname, ccx, ccy in (
            ("tl", ix0 - 11 * scale, iy0 - 11 * scale),
            ("tr", ix1 + 11 * scale, iy0 - 11 * scale),
            ("bl", ix0 - 11 * scale, iy1 + 11 * scale),
            ("br", ix1 + 11 * scale, iy1 + 11 * scale),
        ):
            rc = _edge_rng_v2(seed, f"S1_c_{cname}")
            bc, hc, sc = rc.choice(corner_tones)
            b, h_p, s_p = _f4e2_oval_stone(ccx, ccy, 12.2 * scale, 11.5 * scale, rc.uniform(-12, 12), rc, n_ctrl=8, wobble=0.09)
            _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)
        canv.create_rectangle(ix0, iy0, ix1, iy1, fill=inner_bg, outline=outline, width=max(1.5, round(1.8 * scale, 1)))

    elif style == "S2":
        # Minimal rounded single-line border + small asymmetric pebble clusters ONLY at the 4 corners!
        rr = _f4e2_rounded_rect_pts(ix0 - 2 * scale, iy0 - 2 * scale, ix1 + 2 * scale, iy1 + 2 * scale, 12 * scale, steps=5)
        canv.create_polygon(*_f4e2_flat(rr), fill=inner_bg, outline=outline, width=max(2, round(3.0 * scale)), joinstyle="round")
        cluster_specs = (
            ("tl", ix0 + 2 * scale, iy0 + 2 * scale, -1, -1),
            ("tr", ix1 - 2 * scale, iy0 + 2 * scale, 1, -1),
            ("bl", ix0 + 2 * scale, iy1 - 2 * scale, -1, 1),
            ("br", ix1 - 2 * scale, iy1 - 2 * scale, 1, 1),
        )
        for cname, cx, cy, sx, sy in cluster_specs:
            rc = _edge_rng_v2(seed, f"S2_{cname}")
            n_peb = rc.randint(2, 4)
            # Big anchor pebble + smaller companion pebbles hugging the corner
            offsets = [
                (sx * 3 * scale, sy * 3 * scale, rc.uniform(8.2, 10.2) * scale, rc.uniform(7.0, 9.0) * scale),
                (sx * 16 * scale, sy * 1 * scale, rc.uniform(4.8, 6.2) * scale, rc.uniform(4.2, 5.4) * scale),
                (sx * 0 * scale, sy * 14 * scale, rc.uniform(4.5, 5.8) * scale, rc.uniform(4.0, 5.2) * scale),
                (sx * 11 * scale, sy * 10 * scale, rc.uniform(3.2, 4.2) * scale, rc.uniform(3.0, 3.8) * scale),
            ]
            for ox, oy, rx, ry in offsets[:n_peb]:
                bc, hc, sc = rc.choice(tones)
                px = max(rx + 1.5, min(total_w - rx - 1.5, cx + ox))
                py = max(ry + 1.5, min(total_h - ry - 1.5, cy + oy))
                b, h_p, s_p = _f4e2_oval_stone(px, py, rx, ry, rc.uniform(-22, 22), rc, n_ctrl=8, wobble=0.07)
                _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)

    elif style == "S3":
        # Single continuous chiseled stone monolith slab (NO joints!) + wavy edge + cracks + bevel
        slab_pts: list[tuple[float, float]] = []
        rt = _edge_rng_v2(seed, "S3_top")
        rb = _edge_rng_v2(seed, "S3_bot")
        rl = _edge_rng_v2(seed, "S3_left")
        rr = _edge_rng_v2(seed, "S3_right")
        # Top wavy contour (invariant on height)
        nt = 10
        for i in range(nt + 1):
            t = i / nt
            x = (4 * scale) + (total_w - 8 * scale) * t
            dip = rt.uniform(-2.6, 3.4) * scale
            if i in (0, nt):
                dip += 4 * scale
            slab_pts.append((x, (4 * scale) + dip))
        # Right wavy contour
        ny_s = max(4, round(total_h / (28 * scale)))
        for i in range(1, ny_s):
            t = i / ny_s
            y = (8 * scale) + (total_h - 16 * scale) * t
            slab_pts.append((total_w - (4 * scale) - rr.uniform(0.0, 4.2) * scale, y))
        # Bottom wavy contour (invariant on height)
        for i in range(nt, -1, -1):
            t = i / nt
            x = (4 * scale) + (total_w - 8 * scale) * t
            dip = rb.uniform(-2.6, 3.4) * scale
            if i in (0, nt):
                dip += 4 * scale
            slab_pts.append((x, total_h - (4 * scale) - dip))
        # Left wavy contour
        for i in range(ny_s - 1, 0, -1):
            t = i / ny_s
            y = (8 * scale) + (total_h - 16 * scale) * t
            slab_pts.append(((4 * scale) + rl.uniform(0.0, 4.2) * scale, y))

        slab_sm = _chaikin_closed(slab_pts, 1)
        canv.create_polygon(*_f4e2_flat(slab_sm), fill="#888888", outline=outline, width=max(2, round(2.5 * scale)), joinstyle="round")
        # Chiseled bevel lighting: lighter top-left slab rim, darker bottom-right rim
        canv.create_line(ix0 - 12 * scale, iy0 - 12 * scale, ix1 + 10 * scale, iy0 - 12 * scale, fill="#a9a9a9", width=round(4 * scale), capstyle="round")
        canv.create_line(ix0 - 12 * scale, iy0 - 12 * scale, ix0 - 12 * scale, iy1 + 10 * scale, fill="#a2a2a2", width=round(4 * scale), capstyle="round")
        canv.create_line(ix0 - 10 * scale, iy1 + 11 * scale, ix1 + 12 * scale, iy1 + 11 * scale, fill="#686868", width=round(4 * scale), capstyle="round")
        canv.create_line(ix1 + 11 * scale, iy0 - 10 * scale, ix1 + 11 * scale, iy1 + 12 * scale, fill="#686868", width=round(4 * scale), capstyle="round")
        # Hairline branching cracks (top/bottom fixed by edge RNG!)
        cracks = [
            [(ix0 + 58 * scale, 5 * scale), (ix0 + 64 * scale, 11 * scale), (ix0 + 60 * scale, 17 * scale), (ix0 + 68 * scale, iy0 - 1)],
            [(ix1 - 82 * scale, 5 * scale), (ix1 - 76 * scale, 13 * scale), (ix1 - 84 * scale, iy0 - 2)],
            [(ix0 + 96 * scale, total_h - 5 * scale), (ix0 + 90 * scale, total_h - 12 * scale), (ix0 + 98 * scale, iy1 + 2)],
            [(5 * scale, iy0 + 26 * scale), (12 * scale, iy0 + 30 * scale), (ix0 - 2, iy0 + 24 * scale)],
            [(total_w - 5 * scale, iy1 - 24 * scale), (total_w - 13 * scale, iy1 - 28 * scale), (ix1 + 2, iy1 - 22 * scale)],
        ]
        for pts in cracks:
            flat_c = [round(c, 1) for p in pts for c in p]
            canv.create_line(*flat_c, fill="#2e2e2e", width=max(1.2, round(1.5 * scale, 1)), capstyle="round", joinstyle="round")
        # Subtle carved speckles
        rs = _edge_rng_v2(seed, "S3_sp")
        for _ in range(18):
            side = rs.choice(("t", "b"))
            sx = rs.uniform(12 * scale, total_w - 12 * scale)
            sy = rs.uniform(8 * scale, iy0 - 4 * scale) if side == "t" else rs.uniform(iy1 + 4 * scale, total_h - 8 * scale)
            sr = rs.uniform(1.0, 2.2) * scale
            canv.create_oval(sx - sr, sy - sr, sx + sr, sy + sr, fill=rs.choice(("#606060", "#b2b2b2")), outline="")
        canv.create_rectangle(ix0, iy0, ix1, iy1, fill=inner_bg, outline=outline, width=max(1.5, round(2.0 * scale, 1)))

    elif style == "S4":
        # Stone archway portal: heavy side pillars, flared plinth bases, curved 7-block arch + keystone!
        arch_rise = round(17 * scale)
        arch_base_y = iy0
        # Flared plinth bases at bottom-left and bottom-right (clamped strictly inside canvas)
        for px0, px1 in ((3 * scale, ix0 + 3 * scale), (ix1 - 3 * scale, total_w - 3 * scale)):
            pts = _chaikin_closed([(px0, iy1 - 2 * scale), (px1, iy1 - 2 * scale), (min(total_w - 2, px1 + 1), total_h - 3 * scale), (max(2, px0 - 1), total_h - 3 * scale)], 1)
            canv.create_polygon(*_f4e2_flat(pts), fill="#7b7b7b", outline=outline, width=ow, joinstyle="round")
        # Solid bottom threshold sill (3 broad flat slabs)
        rb = _edge_rng_v2(seed, "S4_sill")
        n_sill = 4
        span_l = ix0 - 2 * scale
        span_r = ix1 + 2 * scale
        for i in range(n_sill):
            sx0 = span_l + (span_r - span_l) * (i / n_sill)
            sx1 = span_l + (span_r - span_l) * ((i + 1) / n_sill)
            bc, hc, sc = rb.choice(tones)
            b, h_p, s_p = _f4e2_oval_stone((sx0 + sx1) * 0.5, iy1 + 9 * scale, (sx1 - sx0) * 0.53, 8.8 * scale, 0.0, rb, n_ctrl=8, smooth_iter=1, wobble=0.04)
            _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)

        # Left & right sturdy pillar drums
        for side_tag, px_center in (("left", ix0 - 13 * scale), ("right", ix1 + 13 * scale)):
            rp = _edge_rng_v2(seed, f"S4_{side_tag}")
            y = iy0 + 2 * scale
            while y < iy1 - 4 * scale:
                bh = min(rp.uniform(22, 28) * scale, max(12 * scale, iy1 - y))
                cy = y + bh * 0.5
                bc, hc, sc = rp.choice(tones)
                b, h_p, s_p = _f4e2_oval_stone(px_center, cy, 12.6 * scale, bh * 0.54, rp.uniform(-2, 2), rp, n_ctrl=8, smooth_iter=1, wobble=0.04)
                _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)
                y += bh
        # Pillar cap imposts at top of columns (kept strictly inside [2, total_w-2])
        for px_c in (ix0 - 13 * scale, ix1 + 13 * scale):
            pts = _f4e2_rounded_rect_pts(
                max(2 * scale, px_c - 12.5 * scale),
                iy0 - 11 * scale,
                min(total_w - 2 * scale, px_c + 12.5 * scale),
                iy0 + 3 * scale,
                4 * scale,
                3,
            )
            canv.create_polygon(*_f4e2_flat(pts), fill="#a6a6a6", outline=outline, width=ow, joinstyle="round")

        # Curved overhead arch mortar backing (strictly arch-shaped, zero stray rect corners!)
        n_v = 7
        span_ax0 = ix0 - 16 * scale
        span_ax1 = ix1 + 16 * scale
        arch_thick = round(19 * scale)
        outer_arc = []
        inner_arc = []
        for i in range(n_v + 1):
            t = i / n_v
            ax = span_ax0 + (span_ax1 - span_ax0) * t
            rise = math.sin(math.pi * t) * arch_rise
            outer_arc.append((ax, arch_base_y - rise - arch_thick + 2 * scale))
            inner_arc.append((ax, arch_base_y - rise * 0.30 + 2 * scale))
        canv.create_polygon(*_f4e2_flat(outer_arc + list(reversed(inner_arc))), fill="#4a4a4a", outline=outline, width=ow, joinstyle="round")

        # 7 wedge-shaped voussoirs + raised central keystone
        ra = _edge_rng_v2(seed, "S4_arch")
        for i in range(n_v):
            t0 = i / n_v
            t1 = (i + 1) / n_v
            is_key = (i == n_v // 2)
            extra = 4 * scale if is_key else 0.0
            x0a = span_ax0 + (span_ax1 - span_ax0) * t0
            x1a = span_ax0 + (span_ax1 - span_ax0) * t1
            r0 = math.sin(math.pi * t0) * arch_rise
            r1 = math.sin(math.pi * t1) * arch_rise
            yt0 = max(2.0, arch_base_y - r0 - arch_thick - extra + 1)
            yt1 = max(2.0, arch_base_y - r1 - arch_thick - extra + 1)
            yb0 = arch_base_y - r0 * 0.25 + 2
            yb1 = arch_base_y - r1 * 0.25 + 2
            v_pts = _chaikin_closed([(x0a, yt0), (x1a, yt1), (x1a - 1, yb1), (x0a + 1, yb0)], 1)
            col = "#b6b6b6" if is_key else ra.choice(tones)[0]
            canv.create_polygon(*_f4e2_flat(v_pts), fill=col, outline=outline, width=ow, joinstyle="round")
            if is_key:
                # Subtle top highlight band on keystone
                canv.create_line(x0a + 6 * scale, yt0 + 5 * scale, x1a - 6 * scale, yt1 + 5 * scale, fill="#d2d2d2", width=round(3 * scale), capstyle="round")

        canv.create_rectangle(ix0, iy0, ix1, iy1, fill=inner_bg, outline=outline, width=max(1.5, round(1.8 * scale, 1)))

    elif style == "S5":
        # Few LARGE plump mossy boulders + scalloped olive moss patches + crisp grass tufts!
        ring_pad = round(14 * scale)
        canv.create_rectangle(
            ix0 - ring_pad, iy0 - ring_pad, ix1 + ring_pad, iy1 + ring_pad,
            fill="#474747", outline="#474747", width=0,
        )
        # Only 4 large boulders across top/bottom, 2-3 along sides
        for edge_tag, y_c in (("top", iy0 - 11 * scale), ("bottom", iy1 + 11 * scale)):
            rng = _edge_rng_v2(seed, f"S5_{edge_tag}")
            n_big = 4
            seg_w = inner_w / n_big
            for i in range(n_big):
                cx = ix0 + seg_w * (i + 0.5) + rng.uniform(-4, 4) * scale
                rx = seg_w * rng.uniform(0.50, 0.56)
                ry = rng.uniform(10.5, 13.0) * scale
                cy = y_c + rng.uniform(-1.5, 1.5) * scale
                bc, hc, sc = rng.choice(tones)
                b, h_p, s_p = _f4e2_oval_stone(cx, cy, rx, ry, rng.uniform(-4, 4), rng, n_ctrl=8, wobble=0.07)
                _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)

        for side_tag, x_c in (("left", ix0 - 11 * scale), ("right", ix1 + 11 * scale)):
            rng = _edge_rng_v2(seed, f"S5_{side_tag}")
            y = iy0 + 2 * scale
            while y < iy1 - 4 * scale:
                bh = min(rng.uniform(34, 46) * scale, max(20 * scale, iy1 - y))
                cy = y + bh * 0.5
                bc, hc, sc = rng.choice(tones)
                b, h_p, s_p = _f4e2_oval_stone(x_c, cy, rng.uniform(10.5, 13.0) * scale, bh * 0.56, rng.uniform(-4, 4), rng, n_ctrl=8, wobble=0.07)
                _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)
                y += bh * 0.88

        for cname, ccx, ccy in (
            ("tl", ix0 - 10 * scale, iy0 - 10 * scale),
            ("tr", ix1 + 10 * scale, iy0 - 10 * scale),
            ("bl", ix0 - 10 * scale, iy1 + 10 * scale),
            ("br", ix1 + 10 * scale, iy1 + 10 * scale),
        ):
            rc = _edge_rng_v2(seed, f"S5_c_{cname}")
            bc, hc, sc = rc.choice(corner_tones)
            b, h_p, s_p = _f4e2_oval_stone(ccx, ccy, 13.5 * scale, 12.5 * scale, rc.uniform(-10, 10), rc, n_ctrl=8, wobble=0.07)
            _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)

        # Scalloped olive-green moss cushions draped over top & corners
        moss_spots = [
            (ix0 + 52 * scale, iy0 - 17 * scale, 22 * scale, 7 * scale),
            (ix1 - 68 * scale, iy0 - 16 * scale, 26 * scale, 7.5 * scale),
            (ix0 - 14 * scale, iy0 + 6 * scale, 9 * scale, 15 * scale),
            (ix1 + 14 * scale, iy1 - 2 * scale, 10 * scale, 13 * scale),
            (ix0 + 96 * scale, iy1 + 15 * scale, 20 * scale, 6.5 * scale),
        ]
        for mx, my, mrx, mry in moss_spots:
            rm = _edge_rng_v2(seed, f"S5_m_{int(mx)}")
            mp = _chaikin_closed(
                [
                    (mx + math.cos((k / 8) * math.tau) * mrx * rm.uniform(0.82, 1.16), my + math.sin((k / 8) * math.tau) * mry * rm.uniform(0.75, 1.18))
                    for k in range(8)
                ],
                1,
            )
            canv.create_polygon(*_f4e2_flat(mp), fill="#678754", outline="#283a1f", width=max(1.0, round(1.5 * scale, 1)), joinstyle="round")
            hp = [(mx - mrx * 0.4, my - mry * 0.25), (mx + mrx * 0.25, my - mry * 0.35), (mx + mrx * 0.35, my + mry * 0.1), (mx - mrx * 0.3, my + mry * 0.1)]
            canv.create_polygon(*_f4e2_flat(_chaikin_closed(hp, 1)), fill="#84a96c", outline="")

        # Crisp small grass tufts sprouting from top moss/crevices (kept strictly inside y >= 2)
        tufts = [
            (ix0 + 50 * scale, iy0 - 15 * scale, -1),
            (ix1 - 64 * scale, iy0 - 15 * scale, 1),
            (ix0 + 2 * scale, iy0 - 14 * scale, -1),
            (ix1 - 4 * scale, iy0 - 14 * scale, 1),
        ]
        for gx, gy, lean in tufts:
            for dx, h_b, col in ((-4 * scale, 8 * scale, "#4f723d"), (0, 10.5 * scale, "#79a35a"), (4 * scale, 7.5 * scale, "#5c8246")):
                tip_y = max(2.0 * scale, gy - h_b)
                blade = [(gx + dx - 1.5 * scale, gy + 2 * scale), (gx + dx + lean * 2.5 * scale, tip_y), (gx + dx + 2.0 * scale, gy + 2 * scale)]
                canv.create_polygon(*_f4e2_flat(blade), fill=col, outline=outline, width=max(1.0, round(1.1 * scale, 1)), joinstyle="miter")

        canv.create_rectangle(ix0, iy0, ix1, iy1, fill=inner_bg, outline=outline, width=max(1.5, round(1.8 * scale, 1)))

    elif style == "S6":
        # Minimal hand-drawn wobbly comic border (echoing 4e.1 bubble) + 3 cute tiny pebble accents!
        base_pts = _f4e2_rounded_rect_pts(ix0 - 3 * scale, iy0 - 3 * scale, ix1 + 3 * scale, iy1 + 3 * scale, 11 * scale, steps=3)
        rw = _edge_rng_v2(seed, "S6_wobble")
        # Subdivide straight spans slightly and apply deterministic gentle ink wobble (±1.2 px)
        wob_pts: list[tuple[float, float]] = []
        n_b = len(base_pts)
        for i in range(n_b):
            p0 = base_pts[i]
            p1 = base_pts[(i + 1) % n_b]
            dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            segs = max(1, int(dist / (22 * scale)))
            for j in range(segs):
                t = j / segs
                px = p0[0] + (p1[0] - p0[0]) * t
                py = p0[1] + (p1[1] - p0[1]) * t
                px += rw.uniform(-1.3, 1.3) * scale
                py += rw.uniform(-1.3, 1.3) * scale
                wob_pts.append((px, py))
        canv.create_polygon(*_f4e2_flat(wob_pts), fill=inner_bg, outline=outline, width=max(2, round(3.0 * scale)), joinstyle="round")
        # Tiny comic ink accent hatches near top-left inside border
        canv.create_line(ix0 + 1 * scale, iy0 + 8 * scale, ix0 + 8 * scale, iy0 + 1 * scale, fill="#333333", width=max(1.0, round(1.3 * scale, 1)))
        canv.create_line(ix0 + 2 * scale, iy0 + 14 * scale, ix0 + 14 * scale, iy0 + 2 * scale, fill="#333333", width=max(1.0, round(1.1 * scale, 1)))
        # Only 3 tiny decorative Pebble-gray pebbles tucked outside the border
        rp = _edge_rng_v2(seed, "S6_peb")
        for px, py, rx, ry, rot in (
            (ix0 + 6 * scale, iy1 + 4 * scale, 7.2 * scale, 5.4 * scale, -14),
            (ix0 + 19 * scale, iy1 + 6 * scale, 4.8 * scale, 3.8 * scale, 12),
            (ix1 - 10 * scale, iy0 - 3 * scale, 6.2 * scale, 4.6 * scale, 10),
        ):
            bc, hc, sc = rp.choice(corner_tones)
            b, h_p, s_p = _f4e2_oval_stone(px, py, rx, ry, rot, rp, n_ctrl=8, wobble=0.07)
            _f4e2_draw_stone(canv, b, h_p, s_p, bc, hc, sc, ow)

    return (ix0, iy0, ix1, iy1)


def generate_frames4e2(slice_name: str = "4e.2-frames") -> Path:
    """Render 6 distinct WindowSkin frame styles (S1..S6) using stdlib + Tkinter Canvas ONLY (no Pillow)."""
    from tkinter import font as tkfont

    slice_dir = PROJECT_DIR / "design" / "preview" / slice_name
    detail_dir = slice_dir / "detail"
    slice_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)

    light_rgb = (224, 228, 234)
    dark_rgb = (36, 40, 48)
    outline = "#111111"
    btn_bg = "#e8e2d3"
    hist_bg = "#f5f1e6"
    seed = 42

    styles = [
        ("S1", "Tường đá khít"),
        ("S2", "Góc đá"),
        ("S3", "Phiến đá liền"),
        ("S4", "Cổng đá cuội"),
        ("S5", "Đá rêu"),
        ("S6", "Truyện tranh tối giản"),
    ]

    root = tk.Tk()
    root.withdraw()

    def render_one(style_code: str, mode: str, scale: float, *, split_bg: bool):
        m = _f4e2_inner_metrics(mode, scale)
        it, ir, ib, il = _f4e2_insets(style_code, scale)
        w = m["inner_w"] + il + ir
        h = m["inner_h"] + it + ib

        top = tk.Toplevel(root)
        top.overrideredirect(True)
        top.configure(bg=cfg.TRANSPARENT_KEY)
        top.geometry(f"{w}x{h}+30+30")
        canv = tk.Canvas(top, width=w, height=h, bg=cfg.TRANSPARENT_KEY, highlightthickness=0, bd=0)
        canv.pack()

        ix0, iy0, ix1, iy1 = _f4e2_draw_frame(canv, style_code, m["inner_w"], m["inner_h"], scale, seed)

        # Identical inner widgets across all 6 styles for fair comparison (explicit >=8px pad every edge)
        f_sm = tkfont.Font(root=root, family="Segoe UI", size=-max(9, round(10 * scale)))
        f_b = tkfont.Font(root=root, family="Segoe UI", size=-max(10, round(12 * scale)), weight="bold")
        pad = m["pad"]
        gap = m["gap"]
        y = iy0 + pad

        canv.create_rectangle(ix0 + pad, y, ix0 + pad + round(66 * scale), y + m["h_hdr"], fill=btn_bg, outline=outline, width=max(1, round(scale)))
        canv.create_text(ix0 + pad + round(33 * scale), y + m["h_hdr"] * 0.5, text=("Lịch sử ▴" if mode == "history" else "Lịch sử ▾"), font=f_sm, fill="#111111")
        x_btn = round(20 * scale)
        canv.create_rectangle(ix1 - pad - x_btn, y, ix1 - pad, y + m["h_hdr"], fill="#efe7d2", outline=outline, width=max(1, round(scale)))
        canv.create_text(ix1 - pad - x_btn * 0.5, y + m["h_hdr"] * 0.5 - 0.5, text="×", font=f_b, fill="#111111")
        y += m["h_hdr"] + gap

        if mode == "history":
            hh = m["h_hist"]
            canv.create_rectangle(ix0 + pad, y, ix1 - pad, y + hh, fill=hist_bg, outline="#b8b0a0", width=max(1, round(scale)))
            for li, ln in enumerate(("Bạn: Hôm nay vui không?", "Pebble: Dạ vui lắm! Con học được", "nhiều từ mới ở đây nè.")):
                canv.create_text(ix0 + pad + round(7 * scale), y + round((8 + li * 19) * scale), text=ln, anchor="nw", font=f_sm, fill="#222222")
            y += hh + gap

        if mode == "teach":
            th = m["h_teach"]
            canv.create_text(ix0 + pad, y + th * 0.5, text="Sửa:", anchor="w", font=f_sm, fill="#111111")
            e_x0 = ix0 + pad + round(30 * scale)
            btn_w = round(34 * scale)
            b_gap = round(4 * scale)
            e_x1 = ix1 - pad - (2 * btn_w + 2 * b_gap)
            canv.create_rectangle(e_x0, y, e_x1, y + th, fill="#ffffff", outline="#666666", width=1)
            canv.create_text(e_x0 + round(5 * scale), y + th * 0.5, text="Dạ chào bạn!", anchor="w", font=f_sm, fill="#111111")
            lx0 = e_x1 + b_gap
            canv.create_rectangle(lx0, y, lx0 + btn_w, y + th, fill=btn_bg, outline=outline, width=1)
            canv.create_text(lx0 + btn_w * 0.5, y + th * 0.5, text="Lưu", font=f_sm, fill="#111111")
            hx0 = lx0 + btn_w + b_gap
            canv.create_rectangle(hx0, y, hx0 + btn_w, y + th, fill=btn_bg, outline=outline, width=1)
            canv.create_text(hx0 + btn_w * 0.5, y + th * 0.5, text="Hủy", font=f_sm, fill="#111111")
            y += th + gap

        ih = m["h_inp"]
        send_w = round(44 * scale)
        canv.create_rectangle(ix0 + pad, y, ix1 - pad - send_w - round(4 * scale), y + ih, fill="#ffffff", outline="#555555", width=1)
        canv.create_text(ix0 + pad + round(6 * scale), y + ih * 0.5, text="Nhắn cho Pebble...", anchor="w", font=f_sm, fill="#777777")
        sx0 = ix1 - pad - send_w
        canv.create_rectangle(sx0, y, ix1 - pad, y + ih, fill=btn_bg, outline=outline, width=1)
        canv.create_text(sx0 + send_w * 0.5, y + ih * 0.5, text="Gửi", font=f_sm, fill="#111111")

        # Sanity check: bottom padding strictly >= 8 px at 100% DPI
        bottom_gap = iy1 - (y + ih)
        if bottom_gap < max(8, round(8 * scale)):
            raise RuntimeError(f"{style_code}/{mode}/@{scale} bottom_gap={bottom_gap} < 8px")

        raw = _stdlib_capture_safe(root, top, canv, w, h)
        top.destroy()
        comp = _stdlib_composite_key(raw, w, h, light_rgb, (dark_rgb if split_bg else None))
        return comp, w, h

    size_summary: list[str] = []
    try:
        # 1) Main overview SEND_ME.png: 2 cols x 3 rows, all teach mode, 100% DPI, split light/dark bg!
        cell_w, cell_h, label_h = 440, 210, 28
        sheet_w = cell_w * 2
        sheet_h = (cell_h + label_h) * 3
        sheet_rows = _stdlib_make_rows(sheet_w, sheet_h, (244, 244, 244))

        for idx, (scode, sname) in enumerate(styles):
            comp, tw, th = render_one(scode, "teach", 1.0, split_bg=True)
            r, c = divmod(idx, 2)
            ox = c * cell_w
            oy = r * (cell_h + label_h)
            lbl_rows = _stdlib_render_label(root, cell_w, label_h, f"{scode} — {sname} (teach, 100% DPI, {tw}×{th}px)", bold=True)
            _stdlib_blit_rgb(sheet_rows, sheet_w, sheet_h, lbl_rows, cell_w, label_h, ox, oy)
            # Split background: left half light, right half dark
            _stdlib_fill_rect(sheet_rows, sheet_w, sheet_h, ox, oy + label_h, ox + cell_w // 2, oy + label_h + cell_h, light_rgb)
            _stdlib_fill_rect(sheet_rows, sheet_w, sheet_h, ox + cell_w // 2, oy + label_h, ox + cell_w, oy + label_h + cell_h, dark_rgb)
            _stdlib_blit_rgb(sheet_rows, sheet_w, sheet_h, comp, tw, th, ox + (cell_w - tw) // 2, oy + label_h + (cell_h - th) // 2)

        out_main = slice_dir / "SEND_ME.png"
        write_png(out_main, sheet_w, sheet_h, [bytes(r) for r in sheet_rows])
        print(f"saved {out_main} ({sheet_w}x{sheet_h})")

        # 2) Detail sheets S1.png..S6.png: compact, teach, history at 100% (left) & 150% (right)
        d_cw_l, d_cw_r = 420, 600
        d_lh = 26
        d_rh = [208, 252, 348]
        d_w = d_cw_l + d_cw_r
        d_h = sum(rh + d_lh for rh in d_rh)

        for scode, sname in styles:
            d_rows = _stdlib_make_rows(d_w, d_h, light_rgb)
            cy = 0
            line_parts = [f"{scode} ({sname}):"]
            for r_idx, mode in enumerate(("compact", "teach", "history")):
                rh = d_rh[r_idx]
                for c_idx, (scale, cw, x0) in enumerate(((1.0, d_cw_l, 0), (1.5, d_cw_r, d_cw_l))):
                    comp, tw, th = render_one(scode, mode, scale, split_bg=True)
                    pct = int(round(scale * 100))
                    lbl = f"{scode} — {sname} | {mode} | {pct}% DPI ({tw}×{th}px)"
                    lbl_rows = _stdlib_render_label(root, cw, d_lh, lbl, bg_hex="#e6e8ec", font_px=12)
                    _stdlib_blit_rgb(d_rows, d_w, d_h, lbl_rows, cw, d_lh, x0, cy)
                    _stdlib_fill_rect(d_rows, d_w, d_h, x0, cy + d_lh, x0 + cw // 2, cy + d_lh + rh, light_rgb)
                    _stdlib_fill_rect(d_rows, d_w, d_h, x0 + cw // 2, cy + d_lh, x0 + cw, cy + d_lh + rh, dark_rgb)
                    _stdlib_blit_rgb(d_rows, d_w, d_h, comp, tw, th, x0 + (cw - tw) // 2, cy + d_lh + (rh - th) // 2)
                    if c_idx == 0:
                        line_parts.append(f"{mode}={tw}x{th}")
                cy += d_lh + rh
            out_detail = detail_dir / f"{scode}.png"
            write_png(out_detail, d_w, d_h, [bytes(r) for r in d_rows])
            print(f"saved {out_detail} ({d_w}x{d_h})")
            size_summary.append(" ".join(line_parts))
    finally:
        root.destroy()

    print("--- SIZE SUMMARY (100% DPI) ---")
    for line in size_summary:
        print(line)
    return out_main


def generate_input4e2(slice_name: str = "4e.2") -> Path:
    """Capture REAL PetBodyWindow.input_win: 6 rows (idle & hover scrollbar) x 2 themes."""
    import tempfile
    from unittest import mock

    from core import app_paths
    from core.engine import Engine
    from storage import db
    from ui.pet_body import PetBodyWindow

    slice_dir = PROJECT_DIR / "design" / "preview" / slice_name
    detail_dir = slice_dir / "detail"
    slice_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)
    for old_png in detail_dir.glob("*.png"):
        old_png.unlink()

    light_rgb = (224, 228, 234)
    dark_rgb = (36, 40, 48)
    cw, ch, lh = 430, 270, 28
    modes = ("compact", "teach", "history", "history_long_idle", "history_long_hover", "history_teach")
    themes = (("light", "Theme light (mặc định)"), ("night", "Theme night (Nền đá đêm)"))
    labels = {
        "compact": "compact",
        "teach": "teach",
        "history": "history (ngắn, không thanh cuộn)",
        "history_long_idle": "history dài — nghỉ (thumb 4px mờ)",
        "history_long_hover": "history dài — rê chuột (7px + ▲▼)",
        "history_teach": "history_teach",
    }
    short_msgs = (
        ("Bạn", "Hôm nay Pebble vui không?"),
        (app_paths.APP_NAME, "Dạ vui lắm! Con học thêm được nhiều từ mới nha."),
    )
    long_msgs = short_msgs + (
        ("Bạn", "Giỏi quá! Hôm nay trời đẹp không?"),
        (app_paths.APP_NAME, "Con thấy ấm áp lắm khi có bạn trò chuyện cùng."),
        ("Bạn", "Con có nhớ từ 'dễ thương' không?"),
        (app_paths.APP_NAME, "Có chứ ạ, nghĩa là đáng yêu và dễ mến."),
        ("Bạn", "Tốt lắm, tối nay mình kể chuyện tiếp nha."),
        (app_paths.APP_NAME, "Dạ, con giữ lịch sử chỉ trong RAM thôi."),
        ("Bạn", "Tin cuối để kiểm tra thanh cuộn nè!"),
    )

    sheet_w = cw * len(themes)
    sheet_h = (ch + lh) * len(modes)
    sheet_rows = _stdlib_make_rows(sheet_w, sheet_h, (244, 244, 244))

    with tempfile.TemporaryDirectory() as tmp:
        conn = db.connect(Path(tmp) / "preview.db")
        db.init_schema(conn)
        eng = Engine(conn, debug=False)
        with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0):
            win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
            try:
                for c_idx, (theme_name, theme_label) in enumerate(themes):
                    win.set_frame_theme(theme_name, persist=False)
                    for r_idx, mode in enumerate(modes):
                        win._set_hist_sb_hover(False)
                        win._chat_history.clear()
                        chosen_msgs = long_msgs if mode.startswith("history_long") else short_msgs
                        for spk, txt in chosen_msgs:
                            win._chat_history.add(spk, txt)
                        win._refresh_history_view(force_bottom=True)
                        win.entry.delete(0, tk.END)
                        win._sync_entry_placeholder()
                        if mode == "compact":
                            win._history_expanded = False
                            win._hide_teach_box()
                            win._show_input_popup()
                        elif mode == "teach":
                            win._history_expanded = False
                            win._open_teach_box("Câu đúng:", mode="sai_wrong")
                            win.teach_entry.delete(0, tk.END)
                            win.teach_entry.insert(0, "Dạ chào bạn ạ!")
                        elif mode in ("history", "history_long_idle", "history_long_hover"):
                            win._hide_teach_box()
                            win._open_history_view()
                            win._refresh_history_view(force_bottom=True)
                            if mode == "history_long_hover":
                                win._set_hist_sb_hover(True)
                        else:
                            win._open_history_view()
                            win._open_teach_box("Câu đúng:", mode="sai_wrong")
                            win.teach_entry.delete(0, tk.END)
                            win.teach_entry.insert(0, "Dạ chào bạn ạ!")

                        win.input_win.geometry(f"{win._input_w}x{win._input_h}+80+80")
                        try:
                            win.input_win.wm_attributes("-transparentcolor", "")
                        except tk.TclError:
                            pass
                        win.root.update_idletasks()
                        win.root.update()
                        time.sleep(0.08)
                        win.root.update()
                        if mode == "history_long_hover":
                            win._set_hist_sb_hover(True)
                            win.root.update()
                        tw, th = win._input_w, win._input_h
                        raw_rows = capture_hwnd_rgb(win.input_win.winfo_id(), tw, th)
                        try:
                            win.input_win.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
                        except tk.TclError:
                            pass

                        comp_split = _stdlib_composite_key(raw_rows, tw, th, light_rgb, dark_rgb)
                        comp_light = _stdlib_composite_key(raw_rows, tw, th, light_rgb)
                        comp_dark = _stdlib_composite_key(raw_rows, tw, th, dark_rgb)
                        write_png(detail_dir / f"{theme_name}_{mode}_100_light.png", tw, th, comp_light)
                        write_png(detail_dir / f"{theme_name}_{mode}_100_dark.png", tw, th, comp_dark)

                        ry = r_idx * (ch + lh)
                        ox = c_idx * cw
                        lbl_txt = f"{labels[mode]} | {theme_label} | {tw}×{th}px"
                        lbl_rows = _stdlib_render_label(win.root, cw, lh, lbl_txt, bold=True)
                        _stdlib_blit_rgb(sheet_rows, sheet_w, sheet_h, lbl_rows, cw, lh, ox, ry)
                        _stdlib_fill_rect(sheet_rows, sheet_w, sheet_h, ox, ry + lh, ox + cw // 2, ry + lh + ch, light_rgb)
                        _stdlib_fill_rect(sheet_rows, sheet_w, sheet_h, ox + cw // 2, ry + lh, ox + cw, ry + lh + ch, dark_rgb)
                        _stdlib_blit_rgb(
                            sheet_rows,
                            sheet_w,
                            sheet_h,
                            comp_split,
                            tw,
                            th,
                            ox + (cw - tw) // 2,
                            ry + lh + (ch - th) // 2,
                        )
            finally:
                win.close()
        conn.close()

    out_path = slice_dir / "SEND_ME.png"
    write_png(out_path, sheet_w, sheet_h, [bytes(r) for r in sheet_rows])
    print(f"saved {out_path} ({sheet_w}x{sheet_h})")
    return out_path


def generate_input4e21(slice_name: str = "4e.2.1") -> Path:
    """Capture slice-4e.2.1 real PetBodyWindow.input_win: 6 rows x 2 themes @100% + DPI detail PNGs."""
    import tempfile
    from unittest import mock

    from core import app_paths
    from core.engine import Engine
    from storage import db
    from ui.pet_body import PetBodyWindow

    slice_dir = PROJECT_DIR / "design" / "preview" / slice_name
    detail_dir = slice_dir / "detail"
    slice_dir.mkdir(parents=True, exist_ok=True)
    detail_dir.mkdir(parents=True, exist_ok=True)
    for old_png in detail_dir.glob("*.png"):
        old_png.unlink()

    light_rgb = (224, 228, 234)
    dark_rgb = (36, 40, 48)
    cw, ch, lh = 430, 270, 28
    modes = ("compact", "teach", "history", "history_long_idle", "history_long_hover", "history_teach")
    themes = (("light", "light"), ("night", "night"))
    labels = {
        "compact": "compact",
        "teach": "teach",
        "history": "history (ngắn)",
        "history_long_idle": "history dài (nghỉ 4px)",
        "history_long_hover": "history dài (rê 7px + ▲▼)",
        "history_teach": "history_teach",
    }
    sample_msgs = (
        ("Bạn", "Hôm nay Pebble vui không?"),
        (app_paths.APP_NAME, "Dạ vui lắm! Con học thêm được nhiều từ mới nha."),
        ("Bạn", "Giỏi quá!"),
    )
    long_msgs = sample_msgs + (
        (app_paths.APP_NAME, "Con thấy ấm áp lắm khi bạn trò chuyện cùng."),
        ("Bạn", "Con có nhớ từ 'dễ thương' không?"),
        (app_paths.APP_NAME, "Có chứ ạ, nghĩa là đáng yêu và dễ mến."),
        ("Bạn", "Tối nay mình kể chuyện tiếp nha!"),
    )

    sheet_w = cw * len(themes)
    sheet_h = (ch + lh) * len(modes)
    sheet_rows = _stdlib_make_rows(sheet_w, sheet_h, (244, 244, 244))

    with tempfile.TemporaryDirectory() as tmp:
        conn = db.connect(Path(tmp) / "preview.db")
        db.init_schema(conn)
        eng = Engine(conn, debug=False)
        with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0):
            win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
            try:
                for c_idx, (theme_name, theme_label) in enumerate(themes):
                    win.set_frame_theme(theme_name, persist=False)
                    for r_idx, mode in enumerate(modes):
                        win._set_hist_sb_hover(False)
                        win._chat_history.clear()
                        chosen = long_msgs if mode.startswith("history_long") else sample_msgs
                        for spk, txt in chosen:
                            win._chat_history.add(spk, txt)
                        win._refresh_history_view(force_bottom=True)
                        win.entry.delete(0, tk.END)
                        win._sync_entry_placeholder()
                        if mode == "compact":
                            win._history_expanded = False
                            win._hide_teach_box()
                            win._show_input_popup()
                        elif mode == "teach":
                            win._history_expanded = False
                            win._open_teach_box("Câu đúng:", mode="sai_wrong")
                            win.teach_entry.delete(0, tk.END)
                            win.teach_entry.insert(0, "Dạ chào bạn ạ!")
                        elif mode in ("history", "history_long_idle", "history_long_hover"):
                            win._hide_teach_box()
                            win._open_history_view()
                            win._refresh_history_view(force_bottom=True)
                            if mode == "history_long_hover":
                                win._set_hist_sb_hover(True)
                        else:
                            win._open_history_view()
                            win._open_teach_box("Câu đúng:", mode="sai_wrong")
                            win.teach_entry.delete(0, tk.END)
                            win.teach_entry.insert(0, "Dạ chào bạn ạ!")

                        win.input_win.geometry(f"{win._input_w}x{win._input_h}+80+80")
                        try:
                            win.input_win.wm_attributes("-transparentcolor", "")
                        except tk.TclError:
                            pass
                        win.root.update_idletasks()
                        win.root.update()
                        time.sleep(0.08)
                        win.root.update()
                        if mode == "history_long_hover":
                            win._set_hist_sb_hover(True)
                            win.root.update()
                        tw, th = win._input_w, win._input_h
                        raw_rows = capture_hwnd_rgb(win.input_win.winfo_id(), tw, th)
                        try:
                            win.input_win.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
                        except tk.TclError:
                            pass

                        comp_split = _stdlib_composite_key(raw_rows, tw, th, light_rgb, dark_rgb)
                        comp_bg = _stdlib_composite_key(raw_rows, tw, th, light_rgb if theme_name == "light" else dark_rgb)
                        write_png(detail_dir / f"{theme_name}_{mode}_100.png", tw, th, comp_bg)

                        ry = r_idx * (ch + lh)
                        ox = c_idx * cw
                        lbl_txt = f"{labels[mode]} | {theme_label} | {tw}×{th}px"
                        lbl_rows = _stdlib_render_label(win.root, cw, lh, lbl_txt, bold=True)
                        _stdlib_blit_rgb(sheet_rows, sheet_w, sheet_h, lbl_rows, cw, lh, ox, ry)
                        _stdlib_fill_rect(sheet_rows, sheet_w, sheet_h, ox, ry + lh, ox + cw // 2, ry + lh + ch, light_rgb)
                        _stdlib_fill_rect(sheet_rows, sheet_w, sheet_h, ox + cw // 2, ry + lh, ox + cw, ry + lh + ch, dark_rgb)
                        _stdlib_blit_rgb(
                            sheet_rows,
                            sheet_w,
                            sheet_h,
                            comp_split,
                            tw,
                            th,
                            ox + (cw - tw) // 2,
                            ry + lh + (ch - th) // 2,
                        )
            finally:
                win.close()

        # Also save DPI 125/150/175/200% detail captures for history_teach (both themes)
        for scale in (1.25, 1.5, 1.75, 2.0):
            pct = int(round(scale * 100))
            with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=scale):
                win_d = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                try:
                    for spk, txt in sample_msgs:
                        win_d._chat_history.add(spk, txt)
                    for theme_name in ("light", "night"):
                        win_d.set_frame_theme(theme_name, persist=False)
                        win_d._open_history_view()
                        win_d._open_teach_box("Câu đúng:", mode="sai_wrong")
                        win_d.teach_entry.delete(0, tk.END)
                        win_d.teach_entry.insert(0, "Dạ chào bạn ạ!")
                        win_d.input_win.geometry(f"{win_d._input_w}x{win_d._input_h}+20+20")
                        try:
                            win_d.input_win.wm_attributes("-transparentcolor", "")
                        except tk.TclError:
                            pass
                        win_d.root.update_idletasks()
                        win_d.root.update()
                        time.sleep(0.06)
                        win_d.root.update()
                        tw, th = win_d._input_w, win_d._input_h
                        raw_rows = capture_hwnd_rgb(win_d.input_win.winfo_id(), tw, th)
                        try:
                            win_d.input_win.wm_attributes("-transparentcolor", cfg.TRANSPARENT_KEY)
                        except tk.TclError:
                            pass
                        comp_bg = _stdlib_composite_key(raw_rows, tw, th, light_rgb if theme_name == "light" else dark_rgb)
                        write_png(detail_dir / f"{theme_name}_history_teach_{pct}.png", tw, th, comp_bg)
                finally:
                    win_d.close()
        conn.close()

    out_path = slice_dir / "SEND_ME.png"
    write_png(out_path, sheet_w, sheet_h, [bytes(r) for r in sheet_rows])
    print(f"saved {out_path} ({sheet_w}x{sheet_h})")
    return out_path


if __name__ == "__main__":
    main()
