"""Renderer-agnostic BodyState data contract and BodyRenderer protocol (no Tkinter, no SQL)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class BodyState:
    """Pure 6-field expression contract + bubble state pushed from core to any renderer."""

    expression: str
    eyes: str
    mouth: str
    posture: str
    brow: str
    aura: str
    bubble_text: str | None = None
    bubble_kind: str = "info"
    bubble_data: str | None = None
    primary: str = "binh_thuong"
    tags: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        """Serialize BodyState to a JSON-friendly dictionary."""
        return {
            "expression": self.expression,
            "eyes": self.eyes,
            "mouth": self.mouth,
            "posture": self.posture,
            "brow": self.brow,
            "aura": self.aura,
            "bubble_text": self.bubble_text,
            "bubble_kind": self.bubble_kind,
            "bubble_data": self.bubble_data,
            "primary": self.primary,
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> BodyState:
        """Construct BodyState from a serialized mapping."""
        raw_tags = data.get("tags", ())
        tags_tuple = tuple(str(t) for t in raw_tags) if isinstance(raw_tags, (list, tuple)) else ()
        bubble_raw = data.get("bubble_text")
        data_raw = data.get("bubble_data")
        return cls(
            expression=str(data.get("expression", "neutral")),
            eyes=str(data.get("eyes", "normal")),
            mouth=str(data.get("mouth", "neutral")),
            posture=str(data.get("posture", "upright")),
            brow=str(data.get("brow", "neutral")),
            aura=str(data.get("aura", "none")),
            bubble_text=None if bubble_raw is None else str(bubble_raw),
            bubble_kind=str(data.get("bubble_kind", "info")),
            bubble_data=None if data_raw is None else str(data_raw),
            primary=str(data.get("primary", "binh_thuong")),
            tags=tags_tuple,
        )

    @classmethod
    def from_expression_dict(
        cls,
        expr: Mapping[str, object],
        *,
        bubble_text: str | None = None,
        bubble_kind: str = "info",
        bubble_data: str | None = None,
    ) -> BodyState:
        """Build BodyState from expressions.get_expression() output."""
        raw_tags = expr.get("tags", ())
        tags_tuple = tuple(str(t) for t in raw_tags) if isinstance(raw_tags, (list, tuple)) else ()
        return cls(
            expression=str(expr.get("expression", "neutral")),
            eyes=str(expr.get("eyes", "normal")),
            mouth=str(expr.get("mouth", "neutral")),
            posture=str(expr.get("posture", "upright")),
            brow=str(expr.get("brow", "neutral")),
            aura=str(expr.get("aura", "none")),
            bubble_text=bubble_text,
            bubble_kind=bubble_kind,
            bubble_data=bubble_data,
            primary=str(expr.get("primary", "binh_thuong")),
            tags=tags_tuple,
        )


@runtime_checkable
class BodyRenderer(Protocol):
    """Abstract body renderer interface; core pushes BodyState without knowing implementation."""

    def render(self, state: BodyState) -> None: ...

    def run(self) -> None: ...

    def close(self) -> None: ...
