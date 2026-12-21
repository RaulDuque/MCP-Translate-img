from __future__ import annotations

import pytest

pytest.importorskip("py3langid", reason="extra [ocr] não instalado")

from mcp_translate_img.language import (
    LanguageDetector,
    aggregate_languages,
    manual_language,
    script_profile,
)
from mcp_translate_img.models import LanguageGuess


@pytest.fixture(scope="module")
def detector() -> LanguageDetector:
    return LanguageDetector()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("WHAT ARE YOU DOING HERE?", "en"),
        ("I told you already, why are you still here?", "en"),
        ("NÃO, VOCÊ ESTÁ ENGANADO! ISSO É UMA AÇÃO INÚTIL.", "pt"),
        ("Você não está entendendo o que aconteceu aqui.", "pt"),
        ("お前は何をしているんだ？", "ja"),
        ("何をしているの", "ja"),
        ("你到底在做什么呢？", "zh"),
        ("지금 뭐 하는 거야?", "ko"),
    ],
)
def test_detects_supported_languages(detector: LanguageDetector, text: str, expected: str) -> None:
    guess = detector.detect(text)
    assert guess.language == expected, guess
    assert guess.confidence is not None and guess.confidence >= 0.8


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("NAH, I'D WIN.", "curto"),
        ("BOOOOM", "curto"),
        ("AAAAAAH UGHHHHH", "onomatopeia"),
        ("Valantier", "curto"),
        ("Egostic Stardust", "confiança"),
        ("123 !!! ...", "sem letras"),
        ("大丈夫", "ideograma"),
        ("Привет, как дела?", "script não suportado"),
        ("", "sem letras"),
    ],
)
def test_refuses_to_guess(detector: LanguageDetector, text: str, reason: str) -> None:
    guess = detector.detect(text)
    assert guess.language == "und"
    assert not guess.is_determined
    assert reason in (guess.reason or "")


def test_mixed_script_below_threshold(detector: LanguageDetector) -> None:
    guess = detector.detect("お前 the quick brown fox jumps")
    assert guess.language in ("und", "en")
    if guess.language == "en":
        assert guess.method == "py3langid"


def test_protocol_api(detector: LanguageDetector) -> None:
    assert detector.detect_language("WHAT ARE YOU DOING HERE?")[0] == "en"
    assert detector.detect_language("BOOM") == (None, 0.0)


def test_manual_language() -> None:
    guess = manual_language("pt-br")
    assert (guess.language, guess.method, guess.confidence) == ("pt-BR", "manual", None)


def test_aggregate_dominant(detector: LanguageDetector) -> None:
    texts = ["WHAT ARE YOU DOING HERE?", "I told you already, didn't I?", "BOOM"]
    guesses = [detector.detect(t) for t in texts]
    result = aggregate_languages(detector, texts, guesses)
    assert result.language == "en"
    assert result.method == "aggregate"


def test_aggregate_mixed_languages_is_und(detector: LanguageDetector) -> None:
    texts = ["WHAT ARE YOU DOING HERE MY FRIEND?", "Você não está entendendo o que aconteceu."]
    guesses = [detector.detect(t) for t in texts]
    assert {g.language for g in guesses} == {"en", "pt"}, "idiomas diferentes por bloco"
    result = aggregate_languages(detector, texts, guesses)
    assert result.language == "und"
    assert "misturados" in (result.reason or "")


def test_aggregate_uses_concatenation_when_blocks_short(detector: LanguageDetector) -> None:
    texts = ["WHERE ARE", "YOU GOING", "WITH THAT?"]
    guesses = [detector.detect(t) for t in texts]
    assert all(g.language == "und" for g in guesses)
    result = aggregate_languages(detector, texts, guesses)
    assert result.language == "en"
    assert result.method.startswith("concatenated")


def test_aggregate_all_und_stays_und(detector: LanguageDetector) -> None:
    texts = ["BOOM", "AAAH"]
    result = aggregate_languages(detector, texts, [detector.detect(t) for t in texts])
    assert result.language == "und"


def test_script_profile_counts() -> None:
    profile = script_profile("Aé お前 한글 1!")
    assert profile["latin"] == 2
    assert profile["hiragana"] == 1
    assert profile["han"] == 1
    assert profile["hangul"] == 2


def test_language_guess_validation() -> None:
    with pytest.raises(ValueError):
        LanguageGuess(language="english")
    with pytest.raises(ValueError):
        LanguageGuess(language="en", confidence=2.0)
