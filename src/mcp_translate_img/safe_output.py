"""Gravação transacional e segura na pasta de saída.

Garantias (Windows e Linux):

* **Nada é substituído antes do sucesso.** Os novos resultados são gravados
  numa pasta de preparo exclusiva (``mkdtemp``: nome imprevisível, criada
  atomicamente, 0700 no POSIX) **dentro** da pasta de saída. Por estar no
  mesmo volume, as renomeações são atômicas. Só depois de validados eles
  substituem os anteriores.
* **Propriedade comprovada, não presumida.** Toda pasta de trabalho
  (preparo/backup) recebe, logo ao ser criada, um marcador
  ``.mcp-translate-img-workdir.json`` com esquema, tipo, nome da própria
  pasta e um token aleatório. O prefixo do nome **não** prova nada: pasta com
  prefixo reservado sem marcador válido é preservada e sinalizada, nunca
  apagada.
* **Troca com diário durável.** Antes de mover qualquer arquivo, o
  ``journal.json`` é gravado no backup com ``flush`` + ``fsync`` (e ``fsync``
  da pasta no POSIX). Ele registra o token do backup, o SHA-256 de cada
  arquivo antigo e de cada novo. O arquivo principal (ex.: ``analysis.json``)
  é colocado **por último**.
* **Recuperação conservadora.** Na próxima execução, o diário é validado
  integralmente: esquema, token, caminhos administrados, SHA-256 e ausência
  de links intermediários. A troca é concluída ou desfeita **e verificada**
  antes de o backup ser removido. Diário ausente, corrompido ou inválido com
  arquivos no backup, conteúdo divergente, destino ocupado por arquivo
  desconhecido ou links no caminho: o backup é **preservado**, a situação é
  relatada e a análise é bloqueada até recuperação manual
  (``OutputRecoveryError``). O único backup sem diário que pode ser removido
  é o que não contém nenhum arquivo além do marcador.
* **Só arquivos administrados são removidos ou movidos.** O chamador define
  quais caminhos relativos são do programa (predicado ``managed``). Os
  caminhos do diário e da troca são conferidos contra esse predicado.
* **Links não são seguidos.** Inspeção com ``lstat``; symlink, junction ou
  reparse point como componente intermediário ou final é recusado. A remoção
  recursiva remove o *link*, nunca o alvo.
* **Arquivos existentes nunca são abertos para escrita**: são renomeados.
  Hard links para arquivos externos não alteram o conteúdo externo.
* **Execução concorrente** na mesma pasta é bloqueada por trava do sistema
  (``fcntl.flock`` / ``msvcrt.locking``), liberada se o processo morrer.

Durabilidade (documentada em ``docs/LIMITATIONS.md``, L15/L16):

* **Encerramento do processo** (exceção, Ctrl+C, ``kill``, travamento): o
  diário e o marcador são gravados e sincronizados antes de qualquer
  movimentação, então a recuperação na próxima execução é determinística.
* **Perda abrupta de energia / falha do SO**: depende do sistema de arquivos.
  No POSIX, ``fsync`` dos arquivos e das pastas envolvidas reduz a janela,
  mas renomeações recentes podem ou não ter persistido. No Windows, o Python
  não permite ``fsync`` de diretórios, e a persistência das renomeações fica
  a cargo do NTFS. Em qualquer caso, a recuperação **não apaga** o que não
  consegue comprovar: na dúvida, preserva e pede revisão manual.

Limite conhecido: um processo **do mesmo usuário** que troque pastas por links
entre a verificação e a renomeação (TOCTOU) não é totalmente evitável sem APIs
relativas a descritores de diretório, que o Windows não oferece no Python.
"""

from __future__ import annotations

import datetime as _dt
import functools
import hashlib
import json
import logging
import os
import re
import secrets
import stat
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from types import TracebackType
from typing import Any, BinaryIO, Literal

from mcp_translate_img.errors import OutputLockedError, OutputRecoveryError, OutputSafetyError

logger = logging.getLogger(__name__)

PREFIX = ".mcp-translate-img"
STAGING_PREFIX = PREFIX + "-staging-"
BACKUP_PREFIX = PREFIX + "-backup-"
LOCK_NAME = PREFIX + ".lock"
MARKER_NAME = PREFIX + "-workdir.json"
JOURNAL_NAME = "journal.json"
WORKDIR_SCHEMA = "mcp-translate-img/workdir"
JOURNAL_SCHEMA = "mcp-translate-img/journal"
WORKDIR_VERSION = 1
JOURNAL_VERSION = 2
_MAX_METADATA_BYTES = 4 * 1024 * 1024

_REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_TOKEN = re.compile(r"^[0-9a-f]{32}$")

Kind = Literal["missing", "file", "dir", "link", "other"]
Managed = Callable[[str], bool]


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


def _check_rel(rel: str, managed: Managed | None = None) -> str:
    """Caminho relativo POSIX, sem ``..``/``.``/vazio/absoluto e (opcional) administrado."""
    if not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel:
        raise OutputSafetyError(f"caminho relativo inválido: {rel!r}")
    pure = PurePosixPath(rel)
    if pure.is_absolute() or any(p in ("", ".", "..") for p in rel.split("/")):
        raise OutputSafetyError(f"caminho relativo inválido: {rel!r}")
    if managed is not None and not managed(rel):
        raise OutputSafetyError(f"caminho fora da área administrada: {rel!r}")
    return rel


def _target(root: Path, rel: str) -> Path:
    """``root/rel`` exigindo que nenhum componente intermediário seja link/arquivo.

    Componentes intermediários ausentes são aceitos (serão criados por
    ``_ensure_dirs``). O componente final não é avaliado aqui.
    """
    current = root
    for part in rel.split("/")[:-1]:
        current = current / part
        kind = path_kind(current)
        if kind == "missing":
            break
        if kind != "dir":
            raise OutputSafetyError(
                f"componente intermediário não é pasta comum ({kind}): {current}"
            )
    return root.joinpath(*rel.split("/"))


def _walk_files(root: Path) -> list[str] | None:
    """Arquivos (relativos, POSIX) sob ``root``; ``None`` se houver link ou tipo estranho."""
    found: list[str] = []
    stack = [root]
    while stack:
        current = stack.pop()
        with os.scandir(current) as entries:
            children = [Path(e.path) for e in entries]
        for child in children:
            kind = path_kind(child)
            if kind == "dir":
                stack.append(child)
            elif kind == "file":
                found.append(child.relative_to(root).as_posix())
            else:
                return None
    return sorted(found)


# --------------------------------------------------------------- durabilidade


def _fsync_dir(path: Path) -> None:
    """Sincroniza a entrada de diretório (POSIX). No Windows não é possível no Python."""
    if os.name != "posix":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    except OSError:  # pragma: no cover - alguns FS não suportam fsync de pasta
        pass
    finally:
        os.close(fd)


def _durable_write_new(path: Path, data: bytes) -> None:
    """Cria arquivo novo (``xb``), grava, ``flush`` + ``fsync`` e sincroniza a pasta."""
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    _fsync_dir(path.parent)


def write_new_file(path: Path, data: bytes) -> None:
    """Cria um arquivo novo (falha se já existir; nunca sobrescreve)."""
    with path.open("xb") as handle:
        handle.write(data)


def _read_small_json(path: Path) -> Any:
    if path_kind(path) != "file" or path.stat().st_size > _MAX_METADATA_BYTES:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# --------------------------------------------------------------------- remoção


def _remove_link(path: Path) -> None:
    """Remove o link em si (symlink de arquivo/pasta ou junction), nunca o alvo."""
    try:
        path.unlink()
    except (IsADirectoryError, PermissionError):
        path.rmdir()  # junction/symlink de pasta no Windows


def safe_remove_tree(path: Path) -> None:
    """Remove uma árvore **cuja propriedade já foi comprovada**, sem seguir links."""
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
    for part in rel.split("/")[:-1]:
        current = current / part
        if path_kind(current) == "missing":
            current.mkdir()
        require_real_dir(current, "pasta intermediária")


# ------------------------------------------------------------------ trava


class OutputLock:
    """Trava exclusiva da pasta de saída (liberada se o processo morrer)."""

    def __init__(self, out_dir: Path, *, timeout: float = 0.0) -> None:
        """``timeout``: segundos para esperar a trava (0 = falhar imediatamente)."""
        self.path = out_dir / LOCK_NAME
        self.timeout = timeout
        self._fd: int | None = None

    @staticmethod
    def _try_lock(fd: int) -> bool:
        try:
            if sys.platform == "win32":
                import msvcrt

                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def __enter__(self) -> OutputLock:
        if path_kind(self.path) not in ("missing", "file"):
            raise OutputSafetyError(f"{self.path} não é um arquivo comum")
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(self.path, flags, 0o600)
        deadline = time.monotonic() + max(self.timeout, 0.0)
        while not self._try_lock(fd):
            if time.monotonic() >= deadline:
                os.close(fd)
                raise OutputLockedError(
                    f"outra execução está usando {self.path.parent}; aguarde terminar"
                )
            time.sleep(0.05)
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


# ------------------------------------------------------- pastas de trabalho


def _make_workdir(out_dir: Path, kind: Literal["staging", "backup"]) -> tuple[Path, str]:
    """Cria pasta exclusiva + marcador de propriedade (gravado de forma durável)."""
    require_real_dir(out_dir, "pasta de saída")
    prefix = STAGING_PREFIX if kind == "staging" else BACKUP_PREFIX
    path = Path(tempfile.mkdtemp(prefix=prefix, dir=out_dir))
    token = secrets.token_hex(16)
    marker = {
        "schema": WORKDIR_SCHEMA,
        "version": WORKDIR_VERSION,
        "kind": kind,
        "name": path.name,
        "token": token,
        "created_at": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
        "pid": os.getpid(),
    }
    _durable_write_new(path / MARKER_NAME, json.dumps(marker, indent=2).encode("utf-8"))
    return path, token


def read_marker(path: Path, kind: Literal["staging", "backup"]) -> str | None:
    """Token do marcador se ``path`` é uma pasta de trabalho válida do tipo ``kind``."""
    if path_kind(path) != "dir":
        return None
    data = _read_small_json(path / MARKER_NAME)
    if not isinstance(data, dict):
        return None
    token = data.get("token")
    valid = (
        data.get("schema") == WORKDIR_SCHEMA
        and data.get("version") == WORKDIR_VERSION
        and data.get("kind") == kind
        and data.get("name") == path.name
        and isinstance(token, str)
        and _TOKEN.match(token) is not None
    )
    return token if valid else None


def create_staging(out_dir: Path) -> Path:
    """Pasta de preparo exclusiva, imprevisível e marcada dentro de ``out_dir``."""
    return _make_workdir(out_dir, "staging")[0]


def discard_staging(staging: Path, managed: Managed) -> bool:
    """Remove o preparo só se for comprovadamente do programa; senão preserva.

    Exige marcador válido e conteúdo restrito a arquivos administrados, sem
    links. Retorna ``False`` (preservado) em qualquer dúvida.
    """
    if path_kind(staging) == "missing":
        return True
    if read_marker(staging, "staging") is None:
        return False
    files = _walk_files(staging)
    if files is None or any(f != MARKER_NAME and not managed(f) for f in files):
        return False
    safe_remove_tree(staging)
    return True


# ------------------------------------------------------------------ diário


@dataclass(frozen=True, slots=True)
class Journal:
    token: str
    primary: str
    old: dict[str, str]
    new: dict[str, str]


def _parse_journal(backup: Path, token: str, managed: Managed) -> tuple[Journal | None, str]:
    """Valida o diário inteiro. Retorna ``(diário, "")`` ou ``(None, motivo)``."""
    path = backup / JOURNAL_NAME
    kind = path_kind(path)
    if kind == "missing":
        return None, "diário ausente"
    if kind != "file":
        return None, f"diário não é arquivo comum ({kind})"
    data = _read_small_json(path)
    if not isinstance(data, dict):
        return None, "diário corrompido (JSON ilegível)"
    if data.get("schema") != JOURNAL_SCHEMA or data.get("version") != JOURNAL_VERSION:
        return None, "diário com esquema ou versão desconhecidos"
    if data.get("token") != token:
        return None, "diário não pertence a este backup (token divergente)"
    old, new, primary = data.get("old"), data.get("new"), data.get("primary")
    if not isinstance(old, dict) or not isinstance(new, dict) or not isinstance(primary, str):
        return None, "diário com campos ausentes ou de tipo inválido"
    try:
        for mapping in (old, new):
            for rel, digest in mapping.items():
                _check_rel(rel, managed)
                if not isinstance(digest, str) or not _SHA256.match(digest):
                    return None, f"diário com SHA-256 inválido para {rel!r}"
        _check_rel(primary, managed)
    except OutputSafetyError as exc:
        return None, f"diário inválido: {exc}"
    if primary not in new:
        return None, "diário inválido: arquivo principal ausente da lista de novos"
    return Journal(token, primary, dict(old), dict(new)), ""


# --------------------------------------------------------------- recuperação


@dataclass(frozen=True, slots=True)
class RecoveryNote:
    """Resultado da recuperação de uma pasta de trabalho."""

    name: str
    status: str  # completed | rolled_back | discarded | removed | preserved | manual
    message: str
    blocking: bool = False

    def __str__(self) -> str:
        return f"{self.name}: {self.status} — {self.message}"


def _manual(backup: Path, reason: str) -> RecoveryNote:
    return RecoveryNote(
        backup.name,
        "manual",
        f"recuperação manual necessária: {reason}. NADA foi apagado: os arquivos "
        f"anteriores continuam em {backup} (o journal.json, se legível, descreve a troca). "
        "Copie de volta os arquivos desejados para a pasta de saída e, depois de conferir, "
        "remova essa pasta para liberar novas análises.",
        blocking=True,
    )


def _matches(path: Path, digest: str) -> bool:
    return path_kind(path) == "file" and sha256_of(path) == digest


def _finish_or_rollback(out_dir: Path, backup: Path, managed: Managed) -> RecoveryNote:
    """Conclui ou desfaz uma troca, de forma idempotente e conservadora.

    O backup só é removido depois de verificar, por SHA-256, que a pasta de
    saída ficou exatamente no estado esperado e que o backup não contém nada
    além do que o diário descreve. Qualquer erro inesperado resulta em
    recuperação manual, com o backup preservado.
    """
    try:
        return _resolve_backup(out_dir, backup, managed)
    except (OSError, OutputSafetyError, ValueError) as exc:
        return _manual(backup, f"falha durante a recuperação ({exc})")


def _resolve_backup(out_dir: Path, backup: Path, managed: Managed) -> RecoveryNote:
    token = read_marker(backup, "backup")
    if token is None:
        return RecoveryNote(
            backup.name, "preserved", "sem marcador válido: não reconhecido como do programa"
        )
    files = _walk_files(backup)
    if files is None:
        return _manual(backup, "o backup contém links ou tipos de arquivo inesperados")
    payload = [f for f in files if f not in (MARKER_NAME, JOURNAL_NAME)]
    journal, reason = _parse_journal(backup, token, managed)
    if journal is None:
        if not payload:
            # Nenhum dado além dos metadados do próprio programa: nada a perder.
            safe_remove_tree(backup)
            return RecoveryNote(backup.name, "discarded", f"{reason}; backup sem dados")
        return _manual(backup, f"{reason} e o backup contém {len(payload)} arquivo(s)")
    unknown = [f for f in payload if f not in journal.old]
    if unknown:
        return _manual(backup, f"arquivos não descritos no diário: {', '.join(unknown)}")
    for rel in payload:
        if not _matches(backup.joinpath(*rel.split("/")), journal.old[rel]):
            return _manual(backup, f"conteúdo de {rel} no backup não confere com o diário")

    def moved_out(rel: str) -> bool:
        return rel in payload or path_kind(backup.joinpath(*rel.split("/"))) == "file"

    try:
        primary = _target(out_dir, journal.primary)
        completed = _matches(primary, journal.new[journal.primary]) and (
            journal.primary not in journal.old or moved_out(journal.primary)
        )
        if completed:
            wrong = [
                rel for rel, d in journal.new.items() if not _matches(_target(out_dir, rel), d)
            ]
            if wrong:
                return _manual(backup, f"troca concluída, mas divergem: {', '.join(wrong)}")
            safe_remove_tree(backup)
            return RecoveryNote(backup.name, "completed", "troca concluída e verificada")

        # Desfazer: remove os novos colocados por nós; restaura os antigos.
        for rel, digest in journal.new.items():
            if rel in journal.old and not moved_out(rel):
                continue  # o que está no lugar é o antigo (mesmo que idêntico ao novo)
            placed = _target(out_dir, rel)
            if _matches(placed, digest):
                _retry(placed.unlink)
        conflicts: list[str] = []
        for rel in journal.old:
            saved = backup.joinpath(*rel.split("/"))
            if path_kind(saved) != "file":
                continue
            destination = _target(out_dir, rel)
            if path_kind(destination) != "missing":
                conflicts.append(rel)  # ocupado por algo desconhecido: não sobrescrever
                continue
            _ensure_dirs(out_dir, rel)
            _move(saved, destination)
    except (OSError, OutputSafetyError) as exc:
        return _manual(backup, f"falha durante a recuperação ({exc})")
    _fsync_dir(out_dir)
    if conflicts:
        return _manual(
            backup,
            "destino ocupado por arquivo desconhecido ao restaurar: " + ", ".join(conflicts),
        )
    wrong = [rel for rel, d in journal.old.items() if not _matches(_target(out_dir, rel), d)]
    remaining = [f for f in (_walk_files(backup) or ["?"]) if f not in (MARKER_NAME, JOURNAL_NAME)]
    if wrong or remaining:
        return _manual(
            backup, f"restauração não pôde ser verificada: {', '.join(wrong + remaining)}"
        )
    safe_remove_tree(backup)
    return RecoveryNote(backup.name, "rolled_back", "troca desfeita e verificada")


def recover(out_dir: Path, managed: Managed) -> list[RecoveryNote]:
    """Resolve pastas de trabalho deixadas por execuções anteriores. Exige a trava.

    Pastas com prefixo reservado mas sem marcador válido são **preservadas** e
    sinalizadas (podem ser do usuário). Use ``raise_if_blocked`` em seguida.
    """
    notes: list[RecoveryNote] = []
    if path_kind(out_dir) != "dir":
        return notes
    with os.scandir(out_dir) as entries:
        names = sorted(e.name for e in entries)
    for name in names:
        path = out_dir / name
        if name.startswith(STAGING_PREFIX):
            if discard_staging(path, managed):
                notes.append(RecoveryNote(name, "removed", "preparo abandonado removido"))
            else:
                notes.append(
                    RecoveryNote(
                        name,
                        "preserved",
                        "nome reservado, mas não comprovadamente do programa; preservado "
                        "sem alterações (renomeie ou remova manualmente se não for seu)",
                    )
                )
        elif name.startswith(BACKUP_PREFIX):
            if read_marker(path, "backup") is None:
                notes.append(
                    RecoveryNote(
                        name,
                        "preserved",
                        "nome reservado, mas sem marcador válido do programa; preservado "
                        "sem alterações (se for um backup antigo, confira seu conteúdo)",
                    )
                )
                continue
            notes.append(_finish_or_rollback(out_dir, path, managed))
    for note in notes:
        (logger.error if note.blocking else logger.warning)("%s", note)
    return notes


def raise_if_blocked(notes: Iterable[RecoveryNote]) -> None:
    blocking = [n for n in notes if n.blocking]
    if blocking:
        raise OutputRecoveryError("\n".join(str(n) for n in blocking))


# -------------------------------------------------------------------- troca


def commit(
    out_dir: Path,
    staging: Path,
    *,
    old: Iterable[str],
    new: Iterable[str],
    primary: str,
    managed: Managed,
    _before_move: Callable[[str], None] | None = None,
) -> None:
    """Substitui os arquivos ``old`` (do programa) pelos ``new`` preparados.

    ``primary`` precisa estar em ``new`` e é movido por último. Em qualquer
    exceção durante as movimentações, inclusive ``KeyboardInterrupt``, a troca
    é desfeita; se a reversão não puder ser comprovada, o backup é preservado
    e o erro é registrado. ``_before_move`` só existe para testes.
    """
    old_list = [_check_rel(r, managed) for r in old]
    new_list = [_check_rel(r, managed) for r in new]
    if primary not in new_list:
        raise ValueError("primary precisa estar entre os novos arquivos")
    new_list = [r for r in new_list if r != primary] + [primary]
    require_real_dir(out_dir, "pasta de saída")
    require_real_dir(staging, "pasta de preparo")
    old_digests: dict[str, str] = {}
    for rel in old_list:
        current = _target(out_dir, rel)
        if path_kind(current) != "file":
            raise OutputSafetyError(f"arquivo anterior mudou durante a execução: {rel}")
        old_digests[rel] = sha256_of(current)
    new_digests: dict[str, str] = {}
    for rel in new_list:
        prepared = _target(staging, rel)
        if path_kind(prepared) != "file":
            raise OutputSafetyError(f"arquivo preparado ausente: {rel}")
        new_digests[rel] = sha256_of(prepared)

    backup, token = _make_workdir(out_dir, "backup")
    journal = {
        "schema": JOURNAL_SCHEMA,
        "version": JOURNAL_VERSION,
        "token": token,
        "primary": primary,
        "old": old_digests,
        "new": new_digests,
    }
    # Durável ANTES de qualquer movimentação.
    _durable_write_new(
        backup / JOURNAL_NAME, json.dumps(journal, ensure_ascii=False, indent=2).encode("utf-8")
    )
    touched: set[Path] = {out_dir, backup}
    try:
        for rel in old_list:
            if _before_move:
                _before_move(f"old:{rel}")
            _ensure_dirs(backup, rel)
            source, saved = _target(out_dir, rel), _target(backup, rel)
            _move(source, saved)
            touched.update({source.parent, saved.parent})
        for rel in new_list:
            if _before_move:
                _before_move(f"new:{rel}")
            _ensure_dirs(out_dir, rel)
            destination = _target(out_dir, rel)
            _move(_target(staging, rel), destination)
            touched.add(destination.parent)
    except BaseException:
        note = _finish_or_rollback(out_dir, backup, managed)
        (logger.error if note.blocking else logger.info)("%s", note)
        raise
    for directory in touched:
        _fsync_dir(directory)
    note = _finish_or_rollback(out_dir, backup, managed)
    if note.status != "completed":  # pragma: no cover - defensivo
        raise OutputRecoveryError(str(note))


# ------------------------------------------------------------ arquivo avulso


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
        _fsync_dir(target.parent)
    finally:
        if path_kind(tmp) == "file":
            tmp.unlink()


#: Arquivos de decisões da pessoa que ganham cópia antes de cada gravação.
BACKUP_NAMES = ("review.json", "visual-review.json")
BACKUP_DIR = ".backup"
BACKUP_KEEP = 200


def keep_backup(target: Path, keep: int = BACKUP_KEEP) -> Path | None:
    """Copia ``target`` (se existir) para ``.backup/`` antes de ser substituído.

    Guarda as ``keep`` cópias mais recentes de cada arquivo. Falha ao copiar não
    impede a gravação (é só uma rede de segurança), mas fica no log.
    """
    if path_kind(target) != "file":
        return None
    folder = target.parent / BACKUP_DIR
    try:
        if path_kind(folder) == "missing":
            folder.mkdir()
        if path_kind(folder) != "dir":
            return None
        import datetime as _dt
        import shutil

        stamp = _dt.datetime.now(_dt.UTC).strftime("%Y%m%dT%H%M%S%fZ")
        copy = folder / f"{target.stem}-{stamp}{target.suffix}"
        n = 1
        while path_kind(copy) != "missing":  # duas gravações no mesmo instante
            copy = folder / f"{target.stem}-{stamp}-{n:03d}{target.suffix}"
            n += 1
        shutil.copyfile(target, copy)
        old = sorted(folder.glob(f"{target.stem}-*{target.suffix}"))
        for extra in old[: max(0, len(old) - keep)]:
            extra.unlink()
        return copy
    except OSError as exc:
        logging.getLogger(__name__).warning("cópia de segurança de %s falhou: %s", target, exc)
        return None
