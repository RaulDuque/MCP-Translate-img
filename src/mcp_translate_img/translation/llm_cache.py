"""Cache local das respostas do modelo (checkpoint 004-D §13, §16).

Serve à cascata em etapas: a etapa 1 roda o primeiro modelo em todas as páginas e
guarda cada resposta; a etapa 2 reproduz essas respostas **sem carregar o modelo**
(nada de dois modelos na GPU) e só o segundo modelo roda de verdade. Também torna a
retomada barata e os resultados reproduzíveis (a amostragem com temperatura > 0
não se repete sozinha).

- A chave é o SHA-256 do pedido inteiro (modelo e seu SHA-256, protocolo,
  mensagens, esquema, temperatura e teto de tokens): qualquer mudança é outra
  chave, nunca uma resposta reaproveitada por engano;
- a resposta guardada passa pelas **mesmas validações** de uma resposta nova;
- o arquivo fica na pasta de saída do projeto (privada), nunca no repositório;
- ``cache_only``: falta no cache é erro da unidade, não início do servidor.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CACHE_VERSION = "1"
CACHE_FILE = "llm-cache.sqlite"
MAX_CACHED_BYTES = 4 << 20


class LlmCacheMissError(RuntimeError):
    """Resposta ausente no cache em modo somente-cache."""


def request_key(model: str, model_sha256: str | None, payload: dict[str, Any]) -> str:
    body = json.dumps(
        {"v": CACHE_VERSION, "model": model, "sha256": model_sha256, **payload},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )  # fmt: skip
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class LlmCache:
    """Tabela chave → resposta bruta (SQLite, uma conexão por instância)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS responses (key TEXT PRIMARY KEY, model TEXT NOT NULL, "
            "raw TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        self._db.commit()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT raw FROM responses WHERE key = ?", (key,)).fetchone()
        if row is None:
            self.misses += 1
            return None
        self.hits += 1
        return str(row[0])

    def put(self, key: str, model: str, raw: str) -> None:
        if len(raw.encode("utf-8")) > MAX_CACHED_BYTES:
            return
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO responses VALUES (?, ?, ?, ?)",
                (key, model, raw, datetime.now(UTC).isoformat(timespec="seconds")),
            )
            self._db.commit()

    def count(self, model: str | None = None) -> int:
        with self._lock:
            if model is None:
                row = self._db.execute("SELECT COUNT(*) FROM responses").fetchone()
            else:
                row = self._db.execute(
                    "SELECT COUNT(*) FROM responses WHERE model = ?", (model,)
                ).fetchone()
        return int(row[0])

    def close(self) -> None:
        with self._lock:
            self._db.close()
