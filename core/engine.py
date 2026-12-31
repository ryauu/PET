"""Conversation engine coordinating router, concepts, language, rules, and will (no SQL)."""

from __future__ import annotations

import datetime
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core import router, text_norm
from core.body_state import BodyState
from mind import concepts, diary, emotion, expressions, language, personality, rules, vitality, will
from storage import db

CORRECTION_TTL_SECONDS = 60.0
ASK_WORD_COOLDOWN_SECONDS = 600.0

_KIND_DEBUG_LABELS: dict[str, str] = {
    "system": "system",
    "personality_reset": "personality_reset",
    "teach_meaning": "teach_meaning",
    "teach_insult": "teach_insult (/chui)",
    "teach_praise": "teach_praise (/khen)",
    "ask_know": "ask_know",
    "ask_meaning": "ask_meaning",
    "ask_instances": "ask_instances",
    "forget_concept": "forget (/quen)",
    "forget_link": "forget_link (/quen A là B)",
    "teach_phrase": "teach_phrase",
    "teach_rule": "teach_rule",
    "set_situation": "set_situation (/tinhhuong)",
    "command_pet": "command_pet (/bao)",
    "rule_keep": "rule_keep (/giu)",
    "rule_break": "rule_break (/chieu)",
    "list_rules": "list_rules (/luat)",
    "correct_wrong": "correct_wrong (/sai)",
    "correct_right": "correct_right (/dung)",
}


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


def _format_knowledge_tree(
    subject: str,
    root_id: int,
    edges: list[tuple[int, str, int, str, int]],
    prefix: str = "",
) -> str:
    """Format ancestor tree preserving exact parent attribution per branch."""
    children_by_src: dict[int, list[tuple[int, str]]] = {}
    seen_pairs: set[tuple[int, int]] = set()
    for src_id, _src_disp, dst_id, dst_disp, _depth in edges:
        if (src_id, dst_id) in seen_pairs:
            continue
        seen_pairs.add((src_id, dst_id))
        children_by_src.setdefault(src_id, []).append((dst_id, dst_disp))

    direct = children_by_src.get(root_id, [])
    head = f"{prefix}{subject}" if prefix else (subject[0].upper() + subject[1:])
    if not direct:
        return f"{head} ạ."

    def _format_children(node_id: int, visited: frozenset[int]) -> str:
        parts: list[str] = []
        for cid, cdisp in children_by_src.get(node_id, []):
            if cid in visited:
                continue
            sub = _format_children(cid, visited | {cid})
            parts.append(f"{cdisp} (là {sub})" if sub else cdisp)
        return ", ".join(parts)

    # Preserve exact legacy sentence format for a single unbranched linear chain.
    if len(direct) == 1:
        chain: list[tuple[int, str]] = []
        cur_id, cur_disp = direct[0]
        visited: set[int] = {root_id}
        branched_below = False
        while cur_id not in visited:
            visited.add(cur_id)
            chain.append((cur_id, cur_disp))
            nxt = [item for item in children_by_src.get(cur_id, []) if item[0] not in visited]
            if not nxt:
                break
            if len(nxt) > 1:
                branched_below = True
                break
            cur_id, cur_disp = nxt[0]

        if not branched_below:
            clauses = [f"{head} là {chain[0][1]}"]
            for (_pid, pdisp), (_cid, cdisp) in zip(chain, chain[1:]):
                clauses.append(f"mà {pdisp} là {cdisp}")
            return f"{', '.join(clauses)} ạ."

        first_id, first_disp = direct[0]
        sub = _format_children(first_id, frozenset({root_id, first_id}))
        return f"{head} là {first_disp} (là {sub}) ạ."

    branches: list[str] = []
    for cid, cdisp in direct:
        sub = _format_children(cid, frozenset({root_id, cid}))
        branches.append(f"{cdisp} (là {sub})" if sub else cdisp)

    if len(branches) == 2:
        return f"{head} có thể là {branches[0]}, hoặc {branches[1]} ạ."
    return f"{head} có thể là {', '.join(branches[:-1])}, hoặc {branches[-1]} ạ."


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
        self._reunion_shown: bool = False
        self._last_personality_sync_date: str | None = None
        self.last_classification_label: str = "chưa có"

    def _safe_record_diary(
        self,
        kind: str,
        now_ts: float | None = None,
        num_value: float | None = None,
    ) -> None:
        """Best-effort diary event insert; failures must never disrupt chat flow."""
        try:
            ts = float(now_ts) if now_ts is not None else float(self.wall_clock())
            diary.record_event(
                self.conn,
                kind,
                ts,
                local_tz=self.local_tz,
                num_value=num_value,
            )
        except Exception:
            pass

    def record_session_open(self) -> str | None:
        """Record app_open (only called by main/cli startup) and return reunion greeting once."""
        now_wall = float(self.wall_clock())
        try:
            _gap, greeting = diary.record_session_open(
                self.conn,
                now_wall,
                local_tz=self.local_tz,
            )
        except Exception:
            return None
        try:
            self._last_personality_sync_date = diary.local_date_and_hour(
                now_wall,
                local_tz=self.local_tz,
            )[0]
        except Exception:
            pass
        if self._reunion_shown or greeting is None:
            return None
        self._reunion_shown = True
        return greeting

    def _maybe_sync_personality_on_day_change(self, now_wall: float) -> None:
        """Sync completed days when local date advances between turns (idempotent, best-effort)."""
        try:
            today_str = diary.local_date_and_hour(now_wall, local_tz=self.local_tz)[0]
        except Exception:
            return
        if self._last_personality_sync_date == today_str:
            return
        try:
            personality.sync_personality(self.conn, now_wall, local_tz=self.local_tz)
        except Exception:
            pass
        self._last_personality_sync_date = today_str

    def get_personality(self) -> dict[str, object]:
        """Return read-only formed personality snapshot (zero DB writes)."""
        return personality.peek_personality(self.conn)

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

    def get_body_state(
        self,
        *,
        bubble_text: str | None = None,
        bubble_kind: str = "info",
        bubble_data: str | None = None,
    ) -> BodyState:
        """Return read-only BodyState for renderers (zero DB writes)."""
        return BodyState.from_expression_dict(
            self.get_expression(),
            bubble_text=bubble_text,
            bubble_kind=bubble_kind,
            bubble_data=bubble_data,
        )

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
        pers = personality.peek_personality(self.conn)
        status = (
            f"Năng lượng: {energy:.1f}/100{tired_suffix} | "
            f"Stress: {stress:.1f}/100 | "
            f"Hurt: {hurt:.1f} | Scar: {scar:.1f} | "
            f"Cảm xúc: {primary}{tag_suffix} | "
            f"Tính cách: mở={float(pers['openness']):.2f} "
            f"(ấm={float(pers['warmth']):.1f}, dè={float(pers['caution']):.1f}, "
            f"tò={float(pers['curiosity_habit']):.1f})"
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
        status += f" | Câu cuối: {self.last_classification_label}"
        return status

    def handle(self, text: str) -> Reply:
        """Process one input line and return a Reply."""
        if not text or not text.strip():
            return Reply("")

        kind, payload = router.classify(text)
        if kind not in ("chat", "diary", "personality_show"):
            self.last_classification_label = _KIND_DEBUG_LABELS.get(kind, str(kind))

        if kind == "system":
            if payload == "thoát":
                return Reply("Tạm biệt!", exit=True)
            if payload == "sao lưu":
                backup_path = db.backup_db(self.conn, dest_dir=self.backup_dir)
                return Reply(f"Đã sao lưu tại: {backup_path}")

        if kind == "diary":
            try:
                report = diary.format_diary_report(
                    self.conn,
                    float(self.wall_clock()),
                    local_tz=self.local_tz,
                    debug=self.debug,
                )
            except Exception:
                report = "Con chưa đọc được nhật ký lúc này ạ."
            return Reply(report)

        if kind == "personality_show":
            if not self.debug:
                return Reply("Lệnh này chỉ dùng khi bật chế độ debug.")
            pers = personality.peek_personality(self.conn)
            traits = vitality.get_traits(self.conn)
            return Reply(
                f"Tính cách hình thành: mở={float(pers['openness']):.2f}, "
                f"ấm={float(pers['warmth']):.1f}, dè={float(pers['caution']):.1f} "
                f"(đỉnh={float(pers['caution_peak']):.1f}, sàn={float(pers['caution_floor']):.1f}), "
                f"tò={float(pers['curiosity_habit']):.1f}, "
                f"ngày đồng bộ={pers['last_synced_date'] or 'chưa'} | "
                f"Bẩm sinh: trí nhớ={traits['memory']}, tập trung={traits['focus']}, "
                f"bướng={traits['stubbornness']}, nhạy cảm={traits['sensitivity']}"
            )

        if kind == "personality_reset":
            if not self.debug:
                return Reply("Lệnh này chỉ dùng khi bật chế độ debug.")
            now_wall = float(self.wall_clock())
            try:
                personality.reset_personality(self.conn, now_wall, local_tz=self.local_tz)
                self._last_personality_sync_date = diary.local_date_and_hour(
                    now_wall,
                    local_tz=self.local_tz,
                )[0]
            except Exception:
                return Reply("Con chưa đặt lại được chỉ số tính cách lúc này.")
            return Reply(
                "Đã đặt lại chỉ số tính cách hình thành về mặc định (giữ nguyên nhật ký và sẹo)."
            )

        self._maybe_sync_personality_on_day_change(float(self.wall_clock()))

        if kind in ("teach_meaning", "teach_insult", "teach_praise"):
            now_wall = self.wall_clock()
            if vitality.is_tired(self.conn, now_wall):
                self._safe_record_diary("tired_refuse", now_wall)
                return Reply(vitality.TIRED_REPLY_TEXT)
            if kind == "teach_meaning":
                a_text, b_text = payload
            elif kind == "teach_insult":
                a_text, b_text = str(payload), "xúc phạm"
            else:
                a_text, b_text = str(payload), "khen"
            try:
                result = concepts.teach(
                    self.conn,
                    a_text,
                    b_text,
                    override_valence=(kind in ("teach_insult", "teach_praise")),
                )
            except ValueError as exc:
                return Reply(f"Không thể nhớ: {exc}")
            self.asked_words.pop(text_norm.normalize_text(str(result["a_display"])), None)
            _lvl, now_tired, _cost = vitality.spend_study_energy(self.conn, now_wall)
            self._safe_record_diary("teach_concept", now_wall)
            if now_tired:
                self._safe_record_diary("tired_enter", now_wall)
            if result.get("is_new_concept") and result["b_key"] not in vitality.NEGATIVE_VALENCE_KEYS:
                vitality.apply_positive_delta(
                    self.conn,
                    now_wall,
                    vui=vitality.POSITIVE_VUI_TEACH_GAIN,
                    to_mo=vitality.POSITIVE_TO_MO_NEW_CONCEPT_GAIN,
                    phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                )
            if kind == "teach_insult":
                return Reply(f"Dạ, con nhớ '{result['a_display']}' là từ xúc phạm rồi.")
            if kind == "teach_praise":
                return Reply(f"Dạ, con nhớ '{result['a_display']}' là lời khen rồi.")
            if result.get("valence_ambiguous"):
                return Reply(
                    f"Đã nhớ: {result['a_display']} là {result['b_display']}. "
                    f"Vì '{result['a_display']}' có cả nghĩa khen và nghĩa xúc phạm nên con coi là trung tính "
                    f"(dùng /khen, /chui hoặc /quen {result['a_display']} là {result['b_display']} để chốt lại)."
                )
            return Reply(f"Đã nhớ: {result['a_display']} là {result['b_display']}")

        if kind == "ask_know":
            target_a = str(payload)
            tree = concepts.ask_what_is_edges(self.conn, target_a)
            if tree is None:
                return Reply(f"Con chưa biết {target_a}, dạy con đi")
            root_id, _root_disp, edges = tree
            self._maybe_reward_knowledge(target_a)
            return Reply(_format_knowledge_tree(target_a, root_id, edges, prefix="Dạ biết, "))

        if kind == "ask_meaning":
            target_a = str(payload)
            tree = concepts.ask_what_is_edges(self.conn, target_a)
            if tree is None:
                return Reply(f"Con chưa biết {target_a}, dạy con đi")
            root_id, _root_disp, edges = tree
            self._maybe_reward_knowledge(target_a)
            return Reply(_format_knowledge_tree(target_a, root_id, edges))

        if kind == "ask_instances":
            target_b = str(payload)
            items = concepts.ask_instances(self.conn, target_b)
            if not items:
                return Reply(f"Con chưa biết thứ gì là {target_b}.")
            self._maybe_reward_knowledge(target_b)
            formatted = ", ".join(name for name, _ in items)
            return Reply(f"Những thứ là {target_b}: {formatted} ạ.")

        if kind == "forget_link":
            target_a, target_b = payload
            res = concepts.forget_link(self.conn, str(target_a), str(target_b))
            if int(res["removed"]) == 0:
                return Reply(f"Con chưa có ghi nhớ '{target_a} là {target_b}' để quên.")
            return Reply(f"Đã quên nghĩa '{res['a_display']} là {res['b_display']}'.")

        if kind == "forget_concept":
            target_a = str(payload)
            removed = concepts.forget(self.conn, target_a)
            if removed == 0:
                return Reply(f"Con chưa có ghi nhớ nào để quên về {target_a}.")
            return Reply(f"Đã quên các liên kết của {target_a}.")

        if kind == "teach_phrase":
            now_wall = self.wall_clock()
            if vitality.is_tired(self.conn, now_wall):
                self._safe_record_diary("tired_refuse", now_wall)
                return Reply(vitality.TIRED_REPLY_TEXT)
            phrase_text = str(payload)
            is_new_phrase = language.has_new_phrase_pair(self.conn, phrase_text)
            pairs = language.learn_sentence(self.conn, phrase_text, weight=1)
            if pairs:
                _lvl, now_tired, _cost = vitality.spend_study_energy(self.conn, now_wall)
                self._safe_record_diary("teach_reply", now_wall)
                if now_tired:
                    self._safe_record_diary("tired_enter", now_wall)
                if is_new_phrase:
                    vitality.apply_positive_delta(
                        self.conn,
                        now_wall,
                        vui=vitality.POSITIVE_VUI_TEACH_GAIN,
                        phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                    )
            return Reply(f"Đã học câu: {phrase_text}")

        if kind == "teach_rule":
            now_wall = self.wall_clock()
            if vitality.is_tired(self.conn, now_wall):
                self._safe_record_diary("tired_refuse", now_wall)
                return Reply(vitality.TIRED_REPLY_TEXT)
            is_new_rule = not rules.rule_exists(self.conn, str(payload))
            try:
                rule = rules.teach_rule(self.conn, str(payload))
            except ValueError as exc:
                return Reply(f"Không thể học luật: {exc}")
            _lvl, now_tired, _cost = vitality.spend_study_energy(self.conn, now_wall)
            self._safe_record_diary("teach_rule", now_wall)
            if now_tired:
                self._safe_record_diary("tired_enter", now_wall)
            if is_new_rule:
                vitality.apply_positive_delta(
                    self.conn,
                    now_wall,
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
            now_wall = self.wall_clock()
            if kind == "rule_keep":
                updated = rules.record_keep(self.conn, rule_id, situation, cmd)
                self._safe_record_diary("rule_keep", now_wall)
                vitality.apply_positive_delta(
                    self.conn,
                    now_wall,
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
            self._safe_record_diary("rule_break", now_wall)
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
            neg_strength, pos_strength, ambig_praise = emotion.analyze_utterance_detailed(
                self.conn,
                str(payload),
            )
            if neg_strength > 0.0 and pos_strength > 0.0:
                self.last_classification_label = "chat | hỗn hợp chửi+khen (khen bị vô hiệu, chửi 0.6x)"
            elif neg_strength > 0.0 and ambig_praise > 0:
                self.last_classification_label = "chat | chửi + khen mơ hồ (khen bị vô hiệu, chửi 1.0x)"
            elif neg_strength > 0.0:
                self.last_classification_label = "chat | chửi (1.0x)"
            elif pos_strength > 0.0:
                self.last_classification_label = "chat | khen rõ"
            elif ambig_praise > 0:
                self.last_classification_label = "chat | khen mơ hồ (trợ từ nhấn)"
            elif not emotion.has_positive_concepts(self.conn):
                self.last_classification_label = "chat | chưa học từ khen"
            else:
                self.last_classification_label = "chat | trung tính"
            now_wall = self.wall_clock()
            praise_res: dict[str, object] | None = None
            if neg_strength > 0.0:
                scale = vitality.MIXED_INSULT_FACTOR if pos_strength > 0.0 else 1.0
                self._safe_record_diary("insult", now_wall)
                stress_state = vitality.apply_insult_event(
                    self.conn,
                    now_wall,
                    neg_strength,
                    local_tz=self.local_tz,
                    impact_scale=scale,
                )
            elif pos_strength > 0.0:
                self._safe_record_diary("praise_clear", now_wall)
                praise_res = vitality.apply_praise_event(
                    self.conn,
                    now_wall,
                    pos_strength,
                    local_tz=self.local_tz,
                )
                stress_state = praise_res
            else:
                if ambig_praise > 0:
                    self._safe_record_diary("praise_ambiguous", now_wall)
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

            def _make_chat_reply(text: str) -> Reply:
                confirmed = language.is_reply_confirmed(self.conn, input_key, text)
                return Reply(text, kind="chat_reply", data=("confirmed" if confirmed else None))

            if reply_text is not None:
                self.last_turn_context = (used_pairs, self.clock(), reply_text, input_key)
                return _make_chat_reply(reply_text)

            if primary == "so_set":
                fear_reply = emotion.pick_stress_reply(
                    stress_level,
                    self._emotion_turn_idx,
                    primary="so_set",
                )
                self._emotion_turn_idx += 1
                self.last_turn_context = ([], self.clock(), fear_reply, input_key)
                return _make_chat_reply(fear_reply)

            if neg_strength > 0.0:
                emo_reply = emotion.pick_stress_reply(
                    stress_level,
                    self._emotion_turn_idx,
                    primary=primary,
                )
                self._emotion_turn_idx += 1
                self.last_turn_context = ([], self.clock(), emo_reply, input_key)
                return _make_chat_reply(emo_reply)

            if pos_strength > 0.0:
                ratio = float(praise_res["ratio"]) if praise_res is not None else 1.0
                if ratio >= vitality.PRAISE_HIGH_RATIO_THRESHOLD:
                    praise_reply = emotion.pick_happy_reply(self._emotion_turn_idx)
                else:
                    praise_reply = emotion.pick_low_ratio_praise_reply(self._emotion_turn_idx)
                self._emotion_turn_idx += 1
                self.last_turn_context = ([], self.clock(), praise_reply, input_key)
                return _make_chat_reply(praise_reply)

            now = self.clock()
            if primary == "doi":
                sulk_reply = emotion.pick_sulk_idle_reply(self._emotion_turn_idx)
                self._emotion_turn_idx += 1
                self.last_turn_context = ([], now, sulk_reply, input_key)
                return _make_chat_reply(sulk_reply)

            self.last_turn_context = ([], now, None, input_key)
            if (
                neg_strength == 0.0
                and pos_strength == 0.0
                and ambig_praise == 0
                and primary != "tui"
                and not vitality.is_tired(self.conn, self.wall_clock())
            ):
                pers_now = personality.peek_personality(self.conn)
                ask_cooldown = ASK_WORD_COOLDOWN_SECONDS * (
                    vitality.PERSONALITY_ASK_COOLDOWN_MULT
                    if personality.is_guarded(
                        float(pers_now["openness"]),
                        float(pers_now["curiosity_habit"]),
                    )
                    else 1.0
                )
                expired_keys = [
                    k for k, ts in self.asked_words.items() if (now - ts) >= ask_cooldown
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
                now_wall = self.wall_clock()
                sub_kind, sub_payload = router.classify(right_text)
                redirect_ab: tuple[str, str] | None = None
                if sub_kind == "teach_meaning":
                    cand_a, cand_b = sub_payload
                    if text_norm.make_key(str(cand_b)) in (
                        vitality.NEGATIVE_VALENCE_KEYS | vitality.POSITIVE_VALENCE_KEYS
                    ):
                        redirect_ab = (str(cand_a), str(cand_b))
                elif sub_kind == "teach_insult":
                    redirect_ab = (str(sub_payload), "xúc phạm")
                elif sub_kind == "teach_praise":
                    redirect_ab = (str(sub_payload), "khen")
                if redirect_ab is not None:
                    if vitality.is_tired(self.conn, now_wall):
                        self._safe_record_diary("tired_refuse", now_wall)
                        return Reply(vitality.TIRED_REPLY_TEXT)
                    try:
                        result = concepts.teach(
                            self.conn,
                            redirect_ab[0],
                            redirect_ab[1],
                            override_valence=(sub_kind in ("teach_insult", "teach_praise")),
                        )
                    except ValueError as exc:
                        return Reply(f"Không thể nhớ: {exc}")
                    self.last_turn_context = None
                    self.asked_words.pop(text_norm.normalize_text(str(result["a_display"])), None)
                    _lvl, now_tired, _cost = vitality.spend_study_energy(self.conn, now_wall)
                    self._safe_record_diary("teach_concept", now_wall)
                    if now_tired:
                        self._safe_record_diary("tired_enter", now_wall)
                    if result.get("is_new_concept") and result["b_key"] not in vitality.NEGATIVE_VALENCE_KEYS:
                        vitality.apply_positive_delta(
                            self.conn,
                            now_wall,
                            vui=vitality.POSITIVE_VUI_TEACH_GAIN,
                            to_mo=vitality.POSITIVE_TO_MO_NEW_CONCEPT_GAIN,
                            phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                        )
                    if result.get("valence_ambiguous"):
                        return Reply(
                            f"Dạ, con hiểu đây là dạy nghĩa: '{result['a_display']}' là '{result['b_display']}' (không lưu thành câu trả lời). "
                            f"Vì '{result['a_display']}' có cả nghĩa khen và nghĩa xúc phạm nên con coi là trung tính "
                            f"(dùng /khen, /chui hoặc /quen {result['a_display']} là {result['b_display']} để chốt lại)."
                        )
                    if result["b_key"] in vitality.NEGATIVE_VALENCE_KEYS:
                        return Reply(
                            f"Dạ, con hiểu đây là dạy nghĩa: '{result['a_display']}' là từ xúc phạm (không lưu thành câu trả lời)."
                        )
                    return Reply(
                        f"Dạ, con hiểu đây là dạy nghĩa: '{result['a_display']}' là lời khen (không lưu thành câu trả lời)."
                    )
                if spoken_text is None and vitality.is_tired(self.conn, now_wall):
                    self._safe_record_diary("tired_refuse", now_wall)
                    return Reply(vitality.TIRED_REPLY_TEXT)
                is_new_link = (
                    spoken_text is None
                    and language.is_new_reply_link(self.conn, input_key, right_text)
                )
                self.last_turn_context = None
                language.correct_for_input(self.conn, input_key, spoken_text, right_text)
                if spoken_text is None:
                    _lvl, now_tired, _cost = vitality.spend_study_energy(self.conn, now_wall)
                    self._safe_record_diary("teach_reply", now_wall)
                    if now_tired:
                        self._safe_record_diary("tired_enter", now_wall)
                    if is_new_link:
                        vitality.apply_positive_delta(
                            self.conn,
                            now_wall,
                            vui=vitality.POSITIVE_VUI_TEACH_GAIN,
                            phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
                        )
                    return Reply("Dạ, con nhớ rồi.")
                self._safe_record_diary("correct", now_wall)
                return Reply("Đã sửa! Con sẽ không nói câu kia nữa.")

            self.last_turn_context = None
            if spoken_text is None:
                return Reply("Con không nhớ vừa nói gì.")
            now_wall = self.wall_clock()
            language.reinforce_for_input(self.conn, input_key, spoken_text, used_pairs)
            self._safe_record_diary("reinforce", now_wall)
            vitality.apply_positive_delta(
                self.conn,
                now_wall,
                vui=vitality.POSITIVE_VUI_REINFORCE_GAIN,
                hanh_dien=vitality.POSITIVE_HANH_DIEN_REINFORCE_GAIN,
                phan_khich=vitality.POSITIVE_PHAN_KHICH_MILESTONE_GAIN,
            )
            return Reply("Cảm ơn bạn! Con đã ghi nhớ câu này.")

        return Reply("Con chưa hiểu câu này.")
