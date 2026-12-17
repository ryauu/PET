"""Emotion analysis for valenced words and pet-directed targeting (no SQL)."""

from __future__ import annotations

import re
import sqlite3

from core import text_norm
from mind import vitality
from storage import queries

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


def analyze_utterance(conn: sqlite3.Connection, text: str) -> tuple[float, float]:
    """Return (negative_strength, positive_strength) for valenced words aimed at the pet."""
    valenced = queries.get_valenced_concepts(conn)
    if not valenced:
        return 0.0, 0.0

    normalized = text_norm.normalize_text(text)
    if not normalized:
        return 0.0, 0.0

    entries: list[tuple[list[str], list[str], float]] = []
    for _key, display, valence in valenced:
        acc_toks = _tokenize_clause(text_norm.normalize_text(display))
        if not acc_toks:
            continue
        key_toks = [text_norm.make_key(tok) for tok in acc_toks]
        entries.append((acc_toks, key_toks, float(valence)))

    entries.sort(key=lambda item: (-len(item[0]), -len(" ".join(item[0]))))

    is_accentless = text_norm.strip_accents(normalized) == normalized
    neg_total = 0.0
    pos_total = 0.0

    for clause in _CLAUSE_SPLIT_RE.split(normalized):
        clause_tokens = _tokenize_clause(clause)
        if not clause_tokens:
            continue
        clause_keys = [text_norm.make_key(tok) for tok in clause_tokens]
        consumed: set[int] = set()

        for acc_toks, key_toks, valence in entries:
            n = len(acc_toks)
            if n > len(clause_tokens):
                continue

            for start_idx in range(0, len(clause_tokens) - n + 1):
                if any(idx in consumed for idx in range(start_idx, start_idx + n)):
                    continue

                matched = (
                    clause_keys[start_idx : start_idx + n] == key_toks
                    if is_accentless
                    else clause_tokens[start_idx : start_idx + n] == acc_toks
                )
                if not matched:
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

                for idx in range(start_idx, start_idx + n):
                    consumed.add(idx)

                if valence > 0.0:
                    next_idx = start_idx + n
                    if next_idx < len(clause_tokens):
                        is_ambiguous = (
                            clause_keys[next_idx] in vitality.AMBIGUOUS_PRAISE_PARTICLE_KEYS
                            if is_accentless
                            else clause_tokens[next_idx] in vitality.AMBIGUOUS_PRAISE_PARTICLES
                        )
                        if is_ambiguous:
                            continue

                if valence < 0.0:
                    neg_total += abs(valence)
                elif valence > 0.0:
                    pos_total += valence

    return neg_total, pos_total


def pick_stress_reply(stress_level: float, index: int = 0) -> str:
    """Pick an emotional reply for the current stress tier (buon / tui / doi)."""
    tier = vitality.get_stress_tier(stress_level)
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
