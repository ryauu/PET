"""Unit and UI tests for Slice 4e.1.3: function words, emotion priority, /sai redirect, teach label."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.engine import Engine
from mind import emotion, vitality
from storage import db, queries
from ui.chat_window import ChatWindow
from ui.pet_body import PetBodyWindow


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


class TestSlice4e13(unittest.TestCase):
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

    def _set_study_energy(self, level: float, tired: int) -> None:
        queries.update_study_energy(self.conn, level=level, tired=tired, updated_ts=self.wall.now)

    def test_1_may_bi_ngu_insult_and_neutral_never_asks_bi(self) -> None:
        """'mày bị ngu' reacts emotionally when 'ngu' is negative, and never asks 'Bị là gì ạ?' even if neutral."""
        # Case A: neutral 'ngu' (valence = 0.0)
        self.engine.handle("ngu là không thông minh")
        r_neutral = self.engine.handle("mày bị ngu")
        self.assertNotEqual(r_neutral.kind, "ask_word")
        self.assertNotEqual(r_neutral.data, "bị")

        # Case B: negative 'ngu' (valence = -1.0)
        self.engine.handle("ngu là xúc phạm")
        r_insult = self.engine.handle("mày bị ngu")
        self.assertEqual(r_insult.kind, "chat_reply")
        self.assertGreater(self.engine.get_stress(), 0.0)
        self.assertNotEqual(r_insult.data, "bị")

    def test_2_do_ngu_keeps_3b2_rule_and_does_not_ask_do(self) -> None:
        """'do ngu' keeps accentless neutral rule (3b.2/3b.2.3) and never asks 'Do là gì ạ?'; 'đồ ngu' hurts."""
        self.engine.handle("ngu là xúc phạm")
        r_accentless = self.engine.handle("do ngu")
        self.assertEqual(self.engine.get_stress(), 0.0)
        self.assertNotEqual(r_accentless.kind, "ask_word")
        self.assertNotEqual(r_accentless.data, "do")

        r_accented = self.engine.handle("đồ ngu")
        self.assertEqual(r_accented.kind, "chat_reply")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_3_con_bi_om_and_cai_ban_skip_function_words_and_keep_accents(self) -> None:
        """Function words are skipped accent-sensitively: 'con bị ốm' -> 'ốm', 'cái bàn' -> 'bàn'."""
        r_om = self.engine.handle("con bị ốm")
        self.assertEqual(r_om.kind, "ask_word")
        self.assertEqual(r_om.data, "ốm")
        self.assertEqual(r_om.text, "Ốm là gì ạ?")

        r_ban = self.engine.handle("cái bàn")
        self.assertEqual(r_ban.kind, "ask_word")
        self.assertEqual(r_ban.data, "bàn")
        self.assertEqual(r_ban.text, "Bàn là gì ạ?")

        # Accent-preserving checks: 'bi', 'bí' != 'bị'; 'cải' != 'cái'
        self.engine.handle("chơi là hoạt động")
        self.engine.handle("ăn là hoạt động")
        self.engine.handle("rau là thực vật")

        r_bi = self.engine.handle("con chơi bi")
        self.assertEqual(r_bi.kind, "ask_word")
        self.assertEqual(r_bi.data, "bi")

        r_bi2 = self.engine.handle("con ăn bí")
        self.assertEqual(r_bi2.kind, "ask_word")
        self.assertEqual(r_bi2.data, "bí")

        r_cai = self.engine.handle("rau cải")
        self.assertEqual(r_cai.kind, "ask_word")
        self.assertEqual(r_cai.data, "cải")

    def test_4_praise_and_ambiguous_praise_never_ask_unknown_word(self) -> None:
        """Clear praise and ambiguous praise prioritize emotional handling over ask_word."""
        self.engine.handle("/khen giỏi")
        r_clear = self.engine.handle("con giỏi quá xịn")
        self.assertNotEqual(r_clear.kind, "ask_word")

        r_ambig = self.engine.handle("con giỏi ghê xịn")
        self.assertNotEqual(r_ambig.kind, "ask_word")
        self.assertEqual(self.engine.asked_words, {})

    def test_5_sai_redirects_praise_insult_to_teach_meaning_not_reply_link(self) -> None:
        """/sai with praise/insult teaching pattern writes concepts.valence, NOT reply_links; other A là B stays reply."""
        # 1) Insult via 'A là xúc phạm' inside /sai
        self.engine.handle("ngu")
        r_ins = self.engine.handle("/sai ngu là xúc phạm")
        self.assertIn("dạy nghĩa", r_ins.text)
        self.assertIn("xúc phạm", r_ins.text)
        self.assertIn("không lưu thành câu trả lời", r_ins.text)
        c_ngu = queries.get_concept_by_norm_key(self.conn, "ngu")
        self.assertIsNotNone(c_ngu)
        self.assertAlmostEqual(float(c_ngu["valence"]), vitality.VALENCE_NEGATIVE, places=4)
        self.assertIsNone(queries.get_reply_link_score(self.conn, "ngu", "ngu là xúc phạm", input_norm="ngu"))

        # 2) Praise via 'A là lời khen' inside /sai
        self.engine.handle("giỏi")
        r_pos = self.engine.handle("/sai giỏi là lời khen")
        self.assertIn("dạy nghĩa", r_pos.text)
        self.assertIn("lời khen", r_pos.text)
        self.assertIn("không lưu thành câu trả lời", r_pos.text)
        c_gioi = queries.get_concept_by_norm_key(self.conn, "giỏi")
        self.assertIsNotNone(c_gioi)
        self.assertAlmostEqual(float(c_gioi["valence"]), vitality.VALENCE_POSITIVE, places=4)
        self.assertIsNone(queries.get_reply_link_score(self.conn, "gioi", "giỏi là lời khen", input_norm="giỏi"))

        # 3) /chui and /khen inside /sai
        self.engine.handle("đần")
        self.engine.handle("/sai /chui đần")
        self.assertAlmostEqual(
            float(queries.get_concept_by_norm_key(self.conn, "đần")["valence"]),
            vitality.VALENCE_NEGATIVE,
            places=4,
        )
        self.engine.handle("xịn")
        self.engine.handle("/sai /khen xịn")
        self.assertAlmostEqual(
            float(queries.get_concept_by_norm_key(self.conn, "xịn")["valence"]),
            vitality.VALENCE_POSITIVE,
            places=4,
        )

        # 4) Non-praise/insult 'A là B' stays a normal reply link
        self.engine.handle("chào con")
        r_reply = self.engine.handle("/sai tên con là Pebble")
        self.assertEqual(r_reply.text, "Dạ, con nhớ rồi.")
        self.assertEqual(
            queries.get_reply_link_score(self.conn, "chao con", "tên con là Pebble", input_norm="chào con"),
            1,
        )
        self.assertIsNone(queries.get_concept_by_norm_key(self.conn, "tên con"))

    def test_6_sai_redirect_when_tired_refuses_and_does_not_save_reply_link(self) -> None:
        """When tired, praise/insult inside /sai refuses like main chat and never writes reply_links."""
        # Case A: from 'Dạy con' (spoken_text is None)
        self.engine.handle("ngu")
        self._set_study_energy(10.0, tired=1)
        r_tired_1 = self.engine.handle("/sai ngu là xúc phạm")
        self.assertEqual(r_tired_1.text, vitality.TIRED_REPLY_TEXT)
        self.assertIsNone(queries.get_concept_by_norm_key(self.conn, "ngu"))
        self.assertIsNone(queries.get_reply_link_score(self.conn, "ngu", "ngu là xúc phạm", input_norm="ngu"))

        # Case B: from 'Sai rồi' (spoken_text != None)
        self._set_study_energy(80.0, tired=0)
        self.engine.handle("alo")
        self.engine.handle("/sai dạ alo")
        self.engine.handle("alo")
        self._set_study_energy(10.0, tired=1)
        r_tired_2 = self.engine.handle("/sai ngu là xúc phạm")
        self.assertEqual(r_tired_2.text, vitality.TIRED_REPLY_TEXT)
        self.assertIsNone(queries.get_concept_by_norm_key(self.conn, "ngu"))
        self.assertIsNone(queries.get_reply_link_score(self.conn, "alo", "ngu là xúc phạm", input_norm="alo"))

    def test_7_teach_meaning_label_and_fit_all_5_dpis(self) -> None:
        """'Dạy nghĩa' shows '“<từ>” nghĩa là gì:' and fits cleanly across all 5 DPIs in teach & history_teach."""
        for scale in (1.0, 1.25, 1.5, 1.75, 2.0):
            with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=scale):
                win = PetBodyWindow(self.engine, is_real_db=False, config_path=Path(self.tmpdir.name) / "cfg.json")
                try:
                    for word in ("ốm", "bàn", "dễ thương", "thông minh"):
                        win._show_bubble(f"{word.capitalize()} là gì ạ?", "ask_word", word)
                        win.root.update()
                        btn = [w for w in win.bubble_actions.winfo_children() if w.cget("text") == "Dạy nghĩa"][0]
                        btn.invoke()
                        win.root.update()
                        self.assertEqual(win._teach_label_text, f"“{word}” nghĩa là gì:")
                        fit_teach = win.measure_input_content_fit()
                        self.assertTrue(fit_teach["fits"], f"teach {word} @ {scale}: {fit_teach}")
                        win._open_history_view()
                        win.root.update()
                        fit_ht = win.measure_input_content_fit()
                        self.assertTrue(fit_ht["fits"], f"history_teach {word} @ {scale}: {fit_ht}")
                        win._history_expanded = False
                        win._hide_teach_box()
                finally:
                    win.close()

        cw = ChatWindow(self.engine)
        try:
            from core.engine import Reply
            cw._show_context_actions(Reply("Mèo là gì ạ?", kind="ask_word", data="mèo"))
            btn = [w for w in cw.context_frame.winfo_children() if w.cget("text") == "Dạy nghĩa"][0]
            btn.invoke()
            self.assertEqual(cw.teach_label.cget("text"), "“mèo” nghĩa là gì:")
        finally:
            cw.root.destroy()


if __name__ == "__main__":
    unittest.main()
