from __future__ import annotations

from pathlib import Path

import pytest

from mcp_translate_img import (
    InputValidationError,
    StyleProfileError,
    plan_job,
    translate_batch,
    translate_image,
)
from mcp_translate_img.models import InputKind
from mcp_translate_img.validation import sha256_file


def _snapshot(path: Path) -> tuple[str, int, int]:
    st = path.stat()
    return sha256_file(path), st.st_size, st.st_mtime_ns


def test_plan_job_for_image(png: Path, out_dir: Path) -> None:
    job = plan_job(png, target_language="pt-br", output=out_dir, style="pt-BR-v9")
    assert job.input_kind is InputKind.IMAGE
    assert job.target_language == "pt-BR"
    assert job.style_id == "pt-BR-v9"
    assert job.sha256 == sha256_file(png)
    assert not out_dir.exists(), "planejar não deve criar a saída"


def test_plan_job_rejects_incompatible_style(png: Path, out_dir: Path) -> None:
    with pytest.raises(StyleProfileError):
        plan_job(png, target_language="en", output=out_dir, style="pt-BR-v9")


def test_plan_job_rejects_bad_language(png: Path, out_dir: Path) -> None:
    with pytest.raises(InputValidationError):
        plan_job(png, target_language="portuguese", output=out_dir)


def test_translate_image_and_batch_run_full_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OCR + tradução (motores injetados) + renderização real, pela API pública."""
    pytest.importorskip("cv2", reason="extra [render] não instalado")
    from mcp_translate_img import api
    from mcp_translate_img.translation import project as pj
    from tests.test_analysis import FakeDetector
    from tests.test_render_io import DictProvider, make_work

    work, out = tmp_path / "obra", tmp_path / "saida"
    engine = make_work(work, 1, 2)
    page = work / "Capítulo 001" / "001.png"
    before = _snapshot(page)

    def fake_translate_project(source: Path, output: Path, **kw: object) -> pj.ProjectReport:
        opts = pj.ProjectOptions(
            target_language=str(kw["target_language"]),
            source_language="en",
            style_id=kw.get("style"),
        )  # type: ignore[arg-type]
        return pj.run_project(Path(source), Path(output), opts, engine=engine,
                              detector=FakeDetector(), provider=DictProvider({}))  # fmt: skip

    monkeypatch.setattr(api, "translate_project", fake_translate_project)
    single = translate_image(page, target_language="pt-BR", output=out / "uma", style="pt-BR-v9")
    assert single.render.states == {"rendered": 1}
    assert (out / "uma" / "chapters" / "001.png").is_file()
    batch = translate_batch(work, target_language="pt-BR", output=out / "todas", style="pt-BR-v9")
    assert batch.render.states == {"rendered": 2} and not batch.render.failed
    assert _snapshot(page) == before, "o original não pode ser alterado"
    assert batch.to_dict()["render"]["rendered"]


def test_translate_image_validates_before_writing(png: Path, out_dir: Path) -> None:
    with pytest.raises(InputValidationError):
        translate_image(png, target_language="portuguese", output=out_dir)
    assert not out_dir.exists()


def test_translate_image_rejects_directory(png: Path, out_dir: Path) -> None:
    with pytest.raises(InputValidationError, match="translate_batch"):
        translate_image(png.parent, target_language="en", output=out_dir)
