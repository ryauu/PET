"""Unit and GUI tests for Slice 4f.3: read-only 'SẮP CÓ' section in Settings window."""

from __future__ import annotations

import re
import tkinter as tk
import unittest
from pathlib import Path

from storage import db
from ui import settings_window as sw_mod
from ui import skin as skin_mod

PROJECT_DIR = Path(__file__).resolve().parent.parent


class TestSlice4f3(unittest.TestCase):
    def test_1_upcoming_features_copy_no_switches_no_dates_no_slice_codes(self) -> None:
        """'SẮP CÓ' has exact 4 read-only items with zero slice codes, internal keys, or target dates."""
        expected_labels = (
            "Nhắc việc",
            "Mở ứng dụng",
            "Thẻ ghi nhớ",
            "Cho ăn tài liệu",
        )
        self.assertEqual(sw_mod.UPCOMING_GROUP_TITLE, "SẮP CÓ")
        self.assertEqual(tuple(item.label for item in sw_mod.UPCOMING_FEATURES), expected_labels)
        self.assertEqual(sw_mod.UPCOMING_FEATURES[0].description, "Nhắc hạn bài tập.")
        self.assertEqual(sw_mod.SETTINGS_GROUPS[-1], "SẮP CÓ")

        # No overlap with active toggles
        active_labels = {sp.label.lower() for sp in sw_mod.SETTINGS_REGISTRY}
        active_keys = {sp.key.lower() for sp in sw_mod.SETTINGS_REGISTRY}
        for item in sw_mod.UPCOMING_FEATURES:
            self.assertNotIn(item.label.lower(), active_labels)
            self.assertNotIn(item.label.lower(), active_keys)

        forbidden_re = re.compile(
            r"\b(4a|4b|4c|4d|4e|4f|5a|6a|slice|config\.json|walk_taskbar|mockup|q[1-4]|202\d)\b"
            r"|\d{1,2}/\d{1,2}|tháng\s+\d",
            re.IGNORECASE,
        )
        for item in sw_mod.UPCOMING_FEATURES:
            self.assertTrue(item.description.strip())
            for field in (sw_mod.UPCOMING_GROUP_TITLE, item.label, item.description):
                self.assertIsNone(
                    forbidden_re.search(field),
                    f"Forbidden internal term or date in upcoming copy: {field!r}",
                )

    def test_2_upcoming_section_is_read_only_no_hover_no_click_and_fits_all_dpis(self) -> None:
        """Upcoming rows render cleanly across light/night and 100..200% DPI with zero hover/click actions."""
        wa_1366 = (0, 0, 1366, 728)
        root = tk.Tk()
        root.withdraw()
        try:
            for theme in ("light", "night"):
                for scale in (1.0, 1.25, 1.5, 1.75, 2.0):
                    toggles: list[tuple[str, bool]] = []
                    sk = skin_mod.PngWallSkin(theme=theme)
                    sw = sw_mod.SettingsWindow(
                        root,
                        skin=sk,
                        dpi_scale=scale,
                        work_area=wa_1366,
                        on_toggle=lambda k, v: toggles.append((k, v)),
                    )
                    try:
                        root.update()
                        self.assertLessEqual(sw.win_h, wa_1366[3] - wa_1366[1], f"{theme}@{scale}")
                        self.assertTrue(sw.scrollbar_visible, f"{theme}@{scale} should show scrollbar with SẮP CÓ")
                        self.assertEqual(len(sw._row_rects), len(sw_mod.SETTINGS_REGISTRY))

                        cv = sw.list_canvas
                        labels = [
                            cv.itemcget(iid, "text")
                            for iid in cv.find_withtag("settings_upcoming_label")
                        ]
                        self.assertEqual(
                            labels,
                            ["Nhắc việc", "Mở ứng dụng", "Thẻ ghi nhớ", "Cho ăn tài liệu"],
                        )
                        subs = [
                            cv.itemcget(iid, "text")
                            for iid in cv.find_withtag("settings_upcoming_sub")
                        ]
                        self.assertEqual(len(subs), 4)

                        # Every upcoming canvas item stays strictly inside viewport width
                        for iid in cv.find_withtag("settings_upcoming"):
                            bb = cv.bbox(iid)
                            self.assertIsNotNone(bb)
                            self.assertLessEqual(
                                bb[2],
                                sw._viewport_w,
                                f"{theme}@{scale} item {iid} overflows viewport width {sw._viewport_w}: {bb}",
                            )

                        # Scroll to bottom and verify motion + click never hover or toggle anything
                        cv.yview_moveto(1.0)
                        sw._sync_list_bg_y()
                        for iid in cv.find_withtag("settings_upcoming_label"):
                            bb = cv.bbox(iid)
                            self.assertIsNotNone(bb)
                            cx = int((bb[0] + bb[2]) // 2)
                            cy = int((bb[1] + bb[3]) // 2)
                            ev_y = int(round(cy - cv.canvasy(0)))
                            self.assertIsNone(sw._row_at_canvas_y(ev_y))
                            ev = type("E", (), {"x": cx, "y": ev_y})()
                            sw._on_list_motion(ev)  # type: ignore[arg-type]
                            self.assertIsNone(sw._hovered_key)
                            sw._on_list_click(ev)  # type: ignore[arg-type]
                            self.assertEqual(toggles, [])
                    finally:
                        sw.close()
        finally:
            root.destroy()

    def test_3_schema_v12_and_layer_isolation_unchanged(self) -> None:
        """Schema stays v12 and ui/settings_window.py has zero SQL, PIL, or threading."""
        src = (PROJECT_DIR / "ui" / "settings_window.py").read_text(encoding="utf-8")
        for forbidden in ("sqlite3", "SELECT ", "INSERT ", "UPDATE ", "DELETE ", "import PIL", "from PIL", "threading"):
            self.assertNotIn(forbidden, src, f"Forbidden {forbidden!r} in ui/settings_window.py")
        self.assertEqual(db.get_latest_schema_version(), 12)


if __name__ == "__main__":
    unittest.main()
