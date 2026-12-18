"""Unit tests for Slice 3b.3: behavioral diary, 7-day habits, and warm non-guilting voice."""

from __future__ import annotations

import datetime
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import concepts, diary, vitality
from storage import db, queries

_TZ_VN = datetime.timezone(datetime.timedelta(hours=7))

_BANNED_GUILT_PHRASES: tuple[str, ...] = (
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
    "kể chuyện hoặc dạy con thêm",
)


class _FakeClock:
    def __init__(self, initial: float = 1_700_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _ts_vn(year: int, month: int, day: int, hour: int, minute: int = 0) -> float:
    return datetime.datetime(year, month, day, hour, minute, tzinfo=_TZ_VN).timestamp()


def _build_v10_db(db_path: Path, now_ts: float) -> sqlite3.Connection:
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
    ):
        db.apply_migration_sql(conn, (db.MIGRATIONS_DIR / mig_name).read_text(encoding="utf-8"))
    vitality.ensure_initialized(conn, now_ts=now_ts)
    vitality.ensure_stress_initialized(conn, now_ts=now_ts)
    vitality.ensure_positive_initialized(conn, now_ts=now_ts)
    return conn


class TestSlice3b3(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.db_path = self.tmp_path / "test_3b3.db"
        self.wall = _FakeClock(_ts_vn(2026, 6, 15, 10, 0))
        self.mono = _FakeClock(1000.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.tmp_path / "backups", wall_clock=self.wall)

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

    def test_1_engine_init_does_not_log_app_open_and_gap_backward_clock(self) -> None:
        """Constructing Engine must NOT log app_open; record_session_open logs gap and clamps < 0."""
        engine = self._new_engine()
        self.assertEqual(queries.get_diary_event_count(self.conn, "app_open"), 0)

        greeting1 = engine.record_session_open()
        self.assertIsNone(greeting1)
        self.assertEqual(queries.get_diary_event_count(self.conn, "app_open"), 1)
        row1 = self.conn.execute("SELECT num_value FROM diary_events ORDER BY id DESC LIMIT 1").fetchone()
        self.assertIsNone(row1["num_value"])

        # Advance 1 hour and reopen session
        self.wall.advance(3600.0)
        engine2 = self._new_engine()
        greeting2 = engine2.record_session_open()
        self.assertIsNone(greeting2)
        row2 = self.conn.execute("SELECT num_value FROM diary_events ORDER BY id DESC LIMIT 1").fetchone()
        self.assertAlmostEqual(float(row2["num_value"]), 3600.0, places=3)

        # Backward wall clock clamps gap to 0.0
        self.wall.now -= 1200.0
        engine3 = self._new_engine()
        engine3.record_session_open()
        row3 = self.conn.execute("SELECT num_value FROM diary_events ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(float(row3["num_value"]), 0.0)

    def test_2_all_13_event_kinds_q5_mixed_insult_and_zero_chat_text(self) -> None:
        """All 13 event kinds are recorded; Q5 mixed logs ONLY insult; no chat text in schema/rows."""
        # Make focus minimal (55 -> cost 7.25) or drain energy cleanly so teach hits tired_enter
        queries.update_study_energy(self.conn, level=15.0, tired=0, updated_ts=self.wall())
        # Keep energy slightly >= 20 via level=25 first so we transition 25 -> <20 on teach
        queries.update_study_energy(self.conn, level=25.0, tired=0, updated_ts=self.wall())

        engine = self._new_engine()
        engine.record_session_open()  # 1. app_open

        engine.handle("ngu là xúc phạm")  # 2. teach_concept (energy drops < 20 -> 3. tired_enter)
        # Ensure we are tired now, then attempt another teach -> 4. tired_refuse
        self.assertTrue(engine.is_tired())
        tired_rep = engine.handle("chó là động vật")
        self.assertEqual(tired_rep.text, vitality.TIRED_REPLY_TEXT)

        # Refill energy above 50 so subsequent teaches work cleanly
        queries.update_study_energy(self.conn, level=100.0, tired=0, updated_ts=self.wall())
        engine.handle("giỏi là khen")
        engine.handle("dạy nói: con chào bạn")  # 5. teach_reply
        engine.handle("nếu đói thì ăn vì sức khỏe [nhẹ]")  # 6. teach_rule

        # Chat unknown -> teach reply -> reinforce -> correct
        engine.handle("xin chào")
        engine.handle("/sai dạ con chào bạn ạ")  # also teach_reply
        engine.handle("xin chào")
        engine.handle("/dung")  # 7. reinforce
        engine.handle("xin chào")
        engine.handle("/sai con chào bạn nè")  # 8. correct

        # Praise clear + ambiguous + pure insult + Q5 mixed insult
        engine.handle("mày giỏi")  # 9. praise_clear
        engine.handle("mày giỏi quá")  # 10. praise_ambiguous
        engine.handle("mày ngu")  # 11. insult
        engine.handle("mày ngu nhưng giỏi")  # Q5 mixed -> ONLY insult (no praise_clear/ambiguous)

        # Rule keep & break
        engine.handle("/tinhhuong đói")
        engine.handle("/bao chơi game")
        engine.handle("/giu")  # 12. rule_keep
        engine.handle("/bao chơi game")
        engine.handle("/chieu")  # 13. rule_break

        counts: dict[str, int] = {}
        for r in self.conn.execute("SELECT kind, COUNT(*) AS c FROM diary_events GROUP BY kind").fetchall():
            counts[str(r["kind"])] = int(r["c"])

        expected_13 = set(vitality.DIARY_EVENT_KINDS)
        self.assertEqual(set(counts.keys()), expected_13)
        self.assertEqual(counts["praise_clear"], 1)
        self.assertEqual(counts["praise_ambiguous"], 1)
        self.assertEqual(counts["insult"], 2)  # pure + Q5 mixed only

        # Verify diary_events columns have no chat text column and rows match allowed kinds
        cols = {str(r["name"]) for r in self.conn.execute("PRAGMA table_info(diary_events)").fetchall()}
        self.assertEqual(cols, {"id", "kind", "ts_utc", "local_date", "local_hour", "num_value"})

    def test_3_midnight_boundary_hour_slots_and_window_constraint(self) -> None:
        """Local midnight separates dates; all hour boundaries map cleanly; window <= retention."""
        self.assertLessEqual(vitality.DIARY_HABIT_WINDOW_DAYS, vitality.DIARY_RAW_RETENTION_DAYS)

        engine = self._new_engine()
        # 23:55 on 2026-06-15 VN -> 2026-06-15
        self.wall.now = _ts_vn(2026, 6, 15, 23, 55)
        engine.handle("mèo là động vật")

        # 00:05 on 2026-06-16 VN -> 2026-06-16
        self.wall.now = _ts_vn(2026, 6, 16, 0, 5)
        engine.handle("chó là động vật")

        rows = self.conn.execute(
            "SELECT local_date, local_hour FROM diary_events WHERE kind = 'teach_concept' ORDER BY id"
        ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[0]["local_date"], rows[0]["local_hour"]), ("2026-06-15", 23))
        self.assertEqual((rows[1]["local_date"], rows[1]["local_hour"]), ("2026-06-16", 0))

        # Check closed hour boundaries across all 24 hours
        expected_slots = {
            0: "khuya",
            4: "khuya",
            5: "sáng",
            11: "sáng",
            12: "chiều",
            17: "chiều",
            18: "tối",
            22: "tối",
            23: "khuya",
        }
        for hr, slot in expected_slots.items():
            self.assertEqual(diary.classify_hour_slot(hr), slot, msg=f"hour={hr}")

    def test_4_nhatky_transparent_readonly_and_works_when_tired_doi_so_set(self) -> None:
        """/nhatky writes 0 rows, preserves last_turn_context/asked_words/mood, works in all states."""
        engine = self._new_engine(debug=True)
        engine.handle("xin chào")
        engine.handle("/sai dạ chào bạn")
        engine.handle("xin chào")
        ctx_before = engine.last_turn_context
        self.assertIsNotNone(ctx_before)

        # Trigger an ask_word so asked_words is populated
        r_unk = engine.handle("hôm nay có càphê")
        self.assertEqual(r_unk.kind, "ask_word")
        asked_before = dict(engine.asked_words)

        # Restore a reply context right before testing /nhatky transparency
        engine.handle("xin chào")
        ctx_reply = engine.last_turn_context
        changes_before = self.conn.total_changes
        diary_count_before = queries.get_diary_event_count(self.conn)
        state_before = engine.get_emotion_state()

        rep_dbg = engine.handle("/nhatky")
        self.assertEqual(self.conn.total_changes, changes_before)
        self.assertEqual(queries.get_diary_event_count(self.conn), diary_count_before)
        self.assertEqual(engine.asked_words, asked_before)
        self.assertEqual(engine.last_turn_context, ctx_reply)
        self.assertEqual(engine.get_emotion_state(), state_before)
        self.assertIn("[Nhật ký debug", rep_dbg.text)

        # /sai immediately after /nhatky still acts on the chat reply before /nhatky
        fix_rep = engine.handle("/sai dạ chào buổi sáng")
        self.assertEqual(fix_rep.text, "Đã sửa! Con sẽ không nói câu kia nữa.")
        self.assertEqual(engine.handle("xin chào").text, "dạ chào buổi sáng")

        # debug=False hides debug count summary
        engine_no_dbg = self._new_engine(debug=False)
        rep_clean = engine_no_dbg.handle("/nhatky")
        self.assertNotIn("[Nhật ký debug", rep_clean.text)

        # Works while tired, doi, and so_set without changing stress/energy
        queries.update_study_energy(self.conn, level=10.0, tired=1, updated_ts=self.wall())
        queries.update_stress_state(
            self.conn,
            level=85.0,
            updated_ts=self.wall(),
            hurt=85.0,
            scar=0.0,
            scar_peak=0.0,
            soothe_mult=1.0,
            soothe_until_ts=0.0,
            safe_streak=0,
            last_care_ts=0.0,
            last_scar_day="",
        )
        self.assertEqual(engine.get_emotion()[0], "doi")
        rep_doi = engine.handle("/nhatky")
        self.assertNotIn("dỗi", rep_doi.text.lower())

        queries.update_stress_state(
            self.conn,
            level=60.0,
            updated_ts=self.wall(),
            hurt=70.0,
            scar=45.0,
            scar_peak=45.0,
            soothe_mult=1.0,
            soothe_until_ts=0.0,
            safe_streak=0,
            last_care_ts=0.0,
            last_scar_day="",
        )
        self.assertEqual(engine.get_emotion()[0], "so_set")
        before_so = self.conn.total_changes
        rep_so = engine.handle("/nhatky")
        self.assertEqual(self.conn.total_changes, before_so)
        self.assertTrue(len(rep_so.text) > 10)

    def test_5_habits_7_day_window_insufficient_vs_sufficient_max_3(self) -> None:
        """Habits require min days/events in 7-day window, return at most 3 neutral lines."""
        # Empty/few events -> insufficient message
        diary.record_event(self.conn, "teach_concept", _ts_vn(2026, 6, 15, 20, 0), _TZ_VN)
        rep_few = diary.format_diary_report(self.conn, _ts_vn(2026, 6, 15, 21, 0), _TZ_VN)
        self.assertIn("chưa có đủ dữ liệu", rep_few)

        # Old events (> 7 days ago: 2026-06-01) must NOT count toward 7-day habits on 2026-06-15
        for i in range(6):
            diary.record_event(self.conn, "praise_clear", _ts_vn(2026, 6, 1, 9, i), _TZ_VN)
        rep_old = diary.format_diary_report(self.conn, _ts_vn(2026, 6, 15, 21, 0), _TZ_VN)
        self.assertIn("chưa có đủ dữ liệu", rep_old)

        # Add enough events within last 7 days across >= 2 days and >= 4 candidate categories
        for d in (12, 13, 14):
            diary.record_event(self.conn, "teach_concept", _ts_vn(2026, 6, d, 20, 0), _TZ_VN)
            diary.record_event(self.conn, "praise_clear", _ts_vn(2026, 6, d, 20, 5), _TZ_VN)
            diary.record_event(self.conn, "rule_keep", _ts_vn(2026, 6, d, 20, 10), _TZ_VN)
            diary.record_event(self.conn, "insult", _ts_vn(2026, 6, d, 20, 15), _TZ_VN)

        rep_ok = diary.format_diary_report(self.conn, _ts_vn(2026, 6, 15, 21, 0), _TZ_VN)
        self.assertNotIn("chưa có đủ dữ liệu", rep_ok)
        habit_line = rep_ok.splitlines()[1]
        # At most 3 sentences in habit observation paragraph
        habit_sentences = [s.strip() for s in habit_line.split(".") if s.strip()]
        self.assertLessEqual(len(habit_sentences), vitality.DIARY_MAX_HABITS)
        self.assertIn("buổi tối", habit_line)

    def test_6_compact_idempotent_atomic_rollback_and_summary_gap_fallback(self) -> None:
        """Compaction is idempotent & atomic; absent > 30d falls back to summary MAX(last_ts_utc)."""
        old_ts_1 = _ts_vn(2026, 5, 1, 9, 0)
        old_ts_2 = _ts_vn(2026, 5, 1, 10, 30)
        recent_ts = _ts_vn(2026, 6, 14, 15, 0)
        diary.record_event(self.conn, "teach_concept", old_ts_1, _TZ_VN)
        diary.record_event(self.conn, "teach_concept", old_ts_2, _TZ_VN)
        diary.record_event(self.conn, "praise_clear", recent_ts, _TZ_VN)

        # Atomic rollback check when DELETE fails mid-transaction
        self.conn.execute(
            """
            CREATE TRIGGER _test_abort_diary_del BEFORE DELETE ON diary_events
            BEGIN
                SELECT RAISE(ABORT, 'simulated failure');
            END;
            """
        )
        with self.assertRaises(sqlite3.DatabaseError):
            diary.compact_old_events(self.conn, _ts_vn(2026, 6, 15, 10, 0), _TZ_VN)
        self.conn.execute("DROP TRIGGER _test_abort_diary_del")

        # Rollback preserved both raw events and kept summary empty
        self.assertEqual(queries.get_diary_event_count(self.conn), 3)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM diary_daily_summary").fetchone()[0],
            0,
        )

        # Compact twice consecutively -> idempotent (count == 2, not 4)
        removed1 = diary.compact_old_events(self.conn, _ts_vn(2026, 6, 15, 10, 0), _TZ_VN)
        self.assertEqual(removed1, 2)
        removed2 = diary.compact_old_events(self.conn, _ts_vn(2026, 6, 15, 10, 0), _TZ_VN)
        self.assertEqual(removed2, 0)
        sum_row = self.conn.execute(
            "SELECT count, last_ts_utc FROM diary_daily_summary WHERE local_date = '2026-05-01' AND kind = 'teach_concept'"
        ).fetchone()
        self.assertEqual(int(sum_row["count"]), 2)
        self.assertAlmostEqual(float(sum_row["last_ts_utc"]), old_ts_2, places=3)

        # Simulate > 30 days absence where ALL raw events are gone and only summary exists
        self.conn.execute("DELETE FROM diary_events")
        self.conn.commit()
        open_ts = _ts_vn(2026, 6, 15, 10, 30)
        self.wall.now = open_ts
        engine = self._new_engine()
        greeting = engine.record_session_open()
        self.assertIsNotNone(greeting)
        app_row = self.conn.execute(
            "SELECT num_value FROM diary_events WHERE kind = 'app_open' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        self.assertAlmostEqual(float(app_row["num_value"]), open_ts - old_ts_2, places=3)

    def test_7_diary_write_failure_does_not_break_chat(self) -> None:
        """If diary_events fails or is missing, Engine.handle still replies cleanly."""
        self.conn.execute("DROP TABLE diary_events")
        self.conn.commit()
        engine = self._new_engine()
        r1 = engine.handle("mèo là động vật")
        self.assertIn("Đã nhớ", r1.text)
        r2 = engine.handle("hôm nay trời đẹp")
        self.assertEqual(r2.kind, "chat_unknown")
        self.assertIsNone(engine.record_session_open())
        self.assertIn("chưa đọc được nhật ký", engine.handle("/nhatky").text)

    def test_8_reunion_greeting_rules_transparency_and_banned_phrase_scan(self) -> None:
        """Reunion greeting rules (gap >= 86400s, insult gate, once/session), transparency, and zero guilt."""
        engine = self._new_engine()
        # First open: no prior history -> None
        self.assertIsNone(engine.record_session_open())

        # < 86400s later -> None
        self.wall.advance(43200.0)
        engine2 = self._new_engine()
        self.assertIsNone(engine2.record_session_open())

        # >= 86400s later, low insults (0 <= 2) -> affectionate greeting, only once per Engine session
        self.wall.advance(90000.0)
        engine3 = self._new_engine()
        engine3.last_turn_context = None
        before_energy = engine3.get_study_energy()
        before_stress = engine3.get_stress()
        before_emo = engine3.get_emotion()
        app_opens_before = queries.get_diary_event_count(self.conn, "app_open")

        g_warm = engine3.record_session_open()
        self.assertIn(g_warm, vitality.DIARY_REUNION_AFFECTIONATE)
        # Second call in same session returns None
        self.assertIsNone(engine3.record_session_open())
        # Transparent: last_turn_context still None (/sai says Con không nhớ vừa nói gì), stats unchanged, only 1 app_open per call
        self.assertIsNone(engine3.last_turn_context)
        self.assertEqual(engine3.handle("/sai test").text, "Con không nhớ vừa nói gì.")
        self.assertEqual(engine3.get_study_energy(), before_energy)
        self.assertEqual(engine3.get_stress(), before_stress)
        self.assertEqual(engine3.get_emotion(), before_emo)
        self.assertEqual(queries.get_diary_event_count(self.conn, "app_open"), app_opens_before + 2)

        # > 2 insults in last 7 days -> neutral reunion greeting & neutral /nhatky
        for i in range(3):
            diary.record_event(self.conn, "insult", self.wall() + i, _TZ_VN)
        self.wall.advance(90000.0)
        engine4 = self._new_engine()
        g_neut = engine4.record_session_open()
        self.assertIn(g_neut, vitality.DIARY_REUNION_NEUTRAL)
        diary.record_event(self.conn, "teach_concept", self.wall() + 10, _TZ_VN)
        rep_neut = engine4.handle("/nhatky").text

        # Low insults report output + absence output
        self.wall.advance(9 * 86400.0)
        engine5 = self._new_engine()
        g_warm2 = engine5.record_session_open()
        rep_empty = engine5.handle("/nhatky").text
        diary.record_event(self.conn, "teach_concept", self.wall() + 5, _TZ_VN)
        diary.record_event(self.conn, "praise_clear", self.wall() + 6, _TZ_VN)
        rep_warm = engine5.handle("/nhatky").text

        # Scan ALL static template pools AND all real outputs
        all_texts: list[str] = [
            *vitality.DIARY_REUNION_AFFECTIONATE,
            *vitality.DIARY_REUNION_NEUTRAL,
            *vitality.DIARY_INTRO_AFFECTIONATE,
            *vitality.DIARY_INTRO_NEUTRAL,
            *vitality.DIARY_EMPTY_AFFECTIONATE,
            *vitality.DIARY_EMPTY_NEUTRAL,
            str(g_warm),
            str(g_neut),
            str(g_warm2),
            rep_neut,
            rep_empty,
            rep_warm,
        ]
        for txt in all_texts:
            low = txt.lower()
            for banned in _BANNED_GUILT_PHRASES:
                self.assertNotIn(banned, low, msg=f"Banned guilt phrase {banned!r} in {txt!r}")

        # Reunion greeting must never include absent-day counts
        for greeting in (g_warm, g_neut, g_warm2):
            assert greeting is not None
            self.assertIsNone(re.search(r"\d+\s*ngày", greeting.lower()), msg=greeting)

    def test_9_fresh_v11_migrate_v10_to_v11_and_no_sql_outside_storage(self) -> None:
        """Fresh DB is v11; v10->v11 creates bak-v10-* backup and keeps existing data; 0 SQL in mind/diary."""
        self.assertEqual(db.get_schema_version(self.conn), db.get_latest_schema_version())

        v10_path = self.tmp_path / "old_v10.db"
        v10_bak_dir = self.tmp_path / "v10_backups"
        v10_conn = _build_v10_db(v10_path, self.wall())
        try:
            self.assertEqual(db.get_schema_version(v10_conn), 10)
            concepts.teach(v10_conn, "mèo", "động vật")
            queries.bump_reply_link(v10_conn, "xin chao", "dạ chào bạn", delta=1, input_norm="xin chào")
            cnt_concepts = queries.count_concepts(v10_conn)
            cnt_links = v10_conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0]
            cnt_replies = v10_conn.execute("SELECT COUNT(*) FROM reply_links").fetchone()[0]

            new_ver = db.init_schema(v10_conn, backup_dir=v10_bak_dir, wall_clock=self.wall)
            latest = db.get_latest_schema_version()
            self.assertEqual(new_ver, latest)
            self.assertEqual(db.get_schema_version(v10_conn), latest)
            self.assertEqual(v10_conn.execute("PRAGMA foreign_key_check").fetchall(), [])

            baks = list(v10_bak_dir.glob("old_v10.db.bak-v10-*"))
            self.assertEqual(len(baks), 1)
            bak_conn = sqlite3.connect(str(baks[0]))
            try:
                bak_conn.row_factory = sqlite3.Row
                self.assertEqual(db.get_schema_version(bak_conn), 10)
            finally:
                bak_conn.close()

            self.assertEqual(queries.count_concepts(v10_conn), cnt_concepts)
            self.assertEqual(v10_conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0], cnt_links)
            self.assertEqual(v10_conn.execute("SELECT COUNT(*) FROM reply_links").fetchone()[0], cnt_replies)

            tables = {
                str(r["name"])
                for r in v10_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            self.assertIn("diary_events", tables)
            self.assertIn("diary_daily_summary", tables)
        finally:
            v10_conn.close()

        diary_src = (Path(__file__).resolve().parent.parent / "mind" / "diary.py").read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b|\.execute\(", diary_src, re.IGNORECASE)
        )

    def test_10_nhatky_voice_pools_and_boundary_around_openness_threshold(self) -> None:
        """Verify /nhatky intro/empty voice selection via continuous openness + today's insult lock."""
        day_yesterday = _ts_vn(2026, 6, 14, 15, 0)
        day_today = _ts_vn(2026, 6, 15, 10, 0)
        day_next = _ts_vn(2026, 6, 16, 10, 0)

        # 1) Default openness (0.65 >= 0.55), today empty, 0 insults today -> DIARY_EMPTY_AFFECTIONATE
        self.wall.now = day_yesterday
        engine = self._new_engine(debug=False)
        first_empty_aff = engine.handle("/nhatky").text.splitlines()[0]
        self.assertTrue(any(first_empty_aff.startswith(s) for s in vitality.DIARY_EMPTY_AFFECTIONATE))
        self.assertFalse(any(first_empty_aff.startswith(s) for s in vitality.DIARY_EMPTY_NEUTRAL))

        # 2) Today has 1 teach (no insult), openness still >= 0.55 -> DIARY_INTRO_AFFECTIONATE
        diary.record_event(self.conn, "teach_concept", day_yesterday + 5, _TZ_VN)
        first_intro_aff = engine.handle("/nhatky").text.splitlines()[0]
        self.assertTrue(any(first_intro_aff.startswith(s) for s in vitality.DIARY_INTRO_AFFECTIONATE))
        self.assertFalse(any(first_intro_aff.startswith(s) for s in vitality.DIARY_INTRO_NEUTRAL))

        # 3) Today has 1 insult -> today's insult lock forces DIARY_INTRO_NEUTRAL immediately
        diary.record_event(self.conn, "insult", day_yesterday + 10, _TZ_VN)
        first_intro_lock = engine.handle("/nhatky").text.splitlines()[0]
        self.assertTrue(any(first_intro_lock.startswith(s) for s in vitality.DIARY_INTRO_NEUTRAL))
        self.assertFalse(any(first_intro_lock.startswith(s) for s in vitality.DIARY_INTRO_AFFECTIONATE))

        # 4) Next day after 1 mixed insult day: openness stays >= 0.55 -> DIARY_EMPTY_AFFECTIONATE
        self.wall.now = day_today
        engine.record_session_open()
        first_next_aff = engine.handle("/nhatky").text.splitlines()[0]
        self.assertTrue(any(first_next_aff.startswith(s) for s in vitality.DIARY_EMPTY_AFFECTIONATE))

        # 5) Sync a 2-insult day -> openness drops below PERSONALITY_WARM_THRESHOLD -> NEUTRAL even on clean day
        diary.record_event(self.conn, "insult", day_today + 20, _TZ_VN)
        diary.record_event(self.conn, "insult", day_today + 30, _TZ_VN)
        self.wall.now = day_next
        engine.record_session_open()
        first_empty_neut = engine.handle("/nhatky").text.splitlines()[0]
        self.assertTrue(any(first_empty_neut.startswith(s) for s in vitality.DIARY_EMPTY_NEUTRAL))
        self.assertFalse(any(first_empty_neut.startswith(s) for s in vitality.DIARY_EMPTY_AFFECTIONATE))

        diary.record_event(self.conn, "teach_concept", day_next + 5, _TZ_VN)
        first_intro_neut = engine.handle("/nhatky").text.splitlines()[0]
        self.assertTrue(any(first_intro_neut.startswith(s) for s in vitality.DIARY_INTRO_NEUTRAL))
        self.assertFalse(any(first_intro_neut.startswith(s) for s in vitality.DIARY_INTRO_AFFECTIONATE))

    def test_11_gap_seconds_computed_before_compaction_of_raw_40_day_old_event(self) -> None:
        """record_session_open calculates gap from raw ~40d event before compacting it into summary."""
        old_ts = _ts_vn(2026, 5, 6, 9, 30)
        now_ts = _ts_vn(2026, 6, 15, 10, 0)
        diary.record_event(self.conn, "teach_concept", old_ts, _TZ_VN)

        self.assertEqual(queries.get_diary_event_count(self.conn, "teach_concept"), 1)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM diary_daily_summary").fetchone()[0],
            0,
        )

        self.wall.now = now_ts
        engine = self._new_engine()
        engine.record_session_open()

        app_row = self.conn.execute(
            "SELECT num_value FROM diary_events WHERE kind = 'app_open' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        self.assertAlmostEqual(float(app_row["num_value"]), now_ts - old_ts, places=3)

        self.assertEqual(queries.get_diary_event_count(self.conn), 1)
        self.assertEqual(queries.get_diary_event_count(self.conn, "teach_concept"), 0)

        sum_row = self.conn.execute(
            "SELECT local_date, kind, count, last_ts_utc FROM diary_daily_summary"
        ).fetchone()
        self.assertIsNotNone(sum_row)
        self.assertEqual(sum_row["local_date"], "2026-05-06")
        self.assertEqual(sum_row["kind"], "teach_concept")
        self.assertEqual(int(sum_row["count"]), 1)
        self.assertAlmostEqual(float(sum_row["last_ts_utc"]), old_ts, places=3)


if __name__ == "__main__":
    unittest.main()
