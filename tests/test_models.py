from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_translate_img.models import (
    BoundingBox,
    ImageFormat,
    ImageJob,
    InputKind,
    RegionType,
    RenderResult,
    TextRegion,
    TranslationUnit,
    normalize_language_tag,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("en", "en"),
        ("PT-br", "pt-BR"),
        ("pt_BR", "pt-BR"),
        ("zh-hans", "zh-Hans"),
        ("es-419", "es-419"),
    ],
)
def test_language_tag_normalization(raw: str, expected: str) -> None:
    assert normalize_language_tag(raw) == expected


@pytest.mark.parametrize("raw", ["", "portuguese", "p", "pt-BRA", "pt--BR", "12"])
def test_language_tag_rejects_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_language_tag(raw)


def test_bounding_box_validation_and_contains() -> None:
    outer = BoundingBox(0, 0, 100, 100)
    assert outer.contains(BoundingBox(10, 10, 20, 20))
    assert not outer.contains(BoundingBox(90, 90, 20, 20))
    assert outer.area == 10_000
    with pytest.raises(ValueError):
        BoundingBox(0, 0, 0, 10)
    with pytest.raises(ValueError):
        BoundingBox(-1, 0, 10, 10)


def test_image_job_normalizes_and_serializes(tmp_path: Path) -> None:
    job = ImageJob(
        source=tmp_path / "a.png",
        input_kind=InputKind.IMAGE,
        output=tmp_path / "out",
        target_language="pt-br",
        source_language="EN",
        image_format=ImageFormat.PNG,
        width=10,
        height=20,
    )
    assert job.target_language == "pt-BR"
    assert job.source_language == "en"
    data = json.loads(json.dumps(job.to_dict()))
    assert data["input_kind"] == "image"
    assert data["image_format"] == "png"


def test_image_job_rejects_inconsistent_data(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="image_format"):
        ImageJob(source=tmp_path, input_kind=InputKind.IMAGE, output=tmp_path, target_language="en")
    with pytest.raises(ValueError, match="juntos"):
        ImageJob(
            source=tmp_path,
            input_kind=InputKind.DIRECTORY,
            output=tmp_path,
            target_language="en",
            width=10,
        )


def test_text_region_validation() -> None:
    region = TextRegion(id="r1", bbox=BoundingBox(1, 2, 3, 4), confidence=0.9, language="EN")
    assert region.region_type is RegionType.UNKNOWN
    assert region.language == "en"
    assert region.to_dict()["bbox"] == {"x": 1, "y": 2, "width": 3, "height": 4}
    with pytest.raises(ValueError):
        TextRegion(id="r1", bbox=BoundingBox(0, 0, 1, 1), confidence=1.5)
    with pytest.raises(ValueError):
        TextRegion(id="", bbox=BoundingBox(0, 0, 1, 1))
    with pytest.raises(ValueError):
        TextRegion(id="r", bbox=BoundingBox(0, 0, 1, 1), polygon=((0, 0), (1, 1)))


def test_translation_unit_untranslated_by_default() -> None:
    unit = TranslationUnit(
        region_ids=("r1", "r2"), source_text="hi", source_language="en", target_language="pt-BR"
    )
    assert not unit.is_translated
    assert unit.translation is None
    with pytest.raises(ValueError):
        TranslationUnit(
            region_ids=(), source_text="", source_language="en", target_language="pt-BR"
        )
    with pytest.raises(ValueError):
        TranslationUnit(
            region_ids=("a", "a"), source_text="", source_language="en", target_language="pt-BR"
        )


def test_render_result_protects_original(tmp_path: Path) -> None:
    src = tmp_path / "a.png"
    with pytest.raises(ValueError, match="original"):
        RenderResult(source=src, destination=src)
    ok = RenderResult(source=src, destination=tmp_path / "out" / "a.png")
    assert not ok.needs_review
    flagged = RenderResult(
        source=src,
        destination=tmp_path / "b.png",
        processed_region_ids=("r1",),
        overflow_region_ids=("r1",),
    )
    assert flagged.needs_review
    with pytest.raises(ValueError, match="não processadas"):
        RenderResult(source=src, destination=tmp_path / "b.png", overflow_region_ids=("x",))
