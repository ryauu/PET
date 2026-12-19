"""Unit tests for Slice 5a.3: Pebble titles, bubble avoid_rect, _hide_teach_box focus/resize."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from ui import pet_canvas
from ui import ui_config as cfg
from ui.pet_body import PetBodyWindow

PROJECT_DIR = Path(__file__).resolve().parent.parent


class TestSlice5a3(unittest.TestCase):
    def test_1_window_titles_use_pebble(self) -> None:
        """PET_WINDOW_TITLE and DebugPanel title use 'Pebble'; cli.py remains untouched."""
        self.assertEqual(cfg.PET_WINDOW_TITLE, "Pebble")
        dbg_src = (PROJECT_DIR / "ui" / "debug_panel.py").read_text(encoding="utf-8")
        self.assertIn('self.win.title("Pebble Debug")', dbg_src)
        self.assertNotIn("my_pet Debug", dbg_src)
        cli_src = (PROJECT_DIR / "cli.py").read_text(encoding="utf-8")
        self.assertIn("my_pet CLI", cli_src)

    def test_2_compute_bubble_position_avoid_rect_three_cases(self) -> None:
        """(i) non-overlapping unchanged; (ii) overlap moves above; (iii) near-top falls back safely."""
        wa = (0, 0, 1366, 728)
        bub_w, bub_h = 220, 60

        # (i) No overlap -> exact same position as avoid_rect=None
        base_pos = pet_canvas.compute_bubble_position(600, 500, 200, 200, bub_w, bub_h, wa)
        far_rect = (10, 10, 200, 90)
        self.assertEqual(
            pet_canvas.compute_bubble_position(600, 500, 200, 200, bub_w, bub_h, wa, avoid_rect=far_rect),
            base_pos,
        )

        # (ii) Overlap with room above input_win (pet near taskbar)
        inp_rect = (530, 380, 886, 492)
        bx, by = pet_canvas.compute_bubble_position(
            600, 500, 200, 200, bub_w, bub_h, wa, avoid_rect=inp_rect
        )
        self.assertEqual(by, inp_rect[1] - bub_h - cfg.BUBBLE_GAP_PX)
        self.assertLessEqual(by + bub_h, inp_rect[1])
        self.assertGreaterEqual(by, wa[1])

        # (iii) Overlap when pet is near top of work_area (above_y=12 >= 0 overlaps top_inp_rect,
        # and above_avoid=-56 < 0) -> falls back cleanly below avoid_rect, clamped inside wa
        top_inp_rect = (530, 12, 886, 120)
        bx_top, by_top = pet_canvas.compute_bubble_position(
            600, 80, 200, 200, bub_w, bub_h, wa, avoid_rect=top_inp_rect
        )
        self.assertEqual(by_top, top_inp_rect[3] + cfg.BUBBLE_GAP_PX)
        self.assertGreaterEqual(bx_top, wa[0])
        self.assertLessEqual(bx_top + bub_w, wa[2])
        self.assertGreaterEqual(by_top, wa[1])
        self.assertLessEqual(by_top + bub_h, wa[3])

        # Tight work_area where neither above nor below avoid_rect fits -> still strictly clamped
        tight_wa = (0, 0, 400, 160)
        tight_inp = (30, 40, 370, 140)
        tx, ty = pet_canvas.compute_bubble_position(
            100, 20, 120, 120, 200, 60, tight_wa, avoid_rect=tight_inp
        )
        self.assertGreaterEqual(tx, tight_wa[0])
        self.assertLessEqual(tx + 200, tight_wa[2])
        self.assertGreaterEqual(ty, tight_wa[1])
        self.assertLessEqual(ty + 60, tight_wa[3])

    def test_3_hide_teach_box_focus_and_resize_when_mapped_vs_hidden(self) -> None:
        """_hide_teach_box focuses entry and resizes popups iff input_win is mapped."""
        win = object.__new__(PetBodyWindow)
        win.teach_entry = mock.MagicMock()
        win.teach_frame = mock.MagicMock()
        win.entry = mock.MagicMock()
        win.input_win = mock.MagicMock()
        win._position_input_popup = mock.MagicMock()  # type: ignore[method-assign]
        win._reposition_popups = mock.MagicMock()  # type: ignore[method-assign]

        # When mapped -> focuses entry, shrinks input_win, repositions bubble
        win.input_win.winfo_ismapped.return_value = True
        win._hide_teach_box()
        win.entry.focus_set.assert_called_once()
        win._position_input_popup.assert_called_once()
        win._reposition_popups.assert_called_once()

        # When hidden -> does NOT steal focus or resize
        win.entry.reset_mock()
        win._position_input_popup.reset_mock()
        win._reposition_popups.reset_mock()
        win.input_win.winfo_ismapped.return_value = False
        win._hide_teach_box()
        win.entry.focus_set.assert_not_called()
        win._position_input_popup.assert_not_called()
        win._reposition_popups.assert_not_called()

    def test_4_hide_input_popup_withdraws_then_repositions_bubble(self) -> None:
        """_hide_input_popup withdraws first, clears teach box without focusing entry, then repositions bubble."""
        win = object.__new__(PetBodyWindow)
        win.teach_entry = mock.MagicMock()
        win.teach_frame = mock.MagicMock()
        win.entry = mock.MagicMock()
        win.input_win = mock.MagicMock()
        win._position_input_popup = mock.MagicMock()  # type: ignore[method-assign]
        win._reposition_popups = mock.MagicMock()  # type: ignore[method-assign]

        call_order: list[str] = []
        state = {"mapped": True}

        def _withdraw() -> None:
            call_order.append("withdraw")
            state["mapped"] = False

        win.input_win.withdraw.side_effect = _withdraw
        win.input_win.winfo_ismapped.side_effect = lambda: state["mapped"]
        win._reposition_popups.side_effect = lambda: call_order.append("reposition")

        win._hide_input_popup()
        self.assertEqual(call_order, ["withdraw", "reposition"])
        win.entry.focus_set.assert_not_called()
        win._position_input_popup.assert_not_called()


if __name__ == "__main__":
    unittest.main()
