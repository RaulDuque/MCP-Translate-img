from __future__ import annotations

import itertools

import pytest

from mcp_translate_img.layout import GROUPING_METHOD, group_regions, join_lines, region_orientation
from mcp_translate_img.models import BoundingBox, TextRegion


def r(
    rid: str, x: int, y: int, w: int, h: int, text: str = "texto", conf: float = 0.9
) -> TextRegion:
    return TextRegion(id=rid, bbox=BoundingBox(x, y, w, h), text=text, confidence=conf)


def test_lines_of_same_balloon_grouped_in_order() -> None:
    # Ordem de entrada embaralhada; linhas do balão real "NAH, / I'D / WIN."
    regions = [
        r("c", 528, 171, 124, 55, "WIN."),
        r("a", 530, 82, 124, 65, "NAH,"),
        r("b", 535, 123, 100, 61, "I'D"),
    ]
    result = group_regions(regions)
    assert len(result.groups) == 1
    group = result.groups[0]
    assert group.region_ids == ("a", "b", "c")
    assert group.text == "NAH,\nI'D\nWIN."
    assert group.method == GROUPING_METHOD
    assert group.confidence == 0.9
    assert [x.reading_order for x in result.regions] == [1, 2, 3]
    assert all(x.group_id == group.id for x in result.regions)
    assert all(x.bubble_id is None for x in result.regions), "não é detecção de balão"


def test_raw_text_and_coordinates_preserved() -> None:
    regions = [r("a", 10, 10, 100, 30, "Olá", 0.42)]
    out = group_regions(regions).regions[0]
    assert (out.text, out.bbox, out.confidence) == ("Olá", regions[0].bbox, 0.42)


def test_distant_balloons_stay_separate_ltr_vs_rtl() -> None:
    regions = [
        r("right", 700, 100, 200, 40),
        r("left", 100, 110, 200, 40),
        r("bottom", 400, 800, 200, 40),
    ]
    ltr = group_regions(regions, direction="ltr")
    assert [g.region_ids[0] for g in ltr.groups] == ["left", "right", "bottom"]
    rtl = group_regions(regions, direction="rtl")
    assert [g.region_ids[0] for g in rtl.groups] == ["right", "left", "bottom"]


def test_size_mismatch_not_merged() -> None:
    regions = [r("title", 100, 100, 400, 120), r("small", 120, 225, 200, 30)]
    assert len(group_regions(regions).groups) == 2


def test_horizontal_gap_not_merged() -> None:
    regions = [r("a", 100, 100, 200, 40), r("b", 100, 200, 200, 40)]  # gap 60 > 0.8*40
    assert len(group_regions(regions).groups) == 2


def test_vertical_columns_grouped_right_to_left() -> None:
    regions = [
        r("col_left", 300, 100, 44, 150, "何者だ"),
        r("col_right", 360, 100, 44, 150, "お前は"),
    ]
    assert region_orientation(regions[0]) == "vertical"
    result = group_regions(regions)
    assert len(result.groups) == 1
    group = result.groups[0]
    assert group.orientation == "vertical"
    assert group.region_ids == ("col_right", "col_left")


def test_orientations_never_merged() -> None:
    regions = [r("h", 100, 100, 200, 40), r("v", 100, 145, 40, 200, "縦書き")]
    assert len(group_regions(regions).groups) == 2


def test_empty_input() -> None:
    result = group_regions([])
    assert result.groups == () and result.regions == ()


def test_invalid_direction() -> None:
    with pytest.raises(ValueError):
        group_regions([], direction="ttb")


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["I TOLD YOU", "ALREADY."], "I TOLD YOU ALREADY."),
        (["お前は", "何者だ"], "お前は何者だ"),
        (["你到底", "在做什么"], "你到底在做什么"),
        (["지금 뭐", "하는 거야?"], "지금 뭐 하는 거야?"),
        (["  a ", "", "b"], "a b"),
    ],
)
def test_join_lines(lines: list[str], expected: str) -> None:
    assert join_lines(lines) == expected


def test_tile_spans_only_split_tall_images() -> None:
    from mcp_translate_img.ocr.rapid import MIN_OVERLAP_PX, tile_spans

    assert tile_spans(1000, 800) == [(0, 1000)]
    assert tile_spans(260, 1100) == [(0, 260)], "imagens largas nunca são divididas"
    spans = tile_spans(5200, 720)
    assert spans[0][0] == 0 and spans[-1][1] == 5200
    for (_a0, a1), (b0, _b1) in itertools.pairwise(spans):
        assert a1 - b0 >= MIN_OVERLAP_PX, "sobreposição mínima entre faixas"


@pytest.mark.parametrize(("height", "width"), [(164, 54), (2000, 54), (12000, 100), (900, 8)])
def test_tile_spans_stay_bounded_for_narrow_images(height: int, width: int) -> None:
    """004-D: recorte estreito e alto não pode virar centenas de faixas de passo 1 px."""
    from mcp_translate_img.ocr.rapid import tile_spans

    spans = tile_spans(height, width)
    tile = 2 * width
    assert spans[0][0] == 0 and spans[-1][1] == height
    assert len(spans) <= height // (tile // 2) + 2
    for (a0, a1), (b0, _b1) in itertools.pairwise(spans):
        assert b0 - a0 >= tile // 2 and a1 > b0, "passo de meio bloco, ainda sobrepostas"
