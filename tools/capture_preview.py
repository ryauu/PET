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


def generate_sheet16(
    slice_name: str,
    out_root: Path | None = None,
    compare_from: str | None = None,
) -> Path:
    """Render 4x4 full-expression sheet (optionally +Row 5 comparisons) into SEND_ME.png."""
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
        print(f"saved {tile_path}")

    extra_paths: dict[str, Path] = {}
    if compare_from:
        cg_expr = expressions.get_expression("binh_thuong", ("canh_giac",))
        cg_state = BodyState.from_expression_dict(cg_expr, bubble_text=None)

        orig_factor = pet_canvas._tense_pupil_factor
        try:
            pet_canvas._tense_pupil_factor = lambda _p: 1.0  # type: ignore[assignment]
            pet_canvas.draw_pet(canvas, cg_state, phase=1, facing=-1, blink=False, tilt_offset=0.0)
            tk_root.update_idletasks()
            tk_root.update()
            pa_a_path = detail_dir / "canh_giac_pa_a.png"
            write_png(pa_a_path, cell_w, cell_h, capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h))
            extra_paths["pa_a"] = pa_a_path
            print(f"saved {pa_a_path}")
        finally:
            pet_canvas._tense_pupil_factor = orig_factor

        pet_canvas.draw_pet(canvas, cg_state, phase=1, facing=-1, blink=False, tilt_offset=0.0)
        tk_root.update_idletasks()
        tk_root.update()
        pa_b_path = detail_dir / "canh_giac_pa_b.png"
        write_png(pa_b_path, cell_w, cell_h, capture_hwnd_rgb(canvas.winfo_id(), cell_w, cell_h))
        extra_paths["pa_b"] = pa_b_path
        print(f"saved {pa_b_path}")
    tk_root.destroy()

    # Step 2: Compose 4 cols x 4 rows grid (plus optional Row 5 comparison row)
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

    grid_cols = 4
    grid_rows = 4
    if compare_from:
        prev_phan_khich = root_dir / compare_from / "detail" / "phan_khich.png"
        if not prev_phan_khich.exists():
            raise FileNotFoundError(f"Missing baseline comparison tile: {prev_phan_khich}")

        _compose_grid_png(
            [
                ("binh_thuong", tile_paths["binh_thuong"], False),
                ("+canh_giac PA-A (tense)", extra_paths["pa_a"], False),
                ("+canh_giac PA-B (tense -10%)", extra_paths["pa_b"], False),
            ],
            grid_cols=3,
            grid_rows=1,
            cell_w=cell_w,
            cell_h=cell_h,
            label_h=label_h,
            ref_path=None,
            out_path=detail_dir / "canh_giac_compare.png",
        )
        _compose_grid_png(
            [
                (f"phan_khich Trước ({compare_from})", prev_phan_khich, False),
                (f"phan_khich Sau ({slice_name})", tile_paths["phan_khich"], False),
            ],
            grid_cols=2,
            grid_rows=1,
            cell_w=cell_w,
            cell_h=cell_h,
            label_h=label_h,
            ref_path=None,
            out_path=detail_dir / "phan_khich_before_after.png",
        )
        slots.extend(
            [
                ("+canh_giac PA-A (tense)", extra_paths["pa_a"], False),
                ("+canh_giac PA-B (tense -10%)", extra_paths["pa_b"], False),
                (f"phan_khich Trước ({compare_from})", prev_phan_khich, False),
                (f"phan_khich Sau ({slice_name})", tile_paths["phan_khich"], False),
            ]
        )
        grid_rows = 5

    send_me_path = slice_dir / "SEND_ME.png"
    return _compose_grid_png(
        slots,
        grid_cols=grid_cols,
        grid_rows=grid_rows,
        cell_w=cell_w,
        cell_h=cell_h,
        label_h=label_h,
        ref_path=ref_path,
        out_path=send_me_path,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Render my_pet expression previews into design/preview/<slice>/")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p16 = sub.add_parser("sheet16", help="Render 4x4 full expression sheet into design/preview/<slice>/SEND_ME.png")
    p16.add_argument("--slice", default="4a.1.2", help="Target slice subfolder name under design/preview/")
    p16.add_argument(
        "--compare-from",
        default=None,
        help="Optional previous slice folder under design/preview/ to append Row 5 comparisons",
    )
    args = parser.parse_args()
    if args.cmd == "sheet16":
        generate_sheet16(args.slice, compare_from=args.compare_from)


if __name__ == "__main__":
    main()
