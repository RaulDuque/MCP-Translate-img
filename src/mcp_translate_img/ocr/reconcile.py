"""Reconciliação entre leituras de motores diferentes (checkpoint 004-D §10).

Princípios:

- **correção manual vence sempre**: a leitura humana não é comparada com as
  máquinas;
- **nunca se escolhe pela confiança de motores diferentes**: escalas diferentes
  não são comparáveis; o critério é a **concordância** entre famílias
  independentes, medida no texto normalizado (sem espaços, pontuação nem caixa,
  porque o PARSeq lê palavra a palavra);
- **o modelo visual sozinho é sugestão**: uma leitura ``visual_llm`` só ajuda a
  confirmar quando concorda com um reconhecedor ``visual`` de outra família;
- duas leituras da **mesma família** (ex.: perfis ``multi`` e ``korean`` do PP-OCR)
  não se confirmam entre si;
- **desacordo** não escolhe ninguém: a unidade continua incerta e as leituras vão
  para a revisão como alternativas;
- **contestação** (004-D, piloto privado): dois reconhecedores latinos podem
  "concordar" no mesmo lixo ao ler letras coreanas desenhadas. Se uma leitura de
  outra família vê **outra escrita** (com 2 letras ou mais), a concordância não
  confirma nada (``contested``).

Só o estado ``confirmed`` pode tirar a suspeita de origem de uma unidade. Nenhum
estado autoriza máscara por si: a máscara continua vindo da geometria detectada.
"""

from __future__ import annotations

import difflib
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from mcp_translate_img.ocr.engines import OcrReading, script_of

RECONCILE_VERSION = "1"
#: Similaridade mínima (texto normalizado) para duas leituras concordarem.
AGREEMENT = 0.85
#: Mínimo de caracteres normalizados para uma concordância valer como confirmação.
MIN_CONFIRM_CHARS = 2
STATES = ("manual", "confirmed", "contested", "same_family_only", "suggestion_only",
          "disagreement", "no_text", "unread")  # fmt: skip
_KNOWN_SCRIPTS = frozenset({"latin", "hangul", "kana", "han"})


def normalize(text: str) -> str:
    """Forma de comparação: NFKC, minúsculas, só letras e dígitos."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in folded if c.isalnum())


def similarity(a: str, b: str) -> float:
    na, nb = normalize(a), normalize(b)
    if not na and not nb:
        return 1.0
    if not na or not nb:
        return 0.0
    return difflib.SequenceMatcher(None, na, nb, autojunk=False).ratio()


@dataclass(frozen=True, slots=True)
class Reconciliation:
    state: str
    text: str | None
    #: Famílias que sustentam o texto escolhido (vazio quando não há escolha).
    supported_by: tuple[str, ...]
    readings: tuple[OcrReading, ...]
    reason: str

    @property
    def lifts_suspicion(self) -> bool:
        return self.state in ("manual", "confirmed")

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": RECONCILE_VERSION,
            "state": self.state,
            "text": self.text,
            "supported_by": list(self.supported_by),
            "lifts_suspicion": self.lifts_suspicion,
            "reason": self.reason,
            "readings": [r.to_dict() for r in self.readings],
        }


def _pairs(readings: Sequence[OcrReading]) -> list[tuple[float, OcrReading, OcrReading]]:
    out = []
    for i, a in enumerate(readings):
        for b in readings[i + 1 :]:
            if a.family != b.family:
                out.append((similarity(a.text, b.text), a, b))
    return sorted(out, key=lambda t: -t[0])


def _other_script(text: str, others: Sequence[OcrReading], families: set[str]) -> OcrReading | None:
    mine = script_of(text)
    if mine not in _KNOWN_SCRIPTS:
        return None
    for other in others:
        theirs = script_of(other.text)
        letters = sum(1 for c in other.text if c.isalpha())
        known = theirs in _KNOWN_SCRIPTS and theirs != mine
        able = not other.scripts or mine in other.scripts  # sabe ler a escrita contestada?
        if other.family not in families and known and able and letters >= 2:
            return other
    return None


def reconcile(readings: Sequence[OcrReading], manual: str | None = None) -> Reconciliation:
    """Estado da leitura de um recorte a partir de leituras independentes."""
    readings = tuple(readings)
    if manual is not None:
        return Reconciliation("manual", manual, ("manual",), readings, "correção manual")
    if not readings:
        return Reconciliation("unread", None, (), readings, "nenhum motor leu o recorte")
    texted = [r for r in readings if normalize(r.text)]
    if not texted:
        families = tuple(sorted({r.family for r in readings}))
        independent_visual = {r.family for r in readings if r.kind == "visual"}
        if len(families) >= 2 and independent_visual:
            return Reconciliation("no_text", "", families, readings,
                                  "nenhum motor independente encontrou letras")  # fmt: skip
        return Reconciliation("unread", None, (), readings, "nenhum texto lido")
    for score, a, b in _pairs(texted):
        if score < AGREEMENT:
            break
        if "visual" not in (a.kind, b.kind):
            continue  # dois modelos de linguagem não confirmam um ao outro
        visual = a if a.kind == "visual" else b
        if len(normalize(visual.text)) < MIN_CONFIRM_CHARS:
            continue
        rival = _other_script(visual.text, [r for r in texted if r not in (a, b)],
                              {a.family, b.family})  # fmt: skip
        if rival is not None:
            return Reconciliation(
                "contested", None, (), readings,
                f"{a.family} e {b.family} concordam, mas {rival.family} lê outra escrita "
                f"({script_of(rival.text)})",
            )  # fmt: skip
        return Reconciliation(
            "confirmed", visual.text, tuple(sorted({a.family, b.family})), readings,
            f"concordância {score:.2f} entre famílias independentes",
        )  # fmt: skip
    if len({r.family for r in texted}) == 1:
        if all(r.kind == "visual_llm" for r in texted):
            return Reconciliation("suggestion_only", None, (), readings,
                                  "só o modelo visual leu: sugestão para revisão")  # fmt: skip
        return Reconciliation("same_family_only", None, (), readings,
                              "leituras de uma só família não se confirmam")  # fmt: skip
    return Reconciliation("disagreement", None, (), readings,
                          "motores independentes divergem; segue incerta")  # fmt: skip
