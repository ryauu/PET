"""N-gram phrase learning, backtracking generation, and rejection/reinforcement (no SQL)."""

from __future__ import annotations

import re
import sqlite3

from core import text_norm
from storage import queries

BOS = "<s>"
EOS = "</s>"

_EDGE_PUNCT_RE = re.compile(r"^[\W_]+|[\W_]+$", flags=re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Lowercase while preserving Vietnamese accents, split on whitespace, and strip edge punctuation."""
    normalized = text_norm.normalize_text(text)
    if not normalized:
        return []

    tokens: list[str] = []
    for raw_tok in normalized.split():
        cleaned = _EDGE_PUNCT_RE.sub("", raw_tok)
        if cleaned:
            tokens.append(cleaned)
    return tokens


def canonical_sentence(text: str) -> str:
    """Return tokenized canonical sentence string used for phrase_rejected."""
    return " ".join(tokenize(text))


_NEGATION_ALIASES = {"ko", "k", "hong", "hông"}
_NEGATION_KEYS = {"khong", "chua", "chang"}
FUZZY_OVERLAP_THRESHOLD = 0.6

# Danh sách từ đệm, thán từ, đại từ và từ chức năng được bỏ qua khi tìm từ lạ.
IGNORED_WORDS: frozenset[str] = frozenset(
    {
        "ừ",
        "ờ",
        "à",
        "ơi",
        "dạ",
        "vâng",
        "nhé",
        "nha",
        "nào",
        "ạ",
        "đi",
        "thôi",
        "thế",
        "vậy",
        "còn",
        "nhỉ",
        "chào",
        "xin",
        "alo",
        "haha",
        "hihi",
        "mày",
        "tao",
        "tôi",
        "mình",
        "bạn",
        "con",
        "ba",
        "bố",
        "mẹ",
        "má",
        "anh",
        "chị",
        "em",
        "cậu",
        "tớ",
        "chú",
        "cô",
        "ông",
        "bà",
        "nó",
        "họ",
        "không",
        "ko",
        "k",
        "hong",
        "hông",
        "chưa",
        "chẳng",
        "đừng",
        "rồi",
        "quá",
        "lắm",
        "rất",
        "hơi",
        "có",
        "là",
        "thì",
        "mà",
        "với",
        "và",
        "của",
        "này",
        "kia",
        "đó",
        "đây",
        "vì",
        "do",
        "tại",
        "sao",
        "gì",
        "ai",
        "đâu",
        "khi",
        "nếu",
        "đang",
        "sẽ",
        "đã",
    }
)


def make_input_key(text: str) -> str:
    """Normalize input into accent-free key: strip trailing fillers and map ko/k/hong/hông -> khong."""
    stripped = text_norm.strip_trailing_fillers(text)
    tokens = tokenize(stripped)
    if tokens:
        mapped = [
            "khong" if tok in _NEGATION_ALIASES else text_norm.make_key(tok)
            for tok in tokens
        ]
        return " ".join(mapped)
    return text_norm.make_key(stripped)


def _context_key(tokens: list[str]) -> str:
    """Convert a context window of tokens into an accent-free key joined by single spaces."""
    return " ".join(text_norm.make_key(tok) for tok in tokens)


def learn_sentence(
    conn: sqlite3.Connection,
    text: str,
    weight: int = 1,
) -> list[tuple[str, str]]:
    """Learn context windows of length 1..3 for each token in text (including EOS).

    Re-learning a sentence removes it from phrase_rejected if present.
    """
    tokens = tokenize(text)
    if not tokens:
        return []

    queries.remove_rejected_phrase(conn, " ".join(tokens))

    history: list[str] = [BOS]
    recorded: list[tuple[str, str]] = []

    for next_tok in [*tokens, EOS]:
        max_ctx = min(3, len(history))
        for ctx_len in range(1, max_ctx + 1):
            ctx_key = _context_key(history[-ctx_len:])
            queries.bump_phrase(conn, ctx_key, next_tok, delta=weight)
            recorded.append((ctx_key, next_tok))
        if next_tok != EOS:
            history.append(next_tok)

    return recorded


def generate(
    conn: sqlite3.Connection,
    max_tokens: int = 15,
    max_steps: int = 200,
    extra_rejected: set[str] | None = None,
) -> tuple[str | None, list[tuple[str, str]]]:
    """Generate a sentence using 3->2->1 backoff with DFS backtracking.

    Candidates are ordered per context length by highest (count - 2 * inhibited) > 0,
    then higher count, then lexicographically by next_token. Complete sentences
    present in phrase_rejected (or extra_rejected) are skipped by backtracking.
    """
    if max_tokens <= 0 or max_steps <= 0:
        return None, []

    rejected = queries.get_rejected_phrases(conn)
    if extra_rejected:
        rejected = rejected | extra_rejected
    cand_cache: dict[str, list[tuple[str, int, int]]] = {}
    steps = 0

    def _get_candidates(ctx_key: str) -> list[tuple[str, int, int]]:
        if ctx_key not in cand_cache:
            cand_cache[ctx_key] = queries.get_phrase_candidates(conn, ctx_key)
        return cand_cache[ctx_key]

    def _ordered_choices(history: list[str]) -> list[tuple[str, str]]:
        choices: list[tuple[str, str]] = []
        seen_tokens: set[str] = set()
        max_ctx = min(3, len(history))

        for ctx_len in range(max_ctx, 0, -1):
            ctx_key = _context_key(history[-ctx_len:])
            scored = [
                (count - 2 * inhibited, count, next_tok)
                for next_tok, count, inhibited in _get_candidates(ctx_key)
                if (count - 2 * inhibited) > 0
            ]
            scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
            for _, _, next_tok in scored:
                if next_tok not in seen_tokens:
                    seen_tokens.add(next_tok)
                    choices.append((ctx_key, next_tok))
        return choices

    def _dfs(
        history: list[str],
        output_tokens: list[str],
        used_pairs: list[tuple[str, str]],
    ) -> tuple[str, list[tuple[str, str]]] | None:
        nonlocal steps

        if len(output_tokens) >= max_tokens:
            sentence = " ".join(output_tokens)
            return (sentence, used_pairs) if sentence not in rejected else None

        if steps >= max_steps:
            return None
        steps += 1

        choices = _ordered_choices(history)
        if not choices:
            if output_tokens:
                sentence = " ".join(output_tokens)
                return (sentence, used_pairs) if sentence not in rejected else None
            return None

        for ctx_key, next_tok in choices:
            if steps >= max_steps:
                return None

            if next_tok == EOS:
                if not output_tokens:
                    continue
                sentence = " ".join(output_tokens)
                if sentence not in rejected:
                    return sentence, [*used_pairs, (ctx_key, EOS)]
                continue

            result = _dfs(
                [*history, next_tok],
                [*output_tokens, next_tok],
                [*used_pairs, (ctx_key, next_tok)],
            )
            if result is not None:
                return result

        return None

    found = _dfs([BOS], [], [])
    if found is None:
        return None, []
    return found


def reject_sentence(conn: sqlite3.Connection, text: str) -> None:
    """Add tokenized sentence to phrase_rejected without modifying phrase_memory."""
    sentence = canonical_sentence(text)
    if sentence:
        queries.add_rejected_phrase(conn, sentence)


def penalize(conn: sqlite3.Connection, used_pairs: list[tuple[str, str]]) -> None:
    """Inhibit each (context_key, next_token) pair used in the penalized utterance."""
    for ctx_key, next_tok in used_pairs:
        queries.inhibit_phrase(conn, ctx_key, next_tok)


def reinforce(conn: sqlite3.Connection, used_pairs: list[tuple[str, str]]) -> None:
    """Reinforce each (context_key, next_token) pair used in a positively confirmed utterance."""
    for ctx_key, next_tok in used_pairs:
        queries.bump_phrase(conn, ctx_key, next_tok, delta=1)


def correct(
    conn: sqlite3.Connection,
    wrong_text: str,
    right_text: str,
) -> list[tuple[str, str]]:
    """Reject wrong_text as a full sentence and learn right_text with weight=2."""
    reject_sentence(conn, wrong_text)
    return learn_sentence(conn, right_text, weight=2)


def reply_for_input(
    conn: sqlite3.Connection,
    input_text: str,
) -> tuple[str | None, list[tuple[str, str]], str]:
    """Find exact or fuzzy (>=0.6 word overlap, >=2 words) reply_link for input_text."""
    input_key = make_input_key(input_text)
    if not input_key:
        return None, [], input_key

    linked = queries.get_best_reply_link(conn, input_key)
    if linked is not None:
        return linked, [], input_key

    in_tokens = input_key.split()
    if len(in_tokens) >= 2:
        in_words = set(in_tokens)
        in_negs = in_words & _NEGATION_KEYS
        input_rejected = queries.get_reply_rejected(conn, input_key)
        candidates: list[tuple[float, int, str]] = []

        for cand_key, sentence, score in queries.get_active_reply_links(conn):
            if sentence in input_rejected:
                continue
            cand_words = set(cand_key.split())
            if not cand_words:
                continue
            if (cand_words & _NEGATION_KEYS) != in_negs:
                continue
            sim = len(in_words & cand_words) / len(in_words | cand_words)
            if sim >= FUZZY_OVERLAP_THRESHOLD:
                candidates.append((-sim, -score, sentence))

        if candidates:
            _, _, best_sentence = min(candidates)
            return best_sentence, [], input_key

    return None, [], input_key


def correct_for_input(
    conn: sqlite3.Connection,
    input_key: str,
    wrong_text: str | None,
    right_text: str,
) -> str:
    """Reject wrong_text (if any) only for input_key and link right_text to input_key."""
    right_clean = text_norm.clean_display(right_text)
    if input_key:
        if wrong_text:
            queries.add_reply_rejected(conn, input_key, wrong_text)
        if right_clean:
            queries.remove_reply_rejected(conn, input_key, right_clean)
            queries.bump_reply_link(conn, input_key, right_clean, delta=1)
    return right_clean


def reinforce_for_input(
    conn: sqlite3.Connection,
    input_key: str,
    spoken_text: str,
    used_pairs: list[tuple[str, str]],
) -> None:
    """Increase score of (input_key, spoken_text) and reinforce used n-gram pairs."""
    if input_key and spoken_text:
        queries.remove_reply_rejected(conn, input_key, spoken_text)
        queries.bump_reply_link(conn, input_key, spoken_text, delta=1)
    if used_pairs:
        reinforce(conn, used_pairs)


def _collect_known_keys(conn: sqlite3.Connection) -> set[str]:
    known_keys: set[str] = set()
    for ckey in queries.get_all_concept_keys(conn):
        known_keys.add(ckey)
        known_keys.update(ckey.split())

    for skey in queries.get_all_learned_sentence_keys(conn):
        for part in skey.split():
            if part not in (BOS, EOS):
                known_keys.add(part)
    return known_keys


def find_unknown_word(
    conn: sqlite3.Connection,
    text: str,
    skip_keys: set[str] | None = None,
) -> str | None:
    """Return the first unknown single word (k=1) or 2-word compound (k=2), skipping runs >=3."""
    normalized = text_norm.normalize_text(text)
    if not normalized:
        return None

    known_keys = _collect_known_keys(conn)
    clause_split_re = re.compile(r"[,.;!?]+")

    def _emit_run(run: list[str]) -> str | None:
        if len(run) == 1:
            candidate = run[0]
        elif len(run) == 2:
            candidate = f"{run[0]} {run[1]}"
        else:
            return None

        cand_key = text_norm.make_key(candidate)
        if not cand_key or (skip_keys and cand_key in skip_keys):
            return None
        return candidate

    for clause in clause_split_re.split(normalized):
        tokens = tokenize(clause)
        if not tokens:
            continue

        run: list[str] = []
        for tok in tokens:
            wkey = text_norm.make_key(tok)
            is_boundary = tok in IGNORED_WORDS or tok.isdigit() or not wkey or wkey in known_keys
            if is_boundary:
                if run:
                    found = _emit_run(run)
                    if found is not None:
                        return found
                    run = []
            else:
                run.append(tok)

        if run:
            found = _emit_run(run)
            if found is not None:
                return found

    return None
