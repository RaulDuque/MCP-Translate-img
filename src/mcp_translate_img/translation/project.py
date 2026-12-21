"""Projetos de tradução: obras inteiras, retomada e processamento incremental.

Estrutura da pasta de saída (os originais nunca são alterados)::

    <saída>/
      project.json                     manifesto versionado (sem caminhos absolutos)
      review.json                      correções manuais (opcional; nunca apagado)
      translation-memory.sqlite        memória local (opcional)
      pages/<caminho original>.analysis.json
      pages/<caminho original>.translation.json
      exports/<capítulo>/<página>.txt, capitulo.txt, capitulo.script.txt
      exports/review-report.md
      .mcp-translate-img.lock          trava contra execução concorrente
      .mcp-translate-img-local.json    dica local do caminho da entrada (não versionada)

Cada página tem um identificador estável derivado do seu caminho relativo e
chaves de validade:

* ``analysis_key``: SHA-256 da imagem + motor/modelos OCR + configurações;
* ``translation_key``: análise + provedor/modelos da rota + idiomas + perfil
  de estilo (conteúdo) + glossário (conteúdo) + correções manuais da página.

Na retomada, uma página só é reaproveitada se a chave atual for igual à
gravada; caso contrário é refeita. Nada obsoleto é reutilizado em silêncio.
O manifesto é regravado (troca atômica) após cada página: uma interrupção
perde no máximo a página em andamento.
"""

from __future__ import annotations

import datetime as _dt
import fnmatch
import hashlib
import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

from mcp_translate_img.analysis import ANALYSIS_SCHEMA, SCHEMA_VERSION
from mcp_translate_img.config import AppConfig, StyleProfile, load_style
from mcp_translate_img.errors import (
    InputValidationError,
    OutputSafetyError,
    TranslationInputError,
)
from mcp_translate_img.ingestion.ingest import IngestedImage, ingest, natural_key
from mcp_translate_img.layout import GROUPING_METHOD
from mcp_translate_img.models import normalize_language_tag
from mcp_translate_img.safe_output import (
    OutputLock,
    atomic_replace_file,
    path_kind,
    raise_if_blocked,
    recover,
)
from mcp_translate_img.translation import export as exporter
from mcp_translate_img.translation.analysis_input import parse_analysis
from mcp_translate_img.translation.base import TranslationProvider
from mcp_translate_img.translation.engine import TranslationSettings, translate_units
from mcp_translate_img.translation.glossary import (
    Glossary,
    GlossaryLayer,
    load_glossary_file,
    merge_layers,
)
from mcp_translate_img.translation.memory import TranslationMemory
from mcp_translate_img.translation.review import (
    REVIEW_FILE,
    ReviewFile,
    apply_structure,
    load_review,
    overrides_for,
)
from mcp_translate_img.validation import inspect_input, validate_output

logger = logging.getLogger(__name__)

PROJECT_SCHEMA = "mcp-translate-img/project"
PROJECT_VERSION = "1.0"
TRANSLATION_SCHEMA = "mcp-translate-img/translation"
TRANSLATION_VERSION = "1.0"
ENGINE_VERSION = "phase3-1"  # muda quando a lógica de tradução muda (invalida o cache)
PROJECT_FILE = "project.json"
LOCAL_FILE = ".mcp-translate-img-local.json"
MEMORY_FILE = "translation-memory.sqlite"
PAGE_STATES = (
    "pending",
    "analyzing",
    "analyzed",
    "translating",
    "translated",
    "needs_review",
    "failed",
    "missing",  # página registrada que não existe mais na entrada (resultados preservados)
)
#: Reservados para a Fase 4 (não usados nesta versão).
FUTURE_PAGE_STATES = ("cleaning", "cleaned", "rendering", "rendered")
_MANAGED_TOP = {"pages", "exports", PROJECT_FILE, REVIEW_FILE, MEMORY_FILE, LOCAL_FILE}


def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")


def _digest(data: Any) -> str:
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def page_id_for(path: str) -> str:
    """Identificador estável de página: depende só do caminho relativo."""
    return "p" + hashlib.sha256(path.encode("utf-8")).hexdigest()[:12]


def chapter_for(path: str, depth: int | None) -> str:
    """Capítulo de uma página.

    ``depth=None``: a pasta que contém a página (padrão).
    ``depth=0``: obra sem capítulos (tudo em ``"."``).
    ``depth=N``: os N primeiros níveis de pasta (ex.: ``Volume/Capítulo``).
    """
    parents = PurePosixPath(path).parent.parts
    if depth is None:
        return "/".join(parents) or "."
    return "/".join(parents[:depth]) or "."


@dataclass(frozen=True)
class ProjectOptions:
    target_language: str
    source_language: str | None = None
    provider: str = "argos"
    style_id: str | None = None
    global_glossary: Path | None = None
    work_glossary: Path | None = None
    ocr_profile: str = "multi"
    reading_direction: str | None = None
    chapter_depth: int | None = None
    chapters: tuple[str, ...] = ()  # padrões fnmatch de capítulos
    pages: tuple[str, ...] = ()  # padrões fnmatch de caminhos de página
    use_memory: bool = True
    memory_path: Path | None = None
    retry_failed: bool = True
    force: tuple[str, ...] = ()  # padrões de páginas a refazer mesmo válidas
    work_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "target_language", normalize_language_tag(self.target_language))
        if self.source_language:
            object.__setattr__(
                self, "source_language", normalize_language_tag(self.source_language)
            )

    def to_manifest(self) -> dict[str, Any]:
        """Configuração gravada no manifesto (caminhos só pelo nome, nunca absolutos)."""
        return {
            "target_language": self.target_language,
            "source_language": self.source_language,
            "provider": self.provider,
            "style_id": self.style_id,
            "global_glossary": self.global_glossary.name if self.global_glossary else None,
            "work_glossary": self.work_glossary.name if self.work_glossary else None,
            "ocr_profile": self.ocr_profile,
            "reading_direction": self.reading_direction,
            "chapter_depth": self.chapter_depth,
            "chapters": list(self.chapters),
            "pages": list(self.pages),
            "use_memory": self.use_memory,
            "memory": "project" if self.memory_path is None else "external",
        }


@dataclass
class ProjectReport:
    output: Path
    processed: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    needs_review_units: int = 0
    units: int = 0
    seconds: float = 0.0
    page_seconds: dict[str, float] = field(default_factory=dict)
    interrupted: bool = False
    dry_run: bool = False
    plan: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "output": str(self.output),
            "processed": self.processed,
            "reused": self.reused,
            "failed": self.failed,
            "missing": self.missing,
            "units": self.units,
            "needs_review_units": self.needs_review_units,
            "seconds": round(self.seconds, 3),
            "interrupted": self.interrupted,
            "dry_run": self.dry_run,
            "plan": self.plan,
        }


# ---------------------------------------------------------------- arquivos


def _safe_dir(root: Path, rel: PurePosixPath) -> Path:
    """Cria (se preciso) subpastas reais sob ``root``; recusa links e arquivos no caminho."""
    current = root
    for part in rel.parts:
        current = current / part
        kind = path_kind(current)
        if kind == "missing":
            current.mkdir()
        elif kind != "dir":
            raise OutputSafetyError(f"{current} existe e não é pasta comum; nada foi gravado")
    return current


def _write_json(root: Path, rel: str, data: Any) -> None:
    _write_text(root, rel, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _write_text(root: Path, rel: str, text: str) -> None:
    rel_path = PurePosixPath(rel)
    folder = _safe_dir(root, rel_path.parent)
    target = folder / rel_path.name
    if path_kind(target) not in ("missing", "file"):
        raise OutputSafetyError(f"{target} não é arquivo comum; nada foi gravado")
    payload = text.encode("utf-8")

    def write(out: Any) -> None:
        out.write(payload)

    atomic_replace_file(target, write)


def _read_json(path: Path) -> dict[str, Any] | None:
    if path_kind(path) != "file":
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_manifest(out_dir: Path) -> dict[str, Any] | None:
    data = _read_json(out_dir / PROJECT_FILE)
    if data is None:
        return None
    if (
        data.get("schema") != PROJECT_SCHEMA
        or str(data.get("schema_version", "")).split(".")[0] != PROJECT_VERSION.split(".")[0]
    ):
        raise TranslationInputError(f"{out_dir / PROJECT_FILE} não é um manifesto compatível")
    return data


def _check_output_dir(out_dir: Path) -> None:
    """A saída deve ser vazia, ou um projeto existente; nunca mistura com dados alheios."""
    if path_kind(out_dir) == "missing":
        return
    if path_kind(out_dir) != "dir":
        raise OutputSafetyError(f"{out_dir} não é pasta comum")
    if path_kind(out_dir / PROJECT_FILE) == "file":
        return
    foreign = [
        p.name
        for p in out_dir.iterdir()
        if p.name not in _MANAGED_TOP and not p.name.startswith(".mcp-translate-img")
    ]
    if foreign:
        raise OutputSafetyError(
            f"{out_dir} contém arquivos que não são de um projeto ({', '.join(sorted(foreign)[:5])}"
            "); escolha uma pasta vazia ou um projeto existente. Nada foi alterado"
        )


# ------------------------------------------------------------------- setup


@dataclass
class _Context:
    options: ProjectOptions
    config: AppConfig
    style: StyleProfile | None
    style_digest: str | None
    glossary: Glossary
    glossary_files: list[str]
    review: ReviewFile
    provider: TranslationProvider | None
    engine: Any
    detector: Any
    memory: TranslationMemory | None
    make_provider: Callable[[], TranslationProvider]
    make_ocr: Callable[[], tuple[Any, Any]]


def _load_glossary(options: ProjectOptions) -> tuple[Glossary, list[str]]:
    layers: list[GlossaryLayer] = []
    names = []
    if options.global_glossary:
        layers.append(load_glossary_file(options.global_glossary, "global"))
        names.append(options.global_glossary.name)
    if options.work_glossary:
        layers.append(load_glossary_file(options.work_glossary, "work"))
        names.append(options.work_glossary.name)
    glossary = merge_layers(
        layers, source_language=options.source_language, target_language=options.target_language
    )
    return glossary, names


def _style(options: ProjectOptions, config: AppConfig) -> tuple[StyleProfile | None, str | None]:
    if not options.style_id or options.style_id == "neutral":
        return None, None
    style = load_style(options.style_id, options.target_language, config)
    digest = (
        hashlib.sha256(style.source_path.read_bytes()).hexdigest()
        if style.source_path
        else _digest(style.to_dict())
    )
    return style, digest


def analysis_key(ctx: _Context, image_sha: str) -> str:
    ocr = ctx.engine.describe() if ctx.engine is not None else {"name": "não carregado"}
    detector = ctx.detector.describe() if ctx.detector is not None else None
    return _digest(
        {
            "image": image_sha,
            "ocr": ocr,
            "detector": detector,
            "ocr_profile": ctx.options.ocr_profile,
            "source_language": ctx.options.source_language,
            "reading_direction": ctx.options.reading_direction or ctx.config.reading_direction,
            "scores": [ctx.config.ocr_min_score, ctx.config.review_score,
                       ctx.config.language_min_confidence],
            "analysis_schema": SCHEMA_VERSION,
            "grouping": GROUPING_METHOD,
        }
    )  # fmt: skip


def translation_key(ctx: _Context, analysis_sha: str, page_id: str, languages: set[str]) -> str:
    provider = ctx.provider
    assert provider is not None
    routes: dict[str, Any] = {}
    for language in sorted(languages):
        try:
            routes[language] = provider.describe_route(language, ctx.options.target_language)
        except Exception as exc:  # par indisponível também entra na chave
            routes[language] = f"indisponível: {exc}"
    return _digest(
        {
            "analysis": analysis_sha,
            "engine_version": ENGINE_VERSION,
            "provider": provider.describe(),
            "routes": routes,
            "target": ctx.options.target_language,
            "source": ctx.options.source_language,
            "style": ctx.style_digest,
            "glossary": ctx.glossary.sha256,
            "review": ctx.review.page_digest(page_id),
            "chapter_depth": ctx.options.chapter_depth,
        }
    )


# --------------------------------------------------------------- processamento


def _selected(path: str, chapter: str, options: ProjectOptions) -> bool:
    if options.chapters and not any(fnmatch.fnmatchcase(chapter, p) for p in options.chapters):
        return False
    return not options.pages or any(fnmatch.fnmatchcase(path, p) for p in options.pages)


def _analyze_page(ctx: _Context, item: IngestedImage) -> dict[str, Any]:
    from mcp_translate_img.analysis import _analyze_one  # reutiliza a Fase 2
    from mcp_translate_img.language.detect import manual_language

    manual = manual_language(ctx.options.source_language) if ctx.options.source_language else None
    single = replace(item, index=1, id="img-0001")
    entry, _ = _analyze_one(
        single,
        engine=ctx.engine,
        detector=None if manual else ctx.detector,
        manual=manual,
        direction=ctx.options.reading_direction or ctx.config.reading_direction,
        config=ctx.config,
        diagnostics_dir=None,
    )
    return {
        "schema": ANALYSIS_SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "created_at": _now(),
        "settings": {
            "source_language": ctx.options.source_language,
            "ocr_profile": ctx.options.ocr_profile,
            "grouping_method": GROUPING_METHOD,
            "grouping_note": "agrupamento heurístico de linhas; não é detecção de balões",
        },
        "engine": {"ocr": ctx.engine.describe()},
        "images": [entry],
        "errors": [],
    }


def _translate_page(
    ctx: _Context, analysis: dict[str, Any], page_id: str, path: str, chapter: str
) -> dict[str, Any]:
    parsed = parse_analysis(analysis, chapter_override={path: chapter})
    page = parsed.pages[0]
    units = [
        replace(u, id=f"{page_id}/{u.group_id}", page_id=page_id, chapter_id=chapter)
        for u in page.units
    ]
    units = apply_structure(units, ctx.review.pages.get(page_id, {}))
    applied = overrides_for(units, ctx.review)
    settings = TranslationSettings(
        target_language=ctx.options.target_language,
        source_language=ctx.options.source_language,
        style=ctx.style,
        glossary=ctx.glossary,
        min_language_confidence=ctx.config.language_min_confidence,
    )
    assert ctx.provider is not None
    results = translate_units(
        units, ctx.provider, settings, overrides=applied.overrides, memory=ctx.memory
    )
    if ctx.memory is not None:
        _sync_memory(ctx, results)
    unit_dicts = [r.to_dict() for r in results]
    return {
        "schema": TRANSLATION_SCHEMA,
        "schema_version": TRANSLATION_VERSION,
        "created_at": _now(),
        "page": {
            "id": page_id,
            "path": path,
            "chapter": chapter,
            "sha256": page.sha256,
            "width": page.width,
            "height": page.height,
            "analysis_review_reasons": list(page.review_reasons),
        },
        "settings": settings.describe(),
        "provider": ctx.provider.describe(),
        "units": unit_dicts,
        "orphans": list(applied.orphans),
        "summary": _unit_summary(unit_dicts),
    }


def _sync_memory(ctx: _Context, results: Sequence[Any]) -> None:
    assert ctx.memory is not None
    texts = [r.source_text_corrected or r.source_text for r in results]
    work = ctx.options.work_id or ""
    for index, result in enumerate(results):
        context = (
            texts[index - 1] if index else "",
            texts[index + 1] if index + 1 < len(texts) else "",
        )
        if result.status in ("approved", "reviewed") and result.final_translation:
            status = result.status
            translation = result.final_translation
        elif result.origin == "machine" and result.styled_translation:
            status, translation = "machine", result.styled_translation
        else:
            continue
        ctx.memory.record(
            source_text=texts[index],
            translation=translation,
            source=result.source_language,
            target=result.target_language,
            status=status,
            context=context,
            work_id=work,
            unit_id=result.unit.id,
        )


def _unit_summary(units: Sequence[dict[str, Any]]) -> dict[str, int]:
    summary = {"units": len(units), "needs_review": 0}
    for unit in units:
        summary[unit["status"]] = summary.get(unit["status"], 0) + 1
        summary["needs_review"] += int(bool(unit["needs_review"]))
    return summary


def _page_state(summary: dict[str, int]) -> str:
    return "needs_review" if summary.get("needs_review") else "translated"


# --------------------------------------------------------------------- API


def run_project(
    source: Path,
    output: Path,
    options: ProjectOptions,
    *,
    config: AppConfig | None = None,
    engine: Any = None,
    detector: Any = None,
    provider: TranslationProvider | None = None,
    dry_run: bool = False,
    progress: Callable[[str], None] | None = None,
) -> ProjectReport:
    """Processa (ou retoma) uma obra: imagem, pasta, ZIP ou pastas aninhadas.

    ``dry_run``: só valida a entrada e mostra o plano; não carrega modelos,
    não traduz e não grava nada.
    """
    config = config or AppConfig()
    say = progress or (lambda _m: None)
    started = time.perf_counter()
    info = inspect_input(source, config)
    out_dir = validate_output(info, output)
    _check_output_dir(out_dir)
    report = ProjectReport(output=out_dir, dry_run=dry_run)
    previous = load_manifest(out_dir) if path_kind(out_dir) == "dir" else None
    style, style_digest = _style(options, config)
    glossary, glossary_files = _load_glossary(options)
    review = load_review(out_dir / REVIEW_FILE) if path_kind(out_dir) == "dir" else ReviewFile()

    def make_provider() -> TranslationProvider:
        from mcp_translate_img.translation import make_provider as factory

        return provider or factory(options.provider, models_dir=config.models_dir)

    def make_ocr() -> tuple[Any, Any]:
        ocr_engine, ocr_detector = engine, detector
        if ocr_engine is None:
            from mcp_translate_img.ocr.models import resolve_models
            from mcp_translate_img.ocr.rapid import RapidOcrEngine

            ocr_engine = RapidOcrEngine(
                resolve_models(options.ocr_profile, config.models_dir),
                min_score=config.ocr_min_score,
                threads=config.ocr_threads or None,
            )
        if ocr_detector is None and not options.source_language:
            from mcp_translate_img.language.detect import LanguageDetector

            ocr_detector = LanguageDetector(min_confidence=config.language_min_confidence)
        return ocr_engine, ocr_detector

    if dry_run:
        with ingest(Path(source), config) as batch:
            for item in sorted(batch.images, key=lambda i: natural_key(i.name)):
                chapter = chapter_for(item.name, options.chapter_depth)
                if _selected(item.name, chapter, options):
                    report.plan.append({"page": item.name, "chapter": chapter,
                                        "id": page_id_for(item.name)})  # fmt: skip
        report.seconds = time.perf_counter() - started
        return report

    out_dir.mkdir(parents=True, exist_ok=True)
    with OutputLock(out_dir):
        raise_if_blocked(recover(out_dir, lambda _rel: False))
        manifest = previous or {
            "schema": PROJECT_SCHEMA,
            "schema_version": PROJECT_VERSION,
            "created_at": _now(),
            "pages": {},
            "history": [],
        }
        memory = None
        if options.use_memory:
            memory = TranslationMemory(options.memory_path or out_dir / MEMORY_FILE)
        ctx = _Context(
            options, config, style, style_digest, glossary, glossary_files, review,
            None, None, None, memory, make_provider, make_ocr,
        )  # fmt: skip
        try:
            _process(ctx, Path(source), out_dir, manifest, report, say)
        except KeyboardInterrupt:
            report.interrupted = True
            raise
        finally:
            report.seconds = time.perf_counter() - started
            _finalize_manifest(ctx, out_dir, manifest, info, report)
            if memory is not None:
                memory.close()
        _write_exports(ctx, out_dir, manifest)
        _write_text(out_dir, LOCAL_FILE, json.dumps({"input_hint": str(Path(source).resolve())}))
    return report


def _process(
    ctx: _Context,
    source: Path,
    out_dir: Path,
    manifest: dict[str, Any],
    report: ProjectReport,
    say: Callable[[str], None],
) -> None:
    pages: dict[str, Any] = manifest["pages"]
    seen: set[str] = set()
    with ingest(source, ctx.config) as batch:
        if batch.errors:
            for err in batch.errors:
                pid = page_id_for(err.name)
                seen.add(pid)
                pages[pid] = {**pages.get(pid, {}), "path": err.name, "state": "failed",
                              "errors": [f"ingestão: {err.error}"]}  # fmt: skip
                report.failed.append(err.name)
        items = sorted(batch.images, key=lambda i: natural_key(i.name))
        total = len(items)
        for number, item in enumerate(items, start=1):
            pid = page_id_for(item.name)
            chapter = chapter_for(item.name, ctx.options.chapter_depth)
            seen.add(pid)
            if not _selected(item.name, chapter, ctx.options):
                continue
            entry = pages.setdefault(pid, {"path": item.name, "state": "pending"})
            entry.update(path=item.name, chapter=chapter)
            started = time.perf_counter()
            try:
                action = _process_page(ctx, item, pid, chapter, entry, out_dir)
            except (KeyboardInterrupt, SystemExit):
                entry["state"] = "pending"
                _save_manifest(out_dir, manifest)
                raise
            except Exception as exc:
                logger.exception("falha na página %s", item.name)
                entry.update(state="failed", errors=[f"{type(exc).__name__}: {exc}"])
                report.failed.append(item.name)
                action = "failed"
            elapsed = time.perf_counter() - started
            report.page_seconds[item.name] = elapsed
            if action == "reused":
                report.reused.append(item.name)
            elif action != "failed":
                report.processed.append(item.name)
                entry["seconds"] = round(elapsed, 4)
            say(f"[{number}/{total}] {item.name}: {action} ({entry['state']})")
            _save_manifest(out_dir, manifest)
    for pid, entry in pages.items():
        if pid not in seen and entry.get("state") != "missing":
            entry["previous_state"] = entry.get("state")
            entry["state"] = "missing"
            report.missing.append(str(entry.get("path")))


def _matches_force(path: str, options: ProjectOptions) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in options.force)


def _process_page(
    ctx: _Context,
    item: IngestedImage,
    pid: str,
    chapter: str,
    entry: dict[str, Any],
    out_dir: Path,
) -> str:
    rel = f"pages/{item.name}"
    analysis_path = out_dir / f"{rel}.analysis.json"
    translation_path = out_dir / f"{rel}.translation.json"
    forced = _matches_force(item.name, ctx.options)
    if entry.get("state") == "failed" and not ctx.options.retry_failed and not forced:
        return "failed"
    if ctx.engine is None:
        # Carregado uma vez por execução: a descrição do motor/modelos entra na chave.
        ctx.engine, ctx.detector = ctx.make_ocr()

    # 1. Análise (OCR) — refeita se imagem, motor ou configuração mudaram.
    analysis = _read_json(analysis_path)
    a_key = analysis_key(ctx, item.sha256)
    if (
        forced
        or analysis is None
        or analysis.get("schema") != ANALYSIS_SCHEMA
        or entry.get("sha256") != item.sha256
        or entry.get("analysis_key") != a_key
    ):
        entry["state"] = "analyzing"
        analysis = _analyze_page(ctx, item)
        _write_json(out_dir, f"{rel}.analysis.json", analysis)
        entry.update(sha256=item.sha256, analysis_key=a_key, state="analyzed",
                     analysis_sha256=_digest(analysis["images"]))  # fmt: skip
        redo_translation = True
    else:
        redo_translation = False

    # 2. Tradução — refeita se a análise, o motor, o estilo, o glossário ou a revisão mudaram.
    if ctx.provider is None:
        ctx.provider = ctx.make_provider()
    languages = {
        str(g.get("language", {}).get("language") or "und") for g in analysis["images"][0]["groups"]
    }
    t_key = translation_key(ctx, entry["analysis_sha256"], pid, languages)
    if (
        not redo_translation
        and not forced
        and entry.get("translation_key") == t_key
        and _read_json(translation_path) is not None
        and entry.get("state") in ("translated", "needs_review")
    ):
        return "reused"
    entry["state"] = "translating"
    translation = _translate_page(ctx, analysis, pid, item.name, chapter)
    _write_json(out_dir, f"{rel}.translation.json", translation)
    summary = translation["summary"]
    entry.update(
        translation_key=t_key,
        state=_page_state(summary),
        units=summary["units"],
        needs_review=summary["needs_review"],
        orphans=len(translation["orphans"]),
        errors=[],
    )
    return "processed"


def _save_manifest(out_dir: Path, manifest: dict[str, Any]) -> None:
    manifest["updated_at"] = _now()
    _write_json(out_dir, PROJECT_FILE, manifest)


def _finalize_manifest(
    ctx: _Context, out_dir: Path, manifest: dict[str, Any], info: Any, report: ProjectReport
) -> None:
    pages = manifest["pages"]
    chapters: dict[str, list[str]] = {}
    for pid, entry in sorted(pages.items(), key=lambda kv: natural_key(str(kv[1].get("path")))):
        if entry.get("state") != "missing":
            chapters.setdefault(str(entry.get("chapter", ".")), []).append(pid)
    ordered = sorted(chapters, key=natural_key)
    states: dict[str, int] = {}
    for entry in pages.values():
        states[entry["state"]] = states.get(entry["state"], 0) + 1
    report.units = sum(int(e.get("units", 0)) for e in pages.values() if e["state"] != "missing")
    report.needs_review_units = sum(
        int(e.get("needs_review", 0)) for e in pages.values() if e["state"] != "missing"
    )
    manifest.update(
        work={
            "id": ctx.options.work_id or Path(info.path).stem,
            "input_name": Path(info.path).name,
            "input_kind": info.kind.value,
        },
        languages={"source": ctx.options.source_language, "target": ctx.options.target_language},
        style={"id": ctx.style.id if ctx.style else "neutral", "sha256": ctx.style_digest},
        glossary={**ctx.glossary.to_dict(), "files": ctx.glossary_files},
        engines={
            "ocr": ctx.engine.describe()
            if ctx.engine is not None
            else manifest.get("engines", {}).get("ocr"),
            "translation": ctx.provider.describe()
            if ctx.provider is not None
            else manifest.get("engines", {}).get("translation"),
        },
        settings=ctx.options.to_manifest(),
        reading_order=ctx.options.reading_direction or ctx.config.reading_direction,
        chapters=[{"id": c, "pages": chapters[c]} for c in ordered],
        summary={
            "pages": len([e for e in pages.values() if e["state"] != "missing"]),
            "states": dict(sorted(states.items())),
            "units": report.units,
            "needs_review_units": report.needs_review_units,
        },
        future_states=list(FUTURE_PAGE_STATES),
    )
    manifest.setdefault("history", []).append(
        {
            "at": _now(),
            "processed": len(report.processed),
            "reused": len(report.reused),
            "failed": len(report.failed),
            "missing": len(report.missing),
            "interrupted": report.interrupted,
            "seconds": round(report.seconds, 3),
        }
    )
    manifest["history"] = manifest["history"][-200:]
    _save_manifest(out_dir, manifest)


def _write_exports(ctx: _Context, out_dir: Path, manifest: dict[str, Any]) -> None:
    pages_data = []
    for chapter in manifest["chapters"]:
        chapter_plain: list[str] = []
        chapter_script: list[str] = []
        for pid in chapter["pages"]:
            entry = manifest["pages"][pid]
            data = _read_json(out_dir / f"pages/{entry['path']}.translation.json")
            if data is None:
                continue
            pages_data.append({"path": entry["path"], "units": data["units"],
                               "orphans": data.get("orphans", [])})  # fmt: skip
            plain = exporter.plain_text(data["units"])
            _write_text(out_dir, f"exports/{entry['path']}.txt", plain)
            header = f"=== {entry['path']} ==="
            chapter_plain.append(f"{header}\n\n{plain}")
            script = exporter.script_text(data["units"], ctx.style)
            if script is not None:
                chapter_script.append(f"{header}\n{script}")
        folder = "" if chapter["id"] == "." else f"{chapter['id']}/"
        _write_text(out_dir, f"exports/{folder}capitulo.txt", "\n".join(chapter_plain))
        if chapter_script:
            _write_text(
                out_dir, f"exports/{folder}capitulo.script.txt", "\n\n".join(chapter_script)
            )
    title = str(manifest.get("work", {}).get("id", "obra"))
    _write_text(out_dir, "exports/review-report.md", exporter.review_report(pages_data, title))


def project_status(output: Path) -> dict[str, Any]:
    manifest = load_manifest(output)
    if manifest is None:
        raise InputValidationError(f"{output} não contém um projeto (project.json)")
    pages = manifest.get("pages", {})
    pending = [e["path"] for e in pages.values() if e.get("state") not in
               ("translated", "needs_review", "missing")]  # fmt: skip
    return {
        "work": manifest.get("work"),
        "languages": manifest.get("languages"),
        "style": manifest.get("style"),
        "summary": manifest.get("summary"),
        "chapters": [
            {"id": c["id"], "pages": len(c["pages"])} for c in manifest.get("chapters", [])
        ],
        "pending_or_failed": pending,
        "updated_at": manifest.get("updated_at"),
        "last_run": (manifest.get("history") or [None])[-1],
    }


def options_from_manifest(manifest: dict[str, Any], **overrides: Any) -> ProjectOptions:
    """Reconstrói as opções de uma execução anterior (para ``project resume``)."""
    s = manifest.get("settings") or {}
    base: dict[str, Any] = {
        "target_language": s.get("target_language"),
        "source_language": s.get("source_language"),
        "provider": s.get("provider", "argos"),
        "style_id": s.get("style_id"),
        "ocr_profile": s.get("ocr_profile", "multi"),
        "reading_direction": s.get("reading_direction"),
        "chapter_depth": s.get("chapter_depth"),
        "chapters": tuple(s.get("chapters") or ()),
        "pages": tuple(s.get("pages") or ()),
        "use_memory": bool(s.get("use_memory", True)),
        "work_id": (manifest.get("work") or {}).get("id"),
    }
    base.update({k: v for k, v in overrides.items() if v is not None})
    if not base["target_language"]:
        raise TranslationInputError("manifesto sem idioma de destino")
    return ProjectOptions(**base)


def input_hint(output: Path) -> Path | None:
    data = _read_json(output / LOCAL_FILE)
    hint = data.get("input_hint") if data else None
    return Path(hint) if isinstance(hint, str) else None
