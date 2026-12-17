"""Unit tests for Slice 3b.2.2 (hurt, scar, scar_floor, soothe effect, care & daily healing)."""

from __future__ import annotations

import datetime
import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import concepts, language, vitality
from storage import db, queries

TZ_PLUS7 = datetime.timezone(datetime.timedelta(hours=7))


class _FakeClock:
    """Deterministic clock for monotonic TTL and wall-clock timestamps."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def set(self, ts: float) -> None:
        self.now = ts


class TestSlice3b22(unittest.TestCase):
    """All 9 test groups + 5 user revisions for Slice 3b.2.2."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3b22.db"
        self.backup_dir = self.tmp_path / "backups"
        self.mono_clock = _FakeClock(initial=100.0)
        # 2026-12-17 10:00:00+07:00
        start_ts = datetime.datetime(2026, 12, 17, 10, 0, 0, tzinfo=TZ_PLUS7).timestamp()
        self.wall_clock = _FakeClock(initial=start_ts)
        self.conn = db.connect(self.db_path)
        db.init_schema(
            self.conn,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )
        # Fix baseline sensitivity=50 for exact formula checks unless overridden in a test
        with self.conn:
            self.conn.execute("UPDATE pet_traits SET sensitivity = 50.0 WHERE id = 1")
        self.engine = Engine(
            self.conn,
            clock=self.mono_clock,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
            local_tz=TZ_PLUS7,
        )
        self.engine.handle("ngu là xúc phạm")
        self.engine.handle("giỏi là khen")

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def _set_raw_stress_state(
        self,
        *,
        level: float = 0.0,
        hurt: float = 0.0,
        scar: float = 0.0,
        scar_peak: float = 0.0,
        soothe_mult: float = 1.0,
        soothe_until_ts: float = 0.0,
        safe_streak: int = 0,
        last_care_ts: float = 0.0,
        last_scar_day: str = "",
        updated_ts: float | None = None,
    ) -> None:
        queries.update_stress_state(
            self.conn,
            level=level,
            updated_ts=self.wall_clock() if updated_ts is None else updated_ts,
            hurt=hurt,
            scar=scar,
            scar_peak=scar_peak,
            soothe_mult=soothe_mult,
            soothe_until_ts=soothe_until_ts,
            safe_streak=safe_streak,
            last_care_ts=last_care_ts,
            last_scar_day=last_scar_day,
        )

    def test_1_hurt_decays_slower_near_floor_and_high_scar_decays_slower(self) -> None:
        """Test 1 + Rev 2: hurt decays exponentially toward scar (~10% at 9m), high scar slower, hurt>=scar invariant."""
        self.engine.handle("mày ngu thế")  # +15 hurt when sensitivity=50, scar=0
        h0 = self.engine.get_hurt()
        self.assertAlmostEqual(h0, 15.0, places=4)

        # First 4.5 min drops much more than second 4.5 min (decay slows near floor)
        self.wall_clock.advance(270.0)
        h_mid = self.engine.get_hurt()
        drop1 = h0 - h_mid

        self.wall_clock.advance(270.0)  # Total 9 minutes -> ~10.5% remaining
        h_9m = self.engine.get_hurt()
        drop2 = h_mid - h_9m
        self.assertGreater(drop1, drop2)
        self.assertGreater(h_9m / h0, 0.08)
        self.assertLess(h_9m / h0, 0.13)

        # High scar=60 decays markedly slower than scar=0
        self._set_raw_stress_state(level=70.0, hurt=75.0, scar=60.0, scar_peak=60.0)
        self.wall_clock.advance(540.0)  # 9 min at heal_cap = 0.25 -> retains much more excess
        excess_ratio = (self.engine.get_hurt() - 60.0) / 15.0
        self.assertGreater(excess_ratio, 0.5)

        # Revision 2: scar=75, hurt=62 -> sync clamps hurt up to >= scar and doesn't pull back
        self._set_raw_stress_state(level=50.0, hurt=62.0, scar=75.0, scar_peak=75.0)
        self.wall_clock.advance(300.0)
        st = self.engine.get_stress_state()
        self.assertAlmostEqual(float(st["scar"]), 75.0, places=4)
        self.assertAlmostEqual(float(st["hurt"]), 75.0, places=4)

    def test_2_insults_crossing_threshold_raise_scar_peak_and_floor(self) -> None:
        """Test 2: crossing hurt>=60 adds scar once per cross; scar_peak monotonic; floor=25% peak."""
        # sensitivity=50 -> each insult adds +15. 3 insults = 45 (<60 -> scar=0), 4th crosses to 60 -> +5
        for _ in range(3):
            self.engine.handle("mày ngu thế")
        self.assertAlmostEqual(self.engine.get_scar(), 0.0, places=4)

        self.engine.handle("mày ngu thế")  # hurt=60 -> crosses 60 -> scar=+5
        self.assertAlmostEqual(self.engine.get_hurt(), 60.0, places=4)
        self.assertAlmostEqual(self.engine.get_scar(), 5.0, places=4)

        # Another insult while ALREADY above 60 does NOT trigger crossing gain again
        self.engine.handle("mày ngu thế")
        self.assertAlmostEqual(self.engine.get_scar(), 5.0 * (1.0 + 5.0 / 100.0) * 0 + 5.0, places=4)

        # Verify scar_peak=60 -> scar_floor=15, healing cannot drop below 15, scar_peak never drops
        self._set_raw_stress_state(level=20.0, hurt=16.0, scar=16.0, scar_peak=60.0, safe_streak=5)
        self.wall_clock.advance(300.0)
        self.engine.handle("con giỏi lắm")
        self.wall_clock.advance(300.0)
        self.engine.handle("con giỏi lắm")
        st = self.engine.get_stress_state()
        self.assertAlmostEqual(float(st["scar_floor"]), 15.0, places=4)
        self.assertAlmostEqual(float(st["scar"]), 15.0, places=4)
        self.assertAlmostEqual(float(st["scar_peak"]), 60.0, places=4)

    def test_3_spaced_praises_heal_progressively_vs_crammed_praises(self) -> None:
        """Test 3: 10 spaced praises (>=120s) heal scar increasingly down to floor; 10 in 60s -> streak<=1."""
        self._set_raw_stress_state(level=10.0, hurt=12.0, scar=12.0, scar_peak=25.0)
        heals: list[float] = []
        for _ in range(10):
            before_scar = self.engine.get_scar()
            self.engine.handle("con giỏi lắm")
            after_scar = self.engine.get_scar()
            heals.append(before_scar - after_scar)
            self.wall_clock.advance(120.0)

        # Early steps heal strictly increasing amounts (post-increment safe_streak) before hitting floor (6.25)
        self.assertGreater(heals[1], heals[0])
        self.assertGreater(heals[2], heals[1])
        self.assertAlmostEqual(self.engine.get_scar(), 6.25, places=4)
        self.assertEqual(heals[-1], 0.0)  # Stopped cleanly at floor

        # Cramming 10 praises within 60s (every 5s): safe_streak only increments once
        self._set_raw_stress_state(level=10.0, hurt=25.0, scar=25.0, scar_peak=25.0)
        for _ in range(10):
            self.engine.handle("con giỏi lắm")
            self.wall_clock.advance(5.0)
        st_cram = self.engine.get_stress_state()
        self.assertLessEqual(int(st_cram["safe_streak"]), 1)

    def test_4_startle_resets_safe_streak_and_adds_startle_scar(self) -> None:
        """Test 4: safe_streak=4 then light insult resets streak to 0 and adds SCAR_STARTLE_GAIN * eff_sens/50."""
        self._set_raw_stress_state(
            level=5.0,
            hurt=10.0,
            scar=10.0,
            scar_peak=10.0,
            safe_streak=4,
            last_care_ts=self.wall_clock() - 60.0,
        )
        # eff_sens = 50 * (1 + 10/100) = 55 -> expected startle scar = 1.5 * 55/50 = 1.65
        self.engine.handle("mày ngu thế")
        st = self.engine.get_stress_state()
        self.assertEqual(int(st["safe_streak"]), 0)
        self.assertAlmostEqual(float(st["scar"]), 11.65, places=4)
        self.assertGreaterEqual(float(st["hurt"]), float(st["scar"]))

    def test_5_care_heal_uses_excess_hurt_minus_scar_and_floor_invariant(self) -> None:
        """Test 5 + Rev 1: (hurt - scar) < 20 heals even when scar=30; (hurt - scar) >= 20 does not."""
        # Case A: scar=30, hurt=35 -> excess=5 < 20 -> praise heals scar!
        self._set_raw_stress_state(level=20.0, hurt=35.0, scar=30.0, scar_peak=30.0)
        self.engine.handle("con giỏi lắm")
        st_a = self.engine.get_stress_state()
        self.assertLess(float(st_a["scar"]), 30.0)
        self.assertGreaterEqual(float(st_a["hurt"]), float(st_a["scar"]))

        # Case B: scar=30, hurt=55 -> excess=25 >= 20 -> praise does NOT heal scar!
        self._set_raw_stress_state(level=20.0, hurt=55.0, scar=30.0, scar_peak=30.0)
        self.engine.handle("con giỏi lắm")
        st_b = self.engine.get_stress_state()
        self.assertAlmostEqual(float(st_b["scar"]), 30.0, places=4)
        self.assertGreaterEqual(float(st_b["hurt"]), float(st_b["scar"]))

    def test_6_praise_ratio_repeat_decay_5x_and_soothe_expiry(self) -> None:
        """Test 6: insult->immediate praise (low ratio) vs faded hurt (high ratio), 5x repeat decay, soothe expiry."""
        # Insult (+15 hurt/stress), praise right away -> praise_str=20, hurt=15 -> ratio=20/35=0.571 < 0.6
        self.engine.handle("mày ngu thế")
        self.engine.handle("mày ngu thế")  # hurt=30, stress=30 -> ratio = 20/50 = 0.4 < 0.6
        r_low = self.engine.handle("con giỏi lắm")
        self.assertIn(r_low.text, vitality.LOW_RATIO_PRAISE_REPLIES)
        st_low = self.engine.get_stress_state()
        self.assertGreater(float(st_low["soothe_mult"]), 1.0)
        # Instant drop <= PRAISE_INSTANT_MAX
        self.assertGreater(float(st_low["level"]), 30.0 - vitality.PRAISE_INSTANT_MAX)

        # Wait 10 minutes so hurt decays near 0 -> praise gets high ratio >= 0.6 -> happy reply + stronger soothe
        self.wall_clock.advance(700.0)
        self._set_raw_stress_state(level=35.0, hurt=1.0, scar=0.0, scar_peak=0.0)
        r_high = self.engine.handle("con giỏi lắm")
        self.assertIn(r_high.text, vitality.HAPPY_REPLIES)
        st_high = self.engine.get_stress_state()
        strong_mult = float(st_high["soothe_mult"])
        strong_until = float(st_high["soothe_until_ts"])
        self.assertGreater(strong_mult, float(st_low["soothe_mult"]))

        # Repeat praise 5 times within window -> praise_strength halves each time; weaker soothe does NOT overwrite active stronger soothe
        strengths: list[float] = []
        self._set_raw_stress_state(level=40.0, hurt=5.0, scar=0.0, scar_peak=0.0)
        with self.conn:
            self.conn.execute("DELETE FROM praise_timestamps")
        for _ in range(5):
            res = vitality.apply_praise_event(self.conn, self.wall_clock(), 1.0, local_tz=TZ_PLUS7)
            strengths.append(float(res["praise_strength"]))
            self.wall_clock.advance(1.0)
        for idx in range(4):
            self.assertAlmostEqual(strengths[idx + 1], strengths[idx] * 0.5, places=4)

        # Verify soothe accelerates decay while active, then returns to 1x after soothe_until_ts
        t_soothe_start = self.wall_clock()
        self._set_raw_stress_state(
            level=60.0,
            hurt=40.0,
            scar=0.0,
            scar_peak=0.0,
            soothe_mult=3.0,
            soothe_until_ts=t_soothe_start + 120.0,
        )
        # Weaker soothe (hurt=40 -> ratio < 1 -> new_mult < 3.0) must NOT overwrite active 3.0x / 120s
        res_weak = vitality.apply_praise_event(self.conn, self.wall_clock(), 1.0, local_tz=TZ_PLUS7)
        self.assertAlmostEqual(float(res_weak["soothe_mult"]), 3.0, places=4)
        self.assertAlmostEqual(float(res_weak["soothe_until_ts"]), t_soothe_start + 120.0, places=4)

        level_before = float(res_weak["level"])
        # 1 minute inside 3x soothe -> -6.0 points (instead of -2.0)
        self.wall_clock.advance(60.0)
        level_fast = self.engine.get_stress()
        self.assertAlmostEqual(level_before - level_fast, 6.0, places=3)

        # Advance 120s more (60s inside remaining soothe -> -6.0, 60s normal 1x -> -2.0; total -8.0)
        self.wall_clock.advance(120.0)
        level_after_expire = self.engine.get_stress()
        self.assertAlmostEqual(level_fast - level_after_expire, 8.0, places=3)

    def test_7_scar_increases_eff_sensitivity_capped_at_150(self) -> None:
        """Test 7: scar=60 increases stress/hurt gain vs scar=0, and eff_sensitivity caps at 150."""
        self.assertAlmostEqual(vitality.compute_eff_sensitivity(90.0, 80.0), 150.0, places=4)

        self._set_raw_stress_state(level=0.0, hurt=0.0, scar=0.0, scar_peak=0.0)
        self.engine.handle("mày ngu thế")
        delta_no_scar = self.engine.get_stress()

        self._set_raw_stress_state(level=0.0, hurt=60.0, scar=60.0, scar_peak=60.0)
        self.engine.handle("mày ngu thế")
        delta_high_scar = self.engine.get_stress()
        self.assertGreater(delta_high_scar, delta_no_scar)

        # At sensitivity=90 and scar=80: raw=162, capped at 150 -> delta = 15 * 150/50 = 45.0
        with self.conn:
            self.conn.execute("UPDATE pet_traits SET sensitivity = 90.0 WHERE id = 1")
        self._set_raw_stress_state(level=0.0, hurt=80.0, scar=80.0, scar_peak=80.0)
        self.engine.handle("mày ngu thế")
        self.assertAlmostEqual(self.engine.get_stress(), 45.0, places=4)

    def test_8_midnight_clean_day_same_day_insult_and_backward_clock(self) -> None:
        """Test 8 + Rev 3 & 4: clean day healing crosses 2nd midnight, same-day sync doesn't heal/rewind, backward clock safe."""
        t_morning = datetime.datetime(2026, 12, 17, 9, 0, 0, tzinfo=TZ_PLUS7).timestamp()
        t_evening = datetime.datetime(2026, 12, 17, 22, 0, 0, tzinfo=TZ_PLUS7).timestamp()
        t_day2 = datetime.datetime(2026, 12, 18, 0, 5, 0, tzinfo=TZ_PLUS7).timestamp()
        t_day3 = datetime.datetime(2026, 12, 19, 0, 5, 0, tzinfo=TZ_PLUS7).timestamp()

        self.wall_clock.set(t_morning)
        self._set_raw_stress_state(level=10.0, hurt=20.0, scar=20.0, scar_peak=40.0, updated_ts=t_morning)
        self.engine.handle("mày ngu thế")  # Insulted on 2026-12-17
        st_morn = self.engine.get_stress_state()
        self.assertEqual(st_morn["last_scar_day"], "2026-12-17")

        # Revision 4: sync same day evening -> clean_days = 0, scar unchanged, last_scar_day NOT rewound
        self.wall_clock.set(t_evening)
        st_eve = self.engine.get_stress_state()
        self.assertAlmostEqual(float(st_eve["scar"]), float(st_morn["scar"]), places=4)
        self.assertEqual(st_eve["last_scar_day"], "2026-12-17")

        # Cross first midnight (2026-12-18 00:05): 2026-12-17 had an insult -> 0 clean days
        self.wall_clock.set(t_day2)
        self.assertAlmostEqual(self.engine.get_scar(), float(st_morn["scar"]), places=4)

        # Cross second midnight (2026-12-19 00:05): full clean day 2026-12-18 passed -> -1.0 scar
        self.wall_clock.set(t_day3)
        self.assertAlmostEqual(self.engine.get_scar(), float(st_morn["scar"]) - 1.0, places=4)

        # Backward clock: scar, hurt, level unchanged; future praise_timestamps ignored & preserved
        scar_before_back = self.engine.get_scar()
        hurt_before_back = self.engine.get_hurt()
        stress_before_back = self.engine.get_stress()

        queries.add_praise_timestamp(self.conn, t_day3)
        self.wall_clock.set(t_day3 - 3600.0)
        st_back = self.engine.get_stress_state()
        self.assertAlmostEqual(float(st_back["scar"]), scar_before_back, places=4)
        self.assertAlmostEqual(float(st_back["hurt"]), hurt_before_back, places=4)
        self.assertAlmostEqual(float(st_back["level"]), stress_before_back, places=4)

        # Praise now (while t_day3 is in the future relative to wall_clock) -> future ts NOT counted & NOT deleted
        res_praise = vitality.apply_praise_event(self.conn, self.wall_clock(), 1.0, local_tz=TZ_PLUS7)
        self.assertEqual(int(res_praise["repeat_count"]), 1)
        future_cnt = self.conn.execute(
            "SELECT COUNT(*) FROM praise_timestamps WHERE ts > ?",
            (self.wall_clock(),),
        ).fetchone()[0]
        self.assertEqual(future_cnt, 1)

    def test_9_reopen_persistence_migrate_v7_to_v8_and_permanent_scar(self) -> None:
        """Test 9: insult->reopen->low ratio, offline hurt decay, v7->v8 backup/migration, SCAR_FLOOR_RATIO=1.0."""
        self.engine.handle("mày ngu thế")
        self.engine.handle("mày ngu thế")  # hurt=30 -> immediate praise ratio < 0.6
        self.conn.close()

        # Reopen after 1 minute -> hurt still high (~23.36), ratio still < 0.6 (20 / (23.36 + 20) = 0.461)
        self.wall_clock.advance(60.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir, wall_clock=self.wall_clock)
        reopened = Engine(
            self.conn,
            clock=self.mono_clock,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
            local_tz=TZ_PLUS7,
        )
        self.assertLess(reopened.get_hurt(), 30.0)
        r_praise = reopened.handle("con giỏi lắm")
        self.assertIn(r_praise.text, vitality.LOW_RATIO_PRAISE_REPLIES)

        # Permanent scar when SCAR_FLOOR_RATIO = 1.0
        orig_ratio = vitality.SCAR_FLOOR_RATIO
        try:
            vitality.SCAR_FLOOR_RATIO = 1.0
            queries.update_stress_state(
                self.conn,
                level=10.0,
                updated_ts=self.wall_clock(),
                hurt=20.0,
                scar=20.0,
                scar_peak=20.0,
                soothe_mult=1.0,
                soothe_until_ts=0.0,
                safe_streak=0,
                last_care_ts=0.0,
                last_scar_day="",
            )
            reopened.handle("con giỏi lắm")
            self.wall_clock.advance(86400.0 * 3)
            self.assertAlmostEqual(reopened.get_scar(), 20.0, places=4)
        finally:
            vitality.SCAR_FLOOR_RATIO = orig_ratio

        # Real v7 -> v8 migration with backup and preserved data
        v7_path = self.tmp_path / "old_v7.db"
        v7_backup = self.tmp_path / "v7_backups"
        v7_conn = db.connect(v7_path)
        try:
            v7_conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
            for mig_name in (
                "002_phrase_unique.sql",
                "003_phrase_rejected.sql",
                "004_rules_will.sql",
                "005_reply_links.sql",
                "006_traits_energy.sql",
                "007_stress.sql",
            ):
                v7_conn.executescript((db.MIGRATIONS_DIR / mig_name).read_text(encoding="utf-8"))
            self.assertEqual(db.get_schema_version(v7_conn), 7)

            concepts.teach(v7_conn, "mèo", "động vật")
            language.learn_sentence(v7_conn, "con chào ba")
            queries.init_stress_if_missing(v7_conn, level=42.5, updated_ts=self.wall_clock())

            new_ver = db.init_schema(v7_conn, backup_dir=v7_backup, wall_clock=self.wall_clock)
            self.assertEqual(new_ver, db.get_latest_schema_version())
            self.assertEqual(len(list(v7_backup.glob("old_v7.db.bak-v7-*"))), 1)
            self.assertEqual(concepts.ask_what_is(v7_conn, "mèo"), [("động vật", 1)])

            row = queries.get_stress_row(v7_conn)
            self.assertAlmostEqual(float(row["level"]), 42.5, places=4)
            self.assertAlmostEqual(float(row["hurt"]), 0.0, places=4)
            self.assertAlmostEqual(float(row["scar"]), 0.0, places=4)
            self.assertAlmostEqual(float(row["soothe_mult"]), 1.0, places=4)
        finally:
            v7_conn.close()

    def test_10_backward_clock_preserves_remaining_soothe_duration(self) -> None:
        """Clock rewind shifts soothe_until_ts to keep only remaining duration; dead STRESS_BASE_DECREASE removed."""
        self.assertFalse(hasattr(vitality, "STRESS_BASE_DECREASE"))

        t0 = self.wall_clock()
        self._set_raw_stress_state(
            level=60.0,
            hurt=0.0,
            scar=0.0,
            scar_peak=0.0,
            soothe_mult=3.0,
            soothe_until_ts=t0 + 120.0,
            updated_ts=t0,
        )

        # Clock jumps backward 1 hour -> remaining soothe duration must stay 120s (not 3720s)
        t_back = t0 - 3600.0
        self.wall_clock.set(t_back)
        st = self.engine.get_stress_state()
        self.assertAlmostEqual(float(st["level"]), 60.0, places=4)
        self.assertAlmostEqual(float(st["soothe_mult"]), 3.0, places=4)
        self.assertAlmostEqual(float(st["soothe_until_ts"]), t_back + 120.0, places=4)

        # Advance 180s: 120s at 3x (-12.0) + 60s at 1x (-2.0) -> total -14.0 -> 46.0
        self.wall_clock.advance(180.0)
        st_after = self.engine.get_stress_state()
        self.assertAlmostEqual(float(st_after["level"]), 46.0, places=3)
        self.assertAlmostEqual(float(st_after["soothe_mult"]), 1.0, places=4)


if __name__ == "__main__":
    unittest.main()
