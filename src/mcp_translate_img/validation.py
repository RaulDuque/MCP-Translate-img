"""Validação de entradas e saídas sem modificar nenhum arquivo (usada pelo ``--dry-run``).

Desde a v0.2 as regras ficam em ``mcp_translate_img.ingestion`` e este módulo
reaproveita as mesmas varreduras: o ``--dry-run`` aplica exatamente as
validações de segurança da análise real, mas sem extrair ZIP, sem decodificar
as páginas de um lote e sem carregar modelos.
"""

from __future__ import annotations

import hashlib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.ingestion.images import SUPPORTED_EXTENSIONS, ImageInfo, inspect_image
from mcp_translate_img.ingestion.ingest import MAX_COMPRESSION_RATIO, scan_directory, scan_zip
from mcp_translate_img.ingestion.paths import is_link_or_reparse_point, validate_relative_name
from mcp_translate_img.models import InputKind

__all__ = [
    "MAX_COMPRESSION_RATIO",
    "SUPPORTED_EXTENSIONS",
    "ImageInfo",
    "InputInfo",
    "check_zip_member_name",
    "inspect_image",
    "inspect_input",
    "sha256_file",
    "validate_output",
]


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


def check_zip_member_name(name: str) -> None:
    """Compatibilidade v0.1: valida um nome de membro (veja ``validate_relative_name``)."""
    validate_relative_name(name)


def inspect_input(path: Path, config: AppConfig | None = None) -> InputInfo:
    """Valida uma entrada (imagem, pasta ou ZIP) sem alterá-la nem extrair nada."""
    config = config or AppConfig()
    if not path.exists():
        raise InputValidationError(f"entrada não encontrada: {path}")
    if is_link_or_reparse_point(path):
        raise InputValidationError(f"a entrada não pode ser link ou junction: {path}")
    resolved = path.resolve()
    if resolved.is_dir():
        files = scan_directory(resolved, config)
        return InputInfo(
            path=resolved,
            kind=InputKind.DIRECTORY,
            members=tuple(str(f.name) for f in files),
            total_bytes=sum(f.size for f in files),
        )
    if not resolved.is_file():
        raise InputValidationError(f"entrada não é arquivo nem pasta: {path}")
    if zipfile.is_zipfile(resolved):
        files = scan_zip(resolved, config)
        return InputInfo(
            path=resolved,
            kind=InputKind.ZIP,
            members=tuple(str(f.name) for f in files),
            total_bytes=sum(f.size for f in files),
        )
    image = inspect_image(resolved, config, decode=True)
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
    if out.exists() and is_link_or_reparse_point(out):
        raise InputValidationError(f"a pasta de saída não pode ser link ou junction: {output}")
    if source.kind is InputKind.DIRECTORY and _is_relative_to(out, source.path):
        raise InputValidationError("a pasta de saída não pode ficar dentro da pasta de entrada")
    if source.kind in (InputKind.IMAGE, InputKind.ZIP) and out == source.path.parent:
        raise InputValidationError(
            "a pasta de saída deve ser separada da pasta que contém o original"
        )
    if _is_relative_to(source.path, out):
        raise InputValidationError("a entrada não pode ficar dentro da pasta de saída")
    return out
