"""Unit tests for Slice 4a.3: safer valence keys, /chui & /khen commands, and ask_word buttons."""

from __future__ import annotations

import datetime
import tempfile
import unittest
from pathlib import Path

from core import clock as clock_mod
from core import router
from core.engine import Engine
from mind import concepts, vitality
from storage import db, queries

_TZ_VN = datetime.timezone(datetime.timedelta(hours=7))


class TestSlice4a3(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.wall = clock_mod.AdjustableClock(
            base_clock=lambda: datetime.datetime(2026, 8, 2, 10, 0, tzinfo=_TZ_VN).timestamp(),
            allow_warp=True,
        )
        self.conn = db.connect(self.tmp_path / "test_4a3.db")
        db.init_schema(
            self.conn,
            backup_dir=self.tmp_path / "bak",
            wall_clock=self.wall,
            local_tz=_TZ_VN,
        )
        self.engine = Engine(self.conn, wall_clock=self.wall, local_tz=_TZ_VN)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_1_fresh_db_has_zero_default_seeded_valences(self) -> None:
        """Method 1: fresh DB starts with 0 default insult/praise words."""
        all_concepts = queries.get_all_concepts_for_matching(self.conn)
        valenced = [c for c in all_concepts if abs(float(c[3])) > 0.0]
        self.assertEqual(valenced, [])

    def test_2_valence_key_variants_and_mang_chui_false_positive_guard(self) -> None:
        """New safe valence keys assign -1/+1, while 'wifi là mạng' and 'khăn là chùi' stay neutral 0."""
        # False positives explicitly excluded from NEGATIVE_VALENCE_KEYS
        self.engine.handle("wifi là mạng")
        self.engine.handle("khăn là chùi")
        self.engine.handle("rớt là lỗi mạng")
        for harmless in ("wifi", "khăn", "rớt"):
            row = concepts.resolve_concept(self.conn, harmless)
            self.assertIsNotNone(row, msg=harmless)
            assert row is not None
            self.assertEqual(float(row["valence"]), 0.0, msg=f"{harmless} wrongly flagged!")

        # Check all NEGATIVE_VALENCE_KEYS and POSITIVE_VALENCE_KEYS trigger valence
        neg_labels = (
            "xúc phạm",
            "từ xúc phạm",
            "lời xúc phạm",
            "từ chửi",
            "lời chửi",
            "chửi thề",
            "nói xấu",
            "từ xấu",
            "bất lịch sự",
            "tục tĩu",
            "thiếu văn hóa",
        )
        for i, lbl in enumerate(neg_labels):
            queries.update_study_energy(self.conn, level=100.0, tired=0, updated_ts=self.wall())
            word = f"tuxau{i}"
            self.engine.handle(f"{word} là {lbl}")
            row = concepts.resolve_concept(self.conn, word)
            assert row is not None, f"Failed to teach {word} là {lbl}"
            self.assertEqual(float(row["valence"]), vitality.VALENCE_NEGATIVE, msg=lbl)

        pos_labels = (
            "khen",
            "từ khen",
            "lời khen",
            "khen ngợi",
            "từ khen ngợi",
            "khen thưởng",
            "từ tốt",
            "lời tốt",
            "yêu thương",
            "tích cực",
        )
        for i, lbl in enumerate(pos_labels):
            queries.update_study_energy(self.conn, level=100.0, tired=0, updated_ts=self.wall())
            word = f"tutot{i}"
            self.engine.handle(f"{word} là {lbl}")
            row = concepts.resolve_concept(self.conn, word)
            assert row is not None, f"Failed to teach {word} là {lbl}"
            self.assertEqual(float(row["valence"]), vitality.VALENCE_POSITIVE, msg=lbl)

    def test_3_slash_chui_and_khen_multi_syllable_stress_energy_and_quen(self) -> None:
        """/chui and /khen support multi-syllable phrases, spend energy, block when tired, and /quen works."""
        # No collision with existing slash commands
        for cmd, expected in (
            ("/sai abc", "correct_wrong"),
            ("/dung", "correct_right"),
            ("/tinhhuong x", "set_situation"),
            ("/bao y", "command_pet"),
            ("/giu", "rule_keep"),
            ("/chieu", "rule_break"),
            ("/luat", "list_rules"),
            ("/nhatky", "diary"),
            ("/tinhcach", "personality_show"),
            ("/quen x", "forget_concept"),
            ("/chui khốn nạn", "teach_insult"),
            ("/khen rất ngoan", "teach_praise"),
        ):
            self.assertEqual(router.classify(cmd)[0], expected, msg=cmd)

        e_before = self.engine.get_study_energy()
        r_chui = self.engine.handle("/chui khốn nạn")
        self.assertIn("xúc phạm", r_chui.text)
        self.assertLess(self.engine.get_study_energy(), e_before)

        # Now "đồ khốn nạn" raises stress and damps positive emotions
        queries.update_positive_emotions(
            self.conn,
            vui=80.0,
            to_mo=80.0,
            hanh_dien=80.0,
            phan_khich=80.0,
            updated_ts=self.wall(),
            last_ask_word_ts=None,
        )
        self.engine.handle("đồ khốn nạn")
        self.assertGreater(self.engine.get_stress(), 0.0)
        emo = self.engine.get_emotion_state()
        self.assertLess(float(emo["phan_khich"]), 40.0)

        # /quen removes the insult valence
        self.engine.handle("/quen khốn nạn")
        row = concepts.resolve_concept(self.conn, "khốn nạn")
        assert row is not None
        self.assertEqual(float(row["valence"]), 0.0)

        # /khen multi-syllable reduces stress on clear praise
        r_khen = self.engine.handle("/khen rất ngoan")
        self.assertIn("lời khen", r_khen.text)
        stress_before = self.engine.get_stress()
        self.engine.handle("con rất ngoan")
        self.assertLess(self.engine.get_stress(), stress_before)

        # Blocked when tired
        queries.update_study_energy(self.conn, level=10.0, tired=1, updated_ts=self.wall())
        self.assertEqual(self.engine.handle("/chui abc").text, vitality.TIRED_REPLY_TEXT)
        self.assertEqual(self.engine.handle("/khen xyz").text, vitality.TIRED_REPLY_TEXT)

    def test_4_ask_word_then_teach_praise_or_insult_uses_asked_word_and_clears_cooldown(self) -> None:
        """ask_word sets Reply.data; /chui <word> or /khen <word> binds that word and clears cooldown."""
        r = self.engine.handle("xàm")
        self.assertEqual(r.kind, "ask_word")
        self.assertEqual(r.data, "xàm")
        self.assertIn("xàm", self.engine.asked_words)

        self.engine.handle(f"/chui {r.data}")
        self.assertNotIn("xàm", self.engine.asked_words)
        row = concepts.resolve_concept(self.conn, "xàm")
        assert row is not None
        self.assertEqual(float(row["valence"]), vitality.VALENCE_NEGATIVE)
        self.engine.handle("đồ xàm")
        self.assertGreater(self.engine.get_stress(), 0.0)


if __name__ == "__main__":
    unittest.main()
