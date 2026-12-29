"""Redesenhar: áreas pintadas pela pessoa são reconstruídas, e só elas."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from mcp_translate_img.render.page import RenderOptions, render_page
from mcp_translate_img.render.raster import raster_from_bytes
from mcp_translate_img.render.redraw import stroke_mask
from mcp_translate_img.render.review import (
    PageOverrides,
    RedrawStroke,
    VisualReviewError,
    page_overrides,
    parse_redraw,
    set_redraw,
)
from tests.test_render_core import FONTS, PID, V9, png_bytes, sha


def _page() -> Image.Image:
    """Fundo em degradê suave com uma "marca d'água" escura no meio."""
    w, h = 400, 300
    grad = np.tile(np.linspace(180, 230, w, dtype=np.float64), (h, 1))
    rgb = np.stack([grad, grad - 20, grad - 40], axis=2).astype(np.uint8)
    image = Image.fromarray(rgb, "RGB")
    ImageDraw.Draw(image).text((170, 140), "MARCA", fill=(20, 20, 20))
    ImageDraw.Draw(image).rectangle((165, 135, 225, 160), outline=(30, 30, 30), width=3)
    return image


def test_strokes_are_validated() -> None:
    assert parse_redraw([{"radius": 10, "points": [[1, 2], [3, 4]]}], "t") == [
        RedrawStroke(10, ((1, 2), (3, 4)))
    ]
    for bad in (
        "x",
        [{"radius": 1, "points": [[1, 2]]}],  # raio pequeno demais
        [{"radius": 10, "points": []}],
        [{"radius": 10, "points": [[1, -2]]}],
        [{"radius": 10, "points": [[1, 2]], "extra": 1}],
    ):
        with pytest.raises(VisualReviewError):
            parse_redraw(bad, "t")


def test_stroke_mask_covers_the_line_between_points() -> None:
    mask = stroke_mask([RedrawStroke(5, ((10, 10), (50, 10)))], 40, 80)
    assert mask[10, 30] and mask[14, 50] and not mask[30, 30]
    assert not mask[10, 70]


def test_redraw_removes_the_mark_and_touches_nothing_else() -> None:
    image = _page()
    data = png_bytes(image)
    raster = raster_from_bytes(data)
    strokes = (RedrawStroke(18, ((165, 147), (225, 147))),)
    overrides = PageOverrides(sha(data), {}, True, strokes)
    result = render_page(raster, [], page_id=PID, options=RenderOptions(V9),
                         fonts=FONTS, overrides=overrides)  # fmt: skip
    assert result.check.ok
    changed = (raster.pixels != result.final).any(axis=2)
    area = stroke_mask(strokes, raster.height, raster.width)
    assert changed.any(), "a marca foi reconstruída"
    assert not (changed & ~area).any(), "nada fora da área pintada muda"
    assert np.array_equal(result.authorized, area)
    inside = result.final[area].astype(int)
    assert inside.min() > 120, "não sobra traço escuro da marca"


def test_redraw_is_ignored_when_the_image_changed(tmp_path: Path) -> None:
    review: dict = {"pages": {}}
    set_redraw(review, PID, "a" * 64, [{"radius": 10, "points": [[5, 5]]}])
    assert page_overrides(review, PID, "a" * 64).redraw
    assert page_overrides(review, PID, "b" * 64).redraw == ()
    with pytest.raises(VisualReviewError):
        set_redraw(review, PID, "b" * 64, [])
    set_redraw(review, PID, "a" * 64, [])
    assert "redraw" not in review["pages"][PID]
    json.dumps(review)
