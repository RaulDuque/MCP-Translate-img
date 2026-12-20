"""As interfaces são Protocols: classes independentes as satisfazem sem herança.

Os dublês abaixo existem só para verificar o contrato; não são implementações.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from mcp_translate_img.config import StyleProfile
from mcp_translate_img.interfaces import (
    LanguageDetector,
    OcrEngine,
    Provider,
    Renderer,
    TextDetector,
    TextRemover,
    Translator,
)
from mcp_translate_img.models import TextRegion, TranslationUnit


class _TranslatorDouble:
    name = "double"
    is_remote = False

    def translate(
        self, units: Sequence[TranslationUnit], style: StyleProfile | None = None
    ) -> list[TranslationUnit]:
        return list(units)


class _DetectorDouble:
    name = "det"
    is_remote = False

    def detect(self, image_path: Path) -> list[TextRegion]:
        return []


def test_structural_conformance() -> None:
    assert isinstance(_TranslatorDouble(), Translator)
    assert isinstance(_TranslatorDouble(), Provider)
    assert isinstance(_DetectorDouble(), TextDetector)


def test_non_conforming_objects_rejected() -> None:
    assert not isinstance(_DetectorDouble(), Translator)
    assert not isinstance(_TranslatorDouble(), OcrEngine)
    for proto in (LanguageDetector, Renderer, TextRemover):
        assert not isinstance(object(), proto)
