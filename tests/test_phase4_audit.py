"""Auditoria de segurança da Fase 4 (Ordem 004, §24).

Cobre o que é específico da renderização: saídas com links, JSON malformado,
modelo adulterado, máscara excessiva, limite de pixels, interrupção e arquivos
desconhecidos. Ingestão (ZIP, traversal, nomes reservados, Unicode) já é
auditada nas Fases 2 e 3. Imagens sintéticas próprias; resultados simulados.
"""

from __future__ import annotations

import io
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from mcp_translate_img.errors import OutputSafetyError
from mcp_translate_img.render import project as rp
from mcp_translate_img.render import raster as raster_mod
from mcp_translate_img.render.api import validate_render
from mcp_translate_img.render.document import write_file
from mcp_translate_img.render.page import RenderOptions, render_page
from mcp_translate_img.render.review import (
    PageOverrides,
    VisualReviewError,
    parse_override,
    unit_basis,
)
from mcp_translate_img.safe_output import OutputLock
from tests.render_synthetic import FONTS, NAH, make_page, png_bytes, sha
from tests.test_render_core import V9 as V9_PROFILE
from tests.test_render_io import V9, make_work, run_translation
from tests.test_safe_output import snapshot


@pytest.fixture
def rendered(tmp_path: Path) -> tuple[Path, Path]:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    run_translation(work, out, make_work(work, 1, 3))
    rp.render_project(out, options=V9)
    return work, out


def _link_dir(target: Path, link: Path) -> None:
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))  # type: ignore[attr-defined]
    else:
        link.symlink_to(target, target_is_directory=True)


# ------------------------------------------------------------- caminhos de saída


def test_write_file_rejects_traversal_and_absolute(tmp_path: Path) -> None:
    for rel in ("../fora.png", "a/../../fora.png", "/abs.png", "", "a/./../b.png", ".."):
        with pytest.raises(OutputSafetyError):
            write_file(tmp_path, rel, b"x")
    assert list(tmp_path.iterdir()) == []


def test_output_through_link_or_junction_is_refused(tmp_path: Path) -> None:
    root, outside = tmp_path / "saida", tmp_path / "fora"
    root.mkdir()
    outside.mkdir()
    _link_dir(outside, root / "chapters")
    with pytest.raises(OutputSafetyError):
        write_file(root, "chapters/p.png", b"x")
    assert list(outside.iterdir()) == [], "nada gravado através do link"


def test_project_render_with_linked_chapters_isolates_and_writes_nothing_outside(
    tmp_path: Path,
) -> None:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    run_translation(work, out, make_work(work, 1, 2))
    outside = tmp_path / "fora"
    outside.mkdir()
    _link_dir(outside, out / "chapters")
    before = snapshot(work)
    report = rp.render_project(out, options=V9)
    assert len(report.failed) == 2 and not report.rendered
    assert list(outside.iterdir()) == []
    assert snapshot(work) == before


def test_hard_linked_output_is_replaced_not_written_through(rendered: tuple[Path, Path]) -> None:
    _work, out = rendered
    png = next((out / "chapters").rglob("*.png"))
    other = out.parent / "hardlink-alvo.png"
    os.link(png, other)
    original = other.read_bytes()
    rp.render_project(out, options=V9, force=["*"])
    assert other.read_bytes() == original, "a troca atômica não escreve no outro nome do inode"


# ------------------------------------------------------------- JSON malformado


@pytest.mark.parametrize(
    "content",
    [
        "{",
        "[]",
        '{"schema": "outro", "schema_version": "1.0", "pages": {}}',
        '{"schema": "mcp-translate-img/visual-review", "schema_version": "9.0", "pages": {}}',
        '{"schema": "mcp-translate-img/visual-review", "schema_version": "1.0",'
        ' "pages": {"p": {"units": {"u": {"font_size": "grande"}}}}}',
        '{"schema": "mcp-translate-img/visual-review", "schema_version": "1.0",'
        ' "pages": {"p": {"units": {"u": {"bubble": [[0, 0], [1]]}}}}}',
    ],
)
def test_malformed_visual_review_stops_before_writing(
    rendered: tuple[Path, Path], content: str
) -> None:
    _work, out = rendered
    (out / "visual-review.json").write_text(content, encoding="utf-8")
    before = snapshot(out)
    with pytest.raises(VisualReviewError):
        rp.render_project(out, options=V9, force=["*"])
    assert snapshot(out) == before, "nada foi alterado"


def test_malformed_or_tampered_render_json_is_detected_and_redone(
    rendered: tuple[Path, Path],
) -> None:
    _work, out = rendered
    docs = sorted((out / "pages").rglob("*.render.json"))
    docs[0].write_text("{ não é json", encoding="utf-8")
    assert validate_render(docs[0])["ok"] is False
    tampered = json.loads(docs[1].read_text(encoding="utf-8"))
    tampered["state"] = "rendered"
    tampered["check"]["changed_outside_authorized"] = 0
    tampered["page"]["path"] = "../../fora.png"
    docs[1].write_text(json.dumps(tampered), encoding="utf-8")
    report = rp.render_project(out, options=V9)
    assert len(report.rendered) == 2 and len(report.reused) == 1
    for doc in docs[:2]:
        assert validate_render(doc)["ok"] is True


def test_oversized_visual_review_is_refused(rendered: tuple[Path, Path]) -> None:
    from mcp_translate_img.render import review

    _work, out = rendered
    (out / "visual-review.json").write_bytes(b" " * (review.MAX_REVIEW_BYTES + 1))
    with pytest.raises(VisualReviewError, match="grande demais"):
        rp.render_project(out, options=V9)


# ------------------------------------------------------------- modelo adulterado


def test_tampered_inpainting_model_is_refused_before_loading(tmp_path: Path) -> None:
    pytest.importorskip("onnxruntime")
    from mcp_translate_img.render.inpaint_models import (
        CATALOG,
        InpaintModelError,
        load_provider,
        model_path,
        prepare_inpaint_model,
    )

    path = model_path("migan", tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\x08\x01" + b"0" * 64)  # "ONNX" falso: nunca deve ser aberto
    with pytest.raises(InpaintModelError, match="SHA-256"):
        load_provider("migan", tmp_path)
    with pytest.raises(InpaintModelError, match="SHA-256"):
        prepare_inpaint_model("migan", tmp_path, offline=True)
    fake = tmp_path / "fake.onnx"
    fake.write_bytes(b"0" * CATALOG["migan"].size)
    path.unlink()
    with pytest.raises(InpaintModelError, match="SHA-256"):
        prepare_inpaint_model("migan", tmp_path, from_file=fake)
    assert not path.exists(), "arquivo adulterado nunca é instalado"


# ------------------------------------------------------------- máscaras e limites


def test_excessive_manual_mask_preserves_the_unit() -> None:
    image, units = make_page((800, 600), [NAH])
    data = png_bytes(image)
    unit = units[0]
    whole = [[0, 0], [799, 0], [799, 599], [0, 599]]
    ov = parse_override(
        unit["id"],
        {"basis": unit_basis(unit, unit["styled_translation"]), "removal_add": [whole]},
        "t",
    )
    raster = raster_mod.raster_from_bytes(data)
    result = render_page(
        raster,
        units,
        page_id="p000000000001",
        options=RenderOptions(V9_PROFILE),
        fonts=FONTS,
        overrides=PageOverrides(sha(data), {unit["id"]: ov}, True),
    )
    outcome = result.outcomes[0]
    assert outcome.state == "preserved"
    assert any("excessive_mask" in r for r in outcome.reasons)
    assert np.array_equal(result.final, raster.pixels), "a página continua igual ao original"


def test_pixel_limit_checked_from_header_without_global_side_effect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = Image.MAX_IMAGE_PIXELS
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(buf, "PNG")
    monkeypatch.setattr(raster_mod, "MAX_RENDER_PIXELS", 5_000)
    with pytest.raises(raster_mod.UnsupportedImageError, match="grande demais"):
        raster_mod.raster_from_bytes(buf.getvalue())
    monkeypatch.undo()
    raster_mod.raster_from_bytes(buf.getvalue())
    assert before == Image.MAX_IMAGE_PIXELS, "o limite global do Pillow não é alterado"


def test_truncated_image_is_a_controlled_error() -> None:
    buf = io.BytesIO()
    Image.new("RGB", (300, 300), "white").save(buf, "PNG")
    with pytest.raises(raster_mod.UnsupportedImageError):
        raster_mod.raster_from_bytes(buf.getvalue()[:200])


# ------------------------------------------------------------- interrupção e retomada


def test_interruption_keeps_finished_pages_and_resumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    run_translation(work, out, make_work(work, 1, 3))
    original = rp._render_entry
    calls = {"n": 0}

    def flaky(*args: Any, **kwargs: Any) -> str:
        calls["n"] += 1
        if calls["n"] == 2:
            raise KeyboardInterrupt
        return original(*args, **kwargs)

    monkeypatch.setattr(rp, "_render_entry", flaky)
    with pytest.raises(KeyboardInterrupt):
        rp.render_project(out, options=V9)
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    assert manifest["render_summary"]["last_run"]["interrupted"] is True
    assert manifest["render_summary"]["states"] == {"rendered": 1}
    with OutputLock(out, timeout=0.2):
        pass  # a trava foi liberada (o arquivo fica; a trava é do sistema operacional)
    monkeypatch.setattr(rp, "_render_entry", original)
    report = rp.render_project(out, options=V9)
    assert len(report.reused) == 1 and len(report.rendered) == 2


# ------------------------------------------------------------- arquivos desconhecidos


def test_unknown_files_are_preserved_and_never_exported(
    rendered: tuple[Path, Path], tmp_path: Path
) -> None:
    _work, out = rendered
    chapter = next(p for p in (out / "chapters").iterdir() if p.is_dir())
    (chapter / "minha-edicao.png").write_bytes(b"do usuario")
    (out / "chapters" / "notas.txt").write_text("minhas notas", encoding="utf-8")
    rp.render_project(out, options=V9, force=["*"])
    assert (chapter / "minha-edicao.png").read_bytes() == b"do usuario"
    assert (out / "chapters" / "notas.txt").read_text(encoding="utf-8") == "minhas notas"
    target = tmp_path / "obra.cbz"
    rp.export_rendered_project(out, target, fmt="cbz", mode="automatic")
    with zipfile.ZipFile(target) as zf:
        names = zf.namelist()
    assert not any("minha-edicao" in n or "notas" in n for n in names)
    assert not any(n.endswith(".json") for n in names)
