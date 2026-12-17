"""Unit tests for Slice 3a (rules and will on CLI) of my_pet."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import rules, will
from storage import db, queries


class _FakeClock:
    """Deterministic monotonic clock for testing command TTL."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSlice3a(unittest.TestCase):
    """Tests for Slice 3a rules, will, vital impacts, migration 004, and CLI engine."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3a.db"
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

    def _keep_times(self, situation: str, command: str, count: int) -> None:
        self.engine.handle(f"/tinhhuong {situation}")
        for _ in range(count):
            self.engine.handle(f"/bao {command}")
            self.engine.handle("/giu")

    def _break_times(self, situation: str, command: str, count: int) -> None:
        self.engine.handle(f"/tinhhuong {situation}")
        for _ in range(count):
            self.engine.handle(f"/bao {command}")
            self.engine.handle("/chieu")

    def test_a_new_rule_returns_ask_why(self) -> None:
        """6a: A newly taught rule with kept+broken=0 triggers ask_why and mentions reason C."""
        self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm")
        self.engine.handle("/tinhhuong tối muộn")
        reply = self.engine.handle("/bao chơi game")

        rule = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertIsNotNone(rule)
        self.assertEqual(will.decide_action(rule), "ask_why")
        self.assertIn("mai đi làm", reply.text)

    def test_b_keep_5_times_returns_refuse(self) -> None:
        """6b: Medium rule kept 5 times reaches strength >= 0.6 and decides refuse."""
        self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm [vừa]")
        self._keep_times("tối muộn", "chơi game", 5)

        rule = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertIsNotNone(rule)
        self.assertEqual(rule["times_kept"], 5)
        self.assertAlmostEqual(will.compute_strength(rule), 0.95, places=4)
        self.assertEqual(will.decide_action(rule), "refuse")

        self.engine.handle("/bao chơi game")
        self.assertEqual(self.engine.last_command_context[3], "refuse")

    def test_c_keep_5_then_break_1_2_3_4_strength_and_decisions(self) -> None:
        """6c: Keep 5 then break 1..4 yields strengths ~0.75, 0.50, 0.22, 0.00 -> refuse, negotiate, negotiate, obey."""
        self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm")
        self._keep_times("tối muộn", "chơi game", 5)

        expected = [
            (0.75, "refuse"),
            (0.50, "negotiate"),
            (0.22, "negotiate"),
            (0.00, "obey"),
        ]
        for exp_strength, exp_action in expected:
            self._break_times("tối muộn", "chơi game", 1)
            rule = rules.find_strongest_rule(self.conn, "tối muộn")
            self.assertAlmostEqual(will.compute_strength(rule), exp_strength, places=2)
            self.assertEqual(will.decide_action(rule), exp_action)

    def test_d_keep_3_break_2_returns_negotiate(self) -> None:
        """6d: Medium rule with 3 keeps and 2 breaks decides negotiate."""
        self.engine.handle("nếu trời mưa thì ở nhà")
        self._keep_times("trời mưa", "đi chơi", 3)
        self._break_times("trời mưa", "đi chơi", 2)

        rule = rules.find_strongest_rule(self.conn, "trời mưa")
        self.assertAlmostEqual(will.compute_strength(rule), 0.24, places=2)
        self.assertEqual(will.decide_action(rule), "negotiate")

    def test_e_breaking_one_rule_does_not_affect_another(self) -> None:
        """6e: Breaking rule 1 leaves rule 2 untouched."""
        self.engine.handle("nếu tối muộn thì đi ngủ")
        self.engine.handle("nếu đói thì ăn cơm")
        self._keep_times("tối muộn", "chơi game", 2)
        self._keep_times("đói", "nhịn ăn", 2)

        rule2_before = dict(rules.find_strongest_rule(self.conn, "đói"))
        self._break_times("tối muộn", "chơi game", 2)
        rule2_after = dict(rules.find_strongest_rule(self.conn, "đói"))

        self.assertEqual(rule2_before["times_kept"], rule2_after["times_kept"])
        self.assertEqual(
            rule2_before["times_broken_by_user"],
            rule2_after["times_broken_by_user"],
        )
        self.assertEqual(rule2_before["break_streak"], rule2_after["break_streak"])
        self.assertEqual(rule2_before["internalized"], rule2_after["internalized"])

    def test_f_three_consecutive_keeps_reduce_break_streak_by_one(self) -> None:
        """6f: Only 3 consecutive keeps reduce break_streak by 1 (and reset keep_run)."""
        self.engine.handle("nếu tối muộn thì đi ngủ")
        self._break_times("tối muộn", "chơi game", 2)
        rule = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(rule["break_streak"], 2)
        self.assertEqual(rule["keep_run"], 0)

        self._keep_times("tối muộn", "chơi game", 1)
        rule = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(rule["break_streak"], 2)
        self.assertEqual(rule["keep_run"], 1)

        self._keep_times("tối muộn", "chơi game", 1)
        rule = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(rule["break_streak"], 2)
        self.assertEqual(rule["keep_run"], 2)

        self._keep_times("tối muộn", "chơi game", 1)
        rule = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(rule["break_streak"], 1)
        self.assertEqual(rule["keep_run"], 0)

    def test_g_persistence_across_reconnect(self) -> None:
        """6g: Closing and reopening DB preserves learned_rules stats and vital_state."""
        self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm [nặng]")
        self._keep_times("tối muộn", "chơi game", 3)
        self._break_times("tối muộn", "chơi game", 1)

        self.conn.close()
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir)

        rule = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertIsNotNone(rule)
        self.assertEqual(rule["times_kept"], 3)
        self.assertEqual(rule["times_broken_by_user"], 1)
        self.assertEqual(rule["break_streak"], 1)
        self.assertEqual(rule["severity"], 1.5)
        self.assertAlmostEqual(rule["internalized"], 0.575, places=4)

    def test_h_light_and_heavy_severity_produce_different_penalties(self) -> None:
        """6h: [nhẹ] (0.5) and [nặng] (1.5) apply different penalties on break."""
        self.engine.handle("nếu tối thì nghỉ [nhẹ]")
        self.engine.handle("nếu khuya thì tắt đèn [nặng]")

        self._keep_times("tối", "thức", 4)
        self._keep_times("khuya", "bật đèn", 4)

        light_before = rules.find_strongest_rule(self.conn, "tối")["internalized"]
        heavy_before = rules.find_strongest_rule(self.conn, "khuya")["internalized"]
        self.assertAlmostEqual(light_before, heavy_before, places=4)

        self._break_times("tối", "thức", 1)
        self._break_times("khuya", "bật đèn", 1)

        light_after = rules.find_strongest_rule(self.conn, "tối")["internalized"]
        heavy_after = rules.find_strongest_rule(self.conn, "khuya")["internalized"]

        light_drop = light_before - light_after
        heavy_drop = heavy_before - heavy_after
        self.assertAlmostEqual(light_drop, 0.025, places=4)
        self.assertAlmostEqual(heavy_drop, 0.075, places=4)
        self.assertGreater(heavy_drop, light_drop)

    def test_migration_004_backup_unique_and_reteach_preserves_counters(self) -> None:
        """Verify v3->v4 backup, UNIQUE(if_key, then_key), and re-teaching preserves counters."""
        v3_path = self.tmp_path / "old_v3.db"
        v3_backup = self.tmp_path / "v3_backups"
        v3_conn = db.connect(v3_path)
        try:
            v3_conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
            for name in ("002_phrase_unique.sql", "003_phrase_rejected.sql"):
                v3_conn.executescript((db.MIGRATIONS_DIR / name).read_text(encoding="utf-8"))
            self.assertEqual(db.get_schema_version(v3_conn), 3)

            new_ver = db.init_schema(v3_conn, backup_dir=v3_backup)
            self.assertEqual(new_ver, db.get_latest_schema_version())
            self.assertEqual(len(list(v3_backup.glob("old_v3.db.bak-v3-*"))), 1)
        finally:
            v3_conn.close()

        # Re-teach existing rule updates reason and severity without resetting counters
        self.engine.handle("nếu tối muộn thì đi ngủ vì lý do cũ [nhẹ]")
        self._keep_times("tối muộn", "chơi game", 2)
        self.engine.handle("nếu tối muộn thì đi ngủ vì lý do mới [nặng]")

        rule = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(rule["times_kept"], 2)
        self.assertEqual(rule["because_text"], "lý do mới")
        self.assertEqual(rule["severity"], 1.5)
        self.assertAlmostEqual(rule["internalized"], 0.50, places=4)

        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.conn.execute(
                    "INSERT INTO learned_rules (if_text, then_text, if_key, then_key) VALUES (?, ?, ?, ?)",
                    ("x", "y", "toi muon", "di ngu"),
                )

    def test_command_matching_ttl_single_use_and_luat(self) -> None:
        """Verify matching /bao B obeys immediately, single-use & 60s TTL, and /luat output."""
        self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm [vừa]")
        self.engine.handle("/tinhhuong tối muộn")

        # Command matches rule's B -> obey without setting last_command_context
        obey_reply = self.engine.handle("/bao đi ngủ")
        self.assertIn("đi ngủ", obey_reply.text)
        self.assertIsNone(self.engine.last_command_context)

        # Single-use /giu
        self.engine.handle("/bao chơi game")
        self.engine.handle("/giu")
        second_giu = self.engine.handle("/giu")
        self.assertIn("Không có lệnh", second_giu.text)

        # 60s TTL expiry
        self.engine.handle("/bao chơi game")
        self.clock.advance(61.0)
        expired = self.engine.handle("/chieu")
        self.assertIn("Không có lệnh", expired.text)

        # /luat output includes rule details
        luat_reply = self.engine.handle("/luat")
        self.assertIn("tối muộn", luat_reply.text)
        self.assertIn("đi ngủ", luat_reply.text)
        self.assertIn("giữ=1", luat_reply.text)

    def test_vital_state_logs_and_updated_sai_reply(self) -> None:
        """Verify /chieu updates vital_state (whole accented words), logs, and /sai reply text."""
        self.engine.handle("nếu tối muộn thì đi ngủ [vừa]")
        self.engine.handle("nếu đói bụng thì ăn cơm [vừa]")
        self.engine.handle("nếu học bài thì xếp ngũ sắc [vừa]")

        vital_0 = queries.get_vital_state(self.conn)
        self._break_times("tối muộn", "chơi game", 1)
        vital_1 = queries.get_vital_state(self.conn)
        self.assertAlmostEqual(vital_1["irritation"], vital_0["irritation"] + 0.05, places=4)
        self.assertAlmostEqual(vital_1["energy"], vital_0["energy"] - 0.05, places=4)
        self.assertAlmostEqual(vital_1["hunger"], vital_0["hunger"], places=4)

        self._break_times("đói bụng", "nhịn", 1)
        vital_2 = queries.get_vital_state(self.conn)
        self.assertAlmostEqual(vital_2["hunger"], vital_1["hunger"] + 0.05, places=4)

        # "ngũ" must NOT trigger "ngủ" energy drain
        self._break_times("học bài", "nghỉ", 1)
        vital_3 = queries.get_vital_state(self.conn)
        self.assertAlmostEqual(vital_3["energy"], vital_2["energy"], places=4)

        act_cnt = self.conn.execute("SELECT COUNT(*) FROM activity_log").fetchone()[0]
        out_cnt = self.conn.execute("SELECT COUNT(*) FROM outcome_log").fetchone()[0]
        self.assertEqual(act_cnt, 3)
        self.assertEqual(out_cnt, 3)

        # Updated /sai reply text
        self.engine.handle("xin chào")
        sai_after_unknown = self.engine.handle("/sai mình đói rồi")
        self.assertEqual(sai_after_unknown.text, "Dạ, con nhớ rồi.")
        self.engine.handle("xin chào")
        sai_after_known = self.engine.handle("/sai mình no rồi")
        self.assertEqual(sai_after_known.text, "Đã sửa! Con sẽ không nói câu kia nữa.")


if __name__ == "__main__":
    unittest.main()
