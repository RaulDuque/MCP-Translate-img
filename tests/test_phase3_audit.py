"""Checkpoint 003-C: regressões da auditoria final da Fase 3.

Concorrência (processos reais), segurança da memória SQLite, revisão
estrutural e geometria, integridade na retomada, glossários e licenças.
OCR falso e provedor simulado: nada aqui mede qualidade de tradução.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import textwrap
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import OutputLockedError, TranslationInputError
from mcp_translate_img.translation import MockTranslationProvider
from mcp_translate_img.translation import packages as pk
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.engine import TranslationSettings, translate_units
from mcp_translate_img.translation.glossary import (
    Glossary,
    load_glossary_file,
    merge_layers,
    parse_glossary,
)
from mcp_translate_img.translation.memory import TranslationMemory
from mcp_translate_img.translation.review import (
    REVIEW_FILE,
    apply_structure,
    load_review,
    unit_fingerprint,
)
from tests.test_analysis import FakeDetector
from tests.test_cli import run_cli
from tests.test_safe_output import snapshot
from tests.test_translation_core import units_of
from tests.test_translation_workflow import engine, rerun, src_unit, units
from tests.test_translation_workflow import project as project

ROOT = Path(__file__).parents[1]


def run_py(code: str, *args: str) -> subprocess.Popen[str]:
    """Processo Python real (mesmo interpretador), com acesso ao pacote ``tests``."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("MCP_TRANSLATE_IMG_")}
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(code), *args],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )


def finish(procs: Sequence[subprocess.Popen[str]]) -> list[tuple[int, str, str]]:
    out = []
    for proc in procs:
        stdout, stderr = proc.communicate(timeout=120)
        out.append((proc.returncode, stdout, stderr))
    return out


def page_entry(out: Path, page: str = "Cap-1/1.png") -> dict[str, Any]:
    manifest = json.loads((out / pj.PROJECT_FILE).read_text(encoding="utf-8"))
    return dict(manifest["pages"][pj.page_id_for(page)])


def page_json(out: Path, page: str = "Cap-1/1.png") -> dict[str, Any]:
    return dict(json.loads((out / f"pages/{page}.translation.json").read_text(encoding="utf-8")))


def write_review(out: Path, data: dict[str, Any]) -> None:
    payload = {"schema": "mcp-translate-img/review", "version": 1, "units": {}, "pages": {}}
    payload.update(data)
    (out / REVIEW_FILE).write_text(json.dumps(payload), encoding="utf-8")


def dir_link(link: Path, target: Path) -> None:
    """Junction no Windows (sem privilégio), symlink no POSIX."""
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, capture_output=True)  # fmt: skip
    else:
        link.symlink_to(target, target_is_directory=True)


# =================================================================== 1. concorrência


def test_state_is_loaded_after_lock(project: tuple[Path, Path], monkeypatch: Any) -> None:
    """Outra execução muda o projeto entre o início e a trava: a mudança não se perde."""
    work, out = project
    uid = units(out)[0]["id"]
    real_lock = pj.OutputLock
    calls: list[str] = []

    class RacingLock(real_lock):  # type: ignore[misc, valid-type]
        def __enter__(self) -> Any:
            if not calls:
                calls.append("race")
                # Outro processo grava uma aprovação imediatamente antes desta trava.
                done = run_cli("review", "set", str(out), uid, "--translation", "Olá!",
                               "--approve")  # fmt: skip
                assert done.returncode == 0, done.stderr
            return super().__enter__()

    monkeypatch.setattr(pj, "OutputLock", RacingLock)
    history_before = len(json.loads((out / pj.PROJECT_FILE).read_text("utf-8"))["history"])
    rerun(work, out)
    approved = next(u for u in units(out) if u["id"] == uid)
    assert approved["status"] == "approved" and approved["final_translation"] == "Olá!"
    manifest = json.loads((out / pj.PROJECT_FILE).read_text("utf-8"))
    assert len(manifest["history"]) == history_before + 1, "histórico anterior preservado"


def test_concurrent_review_processes_lose_no_update(project: tuple[Path, Path]) -> None:
    _work, out = project
    all_ids = [u["id"] for p in ("Cap-1/1.png", "Cap-1/2.png") for u in units(out, p)]
    code = """
        import sys
        from mcp_translate_img.cli import main
        sys.exit(main(["review", "set", sys.argv[1], sys.argv[2], "--note", sys.argv[3]]))
    """
    procs = [run_py(code, str(out), uid, f"nota {i}") for i, uid in enumerate(all_ids)]
    results = finish(procs)
    assert all(code == 0 for code, _o, _e in results), results
    review = load_review(out / REVIEW_FILE)
    assert {k: v["note"] for k, v in review.units.items()} == {
        uid: f"nota {i}" for i, uid in enumerate(all_ids)
    }


def test_review_waits_for_running_process_and_run_is_refused(project: tuple[Path, Path]) -> None:
    work, out = project
    holder = run_py(
        """
        import sys, time
        from pathlib import Path
        from mcp_translate_img.safe_output import OutputLock
        with OutputLock(Path(sys.argv[1])):
            print("locked", flush=True)
            time.sleep(2.5)
        """,
        str(out),
    )
    assert holder.stdout is not None and holder.stdout.readline().strip() == "locked"
    # Outra execução do projeto é recusada (sem espera) enquanto a pasta está em uso...
    with pytest.raises(OutputLockedError):
        rerun(work, out)
    # ...e a revisão espera a trava em vez de gravar por cima.
    uid = units(out)[0]["id"]
    review = run_cli("review", "flag", str(out), uid)
    assert review.returncode == 0, review.stderr
    finish([holder])
    assert load_review(out / REVIEW_FILE).units[uid]["needs_review"] is True


def test_concurrent_project_runs_keep_manifest_consistent(project: tuple[Path, Path]) -> None:
    work, out = project
    code = """
        import sys
        from pathlib import Path
        from mcp_translate_img.errors import OutputLockedError
        from tests.test_translation_workflow import rerun
        try:
            rerun(Path(sys.argv[1]), Path(sys.argv[2]), force=("*",))
        except OutputLockedError:
            sys.exit(3)
    """
    history = len(json.loads((out / pj.PROJECT_FILE).read_text("utf-8"))["history"])
    results = finish([run_py(code, str(work), str(out)) for _ in range(3)])
    codes = [c for c, _o, _e in results]
    assert set(codes) <= {0, 3} and 0 in codes, results
    manifest = pj.load_manifest(out)
    assert manifest is not None
    assert len(manifest["history"]) == history + codes.count(0), "nenhuma execução perdida"
    for page in ("Cap-1/1.png", "Cap-1/2.png"):
        entry = manifest["pages"][pj.page_id_for(page)]
        assert entry["state"] == "needs_review"
        assert pj._verified_translation(
            out / f"pages/{page}.translation.json", entry, pj.page_id_for(page), page
        )


def test_dry_run_stays_read_only(project: tuple[Path, Path], tmp_path: Path) -> None:
    work, out = project
    before = snapshot(out)
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en")
    report = pj.run_project(work, out, opts, dry_run=True)
    assert report.dry_run and len(report.plan) == 2
    assert snapshot(out) == before
    fresh = tmp_path / "novo"
    pj.run_project(work, fresh, opts, dry_run=True)
    assert not fresh.exists()


# ============================================================== 2. memória SQLite


def test_memory_refuses_hard_link_and_keeps_external_file(tmp_path: Path) -> None:
    external = tmp_path / "externo.sqlite"
    with TranslationMemory(external) as tm:
        tm.record(source_text="a", translation="b", source="en", target="pt-BR", status="machine")
    before = external.read_bytes()
    os.link(external, tmp_path / "projeto.sqlite")
    with pytest.raises(TranslationInputError, match="hard link"):
        TranslationMemory(tmp_path / "projeto.sqlite")
    assert external.read_bytes() == before


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
def test_memory_refuses_linked_auxiliary_files(tmp_path: Path, suffix: str) -> None:
    victim = tmp_path / "vitima.txt"
    victim.write_text("não alterar", encoding="utf-8")
    os.link(victim, tmp_path / f"tm.sqlite{suffix}")
    with pytest.raises(TranslationInputError, match="auxiliar"):
        TranslationMemory(tmp_path / "tm.sqlite")
    assert victim.read_text(encoding="utf-8") == "não alterar"
    assert not (tmp_path / "tm.sqlite").exists()


def test_memory_refuses_directory_link_in_project(tmp_path: Path) -> None:
    root = tmp_path / "projeto"
    root.mkdir()
    outside = tmp_path / "fora"
    outside.mkdir()
    dir_link(root / "sub", outside)
    with pytest.raises(TranslationInputError, match="links recusados"):
        TranslationMemory(root / "sub" / "tm.sqlite", root=root)
    with pytest.raises(TranslationInputError, match="fora do projeto"):
        TranslationMemory(tmp_path / "tm.sqlite", root=root)
    assert list(outside.iterdir()) == []


def test_memory_refuses_symlinked_file(tmp_path: Path) -> None:
    target = tmp_path / "alvo.sqlite"
    TranslationMemory(target).close()
    link = tmp_path / "link.sqlite"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlink indisponível sem privilégio (Windows)")
    with pytest.raises(TranslationInputError, match="links recusados"):
        TranslationMemory(link)


def test_memory_refuses_foreign_or_tampered_databases(tmp_path: Path) -> None:
    text = tmp_path / "texto.sqlite"
    text.write_text("isto não é um banco", encoding="utf-8")
    with pytest.raises(TranslationInputError, match="não é um banco SQLite"):
        TranslationMemory(text)
    assert text.read_text(encoding="utf-8") == "isto não é um banco"
    rigged = tmp_path / "gatilho.sqlite"
    TranslationMemory(rigged).close()
    db = sqlite3.connect(rigged)
    db.execute("CREATE TABLE log (x TEXT)")
    db.execute("CREATE TRIGGER t AFTER INSERT ON entries BEGIN INSERT INTO log VALUES (1); END")
    db.commit()
    db.close()
    with pytest.raises(TranslationInputError, match="objetos inesperados"):
        TranslationMemory(rigged)


def test_memory_never_uses_wal(tmp_path: Path) -> None:
    path = tmp_path / "tm.sqlite"
    TranslationMemory(path).close()
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    db.close()
    with TranslationMemory(path) as tm:
        tm.record(source_text="a", translation="b", source="en", target="pt-BR", status="machine")
        assert tm._db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert not (tmp_path / "tm.sqlite-wal").exists()


def test_memory_import_is_validated_and_atomic(tmp_path: Path) -> None:
    header = json.dumps({"schema": "mcp-translate-img/memory", "version": 1})
    good = {"source_text": "Run!", "translation": "Corra!", "source_lang": "en",
            "target_lang": "pt-BR", "status": "approved"}  # fmt: skip
    cases = {
        "json": "{quebrado",
        "type": json.dumps({**good, "translation": 5}),
        "status": json.dumps({**good, "status": "oficial"}),
        "lang": json.dumps({**good, "source_lang": "!!"}),
        "long": json.dumps({**good, "translation": "x" * 5000}),
        "list": "[1, 2]",
    }
    for name, bad in cases.items():
        path = tmp_path / f"{name}.jsonl"
        path.write_text("\n".join([header, json.dumps(good), bad]) + "\n", encoding="utf-8")
        with TranslationMemory(tmp_path / f"{name}.sqlite") as tm:
            with pytest.raises(TranslationInputError, match="nada foi importado"):
                tm.import_jsonl(path)
            assert tm.stats() == {"approved": 0, "reviewed": 0, "machine": 0}, name
    huge = tmp_path / "linha.jsonl"
    huge.write_text(header + "\n" + "x" * 70_000 + "\n", encoding="utf-8")
    with TranslationMemory(tmp_path / "huge.sqlite") as tm, pytest.raises(TranslationInputError):
        tm.import_jsonl(huge)


def test_memory_aux_file_vanishing_during_check_is_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Corrida vista no CI: o ``-journal`` de outro processo some entre a checagem e o lstat."""
    from mcp_translate_img.translation import memory as mem

    db = tmp_path / "m.sqlite"
    TranslationMemory(db).close()
    journal = db.with_name(db.name + "-journal")
    journal.write_bytes(b"")
    real_lstat = os.lstat
    calls: dict[Path, int] = {}

    def second_call_fails(target: Path) -> Any:
        """A 1ª consulta (``path_kind``) vê o arquivo; a 2ª (``lstat`` do check) não."""

        def fake(path: Any, *args: Any, **kwargs: Any) -> os.stat_result:
            if Path(path) == target:
                calls[target] = calls.get(target, 0) + 1
                if calls[target] >= 2:
                    raise FileNotFoundError(2, "sumiu", str(path))
            return real_lstat(path, *args, **kwargs)

        return fake

    monkeypatch.setattr(mem.os, "lstat", second_call_fails(journal))
    assert mem._check_db_file(journal, auxiliary=True) is None
    assert calls[journal] >= 2, "o lstat do check foi exercitado"
    main = db.with_name("x.sqlite")
    main.write_bytes(b"")
    monkeypatch.setattr(mem.os, "lstat", second_call_fails(main))
    with pytest.raises(TranslationInputError, match="sumiu"):
        mem._check_db_file(main)


def test_memory_concurrent_processes(tmp_path: Path) -> None:
    db = tmp_path / "compartilhada.sqlite"
    TranslationMemory(db).close()
    code = """
        import sys
        from pathlib import Path
        from mcp_translate_img.translation.memory import TranslationMemory
        with TranslationMemory(Path(sys.argv[1])) as tm:
            for i in range(40):
                tm.record(source_text=f"t{i}", translation=f"x{i}", source="en",
                          target="pt-BR", status="machine", unit_id=f"{sys.argv[2]}/{i}")
    """
    results = finish([run_py(code, str(db), f"p{n}") for n in range(4)])
    assert all(c == 0 for c, _o, _e in results), results
    with TranslationMemory(db) as tm:
        assert tm.stats()["machine"] == 160


def test_project_refuses_hard_linked_external_memory(project: tuple[Path, Path]) -> None:
    work, out = project
    external = out.parent / "fora.sqlite"
    TranslationMemory(external).close()
    before = external.read_bytes()
    os.link(external, out.parent / "atalho.sqlite")
    with pytest.raises(TranslationInputError, match="hard link"):
        rerun(work, out, memory_path=out.parent / "atalho.sqlite")
    assert external.read_bytes() == before


# =========================================================== 3. revisão estrutural


def _units() -> list[Any]:
    return [src_unit("g001", ("r1",), "Hello", 0, 0), src_unit("g002", ("r2",), "there", 60, 1),
            src_unit("g003", ("r3", "r4"), "A B", 120, 2)]  # fmt: skip


@pytest.mark.parametrize(
    ("page", "kind", "flagged"),
    [
        ({"merge": [["g001", "g404"]]}, "unknown_group", "g001"),
        ({"merge": [["g001", "g001"]]}, "invalid_merge", "g001"),
        ({"merge": [["g001", "g002"], ["g002", "g003"]]}, "invalid_merge", "g003"),
        ({"split": {"g404": [["r1"], ["r2"]]}}, "unknown_group", None),
        ({"split": {"g003": [["r3"], ["r9"]]}}, "unknown_region", "g003"),
        ({"split": {"g003": [["r3", "r4"], ["r4"]]}}, "duplicate_region", "g003"),
        ({"split": {"g003": [["r3", "r4"], []]}}, "empty_part", "g003"),
        ({"split": {"g003": [["r3"], ["r3"]]}}, "missing_region", "g003"),
        ({"order": ["g002", "g002", "g001"]}, "duplicate_order", "g002"),
        ({"order": ["g002", "g404"]}, "unknown_group", "g002"),
    ],
)
def test_invalid_structural_corrections_are_reported(
    page: dict[str, Any], kind: str, flagged: str | None
) -> None:
    result = apply_structure(_units(), page, page_size=(400, 300))
    assert kind in {i.kind for i in result.issues}
    if flagged:
        assert flagged in result.flags, "unidade afetada fica em revisão"
    regions = sorted(r for u in result.units for r in u.region_ids)
    assert regions == ["r1", "r2", "r3", "r4"], "nenhuma região perdida ou duplicada"


def test_stale_structural_correction_after_reanalysis() -> None:
    units_ = _units()
    basis = {"g003": unit_fingerprint(units_[2])}
    ok = apply_structure(units_, {"split": {"g003": [["r3"], ["r4"]]}, "basis": basis})
    assert not ok.issues and {u.group_id for u in ok.units} >= {"g003.1", "g003.2"}
    moved = [*units_[:2], src_unit("g003", ("r3", "r4"), "A B", 140, 2)]  # geometria mudou
    stale = apply_structure(moved, {"split": {"g003": [["r3"], ["r4"]]}, "basis": basis})
    assert [i.kind for i in stale.issues] == ["stale"] and "g003" in stale.flags
    assert "g003" in {u.group_id for u in stale.units}


def test_invalid_geometry_is_never_render_ready() -> None:
    units_ = _units()
    result = apply_structure(units_, {}, page_size=(150, 300))  # g003 sai da página
    assert result.invalid_geometry == {"g003"}
    settings = TranslationSettings(target_language="pt-BR", source_language="en")
    done = translate_units(result.units, MockTranslationProvider(), settings)
    marked = [
        r.with_review(*result.flags.get(r.unit.group_id, ()),
                      geometry=result.flags.get(r.unit.group_id, ()))
        if r.unit.group_id in result.invalid_geometry else r
        for r in done
    ]  # fmt: skip
    g003 = next(r for r in marked if r.unit.group_id == "g003")
    assert not g003.geometry_valid and not g003.render_ready
    assert g003.to_dict()["render_ready"] is False


def test_invalid_review_in_project_is_preserved_and_flagged(project: tuple[Path, Path]) -> None:
    work, out = project
    page_id = pj.page_id_for("Cap-1/1.png")
    write_review(out, {"pages": {page_id: {"merge": [["g001", "g404"]],
                                           "order": ["g002", "g002"]}}})  # fmt: skip
    before = (out / REVIEW_FILE).read_bytes()
    rerun(work, out)
    data = page_json(out)
    kinds = sorted(i["kind"] for i in data["structure_issues"])
    assert kinds == ["duplicate_order", "unknown_group"]
    assert data["summary"]["structure_issues"] == 2
    assert all(u["needs_review"] and not u["render_ready"] for u in data["units"])
    assert page_entry(out)["state"] == "needs_review"
    assert (out / REVIEW_FILE).read_bytes() == before, "correções preservadas sem alteração"
    report = (out / "exports/review-report.md").read_text(encoding="utf-8")
    assert "correção estrutural não aplicada" in report


def test_cli_rejects_invalid_structure_and_records_basis(project: tuple[Path, Path]) -> None:
    _work, out = project
    page_id = pj.page_id_for("Cap-1/1.png")
    for args, message in (
        (("merge", page_id, "g001", "g404"), "inexistentes"),
        (("order", page_id, "g001", "g001"), "repetidos"),
        (("split", page_id, "g001", "--part", "r001", "--part", ""), "vazias"),
    ):
        result = run_cli("review", *args[:1], str(out), *args[1:])
        assert result.returncode == 2 and message in result.stderr, result.stderr
    assert not (out / REVIEW_FILE).exists(), "nada gravado em comando inválido"
    assert run_cli("review", "merge", str(out), page_id, "g001", "g002").returncode == 0
    basis = load_review(out / REVIEW_FILE).pages[page_id]["basis"]
    assert set(basis) == {"g001", "g002"}


# ======================================================== 4. integridade e retomada


def test_tampered_translation_is_not_reused(project: tuple[Path, Path]) -> None:
    work, out = project
    path = out / "pages/Cap-1/1.png.translation.json"
    path.write_text(path.read_text("utf-8").replace("Hello", "Adulterado"), encoding="utf-8")
    report = rerun(work, out)
    assert report.processed == ["Cap-1/1.png"] and report.reused == ["Cap-1/2.png"]
    assert "Adulterado" not in path.read_text("utf-8")


@pytest.mark.parametrize("damage", ["truncate", "other_image", "delete"])
def test_corrupted_analysis_is_redone(project: tuple[Path, Path], damage: str) -> None:
    work, out = project
    path = out / "pages/Cap-1/1.png.analysis.json"
    if damage == "truncate":
        path.write_bytes(path.read_bytes()[:100])
    elif damage == "delete":
        path.unlink()
    else:
        data = json.loads(path.read_text("utf-8"))
        data["images"][0]["sha256"] = "0" * 64
        path.write_text(json.dumps(data), encoding="utf-8")
    calls = engine()
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en")
    report = pj.run_project(work, out, opts, engine=calls, detector=FakeDetector(),
                            provider=MockTranslationProvider())  # fmt: skip
    assert report.processed == ["Cap-1/1.png"] and calls.calls == 1
    assert pj._verified_analysis(path, page_entry(out), _item(work)) is not None


def _item(work: Path) -> Any:
    from mcp_translate_img.ingestion.ingest import ingest

    with ingest(work, AppConfig()) as batch:
        return next(i for i in batch.images if i.name == "Cap-1/1.png")


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda m: m["pages"].update({"pdeadbeef0000": {"path": "x.png", "state": "pending"}}),
         "identificador"),
        (lambda m: m["pages"].update({pj.page_id_for("../../fora.png"):
                                      {"path": "../../fora.png", "state": "translated"}}),
         "inseguro"),
        (lambda m: next(iter(m["pages"].values())).update(state="feito"), "estado"),
        (lambda m: next(iter(m["pages"].values())).update(translation_sha256="xyz"), "inválido"),
    ],
)  # fmt: skip
def test_invalid_manifest_is_refused(project: tuple[Path, Path], mutate: Any, message: str) -> None:
    work, out = project
    path = out / pj.PROJECT_FILE
    data = json.loads(path.read_text("utf-8"))
    mutate(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(TranslationInputError, match=message):
        rerun(work, out)
    assert path.read_bytes() == before


def test_corrupted_manifest_is_not_overwritten(project: tuple[Path, Path]) -> None:
    work, out = project
    path = out / pj.PROJECT_FILE
    path.write_bytes(path.read_bytes()[:50])
    before = path.read_bytes()
    with pytest.raises(TranslationInputError, match="corrompido"):
        rerun(work, out)
    assert path.read_bytes() == before


class FailingProvider(MockTranslationProvider):
    def translate_texts(self, texts: Sequence[str], source: str, target: str) -> list[str]:
        raise RuntimeError("modelo indisponível")


def test_previous_results_preserved_when_new_translation_fails(
    project: tuple[Path, Path],
) -> None:
    work, out = project
    first = units(out)
    uid = first[1]["id"]
    assert run_cli("review", "set", str(out), first[0]["id"], "--translation", "Aprovada.",
                   "--approve").returncode == 0  # fmt: skip
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en", force=("*",))
    pj.run_project(work, out, opts, engine=engine(), detector=FakeDetector(),
                   provider=FailingProvider())  # fmt: skip
    after = {u["id"]: u for u in units(out)}
    assert after[first[0]["id"]]["final_translation"] == "Aprovada."
    assert after[first[0]["id"]]["status"] == "approved"
    kept = after[uid]
    assert kept["preserved_from_previous"] and kept["styled_translation"]
    assert kept["styled_translation"] == first[1]["styled_translation"]
    assert not kept["render_ready"]
    assert "resultado anterior preservado" in " ".join(kept["review_reasons"])


def test_config_change_invalidates_translation(project: tuple[Path, Path]) -> None:
    work, out = project
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en")
    report = pj.run_project(work, out, opts, config=AppConfig(language_min_confidence=0.9),
                            engine=engine(), detector=FakeDetector(),
                            provider=MockTranslationProvider())  # fmt: skip
    assert sorted(report.processed) == ["Cap-1/1.png", "Cap-1/2.png"]


def test_exports_skip_tampered_pages(project: tuple[Path, Path]) -> None:
    work, out = project
    path = out / "pages/Cap-1/2.png.translation.json"
    entry = page_entry(out, "Cap-1/2.png")
    path.write_text(path.read_text("utf-8").replace("Where", "ADULTERADO"), encoding="utf-8")
    assert pj._verified_translation(path, entry, pj.page_id_for("Cap-1/2.png"),
                                    "Cap-1/2.png") is None  # fmt: skip
    # Só a página 1 é selecionada: a 2 não é refeita, e a versão adulterada não é exportada.
    rerun(work, out, pages=("Cap-1/1.png",))
    chapter = (out / "exports/Cap-1/capitulo.txt").read_text(encoding="utf-8")
    assert "Cap-1/1.png" in chapter and "ADULTERADO" not in chapter
    assert "Cap-1/2.png" not in chapter


# ===================================================================== 5. glossários


def _g(*entries: dict[str, Any], **extra: Any) -> Glossary:
    base = {"schema": "mcp-translate-img/glossary", "version": 1, "id": "obra"}
    layer = parse_glossary({**base, **extra, "entries": list(entries)}, "t", "work")
    return merge_layers([layer])


def test_repeated_terms_are_counted() -> None:
    glossary = _g({"source": "warp drive", "target": "motor de dobra"})
    source = "The warp drive! Fix the warp drive!"
    assert glossary.validate(source, "O motor de dobra! Conserte o motor de dobra!") == []
    fewer = glossary.validate(source, "O motor de dobra! Conserte-o!")
    assert [(v.kind, v.source_count, v.target_count) for v in fewer] == [
        ("fewer_occurrences", 2, 1)
    ]
    assert not fewer[0].blocking, "pronome no destino é legítimo: só aviso"
    missing = glossary.validate(source, "O motor! Conserte-o!")
    assert missing[0].kind == "missing" and missing[0].blocking


def test_repeated_terms_in_engine_warn_without_forcing() -> None:
    glossary = _g({"source": "Mira", "keep": True, "category": "character"})
    [unit] = units_of("Mira? Mira, answer me!")

    class Pronoun(MockTranslationProvider):
        is_mock = False

        def translate_texts(self, texts: Sequence[str], source: str, target: str) -> list[str]:
            return ["Mira? Responda, por favor!" for _ in texts]

    settings = TranslationSettings(target_language="pt-BR", source_language="en",
                                   glossary=glossary)  # fmt: skip
    [result] = translate_units([unit], Pronoun(), settings)
    assert result.glossary_violations[0]["kind"] == "fewer_occurrences"
    assert result.status == "translated", "aviso, não revisão obrigatória"
    assert any("ocorrência" in w for w in result.warnings)


def test_placeholder_collisions_beyond_ten_terms() -> None:
    entries = [{"source": f"term{chr(97 + i)}", "target": f"T{i}"} for i in range(12)]
    glossary = _g(*entries)
    text = " ".join(f"term{chr(97 + i)}" for i in range(12))
    protected = glossary.protect(text)
    assert protected.text.split() == [f"ZXQ{i}" for i in range(12)]
    restored, lost = Glossary.restore(protected.text, protected, "pt-BR")
    assert not lost and restored.split() == [f"T{i}" for i in range(12)]
    already = glossary.protect("ZXQ1 terma")
    assert already.placeholders == (), "texto com o padrão reservado não é protegido"
    with pytest.raises(TranslationInputError, match="reservado"):
        _g({"source": "x", "target": "ZXQ3"})
    with pytest.raises(TranslationInputError, match="reservado"):
        _g({"source": "x", "target": "y", "accepted": ["ZXQ1"]})


def test_overlapping_terms_and_variants() -> None:
    glossary = _g(
        {"source": "Jack", "keep": True},
        {"source": "Jack Valantier", "keep": True, "variants": ["J. Valantier"]},
        {"source": "warp drive", "target": "motor de dobra", "variants": ["warp-drive"]},
    )
    found = [m.text for m in glossary.find("Jack Valantier met Jack near the warp-drive.")]
    assert found == ["Jack Valantier", "Jack", "warp-drive"]
    assert glossary.validate("J. Valantier fixed the warp-drive.",
                             "J. Valantier consertou o motor de dobra.") == []  # fmt: skip


def test_glossary_scoped_by_language_pair_with_auto_detection() -> None:
    en_pt = parse_glossary(
        {"schema": "mcp-translate-img/glossary", "version": 1, "id": "en",
         "source_language": "en", "target_language": "pt-BR",
         "entries": [{"source": "Mira", "target": "Mirá"}]}, "a", "global")  # fmt: skip
    ko_pt = parse_glossary(
        {"schema": "mcp-translate-img/glossary", "version": 1, "id": "ko",
         "source_language": "ko", "entries": [{"source": "미라", "target": "Mira"}]},
        "b", "work")  # fmt: skip
    merged = merge_layers([en_pt, ko_pt], target_language="pt-BR")  # origem automática
    assert [e.source for e in merged.for_pair("en", "pt-BR").entries] == ["Mira"]
    assert [e.source for e in merged.for_pair("ko", "pt-BR").entries] == ["미라"]
    assert merged.for_pair("ja", "pt-BR").entries == ()
    assert merged.for_pair("en", "es").entries == ()
    korean = units_of("Mira 미라", language="ko")
    settings = TranslationSettings(target_language="pt-BR", glossary=merged)
    [result] = translate_units(korean, MockTranslationProvider(), settings)
    assert [t["term"] for t in result.glossary_terms] == ["미라"], "en→pt-BR não vaza para ko"


def test_unverified_entries_are_suggestions_only() -> None:
    glossary = _g({"source": "warp drive", "target": "motor de dobra"}, verified=False)
    assert glossary.protect("the warp drive").placeholders == ()
    [v] = glossary.validate("the warp drive", "o propulsor")
    assert v.kind == "unverified_missing" and not v.blocking


def test_example_glossary_is_marked_unverified() -> None:
    path = ROOT / "config/glossaries/exemplo-en-ptbr-v9.yaml"
    layer = load_glossary_file(path)
    assert layer.entries and all(not e.verified for e in layer.entries)
    header = path.read_text(encoding="utf-8").split("schema:")[0]
    assert "NÃO VERIFICADAS" in header and "NÃO é uma tradução oficial" in header


# ======================================================================= 6. licenças


def test_unverified_license_packages_blocked_by_default() -> None:
    unverified = [p for p in pk.CATALOG.values() if not p.license_verified]
    assert {p.key for p in unverified} == {"en_es", "ja_en", "en_ja", "ko_en", "en_ko"}
    for package in unverified:
        assert package.license_sources and "Bloqueado" in package.license_note
        with pytest.raises(Exception, match="accept-unverified-license"):
            pk.install_package(package, Path("nao-usado"), allow_download=False)
    # en→ja só existe com licença não declarada: sem rota por padrão.
    with pytest.raises(Exception, match="licença verificada"):
        pk.packages_for_pair("en", "ja")
    assert [p.key for p in pk.packages_for_pair("en", "ja", allow_unverified=True)] == ["en_ja"]
    # en→es ganhou rota verificada na Fase 4 (tc-big, CC-BY 4.0), preferida ao Argos.
    assert [p.key for p in pk.packages_for_pair("en", "es")] == ["opus_tc_en_es"]
    assert [p.key for p in pk.packages_for_pair("en", "es", allow_unverified=True)] == [
        "opus_tc_en_es"
    ]


def test_each_verified_package_records_its_own_sources() -> None:
    for package in pk.CATALOG.values():
        if package.license_verified:
            sources = " ".join(package.license_sources)
            assert package.license_sources, package.key
            if package.kind == "argos":
                assert package.url in sources, package.key
            else:  # revisão fixada do cartão + LICENSE dos pesos originais
                assert package.version in sources and "LICENSE" in sources, package.key


def test_provider_excludes_unverified_routes_by_default(tmp_path: Path) -> None:
    from mcp_translate_img.translation.argos import ArgosTranslationProvider

    blocked = ArgosTranslationProvider(tmp_path)
    assert [r["key"] for r in blocked.describe_route("ko", "en")] == ["opus_ko_en"]
    with pytest.raises(Exception, match="licença verificada"):
        blocked.route("en", "ja")
    accepted = ArgosTranslationProvider(tmp_path, accept_unverified_license=True)
    assert accepted.route("en", "ja") == ["en", "ja"]
    assert accepted.describe()["accept_unverified_license"] is True
