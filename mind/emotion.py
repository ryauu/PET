"""Emotion analysis for valenced words and pet-directed targeting (no SQL)."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping

from core import text_norm
from mind import vitality
from storage import queries

EMOTION_PRIORITY: tuple[str, ...] = (
    "so_set",
    "doi",
    "tui",
    "buon",
    "phan_khich",
    "hanh_dien",
    "to_mo",
    "vui",
    "binh_thuong",
)
NEGATIVE_EMOTIONS: frozenset[str] = frozenset({"so_set", "doi", "tui", "buon"})
POSITIVE_EMOTIONS: frozenset[str] = frozenset({"phan_khich", "hanh_dien", "to_mo", "vui"})

_CLAUSE_SPLIT_RE = re.compile(r"[,.;!?]+")
_EDGE_PUNCT_RE = re.compile(r"^[\W_]+|[\W_]+$", flags=re.UNICODE)

_PET_PRONOUNS_ACC = frozenset({"mày", "con", "bạn", "cậu", "em", "nhóc", "bé"})
_PET_PRONOUN_KEYS = frozenset({"may", "con", "ban", "cau", "em", "nhoc", "be"})
_VOCATIVE_INSULT_ACC = frozenset({"đồ"})

_PERSON_CLASSIFIER_KEYS = frozenset({"dua", "thang", "do", "ke", "ten", "nguoi"})

_NON_PET_ACC = frozenset(
    {
        "tao",
        "tôi",
        "tớ",
        "mình",
        "bố",
        "ba",
        "mẹ",
        "má",
        "anh",
        "chị",
        "nó",
        "họ",
        "thằng",
        "đứa",
        "hắn",
        "người",
        "kẻ",
        "kia",
    }
)
_NON_PET_KEYS = frozenset(
    {
        "tao",
        "toi",
        "to",
        "minh",
        "bo",
        "ba",
        "me",
        "ma",
        "anh",
        "chi",
        "no",
        "ho",
        "thang",
        "dua",
        "han",
        "nguoi",
        "ke",
        "kia",
    }
)

_ANIMAL_NOUNS_ACC = frozenset(
    {
        "mèo",
        "chó",
        "gà",
        "vịt",
        "lợn",
        "heo",
        "bò",
        "trâu",
        "cá",
        "chim",
        "chuột",
        "rắn",
        "khỉ",
        "hổ",
        "ngựa",
        "dê",
        "cừu",
        "thỏ",
        "kiến",
        "muỗi",
        "ruồi",
        "nhện",
        "ếch",
        "cóc",
        "rùa",
        "cua",
        "tôm",
        "mực",
        "voi",
        "gấu",
        "sóc",
        "cáo",
        "sói",
        "nai",
        "công",
        "quạ",
        "vẹt",
        "ong",
        "bướm",
        "gián",
        "sâu",
        "ốc",
        "lừa",
    }
)
_ANIMAL_NOUN_KEYS = frozenset(text_norm.make_key(w) for w in _ANIMAL_NOUNS_ACC)

# Negations (note: "đừng" is intentionally NOT a negation here).
_NEGATION_ACC = frozenset({"không", "ko", "k", "hong", "hông", "chưa", "chẳng", "chả"})
_NEGATION_KEYS = frozenset({"khong", "ko", "k", "hong", "chua", "chang", "cha"})

_ACCENTLESS_REQUIRED_SUFFIXES = frozenset({"the", "qua", "vay"})

_ALLOWED_PREFIX_KEYS = frozenset(
    {
        "do",
        "dung",
        "co",
        "cho",
        "oi",
        "nay",
        "e",
        "that",
        "rat",
        "hoi",
        "qua",
        "lai",
        "cung",
        "la",
        "sao",
        "ma",
        "thi",
        "van",
        "cu",
        "bi",
        "dang",
        "se",
        "da",
        "nhin",
        "trong",
        "kieu",
        "nua",
        "lam",
        "chi",
    }
)


def _tokenize_clause(clause: str) -> list[str]:
    tokens: list[str] = []
    for raw in clause.split():
        cleaned = _EDGE_PUNCT_RE.sub("", raw)
        if cleaned:
            tokens.append(cleaned)
    return tokens


def _has_negation_before(
    clause_tokens: list[str],
    clause_keys: list[str],
    start_idx: int,
    is_accentless: bool,
) -> bool:
    """Check negation within up to 3 preceding tokens inside the same clause."""
    lo = max(0, start_idx - 3)
    if is_accentless:
        return any(clause_keys[i] in _NEGATION_KEYS for i in range(lo, start_idx))
    return any(clause_tokens[i] in _NEGATION_ACC for i in range(lo, start_idx))


def _is_directed_at_pet(
    clause_tokens: list[str],
    clause_keys: list[str],
    start_idx: int,
    is_accentless: bool,
) -> tuple[bool, bool]:
    """Return (targets_pet, has_pet_pronoun) based on tokens before start_idx in the clause."""
    last_subject: str | None = None
    has_pet_pronoun = False
    seen_la_after_pet = False
    other_content_seen = False

    i = 0
    while i < start_idx:
        tok = clause_tokens[i]
        key = clause_keys[i]

        # "con" + animal noun acts as an animal classifier ("con mèo ngu quá"), NOT pet.
        if key == "con" and (i + 1) < start_idx:
            next_tok = clause_tokens[i + 1]
            next_key = clause_keys[i + 1]
            is_animal = (
                next_key in _ANIMAL_NOUN_KEYS
                if is_accentless
                else next_tok in _ANIMAL_NOUNS_ACC
            )
            if is_animal:
                last_subject = "other"
                seen_la_after_pet = False
                i += 2
                continue

        if last_subject == "pet" and seen_la_after_pet and key in _PERSON_CLASSIFIER_KEYS:
            # e.g. "mày là đứa ngu", "mày là thằng ngu" -> classifier refers back to pet.
            seen_la_after_pet = False
            i += 1
            continue

        if not is_accentless and tok in _VOCATIVE_INSULT_ACC:
            last_subject = "pet"
            has_pet_pronoun = True
            seen_la_after_pet = False
            i += 1
            continue

        is_pet_pron = key in _PET_PRONOUN_KEYS if is_accentless else tok in _PET_PRONOUNS_ACC
        if is_pet_pron:
            last_subject = "pet"
            has_pet_pronoun = True
            seen_la_after_pet = False
            i += 1
            continue

        is_non_pet = key in _NON_PET_KEYS if is_accentless else tok in _NON_PET_ACC
        if is_non_pet:
            last_subject = "other"
            seen_la_after_pet = False
            i += 1
            continue

        if last_subject == "pet" and key == "la":
            seen_la_after_pet = True
            i += 1
            continue

        if key not in _ALLOWED_PREFIX_KEYS and key not in _NEGATION_KEYS:
            other_content_seen = True

        i += 1

    if last_subject == "other":
        return False, False
    if last_subject == "pet":
        return True, has_pet_pronoun
    return (not other_content_seen), False


def analyze_utterance_detailed(
    conn: sqlite3.Connection,
    text: str,
) -> tuple[float, float, int]:
    """Return (negative_strength, positive_strength, ambiguous_praise_count) aimed at the pet."""
    all_concepts = queries.get_all_concepts_for_matching(conn)
    if not all_concepts:
        return 0.0, 0.0, 0

    normalized = text_norm.normalize_text(text)
    if not normalized:
        return 0.0, 0.0, 0

    by_norm_toks: dict[tuple[str, ...], float] = {}
    by_key_toks: dict[tuple[str, ...], list[tuple[str, float]]] = {}
    has_any_valenced = False

    for norm_key, _key, display, valence in all_concepts:
        acc_toks = tuple(_tokenize_clause(text_norm.normalize_text(display) or norm_key))
        if not acc_toks:
            continue
        key_toks = tuple(text_norm.make_key(tok) for tok in acc_toks)
        val = float(valence)
        if abs(val) > 0.0:
            has_any_valenced = True
        by_norm_toks[acc_toks] = val
        by_key_toks.setdefault(key_toks, []).append((norm_key, val))

    if not has_any_valenced or not by_norm_toks:
        return 0.0, 0.0, 0

    span_lengths = sorted({len(toks) for toks in by_norm_toks}, reverse=True)
    is_accentless = text_norm.strip_accents(normalized) == normalized
    neg_total = 0.0
    pos_total = 0.0
    ambiguous_praise_count = 0

    for clause in _CLAUSE_SPLIT_RE.split(normalized):
        clause_tokens = _tokenize_clause(clause)
        if not clause_tokens:
            continue
        clause_keys = [text_norm.make_key(tok) for tok in clause_tokens]
        consumed: set[int] = set()

        for n in span_lengths:
            if n > len(clause_tokens):
                continue

            for start_idx in range(0, len(clause_tokens) - n + 1):
                if any(idx in consumed for idx in range(start_idx, start_idx + n)):
                    continue

                span_tokens = tuple(clause_tokens[start_idx : start_idx + n])
                span_keys = tuple(clause_keys[start_idx : start_idx + n])

                # Apply Slice 3b.2 pet-targeting & accentless utterance gates FIRST,
                # then choose concept via Rules 2a / 2b / 2c.
                candidate_exists = (span_tokens in by_norm_toks) or (span_keys in by_key_toks)
                if not candidate_exists:
                    continue

                if _has_negation_before(clause_tokens, clause_keys, start_idx, is_accentless):
                    continue

                targets_pet, has_pet_pronoun = _is_directed_at_pet(
                    clause_tokens,
                    clause_keys,
                    start_idx,
                    is_accentless,
                )
                if not targets_pet:
                    continue

                if is_accentless:
                    next_idx = start_idx + n
                    if not has_pet_pronoun:
                        continue
                    if next_idx >= len(clause_keys):
                        continue
                    if clause_keys[next_idx] not in _ACCENTLESS_REQUIRED_SUFFIXES:
                        continue

                resolved_valence: float | None = None
                if span_tokens in by_norm_toks:
                    # Rule 2a: exact norm_key match -> use directly, skip ambiguity check.
                    resolved_valence = by_norm_toks[span_tokens]
                elif any(text_norm.has_accents(tok) for tok in span_tokens):
                    # Rule 2c: accented input with no exact match never falls back to key.
                    resolved_valence = None
                else:
                    # Rule 2b: accentless input falls back to key ONLY if unambiguous (len == 1).
                    cands = by_key_toks.get(span_keys, [])
                    if len(cands) == 1:
                        resolved_valence = cands[0][1]

                if resolved_valence is None or resolved_valence == 0.0:
                    continue

                for idx in range(start_idx, start_idx + n):
                    consumed.add(idx)

                if resolved_valence > 0.0:
                    next_idx = start_idx + n
                    if next_idx < len(clause_tokens):
                        is_ambiguous = (
                            clause_keys[next_idx] in vitality.AMBIGUOUS_PRAISE_PARTICLE_KEYS
                            if is_accentless
                            else clause_tokens[next_idx] in vitality.AMBIGUOUS_PRAISE_PARTICLES
                        )
                        if is_ambiguous:
                            ambiguous_praise_count += 1
                            continue

                if resolved_valence < 0.0:
                    neg_total += abs(resolved_valence)
                elif resolved_valence > 0.0:
                    pos_total += resolved_valence

    return neg_total, pos_total, ambiguous_praise_count


def analyze_utterance(conn: sqlite3.Connection, text: str) -> tuple[float, float]:
    """Return (negative_strength, positive_strength) for valenced words aimed at the pet."""
    neg_total, pos_total, _ambig = analyze_utterance_detailed(conn, text)
    return neg_total, pos_total


def has_positive_concepts(conn: sqlite3.Connection) -> bool:
    """Return True if at least one concept with positive valence exists in DB."""
    return any(float(row[3]) > 0.0 for row in queries.get_all_concepts_for_matching(conn))


def compute_emotion(
    state: Mapping[str, object],
    now: float | None = None,
) -> tuple[str, list[str]]:
    """Pure function mapping state fields to (primary_emotion, tags), without mutating state."""
    stress_raw = state.get("stress", state.get("level", 0.0))
    stress = float(stress_raw if stress_raw is not None else 0.0)
    hurt = float(state.get("hurt", 0.0) or 0.0)
    scar = float(state.get("scar", 0.0) or 0.0)
    safe_streak = int(state.get("safe_streak", 0) or 0)
    soothe_mult = float(state.get("soothe_mult", 1.0) or 1.0)
    soothe_until_ts = float(state.get("soothe_until_ts", 0.0) or 0.0)
    tired = bool(state.get("tired", False))
    vui = float(state.get("vui", 0.0) or 0.0)
    to_mo = float(state.get("to_mo", 0.0) or 0.0)
    hanh_dien = float(state.get("hanh_dien", 0.0) or 0.0)
    phan_khich = float(state.get("phan_khich", 0.0) or 0.0)

    excess_hurt = hurt - scar
    if scar >= vitality.EMOTION_SCAR_FEAR_THRESHOLD and (
        stress >= vitality.EMOTION_FEAR_STRESS_THRESHOLD
        or excess_hurt >= vitality.EMOTION_FEAR_EXCESS_HURT_THRESHOLD
    ):
        primary = "so_set"
    elif stress >= vitality.STRESS_SULK_THRESHOLD:
        primary = "doi"
    elif stress >= vitality.STRESS_HURT_THRESHOLD:
        primary = "tui"
    elif stress >= vitality.STRESS_SAD_THRESHOLD:
        primary = "buon"
    elif excess_hurt < vitality.HURT_CALM_LEVEL:
        if (not tired) and phan_khich >= vitality.POSITIVE_EXCITED_THRESHOLD:
            primary = "phan_khich"
        else:
            positive_cands = [
                (val, -idx, name)
                for idx, (name, val) in enumerate(
                    (("hanh_dien", hanh_dien), ("to_mo", to_mo), ("vui", vui))
                )
                if val >= vitality.POSITIVE_ACTIVE_THRESHOLD
            ]
            if positive_cands:
                primary = max(positive_cands)[2]
            else:
                primary = "binh_thuong"
    else:
        primary = "binh_thuong"

    tags: list[str] = []
    if tired:
        tags.append("met")
    if (
        scar >= vitality.EMOTION_SCAR_TAG_THRESHOLD
        and primary != "so_set"
        and safe_streak < vitality.EMOTION_SAFE_STREAK_CALM
    ):
        tags.append("canh_giac")
    if now is not None and float(now) < soothe_until_ts and soothe_mult > 1.0:
        tags.append("dang_nguoi")
    if (
        primary not in NEGATIVE_EMOTIONS
        and safe_streak >= vitality.EMOTION_SAFE_STREAK_CALM
        and excess_hurt < vitality.HURT_CALM_LEVEL
    ):
        tags.append("yen_tam")

    return primary, tags[: vitality.EMOTION_MAX_TAGS]


def pick_positive_reply(primary: str, index: int = 0) -> str:
    """Pick a positive-mood chat_unknown reply matching primary ('vui'/'to_mo'/'hanh_dien'/'phan_khich')."""
    key = primary if primary in vitality.POSITIVE_REPLIES else "vui"
    choices = vitality.POSITIVE_REPLIES[key]
    return choices[index % len(choices)]


def pick_stress_reply(
    stress_level: float,
    index: int = 0,
    primary: str | None = None,
) -> str:
    """Pick an emotional reply for primary emotion (e.g. so_set) or stress tier."""
    tier = primary if primary in vitality.STRESS_REPLIES else vitality.get_stress_tier(stress_level)
    if tier not in vitality.STRESS_REPLIES:
        tier = "buon"
    choices = vitality.STRESS_REPLIES[tier]
    return choices[index % len(choices)]


def pick_happy_reply(index: int = 0) -> str:
    """Pick a cheerful reply after pet receives praise."""
    choices = vitality.HAPPY_REPLIES
    return choices[index % len(choices)]


def pick_sulk_idle_reply(index: int = 0) -> str:
    """Pick a reply when pet is sulking (stress >= 80) on neutral unlinked chat."""
    choices = vitality.SULK_IDLE_REPLIES
    return choices[index % len(choices)]


def pick_low_ratio_praise_reply(index: int = 0) -> str:
    """Pick a guarded reply when praise ratio is below PRAISE_HIGH_RATIO_THRESHOLD."""
    choices = vitality.LOW_RATIO_PRAISE_REPLIES
    return choices[index % len(choices)]
