"""Unit tests for Slice 3b.5 (event-driven positive emotions, schema v10)."""

from __future__ import annotations

import copy
import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import concepts, emotion, expressions, vitality
from storage import db, queries


class _FakeClock:
    def __init__(self, initial: float = 1_700_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _build_v9_db(db_path: Path) -> sqlite3.Connection:
    conn = db.connect(db_path)
    conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
    for mig_name in (
        "002_phrase_unique.sql",
        "003_phrase_rejected.sql",
        "004_rules_will.sql",
        "005_reply_links.sql",
        "006_traits_energy.sql",
        "007_stress.sql",
        "008_hurt_scar_soothe.sql",
        "009_accent_aware_keys.sql",
    ):
        db.apply_migration_sql(conn, (db.MIGRATIONS_DIR / mig_name).read_text(encoding="utf-8"))
    return conn


class TestSlice3b5(unittest.TestCase):
    """Tests for event-driven positive emotions, anti-grinding, priorities, and schema v10."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3b5.db"
        self.backup_dir = self.tmp_path / "backups"
        self.wall_clock = _FakeClock()
        self.mono_clock = _FakeClock(100.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(
            self.conn,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )
        self.engine = Engine(
            self.conn,
            clock=self.mono_clock,
            wall_clock=self.wall_clock,
            backup_dir=self.backup_dir,
            debug=True,
        )

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def _set_stress(
        self,
        *,
        level: float = 0.0,
        hurt: float = 0.0,
        scar: float = 0.0,
        scar_peak: float | None = None,
        safe_streak: int = 0,
    ) -> None:
        peak = scar if scar_peak is None else scar_peak
        queries.update_stress_state(
            self.conn,
            level=level,
            updated_ts=self.wall_clock(),
            hurt=hurt,
            scar=scar,
            scar_peak=peak,
            soothe_mult=1.0,
            soothe_until_ts=0.0,
            safe_streak=safe_streak,
            last_care_ts=0.0,
            last_scar_day="2026-12-18",
        )

    def _set_positive(
        self,
        *,
        vui: float = 0.0,
        to_mo: float = 0.0,
        hanh_dien: float = 0.0,
        phan_khich: float = 0.0,
        last_ask_word_ts: float | None = None,
    ) -> None:
        queries.update_positive_emotions(
            self.conn,
            vui=vui,
            to_mo=to_mo,
            hanh_dien=hanh_dien,
            phan_khich=phan_khich,
            updated_ts=self.wall_clock(),
            last_ask_word_ts=last_ask_word_ts,
        )

    def test_1_events_activate_vui_to_mo_hanh_dien_and_phan_khich(self) -> None:
        """Each positive emotion triggers from its expected events and names 'hanh_dien'."""
        # 1) Clear praise -> vui
        self.engine.handle("giỏi là khen")
        self._set_positive()
        self.engine.handle("con giỏi lắm")
        st = self.engine.get_emotion_state()
        self.assertGreaterEqual(float(st["vui"]), vitality.POSITIVE_ACTIVE_THRESHOLD)
        self.assertEqual(self.engine.get_emotion()[0], "vui")

        # 2) Unknown word ask_word + new concept -> to_mo
        self._set_positive()
        r_ask = self.engine.handle("con thích phở lắm")
        self.assertEqual(r_ask.kind, "ask_word")
        st_ask = self.engine.get_emotion_state()
        self.assertGreaterEqual(float(st_ask["to_mo"]), vitality.POSITIVE_ACTIVE_THRESHOLD)
        self.assertEqual(self.engine.get_emotion()[0], "to_mo")

        # 3) /giu (rule_keep) and answering knowledge -> hanh_dien
        self._set_positive()
        self.engine.handle("nếu khuya thì đi ngủ vì mai đi học")
        self.engine.handle("/tinhhuong khuya")
        self.engine.handle("/bao chơi game")
        self._set_positive()
        self.engine.handle("/giu")
        st_proud = self.engine.get_emotion_state()
        self.assertGreaterEqual(float(st_proud["hanh_dien"]), vitality.POSITIVE_ACTIVE_THRESHOLD)
        self.assertEqual(self.engine.get_emotion()[0], "hanh_dien")

        # Knowledge answer also boosts hanh_dien
        self.engine.handle("mèo là động vật")
        self._set_positive()
        self.engine.handle("mèo là gì?")
        self.assertGreaterEqual(float(self.engine.get_emotion_state()["hanh_dien"]), 20.0)

        # 4) 3 diverse positive events accumulate phan_khich >= 45
        self._set_positive()
        self.engine.handle("con giỏi lắm")       # +22 phan_khich
        self.engine.handle("chó là bạn")          # +18 phan_khich (40 < 45)
        self.assertNotEqual(self.engine.get_emotion()[0], "phan_khich")
        self.engine.handle("/bao ăn kẹo")
        self.engine.handle("/giu")                # +18 phan_khich -> >= 45
        self.assertEqual(self.engine.get_emotion()[0], "phan_khich")

    def test_2_anti_grinding_praise_decay_duplicate_teach_insult_and_ask_gap_with_zero_clock(self) -> None:
        """Spam praise, duplicate teaches/rules, negative concepts, /sai edits, and ask_word gap<120s cannot grind."""
        # Start wall_clock at 0.0 to verify NULL last_ask_word_ts works at epoch 0.0
        z_path = self.tmp_path / "zero_clock.db"
        z_conn = db.connect(z_path)
        try:
            z_wall = _FakeClock(0.0)
            z_mono = _FakeClock(0.0)
            db.init_schema(z_conn, backup_dir=self.backup_dir, wall_clock=z_wall)
            z_eng = Engine(z_conn, clock=z_mono, wall_clock=z_wall, backup_dir=self.backup_dir)

            row = queries.get_positive_emotions_row(z_conn)
            self.assertIsNone(row["last_ask_word_ts"])

            # First ask_word at wall_clock == 0.0 MUST still add to_mo!
            r1 = z_eng.handle("con thấy bún")
            self.assertEqual(r1.kind, "ask_word")
            st1 = z_eng.get_emotion_state()
            self.assertAlmostEqual(float(st1["to_mo"]), vitality.POSITIVE_TO_MO_ASK_WORD_GAIN, places=4)
            self.assertEqual(float(queries.get_positive_emotions_row(z_conn)["last_ask_word_ts"]), 0.0)

            # Second ask_word at +60s (< 120s gap) adds 0 to_mo (only decayed from 60s)
            z_wall.advance(60.0)
            z_mono.advance(60.0)
            r2 = z_eng.handle("con thấy bánh")
            self.assertEqual(r2.kind, "ask_word")
            st2 = z_eng.get_emotion_state()
            self.assertLess(float(st2["to_mo"]), vitality.POSITIVE_TO_MO_ASK_WORD_GAIN)

            # Third ask_word at +120s total (>= 120s gap) adds to_mo again
            z_wall.advance(60.0)
            z_mono.advance(60.0)
            r3 = z_eng.handle("con thấy cơm")
            self.assertEqual(r3.kind, "ask_word")
            st3 = z_eng.get_emotion_state()
            self.assertGreater(float(st3["to_mo"]), float(st2["to_mo"]) + 20.0)
        finally:
            z_conn.close()

        # Spam praise inside 600s obeys PRAISE_REPEAT_DECAY so phan_khich < 45 forever
        self.engine.handle("giỏi là khen")
        self._set_positive()
        for _ in range(6):
            self.engine.handle("con giỏi lắm")
        self.assertLess(float(self.engine.get_emotion_state()["phan_khich"]), vitality.POSITIVE_EXCITED_THRESHOLD)

        # Negative valence concept ('ngu là xúc phạm') must NOT add positive emotions
        self._set_positive()
        self.engine.handle("ngu là xúc phạm")
        self.assertEqual(float(self.engine.get_emotion_state()["to_mo"]), 0.0)
        self.assertEqual(float(self.engine.get_emotion_state()["vui"]), 0.0)

        # Re-teaching an existing concept or existing rule does NOT add positive emotions
        self.engine.handle("mèo là động vật")
        self.engine.handle("nếu tối thì ngủ vì khỏe")
        self._set_positive()
        self.engine.handle("mèo là động vật")
        self.engine.handle("nếu tối thì ngủ vì khỏe")
        st_dup = self.engine.get_emotion_state()
        self.assertEqual(float(st_dup["to_mo"]), 0.0)
        self.assertEqual(float(st_dup["vui"]), 0.0)
        self.assertEqual(float(st_dup["phan_khich"]), 0.0)

        # /sai editing an existing known reply does NOT add vui
        self.engine.handle("chào bạn")
        self.engine.handle("/sai dạ chào ạ")
        self.engine.handle("chào bạn")
        self._set_positive()
        self.engine.handle("/sai dạ con chào ạ")
        self.assertEqual(float(self.engine.get_emotion_state()["vui"]), 0.0)

    def test_3_accumulation_clamp_linear_decay_persistence_and_backward_clock(self) -> None:
        """Positive emotions clamp at 100, decay linearly across DB reopen, and handle backward clock safely."""
        self._set_positive(vui=90.0, to_mo=40.0, hanh_dien=30.0, phan_khich=80.0, last_ask_word_ts=self.wall_clock())
        vitality.apply_positive_delta(self.conn, self.wall_clock(), vui=50.0, phan_khich=50.0)
        self.assertEqual(float(self.engine.get_emotion_state()["vui"]), 100.0)
        self.assertEqual(float(self.engine.get_emotion_state()["phan_khich"]), 100.0)

        # Backward clock keeps levels and shifts updated_ts & last_ask_word_ts safely
        self.wall_clock.advance(-300.0)
        st_back = vitality.sync_positive_state(self.conn, self.wall_clock())
        self.assertEqual(float(st_back["vui"]), 100.0)
        self.assertEqual(float(st_back["phan_khich"]), 100.0)
        self.assertEqual(float(st_back["updated_ts"]), self.wall_clock())
        self.assertEqual(float(st_back["last_ask_word_ts"]), self.wall_clock())

        # Reopen after 10 minutes forward -> linear decay (phan_khich drops 40 points)
        self.conn.close()
        self.conn = None
        self.wall_clock.advance(600.0)
        reopened = db.connect(self.db_path)
        try:
            db.init_schema(reopened, backup_dir=self.backup_dir, wall_clock=self.wall_clock)
            eng2 = Engine(reopened, clock=self.mono_clock, wall_clock=self.wall_clock)
            st_later = eng2.get_emotion_state()
            self.assertAlmostEqual(float(st_later["vui"]), 85.0, places=4)
            self.assertAlmostEqual(float(st_later["to_mo"]), 15.0, places=4)
            self.assertAlmostEqual(float(st_later["hanh_dien"]), 18.0, places=4)
            self.assertAlmostEqual(float(st_later["phan_khich"]), 60.0, places=4)
        finally:
            reopened.close()

    def test_4_hurt_calm_level_blocks_positive_primary_and_tired_blocks_phan_khich(self) -> None:
        """(hurt - scar) >= 20 blocks positive primary even when stress < 20; tired blocks phan_khich."""
        self._set_positive(vui=60.0, phan_khich=80.0)
        self._set_stress(level=10.0, hurt=30.0, scar=10.0)  # excess hurt = 20.0 >= HURT_CALM_LEVEL
        self.assertEqual(self.engine.get_emotion()[0], "binh_thuong")

        # Once hurt decays so excess < 20, positive primary becomes active
        self._set_stress(level=10.0, hurt=25.0, scar=10.0)  # excess hurt = 15.0 < 20.0
        self.assertEqual(self.engine.get_emotion()[0], "phan_khich")

        # When tired=True, phan_khich is suppressed (keeps internal level + 'met' tag, falls back to vui/hanh_dien/to_mo)
        self._set_positive(vui=35.0, hanh_dien=50.0, phan_khich=90.0)
        queries.update_study_energy(self.conn, level=15.0, tired=1, updated_ts=self.wall_clock())
        primary, tags = self.engine.get_emotion()
        self.assertEqual(primary, "hanh_dien")
        self.assertIn("met", tags)
        self.assertEqual(float(self.engine.get_emotion_state()["phan_khich"]), 90.0)

    def test_5_yen_tam_with_positive_primary_and_missing_keys_in_compute_emotion(self) -> None:
        """yen_tam preserves phan_khich mouth/posture via aura; compute_emotion defaults missing positive keys to 0."""
        # State without any positive keys (3b.4 format) works without mutating input
        legacy_state = {"stress": 10.0, "hurt": 10.0, "scar": 0.0, "safe_streak": 4, "tired": False}
        snap = copy.deepcopy(legacy_state)
        self.assertEqual(emotion.compute_emotion(legacy_state), ("binh_thuong", ["yen_tam"]))
        self.assertEqual(legacy_state, snap)

        # Positive primary + yen_tam -> tag applied, aura=warm_calm, mouth/posture NOT overwritten
        pos_state = {**legacy_state, "phan_khich": 70.0}
        primary, tags = emotion.compute_emotion(pos_state)
        self.assertEqual(primary, "phan_khich")
        self.assertEqual(tags, ["yen_tam"])
        expr = expressions.get_expression(primary, tags)
        self.assertEqual(expr["mouth"], "big_grin")
        self.assertEqual(expr["posture"], "bouncy")
        self.assertEqual(expr["aura"], "warm_calm")

        # Reverse overlay tag order check (["canh_giac", "met"])
        rev = expressions.get_expression("binh_thuong", ["canh_giac", "met"])
        self.assertEqual(rev["posture"], "tense")
        self.assertEqual(rev["eyes"], "droopy")
        self.assertEqual(rev["brow"], "wary")

    def test_6_reply_priority_conflicts_so_set_praise_insult_damping_and_positive_chat_unknown(self) -> None:
        """Verify reply priority, so_set + praise conflict, insult damping * 0.25, and kind='chat_unknown'."""
        self.engine.handle("ngu là xúc phạm")
        self.engine.handle("giỏi là khen")

        # (a) Positive primary substitutes POSITIVE_REPLIES into chat_unknown while keeping kind='chat_unknown'
        self._set_positive(hanh_dien=50.0)
        r_pos = self.engine.handle("alo")
        self.assertEqual(r_pos.kind, "chat_unknown")
        self.assertIn(r_pos.text, vitality.POSITIVE_REPLIES["hanh_dien"])

        # (b) Negative beats positive as primary whenever stress >= 20
        self._set_stress(level=25.0, hurt=25.0, scar=0.0)
        self.assertEqual(self.engine.get_emotion()[0], "buon")

        # (c) Being insulted at stress < 20 still uses STRESS_REPLIES['buon'] and dampens positives * 0.25
        self._set_stress(level=0.0, hurt=0.0, scar=0.0)
        self._set_positive(vui=80.0, phan_khich=80.0)
        r_ins = self.engine.handle("mày ngu thế")
        self.assertIn(r_ins.text, vitality.STRESS_REPLIES["buon"])
        st_damped = self.engine.get_emotion_state()
        self.assertAlmostEqual(float(st_damped["vui"]), 20.0, places=4)
        self.assertAlmostEqual(float(st_damped["phan_khich"]), 20.0, places=4)

        # (d) so_set + praise: if still so_set after praise -> STRESS_REPLIES['so_set']
        self._set_stress(level=85.0, hurt=85.0, scar=50.0, scar_peak=50.0)
        r_so_set_praise = self.engine.handle("con giỏi lắm")
        self.assertEqual(self.engine.get_emotion()[0], "so_set")
        self.assertIn(r_so_set_praise.text, vitality.STRESS_REPLIES["so_set"])

        # (e) Praise that brings pet OUT of so_set -> HAPPY_REPLIES / LOW_RATIO_PRAISE_REPLIES
        self._set_stress(level=50.1, hurt=45.0, scar=45.0, scar_peak=45.0)
        self.assertEqual(self.engine.get_emotion()[0], "so_set")
        r_escape = self.engine.handle("con giỏi lắm")
        self.assertNotEqual(self.engine.get_emotion()[0], "so_set")
        self.assertIn(
            r_escape.text,
            (*vitality.HAPPY_REPLIES, *vitality.LOW_RATIO_PRAISE_REPLIES),
        )

    def test_7_completeness_readonly_getters_and_no_sql_outside_storage(self) -> None:
        """All 9 EMOTION_PRIORITY entries exist with 6 fields; getters write 0 DB rows; no SQL outside storage."""
        self.assertEqual(len(emotion.EMOTION_PRIORITY), 9)
        for primary in emotion.EMOTION_PRIORITY:
            self.assertIn(primary, expressions.EMOTION_EXPRESSIONS)
            entry = expressions.EMOTION_EXPRESSIONS[primary]
            for field in ("expression", "eyes", "mouth", "posture", "brow", "aura"):
                self.assertIn(field, entry)
                self.assertTrue(entry[field])

        for pos_key in ("vui", "to_mo", "hanh_dien", "phan_khich"):
            self.assertIn(pos_key, vitality.POSITIVE_REPLIES)
            self.assertEqual(len(vitality.POSITIVE_REPLIES[pos_key]), 3)

        self._set_positive(vui=55.0, last_ask_word_ts=self.wall_clock())
        self.wall_clock.advance(120.0)
        before_changes = self.conn.total_changes
        _ = self.engine.get_emotion_state()
        _ = self.engine.get_emotion()
        _ = self.engine.get_expression()
        _ = self.engine.format_debug_status()
        self.assertEqual(self.conn.total_changes, before_changes)

        root = db.PROJECT_DIR
        for folder in (root / "core", root / "mind", root / "ui"):
            for py_file in folder.glob("*.py"):
                src = py_file.read_text(encoding="utf-8")
                self.assertNotIn(".execute(", src, msg=f"Found .execute( in {py_file}")
                self.assertNotIn("SELECT ", src.upper(), msg=f"Found SQL in {py_file}")

    def test_8_ensure_positive_idempotent_fresh_v10_and_migrate_v9_to_v10(self) -> None:
        """ensure_positive_initialized is idempotent; fresh DB is v10; v9->v10 creates bak-v9-* and keeps rows."""
        self.assertEqual(db.get_schema_version(self.conn), db.get_latest_schema_version())
        self._set_positive(vui=42.0, to_mo=15.0)
        vitality.ensure_positive_initialized(self.conn, now_ts=self.wall_clock() + 999.0)
        row = queries.get_positive_emotions_row(self.conn)
        self.assertAlmostEqual(float(row["vui"]), 42.0, places=4)
        self.assertAlmostEqual(float(row["to_mo"]), 15.0, places=4)

        v9_path = self.tmp_path / "old_v9.db"
        v9_backup = self.tmp_path / "v9_backups"
        v9_conn = _build_v9_db(v9_path)
        try:
            self.assertEqual(db.get_schema_version(v9_conn), 9)
            concepts.teach(v9_conn, "mèo", "động vật")
            concepts.teach(v9_conn, "ngu", "xúc phạm")
            queries.bump_reply_link(v9_conn, "chao con", "dạ chào ba", delta=2, input_norm="chào con")
            vitality.ensure_stress_initialized(v9_conn, now_ts=self.wall_clock())

            cnt_concepts = queries.count_concepts(v9_conn)
            cnt_links = v9_conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0]
            cnt_replies = v9_conn.execute("SELECT COUNT(*) FROM reply_links").fetchone()[0]
            cnt_stress = v9_conn.execute("SELECT COUNT(*) FROM pet_stress").fetchone()[0]

            new_ver = db.init_schema(v9_conn, backup_dir=v9_backup, wall_clock=self.wall_clock)
            latest = db.get_latest_schema_version()
            self.assertEqual(new_ver, latest)
            self.assertEqual(db.get_schema_version(v9_conn), latest)
            self.assertEqual(v9_conn.execute("PRAGMA foreign_key_check").fetchall(), [])

            backups = list(v9_backup.glob("old_v9.db.bak-v9-*"))
            self.assertEqual(len(backups), 1)
            bak_conn = sqlite3.connect(str(backups[0]))
            try:
                bak_conn.row_factory = sqlite3.Row
                self.assertEqual(db.get_schema_version(bak_conn), 9)
            finally:
                bak_conn.close()

            self.assertEqual(queries.count_concepts(v9_conn), cnt_concepts)
            self.assertEqual(v9_conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0], cnt_links)
            self.assertEqual(v9_conn.execute("SELECT COUNT(*) FROM reply_links").fetchone()[0], cnt_replies)
            self.assertEqual(v9_conn.execute("SELECT COUNT(*) FROM pet_stress").fetchone()[0], cnt_stress)

            pos_row = queries.get_positive_emotions_row(v9_conn)
            self.assertIsNotNone(pos_row)
            self.assertEqual(float(pos_row["vui"]), 0.0)
            self.assertEqual(float(pos_row["to_mo"]), 0.0)
            self.assertEqual(float(pos_row["hanh_dien"]), 0.0)
            self.assertEqual(float(pos_row["phan_khich"]), 0.0)
            self.assertIsNone(pos_row["last_ask_word_ts"])
        finally:
            v9_conn.close()


if __name__ == "__main__":
    unittest.main()
