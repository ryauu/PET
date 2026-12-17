"""N-gram phrase learning, backoff generation, and reinforcement/inhibition (no SQL)."""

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


def _context_key(tokens: list[str]) -> str:
    """Convert a context window of tokens into an accent-free key joined by single spaces."""
    return " ".join(text_norm.make_key(tok) for tok in tokens)


def learn_sentence(
    conn: sqlite3.Connection,
    text: str,
    weight: int = 1,
) -> list[tuple[str, str]]:
    """Learn context windows of length 1..3 for each token in text (including EOS)."""
    tokens = tokenize(text)
    if not tokens:
        return []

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
) -> tuple[str | None, list[tuple[str, str]]]:
    """Generate a sentence using 3->2->1 backoff over phrase_memory.

    Candidate score is (count - 2 * inhibited), requiring score > 0.
    Tie-breaks by higher count, then lexicographically by next_token.
    """
    if max_tokens <= 0:
        return None, []

    history: list[str] = [BOS]
    output_tokens: list[str] = []
    used_pairs: list[tuple[str, str]] = []

    while len(output_tokens) < max_tokens:
        chosen_pair: tuple[str, str] | None = None
        max_ctx = min(3, len(history))

        for ctx_len in range(max_ctx, 0, -1):
            ctx_key = _context_key(history[-ctx_len:])
            candidates = queries.get_phrase_candidates(conn, ctx_key)
            scored = [
                (count - 2 * inhibited, count, next_tok)
                for next_tok, count, inhibited in candidates
                if (count - 2 * inhibited) > 0
            ]
            if scored:
                _, _, best_tok = min(scored, key=lambda item: (-item[0], -item[1], item[2]))
                chosen_pair = (ctx_key, best_tok)
                break

        if chosen_pair is None:
            break

        used_pairs.append(chosen_pair)
        _, chosen_tok = chosen_pair
        if chosen_tok == EOS:
            break

        output_tokens.append(chosen_tok)
        history.append(chosen_tok)

    if not output_tokens:
        return None, []

    return " ".join(output_tokens), used_pairs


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
    used_pairs: list[tuple[str, str]],
    right_text: str,
) -> list[tuple[str, str]]:
    """Penalize used_pairs from the wrong reply and learn right_text with weight=2."""
    penalize(conn, used_pairs)
    return learn_sentence(conn, right_text, weight=2)
