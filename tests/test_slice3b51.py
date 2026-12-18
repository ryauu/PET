"""Unit tests for Slice 3b.5.1 (knowledge cooldown cap & Q5 mixed insult scaling)."""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import vitality
from storage import db, queries


class _FakeClock:
    def __init__(self, initial: float = 1_700_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSlice3b51(unittest.TestCase):
    """Tests for shared knowledge_praised cooldown + hard cap and 0.6x mixed insult handling."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.backup_dir = self.tmp_path / "backups"

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _make_engine(self, name: str = "db.sqlite", seed: int = 42) -> tuple[Engine, _FakeClock, _FakeClock, object]:
        wall = _FakeClock()
        mono = _FakeClock(100.0)
        conn = db.connect(self.tmp_path / name)
        db.init_schema(
            conn,
            backup_dir=self.backup_dir,
            wall_clock=wall,
            rng=random.Random(seed),
        )
        engine = Engine(conn, clock=mono, wall_clock=wall, backup_dir=self.backup_dir)
        return engine, wall, mono, conn

    def test_1_knowledge_cooldown_shared_across_three_hooks_and_variants(self) -> None:
        """ask_meaning, ask_know, ask_instances share one cooldown key per concept over 600s."""
        engine, _wall, mono, conn = self._make_engine("t1.db")
        try:
            engine.handle("mèo con là mèo")
            engine.handle("mèo là động vật")
            engine.handle("chó là bạn")
            queries.update_positive_emotions(
                conn, vui=0.0, to_mo=0.0, hanh_dien=0.0, phan_khich=0.0,
                updated_ts=engine.wall_clock(), last_ask_word_ts=None,
            )

            # Query same concept 'mèo' via all 3 hooks + accentless variant within < 600s
            engine.handle("mèo là gì?")
            engine.handle("con biết mèo không?")
            engine.handle("có gì là mèo?")
            engine.handle("Meo là gì?")

            # Only ONE +20.0 gain should be recorded for 'mèo'
            self.assertAlmostEqual(
                float(engine.get_emotion_state()["hanh_dien"]),
                vitality.POSITIVE_HANH_DIEN_KNOWLEDGE_GAIN,
                places=4,
            )

            # Different concept 'chó' gets its own +20.0 separately inside 600s
            engine.handle("chó là gì?")
            self.assertAlmostEqual(
                float(engine.get_emotion_state()["hanh_dien"]),
                2.0 * vitality.POSITIVE_HANH_DIEN_KNOWLEDGE_GAIN,
                places=4,
            )

            # After 600s expires, querying 'mèo' rewards again
            mono.advance(vitality.POSITIVE_HANH_DIEN_KNOWLEDGE_GAP_SEC)
            engine.handle("có gì là mèo?")
            self.assertAlmostEqual(
                float(engine.get_emotion_state()["hanh_dien"]),
                3.0 * vitality.POSITIVE_HANH_DIEN_KNOWLEDGE_GAIN,
                places=4,
            )
        finally:
            conn.close()

    def test_2_knowledge_praised_enforces_hard_cap_and_prunes_expired(self) -> None:
        """knowledge_praised never grows past KNOWLEDGE_PRAISED_MAX_ENTRIES and prunes after 600s."""
        engine, _wall, mono, conn = self._make_engine("t2.db")
        try:
            total = vitality.KNOWLEDGE_PRAISED_MAX_ENTRIES + 40
            for i in range(total):
                engine._maybe_reward_knowledge(f"khai_niem_{i}")
            self.assertEqual(len(engine.knowledge_praised), vitality.KNOWLEDGE_PRAISED_MAX_ENTRIES)

            mono.advance(vitality.POSITIVE_HANH_DIEN_KNOWLEDGE_GAP_SEC)
            engine._maybe_reward_knowledge("khai_niem_moi")
            self.assertEqual(len(engine.knowledge_praised), 1)
        finally:
            conn.close()

    def test_3_mixed_insult_praise_scales_stress_hurt_scar_by_0_6_for_all_ratios(self) -> None:
        """Q5: mixed insult+praise (neg<pos, neg==pos, neg>pos) scales stress/hurt/scar by 0.6 and voids praise."""
        cases = (
            ("neg_lt_pos", "mày ngu", "mày ngu, con giỏi lắm con giỏi lắm"),
            ("neg_eq_pos", "mày ngu", "mày ngu, con giỏi lắm"),
            ("neg_gt_pos", "mày ngu, mày ngu", "mày ngu, mày ngu, con giỏi lắm"),
        )
        for idx, (_label, pure_msg, mixed_msg) in enumerate(cases):
            e_pure, _wp, _mp, c_pure = self._make_engine(f"pure_{idx}.db", seed=77)
            e_mix, _wm, _mm, c_mix = self._make_engine(f"mix_{idx}.db", seed=77)
            try:
                for eng, conn in ((e_pure, c_pure), (e_mix, c_mix)):
                    eng.handle("ngu là xúc phạm")
                    eng.handle("giỏi là khen")
                    # Seed identical pre-existing positives & safe_streak=2 to test 0.25 damping + startle scar
                    queries.update_positive_emotions(
                        conn, vui=80.0, to_mo=0.0, hanh_dien=0.0, phan_khich=80.0,
                        updated_ts=eng.wall_clock(), last_ask_word_ts=None,
                    )
                    queries.update_stress_state(
                        conn, level=0.0, updated_ts=eng.wall_clock(), hurt=0.0, scar=0.0,
                        scar_peak=0.0, soothe_mult=1.0, soothe_until_ts=0.0,
                        safe_streak=2, last_care_ts=0.0, last_scar_day="2026-12-18",
                    )

                e_pure.handle(pure_msg)
                r_mix = e_mix.handle(mixed_msg)

                st_pure = e_pure.get_emotion_state()
                st_mix = e_mix.get_emotion_state()
                raw_mix_stress = queries.get_stress_row(c_mix)

                # Stress, hurt, and startle scar all equal 0.6x pure insult
                self.assertAlmostEqual(
                    float(st_mix["stress"]),
                    vitality.MIXED_INSULT_FACTOR * float(st_pure["stress"]),
                    places=5,
                )
                self.assertAlmostEqual(
                    float(st_mix["hurt"]),
                    vitality.MIXED_INSULT_FACTOR * float(st_pure["hurt"]),
                    places=5,
                )
                self.assertAlmostEqual(
                    float(st_mix["scar"]),
                    vitality.MIXED_INSULT_FACTOR * float(st_pure["scar"]),
                    places=5,
                )

                # Praise portion completely voided: no soothe, no praise timestamp, safe_streak reset
                self.assertEqual(float(raw_mix_stress["soothe_mult"]), 1.0)
                self.assertEqual(int(raw_mix_stress["safe_streak"]), 0)
                self.assertEqual(
                    c_mix.execute("SELECT COUNT(*) FROM praise_timestamps").fetchone()[0],
                    0,
                )
                # Insult damping 0.25 still applied, zero positive gain added
                self.assertAlmostEqual(float(st_mix["vui"]), 20.0, places=5)
                self.assertAlmostEqual(float(st_mix["phan_khich"]), 20.0, places=5)

                # Reply comes strictly from insult branch, never praise replies
                all_stress_msgs = {m for msgs in vitality.STRESS_REPLIES.values() for m in msgs}
                self.assertIn(r_mix.text, all_stress_msgs)
                self.assertNotIn(r_mix.text, vitality.HAPPY_REPLIES)
                self.assertNotIn(r_mix.text, vitality.LOW_RATIO_PRAISE_REPLIES)
            finally:
                c_pure.close()
                c_mix.close()

        # Also check threshold-crossing scar path (old_hurt = 55 -> crosses HURT_SCAR_THRESHOLD = 60)
        e_tp, _, _, c_tp = self._make_engine("thresh_pure.db", seed=99)
        e_tm, _, _, c_tm = self._make_engine("thresh_mix.db", seed=99)
        try:
            for eng, conn in ((e_tp, c_tp), (e_tm, c_tm)):
                eng.handle("ngu là xúc phạm")
                eng.handle("giỏi là khen")
                queries.update_stress_state(
                    conn, level=20.0, updated_ts=eng.wall_clock(), hurt=55.0, scar=0.0,
                    scar_peak=0.0, soothe_mult=1.0, soothe_until_ts=0.0,
                    safe_streak=0, last_care_ts=0.0, last_scar_day="2026-12-18",
                )
            e_tp.handle("mày ngu")
            e_tm.handle("mày ngu, con giỏi lắm")
            self.assertAlmostEqual(
                float(e_tm.get_emotion_state()["scar"]),
                vitality.MIXED_INSULT_FACTOR * float(e_tp.get_emotion_state()["scar"]),
                places=5,
            )
        finally:
            c_tp.close()
            c_tm.close()

    def test_4_pure_insult_pure_praise_and_ambiguous_mixed_insult_unchanged(self) -> None:
        """Pure insult (1.0x), pure praise, and insult + ambiguous praise (1.0x) behave cleanly."""
        e_pure, _, _, c_pure = self._make_engine("pure_only.db", seed=55)
        e_ambig, _, _, c_ambig = self._make_engine("ambig_mix.db", seed=55)
        e_praise, _, _, c_praise = self._make_engine("praise_only.db", seed=55)
        try:
            for eng in (e_pure, e_ambig, e_praise):
                eng.handle("ngu là xúc phạm")
                eng.handle("giỏi là khen")

            # Insult + ambiguous 'mày giỏi quá' (pos == 0) remains full 1.0x insult
            e_pure.handle("mày ngu thế")
            e_ambig.handle("mày ngu, mày giỏi quá")
            self.assertAlmostEqual(
                float(e_ambig.get_emotion_state()["stress"]),
                float(e_pure.get_emotion_state()["stress"]),
                places=5,
            )

            # Pure praise still reduces stress, adds soothe and vui, and replies cheerfully
            queries.update_stress_state(
                c_praise, level=60.0, updated_ts=e_praise.wall_clock(), hurt=10.0, scar=0.0,
                scar_peak=0.0, soothe_mult=1.0, soothe_until_ts=0.0,
                safe_streak=0, last_care_ts=0.0, last_scar_day="2026-12-18",
            )
            r_pr = e_praise.handle("con giỏi lắm")
            self.assertIn(r_pr.text, vitality.HAPPY_REPLIES)
            self.assertLess(float(e_praise.get_emotion_state()["stress"]), 60.0)
            self.assertGreater(float(e_praise.get_emotion_state()["vui"]), 0.0)
        finally:
            c_pure.close()
            c_ambig.close()
            c_praise.close()


if __name__ == "__main__":
    unittest.main()
