"""Unit tests for Slice 3b.2.4: multi-meaning parent attribution, PA-2 valence, /khen|/chui override, /quen A là B."""

from __future__ import annotations

import datetime
import re
import unittest
from pathlib import Path

from core import router
from core.engine import Engine
from mind import concepts, emotion, vitality
from storage import db, queries

PROJECT_DIR = Path(__file__).resolve().parent.parent
_TZ_VN = datetime.timezone(datetime.timedelta(hours=7))


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


class TestSlice3b24(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = _FakeClock(1000.0)
        self.wall = _FakeClock(1_780_000_000.0)
        self.conn = db.connect(":memory:")
        db.init_schema(self.conn, wall_clock=self.wall, local_tz=_TZ_VN)
        self.engine = Engine(self.conn, clock=self.clock, wall_clock=self.wall, local_tz=_TZ_VN, debug=False)

    def tearDown(self) -> None:
        self.conn.close()

    def _rest(self) -> None:
        queries.update_study_energy(self.conn, level=100.0, tired=0, updated_ts=self.wall())

    def test_1_multi_meaning_depth2_parent_attribution_linear_diamond_cycle(self) -> None:
        """Depth-2 ancestors attach to their true parents; linear chain stays unchanged; diamond/cycle terminate."""
        self.engine.handle("ốm là bệnh")
        self.engine.handle("ốm là gầy")
        self.engine.handle("bệnh là trạng thái xấu")
        self.engine.handle("gầy là hình dáng")

        ans = self.engine.handle("ốm là gì?").text
        self.assertEqual(ans, "Ốm có thể là bệnh (là trạng thái xấu), hoặc gầy (là hình dáng) ạ.")
        self.assertNotIn("bệnh là hình dáng", ans)

        # Single unbranched linear chain keeps exact legacy phrasing
        self._rest()
        self.engine.handle("mèo là động vật")
        self.engine.handle("động vật là sinh vật")
        self.assertEqual(self.engine.handle("mèo là gì?").text, "Mèo là động vật, mà động vật là sinh vật ạ.")
        self.assertEqual(
            self.engine.handle("con biết mèo không?").text,
            "Dạ biết, mèo là động vật, mà động vật là sinh vật ạ.",
        )

        # Diamond graph: A -> B -> D, A -> C -> D (no infinite loop, both parents keep D)
        self._rest()
        self.engine.handle("cam là trái cây")
        self.engine.handle("cam là màu sắc")
        self.engine.handle("trái cây là thứ tự nhiên")
        self.engine.handle("màu sắc là thứ tự nhiên")
        diamond_ans = self.engine.handle("cam là gì?").text
        self.assertEqual(
            diamond_ans,
            "Cam có thể là màu sắc (là thứ tự nhiên), hoặc trái cây (là thứ tự nhiên) ạ.",
        )

        # Cycle graph: p -> q -> p and p -> r (terminates cleanly)
        self._rest()
        self.engine.handle("p là q")
        self.engine.handle("q là p")
        self.engine.handle("p là r")
        cycle_ans = self.engine.handle("p là gì?").text
        self.assertEqual(cycle_ans, "P có thể là q, hoặc r ạ.")

    def test_2_target_keys_accentless_and_pa2_ambiguous_valence(self) -> None:
        """get_outgoing_link_target_keys returns accentless keys; plain 'A là B' with +/- links becomes 0.0."""
        self.engine.handle("điên là khen")
        row1 = queries.get_concept_by_norm_key(self.conn, "điên")
        self.assertIsNotNone(row1)
        self.assertEqual(float(row1["valence"]), vitality.VALENCE_POSITIVE)

        keys_after_first = queries.get_outgoing_link_target_keys(self.conn, int(row1["id"]), relation="is_a")
        self.assertEqual(keys_after_first, {"khen"})

        reply = self.engine.handle("điên là xúc phạm")
        row2 = queries.get_concept_by_norm_key(self.conn, "điên")
        self.assertEqual(float(row2["valence"]), 0.0)

        keys_after_second = queries.get_outgoing_link_target_keys(self.conn, int(row2["id"]), relation="is_a")
        self.assertEqual(keys_after_second, {"khen", "xuc pham"})
        self.assertNotIn("xúc phạm", keys_after_second)
        self.assertTrue(keys_after_second & vitality.POSITIVE_VALENCE_KEYS)
        self.assertTrue(keys_after_second & vitality.NEGATIVE_VALENCE_KEYS)

        self.assertIn("trung tính", reply.text)
        self.assertIn("/quen điên là xúc phạm", reply.text)
        self.assertEqual(emotion.analyze_utterance_detailed(self.conn, "mày điên quá"), (0.0, 0.0, 0))
        self.assertEqual(self.engine.handle("điên là gì?").text, "Điên có thể là khen, hoặc xúc phạm ạ.")

    def test_3_explicit_khen_chui_and_button_misclick_override_and_clean_opposite_links(self) -> None:
        """/khen, /chui (and buttons dispatching them) overwrite valence and remove opposite-valence links only."""
        # Keep an unrelated neutral meaning while misclicking /chui then fixing with /khen
        self.engine.handle("điên là trạng thái")
        self.engine.handle("/chui điên")
        row_neg = queries.get_concept_by_norm_key(self.conn, "điên")
        self.assertEqual(float(row_neg["valence"]), vitality.VALENCE_NEGATIVE)
        self.assertEqual(emotion.analyze_utterance_detailed(self.conn, "mày điên"), (1.0, 0.0, 0))

        # User fixes misclick with /khen (same dispatch path as "Là lời khen" button)
        self.engine.handle("/khen điên")
        row_pos = queries.get_concept_by_norm_key(self.conn, "điên")
        self.assertEqual(float(row_pos["valence"]), vitality.VALENCE_POSITIVE)
        target_keys = queries.get_outgoing_link_target_keys(self.conn, int(row_pos["id"]), relation="is_a")
        self.assertEqual(target_keys, {"khen", "trang thai"})
        self.assertNotIn("xuc pham", target_keys)
        self.assertEqual(emotion.analyze_utterance_detailed(self.conn, "mày điên"), (0.0, 1.0, 0))
        meaning = self.engine.handle("điên là gì?").text
        self.assertIn("khen", meaning)
        self.assertIn("trạng thái", meaning)
        self.assertNotIn("xúc phạm", meaning)

        # Reverse direction: resolve an ambiguous 0.0 concept using /chui
        self._rest()
        self.engine.handle("ghê là khen")
        self.engine.handle("ghê là xúc phạm")
        self.assertEqual(float(queries.get_concept_by_norm_key(self.conn, "ghê")["valence"]), 0.0)
        self.engine.handle("/chui ghê")
        ghe_row = queries.get_concept_by_norm_key(self.conn, "ghê")
        self.assertEqual(float(ghe_row["valence"]), vitality.VALENCE_NEGATIVE)
        self.assertEqual(
            queries.get_outgoing_link_target_keys(self.conn, int(ghe_row["id"]), relation="is_a"),
            {"xuc pham"},
        )
        self.assertEqual(self.engine.handle("ghê là gì?").text, "Ghê là xúc phạm ạ.")

    def test_4_quen_a_la_b_removes_single_link_and_recomputes_valence(self) -> None:
        """'điên là khen' -> 'điên là xúc phạm' -> '/quen điên là xúc phạm' restores +1.0 and keeps only praise."""
        self.assertEqual(router.classify("/quen điên là xúc phạm"), ("forget_link", ("điên", "xúc phạm")))
        self.engine.handle("điên là khen")
        self.engine.handle("điên là xúc phạm")
        self.assertEqual(float(queries.get_concept_by_norm_key(self.conn, "điên")["valence"]), 0.0)

        rep = self.engine.handle("/quen điên là xúc phạm")
        self.assertIn("điên là xúc phạm", rep.text)
        row = queries.get_concept_by_norm_key(self.conn, "điên")
        self.assertEqual(float(row["valence"]), vitality.VALENCE_POSITIVE)
        self.assertEqual(self.engine.handle("điên là gì?").text, "Điên là khen ạ.")
        self.assertEqual(emotion.analyze_utterance_detailed(self.conn, "mày điên"), (0.0, 1.0, 0))

        # Symmetric case: remove the praise link -> valence returns to -1.0
        self._rest()
        self.engine.handle("lạ là khen")
        self.engine.handle("lạ là xúc phạm")
        self.assertEqual(float(queries.get_concept_by_norm_key(self.conn, "lạ")["valence"]), 0.0)
        self.engine.handle("/quen lạ là khen")
        self.assertEqual(float(queries.get_concept_by_norm_key(self.conn, "lạ")["valence"]), vitality.VALENCE_NEGATIVE)

        # Removing the last remaining valenced link resets valence to 0.0
        self.engine.handle("/quen lạ là xúc phạm")
        self.assertEqual(float(queries.get_concept_by_norm_key(self.conn, "lạ")["valence"]), 0.0)
        self.assertEqual(concepts.ask_what_is(self.conn, "lạ"), [])

    def test_5_quen_a_la_b_nonexistent_never_mutates_and_quen_a_unchanged(self) -> None:
        """Missing A, B, or link reports nothing to forget and leaves DB untouched; /quen A clears all."""
        self.engine.handle("điên là khen")
        self.engine.handle("điên là xúc phạm")
        self.engine.handle("mèo là động vật")

        before_links = self.conn.execute("SELECT src_id, dst_id, relation FROM concept_links ORDER BY id").fetchall()
        before_val = float(queries.get_concept_by_norm_key(self.conn, "điên")["valence"])

        for cmd in (
            "/quen khongtontai là khen",
            "/quen điên là khongtontai",
            "/quen điên là mèo",
        ):
            rep = self.engine.handle(cmd)
            self.assertIn("chưa có ghi nhớ", rep.text, msg=cmd)
            after_links = self.conn.execute("SELECT src_id, dst_id, relation FROM concept_links ORDER BY id").fetchall()
            self.assertEqual(after_links, before_links, msg=cmd)
            self.assertEqual(float(queries.get_concept_by_norm_key(self.conn, "điên")["valence"]), before_val)

        # Plain '/quen A' keeps existing behavior: clears all outgoing is_a links and resets valence to 0.0
        self.engine.handle("/quen điên")
        self.assertEqual(concepts.ask_what_is(self.conn, "điên"), [])
        self.assertEqual(float(queries.get_concept_by_norm_key(self.conn, "điên")["valence"]), 0.0)
        self.assertEqual(db.get_schema_version(self.conn), 12)

        # Confirm zero SQL leaked outside storage/
        sql_re = re.compile(r"\b(SELECT\s+|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b|\.execute\(", re.I)
        for rel in ("mind/concepts.py", "core/router.py", "core/engine.py"):
            for line in (PROJECT_DIR / rel).read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("#") or '"""' in line:
                    continue
                self.assertIsNone(sql_re.search(line), msg=f"SQL in {rel}: {line}")


if __name__ == "__main__":
    unittest.main()
