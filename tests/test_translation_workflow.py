"""Checkpoint 3.5: revisão manual, memória, exportações, API pública e CLI.

Usa OCR falso e o provedor simulado: nada aqui mede qualidade de tradução.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

import mcp_translate_img as pkg
from mcp_translate_img.analysis import analyze_image
from mcp_translate_img.errors import AnalysisOutputExistsError, TranslationInputError
from mcp_translate_img.translation import MockTranslationProvider
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.analysis_input import RegionRef, SourceUnit, union_bbox
from mcp_translate_img.translation.memory import TranslationMemory
from mcp_translate_img.translation.pipeline import (
    export_translation,
    translate_analysis,
    validate_translation,
)
from mcp_translate_img.translation.review import (
    REVIEW_FILE,
    ReviewFile,
    apply_structure,
    load_review,
    overrides_for,
)
from tests.test_analysis import FakeDetector, FakeEngine, region
from tests.test_cli import run_cli
from tests.test_safe_output import snapshot

SIZE = (400, 300)


def engine() -> FakeEngine:
    return FakeEngine(
        {
            SIZE: [
                region("r001", 20, 20, "Hello there."),
                region("r002", 250, 200, "Where is the warp drive?"),
            ]
        }
    )


@pytest.fixture
def analysis(tmp_path: Path) -> Path:
    img = tmp_path / "in" / "page.png"
    img.parent.mkdir()
    Image.new("RGB", SIZE, "white").save(img)
    report = analyze_image(img, output=tmp_path / "analysis", engine=engine(),
                           detector=FakeDetector())  # fmt: skip
    return report.json_path


@pytest.fixture
def project(tmp_path: Path) -> tuple[Path, Path]:
    work = tmp_path / "obra" / "Cap-1"
    work.mkdir(parents=True)
    for n in (1, 2):
        Image.new("RGB", SIZE, "white").save(work / f"{n}.png")
    out = tmp_path / "proj"
    rerun(work.parent, out)
    return work.parent, out


def rerun(work: Path, out: Path, **kw: Any) -> pj.ProjectReport:
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en", **kw)
    return pj.run_project(work, out, opts, engine=engine(), detector=FakeDetector(),
                          provider=MockTranslationProvider())  # fmt: skip


def units(out: Path, page: str = "Cap-1/1.png") -> list[dict[str, Any]]:
    data = json.loads((out / f"pages/{page}.translation.json").read_text(encoding="utf-8"))
    return list(data["units"])


# ---------------------------------------------------------------- translate_analysis


def test_translate_analysis_transactional(analysis: Path, tmp_path: Path) -> None:
    out = tmp_path / "tr"
    before = snapshot(analysis.parent)
    data = translate_analysis(analysis, output=out, target_language="pt-BR",
                              provider=MockTranslationProvider(), style="pt-BR-v9")  # fmt: skip
    assert data["summary"]["units"] == 2 and data["summary"]["needs_review"] == 2
    assert sorted(p.name for p in out.iterdir() if not p.name.startswith(".")) == [
        "review-report.md", "translation.json", "translation.script.txt", "translation.txt",
    ]  # fmt: skip
    assert validate_translation(out / "translation.json")["valid"]
    assert snapshot(analysis.parent) == before, "analysis.json não é alterado"
    with pytest.raises(AnalysisOutputExistsError):
        translate_analysis(analysis, output=out, target_language="pt-BR",
                           provider=MockTranslationProvider())  # fmt: skip
    data = translate_analysis(analysis, output=out, target_language="pt-BR", overwrite=True,
                              provider=MockTranslationProvider())  # fmt: skip
    assert not (out / "translation.script.txt").exists(), "neutro: sem roteiro v9"


def test_validate_translation_detects_problems(tmp_path: Path) -> None:
    bad = tmp_path / "t.json"
    unit = {"id": "a", "page_id": "p", "region_ids": [], "source_text": "x",
            "status": "approved", "needs_review": False, "review_reasons": [],
            "styled_translation": "ZXQ0 foi"}  # fmt: skip
    bad.write_text(json.dumps({"schema": pj.TRANSLATION_SCHEMA, "schema_version": "1.0",
                               "units": [unit, unit]}), encoding="utf-8")  # fmt: skip
    result = validate_translation(bad)
    assert not result["valid"]
    text = "\n".join(result["problems"])
    assert "id repetido" in text and "aprovada sem final_translation" in text
    assert "marcador de glossário" in text
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(TranslationInputError):
        validate_translation(bad)


# ------------------------------------------------------------------------ revisão


def src_unit(gid: str, regions: tuple[str, ...], text: str, x: int, order: int) -> SourceUnit:
    """Unidade com uma região por linha (retângulos empilhados de 20 px)."""
    refs = tuple(
        RegionRef(rid, {"x": x, "y": 10 + 20 * i, "width": 50, "height": 20},
                  ((x, 10 + 20 * i), (x + 50, 10 + 20 * i), (x + 50, 30 + 20 * i)), word)
        for i, (rid, word) in enumerate(zip(regions, text.split(), strict=False))
    )  # fmt: skip
    return SourceUnit(
        id=f"p1/{gid}", page_id="p1", chapter_id=".", group_id=gid, region_ids=regions,
        bbox=union_bbox([r.bbox for r in refs]), reading_order=order, text=text,
        language="en", language_confidence=0.9, orientation="horizontal",
        region_types=("unknown",), emotions=("neutral",), regions=refs,
        source_group_ids=(gid,),
    )  # fmt: skip


def test_apply_structure_merge_split_order() -> None:
    units_ = [src_unit("g001", ("r1",), "Hello", 0, 0), src_unit("g002", ("r2",), "there", 60, 1),
              src_unit("g003", ("r3", "r4"), "A B", 120, 2)]  # fmt: skip
    page = {"merge": [["g001", "g002"]], "split": {"g003": [["r3"], ["r4"]]},
            "order": ["g003.2"]}  # fmt: skip
    applied = apply_structure(units_, page, page_size=(400, 300))
    result = applied.units
    assert not applied.issues and not applied.flags
    assert [u.group_id for u in result] == ["g003.2", "g001+g002", "g003.1"]
    merged = result[1]
    assert merged.text == "Hello there" and merged.region_ids == ("r1", "r2")
    assert merged.bbox == {"x": 0, "y": 10, "width": 110, "height": 20}
    assert merged.source_group_ids == ("g001", "g002")
    # Cada parte da divisão tem a geometria e o texto das SUAS regiões.
    part1, part2 = result[2], result[0]
    assert part1.bbox == {"x": 120, "y": 10, "width": 50, "height": 20} and part1.text == "A"
    assert part2.bbox == {"x": 120, "y": 30, "width": 50, "height": 20} and part2.text == "B"
    assert part2.regions[0].polygon == ((120, 30), (170, 30), (170, 50))
    assert [u.reading_order for u in result] == [0, 1, 2]
    # Referência inválida: não aplicada, mas registrada e sinalizada (nunca silenciosa).
    bad = apply_structure(units_, {"merge": [["g001", "g999"]]})
    assert [u.group_id for u in bad.units] == ["g001", "g002", "g003"]
    assert bad.issues[0].kind == "unknown_group" and "g001" in bad.flags


def test_review_validation(tmp_path: Path) -> None:
    path = tmp_path / REVIEW_FILE
    header = {"schema": "mcp-translate-img/review", "version": 1}
    path.write_text(json.dumps({**header, "units": {"p1/g1": {"approved": True}}}),
                    encoding="utf-8")  # fmt: skip
    with pytest.raises(TranslationInputError, match="final_translation"):
        load_review(path)
    path.write_text(json.dumps({**header, "units": {"p1/g1": {"segredo": 1}}}),
                    encoding="utf-8")  # fmt: skip
    with pytest.raises(TranslationInputError):
        load_review(path)
    assert load_review(tmp_path / "nao-existe.json") == ReviewFile()


def test_overrides_only_when_source_matches() -> None:
    unit = src_unit("g001", ("r1",), "Hello", 0, 0)
    review = ReviewFile(units={
        "p1/g001": {"expected_source": "Hello", "final_translation": "Olá", "approved": True},
        "p1/g404": {"expected_source": "Bye", "final_translation": "Tchau"},
    })  # fmt: skip
    applied = overrides_for([unit], review)
    assert applied.overrides["p1/g001"].approved and applied.orphans == ("p1/g404",)
    changed = src_unit("g001", ("r1",), "Hullo", 0, 0)
    applied = overrides_for([changed], review)
    assert applied.overrides["p1/g001"].final_translation is None
    assert applied.overrides["p1/g001"].needs_review


def test_review_cli_round_trip(project: tuple[Path, Path]) -> None:
    work, out = project
    first = units(out)[0]
    uid = first["id"]
    listed = run_cli("review", "list", str(out), "--needs-review", "--json")
    assert listed.returncode == 0, listed.stderr
    assert uid in {row["id"] for row in json.loads(listed.stdout)}
    result = run_cli("review", "set", str(out), uid, "--translation", "Olá, você.",
                     "--approve")  # fmt: skip
    assert result.returncode == 0, result.stderr
    page_id = uid.split("/")[0]
    assert run_cli("review", "order", str(out), page_id, "g002", "g001").returncode == 0
    report = rerun(work, out)
    assert report.processed == ["Cap-1/1.png"] and report.reused == ["Cap-1/2.png"]
    after = units(out)
    assert [u["group_id"] for u in after] == ["g002", "g001"]
    approved = next(u for u in after if u["id"] == uid)
    assert approved["status"] == "approved" and approved["final_translation"] == "Olá, você."
    # Aprovada não é sobrescrita por novas execuções nem por mudança de provedor.
    pj.run_project(work, out, pj.ProjectOptions(target_language="pt-BR", source_language="en"),
                   engine=engine(), detector=FakeDetector(),
                   provider=MockTranslationProvider(version="9"))  # fmt: skip
    assert next(u for u in units(out) if u["id"] == uid)["final_translation"] == "Olá, você."
    # Retradução explícita: autoriza substituir; a memória vira só sugestão.
    assert run_cli("review", "retranslate", str(out), uid).returncode == 0
    rerun(work, out)
    redone = next(u for u in units(out) if u["id"] == uid)
    assert redone["status"] != "approved" and redone["origin"] == "machine"
    assert redone["memory"]["suggestion"] == "Olá, você."
    bad = run_cli("review", "approve", str(out), "p000000000000/g001")
    assert bad.returncode == 2 and "não existe" in bad.stderr


def test_review_cli_split_requires_text(project: tuple[Path, Path]) -> None:
    work, out = project
    uid = units(out)[0]["id"]
    page_id = uid.split("/")[0]
    original = {u["group_id"]: u for u in units(out)}
    # Une os dois grupos e depois divide o grupo unido de volta por regiões.
    assert run_cli("review", "merge", str(out), page_id, "g001", "g002").returncode == 0
    rerun(work, out)
    merged = units(out)[0]
    assert merged["group_id"] == "g001+g002" and merged["source_group_ids"] == ["g001", "g002"]
    result = run_cli("review", "split", str(out), page_id, "g001+g002",
                     "--part", "r001", "--part", "r002")  # fmt: skip
    assert result.returncode == 0, result.stderr
    rerun(work, out)
    parts = {u["group_id"]: u for u in units(out)}
    assert sorted(parts) == ["g001+g002.1", "g001+g002.2"]
    # Coordenadas distintas: cada parte volta a ter o retângulo da sua região.
    assert parts["g001+g002.1"]["bbox"] == original["g001"]["bbox"]
    assert parts["g001+g002.2"]["bbox"] == original["g002"]["bbox"]
    assert parts["g001+g002.1"]["regions"] == original["g001"]["regions"]
    assert parts["g001+g002.1"]["source_text"] == "Hello there."
    assert parts["g001+g002.1"]["geometry_valid"] and parts["g001+g002.1"]["raw_translation"]
    # Divisão inválida é recusada pela CLI (região inexistente).
    bad = run_cli("review", "split", str(out), page_id, "g001+g002.1",
                  "--part", "r001", "--part", "r999")  # fmt: skip
    assert bad.returncode == 2 and "região" in bad.stderr


# ------------------------------------------------------------------------- memória


def test_memory_rules(tmp_path: Path) -> None:
    with TranslationMemory(tmp_path / "tm.sqlite") as tm:
        tm.record(source_text="Run!", translation="Corre!", source="en", target="pt-BR",
                  status="reviewed")  # fmt: skip
        hit = tm.lookup("run!", "en", "pt-BR", ("", ""))
        assert hit is not None and not hit.reusable, "revisada é só sugestão"
        tm.record(source_text="Run!", translation="Corra!", source="en", target="pt-BR",
                  status="approved", context=("Monster!", ""), unit_id="a")  # fmt: skip
        hit = tm.lookup("RUN!", "en", "pt-BR", ("", ""))
        assert hit is not None and hit.reusable and hit.translation == "Corra!"
        tm.record(source_text="Run!", translation="Fuja!", source="en", target="pt-BR",
                  status="approved", context=("Fire!", ""), unit_id="b")  # fmt: skip
        ambiguous = tm.lookup("Run!", "en", "pt-BR", ("", ""))
        assert ambiguous is not None and not ambiguous.reusable
        assert set(ambiguous.alternatives) == {"Corra!", "Fuja!"}
        by_context = tm.lookup("Run!", "en", "pt-BR", ("fire!", ""))
        assert by_context is not None and by_context.reusable
        assert by_context.translation == "Fuja!"
        assert tm.lookup("Run!", "en", "es", ("", "")) is None, "par diferente não vaza"
        assert tm.stats() == {"approved": 2, "reviewed": 1, "machine": 0}
        exported = tm.export_jsonl(tmp_path / "tm.jsonl")
        with pytest.raises(TranslationInputError):
            tm.export_jsonl(tmp_path / "tm.jsonl")
    assert exported == 3
    with TranslationMemory(tmp_path / "outra.sqlite") as other:
        assert other.import_jsonl(tmp_path / "tm.jsonl") == 3
        assert other.stats()["approved"] == 2
    (tmp_path / "lixo.jsonl").write_text('{"schema": "x"}\n', encoding="utf-8")
    with TranslationMemory(tmp_path / "x.sqlite") as other, pytest.raises(TranslationInputError):
        other.import_jsonl(tmp_path / "lixo.jsonl")


def test_memory_cli(project: tuple[Path, Path], tmp_path: Path) -> None:
    _work, out = project
    db = out / pj.MEMORY_FILE
    stats = run_cli("memory", "stats", str(db), "--json")
    assert stats.returncode == 0, stats.stderr
    assert json.loads(stats.stdout)["approved"] == 0, "mock: nada aprovado"
    dest = tmp_path / "tm.jsonl"
    assert run_cli("memory", "export", str(db), str(dest)).returncode == 0
    assert dest.read_text(encoding="utf-8").startswith('{"schema": "mcp-translate-img/memory"')


# ---------------------------------------------------------------------- exportação


def test_export_zip_and_cli(project: tuple[Path, Path], tmp_path: Path) -> None:
    work, out = project
    target = tmp_path / "resultado.zip"
    result = export_translation(out, target)
    with zipfile.ZipFile(target) as zf:
        names = set(zf.namelist())
    assert "project.json" in names and "exports/Cap-1/capitulo.txt" in names
    assert "pages/Cap-1/1.png.translation.json" in names
    assert not any(n.endswith((".png", ".sqlite", ".analysis.json")) for n in names)
    assert pj.LOCAL_FILE not in names, "dica local não é exportada"
    assert result["files"] == len(names)
    with pytest.raises(TranslationInputError, match="já existe"):
        export_translation(out, target)
    with pytest.raises(TranslationInputError, match="dentro do projeto"):
        export_translation(out, out / "x.zip")
    status = run_cli("project", "status", str(out), "--json")
    assert status.returncode == 0, status.stderr
    assert json.loads(status.stdout)["summary"]["pages"] == 2
    page = out / "pages/Cap-1/1.png.translation.json"
    assert run_cli("project", "validate", str(page)).returncode == 0
    dry = run_cli("project", "run", str(work), "--to", "pt-BR", "--output",
                  str(tmp_path / "novo"), "--dry-run", "--json")  # fmt: skip
    assert dry.returncode == 0, dry.stderr
    assert len(json.loads(dry.stdout)["plan"]) == 2 and not (tmp_path / "novo").exists()


def test_translate_cli_dry_run(analysis: Path, tmp_path: Path) -> None:
    out = tmp_path / "t"
    result = run_cli("translate", str(analysis), "--to", "pt-BR", "--output", str(out),
                     "--style", "pt-BR-v9", "--dry-run", "--json")  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"pages": 1, "units": 2, "dry_run": True}
    assert not out.exists()
    mock = run_cli("translate", str(analysis), "--to", "pt-BR", "--output", str(out),
                   "--provider", "mock", "--json")  # fmt: skip
    assert mock.returncode == 0, mock.stderr
    assert validate_translation(out / "translation.json")["valid"]
    missing = run_cli("translate", str(analysis), "--to", "pt-BR", "--output",
                      str(tmp_path / "t2"), "--models-dir", str(tmp_path / "vazio"))  # fmt: skip
    assert missing.returncode == 6 and "mt-models prepare" in missing.stderr


def test_public_api_exports() -> None:
    for name in ("translate_analysis", "translate_project", "resume_project",
                 "validate_translation", "export_translation"):  # fmt: skip
        assert callable(getattr(pkg, name)) and name in pkg.__all__


def test_resume_project_api(project: tuple[Path, Path]) -> None:
    work, out = project
    report = pkg.resume_project(out, source=work, engine=engine(), detector=FakeDetector(),
                                provider=MockTranslationProvider())  # fmt: skip
    assert sorted(report.reused) == ["Cap-1/1.png", "Cap-1/2.png"] and not report.processed
    with pytest.raises(pkg.InputValidationError):
        pkg.resume_project(work)
