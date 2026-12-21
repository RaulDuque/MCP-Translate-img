"""Normalização de caixa da entrada do tradutor automático (checkpoint 004-B).

Balões de quadrinhos costumam vir inteiramente em MAIÚSCULAS. Os modelos de
tradução automática foram treinados com texto em caixa normal e erram muito mais
com caixa alta: na avaliação em obra real, a mesma frase em maiúsculas perdeu
palavras ("NO MANA INTERFERENCE" → "não houvesse interferência"), trocou
significados ("DEFEAT" → "defender") ou voltou sem tradução ("DEMON" → "DEMON").
Em caixa de frase, o mesmo modelo acertou.

Esta normalização muda **só o texto enviado ao tradutor**. O texto de origem
(OCR), a correção humana e a tradução continuam como estão, e o estilo de saída
(ex.: minúsculas do PT-BR v9) é aplicado depois, como antes.

Regras (sem dicionário de palavras):

- só vale para escritas com caixa (latina, grega, cirílica) e textos em que pelo
  menos 80% das letras são maiúsculas;
- tudo vai para minúsculas; maiúscula no início do texto e depois de ``.``,
  ``!``, ``?`` e ``…``;
- o pronome inglês ``I`` (e ``I'm``, ``I'll``…) volta a ser maiúsculo;
- títulos abreviados do inglês (``MR.``, ``MRS.``, ``DR.``…) perdem o ponto, que o
  tradutor confundia com fim de frase ("Senhor. Jin"), e a palavra seguinte
  ganha maiúscula (provável nome);
- termos conhecidos (glossário, nomes vistos em texto de caixa mista da mesma
  obra) voltam com a grafia conhecida.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

#: Fração mínima de maiúsculas entre as letras para normalizar.
UPPER_FRACTION = 0.8
MIN_LETTERS = 2
CASING_VERSION = "1"

_HONORIFICS = {"mr": "Mr", "mrs": "Mrs", "ms": "Ms", "dr": "Dr", "st": "St", "jr": "Jr"}
_HONORIFIC_RE = re.compile(r"\b(mr|mrs|ms|dr|st|jr)\.(\s+)(\w)", re.IGNORECASE)
_OPENERS = "\"'\u201c\u2018(\\-\u2013\u2014\u00a1\u00bf"
_SENTENCE_START = re.compile(f"(^|[.!?\u2026]\\s+|^[{_OPENERS}]+)(\\w)")
_EN_I = re.compile(r"\bi\b(?=('m|'ll|'d|'ve|\s|[,.!?…]|$))")


def _cased(char: str) -> bool:
    return char.lower() != char.upper()


def mostly_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha() and _cased(c)]
    if len(letters) < MIN_LETTERS:
        return False
    return sum(c.isupper() for c in letters) / len(letters) >= UPPER_FRACTION


def sentence_case(text: str, language: str, *, known_terms: Iterable[str] = ()) -> tuple[str, bool]:
    """Devolve ``(texto para o tradutor, mudou?)``. Não altera texto de caixa mista."""
    if not mostly_upper(text):
        return text, False
    out = text.lower()
    out = _SENTENCE_START.sub(lambda m: m.group(1) + m.group(2).upper(), out)
    base = language.split("-")[0].lower()
    if base == "en":
        out = _EN_I.sub("I", out)
        out = _HONORIFIC_RE.sub(
            lambda m: f"{_HONORIFICS[m.group(1).lower()]}{m.group(2)}{m.group(3).upper()}", out
        )
    for term in sorted({t for t in known_terms if t.strip()}, key=len, reverse=True):
        if term.isupper() and len(term) > 1 and not term.isalpha():
            continue
        pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
        out = pattern.sub(term.replace("\\", "\\\\"), out)
    return out, out != text


_MIXED_NAME = re.compile(r"(?<![.!?…]\s)(?<!^)\b([A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?)\b")


def names_from_mixed_case(texts: Iterable[str]) -> set[str]:
    """Palavras com inicial maiúscula no meio de frases de caixa mista (prováveis
    nomes próprios), para restaurar a grafia em textos da mesma obra em caixa alta."""
    found: set[str] = set()
    for text in texts:
        if mostly_upper(text):
            continue
        for match in _MIXED_NAME.finditer(text):
            word = match.group(1)
            if len(word) >= 3 and word.lower() not in _COMMON_TITLECASE:
                found.add(word)
    return found


#: Palavras que aparecem com maiúscula no meio da frase sem serem nomes.
_COMMON_TITLECASE = {"the", "and", "but", "you", "your", "this", "that", "what", "why", "how"}
