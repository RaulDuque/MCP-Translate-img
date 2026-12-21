"""Checkpoint 003-A: recuperação conservadora da saída transacional.

Princípio testado: em qualquer situação ambígua, os dados são preservados e
a recuperação manual é exigida; nada cuja propriedade ou integridade não
possa ser comprovada é removido.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img import analysis, safe_output
from mcp_translate_img.analysis import analyze_image, is_managed
from mcp_translate_img.errors import OutputRecoveryError
from tests.test_analysis import FakeDetector, FakeEngine, region, save_png
from tests.test_safe_output import make_dir_link, snapshot

OLD = ["analysis.json", "diagnostics/img-0001.png"]


class Killed(BaseException):
    """Simula a morte do processo (não é capturada por ``except Exception``)."""


@pytest.fixture
def out(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    (out / "diagnostics").mkdir(parents=True)
    old_json = {"schema": analysis.ANALYSIS_SCHEMA, "versao": "antiga"}
    (out / "analysis.json").write_text(json.dumps(old_json), encoding="utf-8")
    (out / "diagnostics" / "img-0001.png").write_bytes(b"diagnostico antigo")
    (out / "notas-do-usuario.txt").write_text("não apagar", encoding="utf-8")
    return out


def stage_new(out: Path) -> tuple[Path, list[str]]:
    staging = safe_output.create_staging(out)
    payload = {"schema": analysis.ANALYSIS_SCHEMA, "versao": "nova"}
    safe_output.write_new_file(staging / "analysis.json", json.dumps(payload).encode())
    (staging / "diagnostics").mkdir()
    safe_output.write_new_file(staging / "diagnostics" / "img-0001.png", b"diagnostico novo")
    return staging, OLD


def crash(out: Path, monkeypatch: pytest.MonkeyPatch, at: str = "new:analysis.json") -> Path:
    """Interrompe ``commit`` no passo ``at`` sem nenhuma reversão (processo morto)."""
    staging, new = stage_new(out)

    def die(step: str) -> None:
        if step == at:
            raise Killed

    with monkeypatch.context() as m:
        m.setattr(
            safe_output,
            "_finish_or_rollback",
            lambda *_a: safe_output.RecoveryNote("x", "killed", "morto"),
        )
        with pytest.raises(Killed):
            safe_output.commit(
                out, staging, old=OLD, new=new, primary="analysis.json",
                managed=is_managed, _before_move=die,
            )  # fmt: skip
    # O preparo abandonado tem marcador válido e é removido pela recuperação
    # (testado em test_safe_output); aqui ele é descartado para isolar o backup.
    safe_output.safe_remove_tree(staging)
    backups = [p for p in out.iterdir() if p.name.startswith(safe_output.BACKUP_PREFIX)]
    assert len(backups) == 1
    return backups[0]


def recover(out: Path) -> dict[str, safe_output.RecoveryNote]:
    return {n.name: n for n in safe_output.recover(out, is_managed)}


def backup_note(out: Path, backup: Path) -> safe_output.RecoveryNote:
    return recover(out)[backup.name]


# --------------------------------------------- 1. pastas com prefixo reservado


@pytest.mark.parametrize("prefix", [safe_output.STAGING_PREFIX, safe_output.BACKUP_PREFIX])
def test_user_dir_with_reserved_prefix_is_preserved(out: Path, prefix: str) -> None:
    user_dir = out / (prefix + "minha-pasta")
    (user_dir / "sub").mkdir(parents=True)
    (user_dir / "analysis.json").write_text("meu arquivo", encoding="utf-8")
    (user_dir / "sub" / "foto.png").write_bytes(b"pessoal")
    before = snapshot(out)
    notes = recover(out)
    assert notes[user_dir.name].status == "preserved"
    assert not notes[user_dir.name].blocking
    assert snapshot(out) == before


@pytest.mark.parametrize(
    "marker",
    [
        {"schema": "outro", "version": 1, "kind": "staging", "token": "0" * 32},
        {"schema": safe_output.WORKDIR_SCHEMA, "version": 1, "kind": "backup", "token": "0" * 32},
        {"schema": safe_output.WORKDIR_SCHEMA, "version": 1, "kind": "staging", "name": "x"},
        "não é json",
    ],
)
def test_forged_or_wrong_marker_is_preserved(out: Path, marker: Any) -> None:
    """Marcador de outro tipo, com nome divergente, sem token ou ilegível: preserva."""
    user_dir = out / (safe_output.STAGING_PREFIX + "parecida")
    user_dir.mkdir()
    body = marker if isinstance(marker, str) else json.dumps({"name": user_dir.name, **marker})
    (user_dir / safe_output.MARKER_NAME).write_text(body, encoding="utf-8")
    (user_dir / "analysis.json").write_text("dados", encoding="utf-8")
    before = snapshot(out)
    assert recover(out)[user_dir.name].status == "preserved"
    assert snapshot(out) == before


def test_staging_with_unexpected_content_is_preserved(out: Path) -> None:
    staging = safe_output.create_staging(out)
    (staging / "relatorio-do-usuario.docx").write_bytes(b"importante")
    before = snapshot(out)
    assert recover(out)[staging.name].status == "preserved"
    assert snapshot(out) == before


def test_analysis_runs_and_leaves_user_lookalike_dirs_untouched(tmp_path: Path) -> None:
    img = save_png(tmp_path / "in" / "p.png", (400, 300))
    out = tmp_path / "out"
    out.mkdir()
    for prefix in (safe_output.STAGING_PREFIX, safe_output.BACKUP_PREFIX):
        d = out / (prefix + "do-usuario")
        d.mkdir()
        (d / "f.txt").write_text("x")
    before = snapshot(out)
    engine = FakeEngine({(400, 300): [region("r001", 10, 10, "HELLO THERE FRIEND")]})
    analyze_image(img, output=out, engine=engine, detector=FakeDetector())
    after = snapshot(out)
    assert {k: v for k, v in after.items() if k in before} == before


# ------------------------------------------------- 2. diário ausente/inválido


def test_missing_journal_with_old_files_is_preserved_and_blocks(
    out: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    backup = crash(out, monkeypatch)
    (backup / safe_output.JOURNAL_NAME).unlink()
    before = snapshot(out)
    note = backup_note(out, backup)
    assert note.status == "manual" and note.blocking
    assert "diário ausente" in note.message and "NADA foi apagado" in note.message
    assert snapshot(out) == before
    assert (backup / "analysis.json").exists(), "arquivo anterior continua no backup"
    with pytest.raises(OutputRecoveryError, match="recuperação manual"):
        safe_output.raise_if_blocked(safe_output.recover(out, is_managed))
    # A análise seguinte é bloqueada até a conferência manual, sem alterar nada.
    img = save_png(tmp_path / "in" / "p.png", (400, 300))
    with pytest.raises(OutputRecoveryError):
        analyze_image(img, output=out, engine=FakeEngine({}), overwrite=True)
    assert snapshot(out) == before


def test_missing_journal_without_data_is_discarded(
    out: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Morte antes de qualquer movimentação: backup só com metadados pode sair."""
    before = snapshot(out)
    backup = crash(out, monkeypatch, at="old:analysis.json")
    (backup / safe_output.JOURNAL_NAME).unlink()
    notes = recover(out)
    assert notes[backup.name].status == "discarded"
    after = snapshot(out)
    assert {k: v for k, v in after.items() if not k.startswith(".mcp")} == {
        k: v for k, v in before.items() if not k.startswith(".mcp")
    }


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda j: b"\x00\xff lixo {", "corrompido"),
        (lambda j: json.dumps({**j, "schema": "outro"}).encode(), "esquema"),
        (lambda j: json.dumps({**j, "version": 99}).encode(), "esquema"),
        (lambda j: json.dumps({**j, "token": "f" * 32}).encode(), "token"),
        (lambda j: json.dumps({**j, "old": [1, 2]}).encode(), "tipo inválido"),
        (lambda j: json.dumps({**j, "old": {"../fora.txt": "0" * 64}}).encode(), "inválido"),
        (
            lambda j: json.dumps({**j, "old": {"notas-do-usuario.txt": "0" * 64}}).encode(),
            "fora da área administrada",
        ),
        (lambda j: json.dumps({**j, "new": {"analysis.json": "xyz"}}).encode(), "SHA-256"),
        (
            lambda j: json.dumps({**j, "primary": "diagnostics/img-0001.png", "new": {}}).encode(),
            "principal",
        ),
    ],
)
def test_invalid_journal_with_old_files_is_preserved(
    out: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutate: Callable[[dict[str, Any]], bytes],
    reason: str,
) -> None:
    backup = crash(out, monkeypatch)
    journal_path = backup / safe_output.JOURNAL_NAME
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    journal_path.write_bytes(mutate(journal))
    before = snapshot(out)
    note = backup_note(out, backup)
    assert note.status == "manual" and note.blocking
    assert reason in note.message
    assert snapshot(out) == before


def test_backup_with_unlisted_file_is_preserved(out: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backup = crash(out, monkeypatch)
    (backup / "intruso.txt").write_text("?")
    before = snapshot(out)
    note = backup_note(out, backup)
    assert note.status == "manual" and "não descritos" in note.message
    assert snapshot(out) == before


def test_backup_with_tampered_old_file_is_preserved(
    out: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = crash(out, monkeypatch)
    (backup / "analysis.json").write_text("alterado", encoding="utf-8")
    before = snapshot(out)
    note = backup_note(out, backup)
    assert note.status == "manual" and "não confere" in note.message
    assert snapshot(out) == before


# -------------------------------------------------- caminhos intermediários


def test_intermediate_link_in_output_is_refused(
    out: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    backup = crash(out, monkeypatch)
    external = tmp_path / "externo"
    shutil.move(str(out / "diagnostics"), str(external))
    make_dir_link(out / "diagnostics", external)
    ext_before = snapshot(external)
    before = snapshot(out)
    note = backup_note(out, backup)
    assert note.status == "manual" and note.blocking
    assert snapshot(external) == ext_before, "nada fora da área administrada mudou"
    assert snapshot(out) == before


def test_intermediate_link_inside_backup_is_refused(
    out: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    backup = crash(out, monkeypatch)
    external = tmp_path / "externo2"
    shutil.move(str(backup / "diagnostics"), str(external))
    make_dir_link(backup / "diagnostics", external)
    ext_before = snapshot(external)
    note = backup_note(out, backup)
    assert note.status == "manual" and "links" in note.message
    assert snapshot(external) == ext_before
    assert safe_output.path_kind(backup) == "dir"


# ----------------------------------------------- 3. conflitos na restauração


@pytest.mark.parametrize("occupied", ["analysis.json", "diagnostics/img-0001.png"])
def test_occupied_destination_keeps_backup_and_user_file(
    out: Path, monkeypatch: pytest.MonkeyPatch, occupied: str
) -> None:
    backup = crash(out, monkeypatch)
    target = out / occupied
    if target.exists():
        target.unlink()  # remove o novo que já tinha sido colocado
    target.write_bytes(b"arquivo desconhecido do usuario")
    note = backup_note(out, backup)
    assert note.status == "manual" and note.blocking
    assert "destino ocupado" in note.message and occupied in note.message
    assert target.read_bytes() == b"arquivo desconhecido do usuario", "não sobrescrito"
    assert (backup / occupied).exists(), "o antigo continua preservado no backup"
    # Depois que o usuário libera o caminho, a recuperação conclui e verifica.
    target.unlink()
    notes = recover(out)
    assert notes[backup.name].status == "rolled_back"
    assert json.loads((out / "analysis.json").read_text())["versao"] == "antiga"
    assert (out / "diagnostics" / "img-0001.png").read_bytes() == b"diagnostico antigo"
    assert safe_output.path_kind(backup) == "missing"


def test_completed_swap_with_diverging_new_file_keeps_backup(
    out: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    staging, new = stage_new(out)
    real = safe_output.safe_remove_tree

    def die_on_backup(path: Path) -> None:
        if path.name.startswith(safe_output.BACKUP_PREFIX):
            raise Killed
        real(path)

    monkeypatch.setattr(safe_output, "safe_remove_tree", die_on_backup)
    with pytest.raises(Killed):
        safe_output.commit(
            out, staging, old=OLD, new=new, primary="analysis.json", managed=is_managed
        )
    monkeypatch.undo()
    backup = next(p for p in out.iterdir() if p.name.startswith(safe_output.BACKUP_PREFIX))
    (out / "diagnostics" / "img-0001.png").write_bytes(b"editado depois")
    note = backup_note(out, backup)
    assert note.status == "manual" and "divergem" in note.message
    assert (backup / "analysis.json").exists()


# --------------------------------------------- recuperação interrompida


@pytest.mark.parametrize("interruption", [OSError("disco"), Killed()])
def test_recovery_interrupted_again_then_completes(
    out: Path, monkeypatch: pytest.MonkeyPatch, interruption: BaseException
) -> None:
    before = snapshot(out)
    backup = crash(out, monkeypatch)
    calls = {"n": 0}
    real_move = safe_output._move

    def flaky_move(src: Path, dst: Path) -> None:
        calls["n"] += 1
        if calls["n"] == 2:  # restaura o primeiro antigo, falha no segundo
            raise interruption
        real_move(src, dst)

    with monkeypatch.context() as m:
        m.setattr(safe_output, "_move", flaky_move)
        if isinstance(interruption, Exception):
            assert backup_note(out, backup).status == "manual"
        else:
            with pytest.raises(Killed):
                safe_output.recover(out, is_managed)
    assert safe_output.path_kind(backup) == "dir", "backup preservado após a interrupção"
    notes = recover(out)
    assert notes[backup.name].status == "rolled_back"
    after = snapshot(out)
    assert {k: v for k, v in after.items() if not k.startswith(".mcp")} == {
        k: v for k, v in before.items() if not k.startswith(".mcp")
    }


# ------------------------------------------------------- 4. durabilidade


def test_journal_is_fsynced_before_any_move(out: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    real_fsync = os.fsync

    def spy_fsync(fd: int) -> None:
        events.append("fsync")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", spy_fsync)
    staging, new = stage_new(out)
    events.clear()
    safe_output.commit(
        out, staging, old=OLD, new=new, primary="analysis.json", managed=is_managed,
        _before_move=lambda step: events.append(f"move {step}"),
    )  # fmt: skip
    first_move = next(i for i, e in enumerate(events) if e.startswith("move"))
    # marcador do backup + diário (arquivos) sincronizados antes de mover.
    assert events[:first_move].count("fsync") >= 2
    assert json.loads((out / "analysis.json").read_text())["versao"] == "nova"
