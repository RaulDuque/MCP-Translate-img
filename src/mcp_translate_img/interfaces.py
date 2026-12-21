"""Interfaces substituíveis das etapas do pipeline.

São ``typing.Protocol``: qualquer classe com os mesmos métodos serve, sem
herança. Implementações existentes (v0.2): ``ocr.rapid.RapidOcrEngine``
(``OcrEngine``) e ``language.LanguageDetector`` (``LanguageDetector``).
Tradução chegou na Fase 3; limpeza e renderização, na Fase 4 (``render``).

Regra de privacidade: implementações que enviam dados para fora da máquina
devem declarar ``is_remote = True``; o pipeline só as aceitará com
``AppConfig.allow_remote_providers`` ativo (opt-in explícito).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from PIL import Image

from mcp_translate_img.config import StyleProfile
from mcp_translate_img.models import OcrResult, RenderResult, TextRegion, TranslationUnit


@runtime_checkable
class Provider(Protocol):
    """Metadados comuns a todo provedor de etapa."""

    name: str
    is_remote: bool


@runtime_checkable
class TextDetector(Provider, Protocol):
    """Localiza regiões de texto/balões numa imagem (sem reconhecer o texto)."""

    def detect(self, image_path: Path) -> list[TextRegion]: ...


@runtime_checkable
class OcrEngine(Provider, Protocol):
    """Detecta e reconhece linhas de texto numa imagem já decodificada.

    As coordenadas de ``OcrResult.regions`` devem estar no espaço de pixels de
    ``image`` (sem rotação EXIF implícita). ``describe`` informa o motor, as
    versões e os modelos, para o manifesto.
    """

    def read(self, image: Image.Image) -> OcrResult: ...

    def describe(self) -> dict[str, Any]: ...


@runtime_checkable
class LanguageDetector(Provider, Protocol):
    """Estima o idioma de um texto. Retorna ``(tag, confiança)``; ``None`` se indeterminado."""

    def detect_language(self, text: str) -> tuple[str | None, float]: ...


@runtime_checkable
class Translator(Provider, Protocol):
    """Traduz unidades, aplicando o perfil de estilo quando fornecido."""

    def translate(
        self,
        units: Sequence[TranslationUnit],
        style: StyleProfile | None = None,
    ) -> list[TranslationUnit]: ...


@runtime_checkable
class TextRemover(Provider, Protocol):
    """Remove a tinta do texto original, limitada às máscaras; grava em ``destination``."""

    def remove(
        self, image_path: Path, regions: Sequence[TextRegion], destination: Path
    ) -> Path: ...


@runtime_checkable
class Renderer(Provider, Protocol):
    """Desenha as traduções na imagem limpa, gerando um novo arquivo."""

    def render(
        self,
        clean_image: Path,
        regions: Sequence[TextRegion],
        units: Sequence[TranslationUnit],
        destination: Path,
        style: StyleProfile | None = None,
    ) -> RenderResult: ...
