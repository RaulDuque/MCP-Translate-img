"""Conjunto D (F4-01): o gerador é determinístico, cobre os eixos e o gabarito é coerente.

Teste rápido: só gera as imagens, sem OCR nem tradução. A avaliação com o
pipeline real é ``scripts/eval_diverse.py``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import cast

from PIL import Image

from tests.diverse_set import (
    BUBBLE_BGS,
    BUBBLES,
    FORMATS,
    TEXT_STYLES,
    available_languages,
    generate,
    match_target,
)
from tests.synthetic import cer


def _digest(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}  # fmt: skip


def test_generator_is_deterministic_and_covers_every_axis(tmp_path: Path) -> None:
    first = generate(tmp_path / "a", ["en"])
    second = generate(tmp_path / "b", ["en"])
    assert first == second
    assert _digest(tmp_path / "a") == _digest(tmp_path / "b")
    items = [(page, item) for page in first["pages"] for item in page["items"]]
    assert first["unplaced_items"] == 0
    assert {p["format"] for p in first["pages"]} == set(FORMATS)
    assert {i["bubble"] for _, i in items} == set(BUBBLES)
    assert {i["bubble_bg"] for _, i in items} >= set(BUBBLE_BGS)
    assert {i["text_style"] for _, i in items} == set(TEXT_STYLES)
    standard = sum(i["standard"] for _, i in items)
    assert 0.3 <= standard / len(items) <= 0.7


def test_ground_truth_boxes_are_inside_the_page_and_have_ink(tmp_path: Path) -> None:
    truth = generate(tmp_path, ["en"])
    for page in truth["pages"]:
        image = Image.open(tmp_path / "en" / page["rel"])
        assert image.size == (page["width"], page["height"])
        boxes = []
        for item in page["items"]:
            x, y, w, h = item["text_bbox"]
            assert w > 4 and h > 4
            assert x >= 0 and y >= 0 and x + w <= image.width and y + h <= image.height
            crop = image.convert("L").crop((x, y, x + w, y + h))
            lo, hi = cast("tuple[int, int]", crop.getextrema())
            assert hi - lo > 60, f"{page['rel']}: sem contraste de tinta em {item['text']!r}"
            boxes.append((x, y, x + w, y + h))
        for i, a in enumerate(boxes):  # itens não se sobrepõem
            for b in boxes[i + 1 :]:
                assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_languages_without_font_are_skipped_and_reported(tmp_path: Path) -> None:
    ok, skipped = available_languages()
    assert {"en", "es", "pt-BR"} <= set(ok)
    truth = generate(tmp_path, ["es", "pt-BR"])
    assert truth["languages"] == ["es", "pt-BR"]
    assert {p["lang"] for p in truth["pages"]} == {"es", "pt-BR"}
    assert set(skipped) <= {"ja", "ko", "zh"}


def test_matching_assigns_units_by_overlap() -> None:
    items = [{"text_bbox": [100, 100, 80, 40]}, {"text_bbox": [400, 100, 80, 40]}]
    units = [
        {"bbox": {"x": 98, "y": 102, "width": 82, "height": 36}},
        {"bbox": {"x": 405, "y": 99, "width": 60, "height": 20}},
        {"bbox": {"x": 700, "y": 700, "width": 50, "height": 20}},
    ]
    assert match_target(items, units) == {0: [0], 1: [1]}
    assert cer("WAIT FOR ME!", "WAIT FOR ME!") == 0.0
