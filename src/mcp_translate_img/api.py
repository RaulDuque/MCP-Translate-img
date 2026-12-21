"""API Python pública.

``plan_job`` é funcional: valida entrada, saída, idioma e perfil de estilo e
devolve um ``ImageJob`` pronto para o pipeline, sem gravar nada.

``translate_image`` e ``translate_batch`` validam tudo e então falham com
``NotImplementedStageError``: a análise (OCR e idioma) já existe em
``mcp_translate_img.analysis``, mas tradução e renderização são das Fases 3 e
4, e esta biblioteca não produz resultados falsos.
"""

from __future__ import annotations

import logging
from pathlib import Path

from mcp_translate_img.config import AppConfig, load_style
from mcp_translate_img.errors import InputValidationError, NotImplementedStageError
from mcp_translate_img.models import ImageJob, InputKind, normalize_language_tag
from mcp_translate_img.validation import inspect_input, sha256_file, validate_output

logger = logging.getLogger(__name__)


def plan_job(
    source: str | Path,
    *,
    target_language: str,
    output: str | Path,
    style: str | None = None,
    source_language: str | None = None,
    config: AppConfig | None = None,
) -> ImageJob:
    """Valida os parâmetros e devolve o ``ImageJob`` correspondente (somente leitura)."""
    config = config or AppConfig()
    try:
        target = normalize_language_tag(target_language)
        src_lang = normalize_language_tag(source_language) if source_language else None
    except ValueError as exc:
        raise InputValidationError(str(exc)) from exc

    profile = load_style(style, target_language=target, config=config) if style else None

    info = inspect_input(Path(source), config)
    out = validate_output(info, Path(output))
    options: dict[str, object] = {}
    if info.kind is not InputKind.IMAGE:
        options = {"member_count": len(info.members), "total_bytes": info.total_bytes}

    image = info.image
    job = ImageJob(
        source=info.path,
        input_kind=info.kind,
        output=out,
        target_language=target,
        source_language=src_lang,
        style_id=profile.id if profile else None,
        image_format=image.format if image else None,
        width=image.width if image else None,
        height=image.height if image else None,
        sha256=sha256_file(info.path) if image else None,
        options=options,
    )
    logger.info(
        "trabalho planejado: %s (%s) -> %s [%s]",
        job.source,
        job.input_kind.value,
        job.output,
        job.target_language,
    )
    return job


def translate_image(
    source: str | Path,
    *,
    target_language: str,
    output: str | Path,
    style: str | None = None,
    source_language: str | None = None,
    config: AppConfig | None = None,
) -> None:
    """Traduz uma imagem. **Ainda não implementado** — valida e levanta erro explícito."""
    job = plan_job(
        source,
        target_language=target_language,
        output=output,
        style=style,
        source_language=source_language,
        config=config,
    )
    if job.input_kind is not InputKind.IMAGE:
        raise InputValidationError("translate_image aceita uma imagem; use translate_batch")
    raise NotImplementedStageError("tradução", planned_phase=3)


def translate_batch(
    source: str | Path,
    *,
    target_language: str,
    output: str | Path,
    style: str | None = None,
    source_language: str | None = None,
    config: AppConfig | None = None,
) -> None:
    """Traduz pasta ou ZIP. **Ainda não implementado** — valida e levanta erro explícito."""
    plan_job(
        source,
        target_language=target_language,
        output=output,
        style=style,
        source_language=source_language,
        config=config,
    )
    raise NotImplementedStageError("tradução em lote", planned_phase=3)
