"""Operações de alto nível sobre arquivos: traduzir um ``analysis.json``,
validar uma tradução e exportar resultados em ZIP.

``translate_analysis`` grava na pasta de saída, de forma **transacional** (mesmo
mecanismo da análise da Fase 2): o resultado anterior só é substituído quando o
novo está completo, e uma interrupção é recuperada na próxima execução.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import re
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from mcp_translate_img import safe_output
from mcp_translate_img.config import AppConfig, load_style
from mcp_translate_img.errors import (
    AnalysisOutputExistsError,
    OutputSafetyError,
    TranslationInputError,
)
from mcp_translate_img.models import normalize_language_tag
from mcp_translate_img.translation import export as exporter
from mcp_translate_img.translation.analysis_input import load_analysis
from mcp_translate_img.translation.base import TranslationProvider
from mcp_translate_img.translation.engine import UNIT_STATUSES, TranslationSettings, translate_units
from mcp_translate_img.translation.glossary import GlossaryLayer, load_glossary_file, merge_layers
from mcp_translate_img.translation.project import TRANSLATION_SCHEMA, TRANSLATION_VERSION

logger = logging.getLogger(__name__)

TRANSLATION_FILE = "translation.json"
OUTPUT_FILES = (TRANSLATION_FILE, "translation.txt", "translation.script.txt", "review-report.md")


def is_managed(rel: str) -> bool:
    return rel in OUTPUT_FILES


def translate_analysis(
    analysis_path: str | Path,
    *,
    output: str | Path,
    target_language: str,
    source_language: str | None = None,
    provider: TranslationProvider | str = "argos",
    style: str | None = None,
    glossaries: tuple[Path, ...] = (),
    overwrite: bool = False,
    config: AppConfig | None = None,
    accept_unverified_license: bool = False,
) -> dict[str, Any]:
    """Traduz todas as páginas de um ``analysis.json`` e grava ``translation.json``.

    ``glossaries`` em ordem crescente de precedência (global → obra).
    """
    config = config or AppConfig()
    target = normalize_language_tag(target_language)
    source = normalize_language_tag(source_language) if source_language else None
    analysis = load_analysis(Path(analysis_path))
    profile = load_style(style, target, config) if style and style != "neutral" else None
    layers: list[GlossaryLayer] = [
        load_glossary_file(path, "global" if i == 0 and len(glossaries) > 1 else "work")
        for i, path in enumerate(glossaries)
    ]
    glossary = merge_layers(layers, source_language=source, target_language=target)
    if isinstance(provider, str):
        from mcp_translate_img.translation import make_provider

        provider = make_provider(
            provider,
            models_dir=config.models_dir,
            accept_unverified_license=accept_unverified_license,
        )

    out_dir = Path(output)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_output.require_real_dir(out_dir, "pasta de saída")
    with safe_output.OutputLock(out_dir):
        safe_output.raise_if_blocked(safe_output.recover(out_dir, is_managed))
        old = [name for name in OUTPUT_FILES if safe_output.path_kind(out_dir / name) != "missing"]
        for name in old:
            if safe_output.path_kind(out_dir / name) != "file":
                raise OutputSafetyError(f"{out_dir / name} não é arquivo comum")
        if old and not overwrite:
            raise AnalysisOutputExistsError(
                f"{out_dir} já contém resultados de tradução; use --overwrite para substituir"
            )
        settings = TranslationSettings(
            target_language=target,
            source_language=source,
            style=profile,
            glossary=glossary,
            min_language_confidence=config.language_min_confidence,
        )
        units = [u for page in analysis.pages for u in page.units]
        results = translate_units(units, provider, settings)
        unit_dicts = [r.to_dict() for r in results]
        pages: list[dict[str, Any]] = []
        for page in analysis.pages:
            page_units = [u for u in unit_dicts if u["page_id"] == page.page_id]
            pages.append({"id": page.page_id, "path": page.path, "chapter": page.chapter_id,
                          "sha256": page.sha256, "units": page_units})  # fmt: skip
        data = {
            "schema": TRANSLATION_SCHEMA,
            "schema_version": TRANSLATION_VERSION,
            "created_at": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
            "source": {
                "analysis_sha256": analysis.sha256,
                "failed_pages": list(analysis.failed_pages),
            },
            "settings": settings.describe(),
            "provider": provider.describe(),
            "pages": pages,
            "summary": _summary(unit_dicts),
        }
        staging = safe_output.create_staging(out_dir)
        try:
            files = {
                TRANSLATION_FILE: json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                "translation.txt": "\n".join(
                    f"=== {p['path']} ===\n\n{exporter.plain_text(p['units'])}" for p in pages
                ),
                "review-report.md": exporter.review_report(pages, Path(analysis_path).name),
            }
            script = [exporter.script_text(p["units"], profile) for p in pages]
            if profile is not None and all(s is not None for s in script):
                files["translation.script.txt"] = "\n\n".join(
                    f"=== {p['path']} ===\n{s}" for p, s in zip(pages, script, strict=True)
                )
            for name, text in files.items():
                safe_output.write_new_file(staging / name, text.encode("utf-8"))
            safe_output.commit(
                out_dir, staging, old=old, new=list(files), primary=TRANSLATION_FILE,
                managed=is_managed,
            )  # fmt: skip
        finally:
            safe_output.discard_staging(staging, is_managed)
    return data


def path_inside(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True


def _summary(units: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {"units": len(units), "needs_review": 0, "by_status": {}}
    for unit in units:
        summary["by_status"][unit["status"]] = summary["by_status"].get(unit["status"], 0) + 1
        summary["needs_review"] += int(bool(unit["needs_review"]))
    return summary


# ------------------------------------------------------------------ validação

_REQUIRED_UNIT_FIELDS = {
    "id": str,
    "page_id": str,
    "region_ids": list,
    "source_text": str,
    "status": str,
    "needs_review": bool,
    "review_reasons": list,
}


def validate_translation(path: str | Path) -> dict[str, Any]:
    """Confere um ``translation.json`` (de ``translate`` ou de uma página de projeto).

    Devolve ``{"valid": bool, "problems": [...], "stats": {...}}``; não altera nada.
    """
    file = Path(path)
    if safe_output.path_kind(file) != "file":
        raise TranslationInputError(f"{file} não é arquivo comum")
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TranslationInputError(f"{file} não é JSON válido: {exc}") from exc
    problems: list[str] = []
    if not isinstance(data, dict) or data.get("schema") != TRANSLATION_SCHEMA:
        return {"valid": False, "problems": ["esquema desconhecido"], "stats": {}}
    if str(data.get("schema_version", "")).split(".")[0] != "1":
        problems.append(f"versão não suportada: {data.get('schema_version')!r}")
    units: list[Any] = list(data.get("units") or [])
    for page in data.get("pages") or []:
        units.extend(page.get("units") or [])
    ids: set[str] = set()
    stats = {"units": 0, "needs_review": 0, "approved": 0, "untranslated": 0,
             "glossary_violations": 0}  # fmt: skip
    for index, unit in enumerate(units):
        where = f"unidade {index}"
        if not isinstance(unit, dict):
            problems.append(f"{where}: objeto esperado")
            continue
        for name, kind in _REQUIRED_UNIT_FIELDS.items():
            if not isinstance(unit.get(name), kind):
                problems.append(f"{where}: campo {name!r} ausente ou inválido")
        uid = str(unit.get("id"))
        if uid in ids:
            problems.append(f"{where}: id repetido {uid!r}")
        ids.add(uid)
        status = unit.get("status")
        if status not in UNIT_STATUSES:
            problems.append(f"{where}: status inválido {status!r}")
        if status == "approved" and not unit.get("final_translation"):
            problems.append(f"{where}: aprovada sem final_translation")
        text = unit.get("final_translation") or unit.get("styled_translation")
        if status in ("translated", "approved", "reviewed") and not text:
            problems.append(f"{where}: status {status} sem texto traduzido")
        if text and re.search(r"ZXQ\d+", str(text)):
            problems.append(f"{where}: marcador de glossário não restaurado")
        stats["units"] += 1
        stats["needs_review"] += int(bool(unit.get("needs_review")))
        stats["approved"] += int(status == "approved")
        stats["untranslated"] += int(not text and status != "skipped")
        stats["glossary_violations"] += len(unit.get("glossary_violations") or [])
    return {"valid": not problems, "problems": problems, "stats": stats}


# ------------------------------------------------------------------- exportação


def export_translation(project_dir: str | Path, zip_path: str | Path) -> dict[str, Any]:
    """Empacota os resultados **textuais** de um projeto num ZIP novo.

    Inclui ``project.json``, ``pages/*.translation.json``, ``exports/`` e
    ``review.json``. Não inclui imagens, memória de tradução nem arquivos locais.
    """
    from mcp_translate_img.translation.project import LOCK_WAIT_SECONDS

    root = Path(project_dir)
    target = Path(zip_path)
    safe_output.require_real_dir(root, "projeto")
    if safe_output.path_kind(root / "project.json") != "file":
        raise TranslationInputError(f"{root} não contém um projeto")
    if safe_output.path_kind(target) != "missing":
        raise TranslationInputError(f"{target} já existe; nada foi alterado")
    if path_inside(target.resolve(), root.resolve()):
        raise TranslationInputError("o ZIP não pode ser gravado dentro do projeto")
    # Sob a trava: nenhuma execução altera o projeto durante a leitura (instantâneo coerente).
    with safe_output.OutputLock(root, timeout=LOCK_WAIT_SECONDS):
        return _export_locked(root, target)


def _export_locked(root: Path, target: Path) -> dict[str, Any]:
    names: list[str] = []
    for top in ("project.json", "review.json"):
        if safe_output.path_kind(root / top) == "file":
            names.append(top)
    for folder, pattern in (("pages", "*.translation.json"), ("exports", "*")):
        base = root / folder
        if safe_output.path_kind(base) != "dir":
            continue
        for file in sorted(base.rglob(pattern)):
            rel = PurePosixPath(file.relative_to(root).as_posix())
            if safe_output.path_kind(file) == "file":
                names.append(str(rel))
            elif safe_output.path_kind(file) == "link":
                raise TranslationInputError(f"link dentro do projeto: {file}")
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as zf:
        for name in names:
            zf.write(root / name, name)
    return {"zip": str(target), "files": len(names)}
