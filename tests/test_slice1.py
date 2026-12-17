"""Unit tests for Slice 1 (memory kernel) of my_pet."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

import cli
from core import text_norm
from mind import concepts
from storage import db, queries


class TestSlice1(unittest.TestCase):
    """Verification tests (T1-T10) for Slice 1 using temporary SQLite databases."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_mind.db"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn)

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def _teach_sentence(self, sentence: str) -> None:
        parsed = text_norm.parse_teach(sentence)
        self.assertIsNotNone(parsed, f"Failed to parse teach sentence: {sentence!r}")
        a_text, b_text = parsed
        concepts.teach(self.conn, a_text, b_text)

    def test_t1_teach_and_ask_chain(self) -> None:
        """T1: Teach 'mèo là động vật', 'động vật là sinh vật' -> ask 'mèo là gì'."""
        self._teach_sentence("mèo là động vật")
        self._teach_sentence("động vật là sinh vật")

        subject = text_norm.parse_ask("mèo là gì")
        self.assertEqual(subject, "mèo")
        result = concepts.ask_what_is(self.conn, subject)
        self.assertEqual(result, [("động vật", 1), ("sinh vật", 2)])

        # Reverse query also works
        descendants = concepts.ask_instances(self.conn, "sinh vật")
        self.assertEqual(descendants, [("động vật", 1), ("mèo", 2)])

    def test_t2_persistence_after_reconnect(self) -> None:
        """T2: Close connection and reopen same DB file -> still remembers T1."""
        self._teach_sentence("mèo là động vật")
        self._teach_sentence("động vật là sinh vật")

        self.conn.close()
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn)

        result = concepts.ask_what_is(self.conn, "mèo")
        self.assertEqual(result, [("động vật", 1), ("sinh vật", 2)])

    def test_t3_accent_case_insensitive_and_dedup(self) -> None:
        """T3: Ask 'Meo là gì' returns T1; 'Mèo' and 'meo' share one concept."""
        self._teach_sentence("mèo là động vật")
        self._teach_sentence("động vật là sinh vật")

        subject = text_norm.parse_ask("Meo là gì")
        self.assertEqual(subject, "Meo")
        self.assertEqual(
            concepts.ask_what_is(self.conn, subject),
            [("động vật", 1), ("sinh vật", 2)],
        )

        # Teach with different casing -> same accented norm_key; missing accents -> separate concept
        count_before = queries.count_concepts(self.conn)
        concepts.teach(self.conn, "Mèo", "thú cưng")
        concepts.teach(self.conn, "meo", "bạn")
        count_after_new_targets = queries.count_concepts(self.conn)

        # 3 new concepts added ('thú cưng', 'bạn', and accentless 'meo'); 'Mèo' merged into 'mèo'
        self.assertEqual(count_after_new_targets, count_before + 3)
        meo_acc = queries.get_concept_by_norm_key(self.conn, "mèo")
        self.assertIsNotNone(meo_acc)
        self.assertEqual(meo_acc["display"], "mèo")
        self.assertEqual(meo_acc["times_taught"], 2)

        meo_no_acc = queries.get_concept_by_norm_key(self.conn, "meo")
        self.assertIsNotNone(meo_no_acc)
        self.assertEqual(meo_no_acc["display"], "meo")
        self.assertEqual(meo_no_acc["times_taught"], 1)

    def test_t4_duplicate_teach_no_unique_error(self) -> None:
        """T4: Teaching the exact same fact twice increments times_taught without UNIQUE errors."""
        self._teach_sentence("mèo là động vật")
        self._teach_sentence("mèo là động vật")

        self.assertEqual(queries.count_concepts(self.conn), 2)

        meo_row = queries.get_concept_by_key(self.conn, "meo")
        dv_row = queries.get_concept_by_key(self.conn, "dong vat")
        self.assertIsNotNone(meo_row)
        self.assertIsNotNone(dv_row)
        self.assertEqual(meo_row["times_taught"], 2)
        self.assertEqual(dv_row["times_taught"], 2)

        link_row = queries.get_link(self.conn, meo_row["id"], dv_row["id"], "is_a")
        self.assertIsNotNone(link_row)
        self.assertEqual(link_row["times_taught"], 2)
        self.assertGreater(link_row["confidence"], 0.5)

    def test_t5_cycle_terminates_without_infinite_loop(self) -> None:
        """T5: Teaching 'a là b' and 'b là a' terminates cleanly without infinite recursion."""
        self._teach_sentence("a là b")
        self._teach_sentence("b là a")

        ancestors = concepts.ask_what_is(self.conn, "a")
        self.assertEqual(ancestors, [("b", 1)])

        descendants = concepts.ask_instances(self.conn, "a")
        self.assertEqual(descendants, [("b", 1)])

    def test_t6_unknown_idempotent_init_and_pragmas(self) -> None:
        """T6: Unknown concept returns [], init_schema is idempotent, and PRAGMAs are set."""
        self.assertEqual(concepts.ask_what_is(self.conn, "rồng lửa"), [])
        self.assertEqual(concepts.ask_instances(self.conn, "rồng lửa"), [])

        # Check PRAGMAs
        fk = self.conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        jm = str(self.conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
        self.assertEqual(fk, 1)
        self.assertEqual(jm, "wal")

        # Seed a concept and verify init_schema twice preserves data & vital_state
        self._teach_sentence("cá là động vật")
        v1 = db.init_schema(self.conn)
        v2 = db.init_schema(self.conn)
        self.assertGreaterEqual(v1, 1)
        self.assertEqual(v1, v2)
        self.assertEqual(db.get_schema_version(self.conn), v2)
        self.assertEqual(concepts.ask_what_is(self.conn, "cá"), [("động vật", 1)])

        vital_count = self.conn.execute("SELECT COUNT(*) FROM vital_state").fetchone()[0]
        self.assertEqual(vital_count, 1)

        # Verify memories + FTS5 triggers sync properly
        with self.conn:
            self.conn.execute(
                "INSERT INTO memories (source, content, search_text) VALUES (?, ?, ?)",
                ("user", "Mèo thích nắng", text_norm.make_key("Mèo thích nắng")),
            )
        fts_hits = self.conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH ?",
            ("nang",),
        ).fetchall()
        self.assertEqual(len(fts_hits), 1)

        with self.conn:
            self.conn.execute("DELETE FROM memories WHERE id = ?", (fts_hits[0]["rowid"],))
        fts_after_delete = self.conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH ?",
            ("nang",),
        ).fetchall()
        self.assertEqual(len(fts_after_delete), 0)

    def test_t7_fts5_triggers_insert_update_delete(self) -> None:
        """T7: Verify memories_fts insert, update, and delete triggers stay in sync."""
        search_text = text_norm.make_key("Con mèo thích ăn cá")
        self.assertEqual(search_text, "con meo thich an ca")

        with self.conn:
            cursor = self.conn.execute(
                "INSERT INTO memories (source, content, search_text) VALUES (?, ?, ?)",
                ("user", "Con mèo thích ăn cá", search_text),
            )
            row_id = cursor.lastrowid

        rows = self.conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH 'meo'"
        ).fetchall()
        self.assertEqual(len(rows), 1)

        with self.conn:
            self.conn.execute(
                "UPDATE memories SET search_text = ? WHERE id = ?",
                ("con cho thich an xuong", row_id),
            )

        rows_meo_after_update = self.conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH 'meo'"
        ).fetchall()
        rows_cho_after_update = self.conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH 'cho'"
        ).fetchall()
        self.assertEqual(len(rows_meo_after_update), 0)
        self.assertEqual(len(rows_cho_after_update), 1)

        with self.conn:
            self.conn.execute("DELETE FROM memories WHERE id = ?", (row_id,))

        rows_cho_after_delete = self.conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH 'cho'"
        ).fetchall()
        self.assertEqual(len(rows_cho_after_delete), 0)

    def test_t8_cycle_outputs_exclude_self(self) -> None:
        """T8: Teach 'a là b', 'b là a' and verify neither result contains itself."""
        self._teach_sentence("a là b")
        self._teach_sentence("b là a")

        res_a = concepts.ask_what_is(self.conn, "a")
        res_b = concepts.ask_what_is(self.conn, "b")
        print(f"\n[T8] ask_what_is('a') = {res_a}")
        print(f"[T8] ask_what_is('b') = {res_b}")

        self.assertNotIn("a", [name for name, _ in res_a])
        self.assertNotIn("b", [name for name, _ in res_b])
        self.assertEqual(res_a, [("b", 1)])
        self.assertEqual(res_b, [("a", 1)])

    def test_t9_self_link_rejected_in_mind_cli_and_schema(self) -> None:
        """T9: Self-referencing 'a là a' is rejected softly in mind/CLI and blocked by SQL CHECK."""
        with self.assertRaises(ValueError):
            concepts.teach(self.conn, "a", "a")

        link_count = self.conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0]
        self.assertEqual(link_count, 0)

        reply, should_exit = cli.handle_line(self.conn, "a là a")
        self.assertFalse(should_exit)
        self.assertIn("Không thể nhớ", reply)
        link_count_after_cli = self.conn.execute(
            "SELECT COUNT(*) FROM concept_links"
        ).fetchone()[0]
        self.assertEqual(link_count_after_cli, 0)

        a_id = queries.upsert_concept(self.conn, "a", "a")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.conn.execute(
                    "INSERT INTO concept_links (src_id, dst_id, relation) VALUES (?, ?, 'is_a')",
                    (a_id, a_id),
                )

    def test_t10_cascade_delete_concept_links(self) -> None:
        """T10: Deleting a concept directly via SQL cascades to concept_links."""
        self._teach_sentence("mèo là động vật")
        links_before = self.conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0]
        self.assertEqual(links_before, 1)

        with self.conn:
            self.conn.execute("DELETE FROM concepts WHERE key = 'meo'")

        links_after = self.conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0]
        self.assertEqual(links_after, 0)


if __name__ == "__main__":
    unittest.main()
