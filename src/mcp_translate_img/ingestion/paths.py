"""Regras de nomes e caminhos para entradas não confiáveis (ZIP e pastas).

Toda entrada é tratada como hostil. As regras valem em qualquer sistema
operacional: um ZIP montado no Linux é rejeitado aqui do mesmo jeito que seria
perigoso no Windows.
"""

from __future__ import annotations

import os
import re
import stat
import unicodedata
from pathlib import Path, PurePosixPath

from mcp_translate_img.errors import InputValidationError

# Nomes de dispositivo do Windows; perigosos com qualquer extensão ("CON.png").
# Inclui os dígitos sobrescritos ¹²³, que o Windows também trata como dispositivo.
_RESERVED_BASE = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
_RESERVED_NUMBERED = re.compile(r"^(COM|LPT)[1-9¹²³]$")
_FORBIDDEN_CHARS = set('<>:"|?*')
MAX_COMPONENT_LENGTH = 255
MAX_PATH_LENGTH = 1024
MAX_DEPTH = 32

# FILE_ATTRIBUTE_REPARSE_POINT (Windows): cobre symlinks, junctions e outros
# pontos de reanálise, inclusive no Python 3.11, que não tem Path.is_junction.
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def is_reserved_windows_name(component: str) -> bool:
    """Verdadeiro para ``CON``, ``nul.txt``, ``COM1.png``, ``LPT¹`` etc."""
    stem = component.split(".", 1)[0].rstrip(" ").upper()
    return stem in _RESERVED_BASE or bool(_RESERVED_NUMBERED.match(stem))


def validate_relative_name(name: str) -> PurePosixPath:
    """Valida um caminho relativo vindo de ZIP ou pasta e o devolve normalizado (NFC).

    Rejeita: vazio, caracteres de controle, caminhos absolutos, unidades
    (``C:``), UNC (``\\\\server``), ``..``, ``.`` e componentes vazios,
    Alternate Data Streams (``:`` em qualquer posição), caracteres proibidos no
    Windows, nomes reservados, ponto/espaço no fim do componente e nomes ou
    profundidades excessivas.

    Raises:
        InputValidationError: com o motivo específico.
    """
    if not name:
        raise InputValidationError("nome vazio")
    if any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise InputValidationError(f"caractere de controle no nome: {name!r}")
    normalized = unicodedata.normalize("NFC", name.replace("\\", "/"))
    if len(normalized) > MAX_PATH_LENGTH:
        raise InputValidationError(f"caminho longo demais ({len(normalized)} caracteres)")
    if normalized.startswith("/"):
        raise InputValidationError(f"caminho absoluto ou UNC: {name!r}")
    if len(normalized) >= 2 and normalized[1] == ":":
        raise InputValidationError(f"caminho com unidade de disco: {name!r}")
    # Diretório final ("pasta/") é aceito pelo chamador; aqui só o caminho.
    parts = normalized.rstrip("/").split("/")
    if len(parts) > MAX_DEPTH:
        raise InputValidationError(f"profundidade excessiva ({len(parts)} níveis): {name!r}")
    for part in parts:
        if part in ("", ".", ".."):
            label = "path traversal" if part == ".." else "componente vazio ou '.'"
            raise InputValidationError(f"{label} no caminho: {name!r}")
        if ":" in part:
            raise InputValidationError(f"Alternate Data Stream ou ':' no nome: {name!r}")
        bad = _FORBIDDEN_CHARS & set(part)
        if bad:
            raise InputValidationError(f"caracteres proibidos {sorted(bad)} em {name!r}")
        if part.endswith((".", " ")):
            raise InputValidationError(f"componente termina com ponto ou espaço: {name!r}")
        if is_reserved_windows_name(part):
            raise InputValidationError(f"nome reservado do Windows: {name!r}")
        if len(part) > MAX_COMPONENT_LENGTH:
            raise InputValidationError(f"componente longo demais em {name!r}")
    return PurePosixPath(*parts)


def collision_key(path: PurePosixPath) -> str:
    """Chave para detectar colisões: NFKC + casefold.

    ``Página.png`` (NFC), ``Página.png`` (NFD), ``PÁGINA.PNG`` e ``page.png``
    escrito com letras de largura total (U+FF41…) colidem, como colidiriam num
    sistema de arquivos que ignora maiúsculas ou normaliza Unicode (NTFS, APFS).
    """
    return unicodedata.normalize("NFKC", str(path)).casefold()


class CollisionGuard:
    """Registra caminhos e rejeita colisões após normalização."""

    def __init__(self) -> None:
        self._files: dict[str, str] = {}
        self._dirs: dict[str, str] = {}

    def add(self, path: PurePosixPath, original: str) -> None:
        """Registra um arquivo. Rejeita arquivoxarquivo e arquivoxpasta equivalentes."""
        key = collision_key(path)
        clash = self._files.get(key) or self._dirs.get(key)
        if clash is not None:
            raise InputValidationError(
                f"colisão de nomes após normalização: {original!r} e {clash!r}"
            )
        parent_keys = [collision_key(p) for p in path.parents if str(p) != "."]
        for pkey in parent_keys:
            if pkey in self._files:
                raise InputValidationError(
                    f"{original!r} usa como pasta o nome do arquivo {self._files[pkey]!r}"
                )
        self._files[key] = original
        for pkey in parent_keys:
            self._dirs.setdefault(pkey, original)


def is_link_or_reparse_point(path: Path) -> bool:
    """Detecta symlink, junction ou qualquer ponto de reanálise, sem segui-lo.

    Funciona no Python 3.11 (sem ``Path.is_junction``) via ``st_file_attributes``.
    Em caso de erro de leitura, assume o pior (``True``).
    """
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    attributes = getattr(st, "st_file_attributes", 0)
    return bool(attributes & _FILE_ATTRIBUTE_REPARSE_POINT)


def ensure_inside(root: Path, candidate: Path) -> Path:
    """Garante que ``candidate`` resolvido está dentro de ``root`` resolvido."""
    root_resolved = root.resolve()
    resolved = candidate.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise InputValidationError(f"caminho escapa do diretório de destino: {candidate}")
    return resolved
