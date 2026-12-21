"""OCR local (Fase 2).

Nada aqui importa RapidOCR ou ONNX Runtime no nível do módulo: o motor só é
carregado ao construir ``RapidOcrEngine``.
"""

from mcp_translate_img.ocr.models import (
    CATALOG,
    DEFAULT_PROFILE,
    PROFILES,
    PreparedModels,
    default_models_dir,
    models_status,
    prepare_models,
    resolve_models,
)

__all__ = [
    "CATALOG",
    "DEFAULT_PROFILE",
    "PROFILES",
    "PreparedModels",
    "default_models_dir",
    "models_status",
    "prepare_models",
    "resolve_models",
]
