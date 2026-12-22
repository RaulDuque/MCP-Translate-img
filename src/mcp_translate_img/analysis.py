"""Pipeline de análise: ingestão → OCR → agrupamento → idioma → JSON.

Não traduz e não altera imagens. Grava apenas na pasta de saída:

* ``analysis.json``: resultado versionado (``ANALYSIS_SCHEMA`` / ``SCHEMA_VERSION``);
* ``diagnostics/<id>.png`` (opcional): cópia com caixas numeradas.

Erros por imagem ficam isolados em ``errors``, e o lote continua. Falhas de
segurança ou de configuração abortam antes de gravar qualquer coisa.

A gravação é transacional (``safe_output``): tudo é gerado numa pasta de preparo
exclusiva, validado e só então troca o resultado anterior. Falha de OCR, de
configuração, modelos ausentes ou interrupção nunca destroem o resultado
anterior, e arquivos que não foram gerados pelo programa nunca são tocados.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from PIL import Image

from mcp_translate_img import safe_output
from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import (
    AnalysisFailedError,
    AnalysisOutputExistsError,
    InputValidationError,
    OutputSafetyError,
)
from mcp_translate_img.ingestion import IngestedImage, ingest, load_rgb
from mcp_translate_img.layout import GROUPING_METHOD, group_regions, join_lines
from mcp_translate_img.models import (
    InputKind,
    LanguageGuess,
    OcrResult,
    TextGroup,
    TextRegion,
    normalize_language_tag,
)
from mcp_translate_img.validation import inspect_input, validate_output

logger = logging.getLogger(__name__)

ANALYSIS_SCHEMA = "mcp-translate-img/analysis"
SCHEMA_VERSION = "1.0"
ANALYSIS_FILE = "analysis.json"
DIAGNOSTICS_DIR = "diagnostics"
_DIAGNOSTIC_NAME = re.compile(r"^img-\d{4}\.png$")
_MAX_PREVIOUS_JSON = 512 * 1024 * 1024
_MANAGED_DIAGNOSTIC = re.compile(r"^diagnostics/img-\d{4}\.png$")


def is_managed(rel: str) -> bool:
    """Caminhos (relativos à saída) que pertencem ao programa nesta etapa."""
    return rel == ANALYSIS_FILE or _MANAGED_DIAGNOSTIC.match(rel) is not None


class _Engine(Protocol):
    def read(self, image: Image.Image) -> OcrResult: ...

    def describe(self) -> dict[str, Any]: ...


class _Detector(Protocol):
    def detect(self, text: str) -> LanguageGuess: ...

    def describe(self) -> dict[str, Any]: ...


@dataclass(slots=True)
class AnalysisReport:
    """Resultado de uma execução. ``data`` é exatamente o conteúdo do JSON gravado."""

    data: dict[str, Any]
    output_dir: Path
    json_path: Path
    failed: int = 0
    needs_review: int = 0
    diagnostics: list[Path] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.failed == 0


def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")


def _previous_results(out_dir: Path) -> list[str]:
    """Arquivos de uma análise anterior em ``out_dir`` (caminhos relativos).

    Só lista o que o programa gera: ``analysis.json`` (conferido pelo esquema)
    e ``diagnostics/img-NNNN.png``. Link, junction ou tipo inesperado nesses
    lugares aborta com ``OutputSafetyError``; nada é alterado.
    """
    found: list[str] = []
    if safe_output.path_kind(out_dir) == "missing":
        return found
    safe_output.require_real_dir(out_dir, "pasta de saída")
    json_path = out_dir / ANALYSIS_FILE
    if safe_output.require_file_or_missing(json_path):
        if json_path.stat().st_size > _MAX_PREVIOUS_JSON:
            raise OutputSafetyError(f"{json_path} é grande demais para ser uma análise")
        try:
            schema = json.loads(json_path.read_text(encoding="utf-8")).get("schema")
        except (OSError, ValueError, AttributeError):
            schema = None
        if schema != ANALYSIS_SCHEMA:
            raise OutputSafetyError(
                f"{json_path} não foi gerado por este programa; escolha outra pasta de saída "
                "(nada foi alterado)"
            )
        found.append(ANALYSIS_FILE)
    diag = out_dir / DIAGNOSTICS_DIR
    kind = safe_output.path_kind(diag)
    if kind == "dir":
        with os.scandir(diag) as entries:
            names = sorted(e.name for e in entries if _DIAGNOSTIC_NAME.match(e.name))
        for name in names:
            if not safe_output.require_file_or_missing(diag / name):  # pragma: no cover
                continue
            found.append(f"{DIAGNOSTICS_DIR}/{name}")
    elif kind != "missing":
        raise OutputSafetyError(
            f"{diag} existe mas não é uma pasta comum ({kind}); nada foi alterado"
        )
    return found


def _check_previous(out_dir: Path, overwrite: bool) -> list[str]:
    previous = _previous_results(out_dir)
    if previous and not overwrite:
        raise AnalysisOutputExistsError(
            f"{out_dir} já contém uma análise; use --overwrite para substituí-la "
            "(a anterior só é trocada depois que a nova terminar com sucesso)"
        )
    return previous


def _validate_staged(staging: Path, data: dict[str, Any]) -> list[str]:
    """Confere o que foi preparado antes da troca; devolve a lista de arquivos novos."""
    stored = json.loads((staging / ANALYSIS_FILE).read_text(encoding="utf-8"))
    if stored != data or stored.get("schema") != ANALYSIS_SCHEMA:
        raise OutputSafetyError("analysis.json preparado não confere com o resultado")
    expected = [ANALYSIS_FILE]
    for entry in data["images"]:
        rel = entry.get("diagnostic_image")
        if rel:
            if safe_output.path_kind(staging / rel) != "file":
                raise OutputSafetyError(f"diagnóstico preparado ausente: {rel}")
            expected.append(rel)
    present = [ANALYSIS_FILE]
    diag = staging / DIAGNOSTICS_DIR
    if safe_output.path_kind(diag) == "dir":
        with os.scandir(diag) as entries:
            present += [f"{DIAGNOSTICS_DIR}/{e.name}" for e in entries]
    if sorted(present) != sorted(expected):
        raise OutputSafetyError("a pasta de preparo contém arquivos inesperados")
    return expected


def _review_reasons(
    regions: tuple[TextRegion, ...],
    groups: tuple[TextGroup, ...],
    image_language: LanguageGuess,
    review_score: float,
    manual: bool,
) -> list[str]:
    reasons: list[str] = []
    low = [r.id for r in regions if r.confidence is not None and r.confidence < review_score]
    if low:
        reasons.append(f"confiança de OCR abaixo de {review_score:.2f} em: {', '.join(low)}")
    if regions and not manual and not image_language.is_determined:
        reasons.append(f"idioma indeterminado: {image_language.reason}")
    vertical = [g.id for g in groups if g.orientation == "vertical"]
    if vertical:
        reasons.append(
            "texto vertical detectado (suporte limitado; conferir leitura e ordem): "
            + ", ".join(vertical)
        )
    return reasons


def _analyze_one(
    item: IngestedImage,
    *,
    engine: _Engine,
    detector: _Detector | None,
    manual: LanguageGuess | None,
    direction: str,
    config: AppConfig,
    diagnostics_dir: Path | None,
    second_pass: Any = None,
    protected_regions: frozenset[str] = frozenset(),
    allow_new_regions: bool = True,
    first_pass: OcrResult | None = None,
    image: Image.Image | None = None,
) -> tuple[dict[str, Any], Path | None]:
    """Analisa uma imagem.

    ``first_pass``: resultado de OCR já existente (reaproveitado; não relê a página).
    ``second_pass``: ``SecondPassSettings`` da segunda passagem seletiva (004-C),
    ou ``None`` para não executá-la.
    ``image``: imagem já em memória (janela da união virtual); não lê ``item.path``.
    """
    from mcp_translate_img.language.detect import aggregate_languages

    started = time.perf_counter()
    image = load_rgb(item.path) if image is None else image
    if image.size != (item.info.width, item.info.height):  # pragma: no cover - defensivo
        raise InputValidationError("dimensões mudaram entre a validação e a leitura")
    ocr = first_pass if first_pass is not None else engine.read(image)
    regions_in = ocr.regions
    second_record: dict[str, Any] | None = None
    notes: dict[str, dict[str, Any]] = {}
    if second_pass is not None and second_pass.enabled and hasattr(engine, "read_line"):
        import numpy as np

        from mcp_translate_img.ocr.second_pass import run_second_pass

        language = manual.language if manual is not None else "und"
        reader: Any = engine  # tem read_line (verificado acima)
        regions_list, record, notes = run_second_pass(
            reader,
            np.asarray(image),
            list(ocr.regions),
            language,
            second_pass,
            protected=protected_regions,
            allow_new=allow_new_regions,
        )
        regions_in = tuple(regions_list)
        second_record = record.to_dict()
    grouping = group_regions(regions_in, direction=direction)

    if manual is not None:
        groups = tuple(_with_language(g, manual) for g in grouping.groups)
        image_language = manual
    else:
        assert detector is not None
        groups = tuple(_with_language(g, detector.detect(g.text)) for g in grouping.groups)
        if groups:
            image_language = aggregate_languages(
                detector,
                [g.text for g in groups],
                [g.language for g in groups],
            )
        else:
            image_language = LanguageGuess(
                language="und", method="none", reason="nenhum texto detectado"
            )

    reasons = _review_reasons(
        grouping.regions, groups, image_language, config.review_score, manual is not None
    )
    warnings = list(item.info.warnings) + list(ocr.warnings)
    if not grouping.regions:
        warnings.append("nenhum texto detectado nesta imagem")

    diagnostic_path: Path | None = None
    if diagnostics_dir is not None:
        from mcp_translate_img.diagnostics import render_diagnostic

        diagnostic_path = render_diagnostic(
            image,
            grouping.regions,
            groups,
            diagnostics_dir / f"{item.id}.png",
            review_score=config.review_score,
        )

    languages = Counter(g.language.language for g in groups)
    entry = {
        "id": item.id,
        "index": item.index,
        "name": item.name,
        "status": "ok",
        "sha256": item.sha256,
        "format": item.info.format.value,
        "width": item.info.width,
        "height": item.info.height,
        "coordinate_system": "pixels do arquivo original; origem no canto superior esquerdo",
        "has_text": bool(grouping.regions),
        "language": image_language.to_dict(),
        "languages": dict(sorted(languages.items())),
        "regions": [
            {
                **r.to_dict(),
                "low_confidence": r.confidence is not None and r.confidence < config.review_score,
                **{k: v for k, v in notes.get(r.id, {}).items() if k != "ocr_pass" or v != "first"},
            }
            for r in grouping.regions
        ],
        "groups": [{**g.to_dict(), "text_joined": join_lines(g.text.splitlines())} for g in groups],
        "needs_review": bool(reasons),
        "review_reasons": reasons,
        "warnings": warnings,
        **({"ocr_second_pass": second_record} if second_record is not None else {}),
        "timing": {
            "ocr_seconds": ocr.elapsed_seconds,
            **(
                {"ocr_second_pass_seconds": second_record["seconds"]}
                if second_record is not None
                else {}
            ),
            "total_seconds": round(time.perf_counter() - started, 4),
        },
        "diagnostic_image": (
            f"{DIAGNOSTICS_DIR}/{diagnostic_path.name}" if diagnostic_path else None
        ),
    }
    return entry, diagnostic_path


def _with_language(group: TextGroup, guess: LanguageGuess) -> TextGroup:
    from dataclasses import replace

    return replace(group, language=guess)


def analyze_batch(
    source: str | Path,
    *,
    output: str | Path,
    source_language: str | None = None,
    reading_direction: str | None = None,
    diagnostics: bool = False,
    overwrite: bool = False,
    ocr_profile: str = "auto",
    config: AppConfig | None = None,
    engine: _Engine | None = None,
    detector: _Detector | None = None,
    progress: Callable[[str], None] | None = None,
) -> AnalysisReport:
    """Analisa imagem, pasta ou ZIP e grava ``analysis.json`` em ``output``.

    ``engine`` e ``detector`` podem ser injetados (testes ou motores
    alternativos). Por padrão: ``RapidOcrEngine`` com modelos preparados e
    ``LanguageDetector`` local. O motor é criado uma vez e reutilizado em
    todas as imagens.
    """
    config = config or AppConfig()
    say = progress or (lambda _msg: None)
    direction = reading_direction or config.reading_direction
    if direction not in ("ltr", "rtl"):
        raise InputValidationError(f"direção de leitura inválida: {direction!r} (use ltr ou rtl)")
    manual: LanguageGuess | None = None
    if source_language:
        try:
            from mcp_translate_img.language.detect import manual_language

            manual = manual_language(normalize_language_tag(source_language))
        except ValueError as exc:
            raise InputValidationError(str(exc)) from exc

    # 1. Validação completa (sem extrair, sem modelos) antes de qualquer efeito.
    source_path = Path(source)
    info = inspect_input(source_path, config)
    out_dir = validate_output(info, Path(output))
    # Recusa cedo, antes de carregar motores. Se uma troca anterior foi
    # interrompida, ela é concluída ou desfeita aqui (sob a trava).
    if safe_output.path_kind(out_dir) == "dir":
        with safe_output.OutputLock(out_dir):
            safe_output.raise_if_blocked(safe_output.recover(out_dir, is_managed))
            _check_previous(out_dir, overwrite)
    else:
        _check_previous(out_dir, overwrite)

    # 2. Motores: falha cedo (modelos ausentes) e nada é gravado.
    if engine is None:
        from mcp_translate_img.ocr.auto import build_engine

        engine = build_engine(
            ocr_profile,
            source_language=source_language,
            models_dir=config.models_dir,
            min_score=config.ocr_min_score,
            threads=config.ocr_threads or None,
        )
    if detector is None and manual is None:
        from mcp_translate_img.language.detect import LanguageDetector

        detector = LanguageDetector(min_confidence=config.language_min_confidence)

    # 3. Saída: pasta criada só agora; trava exclusiva; recuperação de trocas
    #    interrompidas; preparo isolado. O resultado anterior fica intacto até
    #    a troca final.
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_output.require_real_dir(out_dir, "pasta de saída")
    with safe_output.OutputLock(out_dir):
        safe_output.raise_if_blocked(safe_output.recover(out_dir, is_managed))
        previous = _check_previous(out_dir, overwrite)
        staging = safe_output.create_staging(out_dir)
        try:
            data = _run_analysis(
                source_path,
                staging=staging,
                engine=engine,
                detector=detector,
                manual=manual,
                direction=direction,
                ocr_profile=ocr_profile,
                diagnostics=diagnostics,
                config=config,
                say=say,
            )
            new_files = _validate_staged(staging, data)
            summary = data["summary"]
            if previous and summary["analyzed"] == 0 and summary["failed"] > 0:
                raise AnalysisFailedError(
                    f"nenhuma das {summary['failed']} imagem(ns) foi analisada; "
                    "o resultado anterior foi preservado sem alterações"
                )
            safe_output.commit(
                out_dir,
                staging,
                old=previous,
                new=new_files,
                primary=ANALYSIS_FILE,
                managed=is_managed,
            )
        finally:
            if not safe_output.discard_staging(staging, is_managed):
                logger.warning("pasta de preparo preservada (conteúdo inesperado): %s", staging)

    errors = data["errors"]
    return AnalysisReport(
        data=data,
        output_dir=out_dir,
        json_path=out_dir / ANALYSIS_FILE,
        failed=len(errors),
        needs_review=int(data["summary"]["needs_review"]),
        diagnostics=[out_dir / rel for rel in new_files if rel != ANALYSIS_FILE],
    )


def _run_analysis(
    source_path: Path,
    *,
    staging: Path,
    engine: _Engine,
    detector: _Detector | None,
    manual: LanguageGuess | None,
    direction: str,
    ocr_profile: str,
    diagnostics: bool,
    config: AppConfig,
    say: Callable[[str], None],
) -> dict[str, Any]:
    """Executa a análise gravando somente dentro de ``staging``."""
    started = time.perf_counter()
    images: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    diagnostics_dir = staging / DIAGNOSTICS_DIR if diagnostics else None
    if diagnostics_dir is not None:
        diagnostics_dir.mkdir()

    with ingest(source_path, config) as batch:
        for err in batch.errors:
            errors.append(
                {
                    "id": err.id,
                    "index": err.index,
                    "name": err.name,
                    "stage": "ingestion",
                    "error": err.error,
                }
            )
        for item in batch.images:
            say(f"[{item.index}] {item.name}")
            try:
                entry, _diagnostic = _analyze_one(
                    item,
                    engine=engine,
                    detector=detector,
                    manual=manual,
                    direction=direction,
                    config=config,
                    diagnostics_dir=diagnostics_dir,
                )
            except (KeyboardInterrupt, SystemExit):
                raise
            except Exception as exc:
                logger.exception("falha ao analisar %s", item.name)
                errors.append(
                    {
                        "id": item.id,
                        "index": item.index,
                        "name": item.name,
                        "stage": "analysis",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                continue
            images.append(entry)
        input_block = {
            "path": str(batch.source),
            "kind": batch.kind.value,
            "total_bytes": batch.total_bytes,
            "image_count": len(batch.images) + len(batch.errors),
        }

    images.sort(key=lambda e: int(e["index"]))
    errors.sort(key=lambda e: int(e["index"]))
    needs_review = sum(1 for e in images if e["needs_review"])
    data: dict[str, Any] = {
        "schema": ANALYSIS_SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "mcp-translate-img", "version": _tool_version()},
        "created_at": _now(),
        "input": input_block,
        "settings": {
            "source_language": manual.language if manual else None,
            "reading_direction": direction,
            "ocr_profile": ocr_profile,
            "ocr_min_score": config.ocr_min_score,
            "review_score": config.review_score,
            "language_min_confidence": config.language_min_confidence,
            "grouping_method": GROUPING_METHOD,
            "grouping_note": "agrupamento heurístico de linhas; não é detecção de balões",
        },
        "engine": {
            "ocr": engine.describe(),
            "language": (
                detector.describe()
                if detector is not None
                else {"name": "manual", "source_language": manual.language if manual else None}
            ),
        },
        "summary": {
            "images": input_block["image_count"],
            "analyzed": len(images),
            "failed": len(errors),
            "with_text": sum(1 for e in images if e["has_text"]),
            "regions": sum(len(e["regions"]) for e in images),
            "groups": sum(len(e["groups"]) for e in images),
            "needs_review": needs_review,
            "elapsed_seconds": round(time.perf_counter() - started, 4),
        },
        "images": images,
        "errors": errors,
    }
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    safe_output.write_new_file(staging / ANALYSIS_FILE, payload.encode("utf-8"))
    return data


def analyze_image(
    source: str | Path,
    *,
    output: str | Path,
    source_language: str | None = None,
    reading_direction: str | None = None,
    diagnostics: bool = False,
    overwrite: bool = False,
    ocr_profile: str = "auto",
    config: AppConfig | None = None,
    engine: _Engine | None = None,
    detector: _Detector | None = None,
) -> AnalysisReport:
    """Analisa uma única imagem. Para pastas ou ZIP, use ``analyze_batch``."""
    info = inspect_input(Path(source), config or AppConfig())
    if info.kind is not InputKind.IMAGE:
        raise InputValidationError("analyze_image aceita uma imagem; use analyze_batch")
    return analyze_batch(
        source,
        output=output,
        source_language=source_language,
        reading_direction=reading_direction,
        diagnostics=diagnostics,
        overwrite=overwrite,
        ocr_profile=ocr_profile,
        config=config,
        engine=engine,
        detector=detector,
    )


def _tool_version() -> str:
    from mcp_translate_img import __version__

    return __version__
