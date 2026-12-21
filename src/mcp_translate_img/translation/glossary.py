"""Glossários: termos protegidos, traduções preferidas e validação posterior.

Formato (YAML ou JSON, esquema ``mcp-translate-img/glossary`` v1)::

    schema: mcp-translate-img/glossary
    version: 1
    id: minha-obra
    source_language: en        # opcional; vazio = qualquer origem
    target_language: pt-BR     # opcional; vazio = qualquer destino
    entries:
      - source: Jack Valantier
        category: character
        gender: m
        keep: true             # não traduzir (mantém o original)
      - source: warp drive
        target: motor de dobra
        category: science
        variants: [warp-drive]     # outras grafias na origem
        accepted: [motores de dobra]  # outras formas aceitas no destino

Precedência (documentada em ``docs/GLOSSARIES.md``): **substituições pontuais**
> **glossário da obra** > **glossário global**. Entradas com a mesma origem
(sem diferenciar maiúsculas) são substituídas pela camada de maior precedência.

Proteção durante a tradução: cada ocorrência vira um marcador ``ZXQ0``,
``ZXQ1``... (na avaliação da Fase 3, marcadores alfanuméricos sobreviveram ao
modelo em 4/4 frases, contra 0/4 com ``⟦T0⟧``). Depois da tradução o marcador é
trocado pelo termo do destino. Se um marcador se perder, a unidade é
retraduzida sem proteção e marcada para revisão.

A busca respeita limites de palavra (``car`` não casa com ``scar``); em
textos sem espaços (japonês, chinês) a busca é literal.

Idiomas: cada entrada guarda o par de idiomas da sua camada. Com detecção
automática de idioma, ``for_pair(origem, destino)`` seleciona só as entradas
daquele par: um glossário en→pt-BR nunca é aplicado a uma fala coreana.

Entradas **não verificadas** (``verified: false``, por entrada ou no arquivo
inteiro) são apenas sugestões: não são protegidas nem impostas, e a ausência
delas na tradução gera só um aviso.

Termos repetidos: a validação conta as ocorrências na origem e as formas
esperadas no destino. Nenhuma ocorrência = violação (revisão). Menos
ocorrências que na origem = aviso, porque o destino pode legitimamente usar
pronome ou elipse ("Mira... Mira!" → "Mira... ela!").
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from mcp_translate_img.errors import TranslationInputError
from mcp_translate_img.models import normalize_language_tag
from mcp_translate_img.safe_output import path_kind

GLOSSARY_SCHEMA = "mcp-translate-img/glossary"
CATEGORIES = (
    "character",
    "place",
    "organization",
    "technique",
    "science",
    "medical",
    "fantasy",
    "term",
    "other",
)
GENDERS = ("m", "f", "n")
MAX_GLOSSARY_BYTES = 4 * 1024 * 1024
MAX_ENTRIES = 20_000
PLACEHOLDER = "ZXQ{}"
_PLACEHOLDER_RE = re.compile(r"ZXQ(\d+)")
_NO_SPACE_SCRIPTS = re.compile(r"[぀-ヿ㐀-鿿豈-﫿]")

#: Artigos e contrações do português: masculino ↔ feminino.
_PT_ARTICLES = {
    "o": "a", "os": "as", "do": "da", "dos": "das", "no": "na", "nos": "nas",
    "ao": "à", "aos": "às", "pelo": "pela", "pelos": "pelas", "um": "uma",
    "uns": "umas", "num": "numa", "dum": "duma", "este": "esta", "esse": "essa",
    "aquele": "aquela", "meu": "minha", "teu": "tua", "seu": "sua", "nosso": "nossa",
}  # fmt: skip
_PT_ARTICLES_F = {v: k for k, v in _PT_ARTICLES.items()}


@dataclass(frozen=True, slots=True)
class GlossaryEntry:
    source: str
    target: str | None = None  # None com keep=True: manter o original
    keep: bool = False
    category: str = "term"
    gender: str | None = None
    variants: tuple[str, ...] = ()
    accepted: tuple[str, ...] = ()
    case_sensitive: bool = False
    notes: str = ""
    layer: str = "work"
    #: ``False``: sugestão não verificada pelo responsável da obra (nunca imposta).
    verified: bool = True
    source_language: str | None = None
    target_language: str | None = None
    rank: int = 0  # precedência da camada (maior vence)

    @property
    def key(self) -> str:
        return self.source if self.case_sensitive else self.source.casefold()

    def rendered(self, matched: str) -> str:
        """Forma no destino: a tradução preferida ou o original (``keep``)."""
        return matched if self.keep or self.target is None else self.target

    def expected_forms(self, matched: str) -> list[str]:
        forms = [self.rendered(matched), *self.accepted]
        if self.keep:
            forms.append(self.source)
        return list(dict.fromkeys(forms))

    def matches_pair(self, source: str, target: str) -> bool:
        return _lang_ok(self.source_language, source) and _lang_ok(self.target_language, target)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "keep": self.keep,
            "category": self.category,
            "gender": self.gender,
            "variants": list(self.variants),
            "accepted": list(self.accepted),
            "case_sensitive": self.case_sensitive,
            "notes": self.notes,
            "layer": self.layer,
            "verified": self.verified,
            "source_language": self.source_language,
            "target_language": self.target_language,
        }


def _lang_ok(rule: str | None, actual: str) -> bool:
    """``None`` = qualquer idioma; ``pt`` aceita ``pt-BR``; ``pt-BR`` exige ``pt-BR``."""
    return rule is None or rule == actual or actual.split("-")[0] == rule


@dataclass(frozen=True, slots=True)
class Match:
    entry: GlossaryEntry
    start: int
    end: int
    text: str


@dataclass(frozen=True, slots=True)
class Protected:
    text: str
    placeholders: tuple[tuple[str, Match], ...]


@dataclass(frozen=True, slots=True)
class Violation:
    term: str
    expected: tuple[str, ...]
    kind: str  # missing | fewer_occurrences | unverified_missing
    source_count: int = 1
    target_count: int = 0

    @property
    def blocking(self) -> bool:
        """Só a ausência total de um termo verificado exige revisão."""
        return self.kind == "missing"

    def to_dict(self) -> dict[str, Any]:
        return {
            "term": self.term,
            "expected": list(self.expected),
            "kind": self.kind,
            "source_count": self.source_count,
            "target_count": self.target_count,
            "blocking": self.blocking,
        }


def _boundary_pattern(term: str, case_sensitive: bool) -> re.Pattern[str]:
    escaped = re.escape(term).replace(r"\ ", r"\s+")
    no_spaces = _NO_SPACE_SCRIPTS.search(term)
    body = escaped if no_spaces else rf"(?<![\w-]){escaped}(?![\w-])"
    return re.compile(body, 0 if case_sensitive else re.IGNORECASE)


@dataclass(frozen=True)
class Glossary:
    """Conjunto imutável de entradas já mescladas pelas camadas de precedência."""

    entries: tuple[GlossaryEntry, ...] = ()
    ids: tuple[str, ...] = ()
    source_language: str | None = None
    target_language: str | None = None
    _patterns: tuple[tuple[re.Pattern[str], GlossaryEntry], ...] = field(
        default=(), repr=False, compare=False
    )

    def __post_init__(self) -> None:
        patterns = []
        for entry in self.entries:
            for form in (entry.source, *entry.variants):
                patterns.append((_boundary_pattern(form, entry.case_sensitive), entry, form))
        # Termos mais longos primeiro: "jack valantier" vence "jack".
        patterns.sort(key=lambda item: -len(item[2]))
        object.__setattr__(self, "_patterns", tuple((p, e) for p, e, _f in patterns))

    @property
    def sha256(self) -> str:
        """Hash canônico do conteúdo: entra na validade dos resultados."""
        payload = json.dumps(
            [e.to_dict() for e in sorted(self.entries, key=lambda e: e.key)],
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def applies_to(self, source: str, target: str) -> bool:
        return bool(self.for_pair(source, target).entries)

    def for_pair(self, source: str, target: str) -> Glossary:
        """Entradas válidas para ``source→target`` (a de maior precedência por termo)."""
        if not (_lang_ok(self.source_language, source) and _lang_ok(self.target_language, target)):
            return Glossary()
        cache: dict[tuple[str, str], Glossary] = self.__dict__.setdefault("_pair_cache", {})
        if (source, target) not in cache:
            chosen: dict[str, GlossaryEntry] = {}
            for entry in sorted(self.entries, key=lambda e: e.rank):
                if entry.matches_pair(source, target):
                    chosen[entry.key] = entry
            cache[(source, target)] = Glossary(
                entries=tuple(chosen.values()),
                ids=self.ids,
                source_language=source,
                target_language=target,
            )
        return cache[(source, target)]

    def find(self, text: str) -> list[Match]:
        """Ocorrências sem sobreposição, priorizando os termos mais longos."""
        taken: list[tuple[int, int]] = []
        found: list[Match] = []
        for pattern, entry in self._patterns:
            for m in pattern.finditer(text):
                if any(m.start() < end and start < m.end() for start, end in taken):
                    continue
                taken.append((m.start(), m.end()))
                found.append(Match(entry, m.start(), m.end(), m.group(0)))
        return sorted(found, key=lambda m: m.start)

    def protect(self, text: str) -> Protected:
        """Troca por marcadores só os termos **verificados** (sugestões não são impostas)."""
        matches = [m for m in self.find(text) if m.entry.verified]
        if _PLACEHOLDER_RE.search(text):
            return Protected(text, ())  # texto já contém o padrão: não arriscar
        pieces: list[str] = []
        placeholders: list[tuple[str, Match]] = []
        cursor = 0
        for index, match in enumerate(matches):
            token = PLACEHOLDER.format(index)
            pieces.append(text[cursor : match.start])
            pieces.append(token)
            placeholders.append((token, match))
            cursor = match.end
        pieces.append(text[cursor:])
        return Protected("".join(pieces), tuple(placeholders))

    @staticmethod
    def restore(translated: str, protected: Protected, target: str) -> tuple[str, list[str]]:
        """Troca os marcadores pelos termos do destino. Devolve (texto, marcadores perdidos)."""
        lost: list[str] = []
        result = translated
        for token, match in protected.placeholders:
            occurrences = len(re.findall(rf"(?<!\d){token}(?!\d)", result))
            if occurrences != 1:
                lost.append(token)
                continue
            replacement = match.entry.rendered(match.text)
            if target.startswith("pt") and match.entry.gender in ("m", "f"):
                result = _agree_article(result, token, match.entry.gender)
            result = re.sub(rf"(?<!\d){token}(?!\d)", _literal(replacement), result)
        return result, lost

    def validate(self, source_text: str, translation: str) -> list[Violation]:
        """Confere, por entrada, as ocorrências na origem contra as formas no destino."""
        violations: list[Violation] = []
        haystack = translation.casefold()
        grouped: dict[int, list[Match]] = {}
        for match in self.find(source_text):
            grouped.setdefault(id(match.entry), []).append(match)
        for matches in grouped.values():
            entry = matches[0].entry
            forms = list(dict.fromkeys(f for m in matches for f in entry.expected_forms(m.text)))
            found = _count_forms(haystack, forms)
            term = matches[0].text
            if found == 0:
                kind = "missing" if entry.verified else "unverified_missing"
            elif found < len(matches) and entry.verified:
                kind = "fewer_occurrences"
            else:
                continue
            violations.append(Violation(term, tuple(forms), kind, len(matches), found))
        return violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "ids": list(self.ids),
            "sha256": self.sha256,
            "source_language": self.source_language,
            "target_language": self.target_language,
            "entries": len(self.entries),
        }


def _count_forms(haystack: str, forms: Sequence[str]) -> int:
    """Ocorrências sem sobreposição de qualquer das formas (mais longas primeiro)."""
    patterns = [
        _boundary_pattern(f.casefold(), True).pattern
        for f in sorted(forms, key=len, reverse=True)
        if f
    ]
    if not patterns:
        return 0
    return len(re.findall("|".join(f"(?:{p})" for p in patterns), haystack))


def _agree_article(text: str, token: str, gender: str) -> str:
    """Ajusta o artigo/contração imediatamente antes do marcador (só português)."""
    table = _PT_ARTICLES if gender == "f" else _PT_ARTICLES_F

    def fix(m: re.Match[str]) -> str:
        word = m.group(1)
        replacement = table.get(word.lower())
        if replacement is None:
            return m.group(0)
        if word[0].isupper():
            replacement = replacement[0].upper() + replacement[1:]
        return f"{replacement}{m.group(2)}{token}"

    return re.sub(rf"\b(\w+)(\s+){token}(?!\d)", fix, text)


# ----------------------------------------------------------------- carregamento


def _as_list(value: Any, where: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise TranslationInputError(f"{where}: lista de textos esperada")
    return tuple(v.strip() for v in value)


def parse_entry(
    raw: Any, where: str, layer: str, *, default_verified: bool = True
) -> GlossaryEntry:
    if not isinstance(raw, dict):
        raise TranslationInputError(f"{where}: objeto esperado")
    unknown = set(raw) - {
        "source", "target", "keep", "category", "gender", "variants", "accepted",
        "case_sensitive", "notes", "verified",
    }  # fmt: skip
    if unknown:
        raise TranslationInputError(f"{where}: campos desconhecidos {sorted(unknown)}")
    source = raw.get("source")
    if not isinstance(source, str) or not source.strip() or len(source) > 200:
        raise TranslationInputError(f"{where}.source: texto de 1 a 200 caracteres esperado")
    if _PLACEHOLDER_RE.search(source):
        raise TranslationInputError(f"{where}.source: não pode conter o padrão reservado ZXQn")
    target = raw.get("target")
    keep = bool(raw.get("keep", False))
    if target is not None and (not isinstance(target, str) or not target.strip()):
        raise TranslationInputError(f"{where}.target: texto não vazio esperado")
    if target is None and not keep:
        raise TranslationInputError(f"{where}: informe 'target' ou 'keep: true'")
    if target is not None and keep:
        raise TranslationInputError(f"{where}: use 'target' ou 'keep', não os dois")
    category = raw.get("category", "term")
    if category not in CATEGORIES:
        raise TranslationInputError(f"{where}.category: use um de {CATEGORIES}")
    gender = raw.get("gender")
    if gender is not None and gender not in GENDERS:
        raise TranslationInputError(f"{where}.gender: use um de {GENDERS}")
    notes = raw.get("notes", "")
    if not isinstance(notes, str):
        raise TranslationInputError(f"{where}.notes: texto esperado")
    verified = raw.get("verified", default_verified)
    if not isinstance(verified, bool):
        raise TranslationInputError(f"{where}.verified: true/false")
    variants = _as_list(raw.get("variants"), f"{where}.variants")
    accepted = _as_list(raw.get("accepted"), f"{where}.accepted")
    for value in (target or "", *variants, *accepted):
        if _PLACEHOLDER_RE.search(value):
            raise TranslationInputError(f"{where}: o padrão ZXQn é reservado aos marcadores")
    return GlossaryEntry(
        source=source.strip(),
        target=target.strip() if isinstance(target, str) else None,
        keep=keep,
        category=category,
        gender=gender,
        variants=variants,
        accepted=accepted,
        case_sensitive=bool(raw.get("case_sensitive", False)),
        notes=notes,
        layer=layer,
        verified=verified,
    )


@dataclass(frozen=True, slots=True)
class GlossaryLayer:
    id: str
    entries: tuple[GlossaryEntry, ...]
    source_language: str | None
    target_language: str | None


def parse_glossary(data: Any, where: str, layer: str) -> GlossaryLayer:
    if not isinstance(data, dict):
        raise TranslationInputError(f"{where}: mapeamento esperado")
    if data.get("schema") != GLOSSARY_SCHEMA or data.get("version") != 1:
        raise TranslationInputError(f"{where}: esperado schema {GLOSSARY_SCHEMA!r} version 1")
    gid = data.get("id")
    if not isinstance(gid, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", gid):
        raise TranslationInputError(f"{where}.id: identificador inválido")
    langs: list[str | None] = []
    for key in ("source_language", "target_language"):
        value = data.get(key)
        try:
            langs.append(normalize_language_tag(value) if value else None)
        except (ValueError, AttributeError) as exc:
            raise TranslationInputError(f"{where}.{key}: {exc}") from exc
    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list) or len(raw_entries) > MAX_ENTRIES:
        raise TranslationInputError(f"{where}.entries: lista de até {MAX_ENTRIES} itens")
    verified = data.get("verified", True)
    if not isinstance(verified, bool):
        raise TranslationInputError(f"{where}.verified: true/false")
    entries = [
        replace(
            parse_entry(e, f"{where}.entries[{i}]", layer, default_verified=verified),
            source_language=langs[0],
            target_language=langs[1],
        )
        for i, e in enumerate(raw_entries)
    ]
    keys = [e.key for e in entries]
    duplicated = sorted({k for k in keys if keys.count(k) > 1})
    if duplicated:
        raise TranslationInputError(f"{where}: termos repetidos na mesma camada: {duplicated}")
    return GlossaryLayer(gid, tuple(entries), langs[0], langs[1])


def load_glossary_file(path: Path, layer: str = "work") -> GlossaryLayer:
    if path_kind(path) != "file":
        raise TranslationInputError(f"glossário {path} não é arquivo comum (links recusados)")
    if path.stat().st_size > MAX_GLOSSARY_BYTES:
        raise TranslationInputError(f"glossário {path} excede {MAX_GLOSSARY_BYTES} bytes")
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
    except (OSError, UnicodeDecodeError, ValueError, yaml.YAMLError) as exc:
        raise TranslationInputError(f"glossário {path} inválido: {exc}") from exc
    return parse_glossary(data, str(path), layer)


def merge_layers(
    layers: Sequence[GlossaryLayer],
    *,
    source_language: str | None = None,
    target_language: str | None = None,
) -> Glossary:
    """Mescla em ordem crescente de precedência (global, obra, substituições).

    Camadas restritas a outro par de idiomas são ignoradas.
    """
    merged: dict[tuple[str, str | None, str | None], GlossaryEntry] = {}
    ids: list[str] = []
    for rank, layer in enumerate(layers):
        if source_language and not _lang_ok(layer.source_language, source_language):
            continue
        if target_language and not _lang_ok(layer.target_language, target_language):
            continue
        ids.append(layer.id)
        for entry in layer.entries:
            tagged = replace(
                entry,
                rank=rank,
                source_language=entry.source_language or layer.source_language,
                target_language=entry.target_language or layer.target_language,
            )
            merged[(entry.key, tagged.source_language, tagged.target_language)] = tagged
    return Glossary(
        entries=tuple(merged.values()),
        ids=tuple(ids),
        source_language=source_language,
        target_language=target_language,
    )


def empty_glossary() -> Glossary:
    return Glossary()


def entries_from(items: Iterable[dict[str, Any]], layer: str = "override") -> GlossaryLayer:
    """Camada de substituições pontuais (ex.: vindas da revisão manual)."""
    entries = tuple(parse_entry(item, f"{layer}[{i}]", layer) for i, item in enumerate(items))
    return GlossaryLayer(layer, entries, None, None)


def _literal(value: str) -> Callable[[re.Match[str]], str]:
    """Substituição literal para ``re.sub`` (sem interpretar barras invertidas)."""

    def replace(_match: re.Match[str]) -> str:
        return value

    return replace
