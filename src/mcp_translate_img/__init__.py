"""MCP Translate IMG — Andvarion Forge.

Fase 1 (fundação): modelos tipados, interfaces substituíveis, configuração,
perfis de estilo, validação de entrada/saída e CLI. O motor de tradução
(OCR, tradução, limpeza e renderização) **ainda não está implementado**.
"""

from mcp_translate_img.api import plan_job, translate_batch, translate_image
from mcp_translate_img.config import AppConfig, StyleProfile, list_styles, load_style
from mcp_translate_img.errors import (
    ConfigError,
    InputValidationError,
    NotImplementedStageError,
    StyleProfileError,
    TranslateImgError,
)
from mcp_translate_img.models import (
    BoundingBox,
    ImageJob,
    InputKind,
    RegionType,
    RenderResult,
    TextRegion,
    TranslationUnit,
)

__version__ = "0.1.0"

__all__ = [
    "AppConfig",
    "BoundingBox",
    "ConfigError",
    "ImageJob",
    "InputKind",
    "InputValidationError",
    "NotImplementedStageError",
    "RegionType",
    "RenderResult",
    "StyleProfile",
    "StyleProfileError",
    "TextRegion",
    "TranslateImgError",
    "TranslationUnit",
    "__version__",
    "list_styles",
    "load_style",
    "plan_job",
    "translate_batch",
    "translate_image",
]
