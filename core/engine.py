"""Conversation engine coordinating router, concepts, language, rules, and will (no SQL)."""

from __future__ import annotations

import datetime
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core import router, text_norm
from mind import concepts, emotion, expressions, language, rules, vitality, will
from storage import db

CORRECTION_TTL_SECONDS = 60.0
ASK_WORD_COOLDOWN_SECONDS = 600.0


def _format_knowledge_chain(
    subject: str,
    items: list[tuple[str, int]],
    prefix: str = "",
) -> str:
    """Format ancestor chain naturally without numeric depth labels."""
    by_depth: dict[int, list[str]] = {}
    for name, depth in items:
        by_depth.setdefault(depth, []).append(name)

    ordered_depths = sorted(by_depth.keys())
    head = f"{prefix}{subject}" if prefix else (subject[0].upper() + subject[1:])
    clauses = [f"{head} là {', '.join(by_depth[ordered_depths[0]])}"]

    for prev_depth, cur_depth in zip(ordered_depths, ordered_depths[1:]):
        prev_anchor = by_depth[prev_depth][0]
        clauses.append(f"mà {prev_anchor} là {', '.join(by_depth[cur_depth])}")

    return f"{', '.join(clauses)} ạ."


@dataclass
class Reply:
    """Response returned by Engine.handle."""

    text: str
    exit: bool = False
    kind: str = "info"
    data: str | None = None


class Engine:
    """Single-threaded turn handler for Slice 3a."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        clock: Callable[[], float] = time.monotonic,
        backup_dir: Path | str | None = None,
        debug: bool = True,
        wall_clock: Callable[[], float] = time.time,
        local_tz: datetime.tzinfo | None = None,
        memory_reader: Callable[[], tuple[float, float] | None] | None = None,
    ) -> None:
        self.conn = conn
        self.clock = clock
        self.backup_dir = backup_dir
        self.debug = debug
        self.wall_clock = wall_clock
        self.local_tz = local_tz
        self.memory_reader = memory_reader
        self.last_turn_context: tuple[list[tuple[str, str]], float, str | None, str] | None = None
        self.current_situation: str | None = None
        self.last_command_context: tuple[int, str, str, str, float] | None = None
        self.asked_words: dict[str, float] = {}
        self.knowledge_praised: dict[str, float] = {}
        self._emotion_turn_idx: int = 0

    def _maybe_reward_knowledge(self, target_text: str) -> bool:
        """Reward hanh_dien at most once per concept within POSITIVE_HANH_DIEN_KNOWLEDGE_GAP_SEC."""
        row = concepts.resolve_concept(self.conn, target_text)
        key = str(row["norm_key"]) if row is not None else text_norm.normalize_text(target_text)
        if not key:
            return False

        now = self.clock()
        expired = [
            k
            for k, ts in self.knowledge_praised.items()
            if (now - ts) >= vitality.POSITIVE_HANH_DIEN_KNOWLEDGE_GAP_SEC
        ]
        for k in expired:
            del self.knowledge_praised[k]

        if key in self.knowledge_praised:
            return False

        while len(self.knowledge_praised) >= vitality.KNOWLEDGE_PRAISED_MAX_ENTRIES:
            oldest_key = min(self.knowledge_praised, key=self.knowledge_praised.__getitem__)
            del self.knowledge_praised[oldest_key]

        self.knowledge_praised[key] = now
        vitality.apply_positive_delta(
            self.conn,
            self.wall_clock(),
            hanh_dien=vitality.POSITIVE_HANH_DIEN_KNOWLEDGE_GAIN,
        )
        return True

    def get_study_energy(self) -> float:
        """Return current study energy in [0.0, 100.0] after time-based recovery."""
        return vitality.get_study_energy(self.conn, self.wall_clock())

    def is_tired(self) -> bool:
        """Return True if pet is currently tired (with hysteresis)."""
        return vitality.is_tired(self.conn, self.wall_clock())

    def get_traits(self) -> dict[str, float]:
        """Return pet's innate traits."""
        return vitality.get_traits(self.conn)

    def get_stress(self) -> float:
        """Return current pet stress in [0.0, 100.0] after passive time decay."""
        return vitality.get_stress(self.conn, self.wall_clock(), local_tz=self.local_tz)

    def get_hurt(self) -> float:
        """Return current pet hurt level after passive decay."""
        return float(vitality.sync_stress_state(self.conn, self.wall_clock(), local_tz=self.local_tz)["hurt"])

    def get_scar(self) -> float:
        """Return current pet scar level."""
        return float(vitality.sync_stress_state(self.conn, self.wall_clock(), local_tz=self.local_tz)["scar"])

    def get_stress_state(self) -> dict[str, object]:
        """Return full synchronized stress/hurt/scar/soothe state."""
        return vitality.sync_stress_state(self.conn, self.wall_clock(), local_tz=self.local_tz)

    def get_stress_tier(self) -> str:
        """Return current stress tier ('normal', 'buon', 'tui', or 'doi')."""
        return vitality.get_stress_tier(self.get_stress())

    def get_emotion_state(self) -> dict[str, object]:
        """Return read-only snapshot of emotion inputs (zero DB writes)."""
        now_wall = self.wall_clock()
        stress_state = vitality.peek_stress_state(
            self.conn,
            now_wall,
            local_tz=self.local_tz,
        )
        energy_level, tired = vitality.peek_study_energy(self.conn, now_wall)
        pos_state = vitality.peek_positive_state(self.conn, now_wall)
        return {
            "stress": float(stress_state["level"]),
            "hurt": float(stress_state["hurt"]),
            "scar": float(stress_state["scar"]),
            "safe_streak": int(stress_state["safe_streak"]),
            "soothe_mult": float(stress_state["soothe_mult"]),
            "soothe_until_ts": float(stress_state["soothe_until_ts"]),
            "energy": energy_level,
            "tired": tired,
            "vui": float(pos_state["vui"]),
            "to_mo": float(pos_state["to_mo"]),
            "hanh_dien": float(pos_state["hanh_dien"]),
            "phan_khich": float(pos_state["phan_khich"]),
        }

    def get_emotion(self) -> tuple[str, list[str]]:
        """Return read-only (primary, tags) from current projected state (zero DB writes)."""
        now_wall = self.wall_clock()
        state = self.get_emotion_state()
        return emotion.compute_emotion(state, now=now_wall)

    def get_expression(self) -> dict[str, object]:
        """Return read-only merged expression dict from EMOTION_EXPRESSIONS."""
        primary, tags = self.get_emotion()
        return expressions.get_expression(primary, tags)

    def format_debug_status(self) -> str:
        """Return formatted debug status bar text, or '' when debug is disabled."""
        if not self.debug:
            return ""
        now_wall = self.wall_clock()
        state = self.get_emotion_state()
        primary, tags = emotion.compute_emotion(state, now=now_wall)
        energy = float(state["energy"])
        tired_suffix = " (đang mệt)" if bool(state["tired"]) else ""
        stress = float(state["stress"])
        hurt = float(state["hurt"])
        scar = float(state["scar"])
        tag_suffix = f" [{', '.join(tags)}]" if tags else ""
        status = (
            f"Năng lượng: {energy:.1f}/100{tired_suffix} | "
            f"Stress: {stress:.1f}/100 | "
            f"Hurt: {hurt:.1f} | Scar: {scar:.1f} | "
            f"Cảm xúc: {primary}{tag_suffix}"
        )
        if self.memory_reader is not None:
            try:
                mem = self.memory_reader()
                if mem is not None:
                    rss_mb = float(mem[0])
                    peak_mb = float(mem[1])
                    if peak_mb >= vitality.RAM_HARD_LIMIT_MB:
                        ram_flag = " [VƯỢT CỨNG]"
                    elif rss_mb >= vitality.RAM_SOFT_LIMIT_MB:
                        ram_flag = " [CAO]"
                    elif peak_mb >= vitality.RAM_SOFT_LIMIT_MB:
                        ram_flag = " [ĐỈNH CAO]"
                    else:
                        ram_flag = ""
                    status += f" | RAM: {rss_mb:.1f} MB (đỉnh {peak_mb:.1f} MB){ram_flag}"
            except Exception:
                pass
        return status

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
            if vitality.is_tired(self.conn, self.wall_clock()):
                return Reply(vitality.TIRED_REPLY_TEXT)
            a_text, b_text = payload
            try:
                result = concepts.teach(self.conn, a_text, b_text)
            except ValueError as exc:
                return Reply(f"Không thể nhớ: {exc}")
            vitality.spend_study_energy(self.conn, self.wall_clock())
            if result.get("is_new_concept") and result["b_key"] not in vitality.NEGATIVE_VALENCE_KEYS:
                vitality.apply_positive_delta(
                    self.conn,
                    self.wall_clock(),
                    vui=vitality.POSITIVE_VUI_TEACH_GAIN,
                    to_mo=vitality.POSITIVE_TO_MO_NEW_CONCEPT_GAIN,
                    phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                )
            return Reply(f"Đã nhớ: {result['a_display']} là {result['b_display']}")

        if kind == "ask_know":
            target_a = str(payload)
            items = concepts.ask_what_is(self.conn, target_a)
            if not items:
                return Reply(f"Con chưa biết {target_a}, dạy con đi")
            self._maybe_reward_knowledge(target_a)
            return Reply(_format_knowledge_chain(target_a, items, prefix="Dạ biết, "))

        if kind == "ask_meaning":
            target_a = str(payload)
            items = concepts.ask_what_is(self.conn, target_a)
            if not items:
                return Reply(f"Con chưa biết {target_a}, dạy con đi")
            self._maybe_reward_knowledge(target_a)
            return Reply(_format_knowledge_chain(target_a, items))

        if kind == "ask_instances":
            target_b = str(payload)
            items = concepts.ask_instances(self.conn, target_b)
            if not items:
                return Reply(f"Con chưa biết thứ gì là {target_b}.")
            self._maybe_reward_knowledge(target_b)
            formatted = ", ".join(name for name, _ in items)
            return Reply(f"Những thứ là {target_b}: {formatted} ạ.")

        if kind == "forget_concept":
            target_a = str(payload)
            removed = concepts.forget(self.conn, target_a)
            if removed == 0:
                return Reply(f"Con chưa có ghi nhớ nào để quên về {target_a}.")
            return Reply(f"Đã quên các liên kết của {target_a}.")

        if kind == "teach_phrase":
            if vitality.is_tired(self.conn, self.wall_clock()):
                return Reply(vitality.TIRED_REPLY_TEXT)
            phrase_text = str(payload)
            is_new_phrase = language.has_new_phrase_pair(self.conn, phrase_text)
            pairs = language.learn_sentence(self.conn, phrase_text, weight=1)
            if pairs:
                vitality.spend_study_energy(self.conn, self.wall_clock())
                if is_new_phrase:
                    vitality.apply_positive_delta(
                        self.conn,
                        self.wall_clock(),
                        vui=vitality.POSITIVE_VUI_TEACH_GAIN,
                        phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                    )
            return Reply(f"Đã học câu: {phrase_text}")

        if kind == "teach_rule":
            if vitality.is_tired(self.conn, self.wall_clock()):
                return Reply(vitality.TIRED_REPLY_TEXT)
            is_new_rule = not rules.rule_exists(self.conn, str(payload))
            try:
                rule = rules.teach_rule(self.conn, str(payload))
            except ValueError as exc:
                return Reply(f"Không thể học luật: {exc}")
            vitality.spend_study_energy(self.conn, self.wall_clock())
            if is_new_rule:
                vitality.apply_positive_delta(
                    self.conn,
                    self.wall_clock(),
                    to_mo=vitality.POSITIVE_TO_MO_TEACH_RULE_GAIN,
                    phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                )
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
                return Reply(f"Vâng, con sẽ {cmd}.")

            action, _, reply_text = will.evaluate(rule, cmd)
            self.last_command_context = (
                int(rule["id"]),
                str(self.current_situation),
                cmd,
                action,
                self.clock(),
            )
            return Reply(reply_text, kind="rule_reaction")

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
                vitality.apply_positive_delta(
                    self.conn,
                    self.wall_clock(),
                    hanh_dien=vitality.POSITIVE_HANH_DIEN_RULE_KEEP_GAIN,
                    phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                )
                if not self.debug:
                    return Reply("Dạ, con nhớ giữ luật này ạ.")
                strength = will.compute_strength(updated)
                return Reply(
                    "Đã ghi nhận giữ luật "
                    f"(giữ={updated['times_kept']}, phá={updated['times_broken_by_user']}, "
                    f"chuỗi={updated['break_streak']}, internalized={float(updated['internalized']):.2f}, "
                    f"độ mạnh={strength:.2f})."
                )

            updated, penalty = rules.record_break(self.conn, rule_id, situation, cmd)
            if not self.debug:
                return Reply("Dạ, lần này con nghe theo ạ.")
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
                return Reply("Con chưa học luật nào.")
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
            neg_strength, pos_strength = emotion.analyze_utterance(self.conn, str(payload))
            now_wall = self.wall_clock()
            praise_res: dict[str, object] | None = None
            if neg_strength > 0.0:
                scale = vitality.MIXED_INSULT_FACTOR if pos_strength > 0.0 else 1.0
                stress_state = vitality.apply_insult_event(
                    self.conn,
                    now_wall,
                    neg_strength,
                    local_tz=self.local_tz,
                    impact_scale=scale,
                )
            elif pos_strength > 0.0:
                praise_res = vitality.apply_praise_event(
                    self.conn,
                    now_wall,
                    pos_strength,
                    local_tz=self.local_tz,
                )
                stress_state = praise_res
            else:
                stress_state = vitality.sync_stress_state(
                    self.conn,
                    now_wall,
                    local_tz=self.local_tz,
                )
            stress_level = float(stress_state["level"])
            energy_level, tired = vitality.peek_study_energy(self.conn, now_wall)
            pos_state = vitality.peek_positive_state(self.conn, now_wall)
            primary, _tags = emotion.compute_emotion(
                {
                    **stress_state,
                    **pos_state,
                    "stress": stress_level,
                    "energy": energy_level,
                    "tired": tired,
                },
                now=now_wall,
            )

            reply_text, used_pairs, input_key = language.reply_for_input(self.conn, str(payload))
            if reply_text is not None:
                self.last_turn_context = (used_pairs, self.clock(), reply_text, input_key)
                return Reply(reply_text, kind="chat_reply")

            if primary == "so_set":
                fear_reply = emotion.pick_stress_reply(
                    stress_level,
                    self._emotion_turn_idx,
                    primary="so_set",
                )
                self._emotion_turn_idx += 1
                self.last_turn_context = ([], self.clock(), fear_reply, input_key)
                return Reply(fear_reply, kind="chat_reply")

            if neg_strength > 0.0:
                emo_reply = emotion.pick_stress_reply(
                    stress_level,
                    self._emotion_turn_idx,
                    primary=primary,
                )
                self._emotion_turn_idx += 1
                self.last_turn_context = ([], self.clock(), emo_reply, input_key)
                return Reply(emo_reply, kind="chat_reply")

            if pos_strength > 0.0:
                ratio = float(praise_res["ratio"]) if praise_res is not None else 1.0
                if ratio >= vitality.PRAISE_HIGH_RATIO_THRESHOLD:
                    praise_reply = emotion.pick_happy_reply(self._emotion_turn_idx)
                else:
                    praise_reply = emotion.pick_low_ratio_praise_reply(self._emotion_turn_idx)
                self._emotion_turn_idx += 1
                self.last_turn_context = ([], self.clock(), praise_reply, input_key)
                return Reply(praise_reply, kind="chat_reply")

            now = self.clock()
            if primary == "doi":
                sulk_reply = emotion.pick_sulk_idle_reply(self._emotion_turn_idx)
                self._emotion_turn_idx += 1
                self.last_turn_context = ([], now, sulk_reply, input_key)
                return Reply(sulk_reply, kind="chat_reply")

            self.last_turn_context = ([], now, None, input_key)
            if primary != "tui" and not vitality.is_tired(self.conn, self.wall_clock()):
                expired_keys = [
                    k for k, ts in self.asked_words.items() if (now - ts) >= ASK_WORD_COOLDOWN_SECONDS
                ]
                for k in expired_keys:
                    del self.asked_words[k]

                unknown_word = language.find_unknown_word(
                    self.conn,
                    str(payload),
                    skip_keys=set(self.asked_words.keys()),
                )
                if unknown_word is not None:
                    self.asked_words[text_norm.normalize_text(unknown_word)] = now
                    vitality.record_ask_word_curiosity(self.conn, now_wall)
                    cap = unknown_word[0].upper() + unknown_word[1:]
                    return Reply(f"{cap} là gì ạ?", kind="ask_word", data=unknown_word)

            if primary in emotion.POSITIVE_EMOTIONS:
                pos_reply = emotion.pick_positive_reply(primary, self._emotion_turn_idx)
                self._emotion_turn_idx += 1
                return Reply(pos_reply, kind="chat_unknown")

            return Reply(
                "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>",
                kind="chat_unknown",
            )

        if kind in ("correct_wrong", "correct_right"):
            if self.last_turn_context is None:
                return Reply("Con không nhớ vừa nói gì.")

            used_pairs, spoken_at, spoken_text, input_key = self.last_turn_context
            if (self.clock() - spoken_at) > CORRECTION_TTL_SECONDS:
                self.last_turn_context = None
                return Reply("Con không nhớ vừa nói gì.")

            if kind == "correct_wrong":
                right_text = str(payload)
                if spoken_text is None and vitality.is_tired(self.conn, self.wall_clock()):
                    return Reply(vitality.TIRED_REPLY_TEXT)
                is_new_link = (
                    spoken_text is None
                    and language.is_new_reply_link(self.conn, input_key, right_text)
                )
                self.last_turn_context = None
                language.correct_for_input(self.conn, input_key, spoken_text, right_text)
                if spoken_text is None:
                    vitality.spend_study_energy(self.conn, self.wall_clock())
                    if is_new_link:
                        vitality.apply_positive_delta(
                            self.conn,
                            self.wall_clock(),
                            vui=vitality.POSITIVE_VUI_TEACH_GAIN,
                            phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                        )
                    return Reply("Dạ, con nhớ rồi.")
                return Reply("Đã sửa! Con sẽ không nói câu kia nữa.")

            self.last_turn_context = None
            if spoken_text is None:
                return Reply("Con không nhớ vừa nói gì.")
            language.reinforce_for_input(self.conn, input_key, spoken_text, used_pairs)
            vitality.apply_positive_delta(
                self.conn,
                self.wall_clock(),
                vui=vitality.POSITIVE_VUI_REINFORCE_GAIN,
                hanh_dien=vitality.POSITIVE_HANH_DIEN_REINFORCE_GAIN,
                phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
            )
            return Reply("Cảm ơn bạn! Con đã ghi nhớ câu này.")

        return Reply("Con chưa hiểu câu này.")
