"""Renderização de uma página: limpeza + composição em camadas (Ordem 004, §16).

Camadas: (1) original → (2) máscara de remoção → (3) fundo reconstruído →
(4) camada de texto (RGBA transparente) → (5) composição final.

Para cada unidade, na ordem de leitura:

1. identidade e geometria revalidadas (``render.geometry``); unidade inválida
   fica **bloqueada**;
2. tradução pendente de revisão, marca manual ou correção visual obsoleta →
   original preservado;
3. balão (ou ausência) detectado; a área útil de balões compartilhados é
   dividida entre as unidades;
4. composição tipográfica **antes** da limpeza: se não couber (overflow) ou
   faltar glifo, nada é apagado;
5. máscaras de tinta e limpeza; fundo sem método seguro → original preservado;
6. texto desenhado; se sair da área de composição ou cobrir outro texto, a
   unidade é revertida (pixels originais restaurados).

No fim, a página inteira passa por ``render.validate``: qualquer pixel
alterado fora das máscaras autorizadas reprova a página e **nada** é gravado.
"""

from __future__ import annotations

import math
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw

from mcp_translate_img.render import bubbles as bubble_mod
from mcp_translate_img.render.clean import CleanResult, clean_unit, color_channels
from mcp_translate_img.render.fonts import FontManager
from mcp_translate_img.render.geometry import GeometryReport, UnitGeom, validate_units
from mcp_translate_img.render.inpaint import InpaintingProvider
from mcp_translate_img.render.masks import UnitMasks, build_masks, line_height
from mcp_translate_img.render.profile import RenderProfile, parse_color
from mcp_translate_img.render.raster import (
    Mask,
    Pixels,
    Raster,
    color_distance,
    color_distance_near,
    dilate,
    empty_mask,
    mask_bbox,
    polygon_mask,
    unit_text_area,
)
from mcp_translate_img.render.review import (
    PageOverrides,
    UnitVisualOverride,
    text_only_changed,
    unit_basis,
)
from mcp_translate_img.render.typeset import LayoutRequest, TextLayout, draw_layout, layout_text
from mcp_translate_img.render.validate import PageCheck, check_page

UNIT_STATES = ("rendered", "review", "preserved", "blocked", "failed")
DRAWN = ("rendered", "review")  # "review": desenhado, mas sinalizado
PAGE_RENDER_STATES = ("rendered", "review", "preserved", "failed")


@dataclass
class RenderOptions:
    profile: RenderProfile
    include_unreviewed: bool = False
    clean_method: str = "auto"
    inpainting: InpaintingProvider | None = None
    layers: frozenset[str] = frozenset()
    #: Perfil carregado com sobreposições do usuário.
    profile_overridden: bool = False
    #: Valores sobrepostos, gravados na chave para a exportação reverificar (004-B §6.3).
    profile_overrides: tuple[tuple[str, Any], ...] = ()


@dataclass
class UnitOutcome:
    unit_id: str
    state: str
    reasons: list[str] = field(default_factory=list)
    text: str | None = None
    bubble_id: str | None = None
    kind: str | None = None
    masks: UnitMasks | None = None
    clean: CleanResult | None = None
    layout: TextLayout | None = None
    colors: dict[str, Any] = field(default_factory=dict)
    override_version: int | None = None
    #: Camada RGBA só do recorte com texto; ``layer_origin`` = (x, y) na página
    #: (004-C §21: antes, uma camada do tamanho da página por unidade).
    layer: Image.Image | None = None
    layer_origin: tuple[int, int] = (0, 0)
    composition: Mask | None = None
    #: Unidade travada (``locked``): região copiada do resultado anterior.
    locked_region: Mask | None = None
    #: Estado LINGUÍSTICO (da tradução) e aprovação VISUAL, registrados separadamente.
    translation_status: str | None = None
    translation_origin: str | None = None
    visual_approved: bool = False
    #: 004-D §26: tradução complementar (original mantido; não é substituição).
    complement: bool = False
    #: A aprovação visual foi dada a outro texto: desenhado no automático, para revisar.
    stale_approval: bool = False
    #: "Forçar tradução": área coberta com a cor do fundo por ordem da pessoa.
    forced: bool = False

    @property
    def needs_review(self) -> bool:
        return self.state in ("review", "blocked", "failed") or (
            self.state == "preserved"
            and bool(self.reasons)
            and self.reasons not in (["manual_mark"], ["locked"])
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "unit_id": self.unit_id,
            "state": self.state,
            "needs_review": self.needs_review,
            "reasons": self.reasons,
            "text": self.text,
            "bubble_id": self.bubble_id,
            "kind": self.kind,
            "masks": self.masks.to_dict() if self.masks else None,
            "clean": self.clean.to_dict() if self.clean else None,
            "layout": self.layout.to_dict() if self.layout else None,
            "colors": self.colors,
            "visual_review_version": self.override_version,
            **({"complement": True} if self.complement else {}),
            **({"forced": True} if self.forced else {}),
            "translation_status": self.translation_status,
            "translation_origin": self.translation_origin,
            "linguistic_approved": self.translation_status == "approved",
            "visual_approved": self.visual_approved,
        }


@dataclass(frozen=True)
class VirtualPatch:
    """Parte de uma unidade virtual (004-C §12) que cabe a este arquivo.

    ``mask``: pixels autorizados da parte (linhas ``y0`` a ``y0 + altura``);
    ``pixels``: resultado da janela já validado nessas linhas.
    """

    virtual_id: str
    y0: int
    pixels: Pixels
    mask: Mask
    digest: str


@dataclass
class PageRender:
    final: Pixels
    clean: Pixels
    text_layer: Image.Image
    removal: Mask
    authorized: Mask
    outcomes: list[UnitOutcome]
    bubbles: list[bubble_mod.BubbleResult]
    geometry: GeometryReport
    check: PageCheck
    seconds: float
    state: str
    alerts: list[str] = field(default_factory=list)
    #: Unidades virtuais aplicadas a este arquivo e as recusadas por conflito.
    virtual_applied: list[str] = field(default_factory=list)
    virtual_conflicts: list[str] = field(default_factory=list)

    @property
    def summary(self) -> dict[str, int]:
        counts = dict.fromkeys(UNIT_STATES, 0)
        for o in self.outcomes:
            counts[o.state] += 1
        counts["units"] = len(self.outcomes)
        counts["needs_review"] = sum(1 for o in self.outcomes if o.needs_review)
        return counts


def unit_text(unit: Mapping[str, Any]) -> str | None:
    for key in ("final_translation", "styled_translation", "raw_translation"):
        value = unit.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def strip_markers(text: str, markers: Sequence[str]) -> tuple[str, str | None]:
    """Remove marcadores de metadado que envolvem a fala **inteira** (``#..#``, ``&..&``)."""
    stripped = text.strip()
    for marker in markers:
        if len(stripped) > 2 and stripped.startswith(marker) and stripped.endswith(marker):
            inner = stripped[1:-1]
            if marker not in inner and inner.strip():
                return inner.strip(), marker
    return text, None


def apply_case(text: str, case: str) -> str:
    if case == "upper":
        return text.upper()
    if case == "lower":
        return text.lower()
    return text


def speech_kind(
    unit: Mapping[str, Any], bubble: bubble_mod.BubbleResult, marker: str | None
) -> str:
    region_type = unit.get("region_type")
    if unit.get("emotion") == "shout" or marker == "#":
        return "shout"
    if marker == "&" or region_type == "narration":
        return "narration"
    if region_type in ("thought", "sfx", "sign"):
        return str(region_type)
    return "no_bubble" if bubble.kind == "no_bubble" else "speech"


def text_angle(unit: UnitGeom) -> float:
    """Inclinação do texto original (graus, anti-horário) estimada pelos polígonos OCR."""
    angles = []
    for region in unit.regions:
        poly = region.polygon
        if len(poly) == 4:
            (x1, y1), (x2, y2) = poly[0], poly[1]
            if x2 != x1:
                angles.append(-math.degrees(math.atan2(y2 - y1, x2 - x1)))
    if not angles:
        return 0.0
    angle = sorted(angles)[len(angles) // 2]
    return round(angle, 1) if 3.0 <= abs(angle) <= 60.0 else 0.0


def luminance(rgb: Sequence[float]) -> float:
    def channel(c: float) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(float(v)) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: Sequence[float], b: Sequence[float]) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


#: Balões cujas áreas internas se sobrepõem nesta fração (da menor) formam um único
#: contêiner: painéis de aviso/créditos detectados uma vez por parágrafo (004-B §17).
SHARED_CONTAINER_OVERLAP = 0.5


def _partition(
    members: Sequence[tuple[UnitGeom, Mask]], height: int, width: int
) -> dict[str, Mask]:
    """Divide áreas entre unidades: cada pixel fica com a unidade de texto mais próxima.

    ``members``: (unidade, área permitida). A unidade recebe a interseção da sua área
    com os pixels mais próximos dela; o cálculo é feito só no recorte das áreas.
    """
    if len(members) == 1:
        unit, area = members[0]
        return {unit.id: area}
    union = np.zeros((height, width), dtype=bool)
    for unit, area in members:
        union |= area | unit_text_area(unit, height, width)
    box = mask_bbox(union)
    if box is None:
        return {unit.id: area for unit, area in members}
    ys = slice(box["y"], box["y"] + box["height"])
    xs = slice(box["x"], box["x"] + box["width"])
    distances = []
    for unit, _ in members:
        inverse = (~unit_text_area(unit, height, width)[ys, xs]).astype(np.uint8)
        distances.append(cv2.distanceTransform(inverse, cv2.DIST_L2, 3))
    owner = np.argmin(np.stack(distances), axis=0)
    out: dict[str, Mask] = {}
    for i, (unit, area) in enumerate(members):
        mine = np.zeros((height, width), dtype=bool)
        mine[ys, xs] = area[ys, xs] & (owner == i)
        out[unit.id] = mine
    return out


#: Distância RGB ao fundo a partir da qual um pixel do contêiner é arte (ornamento,
#: linha, ícone) e não fundo. Mais alta que a tolerância do balão: só arte nítida.
FOREIGN_ART_DISTANCE = 60.0
#: Manchas menores que isto (px) são ruído/compressão, não arte.
FOREIGN_ART_MIN_PIXELS = 12


def avoid_foreign_art(
    area: Mask,
    rgb: Pixels,
    bubble: bubble_mod.BubbleResult,
    page_text: Mask,
    own_text: Mask,
    line: int,
) -> Mask:
    """Tira da área de composição o que não pode ser coberto (004-B §17).

    1. Texto de outras unidades da página (com margem): o texto novo nunca
       encosta em texto alheio, desenhado ou preservado;
    2. Arte dentro do contêiner (separadores, ícones): o interior preenchido do
       balão é área útil e o texto novo passaria por cima deles. Pixels nítidos que
       destoam do fundo e não pertencem a texto saem da área, com margem.

    O texto original da própria unidade não é afetado: é limpo pela máscara dela.
    """
    margin = max(2, line // 3)
    others = page_text & ~own_text
    obstacles = dilate(others, margin) if others.any() else np.zeros_like(area)
    area = area & ~obstacles
    if bubble.kind != "bubble" or bubble.background is None:
        return _block_bands(area, obstacles, own_text)
    box = mask_bbox(area)
    if box is None:
        return area
    ys = slice(box["y"], box["y"] + box["height"])
    xs = slice(box["x"], box["x"] + box["width"])
    bg = np.array(bubble.background[:3], dtype=np.float64)
    text_zone = dilate(page_text[ys, xs], margin)
    foreign = (color_distance(rgb[ys, xs], bg) > FOREIGN_ART_DISTANCE) & area[ys, xs] & ~text_zone
    if not foreign.any():
        return _block_bands(area, obstacles, own_text)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        foreign.astype(np.uint8), connectivity=8
    )
    keep = np.zeros(count, dtype=bool)
    keep[1:] = np.asarray(stats)[1:, cv2.CC_STAT_AREA] >= FOREIGN_ART_MIN_PIXELS
    art: Mask = keep[np.asarray(labels, dtype=np.int32)]
    if not art.any():
        return _block_bands(area, obstacles, own_text)
    grown = dilate(art, margin)
    out = area.copy()
    out[ys, xs] &= ~grown
    obstacles = obstacles.copy()
    obstacles[ys, xs] |= grown
    return _block_bands(out, obstacles, own_text)


def _block_bands(area: Mask, obstacles: Mask, own_text: Mask) -> Mask:
    """Bloqueia a faixa horizontal de cada obstáculo e mantém a parte da área do texto.

    Tirar só os pixels do obstáculo deixa fatias estreitas ao lado de títulos,
    assinaturas e separadores, e o texto novo se encaixava nelas (linha solta ao
    lado do título, palavras escorrendo para os lados da assinatura). Linhas da
    imagem que têm texto da própria unidade nunca são bloqueadas (balões lado a
    lado continuam com a exclusão só por colunas). Se nada da área continuar
    ligado ao texto da unidade, a área anterior é mantida.
    """
    box = mask_bbox(area)
    if box is None or not obstacles.any():
        return area
    xs = slice(box["x"], box["x"] + box["width"])
    blocked = obstacles[:, xs].any(axis=1) & ~own_text.any(axis=1)
    if not blocked.any():
        return area
    banded = area.copy()
    banded[blocked, :] = False
    count, labels = cv2.connectedComponents(banded.astype(np.uint8), connectivity=8)
    if count <= 1:
        return area
    label_map = np.asarray(labels, dtype=np.int32)
    hit = np.unique(label_map[own_text & banded])
    hit = hit[hit > 0]
    if hit.size == 0:
        return area
    kept: Mask = np.isin(label_map, hit)
    return kept


def shared_containers(
    detected: Sequence[bubble_mod.BubbleResult],
) -> list[list[bubble_mod.BubbleResult]]:
    """Agrupa balões que são, na prática, o mesmo contêiner (áreas sobrepostas)."""
    parent = list(range(len(detected)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    boxes = [b.bbox if b.kind == "bubble" else None for b in detected]
    for i, a in enumerate(detected):
        for j in range(i + 1, len(detected)):
            ba, bb = boxes[i], boxes[j]
            if ba is None or bb is None:
                continue
            y0, y1 = max(ba["y"], bb["y"]), min(ba["y"] + ba["height"], bb["y"] + bb["height"])
            x0, x1 = max(ba["x"], bb["x"]), min(ba["x"] + ba["width"], bb["x"] + bb["width"])
            if y0 >= y1 or x0 >= x1:
                continue
            ia, ib = a.interior[y0:y1, x0:x1], detected[j].interior[y0:y1, x0:x1]
            shared = int(np.count_nonzero(ia & ib))
            smaller = min(int(np.count_nonzero(a.interior)),
                          int(np.count_nonzero(detected[j].interior)))  # fmt: skip
            if smaller and shared >= SHARED_CONTAINER_OVERLAP * smaller:
                parent[find(j)] = find(i)
    groups: dict[int, list[bubble_mod.BubbleResult]] = {}
    for i, bubble in enumerate(detected):
        groups.setdefault(find(i), []).append(bubble)
    return list(groups.values())


def render_page(
    raster: Raster,
    units: Sequence[Mapping[str, Any]],
    *,
    page_id: str | None,
    options: RenderOptions,
    fonts: FontManager,
    overrides: PageOverrides | None = None,
    analysis_regions: Mapping[str, Mapping[str, Any]] | None = None,
    previous: PreviousRender | None = None,
    patches: Sequence[VirtualPatch] = (),
) -> PageRender:
    """Renderiza uma página. ``previous``: resultado anterior íntegro da mesma imagem,
    usado só por unidades travadas (``locked``). ``patches``: partes de unidades
    virtuais desta imagem (004-C); entram na máscara autorizada e na mesma
    verificação de pixels da página."""
    started = time.perf_counter()
    height, width = raster.height, raster.width
    rgb = raster.rgb()
    work = raster.pixels.copy()
    geometry = validate_units(
        units, page_id=page_id, width=width, height=height, analysis_regions=analysis_regions
    )
    by_id = {str(u.get("id")): u for u in units if isinstance(u, Mapping)}
    valid = sorted(geometry.units.values(), key=lambda u: (u.reading_order, u.id))
    detected = bubble_mod.detect_bubbles(rgb, valid)
    bubble_of: dict[str, bubble_mod.BubbleResult] = {}
    for bubble in detected:
        for uid in bubble.unit_ids:
            bubble_of[uid] = bubble
    composition_of: dict[str, Mask] = {}
    for group in shared_containers(detected):
        members = [(geometry.units[uid], b.usable) for b in group for uid in b.unit_ids]
        composition_of.update(_partition(members, height, width))
        if len(group) > 1:
            for bubble in group:
                if "shared_container" not in bubble.alerts:
                    bubble.alerts.append("shared_container")

    page_text = empty_mask(height, width)
    for geom in valid:
        page_text |= unit_text_area(geom, height, width)

    outcomes: list[UnitOutcome] = []
    page_alerts: list[str] = []
    if overrides is not None and not overrides.image_matches and overrides.units:
        page_alerts.append("visual_review_image_changed")
    for raw_id, raw in by_id.items():
        if raw_id not in geometry.units:
            reasons = [str(i) for i in geometry.issues_for(raw_id)] or ["geometria inválida"]
            outcomes.append(UnitOutcome(raw_id, "blocked", reasons, unit_text(raw)))
    for issue in geometry.issues:
        if issue.unit_id is None:
            page_alerts.append(str(issue))

    drawn = empty_mask(height, width)
    for geom in valid:
        raw = by_id[geom.id]
        ov = overrides.units.get(geom.id) if overrides else None
        if ov is not None and ov.mark == "locked" and _basis_ok(ov, overrides, raw):
            outcome = _locked_unit(raw, geom, bubble_of[geom.id], composition_of.get(geom.id),
                                   ov, work, rgb, previous)  # fmt: skip
            outcomes.append(outcome)
            continue
        outcome = _render_unit(
            raw, geom, bubble_of[geom.id], composition_of.get(geom.id), ov, overrides,
            work, rgb, raster, options, fonts, page_text,
        )  # fmt: skip
        if outcome.state in DRAWN and outcome.layer is not None:
            alpha, rows, cols = _layer_alpha(outcome)
            if (alpha & drawn[rows, cols]).any():
                _revert(work, raster.pixels, outcome)
                outcome.state, outcome.reasons = "preserved", ["text_overlap"]
                outcome.layer = None
            else:
                drawn[rows, cols] |= alpha
        outcomes.append(outcome)

    # Texto novo não pode cobrir texto original que ficou preservado.
    kept_text = empty_mask(height, width)
    for o in outcomes:
        if o.state not in DRAWN and o.unit_id in geometry.units:
            kept_text |= unit_text_area(geometry.units[o.unit_id], height, width)
    for o in outcomes:
        if o.state in DRAWN and o.layer is not None:
            alpha, rows, cols = _layer_alpha(o)
            if (alpha & kept_text[rows, cols]).any():
                _revert(work, raster.pixels, o)
                o.state, o.reasons, o.layer = "preserved", ["covers_preserved_text"], None

    # Redesenhar: áreas pintadas pela pessoa são reconstruídas (antes do texto novo).
    redraw_area = empty_mask(height, width)
    if overrides is not None and overrides.redraw:
        from mcp_translate_img.render.redraw import apply_redraw, stroke_mask

        redraw_area = stroke_mask(overrides.redraw, height, width)
        if redraw_area.any():
            provider = options.inpainting
            if provider is not None and getattr(provider, "name", "none") == "none":
                provider = None
            _method, warnings = apply_redraw(work, redraw_area, provider)
            page_alerts.extend(warnings)

    clean = work.copy()
    text_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    removal = redraw_area.copy()
    authorized = redraw_area.copy()
    for o in outcomes:
        if o.locked_region is not None:
            authorized |= o.locked_region
        if o.state in DRAWN and o.layer is not None and o.masks is not None:
            text_layer.alpha_composite(o.layer, dest=o.layer_origin)
            removal |= o.masks.removal
            authorized |= o.masks.removal
            if o.composition is not None:
                authorized |= o.composition
    for o in outcomes:
        raw_unit = by_id.get(o.unit_id) or {}
        o.translation_status = raw_unit.get("status")
        o.translation_origin = raw_unit.get("origin")
        ov_unit = overrides.units.get(o.unit_id) if overrides is not None else None
        o.visual_approved = (
            ov_unit is not None
            and ov_unit.mark == "approved"
            and overrides is not None
            and overrides.image_matches
            and o.text is not None
            and ov_unit.basis == unit_basis(raw_unit, unit_text(raw_unit) or "")
        )
    final = composite(work, text_layer, raster)
    applied, conflicts = _apply_patches(final, authorized, patches, page_alerts)
    check = check_page(raster, final, authorized)
    summary_states = {o.state for o in outcomes}
    if not check.ok:
        state = "failed"
        final = raster.pixels.copy()
        applied = []
    elif not outcomes:
        state = "rendered"
    elif not summary_states & set(DRAWN):
        state = "preserved" if all(not o.needs_review for o in outcomes) else "review"
    elif any(o.needs_review for o in outcomes) or page_alerts:
        state = "review"
    else:
        state = "rendered"
    return PageRender(
        final=final, clean=clean, text_layer=text_layer, removal=removal,
        authorized=authorized, outcomes=outcomes, bubbles=detected, geometry=geometry,
        check=check, seconds=time.perf_counter() - started, state=state, alerts=page_alerts,
        virtual_applied=applied, virtual_conflicts=conflicts,
    )  # fmt: skip


def _layer_alpha(outcome: UnitOutcome) -> tuple[Mask, slice, slice]:
    """Alfa (>0) da camada recortada e as fatias correspondentes da página."""
    assert outcome.layer is not None
    x, y = outcome.layer_origin
    width, height = outcome.layer.size
    alpha = np.asarray(outcome.layer.getchannel("A")) > 0
    return alpha, slice(y, y + height), slice(x, x + width)


def _apply_patches(
    final: Pixels, authorized: Mask, patches: Sequence[VirtualPatch], alerts: list[str]
) -> tuple[list[str], list[str]]:
    """Aplica as partes virtuais que não colidem com o que a página já alterou."""
    applied: list[str] = []
    conflicts: list[str] = []
    height = final.shape[0]
    for patch in patches:
        rows = patch.mask.shape[0]
        y0, y1 = patch.y0, patch.y0 + rows
        if (
            y0 < 0
            or y1 > height
            or patch.mask.shape[1] != final.shape[1]
            or patch.pixels.shape != (rows, final.shape[1], final.shape[2])
        ):
            conflicts.append(patch.virtual_id)
            alerts.append(f"virtual_conflict: {patch.virtual_id}: dimensões incompatíveis")
            continue
        if (authorized[y0:y1] & patch.mask).any():
            # A página já alterou estes pixels: aplicar os dois misturaria resultados.
            conflicts.append(patch.virtual_id)
            alerts.append(f"virtual_conflict: {patch.virtual_id}: área já usada pela página")
            continue
        region = final[y0:y1]
        region[patch.mask] = patch.pixels[patch.mask]
        authorized[y0:y1] |= patch.mask
        applied.append(patch.virtual_id)
    return applied, conflicts


@dataclass
class PreviousRender:
    """Resultado anterior verificado (mesma imagem): pixels finais e estados por unidade."""

    pixels: Pixels
    unit_states: dict[str, str]


def _basis_ok(
    ov: UnitVisualOverride, overrides: PageOverrides | None, raw: Mapping[str, Any]
) -> bool:
    text = unit_text(raw)
    return (
        overrides is not None and overrides.image_matches and text is not None
        and ov.basis == unit_basis(raw, text)
    )  # fmt: skip


def _locked_unit(
    raw: Mapping[str, Any],
    geom: UnitGeom,
    bubble: bubble_mod.BubbleResult,
    composition: Mask | None,
    ov: UnitVisualOverride,
    work: Pixels,
    rgb: Pixels,
    previous: PreviousRender | None,
) -> UnitOutcome:
    """``locked``: execuções automáticas não mudam a unidade. Mantém o resultado
    anterior (só dentro da área autorizada da unidade) ou, sem ele, o original."""
    outcome = UnitOutcome(geom.id, "preserved", ["locked"], unit_text(raw), bubble.id)
    outcome.override_version = ov.version
    previous_state = previous.unit_states.get(geom.id) if previous is not None else None
    if previous is None or previous_state not in DRAWN:
        return outcome
    height, width = work.shape[:2]
    area = polygon_mask(height, width, ov.area) if ov.area else (
        composition if composition is not None else bubble.usable
    )  # fmt: skip
    masks = build_masks(rgb, geom, bubble)
    region = (area | masks.authorized) & np.any(previous.pixels != work, axis=2)
    work[region] = previous.pixels[region]
    outcome.locked_region = region
    outcome.state = previous_state
    outcome.reasons = ["locked"] + (
        ["locked_previous_review"] if previous_state == "review" else []
    )
    return outcome


def _revert(work: Pixels, original: Pixels, outcome: UnitOutcome) -> None:
    if outcome.masks is not None:
        work[outcome.masks.removal] = original[outcome.masks.removal]


def composite(work: Pixels, layer: Image.Image, raster: Raster) -> Pixels:
    """Aplica a camada de texto (alfa) sobre o fundo limpo, só onde há texto.

    004-C §21: as contas em ponto flutuante são feitas só nos pixels com texto
    (antes, na página inteira: ~1 GB temporário numa página de 800x16000). O
    resultado é idêntico, pixel a pixel.
    """
    final = work.copy()
    rgba = np.asarray(layer)
    where = rgba[:, :, 3] > 0
    if not where.any():
        return final
    src = rgba[where].astype(np.float64)  # (N, 4): só os pixels com texto
    alpha = src[:, 3:4] / 255.0
    channels = color_channels(work)
    if channels == 1:
        text = (src[:, 0] * 0.299 + src[:, 1] * 0.587 + src[:, 2] * 0.114)[:, None]
    else:
        text = src[:, :3]
    selected = work[where]
    base = selected[:, :channels].astype(np.float64)
    if raster.has_alpha:
        base_a = selected[:, -1:].astype(np.float64) / 255.0
        out_a = alpha + base_a * (1 - alpha)
        safe = np.where(out_a > 0, out_a, 1.0)
        mixed = (text * alpha + base * base_a * (1 - alpha)) / safe
        selected[:, -1] = np.clip(np.rint(out_a[:, 0] * 255), 0, 255)
    else:
        mixed = text * alpha + base * (1 - alpha)
    selected[:, :channels] = np.clip(np.rint(mixed), 0, 255).astype(np.uint8)
    final[where] = selected
    return final


def _bubble_from_override(
    bubble: bubble_mod.BubbleResult, polygon: list[tuple[int, int]], height: int, width: int
) -> bubble_mod.BubbleResult:
    interior = polygon_mask(height, width, polygon)
    box = mask_bbox(interior)
    margin = max(2, int(min(box["width"], box["height"]) * 0.08)) if box else 2
    from mcp_translate_img.render.raster import erode

    return bubble_mod.BubbleResult(
        id=bubble.id, unit_ids=list(bubble.unit_ids), region_ids=list(bubble.region_ids),
        shape=bubble.shape, kind="bubble", interior=interior, usable=erode(interior, margin),
        background=bubble.background, background_std=bubble.background_std,
        colored=bubble.colored, confidence=1.0, method="manual", alerts=["manual_bubble"],
        polygon=polygon,
    )  # fmt: skip


def _shift_slices(d: int, n: int) -> tuple[slice, slice]:
    """Origem e destino para deslocar um eixo de tamanho ``n`` em ``d`` pixels."""
    return (slice(0, n - d), slice(d, n)) if d >= 0 else (slice(-d, n), slice(0, n + d))


def _force_cover(
    work: Pixels,
    rgb: Pixels,
    geom: UnitGeom,
    area: Mask,
    height: int,
    width: int,
    mode: str = "color",
) -> tuple[UnitMasks, CleanResult, tuple[int, int, int]]:
    """ "Forçar tradução": cobre o retângulo do texto original.

    ``color``: cor do fundo ao redor; ``blur``: desfoca a área; ``none``: não mexe
    (a tradução vai por cima, com contorno). Só por ordem da pessoa. A área coberta
    e a de composição são as autorizadas; a verificação de pixels continua barrando
    qualquer mudança fora delas.
    """
    own = unit_text_area(geom, height, width)
    # Só o texto original é coberto (a área de composição pode passar do contorno).
    box = mask_bbox(own) or mask_bbox(area)
    rect = np.zeros((height, width), dtype=bool)
    if box is not None:
        pad = 4
        y0, x0 = max(0, box["y"] - pad), max(0, box["x"] - pad)
        y1 = min(height, box["y"] + box["height"] + pad)
        x1 = min(width, box["x"] + box["width"] + pad)
        rect[y0:y1, x0:x1] = True
    ring = dilate(rect, 4) & ~rect
    sample = rgb[ring] if ring.any() else rgb[rect]
    color = (
        tuple(int(c) for c in np.median(sample.reshape(-1, 3), axis=0))
        if sample.size
        else (
            255,
            255,
            255,
        )
    )
    cover = (color[0], color[1], color[2])
    if mode == "none":
        inside = rgb[rect] if rect.any() else rgb.reshape(-1, 3)
        tone = tuple(int(c) for c in np.median(inside.reshape(-1, 3), axis=0))
        masks = UnitMasks(geom.id, authorized=area, removal=np.zeros_like(area),
                          composition=area, method="forced_none")  # fmt: skip
        cleaned = CleanResult("none", True, "forçado pela pessoa: sem fundo, original mantido",
                              0.0, 0)  # fmt: skip
        return masks, cleaned, (tone[0], tone[1], tone[2])
    if mode == "blur" and box is not None:
        # Desfoque forte só dentro do retângulo; o recorte maior evita borda escura.
        margin = max(8, box["height"] // 2)
        cy0, cx0 = max(0, y0 - margin), max(0, x0 - margin)
        cy1, cx1 = min(height, y1 + margin), min(width, x1 + margin)
        crop = np.ascontiguousarray(work[cy0:cy1, cx0:cx1])
        sigma = max(4.0, min(box["height"], box["width"]) / 4)
        blurred = cv2.GaussianBlur(crop, (0, 0), sigmaX=sigma, sigmaY=sigma)
        if blurred.ndim == 2 and crop.ndim == 3:
            blurred = blurred[:, :, None]
        local = rect[cy0:cy1, cx0:cx1]
        crop[local] = blurred[local]
        work[cy0:cy1, cx0:cx1] = crop
        tone = (
            tuple(int(c) for c in np.median(crop[local][:, :3].reshape(-1, 3), axis=0))
            if crop.ndim == 3 and crop.shape[2] >= 3
            else cover
        )
        masks = UnitMasks(geom.id, authorized=rect | area, removal=rect, composition=area,
                          method="forced_blur")  # fmt: skip
        cleaned = CleanResult("blur", True, "forçado pela pessoa: texto original desfocado",
                              0.0, int(rect.sum()))  # fmt: skip
        return masks, cleaned, (tone[0], tone[1], tone[2])
    channels = work.shape[2]
    value = np.array([*cover, 255][:channels] if channels != 1 else [int(np.mean(cover))],
                     dtype=work.dtype)  # fmt: skip
    work[rect] = value
    masks = UnitMasks(geom.id, authorized=rect | area, removal=rect, composition=area,
                      method="forced_cover")  # fmt: skip
    cleaned = CleanResult("cover", True, "forçado pela pessoa: área coberta com a cor do fundo",
                          0.0, int(rect.sum()))  # fmt: skip
    return masks, cleaned, cover


def _render_unit(
    raw: Mapping[str, Any],
    geom: UnitGeom,
    bubble: bubble_mod.BubbleResult,
    composition: Mask | None,
    ov: UnitVisualOverride | None,
    overrides: PageOverrides | None,
    work: Pixels,
    rgb: Pixels,
    raster: Raster,
    options: RenderOptions,
    fonts: FontManager,
    page_text: Mask | None = None,
) -> UnitOutcome:
    profile = options.profile
    height, width = raster.height, raster.width
    text = unit_text(raw)
    outcome = UnitOutcome(geom.id, "preserved", [], text, bubble.id)
    if text is None or raw.get("status") == "failed":
        outcome.reasons.append("no_translation")
        return outcome
    # Balão criado à mão já é uma ordem da pessoa: sem limpeza segura, cobre e escreve.
    forced = bool(ov is not None and ov.force) or (
        re.fullmatch(r"m\d{1,4}", geom.group_id) is not None
    )
    cover_mode = ov.cover if ov is not None and ov.force else None
    if ov is not None:
        outcome.override_version = ov.version
        if overrides is not None and not overrides.image_matches:
            outcome.reasons.append("stale_visual_review: imagem mudou")
            return outcome
        if ov.basis != unit_basis(raw, text) and ov.only_approval():
            # Só a aprovação visual ficou velha (o texto mudou depois): ela deixa de
            # valer e o balão é desenhado no automático, pendente de nova aprovação.
            outcome.stale_approval = ov.mark == "approved"
            ov = None  # "forçar" continua valendo (decisão sobre o balão, não sobre o texto)
        elif ov.basis != unit_basis(raw, text) and text_only_changed(ov, raw):
            # Só o texto mudou e o balão é o mesmo: posição, área e aparência ajustadas
            # pela pessoa continuam valendo; a aprovação visual deixa de valer e as
            # quebras de linha manuais (que guardam as palavras antigas) são ignoradas.
            # Os ajustes foram feitos para outro texto: o balão fica para conferir.
            outcome.stale_approval = True
            ov = replace(ov, mark=None if ov.mark == "approved" else ov.mark, lines=None)
        elif ov.basis != unit_basis(raw, text):
            outcome.reasons.append("stale_visual_review: geometria ou tradução mudou")
            return outcome
    if ov is not None:
        if ov.mark in ("do_not_translate", "preserve_original"):
            outcome.reasons.append("manual_mark")
            return outcome
        if ov.mark == "pending":
            outcome.reasons.append("visual_review_pending")
            return outcome
        if ov.mark == "complement" and not ov.area:
            outcome.reasons.append("complement_needs_area")
            return outcome
    # 004-D §26: complemento decidido por uma pessoa: o original não é removido, então
    # suspeita de origem e preservação intencional não impedem o desenho.
    complement = ov is not None and ov.mark == "complement"
    # Aprovação VISUAL (marca ``approved``) não aprova o conteúdo: a pendência
    # linguística vem só da tradução (``review.json`` → ``translation.json``).
    approved = ov is not None and ov.mark == "approved"
    human = raw.get("status") in ("reviewed", "approved") or raw.get("origin") == "manual"
    keep = raw.get("preservation")
    if (
        not complement
        and isinstance(keep, dict)
        and (keep.get("kind") == "user_approved" or not human)
    ):
        # Preservação intencional (004-C §6): fica no original por política ou decisão.
        outcome.reasons.append(f"intentional_preservation: {keep.get('reason', '')}")
        return outcome
    if raw.get("source_suspect") and not human and not complement:
        # Provável arte lida pelo OCR: desenhar a tradução cobriria a arte com ruído.
        outcome.reasons.append("ocr_suspect")
        return outcome
    same = text.strip().casefold() == str(raw.get("source_text", "")).strip().casefold()
    if not human and same:
        outcome.reasons.append("identical_to_source")
        return outcome
    pending = bool(raw.get("needs_review")) or raw.get("status") not in (
        "translated", "reviewed", "approved",
    )  # fmt: skip
    if pending and not options.include_unreviewed:
        outcome.reasons.append("translation_pending_review")
        return outcome
    if ov is not None and ov.bubble:
        bubble = _bubble_from_override(bubble, ov.bubble, height, width)
        composition = bubble.usable
    area = composition if composition is not None else bubble.usable
    if ov is not None and ov.area:
        area = polygon_mask(height, width, ov.area)
    elif page_text is not None:
        own = unit_text_area(geom, height, width)
        area = avoid_foreign_art(area, rgb, bubble, page_text, own, line_height(geom))
    outcome.composition = area

    display = text
    if ov is not None and ov.lines:
        # Quebras manuais só mudam ONDE o texto quebra; o texto em si não pode mudar.
        if " ".join(ov.lines.split()) == " ".join(text.split()):
            display = ov.lines
        else:
            outcome.reasons.append("visual_lines_mismatch")
            return outcome
    display, marker = strip_markers(display, profile.strip_markers)
    display = apply_case(display, profile.case)
    kind = speech_kind(raw, bubble, marker)
    outcome.kind = kind
    outcome.text = display
    chain = list(profile.chain(kind))
    if ov is not None and ov.font:
        chain.insert(0, ov.font)
    lh = line_height(geom)
    scale = profile.shout_scale if kind == "shout" else 1.0
    max_size = max(
        profile.min_size, min(profile.max_size, int(lh * profile.max_size_ratio * scale))
    )
    language = str(raw.get("target_language") or "") or None
    vertical = raw.get("orientation") == "vertical" and (language or "") in (
        profile.vertical_languages
    )
    request = LayoutRequest(
        text=display, area=area, chain=chain, min_size=profile.min_size, max_size=max_size,
        line_spacing=ov.line_spacing if ov and ov.line_spacing else profile.line_spacing,
        letter_spacing=ov.letter_spacing if ov and ov.letter_spacing is not None
        else profile.letter_spacing,
        align=profile.align, stroke_ratio=profile.stroke_ratio, language=language,
        vertical=vertical, hyphenate=profile.hyphenate,
        fixed_size=ov.font_size if ov else None, explicit_lines=bool(ov and ov.lines),
        tight_fallback=profile.tight_fallback,
    )  # fmt: skip
    angle = ov.rotation if ov is not None and ov.rotation else text_angle(geom)
    box = mask_bbox(area)
    center = (box["x"] + box["width"] // 2, box["y"] + box["height"] // 2) if box else None
    if angle and center is not None:
        # Composição no referencial do texto: área girada, layout reto, camada girada de volta.
        rotated = Image.fromarray(area.astype(np.uint8) * 255, "L").rotate(
            -angle, resample=Image.Resampling.NEAREST, center=center
        )
        request = replace(request, area=np.asarray(rotated) > 127)
    layout = layout_text(request, fonts)
    outcome.layout = layout
    if not layout.fits:
        outcome.reasons.append(layout.reason or "overflow")
        return outcome

    if complement:
        # Nada é removido: só a área desenhada pela pessoa pode mudar.
        masks = UnitMasks(geom.id, authorized=area, removal=np.zeros_like(area),
                          composition=area, method="complement")  # fmt: skip
        outcome.masks = masks
        outcome.complement = True
        cleaned = CleanResult("none", True, "complemento: original mantido", 0.0, 0)
        outcome.clean = cleaned
    else:
        own_text = unit_text_area(geom, height, width)
        masks = build_masks(
            rgb, geom, bubble,
            add=ov.removal_add if ov else (), subtract=ov.removal_subtract if ov else (),
            known_text=None if page_text is None else page_text & ~own_text,
        )  # fmt: skip
        outcome.masks = masks
        # Balão criado à mão sobre área sem texto: nada a apagar; a área marcada pela
        # pessoa é a autorizada para escrever (como no complemento, nada é removido).
        blank_manual = (
            not masks.ok
            and set(masks.alerts) <= {"empty_mask", "textured_background"}
            and re.fullmatch(r"m\d{1,4}", geom.group_id) is not None
        )
        if blank_manual:
            masks = UnitMasks(geom.id, authorized=area, removal=np.zeros_like(area),
                              composition=area, method="manual_blank")  # fmt: skip
            outcome.masks = masks
        elif not masks.ok and not forced:
            outcome.reasons += masks.alerts
            return outcome
        method = ov.clean_method if ov and ov.clean_method else options.clean_method
        exclude = None
        if bubble.kind == "bubble":
            # O fundo a reconstruir é o de DENTRO do balão: contorno e arte de fora não
            # são amostra (texto encostado no contorno punha a linha no contexto).
            exclude = ~bubble.interior
        if bubble.flat and bubble.background is not None:
            bg_color = np.array(bubble.background[:3], dtype=np.float64)
            far = color_distance_near(rgb, bg_color, masks.authorized, 8) > 45  # contexto: até 6 px
            inner_far = far & bubble.interior & ~masks.removal
            exclude = inner_far if exclude is None else exclude | inner_far
        if blank_manual:
            cleaned = CleanResult("none", True, "balão criado à mão: nada a apagar", 0.0, 0)
        elif not masks.ok or (forced and cover_mode):  # forçado: cobre direto
            cleaned = CleanResult("none", False, "cobertura escolhida pela pessoa", 0.0, 0)
        else:
            cleaned = clean_unit(
                work, masks.authorized, masks.removal, method=method,
                provider=options.inpainting, exclude=exclude,
            )  # fmt: skip
        outcome.clean = cleaned
        if (not cleaned.applied or cover_mode) and forced:
            masks, cleaned, cover_color = _force_cover(
                work, rgb, geom, area, height, width, cover_mode or "color"
            )
            outcome.masks = masks
            outcome.clean = cleaned
            outcome.forced = True
            bubble = replace(bubble, background=cover_color)
        elif not cleaned.applied:
            outcome.reasons.append(f"unsafe_background: {cleaned.reason}")
            return outcome

    bg = bubble.background or (255, 255, 255)
    stroke_mode = ov.stroke if ov and ov.stroke else profile.stroke
    color_text = ov.color if ov and ov.color else profile.color
    fill = parse_color(color_text) if color_text != "auto" else None
    readable_ink = (
        masks.ink_color is not None and contrast_ratio(masks.ink_color, bg) >= profile.min_contrast
    )
    if fill is None and readable_ink:
        fill = masks.ink_color  # cor da tinta original, legível sobre o fundo
    if fill is None:
        fill = (0, 0, 0) if luminance(bg) > 0.18 else (255, 255, 255)
    opposite = (255, 255, 255) if luminance(fill) < 0.5 else (0, 0, 0)
    ratio = contrast_ratio(fill, bg)
    use_stroke = stroke_mode == "always" or (
        stroke_mode == "auto"
        and (
            ratio < profile.min_contrast
            or bubble.kind == "no_bubble"
            or complement
            or (not complement and masks.method == "manual_blank" and not bubble.flat)
            or masks.method in ("forced_blur", "forced_none")
        )
    )
    outcome.colors = {
        "fill": "#{:02x}{:02x}{:02x}".format(*fill),
        "stroke": "#{:02x}{:02x}{:02x}".format(*opposite) if use_stroke else None,
        "background": list(bg),
        "contrast": round(ratio, 2),
    }
    if ov is not None and ov.effects().active:
        outcome.colors["effects"] = ov.effects().to_dict()
    if ratio < profile.min_contrast and not use_stroke:
        outcome.reasons.append(f"low_contrast {ratio:.2f}")
    dx, dy = ov.offset if ov else (0, 0)
    if dx or dy:
        for line in layout.lines:
            line.x += dx
            line.y += dy
        # A pessoa moveu o texto: o lugar para onde ele foi também é área autorizada.
        moved = np.zeros_like(area)
        h0, w0 = area.shape
        ys, yd = _shift_slices(dy, h0)
        xs, xd = _shift_slices(dx, w0)
        if abs(dy) < h0 and abs(dx) < w0:
            moved[yd, xd] = area[ys, xs]
        area = area | moved
        outcome.composition = area
    layer = draw_layout(
        layout, fonts, (width, height), fill=fill,
        stroke_fill=opposite if use_stroke else None,
        letter_spacing=(
            layout.letter_spacing if layout.letter_spacing is not None else request.letter_spacing
        ),
        rotation=angle, center=center,
        effects=ov.effects() if ov is not None else None,
    )  # fmt: skip
    alpha = np.asarray(layer.getchannel("A")) > 0
    outside = alpha & ~area
    if outside.any():
        work[masks.removal] = raster.pixels[masks.removal]
        outcome.reasons.append(f"text_clipped: {int(outside.sum())} px fora da área")
        return outcome
    # Guarda só o recorte com texto (camada vazia: um pixel transparente, para que a
    # unidade continue contando como desenhada, com a sua limpeza autorizada).
    crop = layer.getbbox() or (0, 0, 1, 1)
    outcome.layer, outcome.layer_origin = layer.crop(crop), (crop[0], crop[1])
    outcome.state = "rendered"
    # Desenhado, mas sinalizado para revisão humana (a marca ``approved`` registra
    # que uma pessoa já conferiu esta unidade com esta geometria e esta tradução).
    if bubble.kind == "no_bubble" and not approved:
        outcome.reasons.append("no_bubble_found")
    if pending:
        outcome.reasons.append("translation_not_reviewed")
    if layout.tight and not approved:
        outcome.reasons.append("tight_typography")
    if cleaned.method == "ai" and not approved:
        # Preenchimento gerado por IA: aprovado pelo portão automático, mas sempre
        # conferido por uma pessoa.
        outcome.reasons.append("ai_inpainting")
    experimental = options.inpainting is not None and options.inpainting.describe().get(
        "experimental"
    )
    if cleaned.method == "ai" and experimental:
        # 004-D §21: modelo de licença não comprovada; mesmo aprovado, fica marcado.
        outcome.reasons.append("experimental_model")
    if complement:
        outcome.reasons.append("complementary_translation")
    if outcome.stale_approval:
        outcome.reasons.append("visual_approval_outdated")
    if "possible_missed_text" in masks.alerts and not approved:
        outcome.reasons.append("possible_missed_text")
    if outcome.reasons:
        outcome.state = "review"
    return outcome


def diagnostic_bubbles(raster: Raster, render: PageRender) -> Image.Image:
    """Cópia RGB com contornos dos balões, áreas úteis e ids (nunca o original)."""
    image = Image.fromarray(raster.rgb(), "RGB")
    draw = ImageDraw.Draw(image)
    for bubble in render.bubbles:
        color = (0, 160, 255) if bubble.kind == "bubble" else (255, 120, 0)
        if len(bubble.polygon) >= 3:
            draw.polygon(bubble.polygon, outline=color, width=3)
        box = mask_bbox(bubble.usable)
        if box:
            draw.rectangle([box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]],
                           outline=(0, 200, 0), width=1)  # fmt: skip
        bb = bubble.bbox
        if bb:
            label = f"{bubble.id} {bubble.shape.value} {bubble.confidence:.2f}"
            draw.text((bb["x"] + 2, max(bb["y"] - 12, 0)), label, fill=color)
    return image


def diagnostic_ocr(raster: Raster, render: PageRender) -> Image.Image:
    image = Image.fromarray(raster.rgb(), "RGB")
    draw = ImageDraw.Draw(image)
    for unit in render.geometry.units.values():
        for region in unit.regions:
            b = region.bbox
            draw.rectangle([b["x"], b["y"], b["x"] + b["width"], b["y"] + b["height"]],
                           outline=(255, 0, 0), width=2)  # fmt: skip
            if region.polygon:
                draw.polygon(list(region.polygon), outline=(255, 0, 255))
        draw.text((unit.bbox["x"], max(unit.bbox["y"] - 12, 0)), unit.id, fill=(255, 0, 0))
    return image


def diagnostic_masks(render: PageRender) -> Image.Image:
    """Preto = intocado; cinza = área de composição; branco = remoção."""
    h, w = render.removal.shape
    canvas = np.zeros((h, w), dtype=np.uint8)
    canvas[render.authorized] = 110
    canvas[dilate(render.removal, 0)] = 255
    return Image.fromarray(canvas, "L")


def compare_image(raster: Raster, final: Pixels) -> Image.Image:
    before = Image.fromarray(raster.rgb(), "RGB")
    after_raster = Raster(final, raster.mode, raster.sha256)
    after = Image.fromarray(after_raster.rgb(), "RGB")
    gap = 16
    canvas = Image.new("RGB", (before.width * 2 + gap, before.height), (255, 255, 255))
    canvas.paste(before, (0, 0))
    canvas.paste(after, (before.width + gap, 0))
    return canvas
