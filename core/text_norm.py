"""Vietnamese-aware text normalization and utterance parsers."""

from __future__ import annotations

import re
import unicodedata

_WHITESPACE_RE = re.compile(r"\s+")
_TRAILING_PUNCT_RE = re.compile(r"[\s.!?…]+$")
_LEADING_GREETING_RE = re.compile(r"^(?:(?:chào|này|ê)\s*[,!]\s*)+", re.IGNORECASE)
_LEADING_FILLER_RE = re.compile(r"^(?:vậy|thế|còn|ờ|à|ừ)(?:\s*[,!]?\s+)", re.IGNORECASE)
_TEACH_SPLIT_RE = re.compile(r"\s+là\s+", re.IGNORECASE)
_ASK_RE = re.compile(
    r"^(.+?)\s+là\s+(?:(?:con\s+|cái\s+)?gì|ai|sao)(?:\s+(?:vậy|thế|nhỉ|ạ))*$",
    re.IGNORECASE,
)
_ASK_KNOW_RE = re.compile(
    r"^con\s+biết\s+(.+?)\s+(?:không|ko|k|hong|hông)$",
    re.IGNORECASE,
)
_ASK_INSTANCES_RE = re.compile(r"^có\s+gì\s+là\s+(.+)$", re.IGNORECASE)
_QUESTION_RHS_RE = re.compile(
    r"^(?:(?:con\s+|cái\s+)?gì|ai|sao)(?:\s+(?:vậy|thế|nhỉ|ạ))*$",
    re.IGNORECASE,
)
_EDGE_PUNCT_RE = re.compile(r"^[\W_]+|[\W_]+$", flags=re.UNICODE)
_TRAILING_FILLERS = {"đi", "thôi", "nha", "nhé", "nào", "ạ"}


def clean_display(s: str) -> str:
    """Normalize to NFC, strip BOM, trim, and collapse whitespace while keeping case and accents."""
    no_bom = s.replace("\ufeff", "")
    nfc = unicodedata.normalize("NFC", no_bom)
    return _WHITESPACE_RE.sub(" ", nfc).strip()


def normalize_text(s: str) -> str:
    """Normalize text to NFC, trim, collapse whitespace, and lowercase."""
    return clean_display(s).lower()


def strip_accents(s: str) -> str:
    """Remove Vietnamese diacritics and map đ/Đ to d/D."""
    replaced = s.replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", replaced)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def has_accents(s: str) -> bool:
    """Return True if string contains any Vietnamese diacritic or đ/Đ."""
    nfc = unicodedata.normalize("NFC", s)
    return strip_accents(nfc) != nfc


def make_key(s: str) -> str:
    """Build canonical accent-free lowercase lookup key for concepts."""
    return strip_accents(normalize_text(s))


def strip_leading_greeting(s: str) -> str:
    """Strip leading greetings like 'chào,', 'này,', 'ê,' from an utterance."""
    return _LEADING_GREETING_RE.sub("", s).strip()


def strip_question_prefix(s: str) -> str:
    """Strip leading greetings and question fillers (vậy, thế, còn, ờ, à, ừ) without emptying."""
    current = s.strip()
    while current:
        updated = _LEADING_GREETING_RE.sub("", current).strip()
        updated = _LEADING_FILLER_RE.sub("", updated).strip()
        if not updated or updated == current:
            break
        current = updated
    return current


def strip_trailing_fillers(s: str) -> str:
    """Strip trailing Vietnamese filler words (đi, thôi, nha, nhé, nào, ạ) without emptying."""
    cleaned = _TRAILING_PUNCT_RE.sub("", clean_display(s)).strip()
    if not cleaned:
        return ""

    tokens = cleaned.split()
    while len(tokens) > 1:
        tail = _EDGE_PUNCT_RE.sub("", tokens[-1]).lower()
        if tail in _TRAILING_FILLERS:
            tokens.pop()
        else:
            break

    tokens[-1] = _TRAILING_PUNCT_RE.sub("", tokens[-1]).rstrip(",")
    if not tokens[-1]:
        return cleaned
    return " ".join(tokens)


def _prepare_utterance(s: str) -> str:
    """Normalize whitespace and strip trailing sentence punctuation."""
    cleaned = clean_display(s)
    return _TRAILING_PUNCT_RE.sub("", cleaned).strip()


def parse_teach(s: str) -> tuple[str, str] | None:
    """Parse 'A là B' into (A, B), splitting at the first ' là '."""
    cleaned = clean_display(s)
    if not cleaned or cleaned.endswith("?"):
        return None

    text = _TRAILING_PUNCT_RE.sub("", cleaned).strip()
    if not text:
        return None

    parts = _TEACH_SPLIT_RE.split(text, maxsplit=1)
    if len(parts) != 2:
        return None

    a = _TRAILING_PUNCT_RE.sub("", parts[0]).strip()
    b = _TRAILING_PUNCT_RE.sub("", parts[1]).strip()
    if not a or not b:
        return None

    if _QUESTION_RHS_RE.match(b) or make_key(a) == "co gi":
        return None

    return a, b


def parse_ask(s: str) -> str | None:
    """Parse 'A là gì / là con gì / là cái gì / là ai / là sao [vậy/thế]' into A."""
    text = strip_question_prefix(_prepare_utterance(s))
    if not text:
        return None

    match = _ASK_RE.match(text)
    if not match:
        return None

    a = match.group(1).strip()
    if not a or make_key(a) == "co gi":
        return None
    return a


def parse_ask_know(s: str) -> str | None:
    """Parse 'con biết A không/ko/k/hong/hông' (with optional greeting/fillers) into A."""
    text = strip_question_prefix(_prepare_utterance(s))
    text = strip_trailing_fillers(text)
    if not text:
        return None

    match = _ASK_KNOW_RE.match(text)
    if not match:
        return None

    a = match.group(1).strip()
    return a if a else None


def parse_ask_instances(s: str) -> str | None:
    """Parse 'có gì là B' / 'có gì là B?' into B."""
    text = strip_question_prefix(_prepare_utterance(s))
    if not text:
        return None

    match = _ASK_INSTANCES_RE.match(text)
    if not match:
        return None

    b = match.group(1).strip()
    return b if b else None
