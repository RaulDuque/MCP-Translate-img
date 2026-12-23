"""Confiabilidade do texto de origem (OCR): sinais genéricos de arte lida como texto.

Calibrado na avaliação em obra real do checkpoint 004-A. Lá, onomatopeias desenhadas
e traços da arte eram lidos pelo OCR como letras soltas ou ideogramas sem sentido. Traduzidos e
desenhados, cobririam a arte com lixo. Nas regiões medidas:

- as falas tinham confiança mediana de 0,996 e espessura de linha até ~60 px, numa
  página de 720 px;
- o "lixo" tinha confiança baixa, menos de duas letras, escrita incompatível com o
  idioma ou letras gigantes.

As regras não dependem de obra, título ou conteúdo. Só usam a forma do texto, a
confiança do OCR e a geometria.

Dois níveis:

- **suspeita** (``SUSPECT``): a tradução automática não é desenhada sem revisão humana.
  O original é preservado, e corrigir o OCR ou informar a tradução libera a unidade.
- **aviso** (os demais códigos): só revisão.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from typing import Any

#: Fala desenhada como arte: espessura da linha acima desta fração da largura da página.
SFX_THICKNESS_FRACTION = 0.12
SFX_MAX_WORDS = 3
LOW_CONFIDENCE = 0.80
VERY_LOW_MEAN_CONFIDENCE = 0.70
MIN_LETTERS = 2
#: Letras grandes lidas com esta confiança (ou mais), sem outro sinal: fala gritada.
CONFIDENT_LETTERING = 0.95

SUSPECT = frozenset(
    {"ocr_too_few_letters", "ocr_script_mismatch", "ocr_very_low_confidence", "possible_drawn_sfx"}
)
MESSAGES = {
    "ocr_too_few_letters": "texto de origem com menos de 2 letras (provável arte ou ruído)",
    "ocr_script_mismatch": "escrita do texto incompatível com o idioma de origem (provável arte)",
    "ocr_very_low_confidence": "confiança do OCR muito baixa",
    "possible_drawn_sfx": "letras muito grandes e poucas palavras (provável onomatopeia desenhada)",
    "ocr_low_confidence": "confiança do OCR baixa em alguma linha",
    "large_lettering": "letras muito grandes lidas com confiança (grito ou letreiro; conferir)",
    "ocr_second_pass": "linha relida pela segunda passagem do OCR",
    "ocr_recovered_missing": "texto recuperado pela segunda passagem (a primeira não o achou)",
    "ocr_uncertain": "leitura incerta mesmo depois da segunda passagem do OCR",
    "ocr_verified": "leitura confirmada por motores de OCR independentes (conferir)",
}
#: Só aviso (não põe a unidade em revisão sozinho).
INFO = frozenset({"ocr_second_pass"})
_LATIN_SCRIPT = {"en", "pt", "es", "fr", "it", "de", "nl", "ca", "ro", "pl", "sv", "id", "vi"}


def _is_latin(char: str) -> bool:
    return char.isascii() or "\u00c0" <= char <= "\u024f"


def source_alerts(
    text: str,
    regions: Sequence[Any],
    page_width: int,
    language: str,
) -> list[str]:
    """Códigos de alerta (ordem estável). ``regions``: objetos com ``bbox`` e ``confidence``."""
    alerts: list[str] = []
    letters = [c for c in text if c.isalpha()]
    if len(letters) < MIN_LETTERS:
        alerts.append("ocr_too_few_letters")
    base = language.split("-")[0].lower()
    if letters and base in _LATIN_SCRIPT:
        foreign = sum(not _is_latin(c) for c in letters)
        if foreign / len(letters) > 0.5:
            alerts.append("ocr_script_mismatch")
    confidences = [float(c) for r in regions if (c := getattr(r, "confidence", None)) is not None]
    if confidences and statistics.fmean(confidences) < VERY_LOW_MEAN_CONFIDENCE:
        alerts.append("ocr_very_low_confidence")
    elif confidences and min(confidences) < LOW_CONFIDENCE:
        alerts.append("ocr_low_confidence")
    thickness = [min(r.bbox["width"], r.bbox["height"]) for r in regions if r.bbox]
    if (
        page_width > 0
        and thickness
        and statistics.median(thickness) > SFX_THICKNESS_FRACTION * page_width
        and len(text.split()) <= SFX_MAX_WORDS
    ):
        # Letras grandes lidas com segurança e sem outro sinal costumam ser fala
        # gritada (frases curtas em letras enormes), não arte: na avaliação real (004-A),
        # todos os casos com confiança >= 0,95 e sem outro sinal eram texto legível.
        # Só revisão; não impede a prévia.
        confident = bool(confidences) and min(confidences) >= CONFIDENT_LETTERING
        alone = not (SUSPECT & set(alerts)) and "ocr_low_confidence" not in alerts
        alerts.append("large_lettering" if confident and alone else "possible_drawn_sfx")
    passes = {getattr(r, "ocr_pass", "first") for r in regions}
    if "missing" in passes:
        alerts.append("ocr_recovered_missing")
    elif "second" in passes:
        alerts.append("ocr_second_pass")
    if any(getattr(r, "uncertain", False) for r in regions):
        alerts.append("ocr_uncertain")
    return alerts
