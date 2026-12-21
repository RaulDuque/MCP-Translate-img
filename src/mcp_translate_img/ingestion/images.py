"""Inspeção e carregamento de imagens com Pillow.

A ordem é sempre: tamanho do arquivo → cabeçalho (formato e dimensões) →
limite de pixels → decodificação completa. A decodificação só acontece depois
que o limite de pixels foi verificado, o que bloqueia bombas de descompressão
antes de alocar memória.
"""

from __future__ import annotations

import struct
import warnings
import zlib
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageFile, UnidentifiedImageError

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.models import ImageFormat

SUPPORTED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_PIL_FORMATS = {"PNG": ImageFormat.PNG, "JPEG": ImageFormat.JPEG, "WEBP": ImageFormat.WEBP}
_EXIF_ORIENTATION = 0x0112


@dataclass(frozen=True, slots=True)
class ImageInfo:
    path: Path
    format: ImageFormat
    width: int
    height: int
    size_bytes: int
    decoded: bool = False
    warnings: tuple[str, ...] = ()


def inspect_image(path: Path, config: AppConfig, *, decode: bool = True) -> ImageInfo:
    """Identifica formato e dimensões pelo conteúdo e, se ``decode``, decodifica tudo.

    Raises:
        InputValidationError: arquivo vazio, grande demais, formato não suportado,
            pixels acima do limite, dados truncados ou corrompidos.
    """
    if ImageFile.LOAD_TRUNCATED_IMAGES:  # pragma: no cover - proteção contra configuração global
        raise InputValidationError("Pillow configurado para aceitar imagens truncadas")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise InputValidationError(f"não foi possível ler {path}: {exc}") from exc
    if size == 0:
        raise InputValidationError(f"arquivo vazio: {path.name}")
    if size > config.max_input_bytes:
        raise InputValidationError(
            f"{path.name} tem {size} bytes; limite por arquivo é {config.max_input_bytes}"
        )

    notes: list[str] = []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path, formats=list(_PIL_FORMATS)) as img:
                fmt = _PIL_FORMATS[str(img.format)]
                width, height = img.size
                if width <= 0 or height <= 0:
                    raise InputValidationError(f"{path.name} tem dimensões inválidas")
                if width * height > config.max_image_pixels:
                    raise InputValidationError(
                        f"{path.name} tem {width}x{height} = {width * height} pixels; "
                        f"limite configurado é {config.max_image_pixels}"
                    )
                if getattr(img, "n_frames", 1) > 1:
                    notes.append("imagem com vários quadros: só o primeiro é analisado")
                orientation = img.getexif().get(_EXIF_ORIENTATION, 1)
                if orientation not in (1, None):
                    notes.append(
                        f"EXIF Orientation={orientation} ignorado: coordenadas referem-se "
                        "aos pixels armazenados, não à exibição rotacionada"
                    )
                if decode:
                    img.load()
    except InputValidationError:
        raise
    except (UnidentifiedImageError, KeyError) as exc:
        raise InputValidationError(
            f"{path.name} não é PNG, JPEG ou WEBP válido (conteúdo não reconhecido)"
        ) from exc
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise InputValidationError(f"{path.name} excede o limite de pixels: {exc}") from exc
    except (OSError, SyntaxError, ValueError, EOFError, struct.error, zlib.error) as exc:
        # Pillow sinaliza dados truncados/corrompidos com vários tipos de exceção,
        # inclusive struct.error ao ler EXIF de um PNG truncado (regressão da Fase 2).
        raise InputValidationError(f"{path.name} está corrompida ou truncada: {exc}") from exc

    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        notes.append(f"extensão {path.suffix!r} não corresponde ao conteúdo {fmt.value}")
    return ImageInfo(
        path=path,
        format=fmt,
        width=width,
        height=height,
        size_bytes=size,
        decoded=decode,
        warnings=tuple(notes),
    )


def load_rgb(path: Path) -> Image.Image:
    """Carrega o primeiro quadro como RGB. Transparência é composta sobre branco.

    O arquivo é aberto somente para leitura; a imagem devolvida é uma cópia em
    memória, desacoplada do arquivo original.
    """
    with Image.open(path, formats=list(_PIL_FORMATS)) as img:
        img.seek(0)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            return Image.alpha_composite(background, rgba).convert("RGB")
        return img.convert("RGB")
