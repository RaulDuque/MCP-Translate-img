"""Verificações linguísticas conservadoras entre origem e tradução (checkpoint 004-A).

Sinalizam **possíveis** perdas de informação:

- negações;
- números;
- nomes próprios;
- unidades de medida;
- interrogações;
- trechos inteiros (tradução curta demais);
- endereços (domínios) e tradução sem letras, como "♪ ♪ ♪" gerado a partir de ruído;
- (004-B) idioma residual com posições (``residual.py``), troca de pessoa verbal
  (você → ele), troca de gênero de pronomes, repetição artificial, conteúdo
  acrescentado, escrita misturada e frase incompleta.

Não são prova de qualidade, nem positiva nem negativa. Nunca corrigem o texto: só
produzem achados, que viram motivos de revisão. Não há exceção para nenhuma frase
específica. As regras são genéricas, por idioma.

Limites conhecidos, documentados em ``docs/LIMITATIONS.md``:

- Negação em japonês, coreano e chinês é detectada por partículas e pode dar falso
  positivo. Exemplos: 少ない ("poucos") contém ない; 不过 ("mas") contém 不;
  안 também significa "dentro".
- Nomes próprios só são procurados em texto com caixa mista. Em balões todo em
  maiúsculas, caso comum em quadrinhos, não há como distinguir nomes por caixa. Os
  nomes do glossário são conferidos à parte (``glossary.validate``).
- Números por extenso só são reconhecidos de 0 a 12 em en, pt e es.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from mcp_translate_img.translation.residual import residual_spans

CHECKS_VERSION = "4"


@dataclass(frozen=True, slots=True)
class CheckFinding:
    code: str
    message: str
    #: ``False``: só aviso (não põe a unidade em revisão), por ter muitos falsos
    #: positivos medidos na avaliação real (ex.: nomes próprios mantidos).
    blocking: bool = True
    #: Trechos da tradução envolvidos: ``(início, fim, texto, motivo)``.
    spans: tuple[tuple[int, int, str, str], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message}
        if not self.blocking:
            out["severity"] = "aviso"
        if self.spans:
            out["spans"] = [list(s) for s in self.spans]
        return out


def _base(language: str) -> str:
    return language.split("-")[0].lower()


# ------------------------------------------------------------------- negações

_WORD_NEGATIONS: dict[str, tuple[str, ...]] = {
    "en": (
        "no", "not", "never", "nothing", "nobody", "none", "neither", "nor", "nowhere",
        "nah", "nope", "naw", "without", "cannot", "noone", "ain't",
    ),
    "pt": (
        "não", "nao", "nunca", "nada", "ninguém", "ninguem", "nem", "jamais", "nenhum",
        "nenhuma", "nenhuns", "nenhumas", "sem", "tampouco",
    ),
    "es": (
        "no", "nunca", "nada", "nadie", "ni", "jamás", "jamas", "ninguno", "ninguna",
        "ningún", "ningun", "sin", "tampoco",
    ),
}  # fmt: skip
_EN_CONTRACTION = re.compile("[a-z]n['\u2019]t\\b")
# Partículas (substrings) para escritas sem espaço entre palavras.
_PARTICLE_NEGATIONS: dict[str, tuple[str, ...]] = {
    "ja": ("ない", "なかっ", "ません", "ねえ", "ねぇ", "じゃない", "無い"),
    "zh": ("不", "没", "沒", "别", "別", "无", "無", "非", "未", "莫", "勿"),
    "ko": ("않", "못", "없", "아니", "말아", "마라", "마세요", "안 "),
}
_WORD = re.compile("[^\\W\\d_]+(?:['\u2019][^\\W\\d_]+)?", re.UNICODE)


def _words(text: str) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text)]


def has_negation(text: str, language: str) -> bool | None:
    """``True``/``False``; ``None`` quando o idioma não é coberto."""
    base = _base(language)
    if base in _WORD_NEGATIONS:
        words = set(_words(text))
        if words & set(_WORD_NEGATIONS[base]):
            return True
        return bool(base == "en" and _EN_CONTRACTION.search(text.casefold()))
    if base in _PARTICLE_NEGATIONS:
        return any(p in text for p in _PARTICLE_NEGATIONS[base])
    return None


# ------------------------------------------------------------------- números

_NUMBER = re.compile(r"\d+(?:[.,\s]\d{3})*(?:[.,]\d+)?")
_NUMBER_WORDS: dict[str, dict[str, int]] = {
    "en": {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
           "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12},
    "pt": {"zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "três": 3, "tres": 3,
           "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
           "onze": 11, "doze": 12},
    "es": {"cero": 0, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
           "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12},
}  # fmt: skip


def _normalize_number(raw: str) -> str:
    digits = re.sub(r"\s", "", raw)
    # 1,000 / 1.000 (milhar) → 1000; 3,5 / 3.5 (decimal) → 3.5
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", digits):
        return re.sub(r"[.,]", "", digits)
    return digits.replace(",", ".")


def numbers_in(text: str, language: str) -> Counter[str]:
    text = unicodedata.normalize("NFKC", text)  # dígitos de largura total → ASCII
    found = Counter(_normalize_number(m.group()) for m in _NUMBER.finditer(text))
    words = _NUMBER_WORDS.get(_base(language), {})
    for word in _words(text):
        if word in words:
            found[str(words[word])] += 1
    return found


# ------------------------------------------------------------------- unidades

_UNIT_AFTER_NUMBER = re.compile(
    r"\d\s*(%|°c|°f|°|km/h|km|cm|mm|kg|mg|ml|m|g|l|h|min|s)(?![^\W\d_])", re.IGNORECASE
)
_CURRENCY = re.compile(r"[$€£¥₩]")


def units_in(text: str) -> Counter[str]:
    text = unicodedata.normalize("NFKC", text).casefold()
    found = Counter(m.group(1) for m in _UNIT_AFTER_NUMBER.finditer(text))
    found.update(_CURRENCY.findall(text))
    return found


# ------------------------------------------------------------------- nomes

_CAPITALIZED = re.compile(r"\b[A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?\b")
_NOT_NAMES = frozenset(
    {"I", "I'm", "I'll", "I'd", "I've", "Mr", "Mrs", "Ms", "Dr", "Sir", "Lord", "Lady", "OK",
     "Okay", "Oh", "Hey", "Yes", "No", "God", "Monday", "Tuesday", "Wednesday", "Thursday",
     "Friday", "Saturday", "Sunday"}
)  # fmt: skip


def _mostly_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.6


def names_in(text: str) -> list[str]:
    """Palavras com inicial maiúscula fora do início de frase (só texto com caixa mista)."""
    if _mostly_upper(text):
        return []
    names = []
    for match in _CAPITALIZED.finditer(text):
        before = text[: match.start()].rstrip()
        if not before or before[-1] in ".!?…:\"'“«¡¿-—":
            continue  # início de frase: maiúscula não indica nome
        if match.group() not in _NOT_NAMES:
            names.append(match.group())
    return names


# ------------------------------------------------------------------- links

_DOMAIN = re.compile(r"\b(?:[a-z0-9-]+\.)+(?:com|org|net|gg|io|co|me|tv|info|xyz|br|jp|kr|cn|es)\b")


def domains_in(text: str) -> set[str]:
    """Domínios (sem espaços) presentes no texto, em minúsculas."""
    folded = re.sub(r"\s*\.\s*", ".", text.casefold())
    return set(_DOMAIN.findall(folded))


# ------------------------------------------------------------------- verificação

#: Palavras iguais em inglês, português e espanhol, que não indicam falta de tradução.
_SHARED_WORDS = frozenset(
    {
        "normal",
        "total",
        "final",
        "hotel",
        "radar",
        "motor",
        "local",
        "legal",
        "ideal",
        "animal",
        "capital",
        "central",
        "general",
        "global",
        "hospital",
        "metal",
        "plural",
        "rural",
        "social",
        "virus",
        "zombie",
        "robot",
        "internet",
        "manga",
        "anime",
        "ninja",
        "level",
        "boss",
        "",
    }
)
#: Palavras de uma letra válidas por idioma de destino.
_SINGLE_LETTER_WORDS = {
    "pt": frozenset("aeoéàô"),
    "es": frozenset("aeouy"),
    "en": frozenset("ai"),
    "fr": frozenset("aày"),
    "it": frozenset("aeoiè"),
}


#: Onomatopeia: letra repetida 3+ vezes ("grrrr", "aaargh") ou sílaba repetida
#: ("kwahahaha", "hehehe"). Não é tradução esquecida.
_ONOMATOPOEIA = re.compile(r"(\w)\1\1|(\w{2})\2\2")


def untranslated_words(source: str, target: str) -> list[str]:
    """Palavras da origem (5+ letras) que reaparecem iguais na tradução.

    Nomes próprios e endereços não contam. Em texto todo em maiúsculas, nomes
    não são distinguíveis, então um nome repetido também é sinalizado: a
    verificação só sinaliza, e uma pessoa decide.
    """
    names = {n.casefold() for n in names_in(source)}
    names |= {part for d in domains_in(source) for part in re.split(r"[.\-]", d)}
    src = {w.casefold() for w in _words(source) if len(w) >= 5}
    tgt = {w.casefold() for w in _words(target)}
    kept = sorted(
        w
        for w in src & tgt
        if w not in names and w not in _SHARED_WORDS and not _ONOMATOPOEIA.search(w)
    )
    return kept


def stray_letters(target: str, target_language: str) -> int:
    """Quantas "palavras" de uma letra não existem no idioma de destino."""
    valid = _SINGLE_LETTER_WORDS.get(_base(target_language))
    if valid is None:
        return 0
    return sum(1 for w in _words(target) if len(w) == 1 and w.casefold() not in valid)


_QUESTION = ("?", "\uff1f", "\u00bf")  # ASCII, largura total, invertido
_LATIN_LANGS = {"en", "pt", "es", "fr", "it", "de", "nl", "ca", "ro"}


def check_translation(
    source: str,
    target: str,
    source_language: str,
    target_language: str,
    *,
    known_terms: Iterable[str] = (),
) -> list[CheckFinding]:
    """Achados conservadores; lista vazia não significa tradução correta.

    ``known_terms``: termos do glossário presentes na unidade; não contam como
    "não traduzidos".
    """
    findings: list[CheckFinding] = []
    if not source.strip() or not target.strip():
        return findings
    src_neg = has_negation(source, source_language)
    tgt_neg = has_negation(target, target_language)
    if src_neg and tgt_neg is False:
        findings.append(CheckFinding(
            "possible_negation_loss",
            "a origem tem negação e a tradução não parece ter: confira o sentido",
        ))  # fmt: skip
    missing_numbers = numbers_in(source, source_language) - numbers_in(target, target_language)
    if missing_numbers:
        findings.append(CheckFinding(
            "possible_number_loss",
            "números da origem ausentes na tradução: " + ", ".join(sorted(missing_numbers)),
        ))  # fmt: skip
    missing_units = units_in(source) - units_in(target)
    if missing_units:
        findings.append(CheckFinding(
            "possible_unit_loss",
            "unidades ou moedas ausentes na tradução: " + ", ".join(sorted(missing_units)),
        ))  # fmt: skip
    target_folded = target.casefold()
    lost_names = [n for n in dict.fromkeys(names_in(source)) if n.casefold() not in target_folded]
    if lost_names:
        findings.append(CheckFinding(
            "possible_name_loss",
            "possíveis nomes próprios ausentes na tradução: " + ", ".join(lost_names),
        ))  # fmt: skip
    src_letters_any = any(c.isalpha() for c in source)
    tgt_letters_any = any(c.isalpha() for c in target)
    if src_letters_any and not tgt_letters_any:
        findings.append(CheckFinding(
            "possible_garbage", "a tradução não tem letras (só símbolos ou números)"
        ))  # fmt: skip
    lost_domains = domains_in(source) - domains_in(target)
    if lost_domains:
        findings.append(CheckFinding(
            "possible_link_loss",
            "endereços da origem ausentes na tradução: " + ", ".join(sorted(lost_domains)),
        ))  # fmt: skip
    if any(q in source for q in _QUESTION) and not any(q in target for q in _QUESTION):
        findings.append(CheckFinding(
            "possible_question_loss", "a origem é pergunta e a tradução não tem interrogação"
        ))  # fmt: skip
    latin_pair = _base(source_language) in _LATIN_LANGS and _base(target_language) in _LATIN_LANGS
    residual = residual_spans(source, target, source_language, target_language,
                              allowed=known_terms, names=names_in(source))  # fmt: skip
    if residual:
        findings.append(CheckFinding(
            "residual_language",
            "trechos que parecem ter ficado no idioma de origem: "
            + ", ".join(f"«{r.text}» (posição {r.start})" for r in residual),
            spans=tuple((r.start, r.end, r.text, r.reason) for r in residual),
        ))  # fmt: skip
    reported = {r.text.casefold() for r in residual}
    if latin_pair and _base(source_language) != _base(target_language):
        known = {w.casefold() for term in known_terms for w in _words(term)}
        kept = [w for w in untranslated_words(source, target)
                if w not in known and not any(w in r.split() for r in reported)]  # fmt: skip
        if kept:
            findings.append(CheckFinding(
                "possible_untranslated",
                "palavras da origem repetidas na tradução (possível trecho não traduzido "
                "ou nome próprio): " + ", ".join(kept),
                blocking=False,
            ))  # fmt: skip
    broken = stray_letters(target, target_language)
    if broken >= 2:
        findings.append(CheckFinding(
            "possible_fragment",
            f"{broken} letras soltas na tradução (possível texto quebrado pelo tradutor)",
        ))  # fmt: skip
    if latin_pair:
        src_letters = sum(c.isalpha() for c in source)
        tgt_letters = sum(c.isalpha() for c in target)
        if src_letters >= 15 and tgt_letters < 0.4 * src_letters:
            findings.append(CheckFinding(
                "possible_omission",
                f"tradução muito mais curta que a origem ({tgt_letters} de {src_letters} letras)",
            ))  # fmt: skip
        if tgt_letters >= 40 and tgt_letters > ADDITION_RATIO * max(src_letters, 1):
            findings.append(CheckFinding(
                "possible_addition",
                f"tradução muito mais longa que a origem ({tgt_letters} contra {src_letters} "
                "letras): possível conteúdo inventado pelo tradutor",
            ))  # fmt: skip
    findings += _extended(source, target, source_language, target_language)
    return findings


ADDITION_RATIO = 2.5
_EN_SECOND = re.compile(r"\b(you|your|yours|yourself|yourselves|ya)\b", re.I)
_EN_THIRD_M = re.compile(r"\b(he|him|his|himself)\b", re.I)
_EN_THIRD_F = re.compile(r"\b(she|her|hers|herself)\b", re.I)
_PT_SECOND = re.compile(
    r"\b(você|vocês|voce|voces|te|ti|tu|teu|tua|teus|tuas|seu|sua|seus|suas|contigo|"
    r"vos|lhe|lhes|senhor|senhora)\b|-(?:lo|la|los|las)\b",
    re.I,
)
_PT_THIRD_EXPLICIT = re.compile(r"\b(ele|ela|eles|elas|dele|dela|deles|delas)\b", re.I)
_PT_MASC = re.compile(r"\b(ele|dele|nele|eles|deles)\b", re.I)
_PT_FEM = re.compile(r"\b(ela|dela|nela|elas|delas)\b", re.I)
_REPEAT = re.compile(r"\b(\w+(?:\W+\w+){0,2}?)(?:\W+\1\b){2,}", re.I | re.U)
_DANGLING_PT = {"e", "de", "do", "da", "que", "o", "a", "os", "as", "para", "com", "em",
                "no", "na", "um", "uma", "mas", "ou", "por"}  # fmt: skip
_SCRIPTS = {
    "hangul": re.compile(r"[\uac00-\ud7af\u1100-\u11ff]"),
    "kana": re.compile(r"[\u3040-\u30ff]"),
    "han": re.compile(r"[\u4e00-\u9fff]"),
    "cyrillic": re.compile(r"[\u0400-\u04ff]"),
}
_TARGET_SCRIPTS = {"ko": {"hangul", "han"}, "ja": {"kana", "han"}, "zh": {"han"},
                   "ru": {"cyrillic"}, "uk": {"cyrillic"}}  # fmt: skip


def _extended(
    source: str, target: str, source_language: str, target_language: str
) -> list[CheckFinding]:
    """Verificações 004-B §8. Heurísticas explicáveis, nunca prova de equivalência."""
    out: list[CheckFinding] = []
    src, tgt = _base(source_language), _base(target_language)
    if src == "en" and tgt == "pt":
        if (
            _EN_SECOND.search(source)
            and not _PT_SECOND.search(target)
            and _PT_THIRD_EXPLICIT.search(target)
            and not (_EN_THIRD_M.search(source) or _EN_THIRD_F.search(source))
        ):
            out.append(CheckFinding(
                "possible_person_shift",
                "a origem fala com alguém (you) e a tradução fala de alguém (ele/ela): "
                "confira a pessoa verbal",
            ))  # fmt: skip
        masc, fem = bool(_EN_THIRD_M.search(source)), bool(_EN_THIRD_F.search(source))
        if masc != fem and (_PT_MASC.search(target) or _PT_FEM.search(target)):
            if masc and _PT_FEM.search(target) and not _PT_MASC.search(target):
                out.append(CheckFinding(
                    "possible_gender_shift", "a origem usa he/him e a tradução, ela/dela",
                    blocking=False))  # fmt: skip
            if fem and _PT_MASC.search(target) and not _PT_FEM.search(target):
                out.append(CheckFinding(
                    "possible_gender_shift", "a origem usa she/her e a tradução, ele/dele",
                    blocking=False))  # fmt: skip
    rep = _REPEAT.search(target)
    if rep and not _REPEAT.search(source) and not _ONOMATOPOEIA.search(rep.group(1)):
        out.append(CheckFinding(
            "possible_repetition",
            f"repetição artificial na tradução: «{rep.group(0)}» (a origem não repete)",
            spans=((rep.start(), rep.end(), rep.group(0), "repetition"),),
        ))  # fmt: skip
    allowed = _TARGET_SCRIPTS.get(tgt, set())
    for name, pattern in _SCRIPTS.items():
        if name in allowed:
            continue
        hit = pattern.search(target)
        if hit and not pattern.search(source):
            out.append(CheckFinding(
                "possible_mixed_script",
                f"a tradução contém escrita inesperada ({name}) que não está na origem",
            ))  # fmt: skip
            break
    if tgt == "pt" and source.rstrip()[-1:] in ".!?…" and target.strip():
        words = _words(target)
        if words and words[-1].casefold() in _DANGLING_PT and len(words) >= 3:
            out.append(CheckFinding(
                "possible_incomplete",
                f"a tradução termina em «{words[-1]}»: possível frase incompleta",
            ))  # fmt: skip
    return out
