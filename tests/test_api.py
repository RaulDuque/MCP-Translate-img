from __future__ import annotations

from pathlib import Path

import pytest

from mcp_translate_img import (
    InputValidationError,
    NotImplementedStageError,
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


def test_translate_image_is_explicitly_not_implemented(png: Path, out_dir: Path) -> None:
    before = _snapshot(png)
    with pytest.raises(NotImplementedStageError) as excinfo:
        translate_image(png, target_language="pt-BR", output=out_dir)
    assert excinfo.value.planned_phase == 2
    assert excinfo.value.exit_code == 3
    assert _snapshot(png) == before, "o original não pode ser alterado"
    assert not out_dir.exists(), "nenhum resultado falso pode ser gerado"


def test_translate_batch_is_explicitly_not_implemented(png: Path, out_dir: Path) -> None:
    before = _snapshot(png)
    with pytest.raises(NotImplementedStageError):
        translate_batch(png.parent, target_language="en", output=out_dir)
    assert _snapshot(png) == before
    assert not out_dir.exists()


def test_translate_image_rejects_directory(png: Path, out_dir: Path) -> None:
    with pytest.raises(InputValidationError, match="translate_batch"):
        translate_image(png.parent, target_language="en", output=out_dir)
