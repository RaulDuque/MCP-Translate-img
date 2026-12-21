"""Pipeline de análise: ingestão → OCR → agrupamento → idioma → JSON.

Não traduz e não altera imagens. Grava apenas na pasta de saída:

* ``analysis.json``: resultado versionado (``ANALYSIS_SCHEMA`` / ``SCHEMA_VERSION``);
* ``diagnostics/<id>.png`` (opcional): cópia com caixas numeradas.

Erros por imagem ficam isolados em ``errors``, e o lote continua. Falhas de
segurança ou de configuração abortam antes de gravar qualquer coisa.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from PIL import Image

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import AnalysisOutputExistsError, InputValidationError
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


def _prepare_output(output: Path, overwrite: bool) -> None:
    json_path = output / ANALYSIS_FILE
    if json_path.exists():
        if not overwrite:
            raise AnalysisOutputExistsError(
                f"{json_path} já existe; use --overwrite para substituir o resultado anterior"
            )
        json_path.unlink()
        diag = output / DIAGNOSTICS_DIR
        if diag.is_dir():
            # Remove apenas arquivos gerados por nós (img-NNNN.png).
            for item in diag.iterdir():
                if item.is_file() and _DIAGNOSTIC_NAME.match(item.name):
                    item.unlink()


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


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
) -> tuple[dict[str, Any], Path | None]:
    from mcp_translate_img.language.detect import aggregate_languages

    started = time.perf_counter()
    image = load_rgb(item.path)
    if image.size != (item.info.width, item.info.height):  # pragma: no cover - defensivo
        raise InputValidationError("dimensões mudaram entre a validação e a leitura")
    ocr = engine.read(image)
    grouping = group_regions(ocr.regions, direction=direction)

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
            }
            for r in grouping.regions
        ],
        "groups": [{**g.to_dict(), "text_joined": join_lines(g.text.splitlines())} for g in groups],
        "needs_review": bool(reasons),
        "review_reasons": reasons,
        "warnings": warnings,
        "timing": {
            "ocr_seconds": ocr.elapsed_seconds,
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
    ocr_profile: str = "multi",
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
    _prepare_output(out_dir, overwrite)

    # 2. Motores: falha cedo (modelos ausentes) e nada é gravado.
    if engine is None:
        from mcp_translate_img.ocr.models import resolve_models
        from mcp_translate_img.ocr.rapid import RapidOcrEngine

        engine = RapidOcrEngine(
            resolve_models(ocr_profile, config.models_dir),
            min_score=config.ocr_min_score,
            threads=config.ocr_threads or None,
        )
    if detector is None and manual is None:
        from mcp_translate_img.language.detect import LanguageDetector

        detector = LanguageDetector(min_confidence=config.language_min_confidence)

    started = time.perf_counter()
    images: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    diagnostic_paths: list[Path] = []
    diagnostics_dir = out_dir / DIAGNOSTICS_DIR if diagnostics else None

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
                entry, diag = _analyze_one(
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
            if diag is not None:
                diagnostic_paths.append(diag)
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
    json_path = out_dir / ANALYSIS_FILE
    _write_json_atomic(json_path, data)
    return AnalysisReport(
        data=data,
        output_dir=out_dir,
        json_path=json_path,
        failed=len(errors),
        needs_review=needs_review,
        diagnostics=diagnostic_paths,
    )


def analyze_image(
    source: str | Path,
    *,
    output: str | Path,
    source_language: str | None = None,
    reading_direction: str | None = None,
    diagnostics: bool = False,
    overwrite: bool = False,
    ocr_profile: str = "multi",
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
