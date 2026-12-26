"""Classificação, preservação intencional e métricas de cobertura (004-C §5, §6, §23, §24).

Frases inventadas; nenhum texto de obra.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img.cli import main
from mcp_translate_img.coverage import compute
from mcp_translate_img.errors import TranslationInputError
from mcp_translate_img.translation.classify import (
    TEXT_CLASSES,
    PreservationPolicy,
    TextClass,
    classify,
    preservation_for,
)
from mcp_translate_img.translation.review import _check_unit

# --------------------------------------------------------------- classificação


@pytest.mark.parametrize(
    ("text", "alerts", "expected"),
    [
        ("THE LANTERN IS STILL BURNING.", [], "dialogue"),
        ("READ MORE AT example-site.org", [], "url"),
        ("discord.gg/AbCdEf", [], "url"),
        ("readat example.cc", [], "url"),
        ("@sample_studio", [], "url"),
        ("WRITE TO me@example (NOT A HANDLE)", [], "dialogue"),
        ("WHERE ARE YOU @ NIGHT?", [], "dialogue"),
        (
            "BEFORE WE START, A LONG NOTE ABOUT THE SCHEDULE AND THE TEAM AT example.org",
            [],
            "notice",
        ),
        ("TRANSLATOR", [], "credit"),
        ("QC", [], "credit"),
        ("251", [], "symbols_numbers"),
        ("...!?", [], "symbols_numbers"),
        ("GRRRR...", [], "onomatopoeia"),
        ("HMM?", [], "onomatopoeia"),
        ("KRAKOOM!", ["possible_drawn_sfx"], "stylized_sfx"),
        ("X", ["ocr_too_few_letters", "possible_drawn_sfx"], "ocr_false_positive"),
        ("XQZT PRKV", [], "illegible"),
        ("THE GATE", ["ocr_very_low_confidence"], "uncertain"),
        ("", [], "ocr_false_positive"),
    ],
)
def test_classification(text: str, alerts: list[str], expected: str) -> None:
    result = classify(text, alerts, "en")
    assert result.value == expected
    assert result.reasons and result.origin == "auto"


def test_onomatopoeia_is_not_preserved_by_default() -> None:
    sfx = classify("AAAARGH!", [], "en")
    assert sfx.value == "onomatopoeia"
    assert preservation_for(sfx, PreservationPolicy()) is None
    custom = PreservationPolicy(("onomatopoeia",))
    found = preservation_for(sfx, custom)
    assert found is not None and found.kind == "policy"


def test_keep_term_of_glossary_is_a_proper_name() -> None:
    assert classify("Captain Orvalho", [], "en", ["Captain Orvalho"]).value == "proper_name"
    assert classify("Captain Orvalho is late", [], "en", ["Captain Orvalho"]).value == "dialogue"


def test_user_decision_wins_and_failures_never_become_preservation() -> None:
    url = classify("www.example.org", [], "en")
    policy = PreservationPolicy()
    assert preservation_for(url, policy, user_preserve=False) is None
    dialogue = classify("WE SAIL AT NOON.", [], "en")
    user = preservation_for(dialogue, policy, user_preserve=True)
    assert user is not None and user.kind == "user_approved"
    low = TextClass("url", 0.5, ("incerto",))
    assert preservation_for(low, policy) is None, "classe pouco confiável não preserva"


def test_policy_rejects_unknown_class() -> None:
    with pytest.raises(ValueError, match="desconhecidas"):
        PreservationPolicy(("dialogue", "nonsense"))


def test_review_accepts_only_known_class_and_boolean_preserve() -> None:
    ok = _check_unit("p/g001", {"text_class": "onomatopoeia", "preserve": True})
    assert ok["text_class"] == "onomatopoeia"
    with pytest.raises(TranslationInputError, match="text_class"):
        _check_unit("p/g001", {"text_class": "whatever"})
    with pytest.raises(TranslationInputError, match="preserve"):
        _check_unit("p/g001", {"preserve": "yes"})
    assert "dialogue" in TEXT_CLASSES and "ocr_false_positive" in TEXT_CLASSES


# --------------------------------------------------------------- métricas


def _unit(uid: str, text: str, translation: str | None, **kw: Any) -> dict[str, Any]:
    unit: dict[str, Any] = {
        "id": uid, "source_text": text, "styled_translation": translation,
        "final_translation": translation, "status": "translated", "needs_review": False,
        "source_alerts": [], "source_language": "en", "origin": "machine",
    }  # fmt: skip
    unit.update(kw)
    return unit


def _write(out: Path, units: list[dict[str, Any]], outcomes: list[dict[str, Any]],
           outside: int = 0) -> None:  # fmt: skip
    pages = out / "pages" / "Cap-1"
    pages.mkdir(parents=True)
    page = {"id": "p1", "chapter": "Cap-1", "path": "Cap-1/1.png"}
    (pages / "1.png.translation.json").write_text(
        json.dumps({"page": page, "settings": {}, "units": units}), encoding="utf-8"
    )
    check = {"ok": outside == 0, "changed_outside_authorized": outside}
    (pages / "1.png.render.json").write_text(
        json.dumps({"page": page, "check": check, "units": outcomes}), encoding="utf-8"
    )


def _out(uid: str, state: str, *reasons: str, review: bool = False) -> dict[str, Any]:
    return {"unit_id": uid, "state": state, "reasons": list(reasons), "needs_review": review}


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    units = [
        _unit("p1/g001", "WE SAIL AT NOON.", "PARTIMOS AO MEIO-DIA."),
        _unit("p1/g002", "THE ROPE IS FRAYED.", "A CORDA ESTÁ GASTA.", needs_review=True),
        _unit("p1/g003", "GRRRR!", "GRRRR!"),  # idêntica: falha, não exclusão
        _unit("p1/g004", "HOLD THE LINE!", "SEGUREM A LINHA!"),  # fundo inseguro
        _unit(
            "p1/g005",
            "www.example.org",
            "www.example.org",
            classification={"class": "url", "origin": "auto"},
            preservation={"kind": "policy", "reason": "política do projeto: url"},
        ),
        _unit("p1/g006", "X", "X", source_alerts=["ocr_too_few_letters", "possible_drawn_sfx"]),
        _unit("p1/g007", "THE TIDE TURNS.", "A MARÉ VIRA.", status="approved"),
    ]
    outcomes = [
        _out("p1/g001", "rendered"),
        _out("p1/g002", "review", review=True),
        _out("p1/g003", "preserved", "identical_to_source"),
        _out("p1/g004", "preserved", "unsafe_background: fundo complexo"),
        _out("p1/g005", "preserved", "intentional_preservation: política do projeto: url"),
        _out("p1/g006", "preserved", "ocr_suspect"),
        _out("p1/g007", "rendered"),
    ]
    out = tmp_path / "saida"
    _write(out, units, outcomes)
    return out


def test_metrics_numerators_and_denominators(sample: Path) -> None:
    data = compute(sample)
    t = data["total"]
    assert (t["units"], t["drawn"], t["not_text"], t["intentional_preservation"]) == (7, 3, 1, 1)
    assert t["translatable"] == 5  # 7 - 1 não texto - 1 preservação intencional
    assert t["translatable_visual_coverage"] == 60.0  # 3 / 5
    assert t["historical_total_coverage"] == pytest.approx(42.9)  # 3 / 7
    assert t["legacy_translatable_coverage_004b"] == 60.0  # 3 / (7 - 2)
    assert t["completion_rate"] == pytest.approx(66.7)  # (3 + 1) / 6
    assert t["failure_rate"] == 40.0
    assert t["linguistic_coverage"] == 80.0  # 4 / 5: a idêntica não conta
    assert t["false_positive_rate"] == pytest.approx(14.3)
    assert t["failures"] == {"identical_to_source": 1, "unsafe_background": 1}
    assert t["failures_by_class"] == {"dialogue": 1, "onomatopoeia": 1}
    assert t["drawn_by_review_state"] == {"approved": 1, "automatic": 1, "preview": 1}
    assert t["intentional_by_kind"] == {"policy": 1}
    assert data["chapters"]["Cap-1"]["units"] == 7
    assert data["visual_integrity"]["pixels_outside_masks"] == 0
    assert data["ocr_coverage"] is None


def test_preserved_onomatopoeia_counts_as_failure_not_exclusion(sample: Path) -> None:
    t = compute(sample)["total"]
    assert t["classes"]["onomatopoeia"] == 1
    assert t["failures_by_class"].get("onomatopoeia") == 1


def test_coverage_without_sfx_keeps_the_full_metric(sample: Path) -> None:
    t = compute(sample)["total"]
    assert (t["sfx_translatable"], t["sfx_drawn"]) == (1, 0)  # GRRRR! falhou
    assert t["translatable_visual_coverage"] == 60.0  # continua publicada: 3 / 5
    assert t["translatable_visual_coverage_without_sfx"] == 75.0  # 3 / 4
    assert t["linguistic_coverage_without_sfx"] == 100.0  # 4 / 4: GRRRR! saiu


def test_metrics_cli(sample: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["project", "metrics", str(sample), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["total"]["translatable_visual_coverage"] == 60.0
    assert main(["project", "metrics", str(sample), "--preserve", "bogus"]) == 2


# --------------------------------------------------------------- integração


def test_engine_records_class_preservation_and_manual_override(tmp_path: Path) -> None:
    from PIL import Image

    from mcp_translate_img.translation import MockTranslationProvider
    from mcp_translate_img.translation import project as pj
    from mcp_translate_img.translation.review import REVIEW_FILE
    from tests.test_analysis import FakeDetector, FakeEngine, region

    work = tmp_path / "Obra" / "Cap-1"
    work.mkdir(parents=True)
    Image.new("RGB", (400, 500), "white").save(work / "1.png")
    engine = FakeEngine({(400, 500): [region("r001", 20, 20, "WE SAIL AT NOON."),
                                      region("r002", 20, 300, "www.example.org")]})  # fmt: skip
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en")
    out = tmp_path / "saida"

    def run() -> dict[str, dict[str, Any]]:
        pj.run_project(work.parent, out, opts, engine=engine, detector=FakeDetector(),
                       provider=MockTranslationProvider())  # fmt: skip
        doc = json.loads(next((out / "pages").rglob("*.translation.json")).read_text("utf-8"))
        return {u["source_text"]: u for u in doc["units"]}

    units = run()
    assert units["WE SAIL AT NOON."]["classification"]["class"] == "dialogue"
    assert units["WE SAIL AT NOON."]["preservation"] is None
    url = units["www.example.org"]
    assert url["classification"]["class"] == "url"
    assert url["preservation"]["kind"] == "policy"
    key = units["WE SAIL AT NOON."]["id"]
    review = {"schema": "mcp-translate-img/review", "version": 1,
              "units": {key: {"text_class": "narration", "preserve": True}}}  # fmt: skip
    (out / REVIEW_FILE).write_text(json.dumps(review), encoding="utf-8")
    manual = run()["WE SAIL AT NOON."]
    assert manual["classification"] == {**manual["classification"], "class": "narration",
                                        "origin": "manual"}  # fmt: skip
    assert manual["preservation"]["kind"] == "user_approved"


def test_complementary_translation_is_counted_apart_never_as_drawn(tmp_path: Path) -> None:
    """004-D §26: complemento ao lado do original não é substituição integral."""
    units = [_unit("p1/g001", "BOOM!", "BUM!"), _unit("p1/g002", "RUN!", "CORRE!")]
    outcomes = [{**_out("p1/g001", "review", "complementary_translation", review=True),
                 "complement": True}, _out("p1/g002", "rendered")]  # fmt: skip
    out = tmp_path / "saida"
    _write(out, units, outcomes)
    t = compute(out)["total"]
    assert t["drawn"] == 1 and t["complementary_translations"] == 1
    assert t["translatable"] == 2 and t["translatable_visual_coverage"] == 50.0
    assert t["failures"] == {"complementary_translation": 1}
