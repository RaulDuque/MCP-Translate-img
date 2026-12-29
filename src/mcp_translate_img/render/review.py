"""Revisão visual persistente (Ordem 004, §15): ``visual-review.json``.

Cada correção fica vinculada à **identidade** da página (SHA-256 da imagem)
e da unidade (impressão digital com regiões, retângulos, polígonos e texto
traduzido usado). Se a imagem, a geometria ou a tradução mudarem, a correção
**não** é apagada nem aplicada: fica registrada como incompatível (``stale``)
e a unidade vai para revisão.

Formato (versão 1)::

    {"schema": "mcp-translate-img/visual-review", "schema_version": "1.0",
     "pages": {"<page_id>": {"image_sha256": "...", "units": {"<unit_id>": {
        "basis": "<16 hex>", "version": 3, "updated_at": "...",
        "mark": "approved|pending|preserve_original|do_not_translate|locked",
        "font": "comic-neue-bold", "font_size": 22, "color": "#000000",
        "stroke": "none|auto|always", "rotation": -5.0, "offset": [0, 4],
        "lines": "texto com\\nquebras", "letter_spacing": 0.5, "line_spacing": 1.1,
        "outline": 3, "shadow": {"dx": 2, "dy": 2, "color": "#000000"},
        "curve": 0.2, "perspective": -0.1,
        "clean_method": "auto|uniform|gradient|telea|ns|ai|preserve",
        "removal_add": [[[x,y],...]], "removal_subtract": [[[x,y],...]],
        "area": [[x,y],...], "bubble": [[x,y],...],
        "history": [{"version": 2, "at": "...", "changes": {...}}]}}}}}

``locked`` impede que execuções automáticas mudem a unidade: o último
resultado aprovado é mantido (ou o original, se não houver).
"""

from __future__ import annotations

import datetime as _dt
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.render.constants import CLEAN_METHODS, MARKS
from mcp_translate_img.render.geometry import Point, finite_int, geometry_fingerprint
from mcp_translate_img.render.profile import parse_color
from mcp_translate_img.safe_output import path_kind

VISUAL_REVIEW_FILE = "visual-review.json"
VISUAL_REVIEW_SCHEMA = "mcp-translate-img/visual-review"
VISUAL_REVIEW_VERSION = "1.0"
MAX_REVIEW_BYTES = 32 * 1024 * 1024
_EDITABLE = (
    "mark", "font", "font_size", "color", "stroke", "rotation", "offset", "lines",
    "letter_spacing", "line_spacing", "clean_method", "removal_add", "removal_subtract",
    "area", "bubble", "outline", "shadow", "curve", "perspective", "force", "cover",
)  # fmt: skip
#: Campos de aparência que o editor pode ler e gravar (público para a janela).
EDITABLE_FIELDS: tuple[str, ...] = tuple(_EDITABLE)


COVER_MODES = ("color", "blur", "none")


class VisualReviewError(InputValidationError):
    """visual-review.json inválido."""


@dataclass
class UnitVisualOverride:
    unit_id: str
    basis: str
    version: int = 1
    mark: str | None = None
    font: str | None = None
    font_size: int | None = None
    color: str | None = None
    stroke: str | None = None
    rotation: float = 0.0
    offset: tuple[int, int] = (0, 0)
    lines: str | None = None
    letter_spacing: float | None = None
    line_spacing: float | None = None
    clean_method: str | None = None
    removal_add: list[list[Point]] = field(default_factory=list)
    removal_subtract: list[list[Point]] = field(default_factory=list)
    area: list[Point] | None = None
    bubble: list[Point] | None = None
    #: 004-D §25: tipografia de efeitos (contorno, sombra, curvatura, perspectiva).
    outline: int = 0
    shadow: tuple[int, int, str] | None = None
    curve: float = 0.0
    perspective: float = 0.0
    #: F6 (decisão do proprietário): "Forçar tradução". Quando a limpeza segura não
    #: é possível, a área do texto é coberta com a cor do fundo e a tradução entra.
    #: Só por ordem da pessoa, balão a balão; pixels fora da área continuam intactos.
    force: bool = False
    #: Como cobrir o texto original ao forçar: ``color`` (cor do fundo ao redor),
    #: ``blur`` (desfoca a área) ou ``none`` (sem fundo: a tradução vai por cima, com
    #: contorno). Escolhido pela pessoa, vale mesmo quando haveria limpeza segura.
    cover: str | None = None
    #: Impressão digital só da geometria (sem o texto). Permite saber que só o texto
    #: mudou: aí os ajustes de posição e aparência continuam valendo.
    geometry: str | None = None

    def only_approval(self) -> bool:
        """Só a marca de aprovação visual (ou nada), sem nenhum ajuste de aparência."""
        defaults = UnitVisualOverride(self.unit_id, self.basis, self.version)
        return self.mark in (None, "approved") and all(
            getattr(self, f.name) == getattr(defaults, f.name)
            for f in fields(self)
            if f.name not in ("unit_id", "basis", "version", "mark", "force", "cover", "geometry")
        )

    def effects(self) -> Any:
        from mcp_translate_img.render.typeset import TextEffects

        color = parse_color(self.shadow[2]) if self.shadow else None
        return TextEffects(
            outline=self.outline,
            shadow=(self.shadow[0], self.shadow[1]) if self.shadow else None,
            shadow_color=color or (0, 0, 0), curve=self.curve, perspective=self.perspective,
        )  # fmt: skip


def unit_basis(unit: Mapping[str, Any], text: str) -> str:
    """Identidade da unidade para a revisão visual: geometria (com polígonos) + texto."""
    return geometry_fingerprint(unit, text=text)


def geometry_basis(unit: Mapping[str, Any]) -> str:
    """Identidade só da geometria da unidade (regiões e polígonos), sem o texto."""
    return geometry_fingerprint(unit, text="")


def text_only_changed(ov: UnitVisualOverride, unit: Mapping[str, Any]) -> bool:
    """A correção visual ficou velha só porque o texto mudou (o balão é o mesmo)?

    Correções gravadas antes do campo ``geometry``: vale se a ``basis`` antiga bate
    com a geometria atual e algum texto que a unidade já teve (máquina ou origem).
    """
    if ov.geometry is not None:
        return ov.geometry == geometry_basis(unit)
    candidates = {unit.get(k) for k in ("styled_translation", "raw_translation", "source_text")}
    return any(isinstance(c, str) and unit_basis(unit, c) == ov.basis for c in candidates)


def _polygon(value: Any, where: str) -> list[Point]:
    if not isinstance(value, list) or not 3 <= len(value) <= 256:
        raise VisualReviewError(f"{where}: polígono deve ter 3-256 pontos")
    points: list[Point] = []
    for p in value:
        if not isinstance(p, list) or len(p) != 2:
            raise VisualReviewError(f"{where}: ponto inválido")
        x, y = finite_int(p[0]), finite_int(p[1])
        if x is None or y is None or not (0 <= x <= 1_000_000 and 0 <= y <= 1_000_000):
            raise VisualReviewError(f"{where}: coordenada inválida {p}")
        points.append((x, y))
    return points


def parse_override(uid: str, raw: Mapping[str, Any], where: str) -> UnitVisualOverride:
    basis = raw.get("basis")
    if not isinstance(basis, str) or len(basis) != 16:
        raise VisualReviewError(f"{where}: 'basis' ausente ou inválida")
    version = finite_int(raw.get("version", 1))
    ov = UnitVisualOverride(uid, basis, version if version and version > 0 else 1)
    geometry = raw.get("geometry")
    if isinstance(geometry, str) and len(geometry) == 16:
        ov.geometry = geometry
    for key, value in raw.items():
        if key in ("basis", "geometry", "version", "updated_at", "history", "note"):
            continue
        if value is None:
            continue
        if key not in _EDITABLE:
            raise VisualReviewError(f"{where}: campo desconhecido {key!r}")
        _apply_field(ov, key, value, where)
    return ov


def _number(value: Any, lo: float, hi: float, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise VisualReviewError(f"{where}: número inválido")
    if not lo <= float(value) <= hi:
        raise VisualReviewError(f"{where}: valor fora de [{lo}, {hi}]")
    return float(value)


def _apply_field(ov: UnitVisualOverride, key: str, value: Any, where: str) -> None:
    here = f"{where}.{key}"
    if key == "mark":
        if value not in MARKS:
            raise VisualReviewError(f"{here}: marca desconhecida {value!r}")
        ov.mark = value
    elif key == "font":
        if not isinstance(value, str) or not value or len(value) > 300:
            raise VisualReviewError(f"{here}: fonte inválida")
        ov.font = value
    elif key == "font_size":
        ov.font_size = int(_number(value, 4, 400, here))
    elif key == "color":
        if not isinstance(value, str) or parse_color(value) is None:
            raise VisualReviewError(f"{here}: cor deve ser #rrggbb")
        ov.color = value
    elif key == "stroke":
        if value not in ("auto", "none", "always"):
            raise VisualReviewError(f"{here}: use auto, none ou always")
        ov.stroke = value
    elif key == "rotation":
        ov.rotation = _number(value, -90, 90, here)
    elif key == "offset":
        if not isinstance(value, list) or len(value) != 2:
            raise VisualReviewError(f"{here}: [dx, dy] esperado")
        ov.offset = (int(_number(value[0], -5000, 5000, here)),
                     int(_number(value[1], -5000, 5000, here)))  # fmt: skip
    elif key == "lines":
        if not isinstance(value, str) or not value.strip() or len(value) > 4000:
            raise VisualReviewError(f"{here}: texto inválido")
        ov.lines = value
    elif key in ("letter_spacing", "line_spacing"):
        setattr(ov, key, _number(value, -10 if key == "letter_spacing" else 0.5, 10, here))
    elif key == "cover":
        if value not in COVER_MODES:
            raise VisualReviewError(f"{here}: 'cover' deve ser um de {COVER_MODES}")
        ov.cover = value
    elif key == "force":
        if not isinstance(value, bool):
            raise VisualReviewError(f"{here}: 'force' deve ser true/false")
        ov.force = value
    elif key == "clean_method":
        if value not in CLEAN_METHODS:
            raise VisualReviewError(f"{here}: método desconhecido {value!r}")
        ov.clean_method = value
    elif key in ("removal_add", "removal_subtract"):
        if not isinstance(value, list) or len(value) > 64:
            raise VisualReviewError(f"{here}: lista de polígonos esperada")
        setattr(ov, key, [_polygon(p, here) for p in value])
    elif key in ("area", "bubble"):
        setattr(ov, key, _polygon(value, here))
    elif key == "outline":
        ov.outline = int(_number(value, 0, 20, here))
    elif key == "shadow":
        if not isinstance(value, dict) or set(value) - {"dx", "dy", "color"}:
            raise VisualReviewError(f"{here}: {{dx, dy, color}} esperado")
        color = value.get("color", "#000000")
        if not isinstance(color, str) or parse_color(color) is None:
            raise VisualReviewError(f"{here}: cor deve ser #rrggbb")
        ov.shadow = (int(_number(value.get("dx", 2), -40, 40, here)),
                     int(_number(value.get("dy", 2), -40, 40, here)), color)  # fmt: skip
    elif key == "curve":
        ov.curve = _number(value, -1, 1, here)
    elif key == "perspective":
        ov.perspective = _number(value, -0.6, 0.6, here)


def empty_review() -> dict[str, Any]:
    return {"schema": VISUAL_REVIEW_SCHEMA, "schema_version": VISUAL_REVIEW_VERSION, "pages": {}}


def load_visual_review(path: Path) -> dict[str, Any]:
    """Lê e valida o arquivo inteiro (ilegível = erro; nunca é ignorado em silêncio)."""
    kind = path_kind(path)
    if kind == "missing":
        return empty_review()
    if kind != "file":
        raise VisualReviewError(f"{path.name} não é arquivo comum")
    if path.stat().st_size > MAX_REVIEW_BYTES:
        raise VisualReviewError(f"{path.name} grande demais")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise VisualReviewError(f"{path.name} ilegível: {exc}; nada foi alterado") from exc
    if (
        not isinstance(data, dict)
        or data.get("schema") != VISUAL_REVIEW_SCHEMA
        or str(data.get("schema_version", "")).split(".")[0] != "1"
        or not isinstance(data.get("pages"), dict)
    ):
        raise VisualReviewError(f"{path.name}: esquema incompatível")
    for pid, page in data["pages"].items():
        if not isinstance(page, dict) or not isinstance(page.get("units", {}), dict):
            raise VisualReviewError(f"{path.name}: página {pid!r} inválida")
        parse_cuts(page.get("cuts", []), f"{path.name}: página {pid!r}")
        parse_redraw(page.get("redraw", []), f"{path.name}: página {pid!r}")
        for uid, raw in page.get("units", {}).items():
            if not isinstance(raw, dict):
                raise VisualReviewError(f"{path.name}: unidade {uid!r} inválida")
            parse_override(uid, raw, f"{path.name}:{uid}")
    return data


MAX_CUTS = 64


def parse_cuts(raw: Any, where: str, height: int | None = None) -> list[tuple[int, int]]:
    """Faixas horizontais ``[y0, y1)`` cortadas da imagem final (largura inteira).

    Ordenadas e unidas. O original nunca muda; só a imagem traduzida perde as faixas.
    """
    if not isinstance(raw, list) or len(raw) > MAX_CUTS:
        raise VisualReviewError(f"{where}: cortes devem ser uma lista (até {MAX_CUTS})")
    bands: list[tuple[int, int]] = []
    for item in raw:
        if not isinstance(item, list) or len(item) != 2:
            raise VisualReviewError(f"{where}: corte deve ser [y0, y1]")
        y0, y1 = finite_int(item[0]), finite_int(item[1])
        if y0 is None or y1 is None or not 0 <= y0 < y1 <= 1_000_000:
            raise VisualReviewError(f"{where}: corte inválido {item}")
        if height is not None and y1 > height:
            raise VisualReviewError(f"{where}: corte {item} passa da altura {height}")
        bands.append((y0, y1))
    merged: list[tuple[int, int]] = []
    for y0, y1 in sorted(bands):
        if merged and y0 <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], y1))
        else:
            merged.append((y0, y1))
    return merged


MAX_REDRAW = 256
MAX_REDRAW_POINTS = 4096
REDRAW_RADIUS = (2, 300)


@dataclass(frozen=True)
class RedrawStroke:
    """Traço de pincel do "Redesenhar": a área é apagada e o fundo reconstruído."""

    radius: int
    points: tuple[Point, ...]


def parse_redraw(raw: Any, where: str) -> list[RedrawStroke]:
    """Traços ``{"radius": r, "points": [[x, y], ...]}`` em pixels da imagem original."""
    if not isinstance(raw, list) or len(raw) > MAX_REDRAW:
        raise VisualReviewError(f"{where}: redesenho deve ser uma lista (até {MAX_REDRAW})")
    strokes: list[RedrawStroke] = []
    for item in raw:
        if not isinstance(item, dict) or set(item) - {"radius", "points"}:
            raise VisualReviewError(f"{where}: traço deve ser {{radius, points}}")
        radius = finite_int(item.get("radius"))
        if radius is None or not REDRAW_RADIUS[0] <= radius <= REDRAW_RADIUS[1]:
            raise VisualReviewError(f"{where}: raio do pincel inválido")
        points = item.get("points")
        if not isinstance(points, list) or not 1 <= len(points) <= MAX_REDRAW_POINTS:
            raise VisualReviewError(f"{where}: traço com 1-{MAX_REDRAW_POINTS} pontos")
        pts: list[Point] = []
        for pt in points:
            if not isinstance(pt, list) or len(pt) != 2:
                raise VisualReviewError(f"{where}: ponto inválido")
            x, y = finite_int(pt[0]), finite_int(pt[1])
            if x is None or y is None or not (0 <= x <= 1_000_000 and 0 <= y <= 1_000_000):
                raise VisualReviewError(f"{where}: coordenada inválida {pt}")
            pts.append((x, y))
        strokes.append(RedrawStroke(radius, tuple(pts)))
    return strokes


def page_redraw(review: Mapping[str, Any], page_id: str, image_sha256: str) -> list[RedrawStroke]:
    """Traços de redesenho da página, só se foram feitos sobre esta mesma imagem."""
    page = (review.get("pages") or {}).get(page_id) or {}
    if page.get("image_sha256") not in (None, image_sha256):
        return []
    return parse_redraw(page.get("redraw", []), f"{VISUAL_REVIEW_FILE}:{page_id}")


def set_redraw(
    review: dict[str, Any], page_id: str, image_sha256: str, strokes: Any
) -> list[RedrawStroke]:
    """Grava os traços de redesenho da página (lista vazia remove)."""
    parsed = parse_redraw(strokes, f"página {page_id}")
    page = review["pages"].setdefault(page_id, {"image_sha256": image_sha256, "units": {}})
    if page.get("image_sha256") not in (None, image_sha256):
        raise VisualReviewError(
            "a imagem mudou desde as correções visuais desta página; revise antes de editar"
        )
    page["image_sha256"] = image_sha256
    if parsed:
        page["redraw"] = [{"radius": s.radius, "points": [list(p) for p in s.points]}
                          for s in parsed]  # fmt: skip
    else:
        page.pop("redraw", None)
    return parsed


def page_cuts(review: Mapping[str, Any], page_id: str, image_sha256: str) -> list[tuple[int, int]]:
    """Cortes da página, só se foram feitos sobre esta mesma imagem."""
    page = (review.get("pages") or {}).get(page_id) or {}
    if page.get("image_sha256") not in (None, image_sha256):
        return []
    return parse_cuts(page.get("cuts", []), f"{VISUAL_REVIEW_FILE}:{page_id}")


def set_cuts(
    review: dict[str, Any], page_id: str, image_sha256: str, cuts: Any, height: int
) -> list[tuple[int, int]]:
    """Grava os cortes da página (lista vazia remove)."""
    bands = parse_cuts(cuts, f"página {page_id}", height)
    total = sum(y1 - y0 for y0, y1 in bands)
    if total >= height:
        raise VisualReviewError("os cortes removeriam a página inteira")
    page = review["pages"].setdefault(page_id, {"image_sha256": image_sha256, "units": {}})
    if page.get("image_sha256") not in (None, image_sha256):
        raise VisualReviewError(
            "a imagem mudou desde as correções visuais desta página; revise antes de editar"
        )
    page["image_sha256"] = image_sha256
    if bands:
        page["cuts"] = [[y0, y1] for y0, y1 in bands]
    else:
        page.pop("cuts", None)
    return bands


@dataclass
class PageOverrides:
    image_sha256: str | None
    units: dict[str, UnitVisualOverride]
    image_matches: bool
    #: Traços do "Redesenhar" (só quando a imagem confere).
    redraw: tuple[RedrawStroke, ...] = ()


def page_overrides(review: Mapping[str, Any], page_id: str, image_sha256: str) -> PageOverrides:
    page = (review.get("pages") or {}).get(page_id) or {}
    units = {
        uid: parse_override(uid, raw, f"{VISUAL_REVIEW_FILE}:{uid}")
        for uid, raw in (page.get("units") or {}).items()
    }
    recorded = page.get("image_sha256")
    matches = recorded in (None, image_sha256)
    redraw = tuple(parse_redraw(page.get("redraw", []), f"{VISUAL_REVIEW_FILE}:{page_id}"))
    return PageOverrides(recorded, units, matches, redraw if matches else ())


def set_override(
    review: dict[str, Any],
    page_id: str,
    image_sha256: str,
    unit_id: str,
    basis: str,
    changes: Mapping[str, Any],
    *,
    geometry: str | None = None,
) -> dict[str, Any]:
    """Grava (versionando) uma correção; ``None`` num campo remove o campo."""
    for key in changes:
        if key not in _EDITABLE:
            raise VisualReviewError(f"campo não editável: {key!r}")
    page = review["pages"].setdefault(page_id, {"image_sha256": image_sha256, "units": {}})
    if page.get("image_sha256") not in (None, image_sha256):
        raise VisualReviewError(
            "a imagem mudou desde as correções visuais desta página; revise antes de editar"
        )
    page["image_sha256"] = image_sha256
    current = dict(page["units"].get(unit_id) or {})
    previous_version = int(current.get("version", 0) or 0)
    history = list(current.pop("history", []))
    if current:
        snapshot = {k: v for k, v in current.items() if k != "updated_at"}
        history.append({"version": previous_version, "at": current.get("updated_at"),
                        "state": snapshot})  # fmt: skip
    for key, value in changes.items():
        if value is None:
            current.pop(key, None)
        else:
            current[key] = value
    if geometry is not None:
        current["geometry"] = geometry
    current.update(
        basis=basis,
        version=previous_version + 1,
        updated_at=_dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
    )
    parse_override(unit_id, current, f"{VISUAL_REVIEW_FILE}:{unit_id}")
    current["history"] = history[-50:]
    page["units"][unit_id] = current
    return current
