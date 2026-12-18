"""Unit tests for Slice 3b.6: slow-drifting formed personality (Layer 0, schema v12)."""

from __future__ import annotations

import datetime
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.engine import ASK_WORD_COOLDOWN_SECONDS, Engine
from mind import concepts, diary, personality, vitality
from storage import db, queries

_TZ_VN = datetime.timezone(datetime.timedelta(hours=7))

_BANNED_PHRASES: tuple[str, ...] = (
    "sao bạn bỏ",
    "bỏ con",
    "bỏ rơi",
    "buồn lắm vì bạn",
    "vì bạn không",
    "bạn hứa",
    "cô đơn",
    "chờ mãi",
    "đợi mãi",
    "quên con",
    "tại bạn",
    "lỗi của bạn",
    "bạn phải",
    "không thèm",
    "con sẽ không tha",
    "trả đũa",
)


class _FakeClock:
    def __init__(self, initial: float) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _ts_vn(year: int, month: int, day: int, hour: int, minute: int = 0) -> float:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=_TZ_VN).timestamp()


def _build_v11_db(db_path: Path, now_ts: float) -> sqlite3.Connection:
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
        "010_positive_emotions.sql",
        "011_diary.sql",
    ):
        db.apply_migration_sql(conn, (db.MIGRATIONS_DIR / mig_name).read_text(encoding="utf-8"))
    vitality.ensure_initialized(conn, now_ts=now_ts)
    vitality.ensure_stress_initialized(conn, now_ts=now_ts)
    vitality.ensure_positive_initialized(conn, now_ts=now_ts)
    return conn


class TestSlice3b6(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.db_path = self.tmp_path / "test_3b6.db"
        self.start_ts = _ts_vn(2026, 7, 1, 10, 0)
        self.wall = _FakeClock(self.start_ts)
        self.mono = _FakeClock(1000.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(
            self.conn,
            backup_dir=self.tmp_path / "backups",
            wall_clock=self.wall,
            local_tz=_TZ_VN,
        )

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def _new_engine(self, *, debug: bool = True) -> Engine:
        return Engine(
            self.conn,
            clock=self.mono,
            wall_clock=self.wall,
            local_tz=_TZ_VN,
            backup_dir=self.tmp_path / "backups",
            debug=debug,
        )

    def test_1_multi_day_insult_drop_guarded_behavior_and_kind_recovery(self) -> None:
        """1 vs >=2 insults on day 1, max daily openness drop/gain, guarded mode, and kind recovery."""
        # Default openness matches PERSONALITY_WARMTH_INIT / 100
        init_openness = personality.compute_openness(
            vitality.PERSONALITY_WARMTH_INIT,
            vitality.PERSONALITY_CAUTION_INIT,
        )
        self.assertAlmostEqual(
            float(personality.peek_personality(self.conn)["openness"]),
            init_openness,
            places=5,
        )
        self.assertGreaterEqual(init_openness, vitality.PERSONALITY_WARM_THRESHOLD)

        # Single insult on day 1 -> still >= PERSONALITY_WARM_THRESHOLD after syncing day 1 on day 2
        diary.record_event(self.conn, "insult", _ts_vn(2026, 7, 1, 14, 0), _TZ_VN)
        p_after_1 = personality.sync_personality(self.conn, _ts_vn(2026, 7, 2, 10, 0), _TZ_VN)
        expected_1 = personality.compute_openness(
            vitality.PERSONALITY_WARMTH_INIT - vitality.PERSONALITY_INSULT_WARMTH_STEP,
            vitality.PERSONALITY_INSULT_CAUTION_STEP,
        )
        self.assertAlmostEqual(float(p_after_1["openness"]), expected_1, places=5)
        self.assertGreaterEqual(float(p_after_1["openness"]), vitality.PERSONALITY_WARM_THRESHOLD)

        # Reset and verify >=2 insults drops below PERSONALITY_WARM_THRESHOLD, with exact max daily drop (~0.108)
        personality.reset_personality(self.conn, _ts_vn(2026, 7, 2, 10, 0), _TZ_VN)
        for i in range(4):
            diary.record_event(self.conn, "insult", _ts_vn(2026, 7, 2, 11, i), _TZ_VN)
        p_max_drop = personality.sync_personality(self.conn, _ts_vn(2026, 7, 3, 10, 0), _TZ_VN)
        expected_drop = (
            vitality.PERSONALITY_MAX_DAILY_WARMTH_DROP
            + vitality.PERSONALITY_OPENNESS_CAUTION_WEIGHT * vitality.PERSONALITY_MAX_DAILY_CAUTION_GAIN
        ) / 100.0
        self.assertAlmostEqual(
            init_openness - float(p_max_drop["openness"]),
            expected_drop,
            places=5,
        )
        self.assertLess(float(p_max_drop["openness"]), vitality.PERSONALITY_WARM_THRESHOLD)

        # Continue heavy insult days until deeply guarded (< PERSONALITY_NEUTRAL_THRESHOLD)
        for d in range(3, 8):
            for i in range(3):
                diary.record_event(self.conn, "insult", _ts_vn(2026, 7, d, 15, i), _TZ_VN)
        p_guarded = personality.sync_personality(self.conn, _ts_vn(2026, 7, 8, 10, 0), _TZ_VN)
        self.assertLess(float(p_guarded["openness"]), vitality.PERSONALITY_NEUTRAL_THRESHOLD)

        # Check guarded effects on existing systems:
        # 1) eff_sensitivity higher than caution=0
        self.assertGreater(
            vitality.compute_eff_sensitivity(70.0, 0.0, caution=float(p_guarded["caution"])),
            vitality.compute_eff_sensitivity(70.0, 0.0, caution=0.0),
        )
        # 2) praise gain multiplier < 1.0 when guarded vs > 1.0 when warm
        self.assertLess(
            personality.compute_praise_gain_multiplier(float(p_guarded["openness"])),
            personality.compute_praise_gain_multiplier(init_openness),
        )
        # 3) ask_word cooldown doubled in guarded state
        self.wall.now = _ts_vn(2026, 7, 8, 10, 5)
        engine = self._new_engine()
        engine._last_personality_sync_date = "2026-07-08"
        r_unk1 = engine.handle("càphê")
        self.assertEqual(r_unk1.kind, "ask_word")
        self.assertEqual(r_unk1.data, "càphê")
        self.mono.advance(ASK_WORD_COOLDOWN_SECONDS)  # 600s is NOT enough when guarded (needs 1200s)
        r_unk2 = engine.handle("càphê")
        self.assertEqual(r_unk2.kind, "chat_unknown")
        self.mono.advance(ASK_WORD_COOLDOWN_SECONDS)  # Now 1200s total -> allowed again
        r_unk3 = engine.handle("càphê")
        self.assertEqual(r_unk3.kind, "ask_word")
        self.assertEqual(r_unk3.data, "càphê")

        # Now treat kindly over multiple days -> verify max daily recovery openness gain (~0.064)
        for i in range(6):
            diary.record_event(self.conn, "praise_clear", _ts_vn(2026, 7, 8, 12, i), _TZ_VN)
        p_heal1 = personality.sync_personality(self.conn, _ts_vn(2026, 7, 9, 10, 0), _TZ_VN)
        expected_gain = (
            vitality.PERSONALITY_MAX_DAILY_WARMTH_GAIN
            + vitality.PERSONALITY_OPENNESS_CAUTION_WEIGHT * vitality.PERSONALITY_MAX_DAILY_CAUTION_HEAL
        ) / 100.0
        self.assertAlmostEqual(
            float(p_heal1["openness"]) - float(p_guarded["openness"]),
            expected_gain,
            places=5,
        )

        # Keep treating kindly for 20 days -> pet opens up again into warm zone
        for d in range(9, 29):
            for i in range(5):
                diary.record_event(self.conn, "praise_clear", _ts_vn(2026, 7, d, 11, i), _TZ_VN)
                diary.record_event(self.conn, "teach_concept", _ts_vn(2026, 7, d, 12, i), _TZ_VN)
        p_recovered = personality.sync_personality(self.conn, _ts_vn(2026, 7, 29, 10, 0), _TZ_VN)
        self.assertGreaterEqual(float(p_recovered["openness"]), vitality.PERSONALITY_WARM_THRESHOLD)

    def test_2_daily_caps_mixed_day_non_kind_clean_day_and_rule_break_neutral(self) -> None:
        """Daily caps clamp spam; mixed day scales kind * 0.5; non-kind clean day = absent; rule_break neutral."""
        # 50 praises in 1 day capped at MAX_DAILY_WARMTH_GAIN
        for i in range(50):
            diary.record_event(self.conn, "praise_clear", _ts_vn(2026, 7, 1, 12, 0) + i, _TZ_VN)
        p_spam = personality.sync_personality(self.conn, _ts_vn(2026, 7, 2, 10, 0), _TZ_VN)
        self.assertAlmostEqual(
            float(p_spam["warmth"]),
            vitality.PERSONALITY_WARMTH_INIT + vitality.PERSONALITY_MAX_DAILY_WARMTH_GAIN,
            places=5,
        )

        # Reset and test non-kind clean day (app_open, tired_*, praise_ambiguous, rule_break only)
        personality.reset_personality(self.conn, _ts_vn(2026, 7, 2, 10, 0), _TZ_VN)
        queries.update_pet_personality(
            self.conn,
            warmth=50.0,
            caution=10.0,
            caution_peak=10.0,
            curiosity_habit=40.0,
            last_synced_date="2026-07-01",
            updated_ts=_ts_vn(2026, 7, 2, 10, 0),
        )
        for kind in ("app_open", "tired_enter", "tired_refuse", "praise_ambiguous", "rule_break"):
            diary.record_event(self.conn, kind, _ts_vn(2026, 7, 2, 14, 0), _TZ_VN)
        p_non_kind = personality.sync_personality(self.conn, _ts_vn(2026, 7, 3, 10, 0), _TZ_VN)
        self.assertAlmostEqual(float(p_non_kind["warmth"]), 50.0, places=5)
        self.assertAlmostEqual(float(p_non_kind["curiosity_habit"]), 40.0, places=5)
        self.assertAlmostEqual(
            float(p_non_kind["caution"]),
            10.0 - vitality.PERSONALITY_CAUTION_PASSIVE_HEAL,
            places=5,
        )

        # Mixed day: 1 insult + 2 clear praises -> kind_raw scaled by PERSONALITY_MIXED_DAY_KIND_FACTOR (0.5)
        diary.record_event(self.conn, "insult", _ts_vn(2026, 7, 3, 12, 0), _TZ_VN)
        diary.record_event(self.conn, "praise_clear", _ts_vn(2026, 7, 3, 12, 5), _TZ_VN)
        diary.record_event(self.conn, "praise_clear", _ts_vn(2026, 7, 3, 12, 10), _TZ_VN)
        p_mixed = personality.sync_personality(self.conn, _ts_vn(2026, 7, 4, 10, 0), _TZ_VN)
        expected_warmth_mixed = (
            float(p_non_kind["warmth"])
            + (2 * vitality.PERSONALITY_PRAISE_WARMTH_STEP) * vitality.PERSONALITY_MIXED_DAY_KIND_FACTOR
            - vitality.PERSONALITY_INSULT_WARMTH_STEP
        )
        expected_caution_mixed = float(p_non_kind["caution"]) + vitality.PERSONALITY_INSULT_CAUTION_STEP
        self.assertAlmostEqual(float(p_mixed["warmth"]), expected_warmth_mixed, places=5)
        self.assertAlmostEqual(float(p_mixed["caution"]), expected_caution_mixed, places=5)

    def test_3_floors_peak_slow_heal_absent_days_and_backward_clock(self) -> None:
        """Warmth/curiosity/caution floors hold; peak heals slowly at floor; absent >365d safe; backward clock safe."""
        # Heavy insult streak hits warmth & curiosity floors without going below
        for d in range(1, 35):
            for i in range(4):
                diary.record_event(self.conn, "insult", _ts_vn(2026, 7, 1, 10, 0) + (d - 1) * 86400 + i, _TZ_VN)
        p_floor = personality.sync_personality(self.conn, _ts_vn(2026, 8, 5, 10, 0), _TZ_VN)
        self.assertEqual(float(p_floor["warmth"]), vitality.PERSONALITY_WARMTH_FLOOR)
        self.assertEqual(float(p_floor["curiosity_habit"]), vitality.PERSONALITY_CURIOSITY_FLOOR)

        # Put caution at its exact floor (10.0 * 0.15 = 1.5) and advance 2 absent days -> peak heals 0.5/day
        queries.update_pet_personality(
            self.conn,
            warmth=50.0,
            caution=1.5,
            caution_peak=10.0,
            curiosity_habit=50.0,
            last_synced_date="2026-08-05",
            updated_ts=_ts_vn(2026, 8, 6, 10, 0),
        )
        p_absent = personality.sync_personality(self.conn, _ts_vn(2026, 8, 8, 10, 0), _TZ_VN)
        self.assertAlmostEqual(float(p_absent["warmth"]), 50.0, places=5)
        self.assertAlmostEqual(float(p_absent["curiosity_habit"]), 50.0, places=5)
        self.assertAlmostEqual(
            float(p_absent["caution_peak"]),
            10.0 - 2 * vitality.PERSONALITY_PEAK_HEAL_PER_DAY,
            places=5,
        )
        self.assertAlmostEqual(
            float(p_absent["caution"]),
            float(p_absent["caution_peak"]) * vitality.PERSONALITY_CAUTION_FLOOR_RATIO,
            places=5,
        )

        # Very long absence (> PERSONALITY_MAX_SYNC_DAYS = 365 days) heals cleanly without infinite loop
        p_long = personality.sync_personality(self.conn, _ts_vn(2028, 1, 1, 10, 0), _TZ_VN)
        self.assertEqual(float(p_long["caution_peak"]), 0.0)
        self.assertEqual(float(p_long["caution"]), 0.0)
        self.assertAlmostEqual(float(p_long["warmth"]), 50.0, places=5)

        # Backward wall clock keeps values and anchors updated_ts
        p_back = personality.sync_personality(self.conn, _ts_vn(2027, 1, 1, 10, 0), _TZ_VN)
        self.assertAlmostEqual(float(p_back["warmth"]), float(p_long["warmth"]), places=5)
        self.assertAlmostEqual(float(p_back["updated_ts"]), _ts_vn(2027, 1, 1, 10, 0), places=3)

    def test_4_idempotent_sync_no_double_count_raw_plus_summary_and_midnight_turn(self) -> None:
        """Idempotent sync on same day, no double-count across raw+summary, and local midnight turn trigger."""
        # Put identical 2 insults for 2026-07-01 in BOTH diary_events AND diary_daily_summary
        ts_d1 = _ts_vn(2026, 7, 1, 16, 0)
        diary.record_event(self.conn, "insult", ts_d1, _TZ_VN)
        diary.record_event(self.conn, "insult", ts_d1 + 1, _TZ_VN)
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO diary_daily_summary (local_date, kind, count, last_ts_utc)
                VALUES ('2026-07-01', 'insult', 2, ?)
                """,
                (ts_d1 + 1,),
            )

        p1 = personality.sync_personality(self.conn, _ts_vn(2026, 7, 2, 10, 0), _TZ_VN)
        expected_caution = 2 * vitality.PERSONALITY_INSULT_CAUTION_STEP  # 6.0, NOT 12.0
        self.assertAlmostEqual(float(p1["caution"]), expected_caution, places=5)

        # Second sync on same day is strictly idempotent
        p2 = personality.sync_personality(self.conn, _ts_vn(2026, 7, 2, 18, 0), _TZ_VN)
        self.assertEqual(p2["caution"], p1["caution"])
        self.assertEqual(p2["warmth"], p1["warmth"])

        # Crossing local midnight in Engine: Engine.__init__ makes 0 DB writes, next turn syncs 1x
        self.wall.now = _ts_vn(2026, 7, 2, 23, 55)
        changes_init = self.conn.total_changes
        engine = self._new_engine()
        self.assertEqual(self.conn.total_changes, changes_init)

        # Praise on 2026-07-02 23:55 VN (today not yet finalized -> personality unchanged until 2026-07-03)
        diary.record_event(self.conn, "praise_clear", self.wall(), _TZ_VN)
        engine.handle("hôm nay trời đẹp")
        self.assertAlmostEqual(float(engine.get_personality()["warmth"]), float(p1["warmth"]), places=5)

        # Advance past midnight -> 2026-07-03 00:05 VN -> next handle() syncs 2026-07-02 once
        self.wall.now = _ts_vn(2026, 7, 3, 0, 5)
        engine.handle("chúc ngủ ngon")
        p3 = engine.get_personality()
        self.assertAlmostEqual(
            float(p3["warmth"]),
            float(p1["warmth"]) + vitality.PERSONALITY_PRAISE_WARMTH_STEP,
            places=5,
        )

    def test_5_tinhcach_and_reset_debug_gating_transparency_and_no_replay(self) -> None:
        """/tinhcach and /tinhcach reset follow debug gating, stay transparent, and reset does not replay."""
        # Non-debug hides /tinhcach and /tinhcach reset cleanly with 0 writes
        eng_off = self._new_engine(debug=False)
        before_off = self.conn.total_changes
        r_show_off = eng_off.handle("/tinhcach")
        r_reset_off = eng_off.handle("/tinhcach reset")
        self.assertIn("debug", r_show_off.text)
        self.assertIn("debug", r_reset_off.text)
        self.assertEqual(self.conn.total_changes, before_off)

        # Setup non-default personality, scar, diary events, and active last_turn_context
        diary.record_event(self.conn, "insult", _ts_vn(2026, 7, 1, 12, 0), _TZ_VN)
        personality.sync_personality(self.conn, _ts_vn(2026, 7, 2, 10, 0), _TZ_VN)
        queries.update_stress_state(
            self.conn, level=15.0, updated_ts=self.wall(), hurt=20.0, scar=12.0,
            scar_peak=12.0, soothe_mult=1.0, soothe_until_ts=0.0, safe_streak=0,
            last_care_ts=0.0, last_scar_day="2026-07-01",
        )
        self.wall.now = _ts_vn(2026, 7, 2, 10, 0)
        eng = self._new_engine(debug=True)
        eng.record_session_open()
        eng.handle("xin chào")
        eng.handle("/sai dạ con chào bạn")
        eng.handle("xin chào")
        ctx_before = eng.last_turn_context
        diary_cnt_before = queries.get_diary_event_count(self.conn)
        stress_before = eng.get_stress()
        scar_before = eng.get_scar()

        # /tinhcach is strictly read-only & transparent
        changes_show = self.conn.total_changes
        r_show = eng.handle("/tinhcach")
        self.assertEqual(self.conn.total_changes, changes_show)
        self.assertIn("Tính cách hình thành", r_show.text)
        self.assertEqual(eng.last_turn_context, ctx_before)
        self.assertEqual(queries.get_diary_event_count(self.conn), diary_cnt_before)

        # /tinhcach reset resets personality ONLY, keeps diary & scar, sets last_synced_date = yesterday, does not replay
        r_reset = eng.handle("/tinhcach reset")
        self.assertIn("mặc định", r_reset.text)
        self.assertEqual(eng.last_turn_context, ctx_before)
        self.assertEqual(queries.get_diary_event_count(self.conn), diary_cnt_before)
        self.assertAlmostEqual(eng.get_scar(), scar_before, places=4)
        self.assertAlmostEqual(eng.get_stress(), stress_before, places=4)

        p_reset = eng.get_personality()
        self.assertEqual(float(p_reset["warmth"]), vitality.PERSONALITY_WARMTH_INIT)
        self.assertEqual(float(p_reset["caution"]), vitality.PERSONALITY_CAUTION_INIT)
        self.assertEqual(p_reset["last_synced_date"], "2026-07-01")

        # Calling sync_personality or record_session_open on same day does NOT replay old 2026-07-01 insult
        eng.record_session_open()
        self.assertEqual(float(eng.get_personality()["caution"]), vitality.PERSONALITY_CAUTION_INIT)

    def test_6_sync_failure_safe_readonly_getters_and_no_manipulation_guilt(self) -> None:
        """Missing pet_personality does not break chat; getters write 0 DB rows; zero guilt/confrontation."""
        eng = self._new_engine(debug=True)
        before_changes = self.conn.total_changes
        _ = eng.get_personality()
        dbg = eng.format_debug_status()
        self.assertIn("Tính cách: mở=", dbg)
        self.assertEqual(self.conn.total_changes, before_changes)

        # Real outputs in guarded state stay gentle, non-guilting, non-confrontational, non-manipulative
        queries.update_pet_personality(
            self.conn, warmth=15.0, caution=60.0, caution_peak=60.0, curiosity_habit=25.0,
            last_synced_date="2026-06-30", updated_ts=self.wall(),
        )
        diary.record_event(self.conn, "teach_concept", _ts_vn(2026, 6, 20, 10, 0), _TZ_VN)
        self.wall.now = _ts_vn(2026, 7, 1, 10, 0)
        g_guard = eng.record_session_open()
        rep_guard = eng.handle("/nhatky").text
        for txt in (str(g_guard), rep_guard):
            low = txt.lower()
            for banned in _BANNED_PHRASES:
                self.assertNotIn(banned, low, msg=f"Banned {banned!r} in {txt!r}")

        # Drop pet_personality -> chat & session open still succeed without raising
        self.conn.execute("DROP TABLE pet_personality")
        self.conn.commit()
        eng2 = self._new_engine()
        eng2.record_session_open()
        rep_chat = eng2.handle("hôm nay trời đẹp")
        self.assertEqual(rep_chat.kind, "chat_unknown")

    def test_7_fresh_v12_migrate_v11_no_replay_and_zero_sql(self) -> None:
        """Fresh DB == v12; v11->v12 migration creates backup, preserves data, never replays old diary."""
        self.assertEqual(db.get_schema_version(self.conn), 12)

        v11_path = self.tmp_path / "old_v11.db"
        v11_bak_dir = self.tmp_path / "v11_backups"
        v11_conn = _build_v11_db(v11_path, self.wall())
        try:
            self.assertEqual(db.get_schema_version(v11_conn), 11)
            concepts.teach(v11_conn, "mèo", "động vật")
            # Seed old historical insults across several past days before migration
            for d in (25, 26, 27):
                diary.record_event(v11_conn, "insult", _ts_vn(2026, 6, d, 12, 0), _TZ_VN)
            cnt_diary = queries.get_diary_event_count(v11_conn)

            new_ver = db.init_schema(
                v11_conn,
                backup_dir=v11_bak_dir,
                wall_clock=self.wall,
                local_tz=_TZ_VN,
            )
            self.assertEqual(new_ver, 12)
            self.assertEqual(db.get_schema_version(v11_conn), 12)
            self.assertEqual(v11_conn.execute("PRAGMA foreign_key_check").fetchall(), [])

            baks = list(v11_bak_dir.glob("old_v11.db.bak-v11-*"))
            self.assertEqual(len(baks), 1)
            bak_conn = sqlite3.connect(str(baks[0]))
            try:
                bak_conn.row_factory = sqlite3.Row
                self.assertEqual(db.get_schema_version(bak_conn), 11)
            finally:
                bak_conn.close()

            self.assertEqual(queries.get_diary_event_count(v11_conn), cnt_diary)
            # Q5: pre-migration diary is NOT replayed
            pers = personality.peek_personality(v11_conn)
            self.assertEqual(float(pers["warmth"]), vitality.PERSONALITY_WARMTH_INIT)
            self.assertEqual(float(pers["caution"]), vitality.PERSONALITY_CAUTION_INIT)
            self.assertEqual(pers["last_synced_date"], "2026-06-30")
        finally:
            v11_conn.close()

        pers_src = (Path(__file__).resolve().parent.parent / "mind" / "personality.py").read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b|\.execute\(", pers_src, re.IGNORECASE)
        )

    def test_8_behavioral_integration_sensitivity_praise_curiosity_and_answers(self) -> None:
        """End-to-end checks: caution -> sensitivity (capped), openness -> praise vui, low curiosity -> ask_word x2 + Q&A intact."""
        # 1a: SENSITIVITY_CAP respected + end-to-end stress delta scales with caution
        self.assertEqual(
            vitality.compute_eff_sensitivity(90.0, 40.0, caution=100.0),
            vitality.SENSITIVITY_CAP,
        )

        def _measure_insult_stress(caution_val: float) -> float:
            p = self.tmp_path / f"ins_{caution_val}.db"
            c = db.connect(p)
            try:
                db.init_schema(c, wall_clock=self.wall, local_tz=_TZ_VN)
                with c:
                    c.execute("UPDATE pet_traits SET sensitivity = 60.0 WHERE id = 1")
                queries.update_pet_personality(
                    c, warmth=65.0, caution=caution_val, caution_peak=caution_val,
                    curiosity_habit=50.0, last_synced_date="2026-06-30", updated_ts=self.wall(),
                )
                eng = Engine(c, clock=self.mono, wall_clock=self.wall, local_tz=_TZ_VN)
                eng.handle("ngu là xúc phạm")
                eng.handle("mày ngu")
                return eng.get_stress()
            finally:
                c.close()

        s_zero = _measure_insult_stress(0.0)
        s_caut = _measure_insult_stress(50.0)
        self.assertAlmostEqual(
            s_caut / s_zero,
            1.0 + 50.0 / vitality.PERSONALITY_SENSITIVITY_DIV,
            places=4,
        )

        # 1b: End-to-end praise vui gain scales with openness [0.75..1.15]
        def _measure_praise_vui(warmth_val: float, caution_val: float) -> float:
            p = self.tmp_path / f"pr_{warmth_val}_{caution_val}.db"
            c = db.connect(p)
            try:
                db.init_schema(c, wall_clock=self.wall, local_tz=_TZ_VN)
                queries.update_pet_personality(
                    c, warmth=warmth_val, caution=caution_val, caution_peak=caution_val,
                    curiosity_habit=50.0, last_synced_date="2026-06-30", updated_ts=self.wall(),
                )
                eng = Engine(c, clock=self.mono, wall_clock=self.wall, local_tz=_TZ_VN)
                eng.handle("giỏi là khen")
                queries.update_positive_emotions(
                    c, vui=0.0, to_mo=0.0, hanh_dien=0.0, phan_khich=0.0,
                    updated_ts=self.wall(), last_ask_word_ts=None,
                )
                eng.handle("con giỏi lắm")
                return float(eng.get_emotion_state()["vui"])
            finally:
                c.close()

        vui_guarded = _measure_praise_vui(15.0, 60.0)  # openness = 0.0 -> 0.75x
        vui_warm = _measure_praise_vui(100.0, 0.0)    # openness = 1.0 -> 1.15x
        self.assertGreater(vui_warm, vui_guarded)
        self.assertAlmostEqual(
            vui_warm / vui_guarded,
            vitality.PERSONALITY_PRAISE_GAIN_MAX / vitality.PERSONALITY_PRAISE_GAIN_MIN,
            places=4,
        )

        # 1c: curiosity_habit < PERSONALITY_ASK_WORD_MIN_CURIOSITY (even with high openness) doubles cooldown; Q&A still works
        queries.update_pet_personality(
            self.conn, warmth=80.0, caution=0.0, caution_peak=0.0,
            curiosity_habit=vitality.PERSONALITY_ASK_WORD_MIN_CURIOSITY - 5.0,
            last_synced_date="2026-06-30", updated_ts=self.wall(),
        )
        eng_low_cur = self._new_engine()
        eng_low_cur._last_personality_sync_date = "2026-07-01"
        self.assertEqual(eng_low_cur.handle("càphê").kind, "ask_word")
        self.mono.advance(ASK_WORD_COOLDOWN_SECONDS)
        self.assertEqual(eng_low_cur.handle("càphê").kind, "chat_unknown")
        self.mono.advance(ASK_WORD_COOLDOWN_SECONDS)
        self.assertEqual(eng_low_cur.handle("càphê").kind, "ask_word")

        # Deeply guarded pet still answers normal knowledge questions
        queries.update_pet_personality(
            self.conn, warmth=15.0, caution=60.0, caution_peak=60.0,
            curiosity_habit=20.0, last_synced_date="2026-06-30", updated_ts=self.wall(),
        )
        eng_low_cur.handle("mèo là động vật")
        ans = eng_low_cur.handle("mèo là gì?")
        self.assertIn("động vật", ans.text)

    def test_9_absent_14_days_and_caution_floor_clamp_from_above(self) -> None:
        """14 absent days keep warmth/curiosity intact, heal caution passively down to floor, then heal peak."""
        queries.update_pet_personality(
            self.conn, warmth=45.0, caution=10.0, caution_peak=40.0,
            curiosity_habit=42.0, last_synced_date="2026-07-01", updated_ts=self.wall(),
        )
        # After 5 absent days: caution drops 2.5 -> 7.5 (still above floor 6.0, peak stays 40.0)
        p_5 = personality.sync_personality(self.conn, _ts_vn(2026, 7, 7, 10, 0), _TZ_VN)
        self.assertAlmostEqual(float(p_5["warmth"]), 45.0, places=5)
        self.assertAlmostEqual(float(p_5["curiosity_habit"]), 42.0, places=5)
        self.assertAlmostEqual(float(p_5["caution"]), 7.5, places=5)
        self.assertAlmostEqual(float(p_5["caution_peak"]), 40.0, places=5)

        # After 14 absent days total: hits caution_floor on day 8 and heals peak on days 8..14 (7 days)
        p_14 = personality.sync_personality(self.conn, _ts_vn(2026, 7, 16, 10, 0), _TZ_VN)
        self.assertAlmostEqual(float(p_14["warmth"]), 45.0, places=5)
        self.assertAlmostEqual(float(p_14["curiosity_habit"]), 42.0, places=5)
        expected_peak = 40.0 - 7 * vitality.PERSONALITY_PEAK_HEAL_PER_DAY
        self.assertAlmostEqual(float(p_14["caution_peak"]), expected_peak, places=5)
        self.assertAlmostEqual(
            float(p_14["caution"]),
            expected_peak * vitality.PERSONALITY_CAUTION_FLOOR_RATIO,
            places=5,
        )


if __name__ == "__main__":
    unittest.main()
