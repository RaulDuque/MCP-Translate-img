"""F4-12: montagem local da avaliação humana e agregação das notas."""

from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("human_eval", ROOT / "scripts" / "human_eval.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _project(tmp: Path, pages: int) -> tuple[Path, Path]:
    source, project = tmp / "orig", tmp / "proj"
    for i in range(pages):
        rel = f"cap/{i:02d}.png"
        for base, color in ((source, "white"), (project / "chapters", "gray")):
            (base / rel).parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (40, 60), color).save(base / rel)
        doc = project / "pages" / f"{rel}.render.json"
        doc.parent.mkdir(parents=True, exist_ok=True)
        doc.write_text(json.dumps({"page": {"path": rel}, "output": {"file": f"chapters/{rel}"},
                                   "units": [{"unit_id": "u1", "state": "preserved"}]}),
                       "utf-8")  # fmt: skip
        units = [{"id": "u1", "source_text": "HELLO | THERE", "final_translation": "OLÁ"}]
        doc.with_name(doc.name.replace(".render.json", ".translation.json")).write_text(
            json.dumps({"units": units}), "utf-8"
        )
    return project, source


def test_make_samples_pages_side_by_side(tmp_path: Path) -> None:
    he = _module()
    project, source = _project(tmp_path, 6)
    out = tmp_path / "av"
    assert he.make(out, [f"D={project}:{source}:4"], seed=1) == 0
    rows = list(csv.DictReader((out / "avaliacao.csv").open(encoding="utf-8")))
    assert len(rows) == 4 and {r["conjunto"] for r in rows} == {"D"}
    sheet = Image.open(out / f"{rows[0]['id']}.png")
    assert sheet.size == (40 * 2 + 16, 60)
    assert (out / "ROTEIRO.md").is_file()
    texts = (out / "TEXTOS.md").read_text(encoding="utf-8")
    assert "| 1 | HELLO \\| THERE | OLÁ | não |" in texts  # não desenhada também aparece
    assert he.make(out, [f"D={project}:{source}:4"], seed=1) == 2  # não sobrescreve


def test_windows_drive_letters_are_kept() -> None:
    he = _module()
    assert he._split_paths("C:/a/proj:D:/b/orig") == ("C:/a/proj", "D:/b/orig")
    assert he._split_paths("rel/proj:rel/orig") == ("rel/proj", "rel/orig")


def test_summarize_averages_and_rejects_bad_notes(tmp_path: Path) -> None:
    he = _module()
    path = tmp_path / "a.csv"
    rows = [
        {"id": "01_D", "conjunto": "D", "pagina": "x", "legibilidade": "5", "fidelidade": "4",
         "limpeza": "2", "preservacao_arte": "5", "observacoes": "mancha"},
        {"id": "02_D", "conjunto": "D", "pagina": "y", "legibilidade": "3", "fidelidade": "",
         "limpeza": "4", "preservacao_arte": "5", "observacoes": ""},
    ]  # fmt: skip
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=he.FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    result = he.summarize(path)
    assert result["D"]["legibilidade"] == 4.0 and result["D"]["fidelidade_n"] == 1
    assert result["total"]["limpeza_ate_2"] == 1 and result["total"]["com_observacao"] == 1
    rows[0]["limpeza"] = "7"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=he.FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(SystemExit):
        he.summarize(path)
