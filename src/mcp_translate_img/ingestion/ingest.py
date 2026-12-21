"""Ingestão segura de imagem única, pasta ou ZIP.

Política:

* **Violação de segurança aborta a entrada inteira**: traversal, caminho
  absoluto, unidade, ADS, nome reservado, symlink/junction, colisão de nomes,
  limites de quantidade ou de bytes. Não existe "extrair o que der".
* **Imagem individual corrompida não aborta o lote**: vira um erro isolado no
  resultado, e as demais páginas seguem.
* ZIP é extraído membro a membro, em streaming, para um diretório temporário
  exclusivo, com nomes gerados pelo programa (``0001.png``…). O nome original
  só é usado como rótulo. Os bytes **reais** são contados durante a leitura,
  e a leitura aborta ao passar dos limites, sem confiar no tamanho declarado.
* O diretório temporário é removido ao sair do contexto (sucesso, erro ou
  ``KeyboardInterrupt``).
* Originais nunca são abertos para escrita.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import stat
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.ingestion.images import SUPPORTED_EXTENSIONS, ImageInfo, inspect_image
from mcp_translate_img.ingestion.paths import (
    MAX_DEPTH,
    CollisionGuard,
    ensure_inside,
    is_link_or_reparse_point,
    validate_relative_name,
)
from mcp_translate_img.models import InputKind
from mcp_translate_img.safe_output import safe_remove_tree

logger = logging.getLogger(__name__)

# Razão descompactado/compactado acima da qual um membro é tratado como bomba.
MAX_COMPRESSION_RATIO = 200
_CHUNK = 1024 * 1024
TEMP_PREFIX = "mcp-translate-img-"


def natural_key(name: str) -> tuple[tuple[int, int | str], ...]:
    """Ordenação natural: ``p2`` antes de ``p10``. Tuplas tipadas evitam comparar intxstr."""
    return tuple(
        (0, int(tok)) if tok.isdigit() else (1, tok.casefold())
        for tok in re.split(r"(\d+)", name)
        if tok
    )


@dataclass(frozen=True, slots=True)
class IngestedImage:
    """Imagem pronta para análise. ``path`` é somente leitura."""

    index: int
    id: str
    name: str
    path: Path
    sha256: str
    info: ImageInfo


@dataclass(frozen=True, slots=True)
class IngestError:
    index: int
    id: str
    name: str
    error: str


@dataclass(slots=True)
class IngestResult:
    source: Path
    kind: InputKind
    images: list[IngestedImage] = field(default_factory=list)
    errors: list[IngestError] = field(default_factory=list)
    total_bytes: int = 0
    work_dir: Path | None = None


@dataclass(frozen=True, slots=True)
class ScannedFile:
    """Entrada aprovada na varredura (ainda não decodificada)."""

    name: PurePosixPath
    size: int
    path: Path | None = None
    zip_info: zipfile.ZipInfo | None = None


# --------------------------------------------------------------------------- pastas


def scan_directory(root: Path, config: AppConfig) -> list[ScannedFile]:
    """Lista as imagens de uma pasta aplicando todas as regras de segurança e limites.

    Não segue links: symlinks e junctions (inclusive no Python 3.11) abortam.
    Arquivos com outras extensões são ignorados e registrados em log.
    """
    if is_link_or_reparse_point(root):
        raise InputValidationError(f"a pasta de entrada é link ou junction: {root}")
    guard = CollisionGuard()
    found: list[ScannedFile] = []
    total = 0
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise InputValidationError(f"profundidade de pastas excede {MAX_DEPTH}: {current}")
        try:
            entries = list(os.scandir(current))
        except OSError as exc:
            raise InputValidationError(f"não foi possível listar {current}: {exc}") from exc
        for entry in entries:
            path = Path(entry.path)
            if is_link_or_reparse_point(path):
                raise InputValidationError(f"links e junctions não são aceitos: {path}")
            st = entry.stat(follow_symlinks=False)
            if stat.S_ISDIR(st.st_mode):
                stack.append((path, depth + 1))
                continue
            if not stat.S_ISREG(st.st_mode):
                raise InputValidationError(f"entrada especial não suportada: {path}")
            if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                logger.info("ignorado (extensão não suportada): %s", path)
                continue
            relative = path.relative_to(root).as_posix()
            name = validate_relative_name(relative)
            guard.add(name, relative)
            if st.st_size > config.max_input_bytes:
                raise InputValidationError(
                    f"{relative} tem {st.st_size} bytes; limite por arquivo é "
                    f"{config.max_input_bytes}"
                )
            total += st.st_size
            if total > config.max_total_bytes:
                raise InputValidationError(
                    f"a pasta excede o limite total de {config.max_total_bytes} bytes"
                )
            found.append(ScannedFile(name=name, size=st.st_size, path=path))
            if len(found) > config.max_files:
                raise InputValidationError(
                    f"a pasta contém mais de {config.max_files} imagens (limite configurado)"
                )
    if not found:
        raise InputValidationError(f"nenhuma imagem PNG/JPEG/WEBP encontrada em {root}")
    found.sort(key=lambda f: natural_key(str(f.name)))
    return found


# --------------------------------------------------------------------------- ZIP


def scan_zip(path: Path, config: AppConfig) -> list[ScannedFile]:
    """Valida o diretório central do ZIP sem extrair nada.

    Os tamanhos declarados servem apenas como pré-filtro. A extração confere
    os bytes reais.
    """
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise InputValidationError(f"não foi possível ler {path}: {exc}") from exc
    if size > config.max_input_bytes:
        raise InputValidationError(
            f"{path.name} tem {size} bytes; limite por arquivo é {config.max_input_bytes}"
        )
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise InputValidationError(f"{path.name} não é um ZIP válido: {exc}") from exc

    if len(infos) > config.max_files:
        raise InputValidationError(
            f"{path.name} tem {len(infos)} entradas; limite é {config.max_files}"
        )
    guard = CollisionGuard()
    found: list[ScannedFile] = []
    declared_total = 0
    for info in infos:
        name = validate_relative_name(info.filename)
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise InputValidationError(f"symlink no ZIP não é aceito: {info.filename!r}")
        if info.is_dir():
            continue
        file_type = stat.S_IFMT(mode)
        if file_type and file_type != stat.S_IFREG:
            raise InputValidationError(f"entrada especial no ZIP: {info.filename!r}")
        if info.flag_bits & 0x1:
            raise InputValidationError(f"ZIP criptografado não é suportado: {info.filename!r}")
        if name.suffix.lower() not in SUPPORTED_EXTENSIONS:
            raise InputValidationError(f"arquivo inesperado no ZIP: {info.filename!r}")
        guard.add(name, info.filename)
        if info.file_size > config.max_input_bytes:
            raise InputValidationError(
                f"{info.filename!r} declara {info.file_size} bytes; limite por arquivo é "
                f"{config.max_input_bytes}"
            )
        if info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
            raise InputValidationError(
                f"razão de compressão suspeita em {info.filename!r} "
                f"({info.file_size}/{info.compress_size})"
            )
        declared_total += info.file_size
        if declared_total > config.max_total_bytes:
            raise InputValidationError(
                f"conteúdo descompactado de {path.name} excede {config.max_total_bytes} bytes"
            )
        found.append(ScannedFile(name=name, size=info.file_size, zip_info=info))
    if not found:
        raise InputValidationError(f"nenhuma imagem PNG/JPEG/WEBP encontrada em {path.name}")
    found.sort(key=lambda f: natural_key(str(f.name)))
    return found


def _extract_member(
    archive: zipfile.ZipFile,
    item: ScannedFile,
    target: Path,
    config: AppConfig,
    budget: int,
) -> tuple[int, str]:
    """Copia um membro em streaming para ``target`` (criação exclusiva).

    Retorna ``(bytes_reais, sha256)``. Aborta ao passar do limite por arquivo
    ou do orçamento restante do lote, contando os bytes efetivamente lidos.
    """
    assert item.zip_info is not None
    digest = hashlib.sha256()
    written = 0
    limit = min(config.max_input_bytes, budget)
    try:
        with archive.open(item.zip_info) as src, target.open("xb") as dst:
            while chunk := src.read(_CHUNK):
                written += len(chunk)
                if written > limit:
                    which = (
                        "limite por arquivo"
                        if written > config.max_input_bytes
                        else "limite total do lote"
                    )
                    raise InputValidationError(
                        f"{item.name} excedeu o {which} durante a extração "
                        f"({written} bytes reais lidos)"
                    )
                digest.update(chunk)
                dst.write(chunk)
    except FileExistsError as exc:
        raise InputValidationError(f"sobrescrita bloqueada: {target}") from exc
    except (zipfile.BadZipFile, EOFError, OSError, ValueError, NotImplementedError) as exc:
        raise InputValidationError(f"falha ao extrair {item.name}: {exc}") from exc
    if written != item.size:
        raise InputValidationError(
            f"{item.name}: tamanho real ({written}) difere do declarado ({item.size})"
        )
    return written, digest.hexdigest()


# --------------------------------------------------------------------------- API


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _image_id(index: int) -> str:
    return f"img-{index:04d}"


def _add_image(
    result: IngestResult, label: str, path: Path, sha256: str, config: AppConfig
) -> None:
    index = len(result.images) + len(result.errors) + 1
    try:
        info = inspect_image(path, config, decode=True)
    except InputValidationError as exc:
        logger.warning("imagem rejeitada: %s (%s)", label, exc)
        result.errors.append(
            IngestError(index=index, id=_image_id(index), name=label, error=str(exc))
        )
        return
    result.images.append(
        IngestedImage(
            index=index, id=_image_id(index), name=label, path=path, sha256=sha256, info=info
        )
    )


@contextmanager
def ingest(source: Path, config: AppConfig | None = None) -> Iterator[IngestResult]:
    """Prepara uma entrada para análise. Use como ``with ingest(p) as batch: ...``.

    Imagem única corrompida levanta ``InputValidationError``. Em lotes, imagens
    corrompidas viram ``IngestResult.errors``. Violações de segurança sempre
    levantam ``InputValidationError`` e nada é processado.
    """
    config = config or AppConfig()
    if not source.exists():
        raise InputValidationError(f"entrada não encontrada: {source}")
    if is_link_or_reparse_point(source):
        raise InputValidationError(f"a entrada não pode ser link ou junction: {source}")
    resolved = source.resolve()

    if resolved.is_dir():
        files = scan_directory(resolved, config)
        result = IngestResult(source=resolved, kind=InputKind.DIRECTORY)
        for item in files:
            assert item.path is not None
            result.total_bytes += item.size
            _add_image(result, str(item.name), item.path, _sha256(item.path), config)
        yield result
        return

    if not resolved.is_file():
        raise InputValidationError(f"entrada não é arquivo nem pasta: {source}")

    if zipfile.is_zipfile(resolved):
        files = scan_zip(resolved, config)
        # mkdtemp: nome imprevisível, criação atômica, 0700 no POSIX. A remoção
        # não segue links (safe_remove_tree), mesmo no Python 3.11 no Windows.
        # resolve(): no Windows o TEMP pode vir em nome curto 8.3 (RUNNER~1).
        work_dir = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX)).resolve()
        try:
            result = IngestResult(source=resolved, kind=InputKind.ZIP, work_dir=work_dir)
            try:
                with zipfile.ZipFile(resolved) as archive:
                    for number, item in enumerate(files, start=1):
                        target = ensure_inside(
                            work_dir, work_dir / f"{number:04d}{item.name.suffix.lower()}"
                        )
                        budget = config.max_total_bytes - result.total_bytes
                        written, sha = _extract_member(archive, item, target, config, budget)
                        result.total_bytes += written
                        _add_image(result, str(item.name), target, sha, config)
            except (zipfile.BadZipFile, OSError) as exc:
                raise InputValidationError(f"{resolved.name} inválido: {exc}") from exc
            yield result
        finally:
            safe_remove_tree(work_dir)
        return

    info = inspect_image(resolved, config, decode=True)
    result = IngestResult(source=resolved, kind=InputKind.IMAGE, total_bytes=info.size_bytes)
    result.images.append(
        IngestedImage(
            index=1,
            id=_image_id(1),
            name=resolved.name,
            path=resolved,
            sha256=_sha256(resolved),
            info=info,
        )
    )
    yield result
