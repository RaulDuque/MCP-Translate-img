"""API Python pública.

``plan_job`` é funcional: valida entrada, saída, idioma e perfil de estilo e
devolve um ``ImageJob`` pronto para o pipeline, sem gravar nada.

Tradução de texto (Fase 3): ``translate_analysis`` (um ``analysis.json``),
``translate_project`` / ``resume_project`` (obras completas com manifesto,
retomada e processamento incremental), ``validate_translation`` e
``export_translation``.

Imagens traduzidas (Fase 4): ``translate_image`` e ``translate_batch`` fazem
OCR + tradução + reconstrução visual numa pasta de projeto; a renderização
isolada está em ``mcp_translate_img.render.api`` e ``render.project``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp_translate_img.config import AppConfig, load_style
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.models import ImageJob, InputKind, normalize_language_tag
from mcp_translate_img.translation.pipeline import (
    export_translation,
    translate_analysis,
    validate_translation,
)
from mcp_translate_img.translation.project import (
    ProjectOptions,
    ProjectReport,
    load_manifest,
    options_from_manifest,
    run_project,
)
from mcp_translate_img.validation import inspect_input, sha256_file, validate_output

__all__ = [
    "ProjectOptions",
    "ProjectReport",
    "export_translation",
    "plan_job",
    "resume_project",
    "translate_analysis",
    "translate_batch",
    "translate_image",
    "translate_project",
    "validate_translation",
]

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


@dataclass
class ImageTranslationReport:
    """Resultado de ``translate_image``/``translate_batch``: tradução + renderização."""

    translation: ProjectReport
    render: Any  # render.project.RenderProjectReport

    def to_dict(self) -> dict[str, Any]:
        return {"translation": self.translation.to_dict(), "render": self.render.to_dict()}


def _translate_and_render(
    source: str | Path,
    *,
    target_language: str,
    output: str | Path,
    style: str | None,
    source_language: str | None,
    config: AppConfig | None,
    provider: str,
    render_profile: str | None,
    include_unreviewed: bool | None,
    inpainting: Any,
) -> ImageTranslationReport:
    from mcp_translate_img.render.api import make_options
    from mcp_translate_img.render.profile import profile_for
    from mcp_translate_img.render.project import render_project

    translation = translate_project(
        source, output, target_language=target_language, source_language=source_language,
        provider=provider, style=style, config=config,
    )  # fmt: skip
    options = make_options(
        profile=render_profile or profile_for(target_language, style),
        # Padrão: prévias sinalizadas das traduções pendentes (todos os modos, 004-A §3).
        # A exportação é que exige revisão/confirmação conforme o modo da obra.
        include_unreviewed=True if include_unreviewed is None else include_unreviewed,
        inpainting=inpainting,
    )
    render = render_project(Path(output), options=options, config=config)
    return ImageTranslationReport(translation, render)


def translate_image(
    source: str | Path,
    *,
    target_language: str,
    output: str | Path,
    style: str | None = None,
    source_language: str | None = None,
    config: AppConfig | None = None,
    provider: str = "argos",
    render_profile: str | None = None,
    include_unreviewed: bool | None = None,
    inpainting: Any = None,
) -> ImageTranslationReport:
    """Imagem traduzida: OCR + tradução (projeto da Fase 3) + reconstrução visual.

    O resultado fica em ``output/chapters/<imagem>.png`` com ``render.json``.
    Traduções pendentes de revisão são desenhadas como prévia sinalizada
    (``include_unreviewed=False`` não as desenha). Origem suspeita (arte lida pelo
    OCR) nunca é desenhada sem decisão humana. O original nunca é alterado.
    """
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
    return _translate_and_render(
        source, target_language=target_language, output=output, style=style,
        source_language=source_language, config=config, provider=provider,
        render_profile=render_profile, include_unreviewed=include_unreviewed,
        inpainting=inpainting,
    )  # fmt: skip


def translate_batch(
    source: str | Path,
    *,
    target_language: str,
    output: str | Path,
    style: str | None = None,
    source_language: str | None = None,
    config: AppConfig | None = None,
    provider: str = "argos",
    render_profile: str | None = None,
    include_unreviewed: bool | None = None,
    inpainting: Any = None,
) -> ImageTranslationReport:
    """Pasta ou ZIP: OCR + tradução + renderização de todas as páginas (com retomada)."""
    plan_job(
        source,
        target_language=target_language,
        output=output,
        style=style,
        source_language=source_language,
        config=config,
    )
    return _translate_and_render(
        source, target_language=target_language, output=output, style=style,
        source_language=source_language, config=config, provider=provider,
        render_profile=render_profile, include_unreviewed=include_unreviewed,
        inpainting=inpainting,
    )  # fmt: skip


def translate_project(
    source: str | Path,
    output: str | Path,
    *,
    target_language: str,
    source_language: str | None = None,
    provider: str = "argos",
    style: str | None = None,
    config: AppConfig | None = None,
    **options: object,
) -> ProjectReport:
    """OCR + tradução de uma obra (imagem, pasta, ZIP, capítulos aninhados).

    Retoma automaticamente se ``output`` já for um projeto. ``options`` aceita
    os demais campos de ``ProjectOptions`` (glossários, seleção, memória...).
    """
    opts = ProjectOptions(
        target_language=target_language,
        source_language=source_language,
        provider=provider,
        style_id=style,
        **options,  # type: ignore[arg-type]
    )
    return run_project(Path(source), Path(output), opts, config=config)


def resume_project(
    output: str | Path,
    *,
    source: str | Path | None = None,
    config: AppConfig | None = None,
    engine: Any = None,
    detector: Any = None,
    provider: Any = None,
    **overrides: object,
) -> ProjectReport:
    """Retoma um projeto com as opções gravadas no ``project.json``.

    ``engine``/``detector``/``provider`` permitem injetar motores (testes, integração).
    """
    from mcp_translate_img.translation.project import input_hint

    out = Path(output)
    manifest = load_manifest(out)
    if manifest is None:
        raise InputValidationError(f"{out} não contém project.json")
    location = Path(source) if source is not None else input_hint(out)
    if location is None:
        raise InputValidationError("informe source: local atual da obra")
    return run_project(
        location,
        out,
        options_from_manifest(manifest, **overrides),
        config=config,
        engine=engine,
        detector=detector,
        provider=provider,
    )
