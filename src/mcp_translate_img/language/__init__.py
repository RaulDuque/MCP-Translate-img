"""Detecção local de idioma (Fase 2)."""

from mcp_translate_img.language.detect import (
    DEFAULT_LATIN_CANDIDATES,
    LanguageDetector,
    aggregate_languages,
    manual_language,
    script_profile,
)

__all__ = [
    "DEFAULT_LATIN_CANDIDATES",
    "LanguageDetector",
    "aggregate_languages",
    "manual_language",
    "script_profile",
]
