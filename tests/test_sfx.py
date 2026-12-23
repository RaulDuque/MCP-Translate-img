"""004-D §23-§24: efeitos sonoros — disposição e adaptação só por glossário."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_translate_img.translation.sfx import (
    SfxGlossary,
    SfxGlossaryError,
    adapt_sfx,
    load_sfx_glossary,
    normalize_sfx,
    script_language,
    sfx_disposition,
    sfx_summary,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def glossary() -> SfxGlossary:
    g = load_sfx_glossary("pt-BR")
    assert g is not None
    return g


def test_bundled_glossary_is_valid_and_generic() -> None:
    data = json.loads((ROOT / "config/sfx/pt-BR.json").read_text(encoding="utf-8"))
    parsed = SfxGlossary.parse(data)
    assert len(parsed.entries) >= 60
    assert {e.source for e in parsed.entries} == {"ko", "en"}


@pytest.mark.parametrize(
    ("text", "language", "adaptation", "entry"),
    [
        ("쾅!", "en", "BUM!", "ko-kwang"),
        ("툭툭툭", "en", "TUC TUC TUC", "ko-tuk"),
        ("쿵쿵쿵쿵쿵쿵", "en", "TUM TUM TUM TUM", "ko-kung"),
        ("타다다다", "en", "TÁ-TÁ-TÁ", "ko-tadada"),
        ("하하하", "ko", "HA HA HA", "ko-ha"),
        ("BOOOM!", "en", "BUUM!", "en-boom"),
        ("HMMM...", "en", "HUM...", "en-hmm"),
    ],
)
def test_adaptation_from_glossary(
    glossary: SfxGlossary, text: str, language: str, adaptation: str, entry: str
) -> None:
    out = adapt_sfx(text, language, glossary)
    assert out is not None
    assert out.adaptation == adaptation and out.entry == entry
    assert out.original == text and not out.equivalent
    d = out.to_dict()
    assert {"original", "reading", "adaptation", "alternatives", "sound", "type"} <= set(d)


@pytest.mark.parametrize("text", ["GRRRR...", "AAARGH!", "CRASH!", "KWAHAHAHA!"])
def test_forms_already_used_in_portuguese_are_equivalent(glossary: SfxGlossary, text: str) -> None:
    out = adapt_sfx(text, "en", glossary)
    assert out is not None and out.equivalent and out.adaptation == text


def test_unknown_effect_is_never_invented(glossary: SfxGlossary) -> None:
    assert adapt_sfx("ZORBLAX!", "en", glossary) is None
    assert adapt_sfx("뷁뷁", "en", glossary) is None
    assert adapt_sfx("...", "en", glossary) is None
    assert adapt_sfx("BUM", "en", None) is None


def test_distinct_sounds_keep_distinct_words(glossary: SfxGlossary) -> None:
    words = {adapt_sfx(t, "ko", glossary).adaptation for t in ("쾅", "쿵", "퍽", "툭", "휙")}  # type: ignore[union-attr]
    assert len(words) == 5


def test_mimetic_words_stay_pending_review(glossary: SfxGlossary) -> None:
    out = adapt_sfx("움찔", "ko", glossary)
    assert out is not None and out.type == "mimetic" and out.needs_review
    assert out.notes


def test_repetition_is_capped_and_recorded(glossary: SfxGlossary) -> None:
    out = adapt_sfx("툭" * 9, "ko", glossary)
    assert out is not None and out.adaptation.count("TUC") == 4 and out.notes


def test_project_entries_take_priority(glossary: SfxGlossary) -> None:
    extra = SfxGlossary.parse({
        "schema": "mcp-translate-img/sfx-glossary", "target": "pt-BR",
        "entries": [{"id": "proj-kwang", "source": "ko", "unit": "쾅", "target": "KABRUM",
                     "type": "sound", "sound": "explosão"}],
    })  # fmt: skip
    merged = glossary.extended(extra.entries)
    out = adapt_sfx("쾅", "ko", merged)
    assert out is not None and out.adaptation == "KABRUM"


@pytest.mark.parametrize(
    "entry",
    [
        {"id": "x", "source": "en", "target": "A", "type": "noise", "sound": "", "unit": "A"},
        {"id": "x", "source": "en", "target": "A", "type": "sound", "sound": ""},
        {
            "id": "x",
            "source": "en",
            "target": "A",
            "type": "sound",
            "sound": "",
            "unit": "A",
            "pattern": "A",
        },
        {"id": "x", "source": "en", "target": "", "type": "sound", "sound": "", "unit": "A"},
        {"id": "x", "source": "en", "target": "A", "type": "sound", "sound": "", "pattern": "("},
    ],
)
def test_invalid_entries_are_rejected(entry: dict[str, object]) -> None:
    with pytest.raises(SfxGlossaryError):
        SfxGlossary.parse({"schema": "mcp-translate-img/sfx-glossary", "entries": [entry]})


def test_normalization_and_script() -> None:
    assert normalize_sfx("Grr... rr!") == "GRRRR"
    assert script_language("쾅!", "en") == "ko"
    assert script_language("BAM", "en") == "en"
    assert script_language("ドッ", "en") == "ja"


def test_disposition() -> None:
    assert sfx_disposition("dialogue") == "not_sfx"
    assert sfx_disposition("stylized_sfx", "confirmed") == "translatable"
    assert sfx_disposition("stylized_sfx", "disagreement", "drawing_no_text", False) == "graphic"
    # O modelo visual sozinho não transforma leitura confirmada em desenho.
    assert sfx_disposition("stylized_sfx", "confirmed", "drawing_no_text", False) == "translatable"
    assert sfx_disposition("onomatopoeia", "disagreement") == "uncertain"


def test_summary(glossary: SfxGlossary) -> None:
    items = [adapt_sfx(t, "en", glossary) for t in ("쾅", "GRRR", "움찔", "ZORBLAX")]
    assert sfx_summary(items) == {"adapted": 2, "equivalent": 1, "mimetic": 1, "no_entry": 1}


# ---------------------------------------------------------------- integração no motor


def _translate(*texts: str, overrides: dict[str, object] | None = None, sfx: bool = True):  # type: ignore[no-untyped-def]
    from mcp_translate_img.translation import MockTranslationProvider
    from mcp_translate_img.translation.engine import TranslationSettings, translate_units
    from tests.test_translation_core import units_of

    settings = TranslationSettings("pt-BR", sfx=load_sfx_glossary("pt-BR") if sfx else None)
    return translate_units(
        units_of(*texts), MockTranslationProvider(), settings,
        overrides=overrides,  # type: ignore[arg-type]
    )  # fmt: skip


def test_engine_adapts_known_effect_and_records_it() -> None:
    (boom,) = _translate("BOOOM!")
    assert boom.origin == "sfx_glossary" and boom.text == "BUUM!"
    assert boom.sfx is not None and boom.sfx["original"] == "BOOOM!"
    assert boom.to_dict()["sfx"]["entry"] == "en-boom"
    assert boom.preservation is None


def test_engine_equivalent_effect_is_preserved_not_translated() -> None:
    (growl,) = _translate("GRRRR...")
    assert growl.origin == "sfx_glossary"
    assert growl.preservation is not None and growl.preservation["kind"] == "policy"
    assert "glossário de SFX" in growl.preservation["reason"]


def test_engine_dialogue_and_unknown_effects_go_to_the_translator() -> None:
    dialogue, unknown = _translate("THE GATE IS OPEN.", "ZORBLAX!")
    assert dialogue.origin == "machine" and dialogue.sfx is None
    assert unknown.origin == "machine" and unknown.sfx is None


def test_engine_without_glossary_keeps_previous_behaviour() -> None:
    (boom,) = _translate("BOOOM!", sfx=False)
    assert boom.origin == "machine" and boom.sfx is None


def test_engine_manual_translation_and_refusal_win() -> None:
    from mcp_translate_img.translation.engine import UnitOverride

    manual, refused = _translate("BOOOM!", "GRRRR...", overrides={
        "img-0001/g000": UnitOverride(final_translation="KABUM!"),
        "img-0001/g001": UnitOverride(preserve=False),
    })  # fmt: skip
    assert manual.origin == "manual" and manual.text == "KABUM!"
    assert refused.origin == "machine" and refused.preservation is None


def test_engine_suspect_reading_is_never_adapted() -> None:
    from dataclasses import replace

    from mcp_translate_img.translation import MockTranslationProvider
    from mcp_translate_img.translation.analysis_input import RegionRef
    from mcp_translate_img.translation.engine import TranslationSettings, translate_units
    from tests.test_translation_core import units_of

    (unit,) = units_of("BOOOM!")
    weak = RegionRef(id="r000", bbox=dict(unit.bbox), polygon=None, text="BOOOM!",
                     confidence=0.05)  # fmt: skip
    unit = replace(unit, regions=(weak,), page_width=800)
    settings = TranslationSettings("pt-BR", sfx=load_sfx_glossary("pt-BR"))
    (out,) = translate_units([unit], MockTranslationProvider(), settings)
    assert out.source_suspect and out.sfx is None and out.origin != "sfx_glossary"
