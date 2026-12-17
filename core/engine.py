"""Conversation engine coordinating router, concepts, language, rules, and will (no SQL)."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core import router, text_norm
from mind import concepts, language, rules, will
from storage import db

CORRECTION_TTL_SECONDS = 60.0


@dataclass
class Reply:
    """Response returned by Engine.handle."""

    text: str
    exit: bool = False


class Engine:
    """Single-threaded turn handler for Slice 3a."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        clock: Callable[[], float] = time.monotonic,
        backup_dir: Path | str | None = None,
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.backup_dir = backup_dir
        self.last_turn_context: tuple[list[tuple[str, str]], float, str | None, str] | None = None
        self.current_situation: str | None = None
        self.last_command_context: tuple[int, str, str, str, float] | None = None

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

        if kind == "ask_know":
            target_a = str(payload)
            items = concepts.ask_what_is(self.conn, target_a)
            if not items:
                return Reply(f"Con chưa biết {target_a}, dạy con đi")
            formatted = ", ".join(f"{name} ({depth})" for name, depth in items)
            return Reply(f"Dạ biết, {target_a} là {formatted}")

        if kind == "ask_meaning":
            target_a = str(payload)
            items = concepts.ask_what_is(self.conn, target_a)
            if not items:
                return Reply(f"Con chưa biết {target_a}, dạy con đi")
            formatted = ", ".join(f"{name} ({depth})" for name, depth in items)
            return Reply(f"{target_a} là {formatted}")

        if kind == "ask_instances":
            target_b = str(payload)
            items = concepts.ask_instances(self.conn, target_b)
            if not items:
                return Reply(f"Mình chưa biết thứ gì là {target_b}.")
            formatted = ", ".join(f"{name} ({depth})" for name, depth in items)
            return Reply(f"Những thứ là {target_b}: {formatted}")

        if kind == "forget_concept":
            target_a = str(payload)
            removed = concepts.forget(self.conn, target_a)
            if removed == 0:
                return Reply(f"Mình chưa có ghi nhớ nào để quên về {target_a}.")
            return Reply(f"Đã quên các liên kết của {target_a}.")

        if kind == "teach_phrase":
            phrase_text = str(payload)
            language.learn_sentence(self.conn, phrase_text, weight=1)
            return Reply(f"Đã học câu: {phrase_text}")

        if kind == "teach_rule":
            try:
                rule = rules.teach_rule(self.conn, str(payload))
            except ValueError as exc:
                return Reply(f"Không thể học luật: {exc}")
            sev = rules.severity_label(float(rule["severity"]))
            reason = f" vì {rule['because_text']}" if rule["because_text"] else ""
            return Reply(
                f"Đã học luật [{sev}]: nếu {rule['if_text']} thì {rule['then_text']}{reason}"
            )

        if kind == "set_situation":
            self.current_situation = str(payload)
            return Reply(f"Đã đặt tình huống: {self.current_situation}")

        if kind == "command_pet":
            cmd = text_norm.strip_trailing_fillers(str(payload))
            rule = (
                rules.find_strongest_rule(self.conn, self.current_situation)
                if self.current_situation
                else None
            )
            rule_then_key = (
                text_norm.make_key(text_norm.strip_trailing_fillers(str(rule["then_text"])))
                if rule is not None
                else None
            )
            if rule is None or text_norm.make_key(cmd) == rule_then_key:
                self.last_command_context = None
                return Reply(f"Vâng, mình sẽ {cmd}.")

            action, _, reply_text = will.evaluate(rule, cmd)
            self.last_command_context = (
                int(rule["id"]),
                str(self.current_situation),
                cmd,
                action,
                self.clock(),
            )
            return Reply(reply_text)

        if kind in ("rule_keep", "rule_break"):
            if self.last_command_context is None:
                return Reply("Không có lệnh nào gần đây để ghi nhận.")

            rule_id, situation, cmd, _, issued_at = self.last_command_context
            if (self.clock() - issued_at) > CORRECTION_TTL_SECONDS:
                self.last_command_context = None
                return Reply("Không có lệnh nào gần đây để ghi nhận.")

            self.last_command_context = None
            if kind == "rule_keep":
                updated = rules.record_keep(self.conn, rule_id, situation, cmd)
                strength = will.compute_strength(updated)
                return Reply(
                    "Đã ghi nhận giữ luật "
                    f"(giữ={updated['times_kept']}, phá={updated['times_broken_by_user']}, "
                    f"chuỗi={updated['break_streak']}, internalized={float(updated['internalized']):.2f}, "
                    f"độ mạnh={strength:.2f})."
                )

            updated, penalty = rules.record_break(self.conn, rule_id, situation, cmd)
            strength = will.compute_strength(updated)
            return Reply(
                "Đã ghi nhận chiều theo lệnh "
                f"(phạt={penalty:.2f}, giữ={updated['times_kept']}, "
                f"phá={updated['times_broken_by_user']}, chuỗi={updated['break_streak']}, "
                f"internalized={float(updated['internalized']):.2f}, độ mạnh={strength:.2f})."
            )

        if kind == "list_rules":
            all_rules = rules.list_rules(self.conn)
            if not all_rules:
                return Reply("Mình chưa học luật nào.")
            lines = []
            for idx, r in enumerate(all_rules, start=1):
                sev = rules.severity_label(float(r["severity"]))
                reason = f" vì {r['because_text']}" if r["because_text"] else ""
                strength = will.compute_strength(r)
                lines.append(
                    f"{idx}. [{sev}] nếu {r['if_text']} thì {r['then_text']}{reason} | "
                    f"giữ={r['times_kept']}, phá={r['times_broken_by_user']}, "
                    f"chuỗi={r['break_streak']}, internalized={float(r['internalized']):.2f}, "
                    f"độ mạnh={strength:.2f}"
                )
            return Reply("\n".join(lines))

        if kind == "chat":
            reply_text, used_pairs, input_key = language.reply_for_input(self.conn, str(payload))
            if reply_text is not None:
                self.last_turn_context = (used_pairs, self.clock(), reply_text, input_key)
                return Reply(reply_text)
            self.last_turn_context = ([], self.clock(), None, input_key)
            return Reply("Con chưa biết trả lời câu này, dạy con bằng /sai <câu>")

        if kind in ("correct_wrong", "correct_right"):
            if self.last_turn_context is None:
                return Reply("Mình không nhớ vừa nói gì.")

            used_pairs, spoken_at, spoken_text, input_key = self.last_turn_context
            if (self.clock() - spoken_at) > CORRECTION_TTL_SECONDS:
                self.last_turn_context = None
                return Reply("Mình không nhớ vừa nói gì.")

            self.last_turn_context = None
            if kind == "correct_wrong":
                right_text = str(payload)
                language.correct_for_input(self.conn, input_key, spoken_text, right_text)
                return Reply("Đã sửa! Mình sẽ không nói câu kia nữa.")

            if spoken_text is None:
                return Reply("Mình không nhớ vừa nói gì.")
            language.reinforce_for_input(self.conn, input_key, spoken_text, used_pairs)
            return Reply("Cảm ơn bạn! Mình đã ghi nhớ câu này.")

        return Reply("Mình chưa hiểu câu này.")
