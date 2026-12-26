"""F4-05: texto em balão branco **sem contorno**, colado na margem (estilo de
quadrinhos reais em que o balão é só uma área branca que encosta na calha).

O detector de balões não fecha a forma (ela vaza para a margem) e o texto é tratado
como fora de balão. Antes, um punhado de pixels escuros no anel virava "cor de
fundo" e a máscara saía vazia; depois, o halo do JPEG fazia o branco parecer
"fundo complexo". Nos dois casos o original ficava, sem motivo real.
"""

from __future__ import annotations

import io
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from mcp_translate_img.render.masks import _significant, own_strokes
from mcp_translate_img.render.raster import dilate, erode
from tests.render_synthetic import Bubble, font, make_page
from tests.test_render_core import assert_preserved_outside, render

SIZE = (700, 460)


SHORT = "eu não sabia que tínhamos que ir"
LONG = "eu realmente não fazia a menor ideia de que todos nós tínhamos que ir até lá"


def _borderless_page(
    stray: bool, translation: str = SHORT
) -> tuple[Image.Image, list[dict[str, Any]], np.ndarray, Any]:
    text, units = make_page(SIZE, [
        Bubble(["I DID NOT KNOW", "WE HAD TO GO"], (350, 200), translation,
               shape="none", font_size=30),
    ], art="none", background=(255, 255, 255))  # fmt: skip
    art = Image.new("RGB", SIZE)
    draw = ImageDraw.Draw(art)
    for y in range(SIZE[1]):
        draw.line([(0, y), (SIZE[0], y)], fill=(90 + y // 8, 130, 100 + y // 10))
    white = Image.new("L", SIZE, 0)
    shape = ImageDraw.Draw(white)
    shape.rectangle((0, 0, SIZE[0], 40), fill=255)  # margem branca da página
    shape.rounded_rectangle((150, 30, 550, 330), radius=60, fill=255)  # balão sem contorno
    page = Image.composite(text, art, white)
    stray_box = None
    if stray:
        # Linha que o OCR não leu, logo acima da unidade (ex.: "I...").
        top = units[0]["regions"][0]["bbox"]["y"]
        ImageDraw.Draw(page).text((330, top - 34), "I...", fill=(0, 0, 0), font=font(26))
        stray_box = (320, top - 40, 400, top - 4)
    buffer = io.BytesIO()
    page.save(buffer, "JPEG", quality=85)  # o halo do JPEG faz parte do caso real
    buffer.seek(0)
    return Image.open(buffer).convert("RGB"), units, np.asarray(white) > 0, stray_box


def test_borderless_white_bubble_is_cleaned_and_drawn() -> None:
    image, units, white, _ = _borderless_page(stray=False)
    raster, result = render(image, units)
    (outcome,) = result.outcomes
    assert outcome.state in ("rendered", "review"), outcome.reasons
    assert "possible_missed_text" not in outcome.reasons
    assert_preserved_outside(raster, result)
    art = ~dilate(white, 2)
    assert np.array_equal(result.final[art], raster.pixels[art]), "a arte não muda"


def test_jpeg_halo_does_not_leave_a_ghost_of_the_old_text() -> None:
    image, units, white, _ = _borderless_page(stray=False)
    raster, result = render(image, units)
    original, final = raster.pixels.astype(int), result.final.astype(int)
    inside = erode(white, 3)
    letters = (np.abs(original - 255).sum(axis=2) > 150) & inside
    near = dilate(letters, 8) & ~letters & inside
    new_text = dilate(np.asarray(result.text_layer.getchannel("A")) > 0, 2)
    halo_before = near & (np.abs(original - 255).sum(axis=2) > 18)
    halo_after = near & ~new_text & (np.abs(final - 255).sum(axis=2) > 18)
    assert halo_before.sum() > 300, "o JPEG deveria gerar halo em volta das letras"
    assert halo_after.sum() <= 0.05 * halo_before.sum()  # sem a correção: ~25%


def test_unread_neighbour_line_is_left_intact() -> None:
    image, units, _, stray_box = _borderless_page(stray=True)
    raster, result = render(image, units)
    (outcome,) = result.outcomes
    assert outcome.state in ("rendered", "review"), outcome.reasons
    x1, y1, x2, y2 = stray_box
    before = raster.pixels[y1:y2, x1:x2]
    ink = dilate(before.astype(int).sum(axis=2) < 300, 1)
    assert ink.sum() > 20, "a linha existe"
    after = result.final[y1:y2, x1:x2]
    assert np.array_equal(after[ink], before[ink]), "a tinta da linha não lida fica intacta"
    assert "possible_missed_text" in outcome.reasons  # F4-03: vai para revisão
    assert_preserved_outside(raster, result)


def test_rare_ring_colors_are_not_background() -> None:
    ring = np.array([[255.0, 255, 255]] * 990 + [[8.0, 8, 8]] * 10)
    centers = np.array([[255.0, 255, 255], [8.0, 8, 8]])
    assert _significant(ring, centers).tolist() == [[255.0, 255, 255]]
    art = np.array([[255.0, 255, 255]] * 800 + [[60.0, 120, 60]] * 200)
    assert len(_significant(art, np.array([[255.0, 255, 255], [60.0, 120, 60]]))) == 2


def test_own_strokes_keeps_only_ink_touching_the_unit() -> None:
    text = np.zeros((40, 80), dtype=bool)
    text[20:30, 10:70] = True
    ink = np.zeros_like(text)
    ink[22:33, 20:24] = True  # letra com descendente passando da caixa
    ink[5:12, 30:34] = True  # linha vizinha, fora do texto
    kept = own_strokes(ink, text)
    assert kept[22:33, 20:24].all()
    assert not kept[5:12, 30:34].any()


def test_long_translation_outside_bubble_uses_the_flat_room_around_it() -> None:
    """F4-06: sem contorno, a área era só o texto original; a tradução mais longa
    encolhia até o mínimo (ou dava ``overflow``). A área cresce só sobre o fundo
    liso, nunca sobre a arte."""
    from mcp_translate_img.render import bubbles

    image, units, white, _ = _borderless_page(stray=False, translation=LONG)
    raster, result = render(image, units)
    (outcome,) = result.outcomes
    assert outcome.state in ("rendered", "review"), outcome.reasons
    assert "flat_room" in result.bubbles[0].alerts
    assert_preserved_outside(raster, result)
    art = ~dilate(white, 2)
    assert np.array_equal(result.final[art], raster.pixels[art]), "a arte não muda"
    saved = bubbles.FLAT_ROOM_SHARE
    try:
        bubbles.FLAT_ROOM_SHARE = 2.0  # sem a área extra
        _, before = render(image, units)
        assert outcome.layout is not None and before.outcomes[0].layout is not None
        assert outcome.layout.size >= before.outcomes[0].layout.size + 4  # 24 contra 17
    finally:
        bubbles.FLAT_ROOM_SHARE = saved


def test_text_on_art_does_not_grow() -> None:
    from mcp_translate_img.render.bubbles import detect_bubbles
    from mcp_translate_img.render.geometry import validate_units

    image, units = make_page(SIZE, [
        Bubble(["ON THE ART"], (350, 200), "sobre a arte", shape="none", font_size=30),
    ], art="hatch")  # fmt: skip
    rgb = np.asarray(image)
    geometry = validate_units(units, page_id=None, width=SIZE[0], height=SIZE[1])
    (bubble,) = detect_bubbles(rgb, list(geometry.units.values()))
    assert bubble.kind == "no_bubble" and "flat_room" not in bubble.alerts


def test_missed_text_alert_ignores_text_of_another_unit() -> None:
    """F4-03: a linha vizinha que já é outra unidade não é "texto não lido"."""
    from mcp_translate_img.render.bubbles import detect_bubbles
    from mcp_translate_img.render.geometry import validate_units
    from mcp_translate_img.render.masks import build_masks
    from mcp_translate_img.render.raster import unit_text_area

    image, units, _, stray_box = _borderless_page(stray=True)
    rgb = np.asarray(image)
    (geom,) = validate_units(units, page_id=None, width=SIZE[0], height=SIZE[1]).units.values()
    (bubble,) = detect_bubbles(rgb, [geom])
    assert "possible_missed_text" in build_masks(rgb, geom, bubble).alerts
    x1, y1, x2, y2 = stray_box
    other = np.zeros(rgb.shape[:2], dtype=bool)
    other[y1:y2, x1:x2] = True  # a linha "I..." como unidade conhecida
    known = other & ~unit_text_area(geom, SIZE[1], SIZE[0])
    assert "possible_missed_text" not in build_masks(rgb, geom, bubble, known_text=known).alerts
