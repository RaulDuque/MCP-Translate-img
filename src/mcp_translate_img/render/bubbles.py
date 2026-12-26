"""Detecção convencional de balões a partir das unidades de texto (Ordem 004, §6).

Método ``flood_v1`` (OpenCV/NumPy, sem modelo treinado):

1. estima a cor de fundo ao redor do texto da unidade (anel fora do texto);
2. marca os pixels "parecidos com o fundo" numa janela em volta do texto e
   inclui a área do próprio texto (para as letras não partirem o balão);
3. o componente conexo que contém o texto é o candidato a balão;
4. se o componente vaza (toca a borda da página, ocupa área excessiva ou é
   grande demais em relação ao texto), **não** há balão confiável: o texto é
   tratado como "fora de balão" (sobre a arte) e sinalizado;
5. os buracos do componente são preenchidos e o contorno externo vira o
   polígono; a área interna utilizável é o interior erodido por uma margem.

A forma é estimada por medidas simples (preenchimento da elipse ajustada,
retangularidade e solidez). É uma heurística: confiança baixa ou forma
ambígua geram alerta e exigem revisão. Balões conectados que compartilham o
mesmo componente viram **um** balão com várias unidades. Nenhuma caixa OCR é
tratada como contorno de balão.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from mcp_translate_img.bubbles import BubbleShape
from mcp_translate_img.render.geometry import Box, UnitGeom
from mcp_translate_img.render.raster import (
    Mask,
    Pixels,
    color_distance,
    dilate,
    erode,
    mask_bbox,
    mask_digest,
    unit_text_area,
)

METHOD = "flood_v1"
BUBBLE_SCHEMA_VERSION = "0.2"
BG_TOLERANCE = 38.0  # distância RGB máxima para "parecido com o fundo"
MAX_BUBBLE_PAGE_FRACTION = 0.5  # painéis recortados podem ter balões grandes
MAX_BUBBLE_TEXT_RATIO = 60.0  # área do balão / área do texto
MIN_RING_STD_FOR_ART = 28.0  # desvio do anel acima disso = fundo texturizado
FLAT_SHARE = 0.85  # fração mínima do anel com a cor do fundo para tratar o balão como liso


@dataclass
class BubbleResult:
    """Balão detectado (ou ausência de balão) para uma ou mais unidades."""

    id: str
    unit_ids: list[str]
    region_ids: list[str]
    shape: BubbleShape
    kind: str  # bubble | no_bubble
    interior: Mask  # pixels do balão (sem o contorno); para no_bubble: área do texto
    usable: Mask  # área interna onde o novo texto pode ser composto
    background: tuple[int, ...] | None
    background_std: float
    colored: bool
    confidence: float
    method: str = METHOD
    alerts: list[str] = field(default_factory=list)
    polygon: list[tuple[int, int]] = field(default_factory=list)
    #: Fração do anel em volta do texto com a cor de fundo (≈1 = fundo liso).
    background_share: float = 0.0

    @property
    def flat(self) -> bool:
        return self.kind == "bubble" and self.background_share >= FLAT_SHARE

    @property
    def bbox(self) -> Box | None:
        return mask_bbox(self.interior)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "shape": self.shape.value,
            "unit_ids": self.unit_ids,
            "region_ids": self.region_ids,
            "bbox": self.bbox,
            "polygon": [list(p) for p in self.polygon],
            "usable_bbox": mask_bbox(self.usable),
            "interior_pixels": int(self.interior.sum()),
            "usable_pixels": int(self.usable.sum()),
            "interior_sha256": mask_digest(self.interior),
            "background": list(self.background) if self.background else None,
            "background_std": round(self.background_std, 2),
            "background_share": round(self.background_share, 3),
            "colored": self.colored,
            "confidence": round(self.confidence, 3),
            "method": self.method,
            "alerts": self.alerts,
        }


def bubble_id(region_ids: Sequence[str]) -> str:
    """Identificador estável: depende só das regiões OCR associadas."""
    joined = ",".join(sorted(region_ids))
    return "b" + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:10]


def ring_stats(
    rgb: Pixels, text_area: Mask, inner: int = 3, outer: int = 9
) -> tuple[np.ndarray, float, Mask]:
    """Cor mediana e desvio do anel em volta do texto (fora do texto)."""
    ring = dilate(text_area, outer) & ~dilate(text_area, inner)
    if not ring.any():
        ring = dilate(text_area, outer)
    samples = rgb[ring].astype(np.float64)
    median = np.median(samples, axis=0)
    std = float(np.sqrt(((samples - median) ** 2).sum(axis=1)).mean()) if len(samples) else 0.0
    return median, std, ring


def _window(box: Box, width: int, height: int, scale: float) -> tuple[int, int, int, int]:
    # Janela proporcional ao maior lado do texto: uma linha curta num balão alto
    # precisa de folga vertical maior que a sua própria altura.
    side = max(box["width"], box["height"])
    pad_x = int(side * scale / 2) + 40
    pad_y = int(side * scale / 2) + 40
    x1, y1 = max(box["x"] - pad_x, 0), max(box["y"] - pad_y, 0)
    x2 = min(box["x"] + box["width"] + pad_x, width)
    y2 = min(box["y"] + box["height"] + pad_y, height)
    return x1, y1, x2, y2


def _component(similar: Mask, seed: Mask) -> Mask | None:
    count, labels = cv2.connectedComponents(similar.astype(np.uint8), connectivity=4)
    if count <= 1:
        return None
    hits = np.bincount(labels[seed & similar].astype(np.int64), minlength=count)
    hits[0] = 0
    if int(np.max(hits)) == 0:
        return None
    return np.asarray(labels == int(np.argmax(hits)))


def _fill_holes(mask: Mask) -> tuple[Mask, list[tuple[int, int]]]:
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return mask, []
    biggest = max(contours, key=cv2.contourArea)
    filled = np.zeros(mask.shape, dtype=np.uint8)
    cv2.drawContours(filled, [biggest], -1, 1, thickness=cv2.FILLED)
    epsilon = max(1.0, 0.004 * cv2.arcLength(biggest, True))
    approx = cv2.approxPolyDP(biggest, epsilon, True).reshape(-1, 2)
    polygon = [(int(x), int(y)) for x, y in approx[:64]]
    return filled.astype(bool), polygon


def classify_shape(interior: Mask) -> tuple[BubbleShape, float]:
    """Forma estimada e confiança da estimativa."""
    contours, _ = cv2.findContours(
        interior.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE
    )
    if not contours:
        return BubbleShape.UNKNOWN, 0.0
    contour = max(contours, key=cv2.contourArea)
    area = float(cv2.contourArea(contour))
    if area < 50 or len(contour) < 5:
        return BubbleShape.UNKNOWN, 0.0
    hull_area = float(cv2.contourArea(cv2.convexHull(contour)))
    solidity = area / hull_area if hull_area else 0.0
    (_, _), (rw, rh), _ = cv2.minAreaRect(contour)
    rectangularity = area / (rw * rh) if rw * rh else 0.0
    (_, _), (ew, eh), _ = cv2.fitEllipse(contour)
    ellipse_area = math.pi * ew * eh / 4
    ellipse_fit = min(area, ellipse_area) / max(area, ellipse_area) if ellipse_area else 0.0
    if rectangularity > 0.93:
        return BubbleShape.RECTANGULAR, min(1.0, rectangularity)
    if ellipse_fit > 0.93 and solidity > 0.95:
        return BubbleShape.ROUND, ellipse_fit
    if solidity < 0.80:
        # Pontas agudas (grito) ou recortes (pensamento): só a forma não decide.
        return BubbleShape.BURST, 0.5
    return BubbleShape.IRREGULAR, 0.55


def detect_bubbles(
    rgb: Pixels,
    units: Sequence[UnitGeom],
    *,
    tolerance: float = BG_TOLERANCE,
    margin_ratio: float = 0.08,
) -> list[BubbleResult]:
    """Detecta um balão (ou a ausência dele) para cada unidade."""
    height, width = rgb.shape[:2]
    results: dict[str, BubbleResult] = {}
    order: list[str] = []
    for unit in units:
        text_area = unit_text_area(unit, height, width)
        bg, std, ring = ring_stats(rgb, text_area)
        share = float(np.mean(color_distance(rgb[ring][None], bg)[0] <= tolerance / 2))
        found = _flood(rgb, unit, text_area, bg, tolerance)
        if found is None:
            result = _no_bubble(unit, text_area, bg, std)
            if share >= FLAT_ROOM_SHARE:
                room = flat_room(rgb, unit, text_area, result.usable, bg, tolerance)
                if room is not None:
                    result.usable = room
                    result.alerts.append("flat_room")
        else:
            interior, polygon, page_edge = found
            # Fundo medido DENTRO do balão: texto encostado no contorno punha a linha
            # preta no anel e um balão branco liso parecia texturizado (004-B §17).
            inside = ring & erode(interior, 2)
            if int(inside.sum()) >= max(30, int(0.3 * ring.sum())):
                samples = rgb[inside].astype(np.float64)
                bg = np.median(samples, axis=0)
                std = float(np.sqrt(((samples - bg) ** 2).sum(axis=1)).mean())
                share = float(np.mean(np.sqrt(((samples - bg) ** 2).sum(axis=1)) <= tolerance / 2))
            result = _bubble(unit, text_area, interior, polygon, bg, std, margin_ratio)
            if page_edge:
                # Balão cortado pela borda da página: comum, mas também é como um vão
                # da arte (entre hachuras) se parece. Só aceita com evidência limpa.
                if {"busy_ring", "ambiguous_shape"} & set(result.alerts):
                    result = _no_bubble(unit, text_area, bg, std)
                else:
                    result.alerts.append("touches_page_edge")
                    result.confidence = max(0.05, result.confidence - 0.15)
        result.background_share = share
        key = result.id if result.kind == "no_bubble" else mask_digest(result.interior)
        if key in results:
            merged = results[key]
            merged.unit_ids.append(unit.id)
            merged.region_ids.extend(unit.region_ids)
            if "connected_units" not in merged.alerts:
                merged.alerts.append("connected_units")
            continue
        results[key] = result
        order.append(key)
    out = [results[k] for k in order]
    for item in out:
        item.id = bubble_id(item.region_ids)
    return out


def _flood(
    rgb: Pixels, unit: UnitGeom, text_area: Mask, bg: np.ndarray, tolerance: float
) -> tuple[Mask, list[tuple[int, int]], bool] | None:
    height, width = rgb.shape[:2]
    text_px = int(text_area.sum())
    for scale in (1.5, 4.0, 12.0):
        x1, y1, x2, y2 = _window(unit.bbox, width, height, scale)
        crop = rgb[y1:y2, x1:x2]
        area = text_area[y1:y2, x1:x2]
        similar = (color_distance(crop, bg) <= tolerance) | dilate(area, 2)
        comp = _component(similar, dilate(area, 4))
        if comp is None:
            return None
        # Encostar na borda da JANELA (que não é borda da página) = janela pequena.
        inner_edge = (
            (comp[0, :].any() and y1 > 0)
            or (comp[-1, :].any() and y2 < height)
            or (comp[:, 0].any() and x1 > 0)
            or (comp[:, -1].any() and x2 < width)
        )
        if inner_edge:
            continue
        sides = sum(bool(edge.any()) for edge in (comp[0, :], comp[-1, :], comp[:, 0], comp[:, -1]))
        if sides >= 3:
            return None  # vazou para a margem/fundo da página: não é um balão fechado
        page_edge = sides > 0  # balão cortado por uma borda ou num canto
        interior_crop, polygon = _fill_holes(comp)
        size = int(interior_crop.sum())
        if size > MAX_BUBBLE_PAGE_FRACTION * width * height or size > MAX_BUBBLE_TEXT_RATIO * max(
            text_px, 1
        ):
            return None
        interior = np.zeros((height, width), dtype=bool)
        interior[y1:y2, x1:x2] = interior_crop
        if not (text_area & ~interior).sum() <= 0.02 * text_px:
            return None  # o texto sai do balão: não é um balão confiável
        return interior, [(x + x1, y + y1) for x, y in polygon], page_edge
    return None


def _bubble(
    unit: UnitGeom,
    text_area: Mask,
    interior: Mask,
    polygon: list[tuple[int, int]],
    bg: np.ndarray,
    std: float,
    margin_ratio: float,
) -> BubbleResult:
    box = mask_bbox(interior)
    assert box is not None
    margin = max(2, int(min(box["width"], box["height"]) * margin_ratio))
    usable = erode(interior, margin)
    if usable.sum() < text_area.sum():
        usable = erode(interior, 2)
    shape, shape_conf = classify_shape(interior)
    alerts: list[str] = []
    colored = bool(np.ptp(bg) > 25 or bg.mean() < 200)
    if colored:
        alerts.append("colored_background")
    if std > MIN_RING_STD_FOR_ART / 2:
        alerts.append("busy_ring")
    if shape in (BubbleShape.BURST, BubbleShape.IRREGULAR, BubbleShape.UNKNOWN):
        alerts.append("ambiguous_shape")
    confidence = 0.5 + 0.4 * shape_conf - (0.1 if colored else 0.0) - min(std / 200, 0.2)
    return BubbleResult(
        id="",
        unit_ids=[unit.id],
        region_ids=list(unit.region_ids),
        shape=shape,
        kind="bubble",
        interior=interior,
        usable=usable,
        background=tuple(round(v) for v in bg),
        background_std=std,
        colored=colored,
        confidence=max(0.05, min(confidence, 0.95)),
        alerts=alerts,
        polygon=polygon,
    )


#: F4-06: anel com esta fração na cor do fundo libera área lisa em volta do texto.
FLAT_ROOM_SHARE = 0.95
#: F4-06: crescimento máximo da área, em alturas de linha, em cada direção.
FLAT_ROOM_LINES = 1.2


def flat_room(
    rgb: Pixels, unit: UnitGeom, text_area: Mask, usable: Mask, bg: np.ndarray, tolerance: float
) -> Mask | None:
    """Área de composição de texto fora de balão sobre fundo liso (F4-06).

    Sem contorno de balão, a área era só o texto original com folga, e a tradução,
    mais longa, não cabia. A área cresce só sobre pixels **da cor do fundo** ligados
    ao texto, até ``FLAT_ROOM_LINES`` linhas em cada direção, com margem. Arte e
    outro texto (que não são da cor do fundo) nunca entram; um texto não lido
    vira buraco na área, e a composição passa ao redor dele.
    """
    height, width = rgb.shape[:2]
    heights = sorted(r.bbox["height"] for r in unit.regions)
    line = heights[len(heights) // 2]
    reach = max(4, int(line * FLAT_ROOM_LINES))
    x1, y1 = max(unit.bbox["x"] - reach, 0), max(unit.bbox["y"] - reach, 0)
    x2 = min(unit.bbox["x"] + unit.bbox["width"] + reach, width)
    y2 = min(unit.bbox["y"] + unit.bbox["height"] + reach, height)
    own = dilate(text_area[y1:y2, x1:x2], 2)
    similar = (color_distance(rgb[y1:y2, x1:x2], bg) <= tolerance / 2) | own
    comp = _component(similar, own)
    if comp is None:
        return None
    margin = max(2, line // 3)
    room = erode(comp, margin) | usable[y1:y2, x1:x2]
    room &= dilate(text_area[y1:y2, x1:x2], reach)
    out = usable.copy()
    out[y1:y2, x1:x2] |= room
    return out if int(out.sum()) > int(usable.sum()) else None


def _no_bubble(unit: UnitGeom, text_area: Mask, bg: np.ndarray, std: float) -> BubbleResult:
    heights = sorted(r.bbox["height"] for r in unit.regions)
    area = dilate(text_area, max(3, int(heights[len(heights) // 2] * 0.35)))
    return BubbleResult(
        id=bubble_id(unit.region_ids),
        unit_ids=[unit.id],
        region_ids=list(unit.region_ids),
        shape=BubbleShape.OUTSIDE,
        kind="no_bubble",
        interior=area,
        usable=area,
        background=tuple(round(v) for v in bg),
        background_std=std,
        colored=bool(np.ptp(bg) > 25),
        confidence=0.3,
        alerts=["no_bubble_found", *(["textured_background"] if std > 12 else [])],
    )


class FloodBubbleDetector:
    """Detector convencional (``flood_v1``) no contrato ``BubbleDetector`` da Fase 3.

    Cada região do OCR semeia uma busca; regiões que caem no mesmo interior viram
    um único balão. Regiões sem balão fechado ficam em ``unassigned_region_ids``.
    É heurístico (sem modelo treinado): ``heuristic=True``, exige revisão.
    """

    name = METHOD
    is_remote = False

    def detect(self, image: Any, regions: Sequence[Any]) -> Any:
        from PIL import Image

        from mcp_translate_img.bubbles import Bubble, BubbleDetection
        from mcp_translate_img.models import BoundingBox
        from mcp_translate_img.render.geometry import RegionGeom

        if not isinstance(image, Image.Image):
            raise TypeError("detect espera uma PIL.Image")
        rgb = np.asarray(image.convert("RGB"))
        units = []
        for index, region in enumerate(regions):
            b = region.bbox
            box = {"x": int(b.x), "y": int(b.y), "width": int(b.width), "height": int(b.height)}
            polygon = tuple((round(x), round(y)) for x, y in region.polygon)
            geom = RegionGeom(region.id, box, polygon, getattr(region, "text", ""))
            units.append(UnitGeom(region.id, region.id, box, (geom,), index))
        found = detect_bubbles(rgb, units)
        bubbles = []
        loose: list[str] = []
        warnings: list[str] = []
        for result in found:
            if result.kind != "bubble":
                loose.extend(result.region_ids)
                continue
            bbox = mask_bbox(result.interior) or {"x": 0, "y": 0, "width": 1, "height": 1}
            bg = tuple(int(v) for v in result.background[:3]) if result.background else None
            bubbles.append(Bubble(
                id=result.id,
                bbox=BoundingBox(bbox["x"], bbox["y"], bbox["width"], bbox["height"]),
                shape=result.shape,
                polygon=tuple(result.polygon) if len(result.polygon) >= 3 else (),
                confidence=round(float(result.confidence), 3),
                region_ids=tuple(result.region_ids),
                background=bg,  # type: ignore[arg-type]
            ))  # fmt: skip
            warnings.extend(f"{result.id}: {a}" for a in result.alerts)
        return BubbleDetection(
            bubbles=tuple(bubbles),
            method=METHOD,
            heuristic=True,
            unassigned_region_ids=tuple(loose),
            warnings=tuple(warnings),
        )

    def describe(self) -> dict[str, Any]:
        from mcp_translate_img.bubbles import BUBBLE_CONTRACT_VERSION

        return {
            "name": self.name,
            "contract_version": BUBBLE_CONTRACT_VERSION,
            "schema_version": BUBBLE_SCHEMA_VERSION,
            "heuristic": True,
        }
