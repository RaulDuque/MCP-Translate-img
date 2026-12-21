"""Modelos de dados tipados do pipeline.

Todos os modelos são imutáveis (``frozen``) e validam seus invariantes na
construção. ``to_dict`` produz estruturas serializáveis em JSON, usadas no
manifesto e no modo ``--dry-run`` da CLI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

# Subconjunto prático de BCP 47: idioma (2 a 3 letras), script opcional (4 letras)
# e região opcional (2 letras ou 3 dígitos). Ex.: "en", "pt-BR", "zh-Hans", "es-419".
_LANGUAGE_TAG = re.compile(r"^[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|\d{3}))?$")


def normalize_language_tag(tag: str) -> str:
    """Normaliza a capitalização de uma tag de idioma e a valida.

    ``"PT-br"`` → ``"pt-BR"``; ``"zh-hans"`` → ``"zh-Hans"``.

    Raises:
        ValueError: se a tag não seguir o subconjunto de BCP 47 aceito.
    """
    parts = tag.strip().replace("_", "-").split("-")
    if not parts or not parts[0]:
        raise ValueError(f"tag de idioma inválida: {tag!r}")
    normalized = [parts[0].lower()]
    for part in parts[1:]:
        if len(part) == 4 and part.isalpha():
            normalized.append(part.capitalize())
        else:
            normalized.append(part.upper())
    result = "-".join(normalized)
    if not _LANGUAGE_TAG.match(result):
        raise ValueError(f"tag de idioma inválida: {tag!r} (exemplos: 'en', 'pt-BR', 'zh-Hans')")
    return result


class InputKind(StrEnum):
    """Tipo de entrada aceito pelo pipeline."""

    IMAGE = "image"
    DIRECTORY = "directory"
    ZIP = "zip"


class ImageFormat(StrEnum):
    """Formatos de imagem suportados, identificados pelo conteúdo (magic bytes)."""

    PNG = "png"
    JPEG = "jpeg"
    WEBP = "webp"


class RegionType(StrEnum):
    """Classificação de uma região de texto. ``UNKNOWN`` quando não há evidência."""

    SPEECH = "speech"
    THOUGHT = "thought"
    NARRATION = "narration"
    SFX = "sfx"  # onomatopeia
    SIGN = "sign"  # texto do cenário
    UNKNOWN = "unknown"


class Emotion(StrEnum):
    """Metadado emocional opcional (ex.: grito). Nunca impresso literalmente na imagem."""

    NONE = "none"
    SHOUT = "shout"
    MELANCHOLY = "melancholy"


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Retângulo alinhado aos eixos, em pixels, com origem no canto superior esquerdo."""

    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.x < 0 or self.y < 0:
            raise ValueError(f"coordenadas negativas: ({self.x}, {self.y})")
        if self.width <= 0 or self.height <= 0:
            raise ValueError(f"dimensões devem ser positivas: {self.width}x{self.height}")

    @property
    def area(self) -> int:
        return self.width * self.height

    def contains(self, other: BoundingBox) -> bool:
        """Indica se ``other`` está inteiramente dentro desta caixa."""
        return (
            other.x >= self.x
            and other.y >= self.y
            and other.x + other.width <= self.x + self.width
            and other.y + other.height <= self.y + self.height
        )

    def to_dict(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}


def _check_confidence(value: float | None, name: str = "confidence") -> None:
    if value is not None and not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} deve estar entre 0 e 1, recebido {value}")


@dataclass(frozen=True, slots=True, kw_only=True)
class ImageJob:
    """Trabalho de tradução de uma imagem (ou lote) já validado.

    ``source_language`` é ``None`` quando deve ser detectado automaticamente.
    """

    source: Path
    input_kind: InputKind
    output: Path
    target_language: str
    source_language: str | None = None
    style_id: str | None = None
    image_format: ImageFormat | None = None
    width: int | None = None
    height: int | None = None
    sha256: str | None = None
    options: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "target_language", normalize_language_tag(self.target_language))
        if self.source_language is not None:
            object.__setattr__(
                self, "source_language", normalize_language_tag(self.source_language)
            )
        if self.input_kind is InputKind.IMAGE and self.image_format is None:
            raise ValueError("ImageJob de imagem única exige image_format")
        if (self.width is None) != (self.height is None):
            raise ValueError("width e height devem ser informados juntos")
        if (
            self.width is not None
            and self.height is not None
            and (self.width <= 0 or self.height <= 0)
        ):
            raise ValueError("dimensões da imagem devem ser positivas")

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": str(self.source),
            "input_kind": self.input_kind.value,
            "output": str(self.output),
            "target_language": self.target_language,
            "source_language": self.source_language,
            "style_id": self.style_id,
            "image_format": self.image_format.value if self.image_format else None,
            "width": self.width,
            "height": self.height,
            "sha256": self.sha256,
            "options": dict(self.options),
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class TextRegion:
    """Região de texto detectada numa imagem.

    No OCR, cada região é uma **linha** de texto bruta, como o motor a
    devolveu. ``polygon`` traz o quadrilátero original, quando existe.
    ``group_id`` aponta o ``TextGroup`` heurístico. ``bubble_id`` fica reservado
    para uma detecção real de balões (ainda inexistente) e permanece ``None``.
    """

    id: str
    bbox: BoundingBox
    text: str = ""
    polygon: tuple[tuple[int, int], ...] = ()
    language: str | None = None
    confidence: float | None = None
    reading_order: int | None = None
    region_type: RegionType = RegionType.UNKNOWN
    emotion: Emotion = Emotion.NONE
    bubble_id: str | None = None
    group_id: str | None = None
    orientation: str = "horizontal"

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("TextRegion exige id não vazio")
        if self.orientation not in ORIENTATIONS:
            raise ValueError(f"orientation inválida: {self.orientation!r}")
        if self.polygon and len(self.polygon) < 3:
            raise ValueError("polígono precisa de pelo menos 3 pontos")
        _check_confidence(self.confidence)
        if self.language is not None:
            object.__setattr__(self, "language", normalize_language_tag(self.language))
        if self.reading_order is not None and self.reading_order < 0:
            raise ValueError("reading_order não pode ser negativo")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "bbox": self.bbox.to_dict(),
            "text": self.text,
            "polygon": [list(p) for p in self.polygon],
            "language": self.language,
            "confidence": self.confidence,
            "reading_order": self.reading_order,
            "region_type": self.region_type.value,
            "emotion": self.emotion.value,
            "bubble_id": self.bubble_id,
            "group_id": self.group_id,
            "orientation": self.orientation,
        }


UNDETERMINED_LANGUAGE = "und"
ORIENTATIONS = ("horizontal", "vertical")


@dataclass(frozen=True, slots=True, kw_only=True)
class LanguageGuess:
    """Resultado da detecção de idioma.

    ``language == "und"`` significa indeterminado: a detecção recusou-se a
    adivinhar (texto curto, nome próprio, onomatopeia ou confiança baixa) e
    ``reason`` explica o motivo. ``method="manual"`` indica ``--from``.
    """

    language: str
    confidence: float | None = None
    method: str = "none"
    reason: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "language", normalize_language_tag(self.language))
        _check_confidence(self.confidence)

    @property
    def is_determined(self) -> bool:
        return self.language != UNDETERMINED_LANGUAGE

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "confidence": self.confidence,
            "method": self.method,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class TextGroup:
    """Agrupamento **heurístico** de linhas que provavelmente formam um bloco.

    Não é detecção de balão: ``method`` identifica a heurística usada.
    """

    id: str
    region_ids: tuple[str, ...]
    bbox: BoundingBox
    text: str
    reading_order: int
    orientation: str = "horizontal"
    language: LanguageGuess = field(
        default_factory=lambda: LanguageGuess(language=UNDETERMINED_LANGUAGE)
    )
    confidence: float | None = None
    method: str = "heuristic_proximity_v1"

    def __post_init__(self) -> None:
        if not self.region_ids:
            raise ValueError("TextGroup exige ao menos uma região")
        if self.orientation not in ORIENTATIONS:
            raise ValueError(f"orientation inválida: {self.orientation!r}")
        _check_confidence(self.confidence)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "region_ids": list(self.region_ids),
            "text": self.text,
            "bbox": self.bbox.to_dict(),
            "reading_order": self.reading_order,
            "orientation": self.orientation,
            "language": self.language.to_dict(),
            "confidence": self.confidence,
            "method": self.method,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class OcrResult:
    """Saída bruta de um motor OCR para uma imagem (coordenadas em pixels do original)."""

    regions: tuple[TextRegion, ...]
    width: int
    height: int
    elapsed_seconds: float
    engine: dict[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class TranslationUnit:
    """Unidade lógica de tradução: uma ou mais regiões do mesmo balão.

    ``translation`` é ``None`` enquanto a unidade não foi traduzida — nunca uma
    cópia do original disfarçada de tradução.
    """

    region_ids: tuple[str, ...]
    source_text: str
    source_language: str
    target_language: str
    translation: str | None = None
    applied_rules: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    confidence: float | None = None

    def __post_init__(self) -> None:
        if not self.region_ids:
            raise ValueError("TranslationUnit exige ao menos uma região")
        if len(set(self.region_ids)) != len(self.region_ids):
            raise ValueError("region_ids contém ids repetidos")
        object.__setattr__(self, "source_language", normalize_language_tag(self.source_language))
        object.__setattr__(self, "target_language", normalize_language_tag(self.target_language))
        _check_confidence(self.confidence)

    @property
    def is_translated(self) -> bool:
        return self.translation is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "region_ids": list(self.region_ids),
            "source_text": self.source_text,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "translation": self.translation,
            "applied_rules": list(self.applied_rules),
            "notes": list(self.notes),
            "confidence": self.confidence,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class RenderResult:
    """Resultado da composição de uma imagem traduzida.

    ``pixels_changed_outside_mask`` mede alterações fora das máscaras de texto;
    o valor esperado é 0 e qualquer outro número exige revisão.
    """

    source: Path
    destination: Path
    processed_region_ids: tuple[str, ...] = ()
    mask_paths: tuple[Path, ...] = ()
    warnings: tuple[str, ...] = ()
    overflow_region_ids: tuple[str, ...] = ()
    pixels_changed_outside_mask: int = 0
    metrics: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.source.resolve() == self.destination.resolve():
            raise ValueError(
                "destination não pode ser o arquivo original (originais são imutáveis)"
            )
        if self.pixels_changed_outside_mask < 0:
            raise ValueError("pixels_changed_outside_mask não pode ser negativo")
        unknown = set(self.overflow_region_ids) - set(self.processed_region_ids)
        if unknown:
            raise ValueError(f"overflow em regiões não processadas: {sorted(unknown)}")

    @property
    def needs_review(self) -> bool:
        return bool(self.warnings or self.overflow_region_ids or self.pixels_changed_outside_mask)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": str(self.source),
            "destination": str(self.destination),
            "processed_region_ids": list(self.processed_region_ids),
            "mask_paths": [str(p) for p in self.mask_paths],
            "warnings": list(self.warnings),
            "overflow_region_ids": list(self.overflow_region_ids),
            "pixels_changed_outside_mask": self.pixels_changed_outside_mask,
            "metrics": dict(self.metrics),
            "needs_review": self.needs_review,
        }
