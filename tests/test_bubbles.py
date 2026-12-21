"""Contratos de balões (Fase 4): geometria e implementação nula."""

from __future__ import annotations

import pytest
from PIL import Image

from mcp_translate_img.bubbles import (
    Bubble,
    BubbleDetector,
    BubbleShape,
    NoBubbleDetector,
    assign_regions,
)
from mcp_translate_img.models import BoundingBox, TextRegion


def reg(rid: str, x: int, y: int) -> TextRegion:
    return TextRegion(id=rid, bbox=BoundingBox(x, y, 20, 10), text="t")


def test_assign_regions_smallest_containing_bubble() -> None:
    outer = Bubble(id="b1", bbox=BoundingBox(0, 0, 300, 300), shape=BubbleShape.RECTANGULAR)
    inner = Bubble(id="b2", bbox=BoundingBox(50, 50, 100, 100), shape=BubbleShape.ROUND)
    tri = Bubble(id="b3", bbox=BoundingBox(400, 0, 100, 100), shape=BubbleShape.BURST,
                 polygon=((400, 0), (500, 0), (400, 100)))  # fmt: skip
    regions = [reg("r1", 60, 60), reg("r2", 10, 10), reg("r3", 405, 5), reg("r4", 470, 80),
               reg("r5", 900, 900)]  # fmt: skip
    assigned, loose = assign_regions([outer, inner, tri], regions)
    assert assigned == {"b1": ["r2"], "b2": ["r1"], "b3": ["r3"]}
    assert loose == ["r4", "r5"], "fora do triângulo e fora de tudo"


def test_null_detector_is_explicit() -> None:
    detector = NoBubbleDetector()
    assert isinstance(detector, BubbleDetector)
    result = detector.detect(Image.new("RGB", (10, 10)), [reg("r1", 0, 0)])
    data = result.to_dict()
    assert data["bubbles"] == [] and data["unassigned_region_ids"] == ["r1"]
    assert data["heuristic"] is True and "Fase 4" in data["warnings"][0]


def test_bubble_validation() -> None:
    with pytest.raises(ValueError):
        Bubble(id="", bbox=BoundingBox(0, 0, 1, 1))
    with pytest.raises(ValueError):
        Bubble(id="b", bbox=BoundingBox(0, 0, 1, 1), confidence=2.0)
    assert {s.value for s in BubbleShape} >= {"round", "rectangular", "irregular", "thought",
                                              "burst", "outside"}  # fmt: skip
