"""Regressão da auditoria do PR #4: preservação de resultados e segurança da saída.

Cada teste tira uma "fotografia" (SHA-256 de cada arquivo, sem seguir links)
da saída anterior e de arquivos externos, e confere que nada mudou quando a
nova execução falha, é interrompida ou encontra links.
"""

from __future__ import annotations

import functools
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from mcp_translate_img import analysis, safe_output
from mcp_translate_img.analysis import analyze_batch, analyze_image
from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import (
    AnalysisFailedError,
    InputValidationError,
    OcrUnavailableError,
    OutputLockedError,
    OutputSafetyError,
)
from mcp_translate_img.validation import sha256_file
from tests.test_analysis import FakeDetector, FakeEngine, region, save_png

ADMIN = {safe_output.LOCK_NAME}


def snapshot(root: Path) -> dict[str, str]:
    """``{caminho relativo: sha256 | 'dir' | 'link'}`` sem seguir links."""
    result: dict[str, str] = {}
    if safe_output.path_kind(root) == "missing":
        return result
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in dirnames + filenames:
            path = base / name
            rel = path.relative_to(root).as_posix()
            if rel in ADMIN:
                continue
            kind = safe_output.path_kind(path)
            result[rel] = sha256_file(path) if kind == "file" else kind
    return result


def leftovers(out: Path) -> list[str]:
    return sorted(
        p.name
        for p in out.iterdir()
        if p.name.startswith((safe_output.STAGING_PREFIX, safe_output.BACKUP_PREFIX))
    )


def make_dir_link(link: Path, target: Path) -> None:
    """Symlink de pasta; no Windows sem privilégio, junction."""
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        import _winapi

        _winapi.CreateJunction(str(target), str(link))  # type: ignore[attr-defined]


class FailingEngine(FakeEngine):
    def __init__(self, exc: BaseException) -> None:
        super().__init__({})
        self.exc = exc

    def read(self, image: Image.Image) -> Any:
        raise self.exc


@pytest.fixture
def engine() -> FakeEngine:
    return FakeEngine({(400, 300): [region("r001", 50, 40, "HELLO THERE MY FRIEND")]})


@pytest.fixture
def previous(tmp_path: Path, engine: FakeEngine) -> tuple[Path, Path, dict[str, str]]:
    """Análise anterior com diagnóstico + arquivos do usuário na mesma pasta."""
    img = save_png(tmp_path / "in" / "page.png", (400, 300))
    out = tmp_path / "out"
    analyze_image(img, output=out, engine=engine, detector=FakeDetector(), diagnostics=True)
    (out / "notas-do-usuario.txt").write_text("não apagar", encoding="utf-8")
    (out / "diagnostics" / "minha-anotacao.png").write_bytes(b"do usuario")
    (out / "diagnostics" / "img-12345.png").write_bytes(b"nome parecido, nao e nosso")
    (out / "sub").mkdir()
    (out / "sub" / "analysis.json").write_text("{}", encoding="utf-8")
    return img, out, snapshot(out)


# ------------------------------------------------- preservação do anterior (2.1)


def test_ocr_failure_preserves_previous(previous: tuple[Path, Path, dict[str, str]]) -> None:
    img, out, before = previous
    with pytest.raises(AnalysisFailedError, match="preservado"):
        analyze_image(
            img,
            output=out,
            engine=FailingEngine(RuntimeError("OCR quebrou")),
            detector=FakeDetector(),
            diagnostics=True,
            overwrite=True,
        )
    assert snapshot(out) == before
    assert leftovers(out) == []


def test_config_error_preserves_previous(previous: tuple[Path, Path, dict[str, str]]) -> None:
    img, out, before = previous
    with pytest.raises(InputValidationError):
        analyze_image(img, output=out, reading_direction="ttb", overwrite=True)
    with pytest.raises(InputValidationError):
        analyze_image(img, output=out, source_language="klingon!!", overwrite=True)
    assert snapshot(out) == before


def test_missing_models_preserve_previous(
    previous: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    img, out, before = previous
    with pytest.raises(OcrUnavailableError):
        analyze_image(
            img,
            output=out,
            config=AppConfig(models_dir=tmp_path / "sem-modelos"),
            overwrite=True,
        )
    assert snapshot(out) == before


def test_interrupt_during_ocr_preserves_previous(
    previous: tuple[Path, Path, dict[str, str]], engine: FakeEngine
) -> None:
    img, out, before = previous
    with pytest.raises(KeyboardInterrupt):
        analyze_image(
            img,
            output=out,
            engine=FailingEngine(KeyboardInterrupt()),
            detector=FakeDetector(),
            diagnostics=True,
            overwrite=True,
        )
    assert snapshot(out) == before
    assert leftovers(out) == []
    # A trava foi liberada: a próxima execução funciona.
    analyze_image(img, output=out, engine=engine, detector=FakeDetector(), overwrite=True)


def test_success_replaces_only_program_files(
    previous: tuple[Path, Path, dict[str, str]],
) -> None:
    img, out, before = previous
    other = FakeEngine({(400, 300): [region("r001", 50, 40, "SOMETHING ELSE ENTIRELY")]})
    analyze_image(img, output=out, engine=other, detector=FakeDetector(), overwrite=True)
    after = snapshot(out)
    # Arquivos do usuário intactos.
    for rel in (
        "notas-do-usuario.txt",
        "diagnostics/minha-anotacao.png",
        "diagnostics/img-12345.png",
        "sub/analysis.json",
    ):
        assert after[rel] == before[rel]
    # O resultado foi trocado; o diagnóstico antigo saiu (a nova execução não pediu).
    assert after["analysis.json"] != before["analysis.json"]
    assert "diagnostics/img-0001.png" not in after
    data = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
    assert data["images"][0]["groups"][0]["text"] == "SOMETHING ELSE ENTIRELY"
    assert leftovers(out) == []


def test_partial_failure_still_commits(tmp_path: Path, engine: FakeEngine) -> None:
    for name, size in (("01.png", (400, 300)), ("02.png", (600, 300))):
        save_png(tmp_path / "in" / name, size)
    out = tmp_path / "out"
    analyze_batch(tmp_path / "in", output=out, engine=engine, detector=FakeDetector())
    engine.fail = {(600, 300)}
    report = analyze_batch(
        tmp_path / "in", output=out, engine=engine, detector=FakeDetector(), overwrite=True
    )
    assert report.failed == 1 and report.data["summary"]["analyzed"] == 1


# --------------------------------------------- falhas durante a troca (2.1)


@pytest.mark.parametrize(
    ("step", "exc"),
    [
        ("old:analysis.json", OSError("disco cheio")),
        ("new:diagnostics/img-0001.png", PermissionError("arquivo em uso")),
        ("new:analysis.json", KeyboardInterrupt()),
    ],
)
def test_failure_during_commit_rolls_back(
    previous: tuple[Path, Path, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    step: str,
    exc: BaseException,
) -> None:
    img, out, before = previous

    def boom(current: str) -> None:
        if current == step:
            raise exc

    original = safe_output.commit
    monkeypatch.setattr(
        analysis.safe_output, "commit", functools.partial(original, _before_move=boom)
    )
    other = FakeEngine({(400, 300): [region("r001", 50, 40, "NEW RESULT TEXT HERE")]})
    with pytest.raises(type(exc)):
        analyze_image(
            img, output=out, engine=other, detector=FakeDetector(), diagnostics=True, overwrite=True
        )
    assert snapshot(out) == before
    assert leftovers(out) == []


def _crash_mid_commit(
    out: Path, staging: Path, old: list[str], new: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Simula a morte do processo: nenhuma reversão é executada."""

    class ProcessKilled(BaseException):
        pass

    def die(current: str) -> None:
        if current == "new:analysis.json":
            raise ProcessKilled

    monkeypatch.setattr(
        safe_output,
        "_finish_or_rollback",
        lambda *_a: safe_output.RecoveryNote("x", "killed", "processo morto"),
    )
    with pytest.raises(ProcessKilled):
        safe_output.commit(
            out,
            staging,
            old=old,
            new=new,
            primary="analysis.json",
            managed=analysis.is_managed,
            _before_move=die,
        )
    monkeypatch.undo()


def _stage(out: Path, payload: dict[str, Any], diag: bytes | None) -> tuple[Path, list[str]]:
    staging = safe_output.create_staging(out)
    files = ["analysis.json"]
    safe_output.write_new_file(staging / "analysis.json", json.dumps(payload).encode())
    if diag is not None:
        (staging / "diagnostics").mkdir()
        safe_output.write_new_file(staging / "diagnostics" / "img-0001.png", diag)
        files.append("diagnostics/img-0001.png")
    return staging, files


def test_crash_before_primary_is_rolled_back_on_next_run(
    previous: tuple[Path, Path, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _img, out, before = previous
    old = ["analysis.json", "diagnostics/img-0001.png"]
    staging, new = _stage(out, {"schema": analysis.ANALYSIS_SCHEMA, "novo": 1}, b"novo diag")
    _crash_mid_commit(out, staging, old, new, monkeypatch)
    # Estado inconsistente no disco: sem analysis.json, diagnóstico novo no lugar.
    assert not (out / "analysis.json").exists()
    assert leftovers(out)
    notes = safe_output.recover(out, analysis.is_managed)
    assert sorted(n.status for n in notes) == ["removed", "rolled_back"]
    assert snapshot(out) == before


def test_crash_after_primary_is_completed_on_next_run(
    previous: tuple[Path, Path, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    _img, out, _before = previous
    old = ["analysis.json", "diagnostics/img-0001.png"]
    staging, new = _stage(out, {"schema": analysis.ANALYSIS_SCHEMA, "novo": 2}, b"diag 2")
    real_remove = safe_output.safe_remove_tree

    class ProcessKilled(BaseException):
        pass

    def die_on_backup_cleanup(path: Path) -> None:
        if path.name.startswith(safe_output.BACKUP_PREFIX):
            raise ProcessKilled
        real_remove(path)

    monkeypatch.setattr(safe_output, "safe_remove_tree", die_on_backup_cleanup)
    with pytest.raises(ProcessKilled):
        safe_output.commit(
            out, staging, old=old, new=new, primary="analysis.json", managed=analysis.is_managed
        )
    monkeypatch.undo()
    notes = safe_output.recover(out, analysis.is_managed)
    assert sorted(n.status for n in notes) == ["completed", "removed"]
    assert json.loads((out / "analysis.json").read_text())["novo"] == 2
    assert (out / "diagnostics" / "img-0001.png").read_bytes() == b"diag 2"
    assert (out / "notas-do-usuario.txt").read_text(encoding="utf-8") == "não apagar"
    assert leftovers(out) == []


def test_recovery_runs_automatically_before_next_analysis(
    previous: tuple[Path, Path, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    engine: FakeEngine,
) -> None:
    img, out, before = previous
    staging, new = _stage(out, {"schema": analysis.ANALYSIS_SCHEMA}, b"x")
    _crash_mid_commit(out, staging, ["analysis.json", "diagnostics/img-0001.png"], new, monkeypatch)
    # Sem --overwrite: a recuperação restaura a análise anterior, que então bloqueia.
    with pytest.raises(InputValidationError, match="overwrite"):
        analyze_image(img, output=out, engine=engine, detector=FakeDetector())
    assert snapshot(out) == before


# ------------------------------------------------------ segurança da saída (2.2)


def test_diagnostics_link_to_external_dir_refused(tmp_path: Path, engine: FakeEngine) -> None:
    img = save_png(tmp_path / "in" / "page.png", (400, 300))
    external = tmp_path / "externo"
    external.mkdir()
    (external / "img-0001.png").write_bytes(b"arquivo externo")
    out = tmp_path / "out"
    out.mkdir()
    make_dir_link(out / "diagnostics", external)
    ext_before = snapshot(external)
    with pytest.raises(OutputSafetyError, match="link"):
        analyze_image(
            img, output=out, engine=engine, detector=FakeDetector(), diagnostics=True,
            overwrite=True,
        )  # fmt: skip
    assert snapshot(external) == ext_before
    assert not (out / "analysis.json").exists()


def test_analysis_json_symlink_refused(tmp_path: Path, engine: FakeEngine) -> None:
    img = save_png(tmp_path / "in" / "page.png", (400, 300))
    external = tmp_path / "importante.json"
    external.write_text(json.dumps({"schema": analysis.ANALYSIS_SCHEMA}), encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    try:
        (out / "analysis.json").symlink_to(external)
    except OSError:
        pytest.skip("symlink de arquivo indisponível sem privilégio (Windows)")
    before = external.read_bytes()
    with pytest.raises(OutputSafetyError):
        analyze_image(img, output=out, engine=engine, detector=FakeDetector(), overwrite=True)
    assert external.read_bytes() == before


def test_foreign_analysis_json_never_replaced(tmp_path: Path, engine: FakeEngine) -> None:
    img = save_png(tmp_path / "in" / "page.png", (400, 300))
    out = tmp_path / "out"
    out.mkdir()
    (out / "analysis.json").write_text('{"meu": "documento"}', encoding="utf-8")
    with pytest.raises(OutputSafetyError, match="não foi gerado"):
        analyze_image(img, output=out, engine=engine, detector=FakeDetector(), overwrite=True)
    assert (out / "analysis.json").read_text(encoding="utf-8") == '{"meu": "documento"}'


def test_hardlinks_never_modify_external_content(
    previous: tuple[Path, Path, dict[str, str]], tmp_path: Path
) -> None:
    """Hard links no lugar dos arquivos do programa: só a entrada da pasta muda."""
    img, out, _before = previous
    external_json = tmp_path / "copia-externa.json"
    external_json.write_bytes((out / "analysis.json").read_bytes())
    (out / "analysis.json").unlink()
    os.link(external_json, out / "analysis.json")
    (out / "diagnostics" / "img-0001.png").unlink()
    os.link(img, out / "diagnostics" / "img-0001.png")  # hard link para o ORIGINAL
    ext_sha, img_sha = sha256_file(external_json), sha256_file(img)
    other = FakeEngine({(400, 300): [region("r001", 50, 40, "TOTALLY DIFFERENT TEXT")]})
    analyze_image(
        img, output=out, engine=other, detector=FakeDetector(), diagnostics=True, overwrite=True
    )
    assert sha256_file(external_json) == ext_sha
    assert sha256_file(img) == img_sha, "o original nunca é alterado"
    assert sha256_file(out / "analysis.json") != ext_sha


def test_concurrent_run_on_same_output_blocked(
    previous: tuple[Path, Path, dict[str, str]], engine: FakeEngine
) -> None:
    img, out, before = previous
    with safe_output.OutputLock(out), pytest.raises(OutputLockedError):
        analyze_image(img, output=out, engine=engine, detector=FakeDetector(), overwrite=True)
    assert snapshot(out) == before


def test_staging_names_unpredictable_and_planted_link_preserved(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    external = tmp_path / "externo"
    external.mkdir()
    (external / "precioso.txt").write_text("intocável", encoding="utf-8")
    planted = out / (safe_output.STAGING_PREFIX + "plantado")
    make_dir_link(planted, external)
    a, b = safe_output.create_staging(out), safe_output.create_staging(out)
    assert a != b and a.name.startswith(safe_output.STAGING_PREFIX)
    assert len(a.name) > len(safe_output.STAGING_PREFIX) + 4
    notes = {n.name: n.status for n in safe_output.recover(out, analysis.is_managed)}
    # Os preparos reais (com marcador) são removidos; o link plantado é preservado.
    assert notes == {a.name: "removed", b.name: "removed", planted.name: "preserved"}
    assert safe_output.path_kind(planted) == "link"
    assert (external / "precioso.txt").read_text(encoding="utf-8") == "intocável"


def test_safe_remove_tree_does_not_follow_inner_links(tmp_path: Path) -> None:
    tree = tmp_path / "arvore"
    (tree / "sub").mkdir(parents=True)
    (tree / "sub" / "f.txt").write_text("x")
    external = tmp_path / "externo"
    external.mkdir()
    (external / "keep.txt").write_text("keep")
    make_dir_link(tree / "sub" / "atalho", external)
    safe_output.safe_remove_tree(tree)
    assert not tree.exists()
    assert (external / "keep.txt").read_text() == "keep"


def test_commit_refuses_unsafe_relative_paths(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    staging = safe_output.create_staging(out)
    with pytest.raises(OutputSafetyError):
        safe_output.commit(
            out,
            staging,
            old=["../fora.txt"],
            new=["analysis.json"],
            primary="analysis.json",
            managed=analysis.is_managed,
        )
    with pytest.raises(OutputSafetyError):
        safe_output.commit(
            out,
            staging,
            old=[],
            new=["/abs.json"],
            primary="/abs.json",
            managed=analysis.is_managed,
        )


def test_atomic_replace_refuses_link_or_dir_target(tmp_path: Path) -> None:
    external = tmp_path / "externo"
    external.mkdir()
    link = tmp_path / "modelo.onnx"
    make_dir_link(link, external)
    with pytest.raises(OutputSafetyError):
        safe_output.atomic_replace_file(link, lambda out: None)
    (tmp_path / "pasta.onnx").mkdir()
    with pytest.raises(OutputSafetyError):
        safe_output.atomic_replace_file(tmp_path / "pasta.onnx", lambda out: None)
    assert list(external.iterdir()) == []
    assert not list(tmp_path.glob("*.part"))


def test_atomic_replace_failure_keeps_old_and_leaves_no_temp(tmp_path: Path) -> None:
    target = tmp_path / "manifest.json"
    target.write_text("antigo")

    def broken(out: Any) -> None:
        out.write(b"metade")
        raise OSError("falhou no meio")

    with pytest.raises(OSError):
        safe_output.atomic_replace_file(target, broken)
    assert target.read_text() == "antigo"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["manifest.json"]


def test_model_link_in_models_dir_rejected(tmp_path: Path) -> None:
    from mcp_translate_img.ocr import models as m

    model = m.CATALOG["cls_ppocr_mobile_v2"]
    external = tmp_path / "externo"
    external.mkdir()
    make_dir_link(tmp_path / model.filename, external)
    status = m.check_file(model, tmp_path)
    assert not status.ok and "link" in (status.problem or "")


def test_rollback_keeps_old_file_identical_to_new(tmp_path: Path) -> None:
    """Regressão: arquivo novo com o mesmo SHA do antigo ainda não movido
    não pode ser apagado pela reversão (bug encontrado nestes testes)."""
    out = tmp_path / "out"
    (out / "diagnostics").mkdir(parents=True)
    (out / "analysis.json").write_text("antigo")
    (out / "diagnostics" / "img-0001.png").write_bytes(b"identico")
    staging = safe_output.create_staging(out)
    safe_output.write_new_file(staging / "analysis.json", b"novo")
    (staging / "diagnostics").mkdir()
    safe_output.write_new_file(staging / "diagnostics" / "img-0001.png", b"identico")

    def fail_first(step: str) -> None:
        raise OSError(f"falha em {step}")

    with pytest.raises(OSError):
        safe_output.commit(
            out,
            staging,
            old=["analysis.json", "diagnostics/img-0001.png"],
            new=["analysis.json", "diagnostics/img-0001.png"],
            primary="analysis.json",
            managed=analysis.is_managed,
            _before_move=fail_first,
        )
    assert (out / "analysis.json").read_text() == "antigo"
    assert (out / "diagnostics" / "img-0001.png").read_bytes() == b"identico"


def test_review_files_get_a_backup_before_each_write(tmp_path: Path) -> None:
    from mcp_translate_img.render.document import write_file
    from mcp_translate_img.safe_output import BACKUP_DIR, keep_backup

    write_file(tmp_path, "visual-review.json", b"v1")
    assert not (tmp_path / BACKUP_DIR).exists(), "primeira gravação: nada a guardar"
    write_file(tmp_path, "visual-review.json", b"v2")
    write_file(tmp_path, "outro.json", b"x")
    write_file(tmp_path, "outro.json", b"y")
    copies = sorted((tmp_path / BACKUP_DIR).iterdir())
    assert [c.read_bytes() for c in copies] == [b"v1"], "só os arquivos de decisões"
    for i in range(5):
        (tmp_path / "review.json").write_bytes(str(i).encode())
        keep_backup(tmp_path / "review.json", keep=3)
    kept = sorted((tmp_path / BACKUP_DIR).glob("review-*.json"))
    assert len(kept) == 3 and {k.read_bytes() for k in kept} <= {b"1", b"2", b"3", b"4"}
    assert b"4" in {k.read_bytes() for k in kept}, "a cópia mais nova fica"
