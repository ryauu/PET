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
        # Trợ từ bị động / tình thái / phó từ (giữ dấu)
        "bị",
        "được",
        "cũng",
        "vẫn",
        "cứ",
        "đều",
        "chỉ",
        "mới",
        "lại",
        "hãy",
        "chớ",
        "toàn",
        "thật",
        "nhất",
        "hơn",
        "nữa",
        "luôn",
        "ngay",
        "liền",
        "vừa",
        "sắp",
        "từng",
        "chả",
        # Loại từ thuần túy (giữ dấu)
        "cái",
        "chiếc",
        "cuốn",
        "quyển",
        "tờ",
        "bức",
        "viên",
        "đứa",
        "thằng",
        "kẻ",
        # Lượng từ / chỉ định (giữ dấu)
        "một",
        "những",
        "các",
        "mọi",
        "mỗi",
        "vài",
        "mấy",
        "cả",
        # Giới từ / liên từ (giữ dấu)
        "ở",
        "từ",
        "đến",
        "tới",
        "cho",
        "về",
        "bằng",
        "theo",
        "qua",
        "sang",
        "vào",
        "ra",
        "lên",
        "xuống",
        "trong",
        "ngoài",
        "trên",
        "dưới",
        "hay",
        "hoặc",
        "nhưng",
        "nên",
        "để",
        "tuy",
        "dù",
        "như",
        "lúc",
        "xong",
    }
)


def make_input_norm(text: str) -> str:
    """Normalize input while keeping accents: strip trailing fillers and map ko/k/hong/hông -> không."""
    stripped = text_norm.strip_trailing_fillers(text)
    tokens = tokenize(stripped)
    if tokens:
        mapped = ["không" if tok in _NEGATION_ALIASES else tok for tok in tokens]
        return " ".join(mapped)
    return text_norm.normalize_text(stripped)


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


def has_new_phrase_pair(conn: sqlite3.Connection, text: str) -> bool:
    """Return True if text introduces at least one unseen (context_key, next_token) pair."""
    tokens = tokenize(text)
    if not tokens:
        return False
    history: list[str] = [BOS]
    for next_tok in [*tokens, EOS]:
        max_ctx = min(3, len(history))
        for ctx_len in range(1, max_ctx + 1):
            ctx_key = _context_key(history[-ctx_len:])
            if queries.get_phrase(conn, ctx_key, next_tok) is None:
                return True
        if next_tok != EOS:
            history.append(next_tok)
    return False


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
    """Find exact or fuzzy (>=0.6 overlap, >=2 words) reply_link using two-tier lookup."""
    input_norm = make_input_norm(input_text)
    input_key = make_input_key(input_text)
    if not input_norm:
        return None, [], input_norm

    # Tier 1: exact input_norm (accent-preserving)
    linked = queries.get_best_reply_link_by_norm(conn, input_norm)
    if linked is not None:
        return linked, [], input_norm

    is_accentless_input = not text_norm.has_accents(input_norm)

    # Tier 2: accentless input only -> fallback to input_key if unambiguous
    if is_accentless_input and input_key:
        key_matches = queries.get_non_rejected_reply_links_by_key(conn, input_key)
        distinct_norms = {row_norm for row_norm, _sent, _score in key_matches}
        if len(distinct_norms) == 1:
            return key_matches[0][1], [], input_norm

    # Fuzzy Jaccard matching (2-tier)
    in_norm_tokens = input_norm.split()
    if len(in_norm_tokens) >= 2:
        all_active = queries.get_all_active_reply_links_with_norm(conn)
        input_rejected = queries.get_reply_rejected_by_norm(conn, input_norm)

        # Fuzzy Tier 1: compare accented norm word sets
        in_norm_words = set(in_norm_tokens)
        in_negs = {text_norm.make_key(w) for w in in_norm_words} & _NEGATION_KEYS
        norm_candidates: list[tuple[float, int, str]] = []
        for cand_norm, _cand_key, sentence, score in all_active:
            if sentence in input_rejected:
                continue
            cand_words = set(cand_norm.split())
            if not cand_words:
                continue
            if ({text_norm.make_key(w) for w in cand_words} & _NEGATION_KEYS) != in_negs:
                continue
            sim = len(in_norm_words & cand_words) / len(in_norm_words | cand_words)
            if sim >= FUZZY_OVERLAP_THRESHOLD:
                norm_candidates.append((-sim, -score, sentence))

        if norm_candidates:
            return min(norm_candidates)[2], [], input_norm

        # Fuzzy Tier 2: accentless input -> compare key word sets if matching source is unambiguous
        if is_accentless_input and input_key:
            in_key_words = set(input_key.split())
            key_candidates: list[tuple[str, float, int, str]] = []
            for cand_norm, cand_key, sentence, score in all_active:
                if sentence in input_rejected:
                    continue
                cand_key_words = set(cand_key.split())
                if not cand_key_words:
                    continue
                if (cand_key_words & _NEGATION_KEYS) != in_negs:
                    continue
                sim = len(in_key_words & cand_key_words) / len(in_key_words | cand_key_words)
                if sim >= FUZZY_OVERLAP_THRESHOLD:
                    key_candidates.append((cand_norm, -sim, -score, sentence))

            if len({c[0] for c in key_candidates}) == 1:
                best = min(key_candidates, key=lambda c: (c[1], c[2], c[3]))
                return best[3], [], input_norm

    return None, [], input_norm


def correct_for_input(
    conn: sqlite3.Connection,
    input_norm: str,
    wrong_text: str | None,
    right_text: str,
) -> str:
    """Reject wrong_text (if any) only for input_norm and link right_text to (input_norm, input_key)."""
    resolved_norm = text_norm.normalize_text(input_norm)
    resolved_key = text_norm.make_key(resolved_norm)
    right_clean = text_norm.clean_display(right_text)
    if resolved_norm:
        if wrong_text:
            queries.add_reply_rejected(conn, resolved_key, wrong_text, input_norm=resolved_norm)
        if right_clean:
            queries.remove_reply_rejected(conn, resolved_key, right_clean, input_norm=resolved_norm)
            queries.bump_reply_link(conn, resolved_key, right_clean, delta=1, input_norm=resolved_norm)
    return right_clean


def reinforce_for_input(
    conn: sqlite3.Connection,
    input_norm: str,
    spoken_text: str,
    used_pairs: list[tuple[str, str]],
) -> None:
    """Increase score of (input_norm, spoken_text) and reinforce used n-gram pairs."""
    resolved_norm = text_norm.normalize_text(input_norm)
    resolved_key = text_norm.make_key(resolved_norm)
    if resolved_norm and spoken_text:
        queries.remove_reply_rejected(conn, resolved_key, spoken_text, input_norm=resolved_norm)
        queries.bump_reply_link(conn, resolved_key, spoken_text, delta=1, input_norm=resolved_norm)
    if used_pairs:
        reinforce(conn, used_pairs)


def _collect_known_words(
    conn: sqlite3.Connection,
) -> tuple[set[str], dict[str, set[str]], set[str]]:
    """Collect (known_norms, key_to_norms, phrase_only_keys) from concepts, reply_links, phrase_memory."""
    known_norms: set[str] = set()
    key_to_norms: dict[str, set[str]] = {}

    def _register_norm(norm_str: str) -> None:
        if not norm_str:
            return
        known_norms.add(norm_str)
        k = text_norm.make_key(norm_str)
        if k:
            key_to_norms.setdefault(k, set()).add(norm_str)
        for part in norm_str.split():
            known_norms.add(part)
            pk = text_norm.make_key(part)
            if pk:
                key_to_norms.setdefault(pk, set()).add(part)

    for norm_key, _ckey in queries.get_all_concept_norm_keys_and_keys(conn):
        _register_norm(norm_key)

    for input_norm, _input_key in queries.get_all_reply_input_pairs(conn):
        _register_norm(input_norm)

    for next_tok in queries.get_all_phrase_next_tokens(conn):
        cleaned = text_norm.normalize_text(next_tok)
        if cleaned and cleaned not in (BOS, EOS):
            _register_norm(cleaned)

    phrase_only_keys: set[str] = set()
    for pkey in queries.get_all_phrase_context_keys(conn):
        for part in pkey.split():
            if part not in (BOS, EOS):
                phrase_only_keys.add(part)

    return known_norms, key_to_norms, phrase_only_keys


def _is_in_two_tier_set(
    norm_str: str,
    exact_norms: set[str],
    key_to_norms: dict[str, set[str]],
    accentless_extra_keys: set[str] | None = None,
) -> bool:
    if not norm_str:
        return True
    if norm_str in exact_norms:
        return True
    if text_norm.has_accents(norm_str):
        return False
    key = text_norm.make_key(norm_str)
    if not key:
        return True
    cands = key_to_norms.get(key, set())
    if len(cands) == 1:
        return True
    if not cands and accentless_extra_keys and key in accentless_extra_keys:
        return True
    return False


def find_unknown_word(
    conn: sqlite3.Connection,
    text: str,
    skip_keys: set[str] | None = None,
) -> str | None:
    """Return the first unknown single word (k=1) or 2-word compound (k=2), skipping runs >=3."""
    normalized = text_norm.normalize_text(text)
    if not normalized:
        return None

    known_norms, key_to_norms, phrase_only_keys = _collect_known_words(conn)
    skip_norms: set[str] = set()
    skip_key_to_norms: dict[str, set[str]] = {}
    if skip_keys:
        for sk in skip_keys:
            sn = text_norm.normalize_text(sk)
            if sn:
                skip_norms.add(sn)
                skey = text_norm.make_key(sn)
                if skey:
                    skip_key_to_norms.setdefault(skey, set()).add(sn)

    clause_split_re = re.compile(r"[,.;!?]+")

    def _emit_run(run: list[str]) -> str | None:
        if len(run) == 1:
            candidate = run[0]
        elif len(run) == 2:
            candidate = f"{run[0]} {run[1]}"
        else:
            return None

        cand_norm = text_norm.normalize_text(candidate)
        if not cand_norm:
            return None
        if skip_norms and _is_in_two_tier_set(cand_norm, skip_norms, skip_key_to_norms):
            return None
        return candidate

    for clause in clause_split_re.split(normalized):
        tokens = tokenize(clause)
        if not tokens:
            continue

        run: list[str] = []
        for tok in tokens:
            wkey = text_norm.make_key(tok)
            is_known = _is_in_two_tier_set(
                tok,
                known_norms,
                key_to_norms,
                accentless_extra_keys=phrase_only_keys,
            )
            is_boundary = tok in IGNORED_WORDS or tok.isdigit() or not wkey or is_known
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


def is_new_reply_link(conn: sqlite3.Connection, input_norm: str, right_text: str) -> bool:
    """Return True if (input_norm, right_text) does not yet exist in reply_links."""
    resolved_norm = text_norm.normalize_text(input_norm)
    resolved_key = text_norm.make_key(resolved_norm)
    right_clean = text_norm.clean_display(right_text)
    if not resolved_norm or not right_clean:
        return False
    return (
        queries.get_reply_link_score(
            conn,
            resolved_key,
            right_clean,
            input_norm=resolved_norm,
        )
        is None
    )


def is_reply_confirmed(conn: sqlite3.Connection, input_text: str, reply_text: str) -> bool:
    """Return True if exact accent-preserving (make_input_norm(input_text), reply_text) is confirmed."""
    resolved_norm = make_input_norm(input_text)
    reply_clean = text_norm.clean_display(reply_text)
    if not resolved_norm or not reply_clean:
        return False
    resolved_key = text_norm.make_key(resolved_norm)
    score = queries.get_reply_link_score(
        conn,
        resolved_key,
        reply_clean,
        input_norm=resolved_norm,
    )
    if score is None or score < 1:
        return False
    return not queries.is_reply_rejected(
        conn,
        resolved_key,
        reply_clean,
        input_norm=resolved_norm,
    )
