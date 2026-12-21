"""MCP Translate IMG — Andvarion Forge.

Fase 2 (v0.2): ingestão segura (imagem, pasta, ZIP), OCR local
(RapidOCR/ONNX Runtime CPU, extra ``[ocr]``), detecção local de idioma,
agrupamento heurístico e análise em JSON (``analyze_image``/``analyze_batch``).
Fase 3 (v0.3): tradução local offline (CTranslate2 + pacotes OPUS-MT/Argos,
extra ``[translate]``), glossários, perfis de estilo, obras com manifesto,
retomada, memória de tradução e revisão manual.
Fase 4 (v0.4): reconstrução visual (subpacote ``render``, extra ``[render]``):
balões, máscaras por pixel, limpeza convencional, IA local opcional (extra
``[inpaint]``), tipografia, verificação de pixels e exportação de imagens.
``translate_image``/``translate_batch`` fazem o pipeline completo.

Importar este pacote não carrega OCR nem modelos.
"""

from mcp_translate_img.analysis import AnalysisReport, analyze_batch, analyze_image
from mcp_translate_img.api import (
    ProjectOptions,
    ProjectReport,
    export_translation,
    plan_job,
    resume_project,
    translate_analysis,
    translate_batch,
    translate_image,
    translate_project,
    validate_translation,
)
from mcp_translate_img.config import AppConfig, StyleProfile, list_styles, load_style
from mcp_translate_img.errors import (
    ConfigError,
    InputValidationError,
    NotImplementedStageError,
    OcrUnavailableError,
    StyleProfileError,
    TranslateImgError,
)
from mcp_translate_img.models import (
    BoundingBox,
    ImageJob,
    InputKind,
    LanguageGuess,
    OcrResult,
    RegionType,
    RenderResult,
    TextGroup,
    TextRegion,
    TranslationUnit,
)

__version__ = "0.4.0"

__all__ = [
    "AnalysisReport",
    "AppConfig",
    "BoundingBox",
    "ConfigError",
    "ImageJob",
    "InputKind",
    "InputValidationError",
    "LanguageGuess",
    "NotImplementedStageError",
    "OcrResult",
    "OcrUnavailableError",
    "ProjectOptions",
    "ProjectReport",
    "RegionType",
    "RenderResult",
    "StyleProfile",
    "StyleProfileError",
    "TextGroup",
    "TextRegion",
    "TranslateImgError",
    "TranslationUnit",
    "__version__",
    "analyze_batch",
    "analyze_image",
    "export_translation",
    "list_styles",
    "load_style",
    "plan_job",
    "resume_project",
    "translate_analysis",
    "translate_batch",
    "translate_image",
    "translate_project",
    "validate_translation",
]
