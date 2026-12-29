"""Fase 4: geometria, raster, balões, máscaras, limpeza, tipografia e página.

Todas as imagens são sintéticas e próprias (``tests/render_synthetic.py``).
Resultados aqui são **simulados** (arte sintética), não avaliação de obras reais.
"""

from __future__ import annotations

import copy
import io
import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from PIL import Image

from mcp_translate_img.bubbles import BubbleShape
from mcp_translate_img.render.bubbles import detect_bubbles
from mcp_translate_img.render.clean import clean_unit
from mcp_translate_img.render.fonts import BUNDLED, FontError, FontManager
from mcp_translate_img.render.geometry import (
    geometry_fingerprint,
    validate_units,
)
from mcp_translate_img.render.page import (
    RenderOptions,
    render_page,
    strip_markers,
)
from mcp_translate_img.render.profile import (
    RenderProfileError,
    load_profile,
    profile_from_mapping,
)
from mcp_translate_img.render.raster import (
    UnsupportedImageError,
    box_mask,
    load_raster,
    raster_from_bytes,
    unit_text_area,
)
from mcp_translate_img.render.review import (
    PageOverrides,
    geometry_basis,
    parse_override,
    unit_basis,
)
from mcp_translate_img.render.typeset import LayoutRequest, layout_text, text_width
from mcp_translate_img.render.validate import check_page
from tests.render_synthetic import (
    FONTS,
    NAH,
    Bubble,
    make_page,
    png_bytes,
    sha,
)

PID = "p000000000001"
V9 = load_profile("pt-BR-v9")
NEUTRAL = load_profile("neutral")


def render(
    image: Image.Image,
    units: list[dict[str, Any]],
    profile: Any = V9,
    **kw: Any,
) -> Any:
    raster = raster_from_bytes(png_bytes(image))
    overrides = kw.pop("overrides", None)
    options = RenderOptions(profile, **kw)
    return raster, render_page(raster, units, page_id=PID, options=options, fonts=FONTS,
                               overrides=overrides)  # fmt: skip


def assert_preserved_outside(raster: Any, result: Any) -> None:
    changed = (raster.pixels != result.final).any(axis=2)
    assert not (changed & ~result.authorized).any(), "pixel alterado fora das máscaras"
    assert result.final.shape == raster.pixels.shape


# ------------------------------------------------------------------ geometria


def _valid_units() -> list[dict[str, Any]]:
    return make_page((800, 600), [NAH])[1]


@pytest.mark.parametrize(
    ("mutate", "kind"),
    [
        (lambda u: u["regions"][0]["bbox"].update(x=float("nan")), "bbox"),
        (lambda u: u["regions"][0]["bbox"].update(width=float("inf")), "bbox"),
        (lambda u: u["regions"][0]["bbox"].update(x=True), "bbox"),
        (lambda u: u["regions"][0]["bbox"].update(x=10_000), "bbox"),
        (lambda u: u["regions"][0].update(polygon=[[0, 0], [5, 0]]), "polygon"),
        (lambda u: u["regions"][0].update(polygon=[[0, 0], [1, 0], [2, 0]]), "polygon"),
        (lambda u: u["regions"][0].update(
            polygon=[[100, 100], [200, 200], [200, 100], [100, 200]]), "polygon"),
        (lambda u: u["regions"][0]["polygon"].__setitem__(0, [5000, 5]), "polygon"),
        (lambda u: u["regions"][0]["polygon"].__setitem__(0, [float("nan"), 5]), "polygon"),
        (lambda u: u.update(regions=[]), "regions"),
        (lambda u: u.update(region_ids=["outra"]), "regions"),
        (lambda u: u["bbox"].update(width=u["bbox"]["width"] + 7), "bbox"),
        (lambda u: u.update(geometry_valid=False), "geometry"),
        (lambda u: u.update(page_id="p999999999999"), "identifier"),
    ],
)  # fmt: skip
def test_geometry_rejects_invalid_units(mutate: Any, kind: str) -> None:
    units = _valid_units()
    mutate(units[0])
    report = validate_units(units, page_id=PID, width=800, height=600)
    assert report.blocked(units[0]["id"])
    assert any(i.kind == kind for i in report.issues), report.issues


def test_geometry_duplicates_overlap_and_analysis_mismatch() -> None:
    units = _valid_units()
    twin = copy.deepcopy(units[0])
    report = validate_units([units[0], twin], page_id=PID, width=800, height=600)
    assert any(i.kind == "duplicate_unit" for i in report.issues)
    other = copy.deepcopy(units[0])
    other["id"] = f"{PID}/g009"
    report = validate_units([units[0], other], page_id=PID, width=800, height=600)
    kinds = {i.kind for i in report.issues}
    assert {"duplicate_region", "overlap"} <= kinds
    # Polígono adulterado em relação à análise.
    analysis = {r["id"]: copy.deepcopy(r) for r in units[0]["regions"]}
    tampered = copy.deepcopy(units[0])
    tampered["regions"][0]["polygon"][0][0] += 1
    report = validate_units([tampered], page_id=PID, width=800, height=600,
                            analysis_regions=analysis)  # fmt: skip
    assert any(i.kind == "analysis_mismatch" for i in report.issues)
    ok = validate_units(units, page_id=PID, width=800, height=600, analysis_regions=analysis)
    assert not ok.issues


def test_fingerprint_includes_polygons() -> None:
    unit = _valid_units()[0]
    base = geometry_fingerprint(unit, text="x")
    moved = copy.deepcopy(unit)
    moved["regions"][0]["polygon"][1][1] += 2
    assert geometry_fingerprint(moved, text="x") != base
    assert geometry_fingerprint(unit, text="y") != base
    assert geometry_fingerprint(copy.deepcopy(unit), text="x") == base


def test_invalid_geometry_never_modifies_image() -> None:
    image, units = make_page((800, 600), [NAH])
    units[0]["regions"][0]["bbox"]["width"] = float("nan")
    raster, result = render(image, units)
    assert result.outcomes[0].state == "blocked"
    assert np.array_equal(result.final, raster.pixels)


# ------------------------------------------------------------------ raster


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "LA", "P"])
def test_raster_modes_round_trip(mode: str) -> None:
    image, units = make_page((800, 600), [NAH], mode="RGB")
    if mode == "RGBA":
        image = image.convert("RGBA")
        alpha = np.full((600, 800), 255, np.uint8)
        alpha[:, :100] = 0  # coluna transparente
        image.putalpha(Image.fromarray(alpha))
    elif mode != "RGB":
        image = image.convert(mode)
    raster, result = render(image, units)
    assert result.state in ("rendered", "review")
    assert_preserved_outside(raster, result)
    assert raster.mode == ("RGB" if mode == "P" else mode)
    if mode == "RGBA":
        assert np.array_equal(result.final[:, :100, 3], np.zeros((600, 100), np.uint8))


def test_raster_rejects_cmyk_and_checks_hash(tmp_path: Any) -> None:
    buffer = io.BytesIO()
    Image.new("CMYK", (40, 40)).save(buffer, "TIFF")
    with pytest.raises(UnsupportedImageError):
        raster_from_bytes(buffer.getvalue())
    path = tmp_path / "a.png"
    data = png_bytes(Image.new("RGB", (20, 20), "white"))
    path.write_bytes(data)
    assert load_raster(path, expected_sha256=sha(data)).width == 20
    with pytest.raises(Exception, match="SHA-256"):
        load_raster(path, expected_sha256="0" * 64)


# ------------------------------------------------------------------ balões


def test_bubble_shapes_and_alerts() -> None:
    bubbles = [
        Bubble(["HELLO THERE"], (200, 150), "olá", size=(320, 170)),
        Bubble(["BOX TEXT"], (560, 150), "caixa", shape="rect", size=(280, 110),
               fill=(250, 240, 180)),
        Bubble(["BOOM!"], (220, 450), "bum!", shape="burst", size=(300, 220)),
        Bubble(["Later..."], (600, 450), "depois...", shape="none"),
    ]  # fmt: skip
    image, units = make_page((800, 620), bubbles)
    raster = raster_from_bytes(png_bytes(image))
    report = validate_units(units, page_id=PID, width=800, height=620)
    found = detect_bubbles(raster.rgb(), list(report.units.values()))
    shapes = [b.shape for b in found]
    assert shapes[0] == BubbleShape.ROUND
    assert shapes[1] == BubbleShape.RECTANGULAR and "colored_background" in found[1].alerts
    assert shapes[2] in (BubbleShape.BURST, BubbleShape.IRREGULAR)
    assert found[3].kind == "no_bubble" and "no_bubble_found" in found[3].alerts
    for b in found:
        assert b.id.startswith("b") and len(b.id) == 11
        # O texto inteiro está dentro do balão, e o balão não é a caixa OCR.
        area = unit_text_area(report.units[b.unit_ids[0]], 620, 800)
        assert not (area & ~b.interior).any()
    assert found[0].interior.sum() > 3 * unit_text_area(report.units[units[0]["id"]], 620,
                                                        800).sum()  # fmt: skip


def test_connected_units_share_bubble_without_overlap() -> None:
    image, units = make_page((800, 600), [
        Bubble(["FIRST LINE", "SECOND", "THIRD LINE"], (400, 300), "x", size=(420, 260)),
    ])  # fmt: skip
    unit = units[0]
    a, b = copy.deepcopy(unit), copy.deepcopy(unit)
    a["regions"], b["regions"] = unit["regions"][:1], unit["regions"][2:]
    for u, gid in ((a, "g001"), (b, "g002")):
        u["id"], u["group_id"] = f"{PID}/{gid}", gid
        u["region_ids"] = [r["id"] for r in u["regions"]]
        xs = [r["bbox"] for r in u["regions"]]
        u["bbox"] = {
            "x": min(r["x"] for r in xs),
            "y": min(r["y"] for r in xs),
            "width": max(r["x"] + r["width"] for r in xs) - min(r["x"] for r in xs),
            "height": max(r["y"] + r["height"] for r in xs) - min(r["y"] for r in xs),
        }
    a["raw_translation"] = a["styled_translation"] = "primeira"
    b["raw_translation"] = b["styled_translation"] = "terceira"
    b["reading_order"] = 2
    raster, result = render(image, [a, b])
    assert len(result.bubbles) == 1 and "connected_units" in result.bubbles[0].alerts
    drawn = [o for o in result.outcomes if o.state in ("rendered", "review")]
    assert len(drawn) == 2
    areas = [o.composition for o in drawn]
    assert not (areas[0] & areas[1]).any(), "área útil dividida entre as unidades"
    assert_preserved_outside(raster, result)


# ------------------------------------------------------------------ máscaras e limpeza


def test_mask_is_pixel_accurate_and_keeps_outline() -> None:
    image, units = make_page((800, 600), [NAH])
    raster, result = render(image, units)
    masks = result.outcomes[0].masks
    assert masks is not None
    rect = np.zeros_like(masks.removal)
    for r in units[0]["regions"]:
        rect |= box_mask(600, 800, r["bbox"])
    assert masks.removal.sum() < 0.6 * rect.sum(), "não é o retângulo OCR inteiro"
    assert (masks.removal & ~masks.authorized).sum() == 0
    # Contorno preto do balão (fora da área autorizada) intacto.
    bubble = result.bubbles[0]
    ring = np.logical_xor(bubble.interior, np.roll(bubble.interior, 3, axis=0))
    assert np.array_equal(result.final[ring & ~result.authorized],
                          raster.pixels[ring & ~result.authorized])  # fmt: skip


def test_cleaning_methods_and_preservation() -> None:
    work = np.full((120, 200, 3), 230, np.uint8)
    removal = np.zeros((120, 200), bool)
    removal[50:60, 60:140] = True
    authorized = np.zeros_like(removal)
    authorized[40:70, 50:150] = True
    work[removal] = 0
    before = work.copy()
    res = clean_unit(work, authorized, removal)
    assert res.method == "uniform" and res.applied
    assert (work[removal] == 230).all() and np.array_equal(work[~removal], before[~removal])
    # Degradê: plano ajustado.
    grad = np.tile(np.linspace(80, 200, 200, dtype=np.uint8)[None, :, None], (120, 1, 3))
    grad = np.ascontiguousarray(grad)
    expected = grad.copy()
    grad[removal] = 255
    res = clean_unit(grad, authorized, removal)
    assert res.method == "gradient"
    assert np.abs(grad[removal].astype(int) - expected[removal]).max() <= 3
    # Retícula (004-D): reconstruída da própria trama, exata, só dentro da máscara.
    tone = np.full((120, 200, 3), 210, np.uint8)
    tone[::5, ::5] = 60
    truth = tone.copy()
    tone[removal] = 0
    snapshot = tone.copy()
    res = clean_unit(tone, authorized, removal)
    assert res.method == "pattern" and res.applied
    assert res.background is not None and res.background["kind"] == "periodic"
    assert np.array_equal(tone[removal], truth[removal])
    assert np.array_equal(tone[~removal], snapshot[~removal])
    # Textura sem período (ruído): nenhum método seguro → original preservado.
    noise = np.random.default_rng(7).integers(0, 255, (120, 200, 3), dtype=np.uint8)
    noise[removal] = 0
    snapshot = noise.copy()
    res = clean_unit(noise, authorized, removal)
    assert res.method == "preserve" and not res.applied and np.array_equal(noise, snapshot)
    assert res.background is not None and res.background["kind"] == "complex"
    # Transparência: o canal alfa nunca muda na limpeza.
    rgba = np.dstack([np.full((120, 200, 3), 230, np.uint8), np.full((120, 200), 77, np.uint8)])
    rgba[removal, :3] = 0
    clean_unit(rgba, authorized, removal)
    assert (rgba[:, :, 3] == 77).all()


def test_screentone_is_rebuilt_from_its_own_pattern() -> None:
    """004-D §20: retícula reconstruída pela trama; desenho sinalizado (sem balão)."""
    image, units = make_page((800, 600), [
        Bubble(["WHAT?"], (300, 200), "o quê?", shape="none", ink=(255, 255, 255), font_size=40),
    ], art="screentone")  # fmt: skip
    _raster, result = render(image, units)
    outcome = result.outcomes[0]
    assert outcome.clean is not None and outcome.clean.method == "pattern"
    assert outcome.clean.background is not None
    assert outcome.clean.background["kind"] == "periodic"
    assert outcome.state == "review" and "no_bubble_found" in outcome.reasons
    assert result.state == "review"


def test_periodic_check_refuses_texture_without_period() -> None:
    from mcp_translate_img.render.pattern import pattern_fill

    rng = np.random.default_rng(3)
    work = rng.integers(0, 255, (160, 240, 3), dtype=np.uint8)
    removal = np.zeros((160, 240), bool)
    removal[60:100, 80:170] = True
    assert isinstance(pattern_fill(work, np.ones_like(removal), removal), str)


def test_text_over_art_removes_only_ink() -> None:
    image, units = make_page((800, 600), [
        Bubble(["SO PRETTY"], (300, 200), "tão bonito", shape="none", ink=(255, 255, 255),
               font_size=40),
    ], art="gradient")  # fmt: skip
    raster, result = render(image, units)
    outcome = result.outcomes[0]
    assert outcome.state == "review" and "no_bubble_found" in outcome.reasons
    assert outcome.clean is not None and outcome.clean.method == "gradient"
    # F4-05: degradê suave em volta do texto é "quase liso": mesma paleta, mais o halo
    # que fica entre o fundo e a tinta (a arte de outra cor nunca entra).
    assert outcome.masks is not None
    assert outcome.masks.method in ("palette", "palette_near_flat")
    assert_preserved_outside(raster, result)


def test_empty_mask_blocks_unit() -> None:
    _image, units = make_page((800, 600), [NAH])
    blank = Image.new("RGB", (800, 600), (205, 205, 205))
    raster, result = render(blank, units)
    assert result.outcomes[0].state == "preserved"
    assert np.array_equal(result.final, raster.pixels)


# ------------------------------------------------------------------ tipografia


def test_layout_uses_glyph_metrics_and_shape() -> None:
    area = np.zeros((300, 400), bool)
    yy, xx = np.ogrid[:300, :400]
    area[((xx - 200) / 180) ** 2 + ((yy - 150) / 120) ** 2 <= 1] = True
    request = LayoutRequest(text="não, eu ganharia esta luta facilmente", area=area,
                            chain=["comic-neue-bold"], min_size=10, max_size=60)  # fmt: skip
    layout = layout_text(request, FONTS)
    assert layout.fits and len(layout.lines) >= 2
    joined = " ".join(line.text for line in layout.lines)
    assert joined == "não, eu ganharia esta luta facilmente", "texto nunca é alterado"
    font = FONTS.load(FONTS.resolve("comic-neue-bold"), layout.size)
    for line in layout.lines:
        assert line.width == math.ceil(font.getlength(line.text))
    # Linhas do topo/base de um oval são mais curtas que a do meio.
    widths = {line.y: line.width for line in layout.lines}
    if len(widths) >= 3:
        ys = sorted(widths)
        assert max(widths.values()) == max(widths[y] for y in ys[1:-1])


def test_overflow_is_never_silent() -> None:
    image, units = make_page((800, 600), [Bubble(["OK."], (200, 150), "tradução longa " * 12,
                                                 size=(140, 80), font_size=20)])  # fmt: skip
    raster, result = render(image, units)
    outcome = result.outcomes[0]
    assert outcome.state == "preserved" and "overflow" in outcome.reasons
    assert outcome.needs_review and result.state == "review"
    assert np.array_equal(result.final, raster.pixels), "nada apagado sem texto que caiba"


def test_tight_typography_is_a_flagged_last_resort() -> None:
    """004-D §31: sem caber, aperta o espaçamento; o texto e o corpo mínimo não mudam."""
    text = "reembolso fiscal"
    font = FONTS.load(FONTS.resolve("comic-neue-bold"), 14)
    width = int(text_width(font, text))
    area = np.ones((30, width), bool)  # 1 px a menos do que o necessário com borda
    base = LayoutRequest(text=text, area=area, chain=["comic-neue-bold"], min_size=14,
                         max_size=14)  # fmt: skip
    assert not layout_text(base, FONTS).fits, "sem o aperto, não cabe"
    tight = layout_text(replace(base, tight_fallback=True), FONTS)
    assert tight.fits and tight.tight and tight.size == 14
    assert tight.letter_spacing is not None and tight.letter_spacing < 0
    assert " ".join(line.text for line in tight.lines) == text, "texto nunca é alterado"
    assert tight.to_dict()["tight"] is True
    # Folga normal: o aperto não é usado.
    roomy = layout_text(replace(base, area=np.ones((30, width + 20), bool),
                                tight_fallback=True), FONTS)  # fmt: skip
    assert roomy.fits and not roomy.tight and "tight" not in roomy.to_dict()
    # Muito longo continua overflow (o aperto é limitado).
    long = replace(base, text=text * 4, tight_fallback=True)
    assert layout_text(long, FONTS).reason == "overflow"
    # Tamanho fixo pela revisão: o aperto não entra.
    fixed = replace(base, fixed_size=14, tight_fallback=True)
    assert not layout_text(fixed, FONTS).fits


def test_words_are_never_split() -> None:
    area = np.ones((200, 90), bool)
    request = LayoutRequest(text="extraordinariamente", area=area, chain=["noto-sans"],
                            min_size=30, max_size=30)  # fmt: skip
    assert not layout_text(request, FONTS).fits


def test_missing_glyphs_block_unit() -> None:
    image, units = make_page((800, 600), [NAH])
    units[0]["styled_translation"] = "ༀༀༀ"  # tibetano: fora das fontes do projeto
    _raster, result = render(image, units)
    outcome = result.outcomes[0]
    assert outcome.state == "preserved"
    assert any(r.startswith("missing_glyphs") for r in outcome.reasons)


@pytest.mark.parametrize(
    ("lang", "text"), [("ja", "勝てる"), ("ko", "내가 이겨"), ("zh", "我会赢")]
)
def test_cjk_targets_with_system_fonts(lang: str, text: str) -> None:
    source, _missing, _w = FontManager().choose(["noto-sans"], text, lang)
    if source is None:
        pytest.skip(f"nenhuma fonte {lang} no sistema")
    image, units = make_page((800, 600), [NAH], target=lang)
    units[0]["styled_translation"] = text
    _raster, result = render(image, units, NEUTRAL)
    assert result.outcomes[0].state == "rendered", result.outcomes[0].reasons
    assert result.outcomes[0].layout is not None
    assert result.outcomes[0].layout.font is not None
    assert result.outcomes[0].layout.font.origin == "system"


def test_vertical_layout_for_japanese() -> None:
    source, _m, _w = FontManager().choose([], "縦書き", "ja")
    if source is None:
        pytest.skip("nenhuma fonte japonesa no sistema")
    area = np.ones((400, 200), bool)
    request = LayoutRequest(text="縦書きのテスト", area=area, chain=[], min_size=12, max_size=40,
                            language="ja", vertical=True)  # fmt: skip
    layout = layout_text(request, FONTS)
    assert layout.fits and layout.vertical
    xs = [line.x for line in layout.lines]
    assert xs == sorted(xs, reverse=True), "colunas da direita para a esquerda"


# ------------------------------------------------------------------ página / v9


def test_nah_id_win_end_to_end() -> None:
    image, units = make_page((800, 600), [NAH])
    raster, result = render(image, units)
    outcome = result.outcomes[0]
    assert result.state == "rendered" and outcome.state == "rendered"
    assert outcome.layout is not None
    assert " ".join(line.text for line in outcome.layout.lines) == "não, eu ganharia."
    assert outcome.clean is not None and outcome.clean.method == "uniform"
    assert_preserved_outside(raster, result)
    assert check_page(raster, result.final, result.authorized).ok


def test_v9_markers_and_symbols() -> None:
    assert strip_markers("#não!#", ["#", "&"]) == ("não!", "#")
    assert strip_markers("&enquanto isso...&", ["#", "&"]) == ("enquanto isso...", "&")
    assert strip_markers("o nº #1 venceu", ["#", "&"]) == ("o nº #1 venceu", None)
    assert strip_markers("a & b", ["#", "&"]) == ("a & b", None)
    image, units = make_page((800, 600), [NAH])
    units[0]["styled_translation"] = "#não, eu ganharia!#"
    _raster, result = render(image, units)
    outcome = result.outcomes[0]
    assert outcome.kind == "shout" and outcome.text == "não, eu ganharia!"
    _raster, neutral = render(image, units, NEUTRAL)
    assert neutral.outcomes[0].text == "#não, eu ganharia!#", "neutro não interpreta marcadores"


def test_pending_translation_preserved_unless_requested() -> None:
    image, units = make_page((800, 600), [NAH])
    units[0]["needs_review"] = True
    units[0]["status"] = "needs_review"
    raster, result = render(image, units)
    assert result.outcomes[0].state == "preserved"
    assert result.outcomes[0].reasons == ["translation_pending_review"]
    assert np.array_equal(result.final, raster.pixels) and result.state == "review"
    _r, forced = render(image, units, include_unreviewed=True)
    assert forced.outcomes[0].state == "review"
    assert "translation_not_reviewed" in forced.outcomes[0].reasons


def test_long_webtoon_strip() -> None:
    bubbles = [Bubble([f"LINE {i}"], (400, 300 + i * 900), f"linha {i}", size=(300, 140))
               for i in range(7)]  # fmt: skip
    image, units = make_page((800, 6600), bubbles)
    raster, result = render(image, units)
    assert sum(o.state == "rendered" for o in result.outcomes) == 7
    assert_preserved_outside(raster, result)


def test_visual_override_survives_text_edit() -> None:
    """Ajuste de aparência feito antes de a pessoa trocar o texto continua valendo."""
    image, units = make_page((800, 600), [NAH])
    data = png_bytes(image)
    old_text = units[0]["styled_translation"]
    fields = {"font_size": 18, "mark": "approved", "lines": old_text}
    # Correção nova (com "geometry") e antiga (só a basis do texto da máquina).
    new_style = {"basis": unit_basis(units[0], "outro texto"),
                 "geometry": geometry_basis(units[0]), **fields}  # fmt: skip
    legacy = {"basis": unit_basis(units[0], old_text), **fields}
    edited = [dict(units[0], final_translation="texto revisado pela pessoa")]
    for raw in (new_style, legacy):
        ov = parse_override(units[0]["id"], raw, "t")
        overrides = PageOverrides(sha(data), {units[0]["id"]: ov}, True)
        raster, result = render(image, edited, overrides=overrides)
        outcome = result.outcomes[0]
        assert outcome.state == "review", outcome.reasons  # desenhado, visual pendente
        assert outcome.layout is not None and outcome.layout.size == 18
        assert outcome.stale_approval, "a aprovação visual deixa de valer"
        assert_preserved_outside(raster, result)
    # Geometria diferente: continua preservado (a área pode não servir mais).
    moved = parse_override(units[0]["id"], {"basis": "0" * 16, "geometry": "1" * 16,
                                            "font_size": 18}, "t")  # fmt: skip
    _raster, result = render(
        image, edited, overrides=PageOverrides(sha(data), {units[0]["id"]: moved}, True)
    )
    assert result.outcomes[0].state == "preserved"


def test_visual_override_and_stale_basis() -> None:
    image, units = make_page((800, 600), [NAH])
    text = units[0]["styled_translation"]
    basis = unit_basis(units[0], text)
    ov = parse_override(units[0]["id"], {"basis": basis, "font_size": 18,
                                         "color": "#aa0000"}, "t")  # fmt: skip
    data = png_bytes(image)
    overrides = PageOverrides(sha(data), {units[0]["id"]: ov}, True)
    _raster, result = render(image, units, overrides=overrides)
    outcome = result.outcomes[0]
    assert outcome.layout is not None and outcome.layout.size == 18
    assert outcome.colors["fill"] == "#aa0000" and outcome.override_version == 1
    stale = parse_override(units[0]["id"], {"basis": "0" * 16, "font_size": 18}, "t")
    overrides = PageOverrides(sha(data), {units[0]["id"]: stale}, True)
    raster, result = render(image, units, overrides=overrides)
    assert result.outcomes[0].state == "preserved"
    assert "stale_visual_review" in result.outcomes[0].reasons[0]
    assert np.array_equal(result.final, raster.pixels)
    # Só a aprovação visual, dada a outro texto: deixa de valer; o balão é desenhado.
    old = parse_override(units[0]["id"], {"basis": "0" * 16, "mark": "approved"}, "t")
    _raster, result = render(
        image, units, overrides=PageOverrides(sha(data), {units[0]["id"]: old}, True)
    )
    assert result.outcomes[0].state == "review"
    assert "visual_approval_outdated" in result.outcomes[0].reasons
    assert not result.outcomes[0].visual_approved
    mark = parse_override(units[0]["id"], {"basis": basis, "mark": "preserve_original"}, "t")
    _raster, result = render(
        image, units, overrides=PageOverrides(sha(data), {units[0]["id"]: mark}, True)
    )
    assert result.outcomes[0].reasons == ["manual_mark"] and result.state == "preserved"


def test_profiles_and_fonts_are_validated() -> None:
    with pytest.raises(RenderProfileError):
        profile_from_mapping({"id": "x", "min_size": 0}, "t")
    with pytest.raises(RenderProfileError):
        profile_from_mapping({"id": "x", "fonts": {"speech": "comic"}}, "t")
    with pytest.raises(RenderProfileError):
        profile_from_mapping({"id": "x", "strip_markers": ["ab"]}, "t")
    with pytest.raises(RenderProfileError):
        load_profile("../neutral")
    assert V9.strip_markers == ("#", "&") and NEUTRAL.strip_markers == ()
    fonts = FontManager()
    for key, spec in BUNDLED.items():
        assert fonts.resolve(key).sha256 == spec.sha256
        assert spec.license == "OFL-1.1"
    with pytest.raises(FontError):
        fonts.resolve("system:../../etc/passwd.ttf")
    with pytest.raises(FontError):
        fonts.resolve("desconhecida")


def test_invalid_user_font_rejected(tmp_path: Any) -> None:
    bad = tmp_path / "bad.ttf"
    bad.write_bytes(b"\x00" * 500)
    fonts = FontManager()
    source = fonts.resolve(f"file:{bad}")
    with pytest.raises(FontError):
        fonts.load(source, 20)
    chosen, _missing, warnings = fonts.choose([f"file:{bad}", "noto-sans"], "olá")
    assert chosen is not None and chosen.ref == "noto-sans" and warnings


def test_flood_detector_fulfils_phase3_contract() -> None:
    from mcp_translate_img.bubbles import BubbleDetector, BubbleShape, assign_regions
    from mcp_translate_img.models import BoundingBox, TextRegion
    from mcp_translate_img.render.bubbles import FloodBubbleDetector

    image, units = make_page((800, 600), [
        NAH,
        Bubble(["NARRATION"], (600, 450), "narração", shape="none", font_size=30),
    ])  # fmt: skip
    regions = []
    for u in units:
        for r in u["regions"]:
            b = r["bbox"]
            regions.append(TextRegion(id=r["id"], bbox=BoundingBox(b["x"], b["y"], b["width"],
                                                                   b["height"]),
                                      polygon=tuple(tuple(p) for p in r["polygon"]),  # type: ignore[misc]
                                      text=r["text"]))  # fmt: skip
    detector = FloodBubbleDetector()
    assert isinstance(detector, BubbleDetector)
    result = detector.detect(image, regions)
    assert result.heuristic and result.method == "flood_v1"
    assert len(result.bubbles) == 1 and result.bubbles[0].shape == BubbleShape.ROUND
    assert result.unassigned_region_ids == (regions[1].id,)
    assigned, loose = assign_regions(result.bubbles, regions)
    assert assigned[result.bubbles[0].id] == [regions[0].id] and loose == [regions[1].id]
    assert result.to_dict()["contract_version"] == "0.1"


class _FakeAI:
    """Provedor de teste (não é IA: declarado ``is_mock``) para o portão de qualidade."""

    name = "fake"
    is_mock = True

    def __init__(self, answer: np.ndarray | None = None, flat: int | None = None) -> None:
        self.answer, self.flat = answer, flat

    def inpaint(self, rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
        if self.flat is not None:
            return np.full_like(rgb, self.flat)
        assert self.answer is not None
        return self.answer[: rgb.shape[0], : rgb.shape[1]].copy()

    def describe(self) -> dict[str, Any]:
        return {"model": "fake", "is_mock": True}


def test_ai_quality_gate_rejects_ghosts_and_accepts_faithful_fill() -> None:
    tone = np.full((120, 200, 3), 210, np.uint8)
    tone[::5, ::5] = 60
    clean_tone = tone.copy()
    removal = np.zeros((120, 200), bool)
    removal[50:60, 60:140] = True
    authorized = np.zeros_like(removal)
    authorized[40:70, 50:150] = True
    tone[removal] = 255
    snapshot = tone.copy()
    # Mancha lisa sobre retícula ("fantasma" das letras): rejeitada, nada muda.
    res = clean_unit(tone, authorized, removal, method="ai", provider=_FakeAI(flat=200))
    assert not res.applied and "textura não reconstruída" in res.reason
    assert np.array_equal(tone, snapshot)
    res = clean_unit(tone, authorized, removal, method="ai", provider=_FakeAI(flat=40))
    assert not res.applied and "cor média deslocada" in res.reason
    # Preenchimento com a mesma retícula (estatisticamente fiel): aceito.
    res = clean_unit(tone, authorized, removal, method="ai", provider=_FakeAI(answer=clean_tone))
    assert res.applied and res.method == "ai"
    # A IA recebe um buraco um pouco maior (franja de antialiasing), sempre dentro da
    # área autorizada: fora dela nada muda.
    assert np.array_equal(tone[~authorized], snapshot[~authorized])
    assert res.pixels > int(removal.sum())


def test_intentional_preservation_keeps_original_unless_reviewed() -> None:
    image, units = make_page((800, 600), [NAH])
    units[0]["preservation"] = {"kind": "policy", "reason": "política do projeto: url"}
    raster, result = render(image, units)
    assert result.outcomes[0].state == "preserved"
    assert result.outcomes[0].reasons[0].startswith("intentional_preservation")
    assert np.array_equal(result.final, raster.pixels)
    units[0]["status"] = "reviewed"  # tradução revisada vence a política
    _raster, result = render(image, units)
    assert result.outcomes[0].state == "rendered"
    units[0]["preservation"] = {"kind": "user_approved", "reason": "decisão do usuário"}
    _raster, result = render(image, units)
    assert result.outcomes[0].state == "preserved"


@pytest.mark.parametrize("cut", [(200, 95), (230, 110), (150, 100)])
def test_l57_lines_share_one_axis_when_neighbour_narrows_the_top(cut: tuple[int, int]) -> None:
    """004-C §20: um contêiner vizinho que estreita só o topo da área não pode tirar a
    primeira linha do eixo das demais (L57)."""
    yy, xx = np.ogrid[:260, :360]
    area = ((xx - 180) / 170) ** 2 + ((yy - 130) / 120) ** 2 <= 1
    area[: cut[1], : cut[0]] = False
    request = LayoutRequest(text="the storm will pass before the sun rises again", area=area,
                            chain=["noto-sans"], min_size=12, max_size=30)  # fmt: skip
    layout = layout_text(request, FONTS)
    assert layout.fits
    centers = [line.x + line.width / 2 for line in layout.lines]
    assert max(centers) - min(centers) <= 2
    for line in layout.lines:  # nenhuma linha sai da área
        assert area[line.y + layout.line_height // 2, line.x : line.x + line.width].all()


# ------------------------------------------------------------------ memória (004-C §21)


def _reference_composite(work: np.ndarray, layer: Image.Image, has_alpha: bool) -> np.ndarray:
    """Fórmula original, na página inteira, para conferir a versão por pixels de texto."""
    final = work.copy()
    rgba = np.asarray(layer, dtype=np.float64)
    alpha = rgba[:, :, 3:4] / 255.0
    where = alpha[:, :, 0] > 0
    text = rgba[:, :, :3]
    base = work[:, :, :3].astype(np.float64)
    if has_alpha:
        base_a = work[:, :, -1:].astype(np.float64) / 255.0
        out_a = alpha + base_a * (1 - alpha)
        safe = np.where(out_a > 0, out_a, 1.0)
        mixed = (text * alpha + base * base_a * (1 - alpha)) / safe
        final[:, :, -1][where] = np.clip(np.rint(out_a[:, :, 0] * 255), 0, 255)[where]
    else:
        mixed = text * alpha + base * (1 - alpha)
    final[:, :, :3][where] = np.clip(np.rint(mixed), 0, 255).astype(np.uint8)[where]
    return final


@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
def test_composite_on_text_pixels_matches_full_page_formula(mode: str) -> None:
    from mcp_translate_img.render.page import composite

    rng = np.random.default_rng(7)
    channels = 4 if mode == "RGBA" else 3
    pixels = rng.integers(0, 256, (120, 90, channels), dtype=np.uint8)
    raster = raster_from_bytes(png_bytes(Image.fromarray(pixels, mode)))
    layer = np.zeros((120, 90, 4), np.uint8)
    hit = rng.random((120, 90)) < 0.1
    layer[hit] = rng.integers(0, 256, (int(hit.sum()), 4))
    layer[hit, 3] = rng.integers(1, 256, int(hit.sum()))
    image = Image.fromarray(layer, "RGBA")
    out = composite(raster.pixels, image, raster)
    assert np.array_equal(out, _reference_composite(raster.pixels, image, mode == "RGBA"))


def test_long_page_keeps_cropped_layers_and_local_masks() -> None:
    """Página longa: a camada guardada por unidade é só o recorte do texto, e as
    máscaras calculadas no recorte da unidade continuam dentro da página."""
    image, units = make_page((420, 3000), [
        Bubble(["HELLO THERE."], (210, 300), "olá aí.", size=(300, 170)),
        Bubble(["WHERE ARE YOU?"], (210, 2600), "onde você está?", size=(300, 170)),
    ])  # fmt: skip
    raster, result = render(image, units)
    drawn = [o for o in result.outcomes if o.state in ("rendered", "review")]
    assert len(drawn) == 2
    for o in drawn:
        assert o.layer is not None
        assert o.layer.size[0] * o.layer.size[1] < 0.05 * 420 * 3000
        assert o.masks is not None and o.masks.authorized.shape == (3000, 420)
    assert result.check.ok
    assert_preserved_outside(raster, result)
    alpha = np.asarray(result.text_layer.getchannel("A")) > 0
    assert alpha[:1500].any() and alpha[1500:].any()


def test_text_effects_change_only_the_text_layer() -> None:
    """004-D §25: efeitos agem na camada de texto; sem efeito, a camada é a de antes."""
    from mcp_translate_img.render.typeset import TextEffects, draw_layout

    image, units = make_page((400, 300), [Bubble(["BOOM"], (200, 150), "BUM", font_size=40)])
    _raster, result = render(image, units)
    layout_doc = result.outcomes[0].layout
    assert layout_doc is not None
    from mcp_translate_img.render.fonts import FontManager

    fonts = FontManager()
    kwargs = {"fill": (0, 0, 0), "stroke_fill": None}
    base = draw_layout(layout_doc, fonts, (400, 300), **kwargs)  # type: ignore[arg-type]
    same = draw_layout(layout_doc, fonts, (400, 300), effects=TextEffects(), **kwargs)  # type: ignore[arg-type]
    assert np.array_equal(np.asarray(base), np.asarray(same))
    for effects in (TextEffects(outline=3), TextEffects(shadow=(3, 3)),
                    TextEffects(curve=0.3), TextEffects(perspective=0.4)):  # fmt: skip
        layer = draw_layout(layout_doc, fonts, (400, 300), effects=effects, **kwargs)  # type: ignore[arg-type]
        assert not np.array_equal(np.asarray(base), np.asarray(layer)), effects
        assert layer.getbbox() is not None


def test_forced_unit_covers_the_text_area_and_nothing_else() -> None:
    """⚡ Forçar tradução: sem limpeza segura, a pessoa manda cobrir e desenhar."""
    image, units = make_page((800, 600), [NAH])
    arr = np.array(image.convert("RGB"))
    noise = np.random.default_rng(5).integers(0, 255, arr.shape, dtype=np.uint8)
    ink = arr.sum(axis=2) < 200  # mantém as letras; o fundo vira textura
    arr = np.where(ink[:, :, None], arr, noise).astype(np.uint8)
    image = Image.fromarray(arr, "RGB")
    data = png_bytes(image)
    raster, result = render(image, units)
    assert result.outcomes[0].state == "preserved", result.outcomes[0].reasons
    assert np.array_equal(result.final, raster.pixels)
    text = units[0]["styled_translation"]
    ov = parse_override(units[0]["id"], {"basis": unit_basis(units[0], text), "force": True}, "t")
    raster, result = render(
        image, units, overrides=PageOverrides(sha(data), {units[0]["id"]: ov}, True)
    )
    outcome = result.outcomes[0]
    assert outcome.state in ("rendered", "review") and outcome.forced, outcome.reasons
    assert result.check.ok and result.check.changed_outside == 0
    assert_preserved_outside(raster, result)
    # "forçar" sobrevive a uma tradução nova (a aprovação visual, não).
    stale = parse_override(units[0]["id"], {"basis": "0" * 16, "force": True}, "t")
    _r, result = render(
        image, units, overrides=PageOverrides(sha(data), {units[0]["id"]: stale}, True)
    )
    assert result.outcomes[0].forced


@pytest.mark.parametrize("mode", ["blur", "none", "color"])
def test_forced_cover_modes(mode: str) -> None:
    """Forçar com cobertura escolhida: desfocar, sem fundo ou cor; nada muda fora da área."""
    image, units = make_page((800, 600), [NAH])
    data = png_bytes(image)
    text = units[0]["styled_translation"]
    ov = parse_override(
        units[0]["id"],
        {"basis": unit_basis(units[0], text), "force": True, "cover": mode},
        "t",
    )
    raster, result = render(
        image, units, overrides=PageOverrides(sha(data), {units[0]["id"]: ov}, True)
    )
    outcome = result.outcomes[0]
    assert outcome.forced and outcome.state in ("rendered", "review"), outcome.reasons
    assert outcome.masks is not None
    expected = {"blur": "forced_blur", "none": "forced_none", "color": "forced_cover"}[mode]
    assert outcome.masks.method == expected
    assert result.check.ok and result.check.changed_outside == 0
    assert_preserved_outside(raster, result)
    if mode != "none":
        assert outcome.colors["stroke"] or mode == "color"
    with pytest.raises(Exception, match="cover"):
        parse_override(units[0]["id"], {"basis": "0" * 16, "cover": "sparkles"}, "t")
