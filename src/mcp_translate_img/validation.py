"""Validação de entradas e saídas, sem modificar nenhum arquivo.

Regras centrais:

* imagens são identificadas pelo **conteúdo** (Pillow lê só o cabeçalho, sem
  decodificar pixels), não pela extensão;
* limites de tamanho, pixels e quantidade de arquivos vêm de ``AppConfig``;
* ZIPs são inspecionados (nomes, symlinks, tamanho descompactado, razão de
  compressão) mas **não extraídos** — a extração segura é da Fase 2;
* a saída deve ser uma pasta separada: nunca o arquivo original, nunca a pasta
  que contém o original, nunca dentro da pasta de entrada.
"""

from __future__ import annotations

import hashlib
import logging
import stat
import warnings
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from PIL import Image, UnidentifiedImageError

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.models import ImageFormat, InputKind

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_PIL_FORMATS = {"PNG": ImageFormat.PNG, "JPEG": ImageFormat.JPEG, "WEBP": ImageFormat.WEBP}
# Razão de compressão acima da qual um membro de ZIP é tratado como bomba.
MAX_COMPRESSION_RATIO = 200


@dataclass(frozen=True, slots=True)
class ImageInfo:
    path: Path
    format: ImageFormat
    width: int
    height: int
    size_bytes: int


@dataclass(frozen=True, slots=True)
class InputInfo:
    """Resumo validado de uma entrada."""

    path: Path
    kind: InputKind
    image: ImageInfo | None = None
    members: tuple[str, ...] = field(default=())
    total_bytes: int = 0


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """SHA-256 em streaming (somente leitura)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_image(path: Path, config: AppConfig) -> ImageInfo:
    """Identifica formato e dimensões pelo cabeçalho e aplica os limites."""
    size = path.stat().st_size
    if size == 0:
        raise InputValidationError(f"arquivo vazio: {path}")
    if size > config.max_input_bytes:
        raise InputValidationError(
            f"{path} tem {size} bytes; limite configurado é {config.max_input_bytes}"
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path, formats=list(_PIL_FORMATS)) as img:
                fmt = _PIL_FORMATS[str(img.format)]
                width, height = img.size
    except (UnidentifiedImageError, KeyError) as exc:
        raise InputValidationError(
            f"{path} não é PNG, JPEG ou WEBP válido (conteúdo não reconhecido)"
        ) from exc
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise InputValidationError(f"{path} excede o limite de pixels do Pillow: {exc}") from exc
    except OSError as exc:
        raise InputValidationError(f"não foi possível ler {path}: {exc}") from exc

    if width <= 0 or height <= 0:
        raise InputValidationError(f"{path} tem dimensões inválidas: {width}x{height}")
    if width * height > config.max_image_pixels:
        raise InputValidationError(
            f"{path} tem {width}x{height} = {width * height} pixels; "
            f"limite configurado é {config.max_image_pixels}"
        )
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        logger.warning("extensão %r não corresponde ao conteúdo %s", path.suffix, fmt.value)
    return ImageInfo(path=path, format=fmt, width=width, height=height, size_bytes=size)


def _is_link(path: Path) -> bool:
    try:
        # Path.is_junction só existe a partir do Python 3.12.
        is_junction = getattr(path, "is_junction", None)
        return path.is_symlink() or bool(is_junction and is_junction())
    except OSError:
        return True


def _inspect_directory(path: Path, config: AppConfig) -> InputInfo:
    images: list[str] = []
    total = 0
    for item in sorted(path.rglob("*")):
        if _is_link(item):
            raise InputValidationError(f"links simbólicos não são aceitos na entrada: {item}")
        if not item.is_file() or item.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        images.append(item.relative_to(path).as_posix())
        total += item.stat().st_size
        if len(images) > config.max_files:
            raise InputValidationError(
                f"{path} contém mais de {config.max_files} imagens (limite configurado)"
            )
    if not images:
        raise InputValidationError(f"nenhuma imagem PNG/JPEG/WEBP encontrada em {path}")
    return InputInfo(path=path, kind=InputKind.DIRECTORY, members=tuple(images), total_bytes=total)


def check_zip_member_name(name: str) -> None:
    """Rejeita nomes absolutos, com unidade, com ``..`` ou com caracteres de controle."""
    if not name or "\x00" in name or any(ord(c) < 32 for c in name):
        raise InputValidationError(f"nome inválido no ZIP: {name!r}")
    normalized = name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if normalized.startswith("/") or (len(normalized) > 1 and normalized[1] == ":"):
        raise InputValidationError(f"caminho absoluto no ZIP: {name!r}")
    if ".." in pure.parts:
        raise InputValidationError(f"path traversal no ZIP: {name!r}")


def _inspect_zip(path: Path, config: AppConfig) -> InputInfo:
    size = path.stat().st_size
    if size > config.max_input_bytes:
        raise InputValidationError(
            f"{path} tem {size} bytes; limite configurado é {config.max_input_bytes}"
        )
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
    except (zipfile.BadZipFile, OSError) as exc:
        raise InputValidationError(f"{path} não é um ZIP válido: {exc}") from exc

    if len(infos) > config.max_files:
        raise InputValidationError(f"{path} tem {len(infos)} entradas; limite é {config.max_files}")
    images: list[str] = []
    seen: set[str] = set()
    total = 0
    for info in infos:
        check_zip_member_name(info.filename)
        if info.is_dir():
            continue
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise InputValidationError(f"symlink no ZIP não é aceito: {info.filename!r}")
        if info.flag_bits & 0x1:
            raise InputValidationError(f"ZIP criptografado não é suportado: {info.filename!r}")
        key = info.filename.replace("\\", "/").lower()
        if key in seen:
            raise InputValidationError(f"entrada duplicada no ZIP: {info.filename!r}")
        seen.add(key)
        if PurePosixPath(key).suffix not in SUPPORTED_EXTENSIONS:
            raise InputValidationError(f"arquivo inesperado no ZIP: {info.filename!r}")
        if info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
            raise InputValidationError(
                f"razão de compressão suspeita em {info.filename!r} "
                f"({info.file_size}/{info.compress_size})"
            )
        total += info.file_size
        if total > config.max_uncompressed_bytes:
            raise InputValidationError(
                f"conteúdo descompactado de {path} excede {config.max_uncompressed_bytes} bytes"
            )
        images.append(info.filename)
    if not images:
        raise InputValidationError(f"nenhuma imagem PNG/JPEG/WEBP encontrada em {path}")
    return InputInfo(path=path, kind=InputKind.ZIP, members=tuple(images), total_bytes=total)


def inspect_input(path: Path, config: AppConfig | None = None) -> InputInfo:
    """Valida uma entrada (imagem, pasta ou ZIP) sem alterá-la."""
    config = config or AppConfig()
    if not path.exists():
        raise InputValidationError(f"entrada não encontrada: {path}")
    if _is_link(path):
        raise InputValidationError(f"a entrada não pode ser link simbólico: {path}")
    resolved = path.resolve()
    if resolved.is_dir():
        return _inspect_directory(resolved, config)
    if not resolved.is_file():
        raise InputValidationError(f"entrada não é arquivo nem pasta: {path}")
    if zipfile.is_zipfile(resolved):
        return _inspect_zip(resolved, config)
    image = inspect_image(resolved, config)
    return InputInfo(path=resolved, kind=InputKind.IMAGE, image=image, total_bytes=image.size_bytes)


def _is_relative_to(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True


def validate_output(source: InputInfo, output: Path) -> Path:
    """Garante que a pasta de saída é separada da entrada. Retorna o caminho resolvido.

    Não cria a pasta: isso cabe à etapa que realmente gravar resultados.
    """
    out = output.resolve()
    if out == source.path:
        raise InputValidationError("a saída não pode ser a própria entrada")
    if out.exists() and not out.is_dir():
        raise InputValidationError(f"a saída deve ser uma pasta, mas {output} é um arquivo")
    if source.kind is InputKind.DIRECTORY and _is_relative_to(out, source.path):
        raise InputValidationError("a pasta de saída não pode ficar dentro da pasta de entrada")
    if source.kind in (InputKind.IMAGE, InputKind.ZIP) and out == source.path.parent:
        raise InputValidationError(
            "a pasta de saída deve ser separada da pasta que contém o original"
        )
    if _is_relative_to(source.path, out):
        raise InputValidationError("a entrada não pode ficar dentro da pasta de saída")
    return out
