"""004-D §6-§10: verificação do OCR por motores independentes, de ponta a ponta.

Motores simulados (nenhum modelo é necessário). Páginas sintéticas.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from mcp_translate_img.ocr.engines import OcrReading
from mcp_translate_img.ocr.verify import VERIFY_FILE, text_digest, verify_crop, verify_project
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.analysis_input import RegionRef
from mcp_translate_img.translation.engine import TranslationSettings, translate_units
from tests.test_analysis import FakeDetector
from tests.test_render_io import DictProvider, make_work
from tests.test_translation_core import units_of


class Reader:
    """Reconhecedor falso: devolve sempre o mesmo texto, de uma família fixa."""

    def __init__(self, text: str, family: str = "doctr", kind: str = "visual") -> None:
        self.text, self.family, self.kind = text, family, kind
        self.calls = 0

    def recognize(self, rgb: np.ndarray) -> OcrReading:
        self.calls += 1
        assert rgb.ndim == 3 and rgb.shape[2] == 3
        return OcrReading(engine=f"fake-{self.family}", family=self.family, model="m",
                          profile="p", text=self.text, kind=self.kind)  # fmt: skip


def _suspect_unit(text: str = "HMM OK") -> Any:
    (unit,) = units_of(text)
    region = RegionRef(id="r000", bbox={"x": 0, "y": 0, "width": 10, "height": 10},
                       text=text, confidence=0.4)  # fmt: skip
    return replace(unit, regions=(region,), page_width=800)


def _record(text: str, state: str, verified: str | None, same: bool) -> dict[str, Any]:
    return {"state": state, "text": verified, "supported_by": ["pp-ocr", "doctr"],
            "same_as_source": same, "source_digest": text_digest(text)}  # fmt: skip


def test_confirmed_same_reading_lifts_suspicion_but_keeps_review() -> None:
    unit = _suspect_unit()
    plain = TranslationSettings(target_language="pt-BR", source_language="en")
    (before,) = translate_units([unit], DictProvider({"HMM OK": "HUM, OK"}), plain)
    assert before.source_suspect
    settings = replace(plain, ocr_verification={unit.id: _record("HMM OK", "confirmed",
                                                                 "HMM OK", True)})  # fmt: skip
    (after,) = translate_units([unit], DictProvider({"HMM OK": "HUM, OK"}), settings)
    assert not after.source_suspect and "ocr_verified" in after.source_alerts
    assert after.needs_review, "a verificação automática não aprova nada"
    assert after.ocr_verification is not None
    assert after.ocr_verification["lifted"] == ["ocr_very_low_confidence"]
    assert after.to_dict()["ocr_verification"]["state"] == "confirmed"


def test_confirmed_other_reading_is_only_a_suggestion() -> None:
    unit = _suspect_unit()
    settings = TranslationSettings(target_language="pt-BR", source_language="en",
                                   ocr_verification={unit.id: _record(
                                       "HMM OK", "confirmed", "HMM, OK!", False)})  # fmt: skip
    (out,) = translate_units([unit], DictProvider({}), settings)
    assert out.source_suspect and out.source_text == "HMM OK"
    assert out.source_text_corrected is None
    assert any("HMM, OK!" in r for r in out.review_reasons)


@pytest.mark.parametrize("state", ["disagreement", "suggestion_only", "same_family_only",
                                   "contested"])  # fmt: skip
def test_other_states_change_nothing(state: str) -> None:
    unit = _suspect_unit()
    settings = TranslationSettings(target_language="pt-BR", source_language="en",
                                   ocr_verification={unit.id: _record(
                                       "HMM OK", state, None, False)})  # fmt: skip
    (out,) = translate_units([unit], DictProvider({}), settings)
    assert out.source_suspect


def test_record_of_an_older_text_is_ignored() -> None:
    unit = _suspect_unit("HMM OK")
    settings = TranslationSettings(target_language="pt-BR", source_language="en",
                                   ocr_verification={unit.id: _record(
                                       "OTHER", "confirmed", "HMM OK", True)})  # fmt: skip
    (out,) = translate_units([unit], DictProvider({}), settings)
    assert out.source_suspect and out.ocr_verification is None


def test_verify_crop_reconciles_with_first_pass_and_records_failures() -> None:
    class Broken:
        def recognize(self, rgb: np.ndarray) -> OcrReading:
            raise RuntimeError("sem memória")

    rgb = np.zeros((20, 40, 3), np.uint8)
    rec = verify_crop(rgb, "BOOM!", [Reader("BOOM!"), Broken()])
    assert rec["state"] == "confirmed" and rec["same_as_source"]
    assert rec["failures"] and "sem memória" in rec["failures"][0]
    alone = verify_crop(rgb, "BOOM!", [Reader("BOOM!", "vlm:qwen", "visual_llm")])
    assert alone["state"] == "confirmed", "1ª passagem (visual) + modelo de outra família"
    same = verify_crop(rgb, "BOOM!", [Reader("BOOM!", "pp-ocr")])
    assert same["state"] == "same_family_only"


# ------------------------------------------------------------------- projeto


def _suspect_work(tmp_path: Path) -> tuple[Path, Path, Any]:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    engine = make_work(work, 1, 1)
    for size, regions in engine.by_size.items():
        engine.by_size[size] = [replace(r, confidence=0.4) for r in regions]
    return work, out, engine


def _run(work: Path, out: Path, engine: Any) -> pj.ProjectReport:
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en", style_id="pt-BR-v9")
    return pj.run_project(work, out, opts, engine=engine, detector=FakeDetector(),
                          provider=DictProvider({}))  # fmt: skip


def _units(out: Path) -> list[dict[str, Any]]:
    units = []
    for path in sorted((out / "pages").rglob("*.translation.json")):
        units.extend(json.loads(path.read_text(encoding="utf-8"))["units"])
    return units


def _hashes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}  # fmt: skip


def test_project_verification_round_trip_and_resume(tmp_path: Path) -> None:
    work, out, engine = _suspect_work(tmp_path)
    _run(work, out, engine)
    units = _units(out)
    assert units and all(u["source_suspect"] for u in units)
    originals = _hashes(work)
    # Uma página, uma unidade: lê o mesmo texto da 1ª passagem e confirma (outra família).
    (text,) = {u["source_text"] for u in units}
    reader = Reader(text)
    report = verify_project(out, [reader], [{"name": "fake", "family": "doctr"}], source=work)
    assert report.checked == len(units) and report.states == {"confirmed": len(units)}
    data = json.loads((out / VERIFY_FILE).read_text(encoding="utf-8"))
    assert set(data["units"]) == {u["id"] for u in units}
    # A tradução seguinte usa o registro: suspeita cai, revisão continua.
    _run(work, out, engine)
    after = _units(out)
    assert all(not u["source_suspect"] and "ocr_verified" in u["source_alerts"] for u in after)
    assert all(u["needs_review"] for u in after)
    # Retomada: nada é relido; motores diferentes relêem tudo.
    again = verify_project(out, [Reader("X")], [{"name": "fake", "family": "doctr"}],
                           source=work)  # fmt: skip
    assert again.checked == 0 and again.reused == len(units)
    other = verify_project(out, [Reader("X")], [{"name": "outro", "family": "doctr"}],
                           source=work)  # fmt: skip
    assert other.checked == len(units)
    assert _hashes(work) == originals, "originais intactos"
