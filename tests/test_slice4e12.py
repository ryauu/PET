"""Unit and UI tests for Slice 4e.1.2: hide 'Đúng / Sai rồi' on confirmed (input_norm, reply_text) pairs."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.engine import Engine, Reply
from mind import language, vitality
from storage import db
from ui import ui_config as cfg
from ui.chat_window import ChatWindow
from ui.pet_body import PetBodyWindow


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


class TestSlice4e12(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "mind.db"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn)
        self.mono = _FakeClock(100.0)
        self.wall = _FakeClock(1_700_000_000.0)
        self.engine = Engine(self.conn, clock=self.mono, wall_clock=self.wall, debug=False)

    def tearDown(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def test_1_teach_via_day_con_accent_variants_and_restart(self) -> None:
        """'lô', 'Lô', 'lô nha' share input_norm 'lô' (confirmed); 'lo' is separate and asks once; persists across restart."""
        r0 = self.engine.handle("lô")
        self.assertEqual(r0.kind, "ask_word")
        self.engine.handle("/sai Dạ lô bạn")

        # Exact accent-preserving variants share input_norm='lô' -> confirmed
        for text in ("lô", "Lô", "lô nha"):
            r = self.engine.handle(text)
            self.assertEqual(r.kind, "chat_reply", text)
            self.assertEqual(r.text, "Dạ lô bạn", text)
            self.assertEqual(r.data, "confirmed", text)

        # Accentless 'lo' has a DIFFERENT input_norm -> still asks confirmation once
        r_no_accent = self.engine.handle("lo")
        self.assertEqual(r_no_accent.kind, "chat_reply")
        self.assertEqual(r_no_accent.text, "Dạ lô bạn")
        self.assertIsNone(r_no_accent.data)

        # Confirm 'lo' via /dung -> next 'lo' is confirmed too
        self.engine.handle("/dung")
        r_no_accent_2 = self.engine.handle("lo")
        self.assertEqual(r_no_accent_2.kind, "chat_reply")
        self.assertEqual(r_no_accent_2.data, "confirmed")

        # Restart Engine on same SQLite file -> still confirmed
        self.conn.close()
        self.conn = db.connect(self.db_path)
        restarted = Engine(self.conn, clock=self.mono, wall_clock=self.wall, debug=False)
        for text in ("lô", "Lô", "lô nha", "lo"):
            rr = restarted.handle(text)
            self.assertEqual(rr.kind, "chat_reply", f"restart {text}")
            self.assertEqual(rr.data, "confirmed", f"restart {text}")

    def test_2_teach_via_sai_roi_confirms_new_and_unconfirms_rejected_old(self) -> None:
        """Correcting via 'Sai rồi' (/sai) confirms the new reply and unconfirms the rejected old reply."""
        self.engine.handle("lô")
        self.engine.handle("/sai câu cũ")
        self.assertTrue(language.is_reply_confirmed(self.conn, "lô", "câu cũ"))

        self.engine.handle("lô")
        self.engine.handle("/sai câu mới")
        self.assertTrue(language.is_reply_confirmed(self.conn, "lô", "câu mới"))
        self.assertFalse(language.is_reply_confirmed(self.conn, "lô", "câu cũ"))

        r = self.engine.handle("lô")
        self.assertEqual(r.kind, "chat_reply")
        self.assertEqual(r.text, "câu mới")
        self.assertEqual(r.data, "confirmed")

    def test_3_fuzzy_and_unconfirmed_emotion_replies_still_ask(self) -> None:
        """Fuzzy match and unconfirmed emotion reply stay unconfirmed until /dung."""
        self.engine.handle("xin chào buổi sáng")
        self.engine.handle("/sai chào buổi sáng nha")

        r_fuzzy = self.engine.handle("chào buổi sáng nhé")
        self.assertEqual(r_fuzzy.kind, "chat_reply")
        self.assertEqual(r_fuzzy.text, "chào buổi sáng nha")
        self.assertIsNone(r_fuzzy.data)

        self.engine.handle("/dung")
        r_fuzzy_2 = self.engine.handle("chào buổi sáng nhé")
        self.assertEqual(r_fuzzy_2.kind, "chat_reply")
        self.assertEqual(r_fuzzy_2.data, "confirmed")

        # Emotion reply (praise) is NOT confirmed until user explicitly confirms
        self.engine.handle("/khen giỏi")
        r_praise = self.engine.handle("con giỏi lắm")
        self.assertEqual(r_praise.kind, "chat_reply")
        self.assertIsNone(r_praise.data)
        confirmed_text = r_praise.text
        self.engine.handle("/dung")
        self.assertTrue(language.is_reply_confirmed(self.conn, "con giỏi lắm", confirmed_text))
        r_praise_2 = self.engine.handle("con giỏi lắm")
        self.assertEqual(r_praise_2.kind, "chat_reply")
        self.assertEqual(r_praise_2.text, confirmed_text)
        self.assertEqual(r_praise_2.data, "confirmed")

    def test_4_typed_dung_and_sai_still_work_on_confirmed_reply(self) -> None:
        """Even when buttons are hidden (data='confirmed'), last_turn_context stays set for /dung and /sai."""
        self.engine.handle("lô")
        self.engine.handle("/sai Dạ lô")

        r_conf = self.engine.handle("lô")
        self.assertEqual(r_conf.data, "confirmed")
        self.assertIsNotNone(self.engine.last_turn_context)

        r_dung = self.engine.handle("/dung")
        self.assertEqual(r_dung.text, "Cảm ơn bạn! Con đã ghi nhớ câu này.")

        r_conf_2 = self.engine.handle("lô")
        self.assertEqual(r_conf_2.data, "confirmed")
        r_sai = self.engine.handle("/sai Lô kiểu khác")
        self.assertEqual(r_sai.text, "Đã sửa! Con sẽ không nói câu kia nữa.")
        self.assertEqual(self.engine.handle("lô").text, "Lô kiểu khác")

    def test_5_pet_body_window_hides_dung_sai_keeps_xem_du_and_other_kinds(self) -> None:
        """PetBodyWindow hides 'Đúng/Sai rồi' on confirmed pairs while keeping 'Xem đủ' and other kinds."""
        self.engine.handle("lô")
        self.engine.handle("/sai Dạ lô")
        long_reply = "Dạ đây là câu trả lời rất dài đã được xác nhận đúng rồi ạ. " * 6
        self.engine.handle("câu dài")
        self.engine.handle(f"/sai {long_reply}")

        win = PetBodyWindow(self.engine, is_real_db=False, config_path=Path(self.tmpdir.name) / "cfg.json")
        try:
            # 1) Confirmed short 'lô' -> 0 buttons, normal TTL (not 30s)
            r_conf = self.engine.handle("lô")
            win._show_bubble(r_conf.text, r_conf.kind, r_conf.data)
            win.root.update()
            self.assertEqual(win.bubble_actions.winfo_children(), [])
            self.assertFalse(win._bubble_has_actions)
            self.assertLess(win._bubble_ctrl.hold_ms, cfg.BUBBLE_ACTION_HOLD_MS)

            # 2) Unconfirmed 'lo' -> shows ['Đúng', 'Sai rồi']
            r_no_acc = self.engine.handle("lo")
            win._show_bubble(r_no_acc.text, r_no_acc.kind, r_no_acc.data)
            win.root.update()
            self.assertEqual([w.cget("text") for w in win.bubble_actions.winfo_children()], ["Đúng", "Sai rồi"])
            self.assertTrue(win._bubble_has_actions)

            # 3) Confirmed truncated long reply -> NO 'Đúng/Sai rồi', DOES keep 'Xem đủ'
            r_long = self.engine.handle("câu dài")
            self.assertEqual(r_long.data, "confirmed")
            win._show_bubble(r_long.text, r_long.kind, r_long.data)
            win.root.update()
            self.assertEqual([w.cget("text") for w in win.bubble_actions.winfo_children()], ["Xem đủ"])

            # 4) Other context action kinds stay unchanged
            for kind, data, expected in (
                ("chat_unknown", None, ["Dạy con"]),
                ("ask_word", "mèo", ["Dạy nghĩa", "Là lời khen", "Là lời chửi"]),
                ("rule_reaction", None, ["Giữ luật", "Chiều"]),
            ):
                win._show_bubble("Mẫu thử", kind, data)
                win.root.update()
                self.assertEqual([w.cget("text") for w in win.bubble_actions.winfo_children()], expected, kind)
        finally:
            win.close()

    def test_6_chat_window_hides_dung_sai_on_confirmed(self) -> None:
        """ChatWindow hides 'Đúng/Sai rồi' when reply.data == 'confirmed' and shows them otherwise."""
        cw = ChatWindow(self.engine)
        try:
            cw._show_context_actions(Reply("Dạ lô", kind="chat_reply", data="confirmed"))
            self.assertEqual(cw.context_frame.winfo_children(), [])

            cw._show_context_actions(Reply("Dạ lô", kind="chat_reply", data=None))
            self.assertEqual([w.cget("text") for w in cw.context_frame.winfo_children()], ["Đúng", "Sai rồi"])
        finally:
            cw.root.destroy()


if __name__ == "__main__":
    unittest.main()
