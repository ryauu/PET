"""Custom character selector, single-image uploader, and click-to-place anchor dialog (no SQL)."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any

from ui import character_painter as cp
from ui import ui_config as cfg

PREVIEW_SIZE = 200
COPYRIGHT_NOTICE = "Lưu ý bản quyền: Chỉ tải lên ảnh bạn tự vẽ hoặc có quyền sử dụng."


def canvas_click_to_anchor(x: float, y: float, size: int = PREVIEW_SIZE) -> tuple[float, float]:
    """Convert preview canvas pixel click into clamped normalized [0.05, 0.95] anchor (u, v)."""
    s = max(1.0, float(size))
    u = round(min(0.95, max(0.05, float(x) / s)), 3)
    v = round(min(0.95, max(0.05, float(y) / s)), 3)
    return (u, v)


class CharacterDialog:
    """Toplevel UI to choose Pebble/custom sprites, upload 1 PNG, and click-edit anchors."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        current_id: str,
        characters_dir: Path | str | None,
        on_pick: Callable[[str], bool],
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self._characters_dir = cp.get_characters_dir(characters_dir)
        self._on_pick = on_pick
        self._on_close = on_close
        self._selected_id = current_id or cfg.CHARACTER_DEFAULT_ID
        self._pack_ids: list[str] = []
        self._preview_photo: Any = None
        self._anchor_mode = tk.StringVar(value="feet")
        self._facing_var = tk.IntVar(value=-1)
        self._status_var = tk.StringVar(value="")

        self.win = tk.Toplevel(parent)
        self.win.title("Nhân vật")
        self.win.resizable(False, False)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        wrap = tk.Frame(self.win, padx=10, pady=10)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text=COPYRIGHT_NOTICE,
            fg="#8a4b00",
            bg="#fff6e0",
            wraplength=410,
            justify=tk.LEFT,
            padx=8,
            pady=5,
            font=("Segoe UI", 8),
        ).grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))

        left = tk.Frame(wrap)
        left.grid(row=1, column=0, sticky="ns", padx=(0, 10))
        tk.Label(left, text="Danh sách nhân vật:", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.listbox = tk.Listbox(left, width=22, height=9, exportselection=False)
        self.listbox.pack(fill=tk.BOTH, expand=True, pady=(4, 6))
        self.listbox.bind("<<ListboxSelect>>", self._on_listbox_pick)

        btn_upload = tk.Button(left, text="Tải ảnh (PNG)...", command=self._on_upload)
        btn_upload.pack(fill=tk.X, pady=(0, 4))
        if not cp.is_pillow_available():
            btn_upload.configure(state=tk.DISABLED)
            self._status_var.set("Chưa cài Pillow (pip install pillow) — chỉ dùng được Pebble.")
        tk.Button(left, text="Áp dụng", command=self._on_apply).pack(fill=tk.X, pady=(0, 4))
        tk.Button(left, text="Về Pebble mặc định", command=self._on_reset_pebble).pack(fill=tk.X)

        right = tk.Frame(wrap)
        right.grid(row=1, column=1, sticky="n")
        tk.Label(right, text="Xem trước & đặt điểm neo (bấm lên ảnh):", font=("Segoe UI", 9, "bold")).pack(
            anchor="w"
        )
        self.preview_canvas = tk.Canvas(
            right,
            width=PREVIEW_SIZE,
            height=PREVIEW_SIZE,
            bg="#efefef",
            highlightbackground="#aaaaaa",
            highlightthickness=1,
        )
        self.preview_canvas.pack(pady=(4, 6))
        self.preview_canvas.bind("<Button-1>", self._on_preview_click)

        mode_row = tk.Frame(right)
        mode_row.pack(fill=tk.X)
        tk.Radiobutton(
            mode_row,
            text="Chân (xanh lá +)",
            variable=self._anchor_mode,
            value="feet",
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT)
        tk.Radiobutton(
            mode_row,
            text="Miệng (xanh dương o)",
            variable=self._anchor_mode,
            value="mouth",
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT, padx=(6, 0))

        facing_row = tk.Frame(right)
        facing_row.pack(fill=tk.X, pady=(4, 0))
        tk.Label(facing_row, text="Hướng ảnh gốc:", font=("Segoe UI", 8)).pack(side=tk.LEFT)
        tk.Radiobutton(
            facing_row,
            text="Trái",
            variable=self._facing_var,
            value=-1,
            command=self._on_facing_change,
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT, padx=(4, 0))
        tk.Radiobutton(
            facing_row,
            text="Phải",
            variable=self._facing_var,
            value=1,
            command=self._on_facing_change,
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT, padx=(4, 0))

        bottom = tk.Frame(wrap)
        bottom.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        tk.Label(bottom, textvariable=self._status_var, font=("Segoe UI", 8), fg="#333333").pack(
            side=tk.LEFT
        )
        tk.Button(bottom, text="Đóng", width=8, command=self.close).pack(side=tk.RIGHT)

        self._refresh_list(select_id=self._selected_id)

    def _refresh_list(self, *, select_id: str | None = None) -> None:
        self.listbox.delete(0, tk.END)
        self._pack_ids = [cfg.CHARACTER_DEFAULT_ID]
        self.listbox.insert(tk.END, "Pebble (mặc định)")

        for pack in cp.list_character_packs(characters_dir=self._characters_dir):
            self._pack_ids.append(pack.pack_id)
            self.listbox.insert(tk.END, pack.name)

        target = select_id or self._selected_id
        idx = self._pack_ids.index(target) if target in self._pack_ids else 0
        self._selected_id = self._pack_ids[idx]
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(idx)
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        self.preview_canvas.delete("all")
        self._preview_photo = None
        if self._selected_id == cfg.CHARACTER_DEFAULT_ID:
            self.preview_canvas.create_text(
                PREVIEW_SIZE // 2,
                PREVIEW_SIZE // 2,
                text="Pebble\n(mặc định, vẽ bằng code)",
                justify=tk.CENTER,
                fill="#444444",
                font=("Segoe UI", 9),
            )
            return

        if not cp.is_pillow_available():
            self.preview_canvas.create_text(
                PREVIEW_SIZE // 2,
                PREVIEW_SIZE // 2,
                text="Chưa cài Pillow",
                fill="#8a0000",
                font=("Segoe UI", 9),
            )
            return

        try:
            pack = cp.load_character_pack(self._selected_id, characters_dir=self._characters_dir)
            self._facing_var.set(pack.default_facing)
            from PIL import Image, ImageTk

            with Image.open(pack.resolve_image_path("binh_thuong")) as opened:
                rgba = opened.convert("RGBA")
                w, h = rgba.size
                ratio = float(PREVIEW_SIZE - 16) / float(max(w, h))
                nw, nh = max(1, round(w * ratio)), max(1, round(h * ratio))
                fitted = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
                self._preview_photo = ImageTk.PhotoImage(fitted)
            self.preview_canvas.create_image(
                PREVIEW_SIZE // 2,
                PREVIEW_SIZE // 2,
                image=self._preview_photo,
            )

            fx = pack.anchor_feet[0] * PREVIEW_SIZE
            fy = pack.anchor_feet[1] * PREVIEW_SIZE
            self.preview_canvas.create_line(fx - 7, fy, fx + 7, fy, fill="#1a9e3c", width=2)
            self.preview_canvas.create_line(fx, fy - 7, fx, fy + 7, fill="#1a9e3c", width=2)

            mx = pack.anchor_mouth[0] * PREVIEW_SIZE
            my = pack.anchor_mouth[1] * PREVIEW_SIZE
            self.preview_canvas.create_oval(mx - 5, my - 5, mx + 5, my + 5, outline="#1c64d1", width=2)
        except Exception as exc:
            self._status_var.set(f"Không xem trước được: {exc}")

    def _on_listbox_pick(self, _event: tk.Event[tk.Misc]) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._pack_ids):
            self._selected_id = self._pack_ids[idx]
            self._refresh_preview()

    def _on_preview_click(self, event: tk.Event[tk.Misc]) -> None:
        if self._selected_id == cfg.CHARACTER_DEFAULT_ID:
            return
        pt = canvas_click_to_anchor(event.x, event.y, PREVIEW_SIZE)
        try:
            if self._anchor_mode.get() == "mouth":
                cp.update_pack_metadata(
                    self._selected_id,
                    anchor_mouth=pt,
                    characters_dir=self._characters_dir,
                )
                self._status_var.set(f"Đã đặt điểm miệng: {pt}")
            else:
                cp.update_pack_metadata(
                    self._selected_id,
                    anchor_feet=pt,
                    characters_dir=self._characters_dir,
                )
                self._status_var.set(f"Đã đặt điểm chân: {pt}")
            self._refresh_preview()
            self._on_pick(self._selected_id)
        except Exception as exc:
            self._status_var.set(f"Lỗi lưu điểm neo: {exc}")

    def _on_facing_change(self) -> None:
        if self._selected_id == cfg.CHARACTER_DEFAULT_ID:
            return
        try:
            cp.update_pack_metadata(
                self._selected_id,
                default_facing=int(self._facing_var.get()),
                characters_dir=self._characters_dir,
            )
            self._on_pick(self._selected_id)
            self._status_var.set("Đã lưu hướng ảnh gốc.")
        except Exception as exc:
            self._status_var.set(f"Lỗi lưu hướng ảnh: {exc}")

    def _on_upload(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self.win,
            title="Chọn ảnh nhân vật (PNG/WebP)",
            filetypes=[("Ảnh PNG / WebP", "*.png;*.webp"), ("Tất cả file", "*.*")],
        )
        if not chosen:
            return
        try:
            pack = cp.import_single_sprite(
                chosen,
                default_facing=int(self._facing_var.get()),
                characters_dir=self._characters_dir,
            )
            self._selected_id = pack.pack_id
            self._refresh_list(select_id=pack.pack_id)
            self._on_pick(pack.pack_id)
            self._status_var.set(f"Đã nhập và áp dụng: {pack.name}")
        except Exception as exc:
            messagebox.showerror("Không thể nhập ảnh", str(exc), parent=self.win)
            self._status_var.set(f"Lỗi nhập ảnh: {exc}")

    def _on_apply(self) -> None:
        ok = self._on_pick(self._selected_id)
        if ok:
            self._status_var.set(f"Đã chọn: {self._selected_id}")
        else:
            self._status_var.set("Không áp dụng được, đã quay về Pebble.")

    def _on_reset_pebble(self) -> None:
        self._selected_id = cfg.CHARACTER_DEFAULT_ID
        self._on_pick(cfg.CHARACTER_DEFAULT_ID)
        self._refresh_list(select_id=cfg.CHARACTER_DEFAULT_ID)
        self._status_var.set("Đã quay về Pebble mặc định.")

    def close(self) -> None:
        self._preview_photo = None
        if self._on_close is not None:
            self._on_close()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
