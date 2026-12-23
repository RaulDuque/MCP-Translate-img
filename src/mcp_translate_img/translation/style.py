"""Aplicação de perfis de estilo ao texto traduzido.

O motor é guiado por dados: cada regra só roda se o perfil a declarar. Assim o
perfil PT-BR v9 não é aplicado a outros idiomas (``load_style`` exige
compatibilidade de locale) e um perfil novo pode reutilizar as mesmas regras.
Sem perfil (modo **neutro**), apenas espaços são normalizados.

Regras disponíveis (chave no YAML → identificador registrado na unidade):

* ``prefer`` → ``prefer:<de>→<para>`` (troca palavras inteiras; ex.: tá→está)
* ``avoid_internet_abbreviations`` + ``internet_abbreviations`` → ``abbrev:…``
* ``avoid_enclisis`` (só português) → ``enclisis:…`` (encontrá-lo → encontrar ele;
  diga-me → me diga). Heurística: só padrões de alta confiança; registrada.
* ``stutter_style: hyphen`` → ``stutter`` (origem "W-what" → "o-o que")
* ``onomatopoeia`` → ``onomatopoeia:…`` (só quando a palavra aparece na origem)
* ``question_mark_from_source`` → ``question_mark``
* ``case: lower`` → ``case:lower`` (por último, inclusive nomes, como no manual)

``short_bubble_synonyms`` **não** é aplicado: a Fase 4 nunca reescreve a
tradução para caber no balão (Ordem 004, §13); sinaliza ``overflow``. Fica
registrado em ``not_applied``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from mcp_translate_img.config import StyleProfile

_STUTTER_SOURCE = re.compile(r"^\W*(\w{1,3})-\1", re.IGNORECASE)
# encontrá-lo, vê-la, parti-los, pô-las (infinitivo + pronome oblíquo)
_ENCLISIS_INF = re.compile(r"\b(\w+?)([áâêéíiô])-(los|las|lo|la)\b(?!-)", re.IGNORECASE)
_INF_ENDINGS = {"á": "ar", "â": "ar", "ê": "er", "é": "er", "í": "ir", "i": "ir", "ô": "or"}
_OBLIQUE = {"lo": "ele", "la": "ela", "los": "eles", "las": "elas"}
# diga-me, acalme-se, deixe-nos, dá-me (verbo + pronome átono)
_ENCLISIS_ATONE = re.compile(r"\b([a-záâãàéêíóôõúç]{2,})-(me|te|se|nos)\b(?!-)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class StyleResult:
    text: str
    applied: tuple[str, ...] = ()
    not_applied: tuple[str, ...] = ()
    warnings: tuple[str, ...] = field(default=())


def _match_case(original: str, replacement: str) -> str:
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[:1].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _replace_words(text: str, mapping: dict[str, str], tag: str, applied: list[str]) -> str:
    for source, target in mapping.items():
        pattern = re.compile(rf"(?<![\w-]){re.escape(source)}(?![\w-])", re.IGNORECASE)
        if pattern.search(text):
            text = pattern.sub(_cased(target), text)
            applied.append(f"{tag}:{source}→{target}")
    return text


def _enclisis(text: str, applied: list[str]) -> str:
    def infinitive(m: re.Match[str]) -> str:
        stem, vowel, pronoun = m.group(1), m.group(2), m.group(3)
        verb = stem + _INF_ENDINGS[vowel.lower()]
        applied.append(f"enclisis:{m.group(0)}→{verb} {_OBLIQUE[pronoun.lower()]}")
        return f"{verb} {_OBLIQUE[pronoun.lower()]}"

    text = _ENCLISIS_INF.sub(infinitive, text)

    def atone(m: re.Match[str]) -> str:
        verb, pronoun = m.group(1), m.group(2)
        result = f"{pronoun.lower()} {verb.lower() if verb[:1].isupper() else verb}"
        applied.append(f"enclisis:{m.group(0)}→{result}")
        return _match_case(verb, result)

    return _ENCLISIS_ATONE.sub(atone, text)


def _stutter(text: str, source: str, applied: list[str]) -> str:
    if not _STUTTER_SOURCE.search(source) or _STUTTER_SOURCE.search(text):
        return text
    m = re.match(r"^(\W*)(\w+)", text)
    if m is None:
        return text
    word = m.group(2)
    head = word if len(word) <= 2 else word[0]
    applied.append("stutter")
    return f"{m.group(1)}{head}-{word.lower()}{text[m.end() :]}"


def _onomatopoeia(text: str, source: str, mapping: dict[str, str], applied: list[str]) -> str:
    for word in re.findall(r"\w+", source):
        target = mapping.get(word.lower())
        if target is None:
            continue
        pattern = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)
        if pattern.search(text):
            text = pattern.sub(_cased(target), text)
            applied.append(f"onomatopoeia:{word.lower()}→{target}")
    return text


def _question_mark(text: str, source: str, applied: list[str]) -> str:
    if not re.search(r"[?？]\W*$", source) or re.search(r"\?\W*$", text):  # noqa: RUF001
        return text
    stripped = text.rstrip()
    if stripped.endswith("."):
        stripped = stripped[:-1]
    applied.append("question_mark")
    return stripped + "?"


def _str_map(value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        return {}
    return {str(k): str(v) for k, v in value.items() if isinstance(k, str) and v is not None}


def apply_style(text: str, source: str, profile: StyleProfile | None) -> StyleResult:
    """Aplica o perfil a uma tradução. ``source`` é o texto original da unidade."""
    applied: list[str] = []
    result = re.sub(r"\s+", " ", text).strip()
    if profile is None:
        return StyleResult(result, ("neutral",))
    rules = profile.rules
    portuguese = profile.locale.startswith("pt")

    result = _replace_words(result, dict(profile.prefer), "prefer", applied)
    if rules.get("avoid_internet_abbreviations"):
        result = _replace_words(
            result, _str_map(rules.get("internet_abbreviations")), "abbrev", applied
        )
    if rules.get("avoid_enclisis") and portuguese:
        result = _enclisis(result, applied)
    if rules.get("stutter_style") == "hyphen":
        result = _stutter(result, source, applied)
    onomatopoeia = _str_map(rules.get("onomatopoeia"))
    if onomatopoeia:
        result = _onomatopoeia(result, source, onomatopoeia, applied)
    if rules.get("question_mark_from_source"):
        result = _question_mark(result, source, applied)
    if profile.case == "lower":
        result = result.lower()
        applied.append("case:lower")
    elif profile.case == "upper":
        result = result.upper()
        applied.append("case:upper")

    not_applied = []
    if rules.get("short_bubble_synonyms"):
        not_applied.append("short_bubble_synonyms: exige formato do balão (Fase 4)")
    return StyleResult(result, tuple(applied), tuple(not_applied))


def _cased(target: str) -> Callable[[re.Match[str]], str]:
    """Substituição que imita maiúsculas/minúsculas da palavra encontrada."""

    def replace(match: re.Match[str]) -> str:
        return _match_case(match.group(0), target)

    return replace
