"""Contratos do editor ampliados no 004-C §25 (sem interface gráfica).

Frases inventadas; nenhuma obra real.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mcp_translate_img import editor
from tests.test_analysis import FakeEngine
from tests.test_checkpoint_004a import _first, _refresh, work_out  # noqa: F401


def test_ocr_options_list_first_pass_and_second_pass_attempts() -> None:
    analysis = {"images": [{"ocr_second_pass": {"targets": [{
        "region_id": "r1",
        "first_pass": {"text": "HEL1O", "confidence": 0.5},
        "attempts": [{"strategy": "upscale", "text": "HELLO", "confidence": 0.9},
                     {"strategy": "binarize", "text": "HELLO", "confidence": 0.8}],
    }]}}]}  # fmt: skip
    unit = {"regions": [{"id": "r1", "text": "HELLO", "confidence": 0.9},
                        {"id": "r2", "text": "THERE", "confidence": 0.95}]}  # fmt: skip
    found = editor._ocr_options(analysis, unit)
    assert [o["origin"] for o in found[0]["options"]] == ["current", "first_pass"]
    assert found[1]["options"] == [{"origin": "current", "text": "THERE", "confidence": 0.95}]


def test_translation_options_show_engines_and_decisions() -> None:
    fast = {"engine": "motor rápido", "text": "Eu vou.", "reason": None, "checks": ["x"]}
    unit = {"styled_translation": "Eu não vou.", "alternatives": [fast]}
    options = editor._translation_options(unit, {"final_translation": "Não irei."})
    assert [(o["origin"], o["engine"]) for o in options] == [
        ("machine", "contextual"),
        ("alternative", "motor rápido"),
        ("reviewed", "pessoa"),
    ]


def test_alternatives_and_selection_in_project(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    _work, out, _engine = work_out
    _pid, unit = _first(out)
    uid = unit["id"]
    found = editor.alternatives(out, uid)
    assert found["revision"] == 0
    assert found["ocr"][0]["options"][0]["origin"] == "current"
    assert found["translation"][0]["origin"] == "machine"
    with pytest.raises(editor.InputValidationError, match="inexistente"):
        editor.select_translation_alternative(out, uid, 5, expected_revision=0)
    with pytest.raises(editor.InputValidationError, match="inexistente"):
        editor.select_ocr_alternative(out, uid, "nada", 0, expected_revision=0)
    done = editor.select_translation_alternative(out, uid, 0, expected_revision=0)
    assert done["revision"] == 1
    view = editor.get_unit(out, uid)
    assert view["layers"]["reviewed"] == found["translation"][0]["text"]
    assert not view["linguistic_approved"], "escolher não é aprovar"


def test_set_classification_is_recorded_and_applied(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    work, out, engine = work_out
    pid, unit = _first(out)
    uid = unit["id"]
    editor.set_classification(out, uid, text_class="credit", preserve=True, expected_revision=0)
    _refresh(work, out, engine, pid)
    data = editor._translation(out, editor._manifest(out), pid)
    applied = next(u for u in data["units"] if u["id"] == uid)
    assert applied["classification"]["class"] == "credit"
    assert applied["classification"]["origin"] == "manual"
    assert applied["preservation"]["kind"] == "user_approved"
    with pytest.raises(editor.InputValidationError):
        editor.set_classification(out, uid, text_class="nao-existe", expected_revision=1)


def test_page_structure_conflict_validation_and_isolation(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    work, out, engine = work_out
    pages = editor.list_pages(out)
    first, second = pages[0]["page_id"], pages[1]["page_id"]
    other = editor.list_units(out, second)[0]
    editor.approve(out, other["id"], expected_revision=0)
    _refresh(work, out, engine, second)
    assert editor.get_unit(out, other["id"])["approval_state"] == "valid"

    state = editor.page_structure(out, first)
    assert state["structure"] == {}
    with pytest.raises(editor.InputValidationError):
        editor.set_page_structure(out, first, expected_digest=state["digest"],
                                  seam_below="talvez")  # fmt: skip
    done = editor.set_page_structure(out, first, expected_digest=state["digest"],
                                     seam_below="independent")  # fmt: skip
    assert editor.page_structure(out, first)["structure"] == {"seam_below": "independent"}
    with pytest.raises(editor.EditConflictError):
        editor.set_page_structure(out, first, expected_digest=state["digest"], merge=[])
    editor.set_page_structure(out, first, expected_digest=done["digest"], seam_below="auto")
    assert editor.page_structure(out, first)["structure"] == {}
    # Só a página alterada é refeita; a aprovação da outra continua valendo.
    _refresh(work, out, engine, first)
    assert editor.get_unit(out, other["id"])["approval_state"] == "valid"
