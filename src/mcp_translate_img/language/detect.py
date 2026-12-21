"""Detecção local de idioma a partir do texto reconhecido.

Estratégia em duas camadas:

1. **Script Unicode** (regra determinística): Hangul → ``ko``; Hiragana ou
   Katakana → ``ja``; só ideogramas Han → ``zh``, mas apenas com ideogramas
   suficientes, porque kanji isolado também pode ser japonês. A confiança
   desta camada é a proporção do script dominante e **não é uma probabilidade
   calibrada**.
2. **py3langid** (modelo estatístico local, BSD-3) para texto latino, restrito
   a um conjunto de idiomas candidatos e com probabilidades normalizadas.

Recusa explícita (``und``): sem letras, texto curto, palavra isolada (nome
próprio?), onomatopeia provável ou confiança abaixo do limiar. Nada é enviado
para fora da máquina.
"""

from __future__ import annotations

import re
import threading
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from mcp_translate_img.models import UNDETERMINED_LANGUAGE, LanguageGuess, normalize_language_tag

# Idiomas latinos considerados por padrão. Restringir melhora a precisão em
# textos curtos; ampliar com ``candidate_languages``.
DEFAULT_LATIN_CANDIDATES: tuple[str, ...] = (
    "en", "pt", "es", "fr", "de", "it", "nl", "pl", "tr", "id", "vi", "tl", "sv", "ro",
)  # fmt: skip
MIN_LATIN_LETTERS = 12
MIN_HAN_CHARS = 4
_ONOMATOPOEIA = re.compile(r"([a-z])\1{2,}")  # "aaah", "boooom", "zzz"
_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")  # apóstrofo reto ou tipográfico


def _script_of(ch: str) -> str:
    code = ord(ch)
    if 0xAC00 <= code <= 0xD7AF or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F:
        return "hangul"
    if 0x3040 <= code <= 0x309F:
        return "hiragana"
    if 0x30A0 <= code <= 0x30FF or 0x31F0 <= code <= 0x31FF or 0xFF66 <= code <= 0xFF9F:
        return "katakana"
    if 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or 0xF900 <= code <= 0xFAFF:
        return "han"
    if ch.isalpha():
        try:
            name = unicodedata.name(ch)
        except ValueError:
            return "other"
        if "LATIN" in name:
            return "latin"
        return "other"
    return "none"


def script_profile(text: str) -> Counter[str]:
    """Conta letras por script (ignora dígitos, pontuação e espaços)."""
    counts: Counter[str] = Counter()
    for ch in text:
        script = _script_of(ch)
        if script != "none":
            counts[script] += 1
    return counts


@dataclass(frozen=True, slots=True)
class _Langid:
    identifier: Any
    version: str


_LANGID_LOCK = threading.Lock()
_LANGID_CACHE: dict[tuple[str, ...], _Langid] = {}


def _load_langid(candidates: tuple[str, ...]) -> _Langid:
    """Carrega o modelo py3langid uma única vez por conjunto de candidatos (thread-safe)."""
    with _LANGID_LOCK:
        cached = _LANGID_CACHE.get(candidates)
        if cached is not None:
            return cached
        try:
            from importlib.metadata import version

            import py3langid.langid as langid_mod
        except ImportError as exc:  # pragma: no cover - depende do extra [ocr]
            from mcp_translate_img.errors import OcrUnavailableError

            raise OcrUnavailableError(
                'py3langid não instalado; instale o extra: pip install -e ".[ocr]"'
            ) from exc
        identifier = langid_mod.LanguageIdentifier.from_model_file(
            langid_mod.MODEL_FILE, norm_probs=True
        )
        identifier.set_languages(list(candidates))
        loaded = _Langid(identifier=identifier, version=version("py3langid"))
        _LANGID_CACHE[candidates] = loaded
        return loaded


class LanguageDetector:
    """Detector local de idioma (implementa ``interfaces.LanguageDetector``)."""

    name = "script+py3langid"
    is_remote = False

    def __init__(
        self,
        *,
        min_confidence: float = 0.8,
        min_latin_letters: int = MIN_LATIN_LETTERS,
        candidate_languages: Sequence[str] = DEFAULT_LATIN_CANDIDATES,
    ) -> None:
        if not 0.0 <= min_confidence <= 1.0:
            raise ValueError("min_confidence deve estar entre 0 e 1")
        self.min_confidence = min_confidence
        self.min_latin_letters = min_latin_letters
        self.candidates = tuple(sorted({normalize_language_tag(c) for c in candidate_languages}))

    @property
    def version(self) -> str:
        return _load_langid(self.candidates).version

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "py3langid_version": self.version,
            "min_confidence": self.min_confidence,
            "min_latin_letters": self.min_latin_letters,
            "latin_candidates": list(self.candidates),
            "cjk_method": "unicode_script_rules",
        }

    # API do protocolo interfaces.LanguageDetector
    def detect_language(self, text: str) -> tuple[str | None, float]:
        guess = self.detect(text)
        return (guess.language if guess.is_determined else None, guess.confidence or 0.0)

    def detect(self, text: str) -> LanguageGuess:
        """Classifica ``text`` ou devolve ``und`` com o motivo."""
        profile = script_profile(text)
        letters = sum(profile.values())
        if letters == 0:
            return self._und("sem letras (números, pontuação ou símbolos)")

        kana = profile["hiragana"] + profile["katakana"]
        cjk = kana + profile["han"]
        hangul = profile["hangul"]
        latin = profile["latin"]

        if hangul / letters >= 0.5:
            return self._script("ko", hangul / letters, hangul, "hangul")
        if cjk / letters >= 0.5:
            if kana >= 1:
                return self._script("ja", cjk / letters, cjk, "kana")
            if profile["han"] < MIN_HAN_CHARS:
                return self._und(
                    f"apenas {profile['han']} ideograma(s) Han: insuficiente para separar "
                    "chinês de japonês"
                )
            # Texto só com Han é chinês na maioria dos casos, mas não sempre.
            return self._script("zh", min(cjk / letters, 0.85), cjk, "han")
        if latin / letters >= 0.5:
            return self._latin(text, latin)
        return self._und("script não suportado pela detecção (nem latino nem CJK)")

    def _script(self, lang: str, share: float, count: int, script: str) -> LanguageGuess:
        confidence = round(share, 4)
        if confidence < self.min_confidence:
            return self._und(f"mistura de scripts: {script} só cobre {confidence:.0%} das letras")
        return LanguageGuess(
            language=lang,
            confidence=confidence,
            method="script",
            reason=f"{count} caracteres CJK/Hangul (script dominante: {script})",
        )

    def _latin(self, text: str, latin_letters: int) -> LanguageGuess:
        words = _WORD.findall(text)
        if latin_letters < self.min_latin_letters:
            return self._und(f"texto curto ({latin_letters} letras < {self.min_latin_letters})")
        if len(words) <= 1:
            return self._und("palavra isolada (pode ser nome próprio ou onomatopeia)")
        lowered = text.lower()
        onomatopoeic = [w for w in words if _ONOMATOPOEIA.search(w.lower())]
        if len(onomatopoeic) * 2 >= len(words):
            return self._und("provável onomatopeia (letras repetidas)")
        loaded = _load_langid(self.candidates)
        lang, prob = loaded.identifier.classify(lowered)
        confidence = round(float(prob), 4)
        if confidence < self.min_confidence:
            return LanguageGuess(
                language=UNDETERMINED_LANGUAGE,
                confidence=confidence,
                method="py3langid",
                reason=(
                    f"confiança {confidence:.2f} abaixo do limiar {self.min_confidence:.2f} "
                    f"(melhor palpite: {lang})"
                ),
            )
        return LanguageGuess(language=lang, confidence=confidence, method="py3langid")

    @staticmethod
    def _und(reason: str) -> LanguageGuess:
        return LanguageGuess(language=UNDETERMINED_LANGUAGE, method="rules", reason=reason)


class SupportsDetect(Protocol):
    def detect(self, text: str) -> LanguageGuess: ...


def manual_language(tag: str) -> LanguageGuess:
    """Idioma informado pelo usuário (``--from``): nenhuma detecção é feita."""
    return LanguageGuess(language=tag, method="manual", reason="informado pelo usuário")


def aggregate_languages(
    detector: SupportsDetect, texts: Iterable[str], guesses: Iterable[LanguageGuess]
) -> LanguageGuess:
    """Idioma predominante da imagem.

    1. Se os blocos determinados concordam (≥ 80% das letras), vence o dominante.
    2. Se nenhum bloco foi determinado, tenta o texto concatenado, porque
       vários balões curtos juntos podem bastar.
    3. Caso contrário, ``und`` com o motivo.
    """
    texts = list(texts)
    guesses = list(guesses)
    weights: Counter[str] = Counter()
    for text, guess in zip(texts, guesses, strict=True):
        if guess.is_determined:
            weights[guess.language] += max(1, sum(script_profile(text).values()))
    if weights:
        lang, weight = weights.most_common(1)[0]
        share = weight / sum(weights.values())
        if share >= 0.8:
            confs = [g.confidence for g in guesses if g.language == lang and g.confidence]
            mean = sum(confs) / len(confs) if confs else None
            return LanguageGuess(
                language=lang,
                confidence=round(share * mean, 4) if mean is not None else None,
                method="aggregate",
                reason=f"{share:.0%} das letras em blocos determinados",
            )
        mix = ", ".join(f"{k}={v}" for k, v in weights.most_common())
        return LanguageGuess(
            language=UNDETERMINED_LANGUAGE,
            method="aggregate",
            reason=f"idiomas misturados na imagem ({mix})",
        )
    combined = detector.detect(" ".join(texts))
    if combined.is_determined:
        return LanguageGuess(
            language=combined.language,
            confidence=combined.confidence,
            method=f"concatenated:{combined.method}",
            reason="blocos curtos demais individualmente; decidido pelo texto completo",
        )
    return combined
