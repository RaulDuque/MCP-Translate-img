"""Leitura **validada** do ``analysis.json`` como entrada da tradução.

O arquivo pode ter sido editado à mão ou vir de outra máquina, então nada é
presumido: esquema, versão, identificadores, referências entre regiões e
grupos, coordenadas dentro da imagem, tipos e limites de tamanho são conferidos.
Qualquer violação gera ``TranslationInputError`` apontando o campo.

Cada ``TextGroup`` vira uma unidade de tradução. **Aviso:** os grupos da
análise são um agrupamento heurístico de linhas por proximidade, não balões
detectados; a unidade herda esse limite e o registra (``grouping_method``).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

from mcp_translate_img.analysis import ANALYSIS_SCHEMA
from mcp_translate_img.errors import InputValidationError, TranslationInputError
from mcp_translate_img.ingestion.paths import validate_relative_name
from mcp_translate_img.models import UNDETERMINED_LANGUAGE, normalize_language_tag
from mcp_translate_img.safe_output import path_kind

MAX_ANALYSIS_BYTES = 256 * 1024 * 1024
MAX_IMAGES = 20_000
MAX_REGIONS_PER_IMAGE = 5_000
MAX_TEXT_CHARS = 4_000
MAX_DIMENSION = 100_000
_IMAGE_ID = re.compile(r"^img-\d{4,6}$")
_ITEM_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class RegionRef:
    """Geometria original de uma região OCR (linha), preservada para a Fase 4."""

    id: str
    bbox: dict[str, int]
    polygon: tuple[tuple[int, int], ...] = ()
    text: str = ""
    #: Confiança do OCR na linha (de 0 a 1), quando a análise informa.
    confidence: float | None = None
    #: Passagem de OCR de onde veio o texto: ``first``, ``second`` (relida) ou
    #: ``missing`` (texto que a primeira passagem não achou). Checkpoint 004-C.
    ocr_pass: str = "first"
    #: Leitura continua incerta depois da segunda passagem.
    uncertain: bool = False

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "bbox": dict(self.bbox),
            "polygon": [list(p) for p in self.polygon],
            "text": self.text,
            "confidence": self.confidence,
        }
        if self.ocr_pass != "first":
            data["ocr_pass"] = self.ocr_pass
        if self.uncertain:
            data["uncertain"] = True
        return data


def union_bbox(boxes: list[dict[str, int]]) -> dict[str, int]:
    """Menor retângulo que contém todos os ``boxes`` (lista não vazia)."""
    x1 = min(b["x"] for b in boxes)
    y1 = min(b["y"] for b in boxes)
    x2 = max(b["x"] + b["width"] for b in boxes)
    y2 = max(b["y"] + b["height"] for b in boxes)
    return {"x": x1, "y": y1, "width": x2 - x1, "height": y2 - y1}


@dataclass(frozen=True, slots=True)
class SourceUnit:
    """Um grupo textual de uma página, pronto para traduzir."""

    id: str  # "<page_id>/<group_id>", estável entre execuções
    page_id: str
    chapter_id: str
    group_id: str
    region_ids: tuple[str, ...]
    bbox: dict[str, int]
    reading_order: int
    text: str
    language: str
    language_confidence: float | None
    orientation: str = "horizontal"
    region_types: tuple[str, ...] = ()
    emotions: tuple[str, ...] = ()
    #: "group" (detecção do próprio grupo), "page" (herdado da página) ou "manual".
    language_source: str = "group"
    #: Regiões OCR da unidade (bbox e polígono originais), na ordem do grupo.
    regions: tuple[RegionRef, ...] = ()
    #: Grupos da análise que deram origem à unidade (mais de um após união manual).
    source_group_ids: tuple[str, ...] = ()
    #: Largura da página (px), para os sinais de confiabilidade do OCR.
    page_width: int = 0


@dataclass(frozen=True, slots=True)
class PageInput:
    page_id: str
    path: str  # caminho relativo à entrada original (POSIX)
    chapter_id: str
    sha256: str
    width: int
    height: int
    units: tuple[SourceUnit, ...]
    needs_review: bool = False
    review_reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AnalysisInput:
    sha256: str
    schema_version: str
    pages: tuple[PageInput, ...]
    settings: dict[str, Any] = field(default_factory=dict)
    engine: dict[str, Any] = field(default_factory=dict)
    failed_pages: tuple[str, ...] = ()


def chapter_of(path: str) -> str:
    """Capítulo padrão: a pasta que contém a página (``"."`` na raiz)."""
    parent = PurePosixPath(path).parent.as_posix()
    return parent if parent else "."


def _fail(where: str, message: str) -> TranslationInputError:
    return TranslationInputError(f"analysis.json inválido em {where}: {message}")


def _int(value: Any, where: str, minimum: int = 0, maximum: int = MAX_DIMENSION) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise _fail(where, f"inteiro entre {minimum} e {maximum} esperado, recebido {value!r}")
    return value


def _str(value: Any, where: str, maximum: int = MAX_TEXT_CHARS) -> str:
    if not isinstance(value, str) or len(value) > maximum:
        raise _fail(where, f"texto de até {maximum} caracteres esperado")
    if any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise _fail(where, "caracteres de controle não são aceitos")
    return value


def _language(value: Any, where: str) -> tuple[str, float | None]:
    if not isinstance(value, dict):
        raise _fail(where, "objeto de idioma esperado")
    tag = value.get("language")
    if tag in (None, UNDETERMINED_LANGUAGE):
        tag = UNDETERMINED_LANGUAGE
    else:
        try:
            tag = normalize_language_tag(_str(tag, where, 35))
        except ValueError as exc:
            raise _fail(where, str(exc)) from exc
    confidence = value.get("confidence")
    if confidence is not None and (
        isinstance(confidence, bool)
        or not isinstance(confidence, int | float)
        or not 0 <= confidence <= 1
    ):
        raise _fail(where, "confiança fora de [0, 1]")
    return tag, None if confidence is None else float(confidence)


def _bbox(value: Any, where: str, width: int, height: int) -> dict[str, int]:
    if not isinstance(value, dict):
        raise _fail(where, "bbox esperado")
    x = _int(value.get("x"), f"{where}.x")
    y = _int(value.get("y"), f"{where}.y")
    w = _int(value.get("width"), f"{where}.width", 1)
    h = _int(value.get("height"), f"{where}.height", 1)
    if x + w > width or y + h > height:
        raise _fail(where, f"retângulo {x},{y},{w}x{h} sai da imagem {width}x{height}")
    return {"x": x, "y": y, "width": w, "height": h}


def _polygon(value: Any, where: str, width: int, height: int) -> tuple[tuple[int, int], ...]:
    if value in (None, []):
        return ()
    if not isinstance(value, list) or not 3 <= len(value) <= 64:
        raise _fail(where, "polígono com 3 a 64 pontos esperado")
    points = []
    for i, point in enumerate(value):
        if not isinstance(point, list | tuple) or len(point) != 2:
            raise _fail(f"{where}[{i}]", "ponto [x, y] esperado")
        x = _int(point[0], f"{where}[{i}].x", 0, width)
        y = _int(point[1], f"{where}[{i}].y", 0, height)
        points.append((x, y))
    return tuple(points)


def _page(entry: Any, index: int, chapter_override: dict[str, str] | None) -> PageInput:
    where = f"images[{index}]"
    if not isinstance(entry, dict):
        raise _fail(where, "objeto esperado")
    page_id = _str(entry.get("id"), f"{where}.id", 16)
    if not _IMAGE_ID.match(page_id):
        raise _fail(f"{where}.id", f"identificador inválido {page_id!r}")
    try:
        path = validate_relative_name(_str(entry.get("name"), f"{where}.name", 1024)).as_posix()
    except InputValidationError as exc:
        raise _fail(f"{where}.name", str(exc)) from exc
    sha = entry.get("sha256")
    if not isinstance(sha, str) or not _SHA256.match(sha):
        raise _fail(f"{where}.sha256", "SHA-256 hexadecimal esperado")
    width = _int(entry.get("width"), f"{where}.width", 1)
    height = _int(entry.get("height"), f"{where}.height", 1)
    chapter = (chapter_override or {}).get(path) or chapter_of(path)

    regions = entry.get("regions")
    groups = entry.get("groups")
    if not isinstance(regions, list) or not isinstance(groups, list):
        raise _fail(where, "'regions' e 'groups' devem ser listas")
    if len(regions) > MAX_REGIONS_PER_IMAGE or len(groups) > MAX_REGIONS_PER_IMAGE:
        raise _fail(where, f"mais de {MAX_REGIONS_PER_IMAGE} regiões ou grupos")
    region_info: dict[str, tuple[str, str]] = {}
    region_refs: dict[str, RegionRef] = {}
    for r_index, region in enumerate(regions):
        r_where = f"{where}.regions[{r_index}]"
        if not isinstance(region, dict):
            raise _fail(r_where, "objeto esperado")
        rid = _str(region.get("id"), f"{r_where}.id", 64)
        if not _ITEM_ID.match(rid) or rid in region_info:
            raise _fail(f"{r_where}.id", f"identificador inválido ou repetido {rid!r}")
        region_refs[rid] = RegionRef(
            id=rid,
            bbox=_bbox(region.get("bbox"), f"{r_where}.bbox", width, height),
            polygon=_polygon(region.get("polygon"), f"{r_where}.polygon", width, height),
            text=_str(region.get("text", ""), f"{r_where}.text").strip(),
            confidence=_confidence(region.get("confidence"), f"{r_where}.confidence"),
            ocr_pass=str(region.get("ocr_pass") or "first"),
            uncertain=bool(region.get("uncertain")),
        )
        region_info[rid] = (
            str(region.get("region_type") or "unknown"),
            str(region.get("emotion") or "none"),
        )

    used: set[str] = set()
    group_ids: set[str] = set()
    units: list[SourceUnit] = []
    for g_index, group in enumerate(groups):
        g_where = f"{where}.groups[{g_index}]"
        if not isinstance(group, dict):
            raise _fail(g_where, "objeto esperado")
        gid = _str(group.get("id"), f"{g_where}.id", 64)
        if not _ITEM_ID.match(gid) or gid in group_ids:
            raise _fail(f"{g_where}.id", f"identificador inválido ou repetido {gid!r}")
        group_ids.add(gid)
        rids = group.get("region_ids")
        if not isinstance(rids, list) or not rids:
            raise _fail(f"{g_where}.region_ids", "lista não vazia esperada")
        for rid in rids:
            if rid not in region_info:
                raise _fail(f"{g_where}.region_ids", f"região inexistente {rid!r}")
            if rid in used:
                raise _fail(f"{g_where}.region_ids", f"região {rid!r} em mais de um grupo")
            used.add(rid)
        text = group.get("text_joined", group.get("text", ""))
        language, confidence = _language(group.get("language"), f"{g_where}.language")
        orientation = group.get("orientation", "horizontal")
        if orientation not in ("horizontal", "vertical"):
            raise _fail(f"{g_where}.orientation", f"valor inválido {orientation!r}")
        units.append(
            SourceUnit(
                id=f"{page_id}/{gid}",
                page_id=page_id,
                chapter_id=chapter,
                group_id=gid,
                region_ids=tuple(rids),
                bbox=_bbox(group.get("bbox"), f"{g_where}.bbox", width, height),
                reading_order=_int(group.get("reading_order"), f"{g_where}.reading_order"),
                text=_str(text, f"{g_where}.text_joined").strip(),
                language=language,
                language_confidence=confidence,
                orientation=orientation,
                region_types=tuple(sorted({region_info[r][0] for r in rids})),
                emotions=tuple(sorted({region_info[r][1] for r in rids})),
                regions=tuple(region_refs[r] for r in rids),
                source_group_ids=(gid,),
                page_width=width,
            )
        )
    units.sort(key=lambda u: (u.reading_order, u.group_id))
    page_language = entry.get("language")
    if isinstance(page_language, dict):
        tag, conf = _language(page_language, f"{where}.language")
        units = [inherit_language(u, tag, conf) for u in units]
    reasons = entry.get("review_reasons") or []
    return PageInput(
        page_id=page_id,
        path=path,
        chapter_id=chapter,
        sha256=sha,
        width=width,
        height=height,
        units=tuple(units),
        needs_review=bool(entry.get("needs_review")),
        review_reasons=tuple(str(r) for r in reasons if isinstance(r, str)),
    )


def _confidence(value: Any, where: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
        raise _fail(where, "número entre 0 e 1 esperado")
    return float(value)


def parse_analysis(
    data: Any, *, sha256: str = "", chapter_override: dict[str, str] | None = None
) -> AnalysisInput:
    """Valida a estrutura já decodificada de um ``analysis.json``."""
    if not isinstance(data, dict):
        raise _fail("raiz", "objeto JSON esperado")
    if data.get("schema") != ANALYSIS_SCHEMA:
        raise _fail("schema", f"esperado {ANALYSIS_SCHEMA!r}")
    version = data.get("schema_version")
    if not isinstance(version, str) or version.split(".")[0] != "1":
        raise _fail("schema_version", f"versão não suportada {version!r} (aceita 1.x)")
    images = data.get("images")
    if not isinstance(images, list) or len(images) > MAX_IMAGES:
        raise _fail("images", f"lista de até {MAX_IMAGES} imagens esperada")
    pages = [_page(entry, i, chapter_override) for i, entry in enumerate(images)]
    ids = [p.page_id for p in pages]
    paths = [p.path for p in pages]
    if len(set(ids)) != len(ids) or len(set(paths)) != len(paths):
        raise _fail("images", "identificadores ou caminhos de página repetidos")
    errors = data.get("errors") or []
    failed = tuple(str(e.get("name") or e.get("id")) for e in errors if isinstance(e, dict))
    raw_settings = data.get("settings")
    raw_engine = data.get("engine")
    settings: dict[str, Any] = raw_settings if isinstance(raw_settings, dict) else {}
    engine: dict[str, Any] = raw_engine if isinstance(raw_engine, dict) else {}
    return AnalysisInput(
        sha256=sha256,
        schema_version=version,
        pages=tuple(pages),
        settings=dict(settings),
        engine=dict(engine),
        failed_pages=failed,
    )


def load_analysis(path: Path, *, chapter_override: dict[str, str] | None = None) -> AnalysisInput:
    """Lê e valida um ``analysis.json``. Recusa links, arquivos enormes e JSON inválido."""
    if path_kind(path) != "file":
        raise TranslationInputError(f"{path} não é um arquivo comum (links são recusados)")
    size = path.stat().st_size
    if size > MAX_ANALYSIS_BYTES:
        raise TranslationInputError(f"{path} excede {MAX_ANALYSIS_BYTES} bytes")
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TranslationInputError(f"{path} não é JSON UTF-8 válido: {exc}") from exc
    return parse_analysis(
        data, sha256=hashlib.sha256(raw).hexdigest(), chapter_override=chapter_override
    )


def dominant_script(text: str) -> str | None:
    """Escrita predominante das letras do texto: latin, hangul, kana, han ou None."""
    counts = {"latin": 0, "hangul": 0, "kana": 0, "han": 0}
    for ch in text:
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7AF or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F:
            counts["hangul"] += 1
        elif 0x3040 <= code <= 0x30FF:
            counts["kana"] += 1
        elif 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF:
            counts["han"] += 1
        elif ch.isalpha() and code < 0x0250:
            counts["latin"] += 1
    if counts["kana"]:
        return "kana"  # japonês mistura kana e kanji
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] else None


_SCRIPTS_FOR = {"ko": {"hangul"}, "ja": {"kana", "han"}, "zh": {"han"}}


def inherit_language(unit: SourceUnit, page_tag: str, page_conf: float | None) -> SourceUnit:
    """Grupo com idioma indeterminado herda o idioma da página, se a escrita for compatível.

    Frases curtas ("STAY BEHIND ME!", "大丈夫") raramente têm confiança própria; o
    idioma da página (calculado sobre todo o texto) é a melhor evidência. Nunca
    herda entre escritas diferentes (ex.: Hangul numa página em inglês).
    """
    if unit.language != UNDETERMINED_LANGUAGE or page_tag == UNDETERMINED_LANGUAGE:
        return unit
    script = dominant_script(unit.text)
    base = page_tag.split("-")[0]
    allowed = _SCRIPTS_FOR.get(base, {"latin"})
    if script is None or script not in allowed:
        return unit
    return replace(unit, language=page_tag, language_confidence=page_conf,
                   language_source="page")  # fmt: skip
