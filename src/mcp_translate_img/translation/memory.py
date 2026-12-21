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
"""

from __future__ import annotations

import datetime as _dt
import json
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

    def __init__(self, path: Path) -> None:
        kind = path_kind(path)
        if kind not in ("missing", "file"):
            raise TranslationInputError(f"memória {path} não é arquivo comum (links recusados)")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._db = sqlite3.connect(str(path))
        self._db.executescript(_DDL)
        row = self._db.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
        if row is None:
            self._db.execute("INSERT INTO meta VALUES ('schema', ?)", (MEMORY_SCHEMA,))
            self._db.execute("INSERT INTO meta VALUES ('version', ?)", (str(MEMORY_VERSION),))
            self._db.commit()
        elif row[0] != MEMORY_SCHEMA:
            self._db.close()
            raise TranslationInputError(f"{path} não é uma memória do mcp-translate-img")

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> TranslationMemory:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._db:
            yield self._db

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
        if status not in STATUSES:
            raise ValueError(f"status inválido: {status!r}")
        if not source_text.strip() or not translation.strip():
            return
        now = _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")
        with self._tx() as db:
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
        if path_kind(path) != "file" or path.stat().st_size > MAX_IMPORT_BYTES:
            raise TranslationInputError(f"{path} inválido ou grande demais para importar")
        count = 0
        with path.open(encoding="utf-8") as handle:
            header = json.loads(handle.readline() or "{}")
            if header.get("schema") != MEMORY_SCHEMA:
                raise TranslationInputError(f"{path} não é exportação de memória")
            for number, line in enumerate(handle, start=2):
                if not line.strip():
                    continue
                item: dict[str, Any] = json.loads(line)
                try:
                    self.record(
                        source_text=str(item["source_text"]),
                        translation=str(item["translation"]),
                        source=str(item["source_lang"]),
                        target=str(item["target_lang"]),
                        status=str(item["status"]),
                        context=(str(item.get("context_prev", "")),
                                 str(item.get("context_next", ""))),
                        work_id=str(item.get("work_id", "")),
                        unit_id=str(item.get("unit_id", "")),
                    )  # fmt: skip
                except (KeyError, ValueError) as exc:
                    raise TranslationInputError(
                        f"{path}:{number}: entrada inválida ({exc})"
                    ) from exc
                count += 1
        return count
