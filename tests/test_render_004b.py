"""Cobertura visual do checkpoint 004-B (§17, §18, §20), só com arte sintética.

- contêiner compartilhado: painéis detectados uma vez por parágrafo são
  divididos entre as unidades, sem sobreposição;
- a área de composição evita ornamentos do contêiner e texto de outras unidades;
- limpeza "smooth" para fundos lisos com brilho suave e máscaras grandes;
- halo do JPEG removido em fundo liso (sem fantasma das letras originais).
"""

from __future__ import annotations

import io
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from mcp_translate_img.bubbles import BubbleShape
from mcp_translate_img.render.bubbles import BubbleResult
from mcp_translate_img.render.clean import CV_INPAINT_MAX_PIXELS, clean_unit
from mcp_translate_img.render.page import _partition, shared_containers
from mcp_translate_img.render.raster import dilate, erode
from tests.render_synthetic import Bubble, make_page
from tests.test_render_core import assert_preserved_outside, render

DARK = (10, 26, 31)
PANEL = (30, 60, 70)  # escuro, mas distinguível do contorno preto do balão sintético


def _bubble(name: str, unit_ids: list[str], interior: np.ndarray) -> BubbleResult:
    return BubbleResult(
        id=name, unit_ids=unit_ids, region_ids=[], shape=BubbleShape.RECTANGULAR,
        kind="bubble", interior=interior, usable=interior.copy(), background=DARK,
        background_std=1.0, colored=True, confidence=0.9,
    )  # fmt: skip


def test_overlapping_bubbles_form_one_shared_container() -> None:
    panel = np.zeros((400, 300), bool)
    panel[20:380, 20:280] = True
    almost = panel.copy()
    almost[20:30, :] = False  # mesma área, recorte levemente diferente
    apart = np.zeros_like(panel)
    apart[385:399, 0:50] = True
    groups = shared_containers(
        [_bubble("a", ["u1"], panel), _bubble("b", ["u2"], almost), _bubble("c", ["u3"], apart)]
    )
    assert sorted(len(g) for g in groups) == [1, 2]


def test_shared_container_is_partitioned_between_paragraphs() -> None:
    _image, units = make_page((700, 900), [
        Bubble(["FIRST PARAGRAPH OF A NOTICE"], (350, 200), "x", size=(600, 120), shape="rect",
               fill=DARK, ink=(240, 240, 240), font_size=24),
        Bubble(["SECOND PARAGRAPH OF A NOTICE"], (350, 450), "x", size=(600, 120), shape="rect",
               fill=DARK, ink=(240, 240, 240), font_size=24),
    ], art="gradient")  # fmt: skip
    from mcp_translate_img.render.geometry import validate_units

    geometry = validate_units(units, page_id=None, width=700, height=900)
    panel = np.zeros((900, 700), bool)
    panel[100:800, 60:640] = True
    members = [(geometry.units[u["id"]], panel) for u in units]
    parts = _partition(members, 900, 700)
    a, b = (parts[u["id"]] for u in units)
    assert not (a & b).any()
    assert (a | b).sum() == panel.sum()
    # Cada parte contém o próprio texto e não o texto da outra unidade.
    assert a[200, 350] and b[450, 350] and not a[450, 350] and not b[200, 350]


def _ornamented_panel() -> tuple[Image.Image, list[dict[str, Any]], np.ndarray]:
    image, units = make_page((900, 800), [
        Bubble(["A SHORT LINE"], (450, 350), "uma tradução bem mais longa que o original, "
               "em várias linhas", size=(440, 300), shape="rect", fill=PANEL,
               ink=(235, 235, 235), font_size=26),
    ], art="gradient")  # fmt: skip
    draw = ImageDraw.Draw(image)
    draw.polygon([(450, 410), (462, 422), (450, 434), (438, 422)], fill=(80, 230, 220))
    draw.line([(260, 422), (420, 422)], fill=(90, 170, 170), width=2)
    ornament = np.zeros((800, 900), bool)
    pixels = np.asarray(image).astype(int)
    band = np.abs(pixels - np.array(PANEL)).sum(axis=2) > 90
    ornament[405:440, 250:470] = band[405:440, 250:470]  # só o separador desenhado
    return image, units, ornament


def test_composition_avoids_ornaments_inside_container() -> None:
    image, units, ornament = _ornamented_panel()
    raster, result = render(image, units)
    (outcome,) = result.outcomes
    assert outcome.state in ("rendered", "review"), outcome.reasons
    assert outcome.composition is not None
    assert not (outcome.composition & ornament).any(), "área de composição cobre o ornamento"
    assert np.array_equal(result.final[ornament], raster.pixels[ornament])
    assert_preserved_outside(raster, result)


def test_composition_keeps_distance_from_other_units_text() -> None:
    image, units = make_page((900, 800), [
        Bubble(["TOP"], (450, 330), "topo de texto bem comprido para ocupar", size=(440, 300),
               shape="rect", fill=PANEL, ink=(235, 235, 235), font_size=26),
    ], art="gradient")  # fmt: skip
    # Uma segunda unidade (preservada: tradução idêntica) dentro do mesmo contêiner.
    image2, other = make_page((900, 800), [
        Bubble(["KEEP"], (450, 430), "KEEP", size=(300, 100), shape="rect", fill=PANEL,
               ink=(235, 235, 235), font_size=26),
    ], art="gradient")  # fmt: skip
    box = other[0]["regions"][0]["bbox"]
    crop = image2.crop((box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]))
    image.paste(crop, (box["x"], box["y"]))
    other[0]["id"], other[0]["group_id"], other[0]["reading_order"] = (
        f"{units[0]['page_id']}/g002", "g002", 2)  # fmt: skip
    raster, result = render(image, [*units, *other])
    first = result.outcomes[0]
    assert first.composition is not None
    keep = np.zeros(first.composition.shape, bool)
    keep[box["y"] : box["y"] + box["height"], box["x"] : box["x"] + box["width"]] = True
    assert not (first.composition & keep).any()
    assert not any(o.reasons and o.reasons[0] == "covers_preserved_text" for o in result.outcomes)
    assert_preserved_outside(raster, result)


def test_smooth_fill_for_large_mask_on_soft_glow() -> None:
    h, w = 420, 820
    yy, xx = np.mgrid[0:h, 0:w]
    glow = 14 * np.exp(-(((xx - 410) / 260.0) ** 2 + ((yy - 210) / 90.0) ** 2))
    base = np.stack([DARK[0] + glow, DARK[1] + glow, DARK[2] + glow * 1.4], axis=2)
    expected = np.clip(np.rint(base), 0, 255).astype(np.uint8)
    work = expected.copy()
    removal = np.zeros((h, w), bool)
    for y in range(30, 390, 8):  # linhas finas de "texto" numa área grande
        removal[y : y + 4, 20:800] = True
    assert removal.sum() > CV_INPAINT_MAX_PIXELS
    work[removal] = (240, 240, 240)
    authorized = dilate(removal, 6)
    res = clean_unit(work, authorized, removal)
    assert res.applied and res.method == "smooth", res
    assert np.abs(work[removal].astype(int) - expected[removal]).max() <= 4
    assert np.array_equal(work[~removal], expected[~removal])


def _jpeg(image: Image.Image, quality: int = 55) -> Image.Image:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality)
    return Image.open(io.BytesIO(buffer.getvalue())).convert("RGB")


def test_flat_bubble_leaves_no_jpeg_ghost_of_original_letters() -> None:
    image, units = make_page((900, 700), [
        Bubble(["GHOSTS STAY"], (450, 350), "fim", size=(400, 200), shape="rect", fill=PANEL,
               ink=(250, 170, 40), font_size=34),
    ], art="gradient")  # fmt: skip
    image = _jpeg(image)
    raster, result = render(image, units)
    (outcome,) = result.outcomes
    assert outcome.state in ("rendered", "review"), outcome.reasons
    original = raster.pixels.astype(int)
    final = result.final.astype(int)
    distance = np.abs(original - np.array(PANEL)).sum(axis=2)
    inside = erode(result.bubbles[0].interior, 3)
    letters = (distance > 150) & inside
    near = dilate(letters, 8) & ~letters & inside
    new_text = np.asarray(result.text_layer.getchannel("A")) > 0
    halo_before = near & (np.abs(original - np.array(PANEL)).sum(axis=2) > 18)
    halo_after = near & ~dilate(new_text, 2) & (np.abs(final - np.array(PANEL)).sum(axis=2) > 18)
    assert halo_before.sum() > 50, "o JPEG deveria gerar halo em volta das letras"
    assert halo_after.sum() <= 0.1 * halo_before.sum()
    assert_preserved_outside(raster, result)


def test_text_touching_outline_does_not_make_white_bubble_textured() -> None:
    # Balão apertado: o anel em volta do texto alcança o contorno preto. O fundo é
    # medido só DENTRO do balão, então o balão branco continua liso e é limpo.
    image, units = make_page((900, 700), [
        Bubble(["TIGHT FIT"], (450, 350), "aperto", size=(220, 64), shape="rect", font_size=46),
    ], art="hatch")  # fmt: skip
    raster, result = render(image, units)
    (bubble,) = result.bubbles
    (outcome,) = result.outcomes
    assert bubble.kind == "bubble" and bubble.flat
    assert bubble.background == (255, 255, 255)
    assert "busy_ring" not in bubble.alerts
    assert outcome.state in ("rendered", "review"), outcome.reasons
    outline = dilate(bubble.interior, 3) & ~bubble.interior
    assert np.array_equal(result.final[outline], raster.pixels[outline]), "contorno intacto"
    assert_preserved_outside(raster, result)


def test_area_never_slides_beside_a_title_or_signature() -> None:
    from mcp_translate_img.render.page import _block_bands

    # Área de 200x100; um "título" (obstáculo) na faixa de cima, à esquerda, e uma
    # "assinatura" na faixa de baixo. O texto da unidade fica no meio.
    area = np.zeros((120, 220), dtype=bool)
    area[10:110, 10:210] = True
    obstacles = np.zeros_like(area)
    obstacles[12:28, 20:90] = True  # título
    obstacles[92:108, 80:140] = True  # assinatura
    own = np.zeros_like(area)
    own[40:80, 30:190] = True
    out = _block_bands(area & ~obstacles, obstacles, own)
    assert not out[12:28].any(), "nada de linha solta ao lado do título"
    assert not out[92:108].any(), "nada escorrendo para os lados da assinatura"
    assert out[40:80, 30:190].all(), "o espaço do próprio texto continua"


def test_side_by_side_units_keep_their_rows() -> None:
    from mcp_translate_img.render.page import _block_bands

    area = np.zeros((100, 300), dtype=bool)
    area[10:90, 160:290] = True
    obstacles = np.zeros_like(area)
    obstacles[20:80, 10:150] = True  # outra unidade na mesma altura
    own = np.zeros_like(area)
    own[25:75, 170:280] = True
    out = _block_bands(area, obstacles, own)
    assert out[25:75, 170:280].all()
