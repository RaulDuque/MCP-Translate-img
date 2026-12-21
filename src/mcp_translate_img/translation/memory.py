"""Memória de tradução local (SQLite), opcional e exportável.

Diferencia a origem de cada tradução:

* ``approved``: aprovada por uma pessoa: pode ser **reutilizada** automaticamente;
* ``reviewed``: corrigida mas não aprovada: só **sugestão**;
* ``machine``: tradução automática: guardada para histórico, nunca reutilizada.

Regras contra reutilização indevida: frases iguais podem significar coisas
diferentes. Se a mesma origem tiver mais de uma tradução aprovada, só se
reutiliza aquela cujo **contexto** (fala anterior ou seguinte) também confere;
sem desempate, as alternativas viram sugestão e a unidade segue para tradução
automática e revisão.

O arquivo é local; nada é enviado para fora. ``export_jsonl``/``import_jsonl``
permitem levar a memória entre máquinas; ``--no-memory`` a desativa.

Segurança ao abrir o banco (detalhes e limites residuais em
``docs/TRANSLATION_MEMORY.md``):

* o arquivo e os auxiliares do SQLite (``-journal``, ``-wal``, ``-shm``) precisam
  ser arquivos comuns ou não existir: symlink, junction, reparse point, pasta e
  **hard link** (mais de um nome para o mesmo conteúdo) são recusados, porque
  o SQLite gravaria no alvo;
* dentro de um projeto, nenhum componente entre a pasta do projeto e o arquivo
  pode ser link; fora dele, a pasta que contém o arquivo precisa ser comum;
* a identidade do arquivo (dispositivo + inode/índice) é conferida antes e
  depois da abertura (reduz a janela de troca por link);
* arquivo existente precisa ter o cabeçalho SQLite, tamanho limitado e apenas o
  esquema esperado (sem gatilhos ou visões); ``trusted_schema=OFF``;
  ``journal_mode=DELETE`` (sem WAL/SHM), ``quick_check`` na abertura e limite
  de páginas;
* gravações usam ``BEGIN IMMEDIATE`` com espera (``busy_timeout``): processos
  concorrentes não perdem gravações; a importação é atômica (tudo ou nada) e
  valida cada linha.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import sqlite3
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from mcp_translate_img.errors import TranslationInputError
from mcp_translate_img.models import normalize_language_tag
from mcp_translate_img.safe_output import path_kind
from mcp_translate_img.translation.engine import MemoryHit

MEMORY_SCHEMA = "mcp-translate-img/memory"
MEMORY_VERSION = 1
STATUSES = ("approved", "reviewed", "machine")
MAX_IMPORT_BYTES = 256 * 1024 * 1024
MAX_IMPORT_LINE = 64 * 1024
MAX_IMPORT_ENTRIES = 1_000_000
MAX_TEXT = 4_000
MAX_MEMORY_BYTES = 2 * 1024 * 1024 * 1024
BUSY_TIMEOUT_SECONDS = 30.0
SQLITE_HEADER = b"SQLite format 3\x00"
AUX_SUFFIXES = ("-journal", "-wal", "-shm")
_ALLOWED_OBJECTS = {
    ("table", "meta"),
    ("table", "entries"),
    ("index", "entries_lookup"),
}
_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY,
    source_lang TEXT NOT NULL,
    target_lang TEXT NOT NULL,
    source_norm TEXT NOT NULL,
    source_text TEXT NOT NULL,
    translation TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('approved', 'reviewed', 'machine')),
    context_prev TEXT NOT NULL DEFAULT '',
    context_next TEXT NOT NULL DEFAULT '',
    work_id TEXT NOT NULL DEFAULT '',
    unit_id TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE (source_lang, target_lang, work_id, unit_id, status)
);
CREATE INDEX IF NOT EXISTS entries_lookup ON entries (source_lang, target_lang, source_norm);
"""


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().casefold()


class TranslationMemory:
    """Memória SQLite. Use ``with TranslationMemory(path) as tm: ...``."""

    def __init__(self, path: Path, *, root: Path | None = None) -> None:
        """Abre (ou cria) a memória em ``path``.

        ``root``: pasta do projeto que deve conter a memória; nenhum componente
        entre ``root`` e o arquivo pode ser link.
        """
        _check_location(path, root)
        identity = _check_db_file(path)
        for suffix in AUX_SUFFIXES:
            _check_db_file(path.with_name(path.name + suffix), auxiliary=True)
        uri = path.absolute().as_uri() + "?mode=rwc"
        db = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None)
        try:
            after = _identity(path)
            if after is None or (identity is not None and after != identity):
                raise TranslationInputError(f"memória {path} foi trocada durante a abertura")
            if os.lstat(path).st_nlink > 1:
                raise TranslationInputError(f"memória {path} tem mais de um nome (hard link)")
            db.execute("PRAGMA trusted_schema=OFF")
            mode = db.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
            if str(mode).lower() != "delete":
                raise TranslationInputError(f"memória {path}: modo de diário {mode!r} recusado")
            page_size = int(db.execute("PRAGMA page_size").fetchone()[0])
            db.execute(f"PRAGMA max_page_count={MAX_MEMORY_BYTES // page_size}")
            _check_schema(db, path)
            check = db.execute("PRAGMA quick_check(1)").fetchone()[0]
            if check != "ok":
                raise TranslationInputError(f"memória {path} corrompida: {check}")
            db.execute("BEGIN IMMEDIATE")
            for statement in _DDL.split(";"):
                if statement.strip():
                    db.execute(statement)
            row = db.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
            if row is None:
                db.execute("INSERT INTO meta VALUES ('schema', ?)", (MEMORY_SCHEMA,))
                db.execute("INSERT INTO meta VALUES ('version', ?)", (str(MEMORY_VERSION),))
            elif row[0] != MEMORY_SCHEMA:
                raise TranslationInputError(f"{path} não é uma memória do mcp-translate-img")
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            db.close()
            raise
        self.path = path
        self._db = db

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> TranslationMemory:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        """Transação de escrita exclusiva (espera outros processos até o limite)."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield self._db
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def record(
        self,
        *,
        source_text: str,
        translation: str,
        source: str,
        target: str,
        status: str,
        context: tuple[str, str] = ("", ""),
        work_id: str = "",
        unit_id: str = "",
    ) -> None:
        if any(len(v) > MAX_TEXT for v in (source_text, translation, *context)):
            return  # texto patológico: não entra na memória (a unidade segue normalmente)
        with self._tx() as db:
            self._insert(db, source_text, translation, source, target, status, context,
                         work_id, unit_id)  # fmt: skip

    @staticmethod
    def _insert(
        db: sqlite3.Connection,
        source_text: str,
        translation: str,
        source: str,
        target: str,
        status: str,
        context: tuple[str, str],
        work_id: str,
        unit_id: str,
    ) -> bool:
        if status not in STATUSES:
            raise ValueError(f"status inválido: {status!r}")
        for value in (source_text, translation, *context, work_id, unit_id):
            if len(value) > MAX_TEXT:
                raise ValueError(f"texto acima de {MAX_TEXT} caracteres")
        if not source_text.strip() or not translation.strip():
            return False
        now = _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")
        db.execute(
            """INSERT INTO entries (source_lang, target_lang, source_norm, source_text,
                   translation, status, context_prev, context_next, work_id, unit_id,
                   updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (source_lang, target_lang, work_id, unit_id, status) DO UPDATE SET
                   source_norm=excluded.source_norm, source_text=excluded.source_text,
                   translation=excluded.translation, context_prev=excluded.context_prev,
                   context_next=excluded.context_next, updated_at=excluded.updated_at""",
            (
                normalize_language_tag(source),
                normalize_language_tag(target),
                normalize(source_text),
                source_text,
                translation,
                status,
                normalize(context[0]),
                normalize(context[1]),
                work_id,
                unit_id,
                now,
            ),
        )
        return True

    def lookup(
        self, source_text: str, source: str, target: str, context: tuple[str, str]
    ) -> MemoryHit | None:
        rows = self._db.execute(
            """SELECT id, translation, status, context_prev, context_next FROM entries
               WHERE source_lang=? AND target_lang=? AND source_norm=?
                 AND status IN ('approved', 'reviewed')
               ORDER BY status = 'approved' DESC, updated_at DESC""",
            (
                normalize_language_tag(source),
                normalize_language_tag(target),
                normalize(source_text),
            ),
        ).fetchall()
        if not rows:
            return None
        approved = [r for r in rows if r[2] == "approved"]
        distinct = list(dict.fromkeys(r[1] for r in approved))
        prev, nxt = normalize(context[0]), normalize(context[1])
        if len(distinct) == 1:
            row = approved[0]
            return MemoryHit(row[1], "approved", f"tm-{row[0]}", True)
        if len(distinct) > 1:
            same_context = [
                r for r in approved if (r[3] and r[3] == prev) or (r[4] and r[4] == nxt)
            ]
            options = list(dict.fromkeys(r[1] for r in same_context))
            if len(options) == 1:
                row = same_context[0]
                return MemoryHit(row[1], "approved", f"tm-{row[0]}", True, tuple(distinct))
            return MemoryHit(
                distinct[0], "approved", f"tm-{approved[0][0]}", False, tuple(distinct)
            )
        row = rows[0]
        alternatives = tuple(dict.fromkeys(r[1] for r in rows))
        return MemoryHit(row[1], row[2], f"tm-{row[0]}", False, alternatives)

    def stats(self) -> dict[str, int]:
        counts = dict(self._db.execute("SELECT status, COUNT(*) FROM entries GROUP BY status"))
        return {s: int(counts.get(s, 0)) for s in STATUSES}

    def export_jsonl(self, path: Path) -> int:
        if path_kind(path) != "missing":
            raise TranslationInputError(f"{path} já existe; escolha outro destino")
        columns = (
            "source_lang", "target_lang", "source_text", "translation", "status",
            "context_prev", "context_next", "work_id", "unit_id", "updated_at",
        )  # fmt: skip
        rows = self._db.execute(f"SELECT {', '.join(columns)} FROM entries ORDER BY id")
        count = 0
        with path.open("x", encoding="utf-8") as out:
            out.write(json.dumps({"schema": MEMORY_SCHEMA, "version": MEMORY_VERSION}) + "\n")
            for row in rows:
                out.write(json.dumps(dict(zip(columns, row, strict=True)), ensure_ascii=False))
                out.write("\n")
                count += 1
        return count

    def import_jsonl(self, path: Path) -> int:
        """Importa uma exportação JSONL, validando cada linha. Tudo ou nada."""
        if path_kind(path) != "file" or path.stat().st_size > MAX_IMPORT_BYTES:
            raise TranslationInputError(f"{path} inválido ou grande demais para importar")
        count = 0
        number = 1
        try:
            with path.open(encoding="utf-8") as handle, self._tx() as db:
                header = _json_line(handle.readline(MAX_IMPORT_LINE + 1), path, 1)
                if header.get("schema") != MEMORY_SCHEMA:
                    raise TranslationInputError(f"{path} não é exportação de memória")
                while line := handle.readline(MAX_IMPORT_LINE + 1):
                    number += 1
                    if not line.strip():
                        continue
                    item = _json_line(line, path, number)
                    try:
                        fields = {
                            k: item.get(k, "")
                            for k in (
                                "source_text",
                                "translation",
                                "source_lang",
                                "target_lang",
                                "status",
                                "context_prev",
                                "context_next",
                                "work_id",
                                "unit_id",
                            )
                        }
                        if not all(isinstance(v, str) for v in fields.values()):
                            raise ValueError("todos os campos devem ser texto")
                        inserted = self._insert(
                            db,
                            fields["source_text"],
                            fields["translation"],
                            fields["source_lang"],
                            fields["target_lang"],
                            fields["status"],
                            (fields["context_prev"], fields["context_next"]),
                            fields["work_id"],
                            fields["unit_id"],
                        )
                    except (KeyError, ValueError, AttributeError) as exc:
                        raise TranslationInputError(
                            f"{path}:{number}: entrada inválida ({exc}); nada foi importado"
                        ) from exc
                    count += int(inserted)
                    if count > MAX_IMPORT_ENTRIES:
                        raise TranslationInputError(
                            f"{path}: mais de {MAX_IMPORT_ENTRIES} entradas; nada foi importado"
                        )  # fmt: skip
        except UnicodeDecodeError as exc:
            raise TranslationInputError(f"{path}: não é UTF-8 ({exc}); nada foi importado") from exc
        except sqlite3.DatabaseError as exc:
            raise TranslationInputError(f"memória {self.path}: {exc}; nada foi importado") from exc
        return count


def _json_line(line: str, path: Path, number: int) -> dict[str, Any]:
    if len(line) > MAX_IMPORT_LINE:
        raise TranslationInputError(f"{path}:{number}: linha longa demais; nada foi importado")
    try:
        data = json.loads(line or "{}")
    except ValueError as exc:
        raise TranslationInputError(f"{path}:{number}: JSON inválido; nada foi importado") from exc
    if not isinstance(data, dict):
        raise TranslationInputError(f"{path}:{number}: objeto esperado; nada foi importado")
    return data


def _identity(path: Path) -> tuple[int, int] | None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    return (st.st_dev, st.st_ino)


def _check_location(path: Path, root: Path | None) -> None:
    """Recusa links entre ``root`` (ou a pasta do arquivo) e o arquivo."""
    parent = path.parent
    if root is not None:
        try:
            rel = path.absolute().relative_to(root.absolute())
        except ValueError as exc:
            raise TranslationInputError(f"memória {path} fora do projeto {root}") from exc
        current = root.absolute()
        for part in (*rel.parts[:-1],):
            if path_kind(current) != "dir":
                raise TranslationInputError(f"{current} não é pasta comum (links recusados)")
            current = current / part
        if path_kind(current) not in ("dir", "missing"):
            raise TranslationInputError(f"{current} não é pasta comum (links recusados)")
    kind = path_kind(parent)
    if kind == "missing":
        parent.mkdir(parents=True)
        kind = path_kind(parent)
    if kind != "dir":
        raise TranslationInputError(f"pasta da memória {parent} não é comum (links recusados)")


def _check_db_file(path: Path, *, auxiliary: bool = False) -> tuple[int, int] | None:
    """Arquivo comum com um único nome, ou ausente. Devolve a identidade."""
    kind = path_kind(path)
    what = "arquivo auxiliar da memória" if auxiliary else "memória"
    if kind == "missing":
        return None
    if kind != "file":
        raise TranslationInputError(f"{what} {path} não é arquivo comum (links recusados)")
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        # O SQLite de outro processo apaga o ``-journal`` ao fim de cada transação:
        # um auxiliar que some entre a verificação e o ``lstat`` está, de fato, ausente.
        if auxiliary:
            return None
        raise TranslationInputError(f"memória {path} sumiu durante a verificação") from None
    if st.st_nlink > 1:
        raise TranslationInputError(f"{what} {path} tem mais de um nome (hard link recusado)")
    if not auxiliary:
        if st.st_size > MAX_MEMORY_BYTES:
            raise TranslationInputError(f"memória {path} excede {MAX_MEMORY_BYTES} bytes")
        if st.st_size:
            with path.open("rb") as handle:
                if handle.read(len(SQLITE_HEADER)) != SQLITE_HEADER:
                    raise TranslationInputError(f"{path} não é um banco SQLite")
    return (st.st_dev, st.st_ino)


def _check_schema(db: sqlite3.Connection, path: Path) -> None:
    """Só as tabelas/índice esperados; gatilhos e visões são recusados."""
    rows = db.execute("SELECT type, name FROM sqlite_master").fetchall()
    unexpected = [
        f"{kind} {name}"
        for kind, name in rows
        if (kind, name) not in _ALLOWED_OBJECTS
        and not (
            kind == "index"
            and str(name).startswith(("sqlite_autoindex_entries_", "sqlite_autoindex_meta_"))
        )
    ]
    if unexpected:
        raise TranslationInputError(
            f"{path}: objetos inesperados no banco ({', '.join(unexpected)}); recusado"
        )
