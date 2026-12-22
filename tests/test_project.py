"""Checkpoints 3.3 e 3.4: obras completas, retomada, incremental e memória.

Os cenários usam OCR falso e o provedor simulado (orquestração rápida). As
métricas destes testes **não** são desempenho real de tradução.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from mcp_translate_img.errors import OutputLockedError, OutputSafetyError
from mcp_translate_img.models import TextRegion
from mcp_translate_img.safe_output import OutputLock
from mcp_translate_img.translation import MockTranslationProvider
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.memory import TranslationMemory
from mcp_translate_img.translation.review import REVIEW_FILE
from tests.test_analysis import FakeDetector, FakeEngine, region
from tests.test_safe_output import snapshot

CHAPTERS = 5
PAGES = 20


def page_size(chapter: int, page: int) -> tuple[int, int]:
    return (300 + chapter, 400 + page)


def page_regions(chapter: int, page: int) -> list[TextRegion]:
    return [
        region("r001", 20, 20, f"CHAPTER {chapter} PAGE {page}."),
        region("r002", 20, 200, "Jack Valantier activates the warp drive!"),
    ]


def make_work(root: Path, chapters: int = CHAPTERS, pages: int = PAGES) -> Path:
    for c in range(1, chapters + 1):
        for p in range(1, pages + 1):
            path = root / f"Capitulo-{c}" / f"{p}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", page_size(c, p), "white").save(path)
    return root


def fake_engine(chapters: int = CHAPTERS, pages: int = PAGES, **kw: Any) -> FakeEngine:
    return FakeEngine(
        {page_size(c, p): page_regions(c, p) for c in range(1, chapters + 1)
         for p in range(1, pages + 1)},
        **kw,
    )  # fmt: skip


def glossary_file(path: Path, target: str = "motor de dobra") -> Path:
    path.write_text(
        "schema: mcp-translate-img/glossary\nversion: 1\nid: obra\nentries:\n"
        "  - {source: Jack Valantier, keep: true, category: character}\n"
        f"  - {{source: warp drive, target: {target}, category: science}}\n",
        encoding="utf-8",
    )
    return path


def options(**kw: Any) -> pj.ProjectOptions:
    base: dict[str, Any] = {"target_language": "pt-BR", "source_language": "en"}
    base.update(kw)
    return pj.ProjectOptions(**base)


def run(source: Path, out: Path, opts: pj.ProjectOptions, **kw: Any) -> pj.ProjectReport:
    kw.setdefault("engine", fake_engine())
    kw.setdefault("provider", MockTranslationProvider())
    return pj.run_project(source, out, opts, detector=FakeDetector(), **kw)


def all_units(out: Path) -> list[dict[str, Any]]:
    units = []
    for path in sorted((out / "pages").rglob("*.translation.json")):
        units.extend(json.loads(path.read_text(encoding="utf-8"))["units"])
    return units


@pytest.fixture
def work(tmp_path: Path) -> Path:
    return make_work(tmp_path / "Minha-Obra")


# --------------------------------------------------------------- 100 páginas


def test_hundred_pages_five_chapters(work: Path, tmp_path: Path) -> None:
    originals = snapshot(work)
    out = tmp_path / "saida"
    report = run(work, out, options(work_glossary=glossary_file(tmp_path / "g.yaml")))
    assert len(report.processed) == 100 and not report.failed
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == pj.PROJECT_SCHEMA
    assert [c["id"] for c in manifest["chapters"]] == [f"Capitulo-{c}" for c in range(1, 6)]
    first = manifest["chapters"][0]["pages"]
    paths = [manifest["pages"][pid]["path"] for pid in first]
    assert paths == [f"Capitulo-1/{p}.png" for p in range(1, 21)], "ordenação natural"
    assert manifest["summary"]["pages"] == 100
    assert manifest["summary"]["states"] == {"needs_review": 100}, "mock: sempre revisão"
    assert str(tmp_path) not in json.dumps(manifest), "manifesto sem caminhos absolutos"
    # Nomes repetidos em capítulos diferentes não colidem; a hierarquia é preservada.
    for c in range(1, 6):
        assert (out / f"pages/Capitulo-{c}/1.png.translation.json").is_file()
        assert (out / f"exports/Capitulo-{c}/1.png.txt").is_file()
        assert (out / f"exports/Capitulo-{c}/capitulo.txt").is_file()
    assert (out / "exports/review-report.md").read_text(encoding="utf-8").count("`p") == 200
    # Consistência terminológica entre capítulos.
    term_units = [u for u in all_units(out) if "warp drive" in u["source_text"]]
    assert len(term_units) == 100
    assert all("motor de dobra" in u["raw_translation"] for u in term_units)
    assert all("Jack Valantier" in u["raw_translation"] for u in term_units)
    assert snapshot(work) == originals, "originais intactos"


def test_zip_with_chapters(tmp_path: Path) -> None:
    folder = make_work(tmp_path / "obra", chapters=2, pages=3)
    archive = tmp_path / "obra.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for file in sorted(folder.rglob("*.png")):
            zf.write(file, file.relative_to(folder).as_posix())
    report = run(archive, tmp_path / "out", options(), engine=fake_engine(2, 3))
    assert sorted(report.processed) == sorted(
        f"Capitulo-{c}/{p}.png" for c in (1, 2) for p in (1, 2, 3)
    )
    manifest = pj.load_manifest(tmp_path / "out")
    assert manifest is not None and manifest["work"]["input_kind"] == "zip"


def test_selection_and_chapter_depth(tmp_path: Path) -> None:
    root = tmp_path / "obra"
    for vol in (1, 2):
        for c in (1, 2):
            path = root / f"Vol-{vol}" / f"Cap-{c}" / "1.png"
            path.parent.mkdir(parents=True)
            Image.new("RGB", page_size(vol * 10 + c, 1), "white").save(path)
    engine = FakeEngine({page_size(v * 10 + c, 1): page_regions(c, 1)
                         for v in (1, 2) for c in (1, 2)})  # fmt: skip
    report = run(root, tmp_path / "a", options(chapters=("Vol-1/*",)), engine=engine)
    assert report.processed == ["Vol-1/Cap-1/1.png", "Vol-1/Cap-2/1.png"]
    report = run(root, tmp_path / "b", options(chapter_depth=1, pages=("*/Cap-2/*",)),
                 engine=engine)  # fmt: skip
    manifest = pj.load_manifest(tmp_path / "b")
    assert manifest is not None
    assert [c["id"] for c in manifest["chapters"]] == ["Vol-1", "Vol-2"]
    assert report.processed == ["Vol-1/Cap-2/1.png", "Vol-2/Cap-2/1.png"]


def test_dry_run_writes_nothing(work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    report = pj.run_project(work, out, options(), dry_run=True)
    assert len(report.plan) == 100 and not out.exists()


# ------------------------------------------------------- retomada e incremental


class InterruptingProvider(MockTranslationProvider):
    def __init__(self, after: int) -> None:
        super().__init__()
        self.after = after

    def translate_texts(self, texts: Sequence[str], source: str, target: str) -> list[str]:
        if self.calls >= self.after:
            raise KeyboardInterrupt
        return super().translate_texts(texts, source, target)


def test_resume_after_interruption(work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    with pytest.raises(KeyboardInterrupt):
        run(work, out, options(), provider=InterruptingProvider(after=80))
    manifest = pj.load_manifest(out)
    assert manifest is not None
    done = [e for e in manifest["pages"].values() if e["state"] == "needs_review"]
    assert len(done) == 80
    assert manifest["history"][-1]["interrupted"] is True
    engine = fake_engine()
    report = run(work, out, options(), engine=engine)
    assert len(report.reused) == 80 and len(report.processed) == 20
    # A página 81 foi interrompida na tradução: sua análise já estava gravada e válida.
    assert engine.calls == 19, "OCR de páginas já analisadas não é repetido"
    again = run(work, out, options())
    assert len(again.reused) == 100 and not again.processed


def test_failed_page_isolated_then_retried(work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    report = run(work, out, options(), engine=fake_engine(fail={page_size(3, 7)}))
    assert report.failed == ["Capitulo-3/7.png"] and len(report.processed) == 99
    manifest = pj.load_manifest(out)
    assert manifest is not None
    failed = [e for e in manifest["pages"].values() if e["state"] == "failed"]
    assert failed[0]["errors"][0].startswith("RuntimeError")
    report = run(work, out, options())
    assert report.processed == ["Capitulo-3/7.png"] and len(report.reused) == 99


def test_modified_new_and_removed_pages(work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    run(work, out, options())
    Image.new("RGB", page_size(2, 5), "black").save(work / "Capitulo-2" / "5.png")
    new = work / "Capitulo-6" / "1.png"
    new.parent.mkdir()
    Image.new("RGB", page_size(6, 1), "white").save(new)
    (work / "Capitulo-1" / "20.png").unlink()
    engine = fake_engine(chapters=6)
    report = run(work, out, options(), engine=engine)
    assert sorted(report.processed) == ["Capitulo-2/5.png", "Capitulo-6/1.png"]
    assert report.missing == ["Capitulo-1/20.png"]
    assert (out / "pages/Capitulo-1/20.png.translation.json").is_file(), "resultado preservado"
    manifest = pj.load_manifest(out)
    assert manifest is not None and manifest["summary"]["pages"] == 100


def test_invalidation_by_glossary_model_profile(work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    gloss = glossary_file(tmp_path / "g.yaml")
    run(work, out, options(work_glossary=gloss))
    engine = fake_engine()
    glossary_file(gloss, target="propulsor de dobra")
    report = run(work, out, options(work_glossary=gloss), engine=engine)
    assert len(report.processed) == 100 and engine.calls == 0, "só retraduz; OCR reutilizado"
    assert all("propulsor de dobra" in u["raw_translation"] for u in all_units(out)
               if "warp drive" in u["source_text"])  # fmt: skip
    report = run(work, out, options(work_glossary=gloss),
                 provider=MockTranslationProvider(version="2"))  # fmt: skip
    assert len(report.processed) == 100, "mudança de modelo invalida"
    report = run(work, out, options(work_glossary=gloss, style_id="pt-BR-v9"),
                 provider=MockTranslationProvider(version="2"))  # fmt: skip
    assert len(report.processed) == 100, "mudança de perfil invalida"
    assert all(u["styled_translation"] == u["styled_translation"].lower() for u in all_units(out))
    other_ocr = fake_engine()
    other_ocr.describe = lambda: {"name": "fake", "version": "outro"}  # type: ignore[method-assign]
    report = run(work, out, options(work_glossary=gloss, style_id="pt-BR-v9"), engine=other_ocr,
                 provider=MockTranslationProvider(version="2"))  # fmt: skip
    assert other_ocr.calls == 100, "mudança do motor OCR refaz a análise"


def test_manual_review_preserved_and_orphans(work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    run(work, out, options(pages=("Capitulo-1/1.png",)))
    unit = all_units(out)[0]
    review = {
        "schema": "mcp-translate-img/review",
        "version": 1,
        "units": {
            unit["id"]: {
                "expected_source": unit["source_text"],
                "final_translation": "capítulo 1, página 1.",
                "approved": True,
            }
        },
    }
    (out / REVIEW_FILE).write_text(json.dumps(review), encoding="utf-8")
    provider = MockTranslationProvider()
    report = run(work, out, options(pages=("Capitulo-1/1.png",)), provider=provider)
    assert report.processed == ["Capitulo-1/1.png"], "revisão nova invalida a página"
    kept = all_units(out)[0]
    assert kept["status"] == "approved" and kept["final_translation"] == "capítulo 1, página 1."
    assert provider.calls == 0, "edição não exige o tradutor: reaproveita a máquina"
    assert kept["raw_translation"] == unit["raw_translation"], "automática guardada à parte"
    assert kept["origin"] == "manual"
    # OCR muda o texto: a correção vira órfã, é preservada e a unidade vai para revisão.
    changed = fake_engine()
    changed.by_size[page_size(1, 1)] = [region("r001", 20, 20, "DIFFERENT TEXT"),
                                        region("r002", 20, 200, "x")]  # fmt: skip
    changed.describe = lambda: {"name": "fake", "version": "v2"}  # type: ignore[method-assign]
    run(work, out, options(pages=("Capitulo-1/1.png",)), engine=changed)
    orphan = all_units(out)[0]
    assert orphan["status"] != "approved" and "órfã" in orphan["note"]
    saved = json.loads((out / REVIEW_FILE).read_text(encoding="utf-8"))
    assert saved == review, "review.json nunca é alterado pelo processamento"
    assert "órfã" in (out / "exports/review-report.md").read_text(encoding="utf-8")


def test_memory_reuses_approved_across_works(work: Path, tmp_path: Path) -> None:
    shared = tmp_path / "tm.sqlite"
    with TranslationMemory(shared) as tm:
        tm.record(source_text="Jack Valantier activates the warp drive!",
                  translation="jack valantier ativa o motor de dobra!", source="en",
                  target="pt-BR", status="approved")  # fmt: skip
    out = tmp_path / "out"
    run(work, out, options(memory_path=shared, pages=("Capitulo-1/*",)))
    units = [u for u in all_units(out) if "warp" in u["source_text"]]
    assert units and all(u["origin"] == "memory" for u in units)
    assert all(u["styled_translation"] == "jack valantier ativa o motor de dobra!" for u in units)
    run(work, tmp_path / "out2", options(use_memory=False, pages=("Capitulo-1/1.png",)))
    assert not (tmp_path / "out2" / pj.MEMORY_FILE).exists()


# ------------------------------------------------------------------- segurança


def test_concurrent_run_refused(work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    with OutputLock(out), pytest.raises(OutputLockedError):
        run(work, out, options(pages=("Capitulo-1/1.png",)))


def test_output_safety(work: Path, tmp_path: Path) -> None:
    foreign = tmp_path / "pasta-do-usuario"
    foreign.mkdir()
    (foreign / "documento.txt").write_text("meu", encoding="utf-8")
    with pytest.raises(OutputSafetyError, match="não são de um projeto"):
        run(work, foreign, options())
    assert [p.name for p in foreign.iterdir()] == ["documento.txt"]
    with pytest.raises(Exception, match="dentro da pasta de entrada"):
        run(work, work / "saida", options())


def test_link_inside_project_refused(work: Path, tmp_path: Path) -> None:
    from tests.test_safe_output import make_dir_link

    out = tmp_path / "out"
    run(work, out, options(pages=("Capitulo-1/1.png",)))
    external = tmp_path / "externo"
    external.mkdir()
    shutil.rmtree(out / "exports" / "Capitulo-1")
    make_dir_link(out / "exports" / "Capitulo-1", external)
    with pytest.raises(OutputSafetyError):
        run(work, out, options(pages=("Capitulo-1/1.png",)), engine=fake_engine())
    assert list(external.iterdir()) == [], "nada gravado fora da saída"


def test_status(work: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    run(work, out, options(pages=("Capitulo-1/*",)))
    status = pj.project_status(out)
    assert status["summary"]["pages"] == 20
    assert status["chapters"] == [{"id": "Capitulo-1", "pages": 20}]
    rebuilt = pj.options_from_manifest(pj.load_manifest(out) or {})
    assert rebuilt.target_language == "pt-BR" and rebuilt.pages == ("Capitulo-1/*",)
    assert pj.input_hint(out) == work.resolve()


def test_report_stages_and_llm_units(tmp_path: Path) -> None:
    """004-C §22: tempo por etapa no relatório; sem modelo local, nenhuma unidade enviada."""
    work = make_work(tmp_path / "Obra", chapters=1, pages=2)
    out = tmp_path / "saida"
    report = run(work, out, options(), engine=fake_engine(chapters=1, pages=2))
    data = report.to_dict()
    assert {"ocr_first_pass_and_layout", "translation"} <= set(data["stages"])
    assert all(v >= 0 for v in data["stages"].values())
    assert data["llm_units"] == 0
    # Retomada sem trabalho novo: nenhuma etapa de tradução é contada de novo.
    again = run(work, out, options(), engine=fake_engine(chapters=1, pages=2))
    assert len(again.reused) == 2
    assert "translation" not in again.to_dict()["stages"]
