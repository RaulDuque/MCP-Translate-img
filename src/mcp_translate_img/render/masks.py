"""Máscaras de texto por pixel (Ordem 004, §8).

Para cada unidade são registradas três máscaras distintas:

* ``authorized`` — onde a remoção **pode** ocorrer: a área do texto (polígonos
  OCR) dilatada por uma folga proporcional à altura da linha, recortada ao
  interior do balão **erodido** (o contorno do balão nunca entra);
* ``removal`` — os pixels de tinta do texto original dentro de ``authorized``:
  pixels distantes da cor de fundo estimada (letras, acentos, pontuação,
  contornos e sombras), ampliados por 1-2 px para cobrir o antialiasing.
  O retângulo OCR inteiro **não** é usado como máscara;
* ``composition`` — onde o novo texto pode ser desenhado (área útil do balão,
  ou a área do texto original quando não há balão).

A máscara final de modificações autorizadas de uma página é a união de
``removal`` e ``composition`` de todas as unidades renderizadas; fora dela
nenhum pixel pode mudar (``render.validate``).

Correções manuais (``visual-review.json``) podem acrescentar ou subtrair
polígonos à máscara de remoção, sempre recortadas à página.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from mcp_translate_img.render.bubbles import BubbleResult
from mcp_translate_img.render.geometry import Point, UnitGeom
from mcp_translate_img.render.raster import (
    Mask,
    Pixels,
    color_distance_near,
    dilate,
    erode,
    mask_bbox,
    mask_digest,
    polygon_mask,
    unit_text_area,
)

INK_TOLERANCE = 45.0  # distância RGB ao fundo para ser considerado tinta
MAX_INK_FRACTION = 0.65  # tinta / área autorizada acima disso = máscara excessiva
MIN_INK_PIXELS = 6
HALO_RADIUS = 2  # px em volta da tinta removidos em fundo liso (antialiasing/JPEG)
HALO_TOLERANCE = 6.0  # distância ao fundo do halo mais externo
#: Alcance do "ringing" do JPEG em volta de letras claras sobre fundo escuro liso
#: (blocos 8x8): visto na avaliação 004-B como fantasma das letras após a limpeza.
HALO_WIDE = 8


@dataclass
class UnitMasks:
    unit_id: str
    authorized: Mask
    removal: Mask
    composition: Mask
    alerts: list[str] = field(default_factory=list)
    manual: bool = False
    method: str = "background_distance"
    ink_color: tuple[int, int, int] | None = None

    @property
    def ok(self) -> bool:
        return not {"empty_mask", "excessive_mask"} & set(self.alerts)

    def to_dict(self) -> dict[str, Any]:
        authorized = int(self.authorized.sum())
        removal = int(self.removal.sum())
        return {
            "unit_id": self.unit_id,
            "authorized": {"pixels": authorized, "bbox": mask_bbox(self.authorized),
                           "sha256": mask_digest(self.authorized)},
            "removal": {"pixels": removal, "bbox": mask_bbox(self.removal),
                        "sha256": mask_digest(self.removal)},
            "composition": {"pixels": int(self.composition.sum()),
                            "bbox": mask_bbox(self.composition),
                            "sha256": mask_digest(self.composition)},
            "ink_fraction": round(removal / authorized, 4) if authorized else 0.0,
            "manual": self.manual,
            "method": self.method,
            "ink_color": list(self.ink_color) if self.ink_color else None,
            "alerts": self.alerts,
        }  # fmt: skip


def line_height(unit: UnitGeom) -> int:
    heights = sorted(r.bbox["height"] for r in unit.regions)
    return heights[len(heights) // 2] if heights else 10


def _window(
    unit: UnitGeom, polygons: Sequence[Sequence[Point]], margin: int, height: int, width: int
) -> tuple[int, int, int, int]:
    """Recorte (y0, y1, x0, x1) com o texto da unidade e os polígonos manuais + margem."""
    xs: list[float] = []
    ys: list[float] = []
    for region in unit.regions:
        box = region.bbox
        xs += [box["x"], box["x"] + box["width"]]
        ys += [box["y"], box["y"] + box["height"]]
        for px, py in region.polygon or ():
            xs.append(px)
            ys.append(py)
    for poly in polygons:
        for px, py in poly:
            xs.append(px)
            ys.append(py)
    if not xs:
        return 0, height, 0, width
    return (
        max(0, int(min(ys)) - margin),
        min(height, int(np.ceil(max(ys))) + margin + 1),
        max(0, int(min(xs)) - margin),
        min(width, int(np.ceil(max(xs))) + margin + 1),
    )


def build_masks(
    rgb: Pixels,
    unit: UnitGeom,
    bubble: BubbleResult,
    *,
    tolerance: float = INK_TOLERANCE,
    add: Sequence[Sequence[Point]] = (),
    subtract: Sequence[Sequence[Point]] = (),
    known_text: Mask | None = None,
) -> UnitMasks:
    """Máscaras da unidade, calculadas num recorte em volta dela (004-C §21).

    Toda a conta depende só da vizinhança do texto: a área autorizada é o texto
    dilatado por ``pad``; o anel da paleta vai até 10 px; os halos, até
    ``HALO_WIDE``. Com margem maior que a soma desses raios, o resultado é
    idêntico ao calculado na página inteira, sem as dezenas de matrizes do
    tamanho da página que cada unidade criava (páginas longas de webtoon).
    """
    height, width = rgb.shape[:2]
    pad = max(3, int(line_height(unit) * 0.2))
    margin = pad + HALO_WIDE + 16
    y0, y1, x0, x1 = _window(unit, [*add, *subtract], margin, height, width)
    local = replace(bubble, interior=bubble.interior[y0:y1, x0:x1],
                    usable=bubble.usable[y0:y1, x0:x1])  # fmt: skip

    def moved(polys: Sequence[Sequence[Point]]) -> list[list[Point]]:
        return [[(px - x0, py - y0) for px, py in poly] for poly in polys]

    text_area = unit_text_area(unit, height, width, origin=(x0, y0), size=(y1 - y0, x1 - x0))
    known = None if known_text is None else known_text[y0:y1, x0:x1]
    masks = _build_local(rgb[y0:y1, x0:x1], unit, local, text_area, pad,
                         tolerance, moved(add), moved(subtract), known)  # fmt: skip
    for name in ("authorized", "removal"):
        full = np.zeros((height, width), dtype=bool)
        full[y0:y1, x0:x1] = getattr(masks, name)
        setattr(masks, name, full)
    masks.composition = bubble.usable
    return masks


def _build_local(
    rgb: Pixels,
    unit: UnitGeom,
    bubble: BubbleResult,
    text_area: Mask,
    pad: int,
    tolerance: float,
    add: Sequence[Sequence[Point]],
    subtract: Sequence[Sequence[Point]],
    known_text: Mask | None = None,
) -> UnitMasks:
    height, width = rgb.shape[:2]
    if bubble.flat:
        # Fundo liso: o halo do JPEG vai além do contorno do OCR (sempre dentro do balão).
        pad += HALO_WIDE
    authorized = dilate(text_area, pad)
    if bubble.kind == "bubble":
        authorized &= erode(bubble.interior, 2)
    if bubble.background is None:
        return UnitMasks(unit.id, authorized, np.zeros_like(authorized), bubble.usable,
                         ["no_background_estimate", "empty_mask"])  # fmt: skip
    flat = bubble.flat
    foreign = 0
    if flat:
        # Balão de fundo liso: tinta = tudo o que se afasta da cor do fundo.
        bg = np.array(bubble.background[:3], dtype=np.float64)
        bg_dist = color_distance_near(rgb, bg, authorized, HALO_WIDE + 2)
        ink = (bg_dist > tolerance) & authorized
        method = "background_distance"
    else:
        # Fundo texturizado/arte: tinta = cores presentes no texto e ausentes no anel.
        probe = dilate(text_area, MISSED_TEXT_REACH)
        ink, bg_dist, method = _ink_by_palette(rgb, text_area, authorized | probe, tolerance)
        # F4-05: só a tinta que toca o texto da unidade. Uma linha vizinha que o OCR
        # não leu (ou a ponta de outro texto) fica como está: apagá-la em parte
        # estragaria o original sem pôr tradução no lugar.
        own = own_strokes(ink, text_area)
        stray = ink & ~own
        if known_text is not None and known_text.any():
            stray &= ~dilate(known_text, 3)  # texto de outra unidade já lida
        foreign = int(stray.sum())
        ink = own & authorized
    # Antialiasing e contornos finos: amplia por tolerância menor, sem tocar o fundo.
    soft = (bg_dist > tolerance / 3) & dilate(ink, 2) & authorized
    removal = dilate(ink | soft, 1) & authorized & (bg_dist > tolerance / 4)
    removal |= ink
    near_flat = not flat and bubble.background_share >= NEAR_FLAT_SHARE
    if near_flat:
        # F4-05: texto fora de balão sobre área lisa (balão sem contorno, margem).
        # O halo claro das letras ficava na amostra do fundo e a limpeza recusava um
        # fundo branco como "complexo". Só a vizinhança da tinta da unidade.
        # Só pixels cuja cor fica ENTRE o fundo e a tinta (mistura do antialiasing):
        # a arte vizinha, de outra cor, nunca entra.
        bg = np.array(bubble.background[:3], dtype=np.float64)
        blend = _between(rgb, bg, np.median(rgb[ink], axis=0) if ink.any() else bg)
        halo = dilate(ink, HALO_WIDE) & authorized & (bg_dist > HALO_TOLERANCE) & blend
        removal |= halo
        method = "palette_near_flat"
    if flat:
        # Fundo liso: o halo do antialiasing e o "ringing" da compressão JPEG formam um
        # anel claro de 1 a 3 px em volta de cada letra. Visto na avaliação real
        # (004-A), esse anel deixava um "fantasma" das letras originais. Num fundo
        # liso, tudo o que fica perto da tinta é texto: entra na remoção, sempre
        # dentro da área autorizada, que nunca inclui o contorno do balão.
        removal |= dilate(ink, HALO_RADIUS) & authorized
        removal |= dilate(ink, HALO_RADIUS + 2) & authorized & (bg_dist > HALO_TOLERANCE)
        removal |= dilate(ink, HALO_WIDE) & authorized & (bg_dist > HALO_TOLERANCE)
    ink_count = int((ink | soft).sum())
    manual = False
    for poly in add:
        if len(poly) >= 3:
            removal |= polygon_mask(height, width, list(poly))
            manual = True
    for poly in subtract:
        if len(poly) >= 3:
            removal &= ~polygon_mask(height, width, list(poly))
            manual = True
    if manual:
        # Correção manual pode ir além da área automática, mas nunca do balão/página.
        authorized = authorized | removal
        if bubble.kind == "bubble":
            removal &= bubble.interior
            authorized &= bubble.interior
    alerts: list[str] = [] if flat else ["textured_background"]
    if foreign >= MISSED_TEXT_MIN_PIXELS:
        # F4-03: tinta da cor do texto colada na unidade e fora dela (ex.: "I..."
        # acima da fala). Provável linha que o OCR não leu: fica no original e a
        # unidade vai para revisão.
        alerts.append("possible_missed_text")
    count = int(removal.sum())
    # Máscara excessiva: medida na TINTA (não no halo ampliado), ou na remoção manual.
    measured = count if manual else ink_count
    if count < MIN_INK_PIXELS:
        alerts.append("empty_mask")
    elif measured > MAX_INK_FRACTION * max(int(authorized.sum()), 1):
        alerts.append("excessive_mask")
    # ``composition`` aponta para a área do balão (só leitura): sem cópia por unidade.
    masks = UnitMasks(unit.id, authorized, removal, bubble.usable, alerts, manual)
    masks.method = method
    if ink.any():
        # Núcleo das letras (mais distante do fundo), sem o antialiasing das bordas.
        strength = bg_dist[ink]
        core_ink = rgb[ink][strength >= np.median(strength)]
        c = np.median(core_ink, axis=0)
        masks.ink_color = (int(c[0]), int(c[1]), int(c[2]))
    return masks


def _kmeans(samples: NDArray[np.float64], k: int) -> NDArray[np.float64]:
    if len(samples) <= k:
        return samples.reshape(-1, 3)
    if len(samples) > 20_000:
        step = len(samples) // 20_000 + 1
        samples = samples[::step]
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    cv2.setRNGSeed(1234)
    _c, _labels, centers = cv2.kmeans(
        samples.astype(np.float32), k, None, criteria, 3, cv2.KMEANS_PP_CENTERS
    )
    return np.asarray(centers, dtype=np.float64)


#: F4-05: anel com esta fração na cor do fundo = área praticamente lisa.
NEAR_FLAT_SHARE = 0.95
#: F4-03: pixels de tinta alheia (perto da unidade, fora dela) que geram alerta.
MISSED_TEXT_MIN_PIXELS = 15
#: F4-03: até onde (px) se procura essa tinta em volta do texto (o anel da paleta).
MISSED_TEXT_REACH = 10
#: F4-05: fração mínima de um traço de tinta dentro do texto da unidade.
OWN_STROKE_SHARE = 0.3


#: F4-05: distância RGB máxima ao segmento entre fundo e tinta para ser mistura das duas.
BLEND_TOLERANCE = 18.0


def _between(rgb: Pixels, bg: NDArray[np.float64], ink: NDArray[np.float64]) -> Mask:
    """Pixels cuja cor está perto do segmento entre o fundo e a tinta."""
    d = ink - bg
    length = float(d @ d)
    px = rgb[..., :3].astype(np.float64) - bg
    t = np.clip((px @ d) / length, 0.0, 1.0) if length > 0 else np.zeros(rgb.shape[:2])
    off = px - t[..., None] * d
    return np.asarray(np.sqrt((off**2).sum(axis=-1)) <= BLEND_TOLERANCE)


def own_strokes(ink: Mask, text_area: Mask) -> Mask:
    """Traços de tinta (componentes) com parte relevante dentro do texto da unidade."""
    if not ink.any():
        return ink
    count, raw = cv2.connectedComponents(ink.astype(np.uint8), connectivity=8)
    labels = np.asarray(raw, dtype=np.int64)
    inside = dilate(text_area, 2)
    total = np.bincount(labels.ravel(), minlength=count)
    hits = np.bincount(labels[inside & ink].ravel(), minlength=count)
    keep = hits >= OWN_STROKE_SHARE * np.maximum(total, 1)
    keep[0] = False
    return np.asarray(keep[labels])


#: F4-05: cor do anel abaixo desta fração não é "fundo". Num anel branco, 8 a 45
#: pixels de tinta (descendentes que passam da caixa do OCR, ponta de outra linha)
#: viravam um agrupamento próprio, e a cor das letras passava por cor de fundo:
#: máscara vazia num balão branco sem contorno (avaliação em quadrinhos reais).
RING_MIN_SHARE = 0.02


def _significant(samples: NDArray[np.float64], centers: NDArray[np.float64]) -> NDArray[np.float64]:
    """Só os agrupamentos com pelo menos ``RING_MIN_SHARE`` das amostras (e sempre o maior)."""
    if len(samples) == 0 or len(centers) <= 1:
        return centers
    if len(samples) > 20_000:
        samples = samples[:: len(samples) // 20_000 + 1]
    nearest = np.argmin(np.linalg.norm(samples[:, None, :] - centers[None], axis=2), axis=1)
    shares = np.bincount(nearest, minlength=len(centers)) / len(samples)
    keep = shares >= RING_MIN_SHARE
    keep[int(np.argmax(shares))] = True
    return centers[keep]


def _ink_by_palette(
    rgb: Pixels, text_area: Mask, authorized: Mask, tolerance: float
) -> tuple[Mask, NDArray[np.float64], str]:
    """Cores de tinta = agrupamentos do texto distantes de todos os do anel em volta."""
    ring = dilate(text_area, 10) & ~dilate(text_area, 3)
    ring_samples = rgb[ring].astype(np.float64)
    ring_colors = _significant(ring_samples, _kmeans(ring_samples, 4))
    core = rgb[text_area].astype(np.float64)
    core_colors = _kmeans(core, 3)
    ink_colors = []
    for color in core_colors:
        near_bg = float(np.min(np.linalg.norm(ring_colors - color, axis=1)))
        share = float(np.mean(np.linalg.norm(core - color, axis=1) < tolerance))
        if near_bg > tolerance and share >= 0.03:
            ink_colors.append(color)
    near = authorized | text_area
    bg_dist = np.full(rgb.shape[:2], np.inf)
    for color in ring_colors:
        bg_dist = np.minimum(bg_dist, color_distance_near(rgb, color, near, 4, np.inf))
    if not ink_colors:
        return np.zeros(rgb.shape[:2], dtype=bool), bg_dist, "palette"
    ink = np.zeros(rgb.shape[:2], dtype=bool)
    for color in ink_colors:
        ink_dist = color_distance_near(rgb, color, near, 4, np.inf)
        ink |= (ink_dist < tolerance) & (ink_dist < bg_dist)
    return ink & authorized, bg_dist, "palette"
