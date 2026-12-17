"""Conversation engine coordinating router, concepts, language, and storage (no SQL)."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core import router
from mind import concepts, language
from storage import db

CORRECTION_TTL_SECONDS = 60.0


@dataclass
class Reply:
    """Response returned by Engine.handle."""

    text: str
    exit: bool = False


class Engine:
    """Single-threaded turn handler for Slice 2."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        clock: Callable[[], float] = time.monotonic,
        backup_dir: Path | str | None = None,
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.backup_dir = backup_dir
        self.last_turn_context: tuple[list[tuple[str, str]], float, str] | None = None

    def handle(self, text: str) -> Reply:
        """Process one input line and return a Reply."""
        if not text or not text.strip():
            return Reply("")

        kind, payload = router.classify(text)

        if kind == "system":
            if payload == "thoát":
                return Reply("Tạm biệt!", exit=True)
            if payload == "sao lưu":
                backup_path = db.backup_db(self.conn, dest_dir=self.backup_dir)
                return Reply(f"Đã sao lưu tại: {backup_path}")

        if kind == "teach_meaning":
            a_text, b_text = payload
            try:
                result = concepts.teach(self.conn, a_text, b_text)
            except ValueError as exc:
                return Reply(f"Không thể nhớ: {exc}")
            return Reply(f"Đã nhớ: {result['a_display']} là {result['b_display']}")

        if kind == "ask_meaning":
            target_a = str(payload)
            items = concepts.ask_what_is(self.conn, target_a)
            if not items:
                return Reply(f"Mình chưa biết {target_a}.")
            formatted = ", ".join(f"{name} ({depth})" for name, depth in items)
            return Reply(f"{target_a} là {formatted}")

        if kind == "ask_instances":
            target_b = str(payload)
            items = concepts.ask_instances(self.conn, target_b)
            if not items:
                return Reply(f"Mình chưa biết thứ gì là {target_b}.")
            formatted = ", ".join(f"{name} ({depth})" for name, depth in items)
            return Reply(f"Những thứ là {target_b}: {formatted}")

        if kind == "teach_phrase":
            phrase_text = str(payload)
            language.learn_sentence(self.conn, phrase_text, weight=1)
            return Reply(f"Đã học câu: {phrase_text}")

        if kind == "teach_rule":
            return Reply("Mình chưa học được luật (sẽ có ở bước sau).")

        if kind == "chat":
            generated, used_pairs = language.generate(self.conn)
            if generated is not None:
                self.last_turn_context = (used_pairs, self.clock(), generated)
                return Reply(generated)
            self.last_turn_context = None
            return Reply("…(mình chưa biết nói gì, bạn dạy mình bằng: dạy nói: <câu>)")

        if kind in ("correct_wrong", "correct_right"):
            if self.last_turn_context is None:
                return Reply("Mình không nhớ vừa nói gì.")

            used_pairs, spoken_at, spoken_text = self.last_turn_context
            if (self.clock() - spoken_at) > CORRECTION_TTL_SECONDS:
                self.last_turn_context = None
                return Reply("Mình không nhớ vừa nói gì.")

            self.last_turn_context = None
            if kind == "correct_wrong":
                right_text = str(payload)
                language.correct(self.conn, spoken_text, right_text)
                return Reply(f"Đã sửa! Lần sau mình sẽ nói: {right_text}")

            language.reinforce(self.conn, used_pairs)
            return Reply("Cảm ơn bạn! Mình đã ghi nhớ câu này.")

        return Reply("Mình chưa hiểu câu này.")
