"""Revisão manual sem interface gráfica: ``review.json`` versionado.

Formato (``mcp-translate-img/review`` v1)::

    {
      "schema": "mcp-translate-img/review",
      "version": 1,
      "units": {
        "<page_id>/<group_id>": {
          "expected_source": "texto OCR quando a correção foi feita",
          "source_text": "texto corrigido do OCR",          (opcional)
          "source_language": "ko",                         (opcional)
          "final_translation": "tradução revisada",        (opcional)
          "translation_source": "origem para a qual a tradução revisada foi escrita",
          "approved": true,                                (exige final_translation)
          "approved_basis": "<16 hex>",                    (origem + tradução aprovadas)
          "needs_review": true,                            (marcar para revisão)
          "retranslate": true,                             (pedir nova tradução automática)
          "note": "...",
          "revision": 3,                                   (controle de concorrência)
          "updated_at": "2026-12-21T10:00:00+00:00",
          "history": [{"revision": 2, "at": "...", "action": "edit_translation",
                       "state": {...}}]                    (versões anteriores)
        }
      },
      "pages": {
        "<page_id>": {
          "merge": [["g001", "g002"]],            unir grupos do mesmo balão
          "split": {"g003": [["r004"], ["r005"]]}, dividir um grupo por regiões
          "add": [{"id": "m001", "bbox": {...}, "text": "..."}],  balão criado à mão
          "order": ["g002", "g001"],               nova ordem de leitura
          "basis": {"g001": "<16 hex>"}            impressão digital dos grupos
        }
      }
    }

Segurança das correções: cada correção guarda ``expected_source`` (o texto OCR
da unidade no momento da revisão). Se a página for reanalisada e o texto mudar,
a correção **não** é aplicada às cegas: fica preservada no arquivo, a unidade é
marcada para revisão e o relatório lista a correção como órfã.

O mesmo vale para as correções estruturais: ``basis`` guarda a impressão
digital (regiões, retângulos e texto OCR) de cada grupo citado no momento da
correção. Correção inválida ou obsoleta não é aplicada nem apagada: aparece em
``structure_issues`` da página e as unidades afetadas ficam em revisão.
Na divisão, cada parte recebe o retângulo, os polígonos e o texto OCR das suas
próprias regiões.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from mcp_translate_img.errors import TranslationInputError
from mcp_translate_img.models import normalize_language_tag
from mcp_translate_img.safe_output import atomic_replace_file, path_kind
from mcp_translate_img.translation.analysis_input import RegionRef, SourceUnit, union_bbox
from mcp_translate_img.translation.classify import TEXT_CLASSES
from mcp_translate_img.translation.engine import UnitOverride

REVIEW_SCHEMA = "mcp-translate-img/review"
REVIEW_FILE = "review.json"
MAX_REVIEW_BYTES = 64 * 1024 * 1024
_UNIT_FIELDS = {
    "expected_source",
    "source_text",
    "source_language",
    "final_translation",
    "approved",
    "approved_basis",
    "translation_source",
    "needs_review",
    "retranslate",
    "note",
    "revision",
    "updated_at",
    "history",
    "text_class",
    "preserve",
    "engine",
}
#: 004-D §17 (L65): motor pedido para uma unidade na retradução.
UNIT_ENGINES = ("fast", "contextual")
#: Metadados de edição: não mudam o conteúdo e não invalidam a tradução.
EDIT_METADATA = ("revision", "updated_at", "history")
MAX_HISTORY = 100


@dataclass
class ReviewFile:
    units: dict[str, dict[str, Any]] = field(default_factory=dict)
    pages: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": REVIEW_SCHEMA,
            "version": 1,
            "units": dict(sorted(self.units.items())),
            "pages": dict(sorted(self.pages.items())),
        }

    def page_digest(self, page_id: str) -> str:
        """Correções de uma página, canonizadas: entram na validade da tradução."""
        payload = {
            "units": {
                k: {f: x for f, x in v.items() if f not in EDIT_METADATA}
                for k, v in sorted(self.units.items())
                if k.startswith(page_id + "/")
            },
            "page": self.pages.get(page_id, {}),
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


def _check_unit(key: str, raw: Any) -> dict[str, Any]:
    where = f"review.json units[{key!r}]"
    if not isinstance(raw, dict):
        raise TranslationInputError(f"{where}: objeto esperado")
    unknown = set(raw) - _UNIT_FIELDS
    if unknown:
        raise TranslationInputError(f"{where}: campos desconhecidos {sorted(unknown)}")
    for name in ("expected_source", "source_text", "final_translation", "note",
                 "translation_source"):  # fmt: skip
        value = raw.get(name)
        if value is not None and (not isinstance(value, str) or len(value) > 4000):
            raise TranslationInputError(f"{where}.{name}: texto de até 4000 caracteres")
    for name in ("approved", "needs_review", "retranslate", "preserve"):
        if name in raw and not isinstance(raw[name], bool):
            raise TranslationInputError(f"{where}.{name}: true/false")
    engine = raw.get("engine")
    if engine is not None and engine not in UNIT_ENGINES:
        raise TranslationInputError(f"{where}.engine: uma de {', '.join(UNIT_ENGINES)}")
    text_class = raw.get("text_class")
    if text_class is not None and text_class not in TEXT_CLASSES:
        raise TranslationInputError(f"{where}.text_class: uma de {', '.join(TEXT_CLASSES)}")
    basis = raw.get("approved_basis")
    if basis is not None and not (isinstance(basis, str) and re.fullmatch(r"[0-9a-f]{16}", basis)):
        raise TranslationInputError(f"{where}.approved_basis: 16 dígitos hexadecimais")
    revision = raw.get("revision", 0)
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        raise TranslationInputError(f"{where}.revision: inteiro >= 0")
    if "updated_at" in raw and not isinstance(raw["updated_at"], str):
        raise TranslationInputError(f"{where}.updated_at: texto")
    history = raw.get("history", [])
    if (
        not isinstance(history, list)
        or len(history) > MAX_HISTORY
        or not all(isinstance(h, dict) and isinstance(h.get("state"), dict) for h in history)
    ):
        raise TranslationInputError(f"{where}.history: lista de até {MAX_HISTORY} versões")
    if raw.get("approved") and not raw.get("final_translation"):
        raise TranslationInputError(f"{where}: 'approved' exige 'final_translation'")
    if raw.get("source_language"):
        try:
            normalize_language_tag(str(raw["source_language"]))
        except ValueError as exc:
            raise TranslationInputError(f"{where}.source_language: {exc}") from exc
    return dict(raw)


def _check_page(key: str, raw: Any) -> dict[str, Any]:
    where = f"review.json pages[{key!r}]"
    if not isinstance(raw, dict) or set(raw) - {
        "merge",
        "split",
        "order",
        "basis",
        "seam_below",
        "add",
    }:
        raise TranslationInputError(
            f"{where}: use apenas merge, split, order, basis, seam_below e add"
        )
    if raw.get("seam_below", "auto") not in ("auto", "independent"):
        raise TranslationInputError(f"{where}.seam_below: 'auto' ou 'independent'")

    def str_list(value: Any, name: str) -> list[str]:
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise TranslationInputError(f"{where}.{name}: lista de identificadores")
        return list(value)

    for group in raw.get("merge", []):
        if len(str_list(group, "merge")) < 2:
            raise TranslationInputError(f"{where}.merge: cada união precisa de 2+ grupos")
    split = raw.get("split", {})
    if not isinstance(split, dict):
        raise TranslationInputError(f"{where}.split: mapeamento grupo → partes")
    for gid, parts in split.items():
        if not isinstance(parts, list) or len(parts) < 2:
            raise TranslationInputError(f"{where}.split[{gid!r}]: 2+ partes")
        for part in parts:
            str_list(part, f"split[{gid!r}]")
    if "order" in raw:
        str_list(raw["order"], "order")
    _check_added(where, raw.get("add", []))
    basis = raw.get("basis", {})
    if not isinstance(basis, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and re.fullmatch(r"[0-9a-f]{16}", v)
        for k, v in basis.items()
    ):
        raise TranslationInputError(f"{where}.basis: grupo → impressão digital (16 hex)")
    return dict(raw)


#: Balão criado à mão: identificador ``m`` + dígitos, nunca igual a um grupo do OCR.
ADDED_ID = re.compile(r"m\d{1,4}")
MAX_ADDED_TEXT = 2000


def _check_added(where: str, added: Any) -> None:
    if not isinstance(added, list):
        raise TranslationInputError(f"{where}.add: lista de balões")
    seen: set[str] = set()
    for item in added:
        if not isinstance(item, dict) or set(item) != {"id", "bbox", "text"}:
            raise TranslationInputError(f"{where}.add: cada balão tem id, bbox e text")
        mid = item["id"]
        if not isinstance(mid, str) or not ADDED_ID.fullmatch(mid) or mid in seen:
            raise TranslationInputError(f"{where}.add: id inválido ou repetido {mid!r}")
        seen.add(mid)
        box = item["bbox"]
        if (
            not isinstance(box, dict)
            or set(box) != {"x", "y", "width", "height"}
            or not all(isinstance(v, int) and not isinstance(v, bool) for v in box.values())
            or box["x"] < 0 or box["y"] < 0 or box["width"] < 4 or box["height"] < 4
        ):  # fmt: skip
            raise TranslationInputError(f"{where}.add[{mid}]: retângulo inválido")
        text = item["text"]
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_ADDED_TEXT:
            raise TranslationInputError(f"{where}.add[{mid}]: texto vazio ou longo demais")


def added_unit(item: Mapping[str, Any], page_id: str, chapter_id: str, language: str) -> SourceUnit:
    """Unidade de um balão criado à mão: uma região retangular com o texto informado."""
    mid = str(item["id"])
    box = {k: int(item["bbox"][k]) for k in ("x", "y", "width", "height")}
    x, y, w, h = box["x"], box["y"], box["width"], box["height"]
    text = " ".join(str(item["text"]).split())
    region = RegionRef(
        id=f"{mid}.r1", bbox=box, polygon=((x, y), (x + w, y), (x + w, y + h), (x, y + h)),
        text=text, confidence=1.0,
    )  # fmt: skip
    return SourceUnit(
        id=f"{page_id}/{mid}", page_id=page_id, chapter_id=chapter_id, group_id=mid,
        region_ids=(region.id,), bbox=box, reading_order=0, text=text, language=language,
        language_confidence=None, region_types=("speech",), language_source="manual",
        regions=(region,), source_group_ids=(mid,),
    )  # fmt: skip


def load_review(path: Path) -> ReviewFile:
    if path_kind(path) == "missing":
        return ReviewFile()
    if path_kind(path) != "file":
        raise TranslationInputError(f"{path} não é arquivo comum (links recusados)")
    if path.stat().st_size > MAX_REVIEW_BYTES:
        raise TranslationInputError(f"{path} excede {MAX_REVIEW_BYTES} bytes")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TranslationInputError(f"{path} não é JSON válido: {exc}") from exc
    if (
        not isinstance(data, dict)
        or data.get("schema") != REVIEW_SCHEMA
        or data.get("version") != 1
    ):
        raise TranslationInputError(f"{path}: esperado schema {REVIEW_SCHEMA!r} version 1")
    units = data.get("units") or {}
    pages = data.get("pages") or {}
    if not isinstance(units, dict) or not isinstance(pages, dict):
        raise TranslationInputError(f"{path}: 'units' e 'pages' devem ser objetos")
    return ReviewFile(
        units={str(k): _check_unit(str(k), v) for k, v in units.items()},
        pages={str(k): _check_page(str(k), v) for k, v in pages.items()},
    )


def save_review(path: Path, review: ReviewFile) -> None:
    payload = (json.dumps(review.to_dict(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    def write(out: Any) -> None:
        out.write(payload)

    from mcp_translate_img.safe_output import keep_backup

    keep_backup(path)
    atomic_replace_file(path, write)


# ------------------------------------------------------------ aplicação às unidades

STRUCTURE_ISSUE_KINDS = (
    "unknown_group",  # grupo inexistente (ou já consumido por outra correção)
    "unknown_region",  # região que não pertence ao grupo
    "duplicate_region",  # região repetida nas partes de uma divisão
    "missing_region",  # divisão que não cobre todas as regiões do grupo
    "empty_part",  # parte sem regiões
    "invalid_merge",  # união com grupo repetido ou já unido em outra união
    "duplicate_order",  # grupo repetido na ordem de leitura
    "stale",  # a geometria/texto do grupo mudou desde a correção (reanálise)
    "no_geometry",  # regiões sem geometria: impossível dividir com segurança
    "invalid_geometry",  # retângulo fora da página ou vazio
)


@dataclass(frozen=True, slots=True)
class StructureIssue:
    """Correção estrutural **não aplicada** (preservada em ``review.json``)."""

    operation: str  # merge | split | order | geometry
    kind: str
    detail: str
    groups: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "kind": self.kind,
            "detail": self.detail,
            "groups": list(self.groups),
        }

    def __str__(self) -> str:
        return f"{self.operation}: {self.detail}"


@dataclass(frozen=True, slots=True)
class StructureResult:
    units: list[SourceUnit]
    issues: tuple[StructureIssue, ...] = ()
    #: Motivos de revisão por ``group_id`` resultante (unidades afetadas por correções
    #: inválidas ou com geometria inválida).
    flags: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: Unidades com geometria inválida: nunca prontas para renderização.
    invalid_geometry: frozenset[str] = frozenset()


def fingerprint(region_ids: Sequence[str], boxes: Sequence[Mapping[str, int]], text: str) -> str:
    """Impressão digital de um grupo: regiões, retângulos e texto OCR.

    Gravada junto da correção estrutural (``basis``); se a reanálise mudar
    qualquer um deles, a correção é considerada obsoleta e não é aplicada.
    """
    payload = [list(region_ids), [dict(sorted(b.items())) for b in boxes], text.strip()]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def unit_fingerprint(unit: SourceUnit) -> str | None:
    if not unit.regions:
        return None
    return fingerprint(unit.region_ids, [r.bbox for r in unit.regions], unit.text)


def dict_fingerprint(unit: Mapping[str, Any]) -> str | None:
    """Mesma impressão digital, a partir de uma unidade de ``translation.json``."""
    regions = unit.get("regions")
    if not isinstance(regions, list) or not regions:
        return None
    return fingerprint(
        [str(r.get("id")) for r in regions],
        [r.get("bbox") or {} for r in regions],
        str(unit.get("source_text") or ""),
    )


def geometry_problems(unit: SourceUnit, width: int, height: int) -> list[str]:
    """Problemas de geometria que impedem a renderização da unidade."""
    problems: list[str] = []
    boxes = [("unidade", unit.bbox)] + [(f"região {r.id}", r.bbox) for r in unit.regions]
    for label, b in boxes:
        if (
            b.get("width", 0) < 1
            or b.get("height", 0) < 1
            or b.get("x", -1) < 0
            or b.get("y", -1) < 0
            or b["x"] + b["width"] > width
            or b["y"] + b["height"] > height
        ):
            problems.append(f"{label}: retângulo inválido {b}")
    if unit.regions:
        if tuple(r.id for r in unit.regions) != unit.region_ids:
            problems.append("regiões e geometria divergentes")
        elif union_bbox([r.bbox for r in unit.regions]) != unit.bbox:
            problems.append("retângulo da unidade não corresponde às suas regiões")
    elif not unit.region_ids:
        problems.append("unidade sem regiões")
    return problems


def apply_structure(
    units: Sequence[SourceUnit],
    page: Mapping[str, Any],
    *,
    page_size: tuple[int, int] | None = None,
    page_id: str = "",
    chapter_id: str = "",
    language: str = "en",
) -> StructureResult:
    """Aplica uniões, divisões e nova ordem de leitura aos grupos de uma página.

    Correções que não se aplicam com segurança (grupo ou região inexistente,
    região repetida, parte vazia, ordem com repetição, geometria mudada desde a
    correção) **não** são aplicadas, mas também não são descartadas: ficam no
    ``review.json``, aparecem em ``issues`` e as unidades afetadas ficam marcadas
    para revisão. Cada parte de uma divisão recebe o retângulo, os polígonos e o
    texto OCR das **suas** regiões.
    """
    issues: list[StructureIssue] = []
    flags: dict[str, list[str]] = {}
    result: dict[str, SourceUnit] = {u.group_id: u for u in units}
    # Chave de ordenação estável: (ordem de leitura, posição original, subíndice).
    sort_key: dict[str, tuple[int, int, int]] = {
        u.group_id: (u.reading_order, i, 0) for i, u in enumerate(units)
    }
    basis: Mapping[str, Any] = page.get("basis") or {}

    def flag(gids: Sequence[str], reason: str) -> None:
        for gid in gids:
            if gid in result:
                flags.setdefault(gid, []).append(reason)

    def problem(operation: str, kind: str, detail: str, gids: Sequence[str]) -> None:
        issue = StructureIssue(operation, kind, detail, tuple(gids))
        issues.append(issue)
        flag(gids, f"correção estrutural não aplicada ({issue})")

    def stale(gids: Sequence[str]) -> list[str]:
        return [
            g
            for g in gids
            if g in result and g in basis and unit_fingerprint(result[g]) != basis[g]
        ]

    merged_already: set[str] = set()
    for raw_group in page.get("merge", []):
        group = list(raw_group)
        label = "+".join(group)
        if len(set(group)) != len(group) or merged_already & set(group):
            problem("merge", "invalid_merge", f"{label}: grupo repetido ou já unido", group)
            continue
        missing = [g for g in group if g not in result]
        if missing:
            problem("merge", "unknown_group", f"{label}: inexistentes {missing}", group)
            continue
        old = stale(group)
        if old:
            problem("merge", "stale", f"{label}: grupos mudaram desde a correção {old}", group)
            continue
        members = [result[g] for g in group]
        if label in result:
            problem("merge", "invalid_merge", f"{label}: identificador já existe", group)
            continue
        regions = tuple(r for m in members for r in m.regions)
        boxes = [r.bbox for r in regions] if regions else [m.bbox for m in members]
        first = members[0]
        merged = replace(
            first,
            id=f"{first.page_id}/{label}",
            group_id=label,
            region_ids=tuple(r for m in members for r in m.region_ids),
            regions=regions,
            bbox=union_bbox(boxes),
            text=" ".join(m.text for m in members if m.text),
            reading_order=min(m.reading_order for m in members),
            region_types=tuple(sorted({t for m in members for t in m.region_types})),
            emotions=tuple(sorted({e for m in members for e in m.emotions})),
            source_group_ids=tuple(g for m in members for g in m.source_group_ids or (m.group_id,)),
        )
        sort_key[label] = min(sort_key[g] for g in group)
        for g in group:
            result.pop(g)
            merged_already.add(g)
        result[label] = merged

    split = page.get("split", {})
    for gid in sorted(split):
        parts = [list(p) for p in split[gid]]
        unit = result.get(gid)
        if unit is None:
            problem("split", "unknown_group", f"{gid}: grupo inexistente", [gid])
            continue
        flat = [r for p in parts for r in p]
        problems: list[tuple[str, str]] = []
        if any(not p for p in parts):
            problems.append(("empty_part", f"{gid}: parte vazia"))
        repeated = sorted({r for r in flat if flat.count(r) > 1})
        if repeated:
            problems.append(("duplicate_region", f"{gid}: regiões repetidas {repeated}"))
        unknown = sorted(set(flat) - set(unit.region_ids))
        if unknown:
            problems.append(("unknown_region", f"{gid}: regiões fora do grupo {unknown}"))
        absent = sorted(set(unit.region_ids) - set(flat))
        if absent:
            problems.append(("missing_region", f"{gid}: regiões não atribuídas {absent}"))
        if not problems and stale([gid]):
            problems.append(("stale", f"{gid}: o grupo mudou desde a correção"))
        if not problems and len(unit.regions) != len(unit.region_ids):
            problems.append(("no_geometry", f"{gid}: regiões sem geometria"))
        if problems:
            for kind, detail in problems:
                problem("split", kind, detail, [gid])
            continue
        refs = {r.id: r for r in unit.regions}
        position = {r: i for i, r in enumerate(unit.region_ids)}
        base_key = sort_key.pop(gid)
        result.pop(gid)
        for index, part in enumerate(parts, start=1):
            ordered = sorted(part, key=lambda r: position[r])
            part_regions = tuple(refs[r] for r in ordered)
            part_id = f"{gid}.{index}"
            result[part_id] = replace(
                unit,
                id=f"{unit.page_id}/{part_id}",
                group_id=part_id,
                region_ids=tuple(ordered),
                regions=part_regions,
                bbox=union_bbox([r.bbox for r in part_regions]),
                text=" ".join(r.text for r in part_regions if r.text),
                reading_order=unit.reading_order,
            )
            sort_key[part_id] = (base_key[0], base_key[1], index)

    # Balões criados à mão: entram na ordem de leitura pela posição vertical.
    pid = page_id or (units[0].page_id if units else "")
    chapter = chapter_id or (units[0].chapter_id if units else "")
    for item in page.get("add", []):
        mid = str(item["id"])
        if mid in result or not pid:
            problem("add", "invalid_add", f"{mid}: identificador já existe ou página sem id", [])
            continue
        unit = added_unit(item, pid, chapter, language)
        top = unit.bbox["y"] + unit.bbox["height"] / 2
        above = [k for g, k in sort_key.items() if g in result
                 and result[g].bbox["y"] + result[g].bbox["height"] / 2 <= top]  # fmt: skip
        base = max(above) if above else (-1, -1, 0)
        result[mid] = unit
        sort_key[mid] = (base[0], base[1], base[2] + 1)
    ordered_units = sorted(result.values(), key=lambda u: (sort_key[u.group_id], u.group_id))
    order = list(page.get("order", []))
    if order:
        repeated = sorted({g for g in order if order.count(g) > 1})
        unknown = [g for g in order if g not in result]
        if repeated:
            problem("order", "duplicate_order", f"grupos repetidos {repeated}", order)
        elif unknown:
            problem("order", "unknown_group", f"grupos inexistentes {unknown}", order)
        else:
            rest = [u for u in ordered_units if u.group_id not in order]
            ordered_units = [result[g] for g in order] + rest

    final = [replace(u, reading_order=i) for i, u in enumerate(ordered_units)]
    invalid: set[str] = set()
    if page_size is not None:
        for unit in final:
            bad = geometry_problems(unit, *page_size)
            if bad:
                invalid.add(unit.group_id)
                issues.append(
                    StructureIssue("geometry", "invalid_geometry", "; ".join(bad), (unit.group_id,))
                )
                flags.setdefault(unit.group_id, []).append("geometria inválida: " + "; ".join(bad))
    return StructureResult(
        final,
        tuple(issues),
        {k: tuple(dict.fromkeys(v)) for k, v in flags.items()},
        frozenset(invalid),
    )


@dataclass(frozen=True, slots=True)
class AppliedReview:
    overrides: dict[str, UnitOverride]
    orphans: tuple[str, ...]  # correções preservadas mas não aplicadas
    retranslate: tuple[str, ...]


def overrides_for(units: Sequence[SourceUnit], review: ReviewFile) -> AppliedReview:
    """Converte as correções em ``UnitOverride`` só quando o texto de origem confere."""
    overrides: dict[str, UnitOverride] = {}
    orphans: list[str] = []
    retranslate: list[str] = []
    present = {u.id: u for u in units}
    page_ids = {u.page_id for u in units}
    for key, raw in review.units.items():
        if key.split("/")[0] not in page_ids:
            continue
        unit = present.get(key)
        expected = raw.get("expected_source")
        if unit is None or (expected is not None and expected.strip() != unit.text.strip()):
            orphans.append(key)
            if unit is not None:
                overrides[key] = UnitOverride(
                    needs_review=True, note="correção manual órfã: o texto OCR mudou"
                )
            continue
        if raw.get("retranslate"):
            retranslate.append(key)
        final = raw.get("final_translation")
        approved = bool(raw.get("approved")) and not raw.get("retranslate")
        stale = ""
        view = {"source_text": unit.text}
        if final and translation_state(raw, view) == "obsolete":
            stale = "tradução revisada corresponde a uma origem anterior (obsoleta)"
            approved = False
        elif approved and approval_state(raw, view) == "invalidated":
            stale = "aprovação invalidada: o conteúdo mudou depois da aprovação"
            approved = False
        overrides[key] = UnitOverride(
            source_text=raw.get("source_text"),
            source_language=raw.get("source_language"),
            final_translation=None if raw.get("retranslate") else final,
            approved=approved,
            needs_review=bool(raw.get("needs_review")),
            note=str(raw.get("note") or ""),
            retranslate=bool(raw.get("retranslate")),
            stale=stale,
            text_class=raw.get("text_class"),
            preserve=raw.get("preserve"),
            engine=raw.get("engine"),
        )
    return AppliedReview(overrides, tuple(sorted(orphans)), tuple(sorted(retranslate)))


def check_structure_command(
    units: Sequence[Mapping[str, Any]],
    action: str,
    groups: Sequence[str],
    parts: Sequence[Sequence[str]] = (),
) -> dict[str, str]:
    """Valida uma nova correção estrutural contra as unidades atuais da página.

    Devolve a ``basis`` (impressão digital dos grupos citados) a gravar junto da
    correção. Recusa (``TranslationInputError``) grupos ou regiões inexistentes,
    repetições, partes vazias e divisões que não cobrem todas as regiões.
    """
    by_id = {str(u.get("group_id")): u for u in units}
    repeated = sorted({g for g in groups if list(groups).count(g) > 1})
    if repeated:
        raise TranslationInputError(f"{action}: grupos repetidos {repeated}")
    unknown = [g for g in groups if g not in by_id]
    if unknown:
        raise TranslationInputError(
            f"{action}: grupos inexistentes {unknown} (atuais: {sorted(by_id)})"
        )
    if action == "merge" and len(groups) < 2:
        raise TranslationInputError("merge: informe 2 ou mais grupos")
    if action == "split":
        if len(parts) < 2 or any(not p or any(not r for r in p) for p in parts):
            raise TranslationInputError("split: informe 2 ou mais partes, sem partes vazias")
        unit = by_id[groups[0]]
        regions = [str(r) for r in unit.get("region_ids") or []]
        flat = [r for p in parts for r in p]
        if sorted(flat) != sorted(regions) or len(set(flat)) != len(flat):
            raise TranslationInputError(
                f"split: as partes devem conter cada região do grupo exatamente uma vez "
                f"(regiões: {regions})"
            )
    basis: dict[str, str] = {}
    if action in ("merge", "split"):
        for gid in groups:
            mark = dict_fingerprint(by_id[gid])
            if mark is not None:
                basis[gid] = mark
    return basis


# ------------------------------------------------------------ versões e histórico


def unit_revision(review: ReviewFile, unit_id: str) -> int:
    return int((review.units.get(unit_id) or {}).get("revision", 0))


def content_of(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Conteúdo de uma correção, sem os metadados de edição."""
    return {k: v for k, v in (raw or {}).items() if k not in EDIT_METADATA}


def stamp_unit(
    review: ReviewFile, unit_id: str, before: Mapping[str, Any] | None, action: str
) -> dict[str, Any] | None:
    """Registra uma edição: guarda a versão anterior no histórico e avança a revisão.

    ``before`` é a correção como estava antes da edição (``None`` se não havia).
    A remoção de uma correção também vira versão, para nada se perder.
    """
    from datetime import UTC, datetime

    previous = dict(before or {})
    revision = int(previous.get("revision", 0))
    history = list(previous.get("history") or [])
    old = content_of(previous)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    current = review.units.get(unit_id)
    if current is not None and content_of(current) == old:
        return current  # nada mudou: nenhuma versão nova
    history.append({"revision": revision, "at": previous.get("updated_at"),
                    "action": action, "state": old})  # fmt: skip
    if current is None:
        # Remoção: a correção fica vazia, mas o histórico e a revisão permanecem.
        current = {}
        review.units[unit_id] = current
    current.update(revision=revision + 1, updated_at=now, history=history[-MAX_HISTORY:])
    return current


# ------------------------------------------- vínculo da tradução e da aprovação (004-B §6.1)
#
# Uma tradução revisada guarda ``translation_source``: a origem para a qual foi
# escrita. Uma aprovação guarda ``approved_basis``: a impressão digital de origem
# e tradução aprovadas. Se a origem mudar (correção do OCR) ou o texto aprovado
# mudar, a tradução fica **obsoleta** e a aprovação **invalidada**. Nenhuma das
# duas é aplicada às cegas: a unidade volta para revisão. Correções antigas, sem
# esses campos, continuam valendo como antes (compatibilidade).

TRANSLATION_STATES = ("current", "obsolete", "pending_refresh", "none")
APPROVAL_STATES = ("valid", "invalidated", "legacy", "none")


def approval_basis(source: str, translation: str) -> str:
    payload = json.dumps([source.strip(), translation.strip()], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def applied_source(unit: Mapping[str, Any]) -> str:
    """Origem usada na última tradução da unidade (``translation.json``)."""
    return str(unit.get("source_text_corrected") or unit.get("source_text") or "")


def effective_source(raw: Mapping[str, Any] | None, unit: Mapping[str, Any]) -> str:
    """Origem que vale agora: a corrigida em ``review.json`` ou o OCR."""
    return str((raw or {}).get("source_text") or unit.get("source_text") or "")


def translation_state(raw: Mapping[str, Any] | None, unit: Mapping[str, Any]) -> str:
    """``current``, ``obsolete`` (feita para outra origem), ``pending_refresh``
    (correção ainda não aplicada pelo motor) ou ``none``."""
    raw = raw or {}
    now = effective_source(raw, unit).strip()
    final = raw.get("final_translation")
    if final:
        basis = raw.get("translation_source")
        return "current" if basis is None or basis.strip() == now else "obsolete"
    if raw.get("retranslate"):
        return "pending_refresh"
    machine = unit.get("final_translation") or unit.get("styled_translation")
    if not machine:
        return "none"
    return "current" if applied_source(unit).strip() == now else "obsolete"


def approval_state(raw: Mapping[str, Any] | None, unit: Mapping[str, Any]) -> str:
    raw = raw or {}
    if not raw.get("approved"):
        return "none"
    basis = raw.get("approved_basis")
    if basis is None:
        return "legacy"  # aprovação anterior ao 004-B: vale como antes
    final = str(raw.get("final_translation") or "")
    current = approval_basis(effective_source(raw, unit), final)
    return (
        "valid"
        if basis == current and translation_state(raw, unit) == "current"
        else ("invalidated")
    )


def record_translation(
    cur: dict[str, Any], unit: Mapping[str, Any], text: str, *, approve: bool
) -> None:
    """Grava uma tradução escrita por uma pessoa para a origem atual."""
    source = effective_source(cur, unit)
    cur["final_translation"] = text
    cur["translation_source"] = source
    cur.pop("retranslate", None)
    cur.pop("needs_review", None)
    if approve:
        cur.update(approved=True, approved_basis=approval_basis(source, text))
    else:
        cur.pop("approved", None)
        cur.pop("approved_basis", None)


def approve_current(cur: dict[str, Any], unit: Mapping[str, Any], where: str) -> None:
    """Aprova a tradução atual. Recusa tradução obsoleta (feita para outra origem)."""
    if cur.get("final_translation"):
        text = str(cur["final_translation"])
    else:
        text = str(unit.get("final_translation") or unit.get("styled_translation") or "")
    if not text:
        raise TranslationInputError(f"{where}: não há tradução para aprovar")
    if translation_state(cur, unit) != "current":
        raise TranslationInputError(
            f"{where}: a tradução corresponde a uma origem anterior (obsoleta). Escreva "
            "a nova tradução (edit_translation / review set --translation) ou execute "
            "refresh/resume antes de aprovar"
        )
    record_translation(cur, unit, text, approve=True)
