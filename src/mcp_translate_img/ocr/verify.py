"""Verificação de OCR por motores independentes (checkpoint 004-D §6-§10).

Etapa **opcional** entre a tradução e a revisão: as unidades cujo texto de origem
está sob suspeita (``reliability.SUSPECT``) são relidas por outros
reconhecedores, e as leituras são reconciliadas (``reconcile.py``). O resultado
vai para ``ocr-verification.json`` na raiz do projeto. Os originais só são lidos.

O que o resultado autoriza, na tradução seguinte:

* ``confirmed`` com o **mesmo** texto da primeira passagem: a suspeita cai e entra o
  aviso ``ocr_verified``. A unidade continua pendente de revisão;
* ``confirmed`` com **outro** texto: nada é trocado automaticamente. A leitura
  confirmada vira sugestão no editor, a suspeita continua e uma pessoa decide;
* qualquer outro estado: nada muda (leituras guardadas como alternativas).

Leituras inferidas por modelo visual sozinhas nunca confirmam nada, e nenhuma
leitura autoriza máscara: a geometria continua vindo da análise.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.ocr.engines import OcrReading
from mcp_translate_img.ocr.reconcile import normalize, reconcile

logger = logging.getLogger(__name__)

VERIFY_FILE = "ocr-verification.json"
VERIFY_SCHEMA = "mcp-translate-img/ocr-verification"
VERIFY_VERSION = "1.0"
CROP_PAD = 6
MAX_UNITS = 20_000


class CropRecognizer(Protocol):
    """Lê um recorte RGB inteiro (pode ter várias linhas)."""

    def recognize(self, rgb: np.ndarray) -> OcrReading: ...


@dataclass
class VerifyReport:
    project: Path
    checked: int = 0
    reused: int = 0
    states: dict[str, int] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "checked": self.checked,
            "reused": self.reused,
            "states": dict(sorted(self.states.items())),
            "failures": list(self.failures),
            "seconds": round(self.seconds, 3),
        }


def first_reading(text: str) -> OcrReading:
    """A leitura da primeira passagem (PP-OCR), registrada na análise."""
    return OcrReading(engine="primeira-passagem", family="pp-ocr", model="analysis",
                      profile="first", text=text, confidence=None,
                      confidence_scale="registrada")  # fmt: skip


def verify_crop(
    rgb: np.ndarray, first_text: str, recognizers: Sequence[CropRecognizer]
) -> dict[str, Any]:
    """Relê um recorte e reconcilia com a primeira passagem."""
    readings = [first_reading(first_text)]
    failures: list[str] = []
    for recognizer in recognizers:
        try:
            readings.append(recognizer.recognize(rgb))
        except Exception as exc:
            failures.append(f"{type(recognizer).__name__}: {exc}")
    result = reconcile(readings)
    data = result.to_dict()
    data["same_as_source"] = bool(
        result.text is not None and normalize(result.text) == normalize(first_text)
    )
    if failures:
        data["failures"] = failures
    return data


def _crop(image: Any, bbox: Mapping[str, int]) -> np.ndarray:
    x, y = int(bbox["x"]), int(bbox["y"])
    x2, y2 = x + int(bbox["width"]), y + int(bbox["height"])
    box = (max(0, x - CROP_PAD), max(0, y - CROP_PAD),
           min(image.width, x2 + CROP_PAD), min(image.height, y2 + CROP_PAD))  # fmt: skip
    return np.asarray(image.crop(box).convert("RGB"))


def text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def load_verification(project: Path) -> dict[str, dict[str, Any]]:
    """Registros por unidade (vazio se o arquivo não existe ou não confere)."""
    from mcp_translate_img.safe_output import path_kind

    path = project / VERIFY_FILE
    if path_kind(path) != "file":
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("%s ilegível; verificação de OCR ignorada", path)
        return {}
    units = data.get("units") if isinstance(data, dict) else None
    if data.get("schema") != VERIFY_SCHEMA or not isinstance(units, dict):
        logger.warning("%s com esquema inesperado; verificação de OCR ignorada", path)
        return {}
    return {str(k): v for k, v in list(units.items())[:MAX_UNITS] if isinstance(v, dict)}


def verification_digest(records: Mapping[str, Mapping[str, Any]]) -> str | None:
    """Entra na chave da tradução: só o que muda a decisão."""
    if not records:
        return None
    slim = {
        uid: [r.get("state"), r.get("text"), r.get("source_digest"), r.get("same_as_source")]
        for uid, r in sorted(records.items())
    }
    return hashlib.sha256(json.dumps(slim, ensure_ascii=False).encode("utf-8")).hexdigest()


def verify_project(
    project: Path,
    recognizers: Sequence[CropRecognizer],
    engines: Sequence[Mapping[str, Any]],
    *,
    source: Path | None = None,
    config: AppConfig | None = None,
    limit: int | None = None,
    force: bool = False,
    progress: Callable[[str], None] | None = None,
) -> VerifyReport:
    """Relê as unidades suspeitas do projeto e grava ``ocr-verification.json``.

    Retoma: unidade com registro do mesmo texto e dos mesmos motores não é relida.
    """
    from mcp_translate_img.ingestion.images import load_rgb
    from mcp_translate_img.ingestion.ingest import ingest, natural_key
    from mcp_translate_img.safe_output import (
        OutputLock,
        raise_if_blocked,
        recover,
        require_real_dir,
        sha256_of,
    )
    from mcp_translate_img.translation import project as pj
    from mcp_translate_img.translation.reliability import SUSPECT

    say = progress or (lambda _m: None)
    wanted = SUSPECT | {"ocr_verified"}  # verificada antes: o registro é mantido
    started = time.perf_counter()
    report = VerifyReport(project)
    config = config or AppConfig()
    require_real_dir(project, "projeto")
    identity = [dict(e) for e in engines]
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        raise_if_blocked(recover(project, lambda _rel: False))
        manifest = pj.load_manifest(project)
        if manifest is None:
            raise InputValidationError(f"{project} não contém um projeto (project.json)")
        src = source or pj.input_hint(project)
        if src is None:
            raise InputValidationError("informe --input: local da obra original")
        previous = load_verification(project)
        if previous and _engines_of(project) != identity:
            previous = {}  # motores diferentes: relê tudo
        records: dict[str, dict[str, Any]] = {}
        entries: dict[str, dict[str, Any]] = manifest.get("pages") or {}
        try:
            with ingest(Path(src), config) as batch:
                for item in sorted(batch.images, key=lambda i: natural_key(i.name)):
                    pid = pj.page_id_for(item.name)
                    entry = entries.get(pid)
                    if entry is None or entry.get("sha256") != item.sha256:
                        continue
                    path = pj.page_file(project, entry, ".translation.json")
                    data = (pj._verified_translation(path, entry, pid, item.name)
                            if path is not None else None)  # fmt: skip
                    if data is None:
                        continue
                    todo = [
                        u for u in data["units"]
                        if isinstance(u, dict) and wanted & set(u.get("source_alerts") or [])
                        and not u.get("source_text_corrected")
                    ]  # fmt: skip
                    if not todo:
                        continue
                    image = None
                    for unit in todo:
                        if limit is not None and report.checked >= limit:
                            break
                        uid, text = str(unit.get("id")), str(unit.get("source_text") or "")
                        digest = text_digest(text)
                        old = previous.get(uid)
                        if not force and old and old.get("source_digest") == digest:
                            records[uid] = old
                            report.reused += 1
                            continue
                        if image is None:
                            image = load_rgb(item.path)
                            if sha256_of(item.path) != item.sha256:  # pragma: no cover
                                raise InputValidationError(f"{item.name} mudou durante a leitura")
                        bbox = unit.get("bbox")
                        if not isinstance(bbox, dict):
                            report.failures.append(f"{uid}: sem bbox")
                            continue
                        record = verify_crop(_crop(image, bbox), text, recognizers)
                        record["source_digest"] = digest
                        records[uid] = record
                        report.checked += 1
                        say(f"{uid}: {record['state']}")
                    if image is not None:
                        image.close()
        finally:
            # Registros anteriores de unidades não revistas nesta execução ficam.
            for uid, old in previous.items():
                records.setdefault(uid, old)
            for record in records.values():
                state = str(record.get("state"))
                report.states[state] = report.states.get(state, 0) + 1
            pj._write_json(project, VERIFY_FILE, {
                "schema": VERIFY_SCHEMA, "schema_version": VERIFY_VERSION,
                "engines": identity, "updated_at": pj._now(),
                "summary": dict(sorted(report.states.items())),
                "units": dict(sorted(records.items())),
            })  # fmt: skip
    report.seconds = time.perf_counter() - started
    return report


def _engines_of(project: Path) -> list[dict[str, Any]] | None:
    try:
        data = json.loads((project / VERIFY_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    engines = data.get("engines") if isinstance(data, dict) else None
    return engines if isinstance(engines, list) else None
