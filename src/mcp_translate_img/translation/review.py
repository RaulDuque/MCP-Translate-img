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
          "approved": true,                                (exige final_translation)
          "needs_review": true,                            (marcar para revisão)
          "retranslate": true,                             (pedir nova tradução automática)
          "note": "..."
        }
      },
      "pages": {
        "<page_id>": {
          "merge": [["g001", "g002"]],            unir grupos do mesmo balão
          "split": {"g003": [["r004"], ["r005"]]}, dividir um grupo por regiões
          "order": ["g002", "g001"]                nova ordem de leitura
        }
      }
    }

Segurança das correções: cada correção guarda ``expected_source`` (o texto OCR
da unidade no momento da revisão). Se a página for reanalisada e o texto mudar,
a correção **não** é aplicada às cegas: fica preservada no arquivo, a unidade é
marcada para revisão e o relatório lista a correção como órfã.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from mcp_translate_img.errors import TranslationInputError
from mcp_translate_img.models import normalize_language_tag
from mcp_translate_img.safe_output import atomic_replace_file, path_kind
from mcp_translate_img.translation.analysis_input import SourceUnit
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
    "needs_review",
    "retranslate",
    "note",
}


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
        import hashlib

        payload = {
            "units": {k: v for k, v in sorted(self.units.items()) if k.startswith(page_id + "/")},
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
    for name in ("expected_source", "source_text", "final_translation", "note"):
        value = raw.get(name)
        if value is not None and (not isinstance(value, str) or len(value) > 4000):
            raise TranslationInputError(f"{where}.{name}: texto de até 4000 caracteres")
    for name in ("approved", "needs_review", "retranslate"):
        if name in raw and not isinstance(raw[name], bool):
            raise TranslationInputError(f"{where}.{name}: true/false")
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
    if not isinstance(raw, dict) or set(raw) - {"merge", "split", "order"}:
        raise TranslationInputError(f"{where}: use apenas merge, split e order")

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
    return dict(raw)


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

    atomic_replace_file(path, write)


# ------------------------------------------------------------ aplicação às unidades


def apply_structure(units: Sequence[SourceUnit], page: Mapping[str, Any]) -> list[SourceUnit]:
    """Aplica uniões, divisões e nova ordem de leitura aos grupos de uma página.

    Referências a grupos/regiões inexistentes são ignoradas (e a página deve ser
    revista): a estrutura antiga pode não corresponder a uma reanálise nova.
    """
    by_id = {u.group_id: u for u in units}
    result: dict[str, SourceUnit] = dict(by_id)
    for group in page.get("merge", []):
        members = [by_id[g] for g in group if g in result and g in by_id]
        if len(members) != len(group):
            continue
        first = members[0]
        xs = [m.bbox["x"] for m in members]
        ys = [m.bbox["y"] for m in members]
        x2 = [m.bbox["x"] + m.bbox["width"] for m in members]
        y2 = [m.bbox["y"] + m.bbox["height"] for m in members]
        merged_id = "+".join(group)
        merged = replace(
            first,
            id=f"{first.page_id}/{merged_id}",
            group_id=merged_id,
            region_ids=tuple(r for m in members for r in m.region_ids),
            bbox={"x": min(xs), "y": min(ys), "width": max(x2) - min(xs),
                  "height": max(y2) - min(ys)},
            text=" ".join(m.text for m in members),
            reading_order=min(m.reading_order for m in members),
        )  # fmt: skip
        for g in group:
            result.pop(g, None)
        result[merged_id] = merged
    for gid, parts in page.get("split", {}).items():
        unit = result.get(gid)
        if unit is None or sorted(r for p in parts for r in p) != sorted(unit.region_ids):
            continue
        result.pop(gid)
        for index, part in enumerate(parts, start=1):
            part_id = f"{gid}.{index}"
            result[part_id] = replace(
                unit,
                id=f"{unit.page_id}/{part_id}",
                group_id=part_id,
                region_ids=tuple(part),
                text="",  # o texto de cada parte precisa ser informado na revisão
                reading_order=unit.reading_order,
            )
    ordered = sorted(result.values(), key=lambda u: (u.reading_order, u.group_id))
    order = [g for g in page.get("order", []) if g in result]
    if order:
        rest = [u for u in ordered if u.group_id not in order]
        ordered = [result[g] for g in order] + rest
    return [replace(u, reading_order=i) for i, u in enumerate(ordered)]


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
        overrides[key] = UnitOverride(
            source_text=raw.get("source_text"),
            source_language=raw.get("source_language"),
            final_translation=None if raw.get("retranslate") else final,
            approved=bool(raw.get("approved")) and not raw.get("retranslate"),
            needs_review=bool(raw.get("needs_review")),
            note=str(raw.get("note") or ""),
            retranslate=bool(raw.get("retranslate")),
        )
    return AppliedReview(overrides, tuple(sorted(orphans)), tuple(sorted(retranslate)))
