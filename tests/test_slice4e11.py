"""Unit tests for Slice 4e.1.1: one-shot context action buttons & bubble shrinking."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from storage import db
from ui import bubble_view
from ui.pet_body import PetBodyWindow


class TestSlice4e11(unittest.TestCase):
    def test_1_controller_consume_actions_injected_clock(self) -> None:
        """consume_actions drops 30s action hold to normal 4-12s TTL and enables Q5 body-click close."""
        now = [50.0]
        ctrl = bubble_view.BubbleStateController(clock=lambda: now[0])

        hold_act = ctrl.show("Xin chào bạn nha!", has_actions=True)
        self.assertEqual(hold_act, 30000)
        self.assertTrue(ctrl.has_actions)
        self.assertFalse(ctrl.on_body_click())  # Q5: still ignores body click while buttons exist

        now[0] += 5.0
        new_hold = ctrl.consume_actions("Xin chào bạn nha!")
        expected_total = bubble_view.compute_bubble_duration_ms("Xin chào bạn nha!", has_actions=False)
        self.assertEqual(new_hold, expected_total - 1000)
        self.assertFalse(ctrl.has_actions)
        self.assertEqual(ctrl.state, "shown")
        self.assertEqual(ctrl.alpha, 1.0)
        self.assertTrue(ctrl.on_body_click())  # Now behaves like normal bubble
        self.assertEqual(ctrl.state, "hidden")

        # Calling consume_actions when hovering keeps hover_hold and restarts normal hold on leave
        ctrl.show("Thử hover rồi bấm", has_actions=True)
        ctrl.on_hover_enter()
        self.assertIsNone(ctrl.consume_actions("Thử hover rồi bấm"))
        self.assertEqual(ctrl.state, "hover_hold")
        self.assertFalse(ctrl.has_actions)
        restarted = ctrl.on_hover_leave()
        expected_hover = bubble_view.compute_bubble_duration_ms("Thử hover rồi bấm", has_actions=False) - 1000
        self.assertEqual(restarted, expected_hover)

    def test_2_all_four_bubble_kinds_strip_and_shrink_on_click(self) -> None:
        """Every bubble kind strips all buttons, shrinks height, and returns to normal TTL on consume."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.init_schema(conn)
            eng = Engine(conn, debug=False)
            win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
            try:
                for kind, data, expected_count in (
                    ("chat_reply", None, 2),
                    ("chat_unknown", None, 1),
                    ("ask_word", "mèo", 3),
                    ("rule_reaction", None, 2),
                ):
                    text = "Một câu trả lời thử nghiệm để kiểm tra co lại."
                    win._show_bubble(text, kind=kind, data=data)
                    win.root.update()
                    self.assertEqual(len(win.bubble_actions.winfo_children()), expected_count)
                    self.assertTrue(win._bubble_has_actions)
                    self.assertEqual(win._bubble_ctrl.hold_ms, 30000)
                    h_before = win._bubble_h

                    win._consume_bubble_actions()
                    win.root.update()
                    self.assertEqual(len(win.bubble_actions.winfo_children()), 0)
                    self.assertFalse(win._bubble_has_actions)
                    self.assertLess(win._bubble_h, h_before, f"bubble did not shrink for kind={kind}")
                    self.assertLess(win._bubble_ctrl.hold_ms, 12000)
                    self.assertTrue(win._bubble_ctrl.on_body_click())
            finally:
                win.close()
                conn.close()

    def test_3_sai_roi_hides_dung_and_protects_last_turn_context(self) -> None:
        """Clicking 'Sai rồi' hides 'Đúng' immediately so last_turn_context cannot be consumed accidentally."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.init_schema(conn)
            eng = Engine(conn, debug=False)
            win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
            try:
                # Teach initial reply for "xin chào"
                eng.handle("xin chào")
                eng.handle("/sai dạ chào")
                win._dispatch("xin chào")
                win.root.update()
                pills = win.bubble_actions.winfo_children()
                self.assertEqual([p.cget("text") for p in pills], ["Đúng", "Sai rồi"])
                h_before = win._bubble_h

                # Click "Sai rồi" pill
                pills[1].invoke()
                win.root.update()

                # teach_frame is open, ALL pills gone (no "Đúng" left to click!), bubble shrunk
                self.assertTrue(win.teach_frame.winfo_ismapped())
                self.assertEqual(len(win.bubble_actions.winfo_children()), 0)
                self.assertFalse(win._bubble_has_actions)
                self.assertLess(win._bubble_h, h_before)
                self.assertIsNotNone(eng.last_turn_context)

                # Submitting correction succeeds cleanly and overrides reply
                win.teach_entry.delete(0, "end")
                win.teach_entry.insert(0, "dạ con chào ạ")
                win._on_teach_submit()
                win.root.update()
                self.assertEqual(eng.handle("xin chào").text, "dạ con chào ạ")
            finally:
                win.close()
                conn.close()

    def test_4_day_con_and_day_nghia_hide_immediately_and_manual_typing_works(self) -> None:
        """Q-B: 'Dạy con' and 'Dạy nghĩa' hide all buttons immediately; manual commands still work after Cancel."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.init_schema(conn)
            eng = Engine(conn, debug=False)
            win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
            try:
                # 1) chat_unknown -> click "Dạy con" -> button disappears immediately, Cancel, manual /sai works
                eng.handle("chào buổi sáng")
                win._show_bubble("Con chưa biết trả lời câu này.", kind="chat_unknown", data=None)
                win.root.update()
                h_u_before = win._bubble_h
                pills_u = win.bubble_actions.winfo_children()
                self.assertEqual([p.cget("text") for p in pills_u], ["Dạy con"])
                pills_u[0].invoke()
                win.root.update()
                self.assertTrue(win.teach_frame.winfo_ismapped())
                self.assertEqual(len(win.bubble_actions.winfo_children()), 0)
                self.assertLess(win._bubble_h, h_u_before)
                win._cancel_teach_box()
                r_manual_sai = eng.handle("/sai dạ chào buổi sáng ạ")
                self.assertEqual(r_manual_sai.text, "Dạ, con nhớ rồi.")
                self.assertEqual(eng.handle("chào buổi sáng").text, "dạ chào buổi sáng ạ")

                # 2) ask_word -> click "Dạy nghĩa" -> all 3 buttons disappear immediately, Cancel, manual teach works
                win._show_bubble("Từ 'mèo' là gì ạ?", kind="ask_word", data="mèo")
                win.root.update()
                h_w_before = win._bubble_h
                pills_w = win.bubble_actions.winfo_children()
                self.assertEqual([p.cget("text") for p in pills_w], ["Dạy nghĩa", "Là lời khen", "Là lời chửi"])
                pills_w[0].invoke()
                win.root.update()
                self.assertTrue(win.teach_frame.winfo_ismapped())
                self.assertEqual(len(win.bubble_actions.winfo_children()), 0)
                self.assertLess(win._bubble_h, h_w_before)
                win._cancel_teach_box()
                r_manual_teach = eng.handle("mèo là động vật")
                self.assertEqual(r_manual_teach.text, "Đã nhớ: mèo là động vật")
            finally:
                win.close()
                conn.close()


if __name__ == "__main__":
    unittest.main()
