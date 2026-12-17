"""Vietnamese-aware text normalization and Slice 1 utterance parsers."""

from __future__ import annotations

import re
import unicodedata

_WHITESPACE_RE = re.compile(r"\s+")
_TRAILING_PUNCT_RE = re.compile(r"[\s.!?…]+$")
_TEACH_SPLIT_RE = re.compile(r"\s+là\s+", re.IGNORECASE)
_ASK_RE = re.compile(r"^(.+?)\s+là\s+gì$", re.IGNORECASE)
_ASK_INSTANCES_RE = re.compile(r"^có\s+gì\s+là\s+(.+)$", re.IGNORECASE)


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


def make_key(s: str) -> str:
    """Build canonical accent-free lowercase lookup key for concepts."""
    return strip_accents(normalize_text(s))


def _prepare_utterance(s: str) -> str:
    """Normalize whitespace and strip trailing sentence punctuation."""
    cleaned = clean_display(s)
    return _TRAILING_PUNCT_RE.sub("", cleaned).strip()


def parse_teach(s: str) -> tuple[str, str] | None:
    """Parse 'A là B' into (A, B), splitting at the first ' là '."""
    text = _prepare_utterance(s)
    if not text:
        return None

    parts = _TEACH_SPLIT_RE.split(text, maxsplit=1)
    if len(parts) != 2:
        return None

    a = _TRAILING_PUNCT_RE.sub("", parts[0]).strip()
    b = _TRAILING_PUNCT_RE.sub("", parts[1]).strip()
    if not a or not b:
        return None

    if make_key(b) == "gi" or make_key(a) == "co gi":
        return None

    return a, b


def parse_ask(s: str) -> str | None:
    """Parse 'A là gì' / 'A là gì?' into A."""
    text = _prepare_utterance(s)
    if not text:
        return None

    match = _ASK_RE.match(text)
    if not match:
        return None

    a = match.group(1).strip()
    if not a or make_key(a) == "co gi":
        return None
    return a


def parse_ask_instances(s: str) -> str | None:
    """Parse 'có gì là B' / 'có gì là B?' into B."""
    text = _prepare_utterance(s)
    if not text:
        return None

    match = _ASK_INSTANCES_RE.match(text)
    if not match:
        return None

    b = match.group(1).strip()
    return b if b else None
