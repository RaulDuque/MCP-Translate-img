"""Gravação transacional e segura na pasta de saída.

Garantias (Windows e Linux):

* **Nada é substituído antes do sucesso.** Os novos resultados são gravados
  numa pasta de preparo exclusiva (``mkdtemp``: nome imprevisível, criada
  atomicamente, permissão 0700 no POSIX) **dentro** da pasta de saída. Por
  estar no mesmo volume, as renomeações são atômicas. Só depois de validados
  eles substituem os anteriores.
* **Troca com diário.** Antes de mover qualquer arquivo, um ``journal.json``
  é gravado numa pasta de backup exclusiva, com a lista dos arquivos antigos
  e o SHA-256 dos novos. O arquivo principal (ex.: ``analysis.json``) é
  colocado **por último** e marca a troca como concluída. Se o processo
  morrer no meio, a próxima execução usa o diário: conclui a troca, se o
  arquivo principal novo já está no lugar, ou a desfaz, restaurando os
  antigos.
* **Só arquivos do programa são removidos ou movidos.** Quem diz o que é do
  programa é o chamador (nomes gerados, como ``diagnostics/img-0001.png``).
  Qualquer outro arquivo da pasta de saída é ignorado.
* **Links não são seguidos.** Pastas e arquivos administrados são
  inspecionados com ``lstat``. Symlink, junction ou outro reparse point no
  lugar de um deles aborta a operação antes de qualquer mudança. A remoção
  recursiva remove o *link*, nunca o alvo.
* **Arquivos existentes nunca são abertos para escrita.** Eles são
  renomeados para o backup e depois removidos. Por isso um hard link para um
  arquivo externo nunca altera o conteúdo do arquivo externo.
* **Execução concorrente** na mesma pasta de saída é bloqueada por uma trava
  de arquivo do sistema (``fcntl.flock`` / ``msvcrt.locking``), liberada
  automaticamente se o processo morrer.

Limite conhecido (documentado em ``docs/LIMITATIONS.md``): um processo do
**mesmo usuário** que troque pastas por links entre a verificação e a
renomeação (TOCTOU) não é totalmente evitável sem APIs relativas a
descritores de diretório, que o Windows não oferece no Python. A janela é
reduzida com verificações repetidas imediatamente antes de cada renomeação.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import stat
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from types import TracebackType
from typing import Any, BinaryIO, Literal

from mcp_translate_img.errors import OutputLockedError, OutputSafetyError

PREFIX = ".mcp-translate-img"
STAGING_PREFIX = PREFIX + "-staging-"
BACKUP_PREFIX = PREFIX + "-backup-"
LOCK_NAME = PREFIX + ".lock"
JOURNAL_NAME = "journal.json"
JOURNAL_VERSION = 1

_REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT
Kind = Literal["missing", "file", "dir", "link", "other"]


# --------------------------------------------------------------------- inspeção


def path_kind(path: Path) -> Kind:
    """Tipo do caminho **sem seguir links** (junctions contam como ``link``)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "missing"
    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE_POINT:
        return "link"
    if stat.S_ISREG(st.st_mode):
        return "file"
    if stat.S_ISDIR(st.st_mode):
        return "dir"
    return "other"


def require_real_dir(path: Path, what: str = "pasta") -> None:
    kind = path_kind(path)
    if kind == "link":
        raise OutputSafetyError(f"{what} é link, junction ou reparse point: {path}")
    if kind != "dir":
        raise OutputSafetyError(f"{what} não é uma pasta comum: {path}")


def require_file_or_missing(path: Path) -> bool:
    """``True`` se existe como arquivo comum; ``False`` se não existe; senão erro."""
    kind = path_kind(path)
    if kind == "missing":
        return False
    if kind == "file":
        return True
    raise OutputSafetyError(f"{path} existe mas não é um arquivo comum ({kind}); nada foi alterado")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------- remoção


def _remove_link(path: Path) -> None:
    """Remove o link em si (symlink de arquivo/pasta ou junction), nunca o alvo."""
    try:
        path.unlink()
    except (IsADirectoryError, PermissionError):
        path.rmdir()  # junction/symlink de pasta no Windows


def safe_remove_tree(path: Path) -> None:
    """Remove uma árvore criada pelo programa sem seguir links internos."""
    kind = path_kind(path)
    if kind == "missing":
        return
    if kind == "link":
        _remove_link(path)
    elif kind == "dir":
        with os.scandir(path) as entries:
            children = [Path(e.path) for e in entries]
        for child in children:
            safe_remove_tree(child)
        _retry(path.rmdir)
    else:
        _retry(path.unlink)


# ------------------------------------------------------------- movimentação


def _retry(action: Callable[[], object], attempts: int = 8) -> None:
    """No Windows, antivírus/indexador podem segurar o arquivo por instantes."""
    for attempt in range(attempts):
        try:
            action()
            return
        except PermissionError:
            if sys.platform != "win32" or attempt == attempts - 1:
                raise
            time.sleep(min(0.05 * 2**attempt, 1.0))


def _move(src: Path, dst: Path) -> None:
    """Renomeia ``src`` → ``dst`` exigindo que ``dst`` não exista (sem sobrescrever)."""
    if path_kind(dst) != "missing":
        raise OutputSafetyError(f"destino já existe, nada foi sobrescrito: {dst}")
    _retry(functools.partial(src.rename, dst))


def _ensure_dirs(root: Path, rel: str) -> None:
    """Cria as pastas intermediárias de ``rel`` sob ``root``, recusando links."""
    current = root
    for part in Path(rel).parts[:-1]:
        current = current / part
        if path_kind(current) == "missing":
            current.mkdir()
        require_real_dir(current, "pasta de saída intermediária")


def _check_rel(rel: str) -> str:
    parts = Path(rel).parts
    if not parts or Path(rel).is_absolute() or any(p in ("", ".", "..") for p in parts):
        raise OutputSafetyError(f"caminho relativo inválido: {rel!r}")
    return rel


# ------------------------------------------------------------------ trava


class OutputLock:
    """Trava exclusiva da pasta de saída (liberada se o processo morrer)."""

    def __init__(self, out_dir: Path) -> None:
        self.path = out_dir / LOCK_NAME
        self._fd: int | None = None

    def __enter__(self) -> OutputLock:
        if path_kind(self.path) not in ("missing", "file"):
            raise OutputSafetyError(f"{self.path} não é um arquivo comum")
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(self.path, flags, 0o600)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            raise OutputLockedError(
                f"outra execução está usando {self.path.parent}; aguarde terminar"
            ) from exc
        self._fd = fd
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


# ------------------------------------------------------------ transação


def create_staging(out_dir: Path) -> Path:
    """Pasta de preparo exclusiva e imprevisível dentro de ``out_dir``."""
    require_real_dir(out_dir, "pasta de saída")
    return Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=out_dir))


def write_new_file(path: Path, data: bytes) -> None:
    """Cria um arquivo novo (falha se já existir; nunca sobrescreve)."""
    with path.open("xb") as handle:
        handle.write(data)


def _read_journal(backup: Path) -> dict[str, Any] | None:
    journal = backup / JOURNAL_NAME
    if path_kind(journal) != "file":
        return None
    try:
        data = json.loads(journal.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != JOURNAL_VERSION:
        return None
    return data


def _finish_or_rollback(out_dir: Path, backup: Path) -> str:
    """Conclui ou desfaz uma troca interrompida, de forma idempotente."""
    journal = _read_journal(backup)
    if journal is None:
        # O diário é gravado antes de qualquer movimentação: sem diário válido,
        # nada foi movido. O backup só tem o que o próprio programa criou.
        safe_remove_tree(backup)
        return "discarded"
    primary = _check_rel(str(journal["primary"]))
    new: dict[str, str] = {_check_rel(k): str(v) for k, v in journal["new"].items()}
    old: list[str] = [_check_rel(str(r)) for r in journal["old"]]
    old_set = set(old)

    def moved_out(rel: str) -> bool:
        """O arquivo antigo de ``rel`` já saiu da pasta (está no backup)?"""
        return path_kind(backup / rel) == "file"

    target = out_dir / primary
    primary_is_new = path_kind(target) == "file" and sha256_of(target) == new.get(primary)
    if primary_is_new and (primary not in old_set or moved_out(primary)):
        safe_remove_tree(backup)
        return "completed"
    for rel, digest in new.items():
        if rel in old_set and not moved_out(rel):
            continue  # o que está no lugar é o antigo (mesmo que idêntico ao novo)
        placed = out_dir / rel
        if path_kind(placed) == "file" and sha256_of(placed) == digest:
            _retry(placed.unlink)
    for rel in old:
        saved = backup / rel
        if path_kind(saved) == "file" and path_kind(out_dir / rel) == "missing":
            _ensure_dirs(out_dir, rel)
            _move(saved, out_dir / rel)
    safe_remove_tree(backup)
    return "rolled_back"


def recover(out_dir: Path) -> list[str]:
    """Limpa preparos abandonados e resolve trocas interrompidas. Exige a trava."""
    notes: list[str] = []
    if path_kind(out_dir) != "dir":
        return notes
    with os.scandir(out_dir) as entries:
        names = sorted(e.name for e in entries)
    for name in names:
        path = out_dir / name
        if name.startswith(STAGING_PREFIX):
            safe_remove_tree(path)
            notes.append(f"preparo abandonado removido: {name}")
        elif name.startswith(BACKUP_PREFIX):
            result = _finish_or_rollback(out_dir, path) if path_kind(path) == "dir" else "link"
            if result == "link":
                safe_remove_tree(path)
            notes.append(f"troca interrompida {name}: {result}")
    return notes


def commit(
    out_dir: Path,
    staging: Path,
    *,
    old: Iterable[str],
    new: Iterable[str],
    primary: str,
    _before_move: Callable[[str], None] | None = None,
) -> None:
    """Substitui os arquivos ``old`` (do programa) pelos ``new`` preparados.

    ``primary`` precisa estar em ``new`` e é movido por último. Em qualquer
    exceção, inclusive ``KeyboardInterrupt``, a troca é desfeita.
    ``_before_move`` só existe para testes (simular falhas no meio).
    """
    old_list = [_check_rel(r) for r in old]
    new_list = [_check_rel(r) for r in new]
    if primary not in new_list:
        raise ValueError("primary precisa estar entre os novos arquivos")
    new_list = [r for r in new_list if r != primary] + [primary]
    require_real_dir(out_dir, "pasta de saída")
    require_real_dir(staging, "pasta de preparo")
    for rel in old_list:
        if path_kind(out_dir / rel) != "file":
            raise OutputSafetyError(f"arquivo anterior mudou durante a execução: {rel}")
    for rel in new_list:
        if path_kind(staging / rel) != "file":
            raise OutputSafetyError(f"arquivo preparado ausente: {rel}")
    digests = {rel: sha256_of(staging / rel) for rel in new_list}

    backup = Path(tempfile.mkdtemp(prefix=BACKUP_PREFIX, dir=out_dir))
    journal = {"version": JOURNAL_VERSION, "primary": primary, "old": old_list, "new": digests}
    write_new_file(
        backup / JOURNAL_NAME, json.dumps(journal, ensure_ascii=False, indent=2).encode("utf-8")
    )
    try:
        for rel in old_list:
            if _before_move:
                _before_move(f"old:{rel}")
            _ensure_dirs(backup, rel)
            _move(out_dir / rel, backup / rel)
        for rel in new_list:
            if _before_move:
                _before_move(f"new:{rel}")
            _ensure_dirs(out_dir, rel)
            _move(staging / rel, out_dir / rel)
    except BaseException:
        _finish_or_rollback(out_dir, backup)
        raise
    safe_remove_tree(backup)


def atomic_replace_file(target: Path, write: Callable[[BinaryIO], None]) -> None:
    """Grava ``target`` por arquivo temporário exclusivo + renomeação atômica.

    O temporário tem nome imprevisível (``mkstemp``) na mesma pasta. O destino
    pode não existir ou ser um arquivo comum. Link, junction ou pasta no lugar
    dele são recusados antes e de novo logo antes da troca. O conteúdo antigo
    nunca é aberto para escrita: a troca substitui a entrada da pasta.
    """
    require_file_or_missing(target)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".part", dir=target.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        require_file_or_missing(target)
        _retry(functools.partial(tmp.replace, target))
    finally:
        if path_kind(tmp) == "file":
            tmp.unlink()
