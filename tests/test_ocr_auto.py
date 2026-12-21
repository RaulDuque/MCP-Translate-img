"""Seleção automática do reconhecedor (perfil ``auto``) com motores falsos."""

from __future__ import annotations

from typing import Any

from PIL import Image

from mcp_translate_img.models import BoundingBox, OcrResult, TextRegion
from mcp_translate_img.ocr.auto import AutoOcrEngine, iou, merge_readings, profile_for_language


def reg(x: int, y: int, text: str, conf: float) -> TextRegion:
    return TextRegion(id="r", bbox=BoundingBox(x, y, 100, 30), text=text, confidence=conf)


class Fixed:
    def __init__(self, regions: list[TextRegion], label: str) -> None:
        self.regions = regions
        self.label = label
        self.calls = 0

    def read(self, image: Image.Image) -> OcrResult:
        self.calls += 1
        return OcrResult(regions=tuple(self.regions), width=500, height=500, elapsed_seconds=0.1)

    def describe(self) -> dict[str, Any]:
        return {"name": self.label}


IMG = Image.new("RGB", (500, 500), "white")


def test_iou() -> None:
    a = BoundingBox(0, 0, 10, 10)
    assert iou(a, a) == 1.0
    assert iou(a, BoundingBox(20, 20, 5, 5)) == 0.0
    assert round(iou(a, BoundingBox(5, 0, 10, 10)), 3) == round(50 / 150, 3)


def test_confident_page_skips_second_pass() -> None:
    primary = Fixed([reg(10, 10, "大丈夫？", 0.99), reg(10, 100, "HELLO", 0.98)], "multi")
    korean = Fixed([], "korean")
    engine = AutoOcrEngine(lambda: primary, lambda: korean)
    result = engine.read(IMG)
    assert [r.text for r in result.regions] == ["大丈夫？", "HELLO"]
    assert korean.calls == 0 and engine.second_passes == 0
    assert result.engine["selection"] == "primary"


def test_mixed_page_best_reading_per_region() -> None:
    primary = Fixed([reg(10, 10, "¿o", 0.63), reg(10, 100, "WHERE ARE YOU GOING?", 1.0),
                     reg(10, 200, "！", 0.65)], "multi")  # fmt: skip
    korean = Fixed([reg(12, 11, "러어군", 0.49), reg(10, 100, "WHERE ARE YOU GOING?", 0.99),
                    reg(11, 200, "빨리 도망쳐!", 0.98), reg(10, 300, "고마워.", 0.97)],
                   "korean")  # fmt: skip
    engine = AutoOcrEngine(lambda: primary, lambda: korean)
    result = engine.read(IMG)
    assert [r.text for r in result.regions] == [
        "¿o", "WHERE ARE YOU GOING?", "빨리 도망쳐!", "고마워.",
    ]  # fmt: skip
    assert [r.id for r in result.regions] == ["r001", "r002", "r003", "r004"]
    assert result.engine == {"selection": "compared", "suspicious": 2, "empty_primary": False,
                             "kept_primary": 2, "replaced": 1, "added": 1,
                             "below_min_score": 0}  # fmt: skip
    assert any("segunda leitura" in w for w in result.warnings)


def test_empty_primary_triggers_second_pass_and_min_score_applies_after() -> None:
    primary = Fixed([], "multi")
    korean = Fixed([reg(10, 10, "지금 뭐 하는 거야?", 0.99), reg(10, 100, "o", 0.2)], "korean")
    engine = AutoOcrEngine(lambda: primary, lambda: korean, min_score=0.3)
    result = engine.read(IMG)
    assert [r.text for r in result.regions] == ["지금 뭐 하는 거야?"]
    assert result.engine["below_min_score"] == 0, "região fraca nunca entrou (< suspicious)"
    low = Fixed([reg(10, 10, "x", 0.1), reg(10, 100, "OK", 0.9)], "multi")
    alone = AutoOcrEngine(lambda: low, None, min_score=0.3)
    result = alone.read(IMG)
    assert [r.text for r in result.regions] == ["OK"]
    assert result.engine["below_min_score"] == 1
    assert any("models prepare --profile korean" in w for w in result.warnings)


def test_secondary_needs_margin_to_win() -> None:
    primary, secondary = [reg(0, 0, "A", 0.70)], [reg(0, 0, "B", 0.73)]
    regions, stats = merge_readings(tuple(primary), tuple(secondary))
    assert regions[0].text == "A" and stats["replaced"] == 0


def test_profile_for_language() -> None:
    assert profile_for_language("ko") == "korean"
    assert profile_for_language("ko-KR") == "korean"
    assert profile_for_language("ja") == "multi"
    assert profile_for_language(None) == "multi"
