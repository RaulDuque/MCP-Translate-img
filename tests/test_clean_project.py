"""Clean: versão limpa do capítulo, sem texto, com o original intacto."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.render.clean_project import LEVELS, clean_project
from tests.test_cli import run_cli
from tests.test_render_io import make_work, run_translation
from tests.test_safe_output import snapshot


def _classes(out: Path) -> set[str]:
    found = set()
    for path in out.rglob("*.translation.json"):
        for unit in json.loads(path.read_text(encoding="utf-8"))["units"]:
            found.add((unit.get("classification") or {}).get("class", "uncertain"))
    return found


def test_clean_removes_balloon_text_and_keeps_the_original(tmp_path: Path) -> None:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    engine = make_work(work, 1, 2)
    run_translation(work, out, engine)
    before = snapshot(work)
    report = clean_project(out, level="onomatopeias", source=work)
    assert snapshot(work) == before, "originais intactos"
    assert report.pages == 2 and not report.failed and not report.missing
    produced = sorted((out / "clean").rglob("*.png"))
    assert len(produced) == 2
    assert (out / "clean" / "limpeza.md").is_file()
    assert _classes(out) == {"dialogue"}
    assert (report.cleaned, report.kept) == (2, 0), "um balão de fala por página"
    for original in sorted(work.rglob("*.png")):
        clean = out / "clean" / original.relative_to(work).with_suffix(".png")
        a = np.asarray(Image.open(original).convert("RGB")).astype(int)
        b = np.asarray(Image.open(clean).convert("RGB")).astype(int)
        changed = (a != b).any(axis=2)
        assert changed.any(), "o texto do balão foi apagado"
        assert changed.mean() < 0.05, "só a área do texto muda"
    only_balloons = clean_project(out, level="baloes", source=work,
                                  destination=tmp_path / "limpo")  # fmt: skip
    assert only_balloons.cleaned == 2


def test_level_decides_which_classes_are_cleaned() -> None:
    assert "dialogue" in LEVELS["baloes"] and "onomatopoeia" not in LEVELS["baloes"]
    assert "onomatopoeia" in LEVELS["onomatopeias"] and "url" not in LEVELS["onomatopeias"]


def test_unknown_level_and_missing_input_are_refused(tmp_path: Path) -> None:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    run_translation(work, out, make_work(work, 1, 1))
    with pytest.raises(InputValidationError):
        clean_project(out, level="tudo", source=work)
    with pytest.raises(InputValidationError):
        clean_project(out, level="baloes", source=tmp_path / "nada")


def test_cli_clean(tmp_path: Path) -> None:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    run_translation(work, out, make_work(work, 1, 1))
    res = run_cli("project", "clean", str(out), "--input", str(work), "--json")
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout)["pages"] == 1
    assert (out / "clean" / "limpeza.md").is_file()
