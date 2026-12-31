"""Unit and GUI tests for Slice 4f.7: custom borderless rounded PetContextMenu (Style A)."""

from __future__ import annotations

import re
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from core import app_paths
from core.engine import Engine
from storage import db
from ui import context_menu as cm
from ui import skin as skin_mod
from ui import ui_config as cfg
from ui.pet_body import PetBodyWindow

PROJECT_DIR = Path(__file__).resolve().parent.parent


def _make_standard_menu(
    master: tk.Misc,
    *,
    skin: skin_mod.PngWallSkin,
    dpi_scale: float = 1.0,
    debug: bool = False,
    work_area: tuple[int, int, int, int] = (0, 0, 1366, 720),
    callbacks: dict[str, list[str]] | None = None,
) -> cm.PetContextMenu:
    log = callbacks["calls"] if callbacks is not None else []
    menu = cm.PetContextMenu(
        master,
        skin=skin,
        dpi_scale=dpi_scale,
        work_area_provider=lambda: work_area,
    )
    menu.add_command(label="Nói chuyện", command=lambda: log.append("Nói chuyện"))
    menu.add_command(label="Nhật ký", command=lambda: log.append("Nhật ký"))
    menu.add_command(label="Nhân vật...", command=lambda: log.append("Nhân vật..."))
    menu.add_command(label="Cài đặt...", command=lambda: log.append("Cài đặt..."))
    menu.add_command(label="Ẩn pet", command=lambda: log.append("Ẩn pet"))
    if debug:
        menu.add_command(label="Bảng debug", command=lambda: log.append("Bảng debug"))
    menu.add_separator()
    menu.add_command(label=f"{app_paths.APP_NAME} v{app_paths.APP_VERSION}", state=tk.DISABLED)
    menu.add_command(label="Thoát", command=lambda: log.append("Thoát"))
    return menu


class TestSlice4f7(unittest.TestCase):
    def test_1_compute_menu_position_flips_and_clamps_near_edges(self) -> None:
        """Menu opens bottom-right normally, flips left/up near edges, and clamps strictly inside work_area."""
        wa = (0, 0, 1280, 720)
        mw, mh = 180, 220
        m = cfg.WORK_AREA_MARGIN

        # Normal center position -> bottom-right of cursor
        self.assertEqual(cm.compute_menu_position(400, 200, mw, mh, wa), (400, 200))

        # Near right edge -> flips left
        self.assertEqual(cm.compute_menu_position(1250, 200, mw, mh, wa), (1250 - mw, 200))

        # Near bottom edge -> flips up
        self.assertEqual(cm.compute_menu_position(400, 690, mw, mh, wa), (400, 690 - mh))

        # Near bottom-right corner -> flips both left and up
        self.assertEqual(cm.compute_menu_position(1270, 710, mw, mh, wa), (1270 - mw, 710 - mh))

        # Beyond left/top edge -> clamped to margin
        self.assertEqual(cm.compute_menu_position(-50, -30, mw, mh, wa), (m, m))

        # Far beyond right/bottom -> clamped strictly inside
        x, y = cm.compute_menu_position(2500, 1500, mw, mh, wa)
        self.assertGreaterEqual(x, wa[0] + m)
        self.assertGreaterEqual(y, wa[1] + m)
        self.assertLessEqual(x + mw, wa[2] - m)
        self.assertLessEqual(y + mh, wa[3] - m)

        # Anchor slightly right of edge where flipping left would go negative -> clamped to left+margin
        x2, y2 = cm.compute_menu_position(100, 100, 180, 220, (0, 0, 220, 260))
        self.assertEqual((x2, y2), (m, m))

    def test_2_menu_style_a_1px_border_no_shadow_amber_hover_all_items_including_thoat(self) -> None:
        """Style A uses 1 px subtle border, ZERO drop shadow, and uniform amber hover including Thoát."""
        root = tk.Tk()
        root.withdraw()
        try:
            for theme_name in ("light", "night"):
                skin = skin_mod.PngWallSkin(theme=theme_name)
                calls: list[str] = []
                menu = _make_standard_menu(
                    root,
                    skin=skin,
                    dpi_scale=1.0,
                    debug=False,
                    callbacks={"calls": calls},
                )
                try:
                    menu.open_at(300, 200)
                    root.update()
                    assert menu._win is not None and menu._canvas is not None
                    self.assertTrue(bool(menu._win.overrideredirect()))
                    self.assertEqual(menu._win.cget("bg"), cfg.TRANSPARENT_KEY)

                    # Exactly 1 background polygon, 1 px subtle border, zero shadow polygon
                    bg_ids = menu._canvas.find_withtag("menu_bg")
                    self.assertEqual(len(bg_ids), 1)
                    self.assertEqual(float(menu._canvas.itemcget(bg_ids[0], "width")), 1.0)
                    self.assertEqual(
                        str(menu._canvas.itemcget(bg_ids[0], "outline")).lower(),
                        menu.colors["border"].lower(),
                    )
                    self.assertEqual(len(menu._canvas.find_withtag("menu_shadow")), 0)
                    self.assertEqual(len(menu._canvas.find_withtag("menu_hover")), 0)

                    # Separator raises TclError for label
                    with self.assertRaises(tk.TclError):
                        menu.entrycget(5, "label")

                    # Disabled version row cannot be hovered or triggered
                    menu.set_hover_index(6)
                    self.assertIsNone(menu.hover_index)
                    self.assertFalse(menu.trigger_index(6))
                    self.assertEqual(calls, [])

                    # Every enabled command item (including Thoát) uses amber hover #f2b03c + bold dark text
                    end_idx = menu.index("end")
                    assert end_idx is not None
                    for idx in range(end_idx + 1):
                        if idx in (5, 6):
                            continue
                        menu.set_hover_index(idx)
                        hover_ids = menu._canvas.find_withtag("menu_hover")
                        self.assertEqual(len(hover_ids), 1, f"{theme_name} idx={idx}")
                        self.assertEqual(
                            str(menu._canvas.itemcget(hover_ids[0], "fill")).lower(),
                            skin.palette.accent.lower(),
                        )
                        self.assertEqual(skin.palette.accent.lower(), "#f2b03c")
                        tid = menu._text_ids[idx]
                        self.assertEqual(
                            str(menu._canvas.itemcget(tid, "fill")).lower(),
                            "#1a1c22",
                        )
                        assert menu._font_bold is not None
                        self.assertEqual(
                            str(menu._canvas.itemcget(tid, "font")),
                            str(menu._font_bold.name),
                        )
                        self.assertEqual(str(menu._font_bold.actual("weight")), "bold")

                    # Clicking Thoát triggers amber hover check passed and fires callback
                    self.assertTrue(menu.trigger_index(end_idx))
                    self.assertEqual(calls, ["Thoát"])
                    self.assertFalse(menu.is_open())
                finally:
                    menu.close()
        finally:
            root.destroy()

    def test_3_dismiss_on_escape_outside_click_focus_out_and_no_stacking_on_second_right_click(self) -> None:
        """Menu closes on Escape, outside left/right click, focus loss, item click-before-callback, and never stacks."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(":memory:")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                try:
                    # focus_force must be invoked on open for Windows overrideredirect
                    menu = win.menu
                    assert isinstance(menu, cm.PetContextMenu)
                    with mock.patch.object(
                        tk.Toplevel,
                        "focus_force",
                        autospec=True,
                        side_effect=tk.Toplevel.focus_force,
                    ) as ff_mock:
                        win._on_right_click(SimpleNamespace(x_root=win._pet_x + 20, y_root=win._pet_y + 20))  # type: ignore[arg-type]
                        self.assertTrue(menu.is_open())
                        self.assertGreaterEqual(ff_mock.call_count, 1)

                    # Escape closes
                    menu._on_escape(SimpleNamespace())  # type: ignore[arg-type]
                    self.assertFalse(menu.is_open())

                    # Outside left click closes
                    win._on_right_click(SimpleNamespace(x_root=win._pet_x + 20, y_root=win._pet_y + 20))  # type: ignore[arg-type]
                    self.assertTrue(menu.is_open())
                    menu._on_button_press_1(SimpleNamespace(x_root=0, y_root=0))  # type: ignore[arg-type]
                    self.assertFalse(menu.is_open())

                    # Outside right click NOT on pet closes without reopening
                    win._on_right_click(SimpleNamespace(x_root=win._pet_x + 20, y_root=win._pet_y + 20))  # type: ignore[arg-type]
                    menu._on_button_press_3(SimpleNamespace(x_root=0, y_root=0))  # type: ignore[arg-type]
                    self.assertFalse(menu.is_open())

                    # Outside right click ON pet replaces old Toplevel cleanly (no stacking)
                    win._on_right_click(SimpleNamespace(x_root=win._pet_x + 15, y_root=win._pet_y + 15))  # type: ignore[arg-type]
                    first_win = menu._win
                    assert first_win is not None
                    menu._on_button_press_3(SimpleNamespace(x_root=win._pet_x + 40, y_root=win._pet_y + 40))  # type: ignore[arg-type]
                    self.assertTrue(menu.is_open())
                    self.assertIsNot(menu._win, first_win)
                    self.assertFalse(bool(first_win.winfo_exists()))

                    # Direct open_at twice also replaces without stacking
                    second_win = menu._win
                    assert second_win is not None
                    menu.open_at(win._pet_x + 25, win._pet_y + 25)
                    self.assertTrue(menu.is_open())
                    self.assertIsNot(menu._win, second_win)
                    self.assertFalse(bool(second_win.winfo_exists()))

                    # Focus loss check closes menu
                    with mock.patch.object(menu, "_has_own_focus", return_value=False):
                        menu._check_focus_lost()
                    self.assertFalse(menu.is_open())

                    # Menu closes BEFORE running item command
                    seen_open_during_cmd: list[bool] = []
                    menu.add_command(
                        label="Kiểm thứ tự",
                        command=lambda: seen_open_during_cmd.append(menu.is_open()),
                    )
                    menu.open_at(win._pet_x + 20, win._pet_y + 20)
                    last_idx = menu.index("end")
                    assert last_idx is not None
                    menu.trigger_index(last_idx)
                    self.assertEqual(seen_open_during_cmd, [False])
                finally:
                    win.close()
            finally:
                conn.close()

    def test_4_pet_stays_still_while_menu_open_and_closes_on_hide_drag_close(self) -> None:
        """Pet pauses walking and climbing while context menu is open; drag/hide/close dismiss the menu."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(":memory:")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                try:
                    # Walking freeze
                    win._walk_taskbar = True
                    win._is_moving = True
                    win._facing = 1
                    win._walk_ticks_left = 10
                    start_x, start_y = win._pet_x, win._pet_y
                    win._on_right_click(SimpleNamespace(x_root=start_x + 20, y_root=start_y + 20))  # type: ignore[arg-type]
                    self.assertTrue(win.menu.is_open())
                    self.assertFalse(win._is_moving)
                    for _ in range(5):
                        win._step_animation()
                    self.assertEqual((win._pet_x, win._pet_y), (start_x, start_y))
                    self.assertFalse(win._is_moving)

                    # Climbing freeze (pet must not climb away from open menu)
                    win.climb.state.mode = "climb_up"
                    win.climb.state.wall_side = "right"
                    climb_y = win._pet_y - 60
                    win._pet_y = climb_y
                    win._step_animation()
                    self.assertEqual(win._pet_y, climb_y)
                    self.assertEqual(win.climb.state.mode, "climb_up")

                    # Left press (drag start) closes menu
                    win._on_left_press(SimpleNamespace(x_root=win._pet_x + 10, y_root=win._pet_y + 10))  # type: ignore[arg-type]
                    self.assertFalse(win.menu.is_open())
                    win._drag_origin = None

                    # hide_pet closes menu
                    win._on_right_click(SimpleNamespace(x_root=win._pet_x + 20, y_root=win._pet_y + 20))  # type: ignore[arg-type]
                    self.assertTrue(win.menu.is_open())
                    win.hide_pet()
                    self.assertFalse(win.menu.is_open())
                    win.show_pet()

                    # close() closes menu
                    win._on_right_click(SimpleNamespace(x_root=win._pet_x + 20, y_root=win._pet_y + 20))  # type: ignore[arg-type]
                    self.assertTrue(win.menu.is_open())
                    win.close()
                    self.assertFalse(win.menu.is_open())
                finally:
                    win.close()
            finally:
                conn.close()

    def test_5_dpi_100_to_200_no_text_clipping_and_theme_sync(self) -> None:
        """All menu labels fit without clipping across DPI 100%-200%, and live theme switch syncs menu colors."""
        root = tk.Tk()
        root.withdraw()
        try:
            skin = skin_mod.PngWallSkin(theme="light")
            prev_h = 0
            for dpi in (1.0, 1.25, 1.5, 1.75, 2.0):
                menu = _make_standard_menu(root, skin=skin, dpi_scale=dpi, debug=True)
                mw, mh, rects = menu.compute_layout()
                self.assertGreater(mh, prev_h, f"height must grow with DPI ({dpi})")
                prev_h = mh
                inner_pad = menu._metrics["inner_pad_x"]
                assert menu._font_bold is not None and menu._ver_font is not None
                for idx, item in enumerate(menu._items):
                    if item.kind == "separator":
                        continue
                    rx0, _ry0, rx1, _ry1 = rects[idx]
                    avail_w = (rx1 - rx0) - 2 * inner_pad
                    fnt = menu._ver_font if item.state == tk.DISABLED else menu._font_bold
                    needed_w = int(fnt.measure(item.label))
                    self.assertGreaterEqual(
                        avail_w,
                        needed_w,
                        f"clipped at DPI {dpi}: {item.label!r} ({needed_w} > {avail_w})",
                    )
                self.assertGreater(mw, 0)
        finally:
            root.destroy()

        # Live theme sync on real PetBodyWindow
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(":memory:")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                try:
                    win.set_frame_theme("light", persist=False)
                    win._on_right_click(SimpleNamespace(x_root=win._pet_x + 20, y_root=win._pet_y + 20))  # type: ignore[arg-type]
                    light_bg = win.menu.colors["bg"]
                    light_fg = win.menu.colors["text"]

                    win.set_frame_theme("night", persist=False)
                    self.assertEqual(win.menu.theme_name, "night")
                    self.assertNotEqual(win.menu.colors["bg"], light_bg)
                    self.assertNotEqual(win.menu.colors["text"], light_fg)
                    assert win.menu._canvas is not None
                    bg_id = win.menu._canvas.find_withtag("menu_bg")[0]
                    self.assertEqual(
                        str(win.menu._canvas.itemcget(bg_id, "fill")).lower(),
                        win.menu.colors["bg"].lower(),
                    )

                    win.set_frame_theme("light", persist=False)
                    self.assertEqual(win.menu.theme_name, "light")
                    self.assertEqual(win.menu.colors["bg"], light_bg)
                finally:
                    win.close()
            finally:
                conn.close()

    def test_6_layer_isolation_schema_v12_and_copy_menu_preserved(self) -> None:
        """context_menu.py has zero SQL/PIL/thread/network imports; schema stays v12; Sao chép tk.Menu preserved."""
        src = (PROJECT_DIR / "ui" / "context_menu.py").read_text(encoding="utf-8")
        forbidden_sql = re.compile(r"\b(select |insert |update |delete |drop |alter |sqlite3)\b", re.I)
        self.assertIsNone(forbidden_sql.search(src))
        for banned in ("PIL", "ImageTk", "threading", "subprocess", "socket", "urllib", "requests"):
            self.assertNotIn(banned, src)

        self.assertEqual(db.get_latest_schema_version(), 12)

        pet_body_src = (PROJECT_DIR / "ui" / "pet_body.py").read_text(encoding="utf-8")
        self.assertIn('menu = tk.Menu(self.input_win, tearoff=0)', pet_body_src)
        self.assertIn('menu.add_command(label="Sao chép"', pet_body_src)


if __name__ == "__main__":
    unittest.main()
