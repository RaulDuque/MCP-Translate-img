"""Checkpoint 3.2: unidades, glossário, perfil PT-BR v9 e núcleo da tradução."""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img.analysis import ANALYSIS_SCHEMA
from mcp_translate_img.config import StyleProfile, load_style
from mcp_translate_img.errors import StyleProfileError, TranslationInputError
from mcp_translate_img.translation import MockTranslationProvider
from mcp_translate_img.translation.analysis_input import (
    SourceUnit,
    chapter_of,
    load_analysis,
    parse_analysis,
)
from mcp_translate_img.translation.engine import (
    MemoryHit,
    TranslationSettings,
    UnitOverride,
    translate_units,
)
from mcp_translate_img.translation.glossary import (
    Glossary,
    entries_from,
    load_glossary_file,
    merge_layers,
    parse_glossary,
)
from mcp_translate_img.translation.style import apply_style

SHA = "a" * 64


def analysis_doc(groups: Sequence[tuple[str, str]] = (("g001", "Hello there."),)) -> dict[str, Any]:
    regions = [
        {"id": f"r{i:03d}", "bbox": {"x": 10, "y": 10 + 30 * i, "width": 100, "height": 20},
         "text": text}
        for i, (_gid, text) in enumerate(groups)
    ]  # fmt: skip
    return {
        "schema": ANALYSIS_SCHEMA,
        "schema_version": "1.0",
        "images": [
            {
                "id": "img-0001",
                "name": "Cap-01/001.png",
                "sha256": SHA,
                "width": 400,
                "height": 600,
                "regions": regions,
                "groups": [
                    {
                        "id": gid,
                        "region_ids": [f"r{i:03d}"],
                        "bbox": {"x": 10, "y": 10 + 30 * i, "width": 100, "height": 20},
                        "text_joined": text,
                        "reading_order": i,
                        "language": {"language": "en", "confidence": 0.9},
                    }
                    for i, (gid, text) in enumerate(groups)
                ],
            }
        ],
        "errors": [],
    }


def units_of(*texts: str, language: str = "en") -> list[SourceUnit]:
    return [
        SourceUnit(
            id=f"img-0001/g{i:03d}",
            page_id="img-0001",
            chapter_id="Cap-01",
            group_id=f"g{i:03d}",
            region_ids=(f"r{i:03d}",),
            bbox={"x": 0, "y": 0, "width": 10, "height": 10},
            reading_order=i,
            text=text,
            language=language,
            language_confidence=0.9,
        )
        for i, text in enumerate(texts)
    ]


# --------------------------------------------------------------- analysis.json


def test_parse_valid_analysis() -> None:
    parsed = parse_analysis(analysis_doc((("g001", "Hi!"), ("g002", "Bye."))))
    page = parsed.pages[0]
    assert page.chapter_id == "Cap-01" and page.path == "Cap-01/001.png"
    assert [u.id for u in page.units] == ["img-0001/g001", "img-0001/g002"]
    assert page.units[0].region_types == ("unknown",)
    assert chapter_of("001.png") == "."


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.update(schema="outro"), "schema"),
        (lambda d: d.update(schema_version="2.0"), "versão"),
        (lambda d: d["images"][0].update(id="../x"), "identificador"),
        (lambda d: d["images"][0].update(name="../fora.png"), "name"),
        (lambda d: d["images"][0].update(name="C:/abs.png"), "name"),
        (lambda d: d["images"][0].update(sha256="xyz"), "SHA-256"),
        (lambda d: d["images"][0].update(width=-1), "width"),
        (lambda d: d["images"][0]["groups"][0].update(region_ids=["r999"]), "inexistente"),
        (lambda d: d["images"][0]["groups"][0].update(region_ids=[]), "não vazia"),
        (lambda d: d["images"][0]["groups"][0]["bbox"].update(x=390), "sai da imagem"),
        (lambda d: d["images"][0]["groups"][0].update(text_joined="x" * 5000), "até"),
        (lambda d: d["images"][0]["groups"][0].update(text_joined="a\x00b"), "controle"),
        (lambda d: d["images"][0]["groups"][0].update(reading_order=True), "inteiro"),
        (lambda d: d["images"][0]["groups"][0]["language"].update(language="!!"), "idioma"),
        (lambda d: d["images"][0]["groups"][0]["language"].update(confidence=3), "confiança"),
        (lambda d: d["images"].append(copy.deepcopy(d["images"][0])), "repetidos"),
        (lambda d: d["images"][0]["regions"].append(dict(d["images"][0]["regions"][0])),
         "repetido"),
    ],
)  # fmt: skip
def test_parse_rejects_invalid_analysis(mutate: Any, message: str) -> None:
    doc = analysis_doc()
    mutate(doc)
    with pytest.raises(TranslationInputError, match=message):
        parse_analysis(doc)


def test_region_shared_by_two_groups_rejected() -> None:
    doc = analysis_doc((("g001", "a"), ("g002", "b")))
    doc["images"][0]["groups"][1]["region_ids"] = ["r000"]
    with pytest.raises(TranslationInputError, match="mais de um grupo"):
        parse_analysis(doc)


def test_load_analysis_file_checks(tmp_path: Path) -> None:
    path = tmp_path / "analysis.json"
    path.write_text(json.dumps(analysis_doc()), encoding="utf-8")
    assert len(load_analysis(path).sha256) == 64
    path.write_bytes(b"\xff\xfe nao json")
    with pytest.raises(TranslationInputError, match="JSON"):
        load_analysis(path)
    with pytest.raises(TranslationInputError, match="arquivo comum"):
        load_analysis(tmp_path / "nao-existe.json")


# --------------------------------------------------------------------- glossário


def glossary(*entries: dict[str, Any], gid: str = "obra", **langs: str) -> Glossary:
    layer = parse_glossary(
        {"schema": "mcp-translate-img/glossary", "version": 1, "id": gid, **langs,
         "entries": list(entries)}, "teste", "work")  # fmt: skip
    return merge_layers([layer])


def test_glossary_word_boundaries_and_longest_first() -> None:
    g = glossary(
        {"source": "car", "target": "carro"},
        {"source": "Jack", "keep": True},
        {"source": "Jack Valantier", "keep": True, "category": "character"},
    )
    assert [m.text for m in g.find("A scar, a car and Jack Valantier.")] == [
        "car",
        "Jack Valantier",
    ]
    assert g.find("cars") == [], "não casa com plural/prefixo"


def test_glossary_protect_restore_and_article_agreement() -> None:
    g = glossary(
        {"source": "sword aura", "target": "aura da espada", "gender": "f"},
        {"source": "Jack Valantier", "keep": True},
    )
    protected = g.protect("Jack Valantier uses the sword aura!")
    assert protected.text == "ZXQ0 uses the ZXQ1!"
    text, lost = Glossary.restore("ZXQ0 usa o ZXQ1!", protected, "pt-BR")
    assert (text, lost) == ("Jack Valantier usa a aura da espada!", [])
    text, lost = Glossary.restore("ZXQ0 usa!", protected, "pt-BR")
    assert lost == ["ZXQ1"]


def test_glossary_validation_and_cjk() -> None:
    g = glossary({"source": "warp drive", "target": "motor de dobra", "accepted": ["dobra"]})
    assert g.validate("Activate the warp drive!", "ative o motor de dobra!") == []
    assert g.validate("Activate the warp drive!", "ative a dobra!") == []
    violation = g.validate("Activate the warp drive!", "ative o motor!")[0]
    assert violation.kind == "missing" and violation.term == "warp drive"
    cjk = glossary({"source": "天魔", "target": "demônio celestial"})
    assert [m.text for m in cjk.find("天魔が来た")] == ["天魔"]


def test_glossary_precedence_and_scope() -> None:
    base = {"schema": "mcp-translate-img/glossary", "version": 1}
    global_layer = parse_glossary(
        {**base, "id": "global", "entries": [{"source": "spark", "target": "faísca"},
                                              {"source": "bank", "target": "banco"}]},
        "g", "global")  # fmt: skip
    work = parse_glossary(
        {**base, "id": "obra", "entries": [{"source": "Spark", "keep": True}]}, "w", "work"
    )
    other_pair = parse_glossary(
        {**base, "id": "es", "target_language": "es",
         "entries": [{"source": "bank", "target": "banco-es"}]}, "e", "work")  # fmt: skip
    override = entries_from([{"source": "bank", "target": "banco (instituição)"}])
    merged = merge_layers(
        [global_layer, work, other_pair, override], source_language="en", target_language="pt-BR"
    )
    rendered = {e.source.lower(): e.rendered(e.source) for e in merged.entries}
    assert rendered == {"spark": "Spark", "bank": "banco (instituição)"}
    assert merged.ids == ("global", "obra", "override")
    assert len(merged.sha256) == 64


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ({"source": "x"}, "target"),
        ({"source": "x", "target": "y", "keep": True}, "não os dois"),
        ({"source": "x", "target": "y", "category": "alien"}, "category"),
        ({"source": "x", "target": "y", "gender": "x"}, "gender"),
        ({"source": "ZXQ1", "target": "y"}, "reservado"),
        ({"source": "x", "target": "y", "extra": 1}, "desconhecidos"),
    ],
)
def test_glossary_entry_validation(entry: dict[str, Any], message: str) -> None:
    with pytest.raises(TranslationInputError, match=message):
        glossary(entry)


def test_glossary_duplicates_and_file(tmp_path: Path) -> None:
    with pytest.raises(TranslationInputError, match="repetidos"):
        glossary({"source": "A", "target": "x"}, {"source": "a", "target": "y"})
    path = tmp_path / "g.yaml"
    path.write_text(
        "schema: mcp-translate-img/glossary\nversion: 1\nid: t\nentries:\n"
        "  - {source: warp drive, target: motor de dobra}\n",
        encoding="utf-8",
    )
    assert load_glossary_file(path).entries[0].target == "motor de dobra"


def test_example_glossary_is_valid() -> None:
    root = Path(__file__).parents[1] / "config" / "glossaries"
    for path in root.glob("*.yaml"):
        assert load_glossary_file(path, "global").entries


# ------------------------------------------------------------------------ estilo


@pytest.fixture
def v9() -> StyleProfile:
    return load_style("pt-BR-v9", "pt-BR")


@pytest.mark.parametrize(
    ("source", "translation", "expected", "rule"),
    [
        ("Where?", "Onde tá ele?", "onde está ele?", "prefer:tá→está"),
        ("I'm going.", "Tô indo pra lá.", "estou indo para lá.", "prefer:tô→estou"),
        ("Why?", "Pq vc fez isso?", "porque você fez isso?", "abbrev:vc→você"),
        ("Find him!", "Temos que encontrá-lo!", "temos que encontrar ele!", "enclisis"),
        ("Tell me!", "Diga-me!", "me diga!", "enclisis"),
        ("W-what was that?", "O que foi isso?", "o-o que foi isso?", "stutter"),
        ("Huh? What?", "Huh? O quê?", "hum? o quê?", "onomatopoeia:huh→hum"),
        ("Are you okay?", "Você está bem.", "você está bem?", "question_mark"),
        ("Jack Valantier!", "Jack Valantier!", "jack valantier!", "case:lower"),
    ],
)
def test_v9_rules(
    v9: StyleProfile, source: str, translation: str, expected: str, rule: str
) -> None:
    result = apply_style(translation, source, v9)
    assert result.text == expected
    assert any(r.startswith(rule) for r in result.applied), result.applied
    assert result.not_applied == ("short_bubble_synonyms: exige formato do balão (Fase 4)",)


def test_neutral_mode_and_locale_guard(v9: StyleProfile) -> None:
    assert apply_style("  Tá   bom, Diga-me! ", "x", None).text == "Tá bom, Diga-me!"
    with pytest.raises(StyleProfileError, match="exclusivo"):
        load_style("pt-BR-v9", "es")
    spanish = StyleProfile(id="es-x", locale="es", case="lower", rules={"avoid_enclisis": True})
    assert apply_style("Dímelo-me", "x", spanish).text == "dímelo-me", "ênclise só em português"
    assert apply_style("Hyphen-me words", "x", v9).text.startswith("me hyphen")  # documentado


# ------------------------------------------------------------------------- motor


def test_mock_translation_always_needs_review() -> None:
    results = translate_units(
        units_of("Hello.", "Bye."), MockTranslationProvider(), TranslationSettings("pt-BR")
    )
    assert [r.status for r in results] == ["needs_review", "needs_review"]
    assert all("provedor simulado" in r.review_reasons[0] for r in results)
    assert results[0].raw_translation == "[mock→pt-BR] Hello."
    assert results[0].to_dict()["origin"] == "machine"


def test_engine_language_cases() -> None:
    units = units_of("x") + units_of("y", language="und") + units_of("", language="en")
    units = [units[0], _rename(units[1], "g010"), _rename(units[2], "g011")]
    results = translate_units(units, MockTranslationProvider(), TranslationSettings("pt-BR"))
    by_id = {r.unit.group_id: r for r in results}
    assert by_id["g010"].status == "needs_review" and by_id["g010"].raw_translation is None
    assert any("indeterminado" in r for r in by_id["g010"].review_reasons)
    assert by_id["g011"].status == "skipped"
    unavailable = translate_units(
        units_of("hi"),
        MockTranslationProvider(pairs=[("ko", "pt-BR")]),
        TranslationSettings("pt-BR"),
    )
    assert (
        unavailable[0].status == "failed" and "par indisponível" in unavailable[0].review_reasons[0]
    )
    same = translate_units(units_of("oi", language="pt-BR"), MockTranslationProvider(),
                           TranslationSettings("pt-BR"))  # fmt: skip
    assert "já está no idioma de destino" in same[0].review_reasons[0]


def _rename(unit: SourceUnit, gid: str) -> SourceUnit:
    from dataclasses import replace

    return replace(unit, id=f"{unit.page_id}/{gid}", group_id=gid)


def test_failure_isolated_per_unit() -> None:
    provider = MockTranslationProvider(fail_on=["BOOM"])
    results = translate_units(
        units_of("ok one", "BOOM", "ok two"), provider, TranslationSettings("pt-BR")
    )
    assert [r.status for r in results] == ["needs_review", "failed", "needs_review"]
    assert "falha do provedor" in results[1].review_reasons[0]


def test_approved_override_is_never_retranslated() -> None:
    provider = MockTranslationProvider()
    overrides = {
        "img-0001/g000": UnitOverride(final_translation="tradução aprovada", approved=True),
        "img-0001/g001": UnitOverride(source_text="Corrected OCR text"),
    }
    results = translate_units(
        units_of("Helo", "Corected"), provider, TranslationSettings("pt-BR"), overrides=overrides
    )
    assert results[0].status == "approved" and results[0].final_translation == "tradução aprovada"
    assert results[0].text == "tradução aprovada" and results[0].origin == "manual"
    assert results[1].source_text_corrected == "Corrected OCR text"
    assert results[1].raw_translation == "[mock→pt-BR] Corrected OCR text"
    assert provider.calls == 1, "a unidade aprovada não foi enviada ao provedor"


class LosingProvider(MockTranslationProvider):
    """Perde os marcadores na primeira chamada (como alguns modelos fazem)."""

    def translate_texts(self, texts: Sequence[str], source: str, target: str) -> list[str]:
        out = super().translate_texts(texts, source, target)
        return [o.replace("ZXQ0", "") for o in out]


def test_glossary_in_engine_with_lost_placeholder() -> None:
    g = glossary({"source": "warp drive", "target": "motor de dobra"})
    settings = TranslationSettings("pt-BR", glossary=g)
    ok = translate_units(units_of("Activate the warp drive!"), MockTranslationProvider(), settings)
    assert ok[0].raw_translation == "[mock→pt-BR] Activate the motor de dobra!"
    assert ok[0].glossary_terms == ({"term": "warp drive", "rendered": "motor de dobra"},)
    assert ok[0].glossary_violations == ()
    lost = translate_units(units_of("Activate the warp drive!"), LosingProvider(), settings)
    assert any("marcadores" in w for w in lost[0].warnings)
    assert lost[0].glossary_violations[0]["term"] == "warp drive"
    assert any("glossário" in r for r in lost[0].review_reasons)


class FakeMemory:
    def __init__(self, hit: MemoryHit | None) -> None:
        self.hit = hit

    def lookup(self, source_text: str, source: str, target: str, context: tuple[str, str]) -> Any:
        return self.hit


def test_engine_memory_reuse_and_suggestion() -> None:
    settings = TranslationSettings("pt-BR")
    reused = translate_units(
        units_of("Hello."), MockTranslationProvider(), settings,
        memory=FakeMemory(MemoryHit("Olá.", "approved", "tm-1", True)),
    )  # fmt: skip
    assert reused[0].origin == "memory" and reused[0].text == "Olá."
    assert reused[0].status == "translated"
    ambiguous = translate_units(
        units_of("Bank."), MockTranslationProvider(), settings,
        memory=FakeMemory(MemoryHit("Banco.", "approved", "tm-2", False, ("Margem.",))),
    )  # fmt: skip
    assert ambiguous[0].origin == "machine"
    assert ambiguous[0].memory is not None and ambiguous[0].memory["suggestion"] == "Banco."


def test_remote_provider_refused() -> None:
    provider = MockTranslationProvider()
    provider.is_remote = True  # type: ignore[misc]
    with pytest.raises(Exception, match="remoto"):
        translate_units(units_of("x"), provider, TranslationSettings("pt-BR"))


@pytest.mark.translation
def test_real_translation_with_glossary_and_v9() -> None:
    from tests.test_translation_provider import _real_provider

    provider = _real_provider()
    g = glossary(
        {"source": "Jack Valantier", "keep": True, "category": "character", "gender": "m"},
        {"source": "warp drive", "target": "motor de dobra", "gender": "m"},
        {"source": "sword aura", "target": "aura da espada", "gender": "f"},
    )
    settings = TranslationSettings("pt-BR", style=load_style("pt-BR-v9", "pt-BR"), glossary=g)
    results = translate_units(
        units_of("Jack Valantier, activate the warp drive now!", "Use the sword aura!"),
        provider,
        settings,
    )
    texts = [r.text or "" for r in results]
    assert "jack valantier" in texts[0] and "motor de dobra" in texts[0]
    assert "aura da espada" in texts[1]
    assert all(r.glossary_violations == () for r in results)
    assert texts == [t.lower() for t in texts]


def test_short_lines_inherit_page_language_same_script_only() -> None:
    from dataclasses import replace

    from mcp_translate_img.translation.analysis_input import dominant_script, inherit_language

    data = analysis_doc((("g001", "STAY BEHIND ME!"), ("g002", "괜찮아?")))
    image = data["images"][0]
    image["language"] = {"language": "en", "confidence": 0.91, "method": "aggregate"}
    for group in image["groups"]:
        group["language"] = {"language": "und", "confidence": 0.5}
    stay, hangul = parse_analysis(data).pages[0].units
    assert (stay.language, stay.language_source, stay.language_confidence) == ("en", "page", 0.91)
    assert hangul.language == "und", "nunca herda entre escritas diferentes"
    assert dominant_script("大丈夫") == "han" and dominant_script("ありがとう") == "kana"
    kanji = inherit_language(replace(stay, text="大丈夫", language="und"), "ja", 0.9)
    assert kanji.language == "ja"
    assert inherit_language(replace(stay, text="!!!", language="und"), "en", 0.9).language == "und"
    result = translate_units([stay], MockTranslationProvider(), TranslationSettings("pt-BR"))[0]
    assert any("herdado da página" in w for w in result.warnings)
