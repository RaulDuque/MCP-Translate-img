"""Validação geométrica antes de qualquer modificação da imagem (Ordem 004, §7).

``render_ready`` (Fase 3) não basta: aqui cada unidade é conferida de novo
contra a imagem real e contra as demais unidades. Nada é corrigido em
silêncio; cada problema vira um ``GeometryIssue`` e a unidade afetada fica
**bloqueada** (não modifica a imagem).

Verificações:

* identidade: SHA-256 e dimensões da imagem iguais às da tradução/análise;
* identificadores: unidade e região únicos, página correta, formatos válidos;
* números: inteiros finitos (``NaN``/``inf``/``bool`` recusados);
* retângulos e polígonos dentro da página, polígonos com 3-64 pontos, área
  mínima, sem autointerseção e contidos no retângulo da sua região;
* coerência: retângulo da unidade = união das regiões;
* conflitos: região repetida entre unidades e sobreposição relevante de
  unidades (que levaria texto novo a cobrir texto de outra unidade);
* correspondência com a análise (quando disponível): mesma geometria por região.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

MAX_POLYGON_POINTS = 64
MIN_POLYGON_AREA = 4.0
MAX_UNIT_OVERLAP = 0.35  # fração da menor unidade coberta pela outra
_ID = re.compile(r"^[A-Za-z0-9_.+/-]{1,200}$")

Point = tuple[int, int]
Box = dict[str, int]


@dataclass(frozen=True, slots=True)
class GeometryIssue:
    unit_id: str | None  # None: problema da página inteira
    kind: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"unit_id": self.unit_id, "kind": self.kind, "detail": self.detail}

    def __str__(self) -> str:
        return f"{self.kind}: {self.detail}"


@dataclass(frozen=True, slots=True)
class RegionGeom:
    id: str
    bbox: Box
    polygon: tuple[Point, ...]
    text: str = ""


@dataclass(frozen=True, slots=True)
class UnitGeom:
    """Geometria validada de uma unidade de tradução."""

    id: str
    group_id: str
    bbox: Box
    regions: tuple[RegionGeom, ...]
    reading_order: int
    orientation: str = "horizontal"

    @property
    def region_ids(self) -> tuple[str, ...]:
        return tuple(r.id for r in self.regions)


@dataclass
class GeometryReport:
    units: dict[str, UnitGeom] = field(default_factory=dict)
    issues: list[GeometryIssue] = field(default_factory=list)

    @property
    def page_blocked(self) -> bool:
        return any(i.unit_id is None for i in self.issues)

    def blocked(self, unit_id: str) -> bool:
        return self.page_blocked or any(i.unit_id == unit_id for i in self.issues)

    def issues_for(self, unit_id: str) -> list[GeometryIssue]:
        return [i for i in self.issues if i.unit_id in (unit_id, None)]


# ------------------------------------------------------------------ primitivas


def finite_int(value: Any) -> int | None:
    """Inteiro finito (``bool``, ``NaN``, ``inf`` e frações são recusados)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value)
    return None


def parse_box(raw: Any, width: int, height: int) -> tuple[Box | None, str]:
    if not isinstance(raw, Mapping):
        return None, "retângulo ausente"
    values = {k: finite_int(raw.get(k)) for k in ("x", "y", "width", "height")}
    if any(v is None for v in values.values()):
        return None, f"retângulo com valor não inteiro ou não finito: {dict(raw)}"
    x, y, w, h = (values[k] for k in ("x", "y", "width", "height"))
    assert x is not None and y is not None and w is not None and h is not None
    if w < 1 or h < 1 or x < 0 or y < 0 or x + w > width or y + h > height:
        return None, f"retângulo fora da página ou vazio: {x},{y},{w}x{h} em {width}x{height}"
    return {"x": x, "y": y, "width": w, "height": h}, ""


def polygon_area(points: Sequence[Point]) -> float:
    area = 0.0
    for i, (x1, y1) in enumerate(points):
        x2, y2 = points[(i + 1) % len(points)]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2


def _segments_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    def orient(p: Point, q: Point, r: Point) -> int:
        value = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (value > 0) - (value < 0)

    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0


def self_intersects(points: Sequence[Point]) -> bool:
    n = len(points)
    edges = [(points[i], points[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if abs(i - j) in (1, n - 1):
                continue  # arestas vizinhas compartilham vértice
            if _segments_cross(*edges[i], *edges[j]):
                return True
    return False


def parse_polygon(
    raw: Any, width: int, height: int, box: Box | None
) -> tuple[tuple[Point, ...] | None, str]:
    """Polígono validado; ``()`` quando ausente (usa-se o retângulo)."""
    if raw in (None, []):
        return (), ""
    if not isinstance(raw, list) or not 3 <= len(raw) <= MAX_POLYGON_POINTS:
        return None, f"polígono com {len(raw) if isinstance(raw, list) else '?'} pontos"
    points: list[Point] = []
    for point in raw:
        if not isinstance(point, list | tuple) or len(point) != 2:
            return None, "ponto de polígono inválido"
        x, y = finite_int(point[0]), finite_int(point[1])
        if x is None or y is None:
            return None, f"ponto não inteiro ou não finito: {point}"
        if not (0 <= x <= width and 0 <= y <= height):
            return None, f"ponto fora da página: {x},{y}"
        points.append((x, y))
    if polygon_area(points) < MIN_POLYGON_AREA:
        return None, "polígono degenerado (área quase nula)"
    if self_intersects(points):
        return None, "polígono com autointerseção"
    if box is not None:
        bx2, by2 = box["x"] + box["width"], box["y"] + box["height"]
        slack = 2
        if any(
            x < box["x"] - slack or y < box["y"] - slack or x > bx2 + slack or y > by2 + slack
            for x, y in points
        ):
            return None, "polígono sai do retângulo da sua região"
    return tuple(points), ""


def union_box(boxes: Sequence[Box]) -> Box:
    x1 = min(b["x"] for b in boxes)
    y1 = min(b["y"] for b in boxes)
    x2 = max(b["x"] + b["width"] for b in boxes)
    y2 = max(b["y"] + b["height"] for b in boxes)
    return {"x": x1, "y": y1, "width": x2 - x1, "height": y2 - y1}


def box_intersection(a: Box, b: Box) -> int:
    w = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"])
    return max(w, 0) * max(h, 0)


def geometry_fingerprint(unit: Mapping[str, Any], *, text: str | None = None) -> str:
    """Impressão digital com regiões, retângulos, **polígonos** e texto (16 hex)."""
    regions = unit.get("regions") or []
    payload = [
        [
            str(r.get("id")),
            dict(sorted((r.get("bbox") or {}).items())),
            [list(p) for p in r.get("polygon") or []],
        ]
        for r in regions
        if isinstance(r, Mapping)
    ]
    body = [payload, (text if text is not None else str(unit.get("source_text") or "")).strip()]
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


# ------------------------------------------------------------------ validação


def validate_units(
    units: Sequence[Mapping[str, Any]],
    *,
    page_id: str | None,
    width: int,
    height: int,
    analysis_regions: Mapping[str, Mapping[str, Any]] | None = None,
) -> GeometryReport:
    """Valida as unidades de uma página de ``translation.json``.

    ``analysis_regions``: regiões da ``analysis.json`` por id; quando dado, a
    geometria de cada região da unidade precisa ser idêntica à da análise.
    """
    report = GeometryReport()
    if width < 1 or height < 1:
        report.issues.append(GeometryIssue(None, "page", f"dimensões inválidas {width}x{height}"))
        return report
    seen_units: set[str] = set()
    region_owner: dict[str, str] = {}
    for index, raw in enumerate(units):
        uid = raw.get("id") if isinstance(raw, Mapping) else None
        if not isinstance(uid, str) or not _ID.match(uid):
            report.issues.append(
                GeometryIssue(None, "identifier", f"unidade {index} sem id válido")
            )
            continue
        if uid in seen_units:
            report.issues.append(GeometryIssue(uid, "duplicate_unit", "id de unidade repetido"))
            continue
        seen_units.add(uid)
        if page_id is not None and raw.get("page_id") != page_id:
            report.issues.append(GeometryIssue(uid, "identifier", "unidade de outra página"))
            continue
        unit = _validate_unit(uid, raw, width, height, analysis_regions, report)
        if unit is None:
            continue
        for rid in unit.region_ids:
            if rid in region_owner:
                for owner in (uid, region_owner[rid]):
                    report.issues.append(
                        GeometryIssue(owner, "duplicate_region", f"região {rid} em duas unidades")
                    )
            region_owner[rid] = uid
        report.units[uid] = unit
    _check_overlaps(report)
    return report


def _validate_unit(
    uid: str,
    raw: Mapping[str, Any],
    width: int,
    height: int,
    analysis_regions: Mapping[str, Mapping[str, Any]] | None,
    report: GeometryReport,
) -> UnitGeom | None:
    def fail(kind: str, detail: str) -> None:
        report.issues.append(GeometryIssue(uid, kind, detail))

    if raw.get("geometry_valid") is False:
        fail("geometry", "a tradução marcou a geometria como inválida")
        return None
    box, why = parse_box(raw.get("bbox"), width, height)
    if box is None:
        fail("bbox", why)
        return None
    raw_regions = raw.get("regions")
    region_ids = raw.get("region_ids")
    if not isinstance(raw_regions, list) or not raw_regions:
        fail("regions", "unidade sem geometria das regiões (tradução anterior à Fase 4?)")
        return None
    regions: list[RegionGeom] = []
    for r in raw_regions:
        rid = r.get("id") if isinstance(r, Mapping) else None
        if not isinstance(rid, str) or not re.match(r"^[A-Za-z0-9_.-]{1,64}$", rid):
            fail("identifier", "região sem id válido")
            return None
        rbox, why = parse_box(r.get("bbox"), width, height)
        if rbox is None:
            fail("bbox", f"região {rid}: {why}")
            return None
        poly, why = parse_polygon(r.get("polygon"), width, height, rbox)
        if poly is None:
            fail("polygon", f"região {rid}: {why}")
            return None
        if analysis_regions is not None:
            original = analysis_regions.get(rid)
            if original is None and _manual_region(rid, rbox, poly, raw.get("group_id")):
                regions.append(RegionGeom(rid, rbox, poly, str(r.get("text") or "")))
                continue
            if original is None:
                fail("analysis_mismatch", f"região {rid} não existe na análise")
                return None
            if dict(original.get("bbox") or {}) != rbox or [
                list(p) for p in original.get("polygon") or []
            ] != [list(p) for p in poly]:
                fail("analysis_mismatch", f"região {rid}: geometria diverge da análise")
                return None
        regions.append(RegionGeom(rid, rbox, poly, str(r.get("text") or "")))
    ids = [r.id for r in regions]
    if len(set(ids)) != len(ids):
        fail("duplicate_region", "região repetida na unidade")
        return None
    if not isinstance(region_ids, list) or list(region_ids) != ids:
        fail("regions", "region_ids não corresponde às regiões")
        return None
    if union_box([r.bbox for r in regions]) != box:
        fail("bbox", "retângulo da unidade difere da união das regiões")
        return None
    order = finite_int(raw.get("reading_order"))
    orientation = raw.get("orientation", "horizontal")
    if order is None or order < 0 or orientation not in ("horizontal", "vertical"):
        fail("metadata", "ordem de leitura ou orientação inválidas")
        return None
    return UnitGeom(uid, str(raw.get("group_id") or uid), box, tuple(regions), order, orientation)


def _manual_region(rid: str, box: Mapping[str, int], poly: Any, group: Any) -> bool:
    """Região de um balão criado à mão (``review.json`` → ``add``): retângulo exato.

    Não vem do OCR, então não está na análise. Só vale para o espaço de nomes
    ``m<n>.r1`` (a análise usa ``r<n>``) e para o polígono igual ao retângulo.
    """
    if not isinstance(group, str) or not re.fullmatch(r"m\d{1,4}", group):
        return False
    if rid != f"{group}.r1":
        return False
    x, y, w, h = box["x"], box["y"], box["width"], box["height"]
    rect = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    return [list(p) for p in poly] == rect


def _check_overlaps(report: GeometryReport) -> None:
    units = list(report.units.values())
    for i, a in enumerate(units):
        for b in units[i + 1 :]:
            inter = box_intersection(a.bbox, b.bbox)
            if not inter:
                continue
            smaller = min(a.bbox["width"] * a.bbox["height"], b.bbox["width"] * b.bbox["height"])
            if inter / smaller > MAX_UNIT_OVERLAP:
                detail = f"unidades {a.id} e {b.id} se sobrepõem ({inter / smaller:.0%})"
                report.issues.append(GeometryIssue(a.id, "overlap", detail))
                report.issues.append(GeometryIssue(b.id, "overlap", detail))
