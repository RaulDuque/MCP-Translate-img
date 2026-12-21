"""MCP Translate IMG — Andvarion Forge.

Fase 2 (v0.2): ingestão segura (imagem, pasta, ZIP), OCR local
(RapidOCR/ONNX Runtime CPU, extra ``[ocr]``), detecção local de idioma,
agrupamento heurístico e análise em JSON (``analyze_image``/``analyze_batch``).
Tradução, limpeza e renderização **ainda não estão implementadas**.

Importar este pacote não carrega OCR nem modelos.
"""

from mcp_translate_img.analysis import AnalysisReport, analyze_batch, analyze_image
from mcp_translate_img.api import plan_job, translate_batch, translate_image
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

__version__ = "0.2.0"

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
    "list_styles",
    "load_style",
    "plan_job",
    "translate_batch",
    "translate_image",
]
