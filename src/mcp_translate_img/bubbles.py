"""Contrato de detecção de balões (Fase 3) e associação geométrica.

A implementação convencional fica em ``render.bubbles.FloodBubbleDetector``
(Fase 4, extra ``[render]``); ela é heurística e se declara assim. O
agrupamento de linhas da análise (``layout.GROUPING_METHOD``) continua sendo
proximidade e **não** é detecção de balões.

Este módulo só define o contrato e uma função geométrica de associação entre
regiões de texto e balões, testável sem modelos. Ver ``docs/BUBBLE_DETECTION.md``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from PIL import Image

from mcp_translate_img.models import BoundingBox, TextRegion

BUBBLE_CONTRACT_VERSION = "0.1"


class BubbleShape(StrEnum):
    """Formas consideradas. ``OUTSIDE`` = texto fora de balão (narração solta, SFX, cenário)."""

    ROUND = "round"  # fala comum (oval/elíptico)
    RECTANGULAR = "rectangular"  # caixas de narração
    IRREGULAR = "irregular"
    THOUGHT = "thought"  # nuvem de pensamento
    BURST = "burst"  # grito (contorno serrilhado)
    OUTSIDE = "outside"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True, kw_only=True)
class Bubble:
    """Um balão detectado. ``polygon`` é o contorno interno (área segura para texto)."""

    id: str
    bbox: BoundingBox
    shape: BubbleShape = BubbleShape.UNKNOWN
    polygon: tuple[tuple[int, int], ...] = ()
    confidence: float | None = None
    region_ids: tuple[str, ...] = ()
    #: Fundo uniforme estimado (para a limpeza na Fase 4); ``None`` se desconhecido.
    background: tuple[int, int, int] | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("Bubble exige id")
        if self.polygon and len(self.polygon) < 3:
            raise ValueError("polígono precisa de pelo menos 3 pontos")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confiança fora de [0, 1]")

    def contains_point(self, x: float, y: float) -> bool:
        if self.polygon:
            return _point_in_polygon(x, y, self.polygon)
        b = self.bbox
        return b.x <= x <= b.x + b.width and b.y <= y <= b.y + b.height

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "bbox": self.bbox.to_dict(),
            "shape": self.shape.value,
            "polygon": [list(p) for p in self.polygon],
            "confidence": self.confidence,
            "region_ids": list(self.region_ids),
            "background": list(self.background) if self.background else None,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class BubbleDetection:
    """Resultado de um detector para uma página."""

    bubbles: tuple[Bubble, ...]
    method: str
    #: ``True`` para métodos sem modelo treinado (ex.: contornos); exige revisão.
    heuristic: bool
    unassigned_region_ids: tuple[str, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_version": BUBBLE_CONTRACT_VERSION,
            "method": self.method,
            "heuristic": self.heuristic,
            "bubbles": [b.to_dict() for b in self.bubbles],
            "unassigned_region_ids": list(self.unassigned_region_ids),
            "warnings": list(self.warnings),
        }


@runtime_checkable
class BubbleDetector(Protocol):
    """Recebe a imagem e as regiões do OCR (já em pixels).

    Implementação: ``render.bubbles.FloodBubbleDetector``.
    """

    name: str
    is_remote: bool

    def detect(self, image: Image.Image, regions: Sequence[TextRegion]) -> BubbleDetection: ...

    def describe(self) -> dict[str, Any]: ...


class NoBubbleDetector:
    """Implementação nula: declara explicitamente que não há detecção de balões."""

    name = "none"
    is_remote = False

    def detect(self, image: Image.Image, regions: Sequence[TextRegion]) -> BubbleDetection:
        return BubbleDetection(
            bubbles=(),
            method="none",
            heuristic=True,
            unassigned_region_ids=tuple(r.id for r in regions),
            warnings=("detecção de balões não implementada (Fase 4)",),
        )

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "contract_version": BUBBLE_CONTRACT_VERSION}


def _point_in_polygon(x: float, y: float, polygon: Sequence[tuple[int, int]]) -> bool:
    inside = False
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < cross:
                inside = not inside
    return inside


def assign_regions(
    bubbles: Sequence[Bubble], regions: Sequence[TextRegion]
) -> tuple[dict[str, list[str]], list[str]]:
    """Associa cada região ao menor balão que contém o seu centro.

    Devolve ``({bubble_id: [region_ids]}, [regiões sem balão])``. Geometria pura;
    não decide forma nem tipo do texto.
    """
    assigned: dict[str, list[str]] = {b.id: [] for b in bubbles}
    loose: list[str] = []
    by_area = sorted(bubbles, key=lambda b: b.bbox.width * b.bbox.height)
    for region in regions:
        cx = region.bbox.x + region.bbox.width / 2
        cy = region.bbox.y + region.bbox.height / 2
        owner = next((b for b in by_area if b.contains_point(cx, cy)), None)
        if owner is None:
            loose.append(region.id)
        else:
            assigned[owner.id].append(region.id)
    return assigned, loose
