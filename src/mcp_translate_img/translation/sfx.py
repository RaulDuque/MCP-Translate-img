"""Efeitos sonoros: disposição e adaptação linguística (checkpoint 004-D §23, §24).

Um efeito sonoro não é diálogo. Este módulo:

1. diz se o efeito é **traduzível**, **gráfico** (desenho sem texto legível) ou
   **incerto** (``sfx_disposition``), a partir da classe, da leitura reconciliada e
   da opinião do modelo visual, quando houver. Nada sai das métricas por ser SFX;
2. adapta o efeito ao idioma de destino **só por glossário** (``adapt_sfx``). Sem
   entrada correspondente, não há adaptação: o efeito fica para o tradutor ou
   para a revisão. Nunca se inventa um som, e sons distintos não viram a mesma
   palavra genérica;
3. registra o original, a leitura, a adaptação, as alternativas e o motivo.

O glossário é dado de língua (``config/sfx/<destino>.json``), sem termo de obra, e
pode ser estendido pelo projeto (``extra``) ou corrigido à mão na revisão.

- ``keep_source``: a forma original já é usada em pt-BR (GRRR, ARGH, CRASH). O
  efeito é **equivalente**, não intraduzível: conta como concluído, não como
  traduzido (regra 25), e o original fica na página;
- ``mimetic``: palavra que descreve ação ou estado (não é som). A adaptação sempre
  fica pendente de revisão.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

SFX_VERSION = "1"
SFX_CLASSES = frozenset({"onomatopoeia", "stylized_sfx"})
SFX_TYPES = ("sound", "voice", "mimetic")
MAX_REPEAT = 4
_SCHEMA = "mcp-translate-img/sfx-glossary"


class SfxGlossaryError(ValueError):
    """Glossário de efeitos sonoros inválido."""


@dataclass(frozen=True, slots=True)
class SfxEntry:
    id: str
    source: str
    target: str
    type: str
    sound: str
    pattern: re.Pattern[str] | None = None
    unit: str | None = None
    keep_source: bool = False
    repeat: bool = False
    alternatives: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SfxAdaptation:
    original: str
    reading: str
    adaptation: str
    entry: str
    type: str
    sound: str
    equivalent: bool
    alternatives: tuple[str, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def needs_review(self) -> bool:
        return self.type == "mimetic"

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": SFX_VERSION,
            "original": self.original,
            "reading": self.reading,
            "adaptation": self.adaptation,
            "entry": self.entry,
            "type": self.type,
            "sound": self.sound,
            "equivalent": self.equivalent,
            "alternatives": list(self.alternatives),
            **({"notes": list(self.notes)} if self.notes else {}),
        }


def normalize_sfx(text: str) -> str:
    """Só letras (NFKC), Latim em maiúsculas: a chave de busca do glossário."""
    folded = unicodedata.normalize("NFKC", text)
    return "".join(c.upper() if c.isascii() else c for c in folded if c.isalpha())


def _repeating_unit(key: str) -> tuple[str, int]:
    """Menor bloco que, repetido, forma ``key`` (툭툭툭 → (툭, 3))."""
    for size in range(1, len(key) // 2 + 1):
        if len(key) % size == 0 and key[:size] * (len(key) // size) == key:
            return key[:size], len(key) // size
    return key, 1


def _entry(raw: Any, where: str) -> SfxEntry:
    if not isinstance(raw, dict):
        raise SfxGlossaryError(f"{where}: objeto esperado")
    for key in ("id", "source", "target", "type", "sound"):
        if not isinstance(raw.get(key), str):
            raise SfxGlossaryError(f"{where}: campo {key!r} deve ser texto")
    if raw["type"] not in SFX_TYPES:
        raise SfxGlossaryError(f"{where}: tipo inválido {raw['type']!r}")
    pattern, unit = raw.get("pattern"), raw.get("unit")
    if (pattern is None) == (unit is None):
        raise SfxGlossaryError(f"{where}: informe 'pattern' ou 'unit' (só um)")
    keep = bool(raw.get("keep_source", False))
    if not keep and not raw["target"].strip():
        raise SfxGlossaryError(f"{where}: 'target' vazio sem keep_source")
    try:
        compiled = re.compile(pattern) if isinstance(pattern, str) else None
    except re.error as exc:
        raise SfxGlossaryError(f"{where}: padrão inválido: {exc}") from exc
    alternatives = raw.get("alternatives", [])
    if not isinstance(alternatives, list) or not all(isinstance(a, str) for a in alternatives):
        raise SfxGlossaryError(f"{where}: 'alternatives' deve ser lista de textos")
    return SfxEntry(
        id=raw["id"], source=raw["source"], target=raw["target"], type=raw["type"],
        sound=raw["sound"], pattern=compiled,
        unit=normalize_sfx(unit) if isinstance(unit, str) else None,
        keep_source=keep, repeat=bool(raw.get("repeat", False)),
        alternatives=tuple(alternatives),
    )  # fmt: skip


@dataclass(frozen=True)
class SfxGlossary:
    target: str
    entries: tuple[SfxEntry, ...]

    @classmethod
    def parse(cls, data: Any, where: str = "glossário de SFX") -> SfxGlossary:
        if not isinstance(data, dict) or data.get("schema") != _SCHEMA:
            raise SfxGlossaryError(f"{where}: esquema {_SCHEMA!r} esperado")
        entries = data.get("entries")
        if not isinstance(entries, list):
            raise SfxGlossaryError(f"{where}: 'entries' deve ser lista")
        parsed = tuple(_entry(e, f"{where}.entries[{i}]") for i, e in enumerate(entries))
        ids = [e.id for e in parsed]
        if len(ids) != len(set(ids)):
            raise SfxGlossaryError(f"{where}: ids repetidos")
        return cls(str(data.get("target", "")), parsed)

    def extended(self, extra: Iterable[SfxEntry]) -> SfxGlossary:
        """Entradas do projeto têm prioridade sobre as genéricas."""
        return SfxGlossary(self.target, (*extra, *self.entries))

    def find(self, key: str, source: str) -> tuple[SfxEntry, int] | None:
        unit, count = _repeating_unit(key)
        for entry in self.entries:
            if entry.source != source:
                continue
            if entry.unit is not None:
                if key == entry.unit:
                    return entry, 1
                if unit == entry.unit:
                    return entry, count
            elif entry.pattern is not None and entry.pattern.search(key):
                return entry, count if entry.repeat else 1
        return None


def _data_file(target: str) -> Path | None:
    name = f"{target}.json"
    packaged = resources.files("mcp_translate_img").joinpath("_data", "sfx", name)
    if isinstance(packaged, Path) and packaged.is_file():
        return packaged
    checkout = Path(__file__).resolve().parents[3] / "config" / "sfx" / name
    return checkout if checkout.is_file() else None


@lru_cache(maxsize=8)
def load_sfx_glossary(target: str) -> SfxGlossary | None:
    """Glossário embutido do idioma de destino, ou None se não houver."""
    path = _data_file(target)
    if path is None:
        return None
    return SfxGlossary.parse(json.loads(path.read_text(encoding="utf-8")), path.name)


def script_language(text: str, fallback: str) -> str:
    """Idioma provável pela escrita (Hangul → ko, kana → ja); senão ``fallback``."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return fallback
    hangul = sum(1 for c in letters if "\uac00" <= c <= "\ud7af" or "\u3130" <= c <= "\u318f")
    kana = sum(1 for c in letters if "\u3040" <= c <= "\u30ff")
    if hangul / len(letters) >= 0.6:
        return "ko"
    if kana / len(letters) >= 0.6:
        return "ja"
    return fallback


def _trailing(text: str) -> str:
    match = re.search(r"[!?.…~]+$", text.strip())
    return match.group(0) if match else ""


def adapt_sfx(
    text: str, source_language: str, glossary: SfxGlossary | None
) -> SfxAdaptation | None:
    """Adaptação por glossário, ou None (sem evidência: nada é inventado)."""
    if glossary is None:
        return None
    reading = text.strip()
    language = script_language(reading, source_language.split("-")[0])
    key = normalize_sfx(reading)
    if not key:
        return None
    found = glossary.find(key, language)
    if found is None:
        return None
    entry, count = found
    notes: list[str] = []
    if entry.keep_source:
        adaptation = reading
        equivalent = True
    else:
        times = max(1, min(count, MAX_REPEAT))
        if count > MAX_REPEAT:
            notes.append(f"repetição reduzida de {count} para {MAX_REPEAT}")
        adaptation = " ".join([entry.target] * times) + _trailing(reading)
        equivalent = normalize_sfx(adaptation) == key
    if entry.type == "mimetic":
        notes.append("palavra mimética (ação, não som): confira na revisão")
    return SfxAdaptation(
        original=text, reading=reading, adaptation=adaptation, entry=entry.id,
        type=entry.type, sound=entry.sound, equivalent=equivalent,
        alternatives=entry.alternatives, notes=tuple(notes),
    )  # fmt: skip


def sfx_disposition(
    text_class: str,
    reconcile_state: str | None = None,
    visual_kind: str | None = None,
    visual_has_text: bool | None = None,
) -> str:
    """``translatable`` | ``graphic`` | ``uncertain`` | ``not_sfx``.

    Gráfico só quando o modelo visual diz que não há texto **e** a leitura não foi
    confirmada por motores independentes (o modelo sozinho não apaga texto lido).
    """
    if text_class not in SFX_CLASSES:
        return "not_sfx"
    if reconcile_state in ("confirmed", "manual"):
        return "translatable"
    if visual_has_text is False or visual_kind in ("drawing_no_text", "logo_watermark"):
        return "graphic"
    return "uncertain"


def sfx_summary(adaptations: Sequence[SfxAdaptation | None]) -> dict[str, int]:
    found = [a for a in adaptations if a is not None]
    return {
        "adapted": sum(1 for a in found if not a.equivalent),
        "equivalent": sum(1 for a in found if a.equivalent),
        "mimetic": sum(1 for a in found if a.type == "mimetic"),
        "no_entry": sum(1 for a in adaptations if a is None),
    }
