"""Classificação das unidades de texto e política de preservação intencional (004-C §5, §6).

A classificação diz **o que** é o texto (fala, narração, crédito, endereço,
onomatopeia...). A política diz o que deve **ficar no idioma original** de
propósito. As duas são automáticas, conservadoras e corrigíveis à mão
(``review.json`` → ``text_class`` / ``preserve``).

Regras (iguais para qualquer obra; nenhuma lista de nomes de obra):

- **endereço/URL**: formato de domínio, ``http``, ``www`` ou convite de chat;
- **crédito**: siglas e palavras de equipe de tradução (TL, TS, QC, tradutor,
  revisor, raws...) num texto curto;
- **nome próprio**: o texto inteiro é um termo ``keep`` do glossário;
- **só números/pontuação**: nada a traduzir (número de capítulo, "...!");
- **onomatopeia**: repetição de letras (AAAH, GRRR) ou interjeição curta;
- **efeito estilizado**: letras desenhadas (``possible_drawn_sfx``/``large_lettering``);
- **ilegível**: leitura com plausibilidade muito baixa;
- **falso positivo do OCR**: menos de 2 letras, sem dígitos, com sinal de arte;
- **região incerta**: origem suspeita sem outra classe;
- o resto é **diálogo** com confiança baixa. Narração, pensamento e texto sobre a
  arte dependem do balão e são refinados na renderização (``metrics``).

Onomatopeia **não** é automaticamente intraduzível: só é preservada se a
política do projeto disser. Falha técnica **nunca** vira preservação intencional:
a política olha só a classe do texto, não o resultado da limpeza.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from mcp_translate_img.ocr.second_pass import plausibility

CLASSIFICATION_VERSION = "3"
TEXT_CLASSES = (
    "dialogue",
    "narration",
    "thought",
    "notice",
    "ambient",
    "onomatopoeia",
    "stylized_sfx",
    "credit",
    "proper_name",
    "url",
    "brand_signature",
    "symbols_numbers",
    "illegible",
    "text_over_art",
    "art_no_text",
    "ocr_false_positive",
    "uncertain",
)
#: Classes que não são texto real: podem sair do denominador (classificação fundamentada).
NOT_TEXT = frozenset({"art_no_text", "ocr_false_positive"})
#: Política padrão de preservação intencional (configurável por projeto).
DEFAULT_PRESERVE = ("url", "credit", "proper_name", "brand_signature", "symbols_numbers")
PRESERVATION_KINDS = ("policy", "user_approved")

_URL = re.compile(
    r"(https?://|www\.|discord\.gg|"
    r"\b[\w-]+\.(com|org|net|gg|io|me|co|cc|to|ws|ly|tk|xyz|app|tv|info|br|site|online|"
    r"top|club|live|link|fun|vip|pro|biz)\b|"
    # perfil de rede social: @usuario (3+ caracteres, não é e-mail nem "@" solto)
    r"(?<![\w@])@[a-z0-9_][a-z0-9_.]{2,29}\b)",
    re.IGNORECASE,
)
_CREDIT_WORDS = re.compile(
    r"\b(tl|ts|pr|qc|rd|cl|translat\w*|typeset\w*|proofread\w*|quality\s*check\w*|"
    r"clean\w*|redraw\w*|raws?|editor|staff|scan(s|lation)?|patreon|ko-?fi|donat\w*)\b",
    re.IGNORECASE,
)
_INTERJECTIONS = frozenset(
    (
        "ah",
        "aah",
        "oh",
        "ooh",
        "uh",
        "huh",
        "hmm",
        "hm",
        "eh",
        "heh",
        "ugh",
        "tch",
        "tsk",
        "gasp",
        "phew",
        "wow",
        "whoa",
        "hey",
        "psst",
        "shh",
        "sigh",
        "gulp",
        "ha",
        "haha",
        "hehe",
        "hoho",
        "argh",
        "agh",
        "eek",
        "yikes",
        "ow",
        "ouch",
        "oops",
        "yay",
        "plop",
        "clap",
        "quack",
        "",
    )
)


@dataclass(frozen=True, slots=True)
class TextClass:
    """Classe de uma unidade: valor, confiança, motivos e origem da decisão."""

    value: str
    confidence: float
    reasons: tuple[str, ...] = ()
    origin: str = "auto"  # auto | manual | render

    def to_dict(self) -> dict[str, Any]:
        return {
            "class": self.value,
            "confidence": round(self.confidence, 2),
            "reasons": list(self.reasons),
            "origin": self.origin,
            "version": CLASSIFICATION_VERSION,
        }


@dataclass(frozen=True, slots=True)
class PreservationPolicy:
    """Classes preservadas de propósito (ficam no idioma original)."""

    classes: tuple[str, ...] = DEFAULT_PRESERVE
    min_confidence: float = 0.7

    def __post_init__(self) -> None:
        unknown = set(self.classes) - set(TEXT_CLASSES)
        if unknown:
            raise ValueError(f"classes desconhecidas na política: {sorted(unknown)}")

    def to_dict(self) -> dict[str, Any]:
        return {"classes": list(self.classes), "min_confidence": self.min_confidence}


@dataclass(frozen=True, slots=True)
class Preservation:
    kind: str  # policy | user_approved
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "reason": self.reason}


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text.lower())


def classify(
    text: str,
    source_alerts: Sequence[str] = (),
    language: str = "en",
    keep_terms: Iterable[str] = (),
) -> TextClass:
    """Classe automática de um texto de origem (com motivos)."""
    stripped = " ".join(text.split())
    alerts = set(source_alerts)
    letters = sum(1 for c in stripped if c.isalpha())
    digits = any(c.isdigit() for c in stripped)
    if not stripped:
        return TextClass("ocr_false_positive", 0.6, ("texto vazio",))
    words = _words(stripped)
    if _URL.search(stripped):
        rest = [t for t in stripped.split() if not _URL.search(t)]
        if len(_words(" ".join(rest))) <= 5:
            return TextClass("url", 0.95, ("formato de endereço",))
        # aviso longo com endereço: traduz-se o texto; o endereço é conferido pelas
        # verificações de link (``possible_link_loss``)
        return TextClass("notice", 0.6, ("aviso com endereço",))
    if letters == 0:
        if digits or re.fullmatch(r"[.…!?~\-\s]+", stripped):
            return TextClass("symbols_numbers", 0.9, ("só números ou pontuação",))
        return TextClass("ocr_false_positive", 0.6, ("sem letras nem dígitos",))
    if letters < 2 and not digits and alerts & {"ocr_too_few_letters", "possible_drawn_sfx"}:
        return TextClass("ocr_false_positive", 0.6, ("menos de 2 letras, sinal de arte",))
    keep = {" ".join(t.lower().split()) for t in keep_terms if t.strip()}
    if keep and " ".join(_words(stripped)) in {" ".join(_words(k)) for k in keep}:
        return TextClass("proper_name", 0.9, ("termo 'keep' do glossário",))
    if len(words) <= 8 and _CREDIT_WORDS.search(stripped):
        return TextClass("credit", 0.8, ("palavras de créditos da equipe",))
    if "ocr_script_mismatch" in alerts:
        return TextClass("illegible", 0.6, ("escrita incompatível com o idioma",))
    plaus = plausibility(stripped, language)
    if plaus < 0.3:
        return TextClass("illegible", 0.6, (f"plausibilidade {plaus:.2f}",))
    if alerts & {"possible_drawn_sfx", "large_lettering"} and len(words) <= 3:
        return TextClass("stylized_sfx", 0.7, ("letras desenhadas, poucas palavras",))
    # F4-08: letra repetida (AAAH) ou sílaba repetida colada (CLAPCLAP, SHHSHH).
    repeated = all(re.search(r"(\w)\1\1", w) or re.fullmatch(r"(\w{2,4})\1+", w) for w in words)
    if words and len(words) <= 3 and (repeated or all(w in _INTERJECTIONS for w in words)):
        return TextClass("onomatopoeia", 0.7, ("repetição de letras ou interjeição",))
    if alerts & {"ocr_very_low_confidence", "ocr_uncertain"}:
        return TextClass("uncertain", 0.5, ("leitura do OCR incerta",))
    return TextClass("dialogue", 0.5, ("padrão: texto corrido",))


def preservation_for(
    text_class: TextClass,
    policy: PreservationPolicy,
    user_preserve: bool | None = None,
) -> Preservation | None:
    """Preservação intencional válida, ou None. Decisão do usuário vence a política."""
    if user_preserve is True:
        return Preservation("user_approved", "preservação decidida pelo usuário")
    if user_preserve is False:
        return None
    if text_class.value in policy.classes and text_class.confidence >= policy.min_confidence:
        return Preservation("policy", f"política do projeto: {text_class.value}")
    return None
