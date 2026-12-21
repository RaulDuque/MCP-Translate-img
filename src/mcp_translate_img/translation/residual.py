"""Idioma residual: trechos que ficaram no idioma de origem dentro da tradução (004-B §7).

Exemplos: "eu vou defeat você", "o heavenly demon chegou", "ele entrou na room".

Dois sinais, sempre com a posição de cada trecho e o motivo:

- **palavra comum do idioma de origem** (``common``): a palavra está numa lista
  curta de palavras frequentes do inglês que não existem em português nem em
  espanhol. Sinal forte: põe a unidade em revisão.
- **palavra copiada da origem** (``copied``): uma palavra de 5+ letras da origem
  reaparece igual na tradução, com morfologia típica do inglês (``-ing``,
  ``-ly``). Também põe em revisão. Palavras copiadas sem esses sinais costumam
  ser nomes e continuam só como aviso (``possible_untranslated``).

Não são erro, e nunca são sinalizados:

- nomes próprios em texto de caixa mista;
- termos do glossário da obra. Para manter um termo estrangeiro de propósito
  (técnica, marca, título), registre-o no glossário com destino igual à origem:
  a exceção vale por obra;
- palavras iguais nos dois idiomas, siglas, onomatopeias e endereços.

Nada é removido nem corrigido: a verificação só aponta.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

RESIDUAL_VERSION = "1"

# Palavras frequentes do inglês que NÃO existem como palavras do português nem do
# espanhol. Lista escrita para este projeto. Ficaram de fora, de propósito:
# palavras que colidem com PT/ES ("a", "as", "do", "no", "me", "come", "move",
# "face", "time", "some", "more", "for", "real", "total", "final", "item", "short",
# "son", "once", "sin") e empréstimos usuais em PT-BR ("ok", "rank", "skill",
# "boss", "game", "show", "site").
_EN_COMMON = frozenset(
    """
    the and you your yours yourself yourselves he him his she her hers herself himself
    they them their theirs themselves we our ours ourselves us it its itself this that
    these those what which who whom whose why how when where there here with without
    from into onto upon about above below under over after before between through during
    against among around because though although while until unless whether if or be
    been being am is are was were have has had having does did doing done will would
    shall should can could might must let lets get gets got getting gotten go goes going
    gone went comes came coming make makes made making take takes took taken taking give
    gives gave given giving see sees saw seen seeing look looks looked looking know
    knows knew known knowing think thinks thought thinking want wants wanted need needs
    needed tell tells told say says said ask asks asked find finds found feel feels felt
    leave leaves left keep keeps kept hold holds held bring brought begin began begun
    run runs ran running walk walked talk talking turn turned start started stop stopped
    try tried trying call called kill kills killed killing die dies died dying dead
    death live lived living fight fights fought fighting win wins won lose loses lost
    beat defeat defeated attack attacked escape escaped save saved help helped protect
    protected destroy destroyed wait waiting follow followed stay believe remember
    forget forgot understand happen happened happening become became seem seems mean
    means meant trust broke broken hurt hit room house home door window world people man
    men woman women child children boy boys girl girls friend friends enemy enemies
    father mother brother sister daughter king queen lord master sword power strength
    magic day night morning evening year years life lives way thing things place hand
    hands eye eyes head heart blood body water fire light dark darkness sky heaven
    heavenly demon demons god gods spirit soul war battle army armies soldier soldiers
    guard guards knight hunter hunters monster monsters beast dragon castle city town
    village road school money work job level weapon armor shield guild dungeon gate team
    party member members leader kid kids guy guys sir madam lady mister afterlife
    emergency broadcast council security young old new good bad great big small little
    long high low strong weak fast slow right wrong true false sure enough only just
    also even still already again ever always often very really quite too yes yeah hello
    hey please thank thanks sorry something anything everything someone anyone everyone
    somebody anybody everybody somewhere anywhere everywhere now then today tomorrow
    yesterday soon later first last next other another each every all both either any
    many much most less least few several own same such than well better best worse
    worst back away down up out off together alone maybe perhaps almost quickly slowly
    suddenly finally probably actually exactly especially particularly completely simply
    seriously beautiful ugly happy sad angry scared afraid crazy stupid idiot damn hell
    """.split()  # noqa: SIM905 (lista legível)
)

COMMON_WORDS: dict[str, frozenset[str]] = {"en": _EN_COMMON}
#: Colisões com o idioma de destino (palavras que lá existem): nunca sinalizadas.
_TARGET_COLLISIONS: dict[str, frozenset[str]] = {
    "pt": frozenset({"are", "like", "home", "so"}),
    "es": frozenset({"he", "has", "dice", "son", "so"}),
}
_EN_MORPHOLOGY = re.compile(r"(?:ing|ly|ness|ship)$")
_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")
_ONOMATOPOEIA = re.compile(r"(\w)\1\1|(\w{2})\2\2")
_DOMAIN = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|gg|cc|io|me|tv|co|br|kr|jp)\b", re.I)


@dataclass(frozen=True, slots=True)
class ResidualSpan:
    start: int
    end: int
    text: str
    reason: str  # common | copied

    def to_list(self) -> list[object]:
        return [self.start, self.end, self.text, self.reason]


def _base(language: str) -> str:
    return language.split("-")[0].lower()


def residual_spans(
    source: str,
    target: str,
    source_language: str,
    target_language: str,
    *,
    allowed: Iterable[str] = (),
    names: Iterable[str] = (),
) -> list[ResidualSpan]:
    """Trechos da tradução que parecem ter ficado no idioma de origem.

    ``allowed``: termos mantidos de propósito (glossário da obra). ``names``:
    nomes próprios conhecidos. Trechos adjacentes são unidos em um só.
    """
    src, tgt = _base(source_language), _base(target_language)
    if src == tgt:
        return []
    common = COMMON_WORDS.get(src, frozenset()) - _TARGET_COLLISIONS.get(tgt, frozenset())
    skip = {w.casefold() for term in [*allowed, *names] for w in _WORD.findall(term)}
    source_words = {w.casefold() for w in _WORD.findall(source)}
    masked = _DOMAIN.sub(lambda m: " " * len(m.group(0)), target)
    found: list[ResidualSpan] = []
    for match in _WORD.finditer(masked):
        word = match.group(0)
        key = word.casefold().replace("\u2019", "'")
        if key in skip or _ONOMATOPOEIA.search(key) or len(key) < 2:
            continue
        reason = None
        if key in common:
            reason = "common"
        elif src == "en" and len(key) >= 5 and key in source_words and _EN_MORPHOLOGY.search(key):
            reason = "copied"
        if reason:
            found.append(ResidualSpan(match.start(), match.end(), word, reason))
    return _merge(found, target)


def _merge(spans: list[ResidualSpan], target: str) -> list[ResidualSpan]:
    merged: list[ResidualSpan] = []
    for span in spans:
        if merged and target[merged[-1].end : span.start].strip() == "":
            last = merged[-1]
            reason = last.reason if last.reason == span.reason else "common"
            merged[-1] = ResidualSpan(last.start, span.end, target[last.start : span.end], reason)
        else:
            merged.append(span)
    return merged
