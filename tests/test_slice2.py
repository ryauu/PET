"""Unit tests for Slice 2 (language and error correction) of my_pet."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from core import router
from core.engine import Engine
from mind import concepts, language, vitality
from storage import db, queries


class _FakeClock:
    """Deterministic monotonic clock for testing TTL expiration."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSlice2(unittest.TestCase):
    """Tests M1-M2, R1, L1-L4, S1-S5, E1, C1 using temporary DB files."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice2.db"
        self.backup_dir = self.tmp_path / "backups"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir)
        self.clock = _FakeClock()
        self.engine = Engine(self.conn, clock=self.clock, backup_dir=self.backup_dir)

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def test_m1_fresh_db_migrates_to_v2_and_enforces_unique(self) -> None:
        """M1: Fresh DB migrates to latest schema version and enforces phrase_memory uniqueness."""
        self.assertEqual(db.get_schema_version(self.conn), db.get_latest_schema_version())
        self.assertFalse(self.backup_dir.exists())

        with self.conn:
            self.conn.execute(
                "INSERT INTO phrase_memory (context_key, next_token) VALUES (?, ?)",
                ("<s>", "mình"),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.conn.execute(
                    "INSERT INTO phrase_memory (context_key, next_token) VALUES (?, ?)",
                    ("<s>", "mình"),
                )

    def test_m2_v1_db_migrates_to_v2_with_backup_and_intact_data(self) -> None:
        """M2: Existing v1 DB backs up at v1, preserves data, and migrates to v2."""
        v1_path = self.tmp_path / "old_v1.db"
        v1_backup_dir = self.tmp_path / "v1_backups"
        v1_conn = db.connect(v1_path)
        try:
            v1_conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
            self.assertEqual(db.get_schema_version(v1_conn), 1)
            concepts.teach(v1_conn, "mèo", "động vật")
            concepts.teach(v1_conn, "động vật", "sinh vật")

            new_ver = db.init_schema(v1_conn, backup_dir=v1_backup_dir)
            latest = db.get_latest_schema_version()
            self.assertEqual(new_ver, latest)
            self.assertEqual(db.get_schema_version(v1_conn), latest)
            self.assertEqual(
                concepts.ask_what_is(v1_conn, "mèo"),
                [("động vật", 1), ("sinh vật", 2)],
            )

            backups = list(v1_backup_dir.glob("old_v1.db.bak-v1-*"))
            self.assertEqual(len(backups), 1)

            bak_conn = sqlite3.connect(str(backups[0]))
            try:
                bak_conn.row_factory = sqlite3.Row
                self.assertEqual(db.get_schema_version(bak_conn), 1)
                self.assertEqual(
                    concepts.ask_what_is(bak_conn, "mèo"),
                    [("động vật", 1), ("sinh vật", 2)],
                )
            finally:
                bak_conn.close()
        finally:
            v1_conn.close()

    def test_m3_v2_db_migrates_to_v3_with_backup(self) -> None:
        """M3: Existing v2 DB backs up at v2 before applying 003_phrase_rejected.sql."""
        v2_path = self.tmp_path / "old_v2.db"
        v2_backup_dir = self.tmp_path / "v2_backups"
        v2_conn = db.connect(v2_path)
        try:
            v2_conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
            mig2 = db.MIGRATIONS_DIR / "002_phrase_unique.sql"
            v2_conn.executescript(mig2.read_text(encoding="utf-8"))
            self.assertEqual(db.get_schema_version(v2_conn), 2)

            queries.bump_phrase(v2_conn, "<s>", "mình", delta=1)
            new_ver = db.init_schema(v2_conn, backup_dir=v2_backup_dir)
            latest = db.get_latest_schema_version()
            self.assertEqual(new_ver, latest)
            self.assertEqual(db.get_schema_version(v2_conn), latest)
            self.assertFalse(queries.is_phrase_rejected(v2_conn, "mình đói rồi"))

            backups = list(v2_backup_dir.glob("old_v2.db.bak-v2-*"))
            self.assertEqual(len(backups), 1)

            bak_conn = sqlite3.connect(str(backups[0]))
            try:
                bak_conn.row_factory = sqlite3.Row
                self.assertEqual(db.get_schema_version(bak_conn), 2)
                self.assertGreater(queries.count_phrases(bak_conn), 0)
            finally:
                bak_conn.close()
        finally:
            v2_conn.close()

    def test_r1_router_classifies_all_9_kinds(self) -> None:
        """R1: Router classifies >=15 samples accurately across all 9 categories."""
        cases = [
            ("thoát", "system"),
            ("Thoát!", "system"),
            ("sao lưu", "system"),
            ("/sai mình no rồi", "correct_wrong"),
            ("/SAI bạn khỏe không", "correct_wrong"),
            ("/dung", "correct_right"),
            ("dạy nói: mình đói rồi", "teach_phrase"),
            ("Dạy nói: trời hôm nay đẹp", "teach_phrase"),
            ("nếu đói thì xin ăn", "teach_rule"),
            ("Nếu trời mưa thì ở nhà.", "teach_rule"),
            ("mèo là gì?", "ask_meaning"),
            ("mèo là gì", "ask_meaning"),
            ("có gì là sinh vật?", "ask_instances"),
            ("mèo là động vật", "teach_meaning"),
            ("/sai", "chat"),
            ("/sai   ", "chat"),
            ("dạy nói:", "chat"),
            ("xin chào", "chat"),
            ("hôm nay mệt là vì deadline", "chat"),
            ("nghỉ học là do mưa", "chat"),
            ("chậm tiến độ là tại lỗi mạng", "chat"),
        ]
        self.assertGreaterEqual(len(cases), 15)
        seen_kinds = set()
        for text, expected_kind in cases:
            kind, _ = router.classify(text)
            seen_kinds.add(kind)
            self.assertEqual(kind, expected_kind, f"Failed for input: {text!r}")

        self.assertEqual(
            seen_kinds,
            {
                "system",
                "correct_wrong",
                "correct_right",
                "teach_phrase",
                "teach_rule",
                "ask_meaning",
                "ask_instances",
                "teach_meaning",
                "chat",
            },
        )

    def test_l1_empty_db_chat_fallback(self) -> None:
        """L1: Empty DB chat returns unknown-input prompt and keeps phrase_memory at 0 rows."""
        reply = self.engine.handle("xin chào")
        self.assertEqual(reply.text, "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>")
        self.assertEqual(queries.count_phrases(self.conn), 0)
        self.assertIsNotNone(self.engine.last_turn_context)
        self.assertIsNone(self.engine.last_turn_context[2])

    def test_l2_teach_phrase_then_chat(self) -> None:
        """L2: Teaching 'mình đói rồi' allows language.generate() to produce 'mình đói rồi'."""
        teach_reply = self.engine.handle("dạy nói: mình đói rồi")
        self.assertIn("Đã học câu", teach_reply.text)

        generated, _ = language.generate(self.conn)
        self.assertEqual(generated, "mình đói rồi")

    def test_l3_long_context_wins(self) -> None:
        """L3: Longer matching context wins over shorter alternatives."""
        self.engine.handle("dạy nói: mình thích cá")
        self.engine.handle("dạy nói: bạn thích mèo")
        self.engine.handle("dạy nói: mình thích cá")

        generated, _ = language.generate(self.conn)
        self.assertEqual(generated, "mình thích cá")

    def test_l4_accent_insensitive_context_preserves_accents_in_output(self) -> None:
        """L4: Context keys strip accents ('meo') while generated tokens keep Vietnamese accents."""
        self.engine.handle("dạy nói: Mèo ngủ")

        row = queries.get_phrase(self.conn, "meo", "ngủ")
        self.assertIsNotNone(row)
        row_2 = queries.get_phrase(self.conn, "<s> meo", "ngủ")
        self.assertIsNotNone(row_2)

        generated, _ = language.generate(self.conn)
        self.assertEqual(generated, "mèo ngủ")

    def test_s1_correct_wrong_switches_generated_sentence(self) -> None:
        """S1: Linking 'xin chào' -> 'mình đói rồi', then '/sai mình no rồi' switches reply."""
        self.engine.handle("xin chào")
        self.engine.handle("/sai mình đói rồi")
        first = self.engine.handle("xin chào")
        self.assertEqual(first.text, "mình đói rồi")

        self.engine.handle("/sai mình no rồi")
        second = self.engine.handle("xin chào")
        self.assertEqual(second.text, "mình no rồi")

    def test_s2_wrong_sentence_is_rejected_without_inhibiting_pairs(self) -> None:
        """S2: /sai adds the wrong sentence to reply_rejected for that input without incrementing inhibited."""
        self.engine.handle("dạy nói: mình đói rồi")
        self.engine.handle("xin chào")
        self.engine.handle("/sai mình đói rồi")
        first = self.engine.handle("xin chào")
        self.assertEqual(first.text, "mình đói rồi")

        self.engine.handle("/sai mình no rồi")
        self.assertTrue(queries.is_reply_rejected(self.conn, "xin chao", "mình đói rồi"))
        self.assertEqual(
            queries.get_reply_link_score(self.conn, "xin chao", "mình no rồi"),
            1,
        )

        for ctx_key, next_tok in [
            ("<s>", "mình"),
            ("<s> minh", "đói"),
            ("<s> minh doi", "rồi"),
            ("minh doi roi", language.EOS),
        ]:
            row = queries.get_phrase(self.conn, ctx_key, next_tok)
            self.assertIsNotNone(row, f"Row ({ctx_key!r}, {next_tok!r}) was deleted!")
            self.assertEqual(row["inhibited"], 0)

    def test_s3_correct_right_reinforces_used_pairs(self) -> None:
        """S3: '/dung' increases reply_link score, and language.reinforce bumps phrase_memory pairs."""
        self.engine.handle("dạy nói: mình đói rồi")
        _, used_pairs = language.generate(self.conn)
        before_counts = {
            pair: queries.get_phrase(self.conn, pair[0], pair[1])["count"]
            for pair in used_pairs
        }
        language.reinforce(self.conn, used_pairs)
        for pair in used_pairs:
            after = queries.get_phrase(self.conn, pair[0], pair[1])["count"]
            self.assertEqual(after, before_counts[pair] + 1)

        self.engine.handle("xin chào")
        self.engine.handle("/sai mình đói rồi")
        self.assertEqual(self.engine.handle("xin chào").text, "mình đói rồi")
        self.engine.handle("/dung")
        self.assertEqual(
            queries.get_reply_link_score(self.conn, "xin chao", "mình đói rồi"),
            2,
        )

    def test_s4_correction_expires_after_60s_and_when_no_prior_turn(self) -> None:
        """S4: '/sai' expires after 60s and also refuses when no prior reply exists."""
        # No prior spoken turn
        no_turn_reply = self.engine.handle("/sai câu mới")
        self.assertEqual(no_turn_reply.text, "Con không nhớ vừa nói gì.")
        self.assertEqual(queries.count_phrases(self.conn), 0)

        # Speak a turn, then advance fake clock by 61 seconds
        self.engine.handle("dạy nói: mình đói rồi")
        self.engine.handle("xin chào")
        snapshot_before = [
            tuple(r)
            for r in self.conn.execute(
                "SELECT context_key, next_token, count, inhibited FROM phrase_memory ORDER BY id"
            ).fetchall()
        ]

        self.clock.advance(61.0)
        expired_reply = self.engine.handle("/sai mình no rồi")
        self.assertEqual(expired_reply.text, "Con không nhớ vừa nói gì.")

        snapshot_after = [
            tuple(r)
            for r in self.conn.execute(
                "SELECT context_key, next_token, count, inhibited FROM phrase_memory ORDER BY id"
            ).fetchall()
        ]
        self.assertEqual(snapshot_before, snapshot_after)

    def test_s5_teach_rule_saves_rule_and_keeps_concepts_empty(self) -> None:
        """S5: 'nếu đói thì xin ăn' saves into learned_rules without touching concepts/phrases."""
        reply = self.engine.handle("nếu đói thì xin ăn")
        self.assertIn("Đã học luật", reply.text)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM learned_rules").fetchone()[0], 1
        )
        self.assertEqual(queries.count_concepts(self.conn), 0)
        self.assertEqual(queries.count_phrases(self.conn), 0)

    def test_e1_system_exit_and_backup(self) -> None:
        """E1: 'thoát' sets exit=True and 'sao lưu' produces an openable backup DB."""
        self.engine.handle("dạy nói: chào bạn")
        bak_reply = self.engine.handle("sao lưu")
        self.assertIn("Đã sao lưu tại:", bak_reply.text)

        latest = db.get_latest_schema_version()
        backups = list(self.backup_dir.glob(f"test_slice2.db.bak-v{latest}-*"))
        self.assertEqual(len(backups), 1)

        bak_conn = sqlite3.connect(str(backups[0]))
        try:
            bak_conn.row_factory = sqlite3.Row
            self.assertEqual(db.get_schema_version(bak_conn), latest)
            self.assertGreater(queries.count_phrases(bak_conn), 0)
        finally:
            bak_conn.close()

        exit_reply = self.engine.handle("thoát")
        self.assertTrue(exit_reply.exit)

    def test_c1_concept_regression_through_engine(self) -> None:
        """C1: Slice 1 concept teaching & asking works identically through Engine.handle."""
        r1 = self.engine.handle("mèo là động vật")
        self.assertEqual(r1.text, "Đã nhớ: mèo là động vật")

        r2 = self.engine.handle("động vật là sinh vật")
        self.assertEqual(r2.text, "Đã nhớ: động vật là sinh vật")

        r3 = self.engine.handle("mèo là gì?")
        self.assertEqual(r3.text, "Mèo là động vật, mà động vật là sinh vật ạ.")

    def test_s6_correct_wrong_overrides_high_frequency_phrase(self) -> None:
        """S6: /sai overrides a reply reinforced 4 times."""
        self.engine.handle("xin chào")
        self.engine.handle("/sai mình đói rồi")
        for _ in range(3):
            self.engine.handle("xin chào")
            self.engine.handle("/dung")

        first = self.engine.handle("xin chào")
        self.assertEqual(first.text, "mình đói rồi")

        self.engine.handle("/sai mình no rồi")
        second = self.engine.handle("xin chào")
        self.assertEqual(second.text, "mình no rồi")

    def test_s7_correct_wrong_does_not_penalize_shared_prefix(self) -> None:
        """S7: /sai scopes rejection to the input, and backtracking avoids shared prefix penalty."""
        self.engine.handle("dạy nói: mình vui lắm")
        for _ in range(2):
            self.engine.handle("dạy nói: bạn ngủ đi")
        for _ in range(2):
            self.engine.handle("dạy nói: mình đói rồi")

        self.engine.handle("xin chào")
        self.engine.handle("/sai mình đói rồi")
        first = self.engine.handle("xin chào")
        self.assertEqual(first.text, "mình đói rồi")

        self.engine.handle("/sai ơ kìa")
        self.assertEqual(self.engine.handle("xin chào").text, "ơ kìa")
        alo_reply = self.engine.handle("alo")
        self.assertEqual(alo_reply.kind, "chat_unknown")
        self.assertIn(
            alo_reply.text,
            {
                "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>",
                *(msg for msgs in vitality.POSITIVE_REPLIES.values() for msg in msgs),
            },
        )

        backtracked, _ = language.generate(self.conn, extra_rejected={"mình đói rồi"})
        self.assertEqual(backtracked, "mình vui lắm")

    def test_l5_backtracks_to_shorter_context_and_respects_step_limit(self) -> None:
        """L5: generate() backtracks to shorter contexts and terminates under step limit."""
        # 'a b c' -> 'a b' has single 2-gram continuation 'c', rejected;
        # shorter context 'b' also knows 'd' (from 'x b d').
        language.learn_sentence(self.conn, "a b c", weight=2)
        language.learn_sentence(self.conn, "x b d", weight=1)
        language.reject_sentence(self.conn, "a b c")

        text, _ = language.generate(self.conn, max_tokens=10, max_steps=200)
        self.assertEqual(text, "a b d")

        # Step limit stops cleanly on cyclic phrase transitions even if everything is rejected
        queries.bump_phrase(self.conn, "a", "b", delta=5)
        queries.bump_phrase(self.conn, "b", "a", delta=5)
        queries.add_rejected_phrase(self.conn, "a b d")
        queries.add_rejected_phrase(self.conn, "x b d")
        bounded_text, bounded_pairs = language.generate(self.conn, max_tokens=6, max_steps=10)
        self.assertIsInstance(bounded_pairs, list)
        self.assertTrue(bounded_text is None or isinstance(bounded_text, str))


if __name__ == "__main__":
    unittest.main()
