"""Pure utterance classification router for my_pet (no database access)."""

from __future__ import annotations

import re

from core import text_norm

_CORRECT_WRONG_RE = re.compile(r"^/sai\s+(.+)$", re.IGNORECASE)
_SET_SITUATION_RE = re.compile(r"^/tinhhuong\s+(.+)$", re.IGNORECASE)
_COMMAND_PET_RE = re.compile(r"^/bao\s+(.+)$", re.IGNORECASE)
_FORGET_CONCEPT_RE = re.compile(r"^/quen\s+(.+)$", re.IGNORECASE)
_TEACH_INSULT_RE = re.compile(r"^/chui\s+(.+)$", re.IGNORECASE)
_TEACH_PRAISE_RE = re.compile(r"^/khen\s+(.+)$", re.IGNORECASE)
_TEACH_PHRASE_RE = re.compile(r"^dạy\s+nói\s*:\s*(.+)$", re.IGNORECASE)
_TEACH_RULE_RE = re.compile(r"^nếu\s+.+?\s+thì\s+.+$", re.IGNORECASE)
_TRAILING_PUNCT_RE = re.compile(r"[\s.!?…]+$")
_EDGE_PUNCT_RE = re.compile(r"^[\W_]+|[\W_]+$", flags=re.UNICODE)
_CAUSAL_HEAD_WORDS = {"vì", "do", "tại"}
_PET_SUBJECT_PRONOUNS = {"mày", "con", "bạn", "cậu", "em", "nhóc", "bé"}
_PERSON_CLASSIFIER_HEADS = {"đứa", "thằng", "đồ", "kẻ", "tên", "người"}


def classify(text: str) -> tuple[str, object]:
    """Classify input text into (kind, payload) according to priority rules."""
    cleaned = text_norm.clean_display(text)
    if not cleaned:
        return ("chat", "")

    no_trailing = _TRAILING_PUNCT_RE.sub("", cleaned).strip()

    # 1. system: "thoát", "sao lưu"
    key = text_norm.make_key(no_trailing)
    if key == "thoat":
        return ("system", "thoát")
    if key == "sao luu":
        return ("system", "sao lưu")

    # 2. slash commands: /sai, /dung, /tinhhuong, /bao, /giu, /chieu, /luat
    wrong_match = _CORRECT_WRONG_RE.match(cleaned)
    if wrong_match:
        payload = wrong_match.group(1).strip()
        if payload:
            return ("correct_wrong", payload)

    lowered = cleaned.lower()
    if lowered == "/dung":
        return ("correct_right", "")

    sit_match = _SET_SITUATION_RE.match(cleaned)
    if sit_match:
        payload = sit_match.group(1).strip()
        if payload:
            return ("set_situation", payload)

    cmd_match = _COMMAND_PET_RE.match(cleaned)
    if cmd_match:
        payload = cmd_match.group(1).strip()
        if payload:
            return ("command_pet", payload)

    if lowered == "/giu":
        return ("rule_keep", "")
    if lowered == "/chieu":
        return ("rule_break", "")
    if lowered == "/luat":
        return ("list_rules", "")
    if lowered == "/nhatky":
        return ("diary", "")
    if lowered == "/tinhcach":
        return ("personality_show", "")
    if " ".join(lowered.split()) == "/tinhcach reset":
        return ("personality_reset", "")

    forget_match = _FORGET_CONCEPT_RE.match(cleaned)
    if forget_match:
        payload = forget_match.group(1).strip()
        if payload:
            link_pair = text_norm.parse_teach(payload)
            if link_pair is not None:
                return ("forget_link", link_pair)
            return ("forget_concept", payload)

    insult_match = _TEACH_INSULT_RE.match(cleaned)
    if insult_match:
        payload = insult_match.group(1).strip()
        if payload:
            return ("teach_insult", payload)

    praise_match = _TEACH_PRAISE_RE.match(cleaned)
    if praise_match:
        payload = praise_match.group(1).strip()
        if payload:
            return ("teach_praise", payload)

    # 3. teach_phrase: "dạy nói: <câu>"
    phrase_match = _TEACH_PHRASE_RE.match(cleaned)
    if phrase_match:
        payload = phrase_match.group(1).strip()
        if payload:
            return ("teach_phrase", payload)

    # 4. teach_rule: "nếu ... thì ..."
    if _TEACH_RULE_RE.match(no_trailing):
        return ("teach_rule", cleaned)

    # 5. ask_know: "con biết A không/ko"
    know_subject = text_norm.parse_ask_know(cleaned)
    if know_subject is not None:
        return ("ask_know", know_subject)

    # 6. ask_meaning: "A là gì / là sao ...?"
    ask_subject = text_norm.parse_ask(cleaned)
    if ask_subject is not None:
        return ("ask_meaning", ask_subject)

    # 6. ask_instances: "có gì là B?"
    ask_target = text_norm.parse_ask_instances(cleaned)
    if ask_target is not None:
        return ("ask_instances", ask_target)

    # 7. teach_meaning: "A là B" (never learn questions ending with '?', causal vì/do/tại, or pet insults)
    if not cleaned.endswith("?"):
        teach_pair = text_norm.parse_teach(cleaned)
        if teach_pair is not None:
            lhs_norm = text_norm.normalize_text(teach_pair[0])
            rhs_tokens = text_norm.normalize_text(teach_pair[1]).split()
            first_word = _EDGE_PUNCT_RE.sub("", rhs_tokens[0]) if rhs_tokens else ""
            is_pet_label = lhs_norm in _PET_SUBJECT_PRONOUNS and first_word in _PERSON_CLASSIFIER_HEADS
            if first_word not in _CAUSAL_HEAD_WORDS and not is_pet_label:
                return ("teach_meaning", teach_pair)

    # 8. chat: fallback
    return ("chat", cleaned)
