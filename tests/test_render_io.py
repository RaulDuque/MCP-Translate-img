"""Fase 4: render.json, CLI, revisão visual, projetos, retomada e exportação.

OCR e tradução são **simulados** aqui (motor OCR falso e provedor de dicionário)
para isolar a renderização; o pipeline real está em ``test_render_real.py``.
"""

from __future__ import annotations

import json
import time
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from mcp_translate_img.errors import AnalysisOutputExistsError, OutputLockedError, OutputSafetyError
from mcp_translate_img.models import BoundingBox, TextRegion
from mcp_translate_img.render import project as rp
from mcp_translate_img.render.api import make_options, output_names, render_image, validate_render
from mcp_translate_img.render.raster import load_raster
from mcp_translate_img.safe_output import OutputLock
from mcp_translate_img.translation import project as pj
from tests.render_synthetic import NAH, Bubble, make_page, png_bytes, translation_doc
from tests.test_analysis import FakeDetector, FakeEngine
from tests.test_cli import run_cli
from tests.test_safe_output import snapshot

V9 = make_options(profile="pt-BR-v9")


# ------------------------------------------------------------------ imagem avulsa


def _single(tmp_path: Path, bubbles: Sequence[Bubble] = (NAH,)) -> tuple[Path, Path]:
    image, units = make_page((800, 600), bubbles)
    src = tmp_path / "in" / "page.png"
    src.parent.mkdir(parents=True)
    src.write_bytes(png_bytes(image))
    doc = translation_doc(image, units, path="page.png")
    tr = tmp_path / "translation.json"
    tr.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return src, tr


def test_render_image_outputs_and_preserves_original(tmp_path: Path) -> None:
    src, tr = _single(tmp_path)
    before = snapshot(src.parent)
    out = tmp_path / "out"
    options = make_options(profile="pt-BR-v9", layers=["masks", "compare"])
    report = render_image(src, tr, out, options=options)
    assert snapshot(src.parent) == before, "original intacto"
    assert [p["state"] for p in report.pages] == ["rendered"]
    final = out / "page.png"
    doc = json.loads((out / "page.render.json").read_text(encoding="utf-8"))
    assert doc["schema"] == "mcp-translate-img/render" and doc["schema_version"] == "1.0"
    assert doc["check"]["changed_outside_authorized"] == 0
    assert doc["units"][0]["text"] == "não, eu ganharia."
    assert doc["output"]["file"] == "page.png"
    text = json.dumps(doc, ensure_ascii=False)
    assert str(tmp_path) not in text and str(tmp_path).replace("\\", "/") not in text
    for layer in ("masks", "compare"):
        assert (out / f"layers/page.{layer}.png").is_file()
    original, rendered = load_raster(src), load_raster(final)
    assert rendered.pixels.shape == original.pixels.shape
    assert validate_render(out / "page.render.json")["ok"]
    # Arquivo final adulterado é detectado.
    Image.new("RGB", (800, 600), "red").save(final)
    check = validate_render(out / "page.render.json")
    assert not check["ok"] and "alterada" in check["problems"][0]
    with pytest.raises(AnalysisOutputExistsError):
        render_image(src, tr, out, options=V9)
    render_image(src, tr, out, options=V9, overwrite=True)
    assert validate_render(out / "page.render.json")["ok"]


def test_render_dry_run_writes_nothing(tmp_path: Path) -> None:
    src, tr = _single(tmp_path)
    out = tmp_path / "out"
    report = render_image(src, tr, out, options=V9, dry_run=True)
    assert report.plan[0]["output"] == "page.png" and not out.exists()


def test_image_modified_after_analysis_is_not_rendered(tmp_path: Path) -> None:
    src, tr = _single(tmp_path)
    img = Image.open(src).convert("RGB")
    img.putpixel((0, 0), (1, 2, 3))
    img.save(src)
    report = render_image(src, tr, tmp_path / "out", options=V9)
    assert report.pages == [] and report.unmatched_images == ["page.png"]
    assert report.missing_pages == ["page.png"]
    assert not (tmp_path / "out" / "page.png").exists()


def test_output_names_avoid_collisions() -> None:
    names = output_names(["a/1.jpg", "a/1.png", "a/2.webp", "b/1.jpg"])
    assert names == {"a/1.jpg": "a/1.jpg.png", "a/1.png": "a/1.png.png", "a/2.webp": "a/2.png",
                     "b/1.jpg": "b/1.png"}  # fmt: skip


def test_render_cli_and_validate(tmp_path: Path) -> None:
    src, tr = _single(tmp_path)
    out = tmp_path / "out"
    dry = run_cli("render", str(src), "--translation", str(tr), "--output", str(out),
                  "--dry-run", "--json")  # fmt: skip
    assert dry.returncode == 0 and not out.exists()
    res = run_cli("render", str(src), "--translation", str(tr), "--output", str(out),
                  "--profile", "pt-BR-v9", "--layers", "all", "--json")  # fmt: skip
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["states"] == {"rendered": 1}
    ok = run_cli("render", "--validate", str(out / "page.render.json"))
    assert ok.returncode == 0 and "válido" in ok.stdout
    again = run_cli("render", str(src), "--translation", str(tr), "--output", str(out))
    assert again.returncode != 0, "não sobrescreve sem --overwrite"


# ------------------------------------------------------------------ projeto


class DictProvider:
    """Tradutor determinístico (não é mock: devolve traduções fixas de teste)."""

    name = "dict"
    is_remote = False
    is_mock = False

    def __init__(self, table: dict[str, str]) -> None:
        self.table = table

    def route(self, source: str, target: str) -> list[str]:
        return [source, target]

    def translate_texts(self, texts: Sequence[str], source: str, target: str) -> list[str]:
        # Sem diferenciar caixa: o motor normaliza texto em CAIXA ALTA antes do tradutor.
        folded = {k.casefold(): v for k, v in self.table.items()}
        return [folded.get(t.casefold(), f"tradução: {t.lower()}") for t in texts]

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "version": json.dumps(self.table, sort_keys=True), "models": []}

    def describe_route(self, source: str, target: str) -> list[dict[str, Any]]:
        return [{"key": "dict", "version": json.dumps(self.table, sort_keys=True)}]


def _regions(units: list[dict[str, Any]]) -> list[TextRegion]:
    out = []
    for u in units:
        for r in u["regions"]:
            b = r["bbox"]
            out.append(TextRegion(id=r["id"], bbox=BoundingBox(b["x"], b["y"], b["width"],
                                                               b["height"]),
                                  polygon=tuple(tuple(p) for p in r["polygon"]),  # type: ignore[misc]
                                  text=r["text"], confidence=0.97))  # fmt: skip
    return out


def make_work(root: Path, chapters: int, pages: int, *, base: int = 600) -> FakeEngine:
    """Obra sintética: cada página tem tamanho único (o OCR falso usa o tamanho)."""
    by_size: dict[tuple[int, int], list[TextRegion]] = {}
    n = 0
    for c in range(1, chapters + 1):
        folder = root / f"Capítulo {c:03d}"
        folder.mkdir(parents=True)
        for p in range(1, pages + 1):
            n += 1
            size = (base + n, 400)
            text = f"PAGE {n} OK"
            image, units = make_page(size, [Bubble([text], (size[0] // 2, 200), "",
                                                   size=(300, 140), font_size=24)])  # fmt: skip
            image.save(folder / f"{p:03d}.png")
            by_size[size] = _regions(units)
    return FakeEngine(by_size)


def run_translation(work: Path, out: Path, engine: FakeEngine) -> pj.ProjectReport:
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en", style_id="pt-BR-v9")
    return pj.run_project(work, out, opts, engine=engine, detector=FakeDetector(),
                          provider=DictProvider({}))  # fmt: skip


@pytest.fixture
def translated(tmp_path: Path) -> tuple[Path, Path, FakeEngine]:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    engine = make_work(work, 2, 2)
    run_translation(work, out, engine)
    return work, out, engine


def test_project_render_resume_and_integrity(translated: tuple[Path, Path, FakeEngine]) -> None:
    work, out, _engine = translated
    before = snapshot(work)
    report = rp.render_project(out, options=V9)
    assert snapshot(work) == before, "originais intactos"
    assert len(report.rendered) == 4 and not report.failed and report.states == {"rendered": 4}
    pngs = sorted(p.relative_to(out / "chapters").as_posix()
                  for p in (out / "chapters").rglob("*.png"))  # fmt: skip
    assert pngs == ["Capítulo 001/001.png", "Capítulo 001/002.png", "Capítulo 002/001.png",
                    "Capítulo 002/002.png"]  # fmt: skip
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    entry = next(e for e in manifest["pages"].values() if e["path"] == "Capítulo 001/001.png")
    assert entry["render"]["state"] == "rendered" and entry["state"] in ("translated",)
    doc = json.loads((out / "pages/Capítulo 001/001.png.render.json").read_text("utf-8"))
    assert doc["units"][0]["text"] == "tradução: page 1 ok"
    # Retomada: nada muda → tudo reaproveitado.
    again = rp.render_project(out, options=V9)
    assert len(again.reused) == 4 and not again.rendered
    # Saída adulterada → só aquela página é refeita.
    target = out / "chapters/Capítulo 002/001.png"
    Image.new("RGB", (100, 100)).save(target)
    third = rp.render_project(out, options=V9)
    assert third.rendered == ["Capítulo 002/001.png"] and len(third.reused) == 3
    assert rp.render_status(out, verify=True)["pages"][2]["integrity_ok"]
    # Perfil diferente → chave muda → tudo refeito.
    fourth = rp.render_project(out, options=make_options(profile="neutral"))
    assert len(fourth.rendered) == 4


def test_project_render_isolates_failures_and_blocks_changed_images(
    translated: tuple[Path, Path, FakeEngine], monkeypatch: pytest.MonkeyPatch
) -> None:
    work, out, _engine = translated
    rp.render_project(out, options=V9)
    good = (out / "chapters/Capítulo 001/002.png").read_bytes()
    # Página modificada depois da análise: bloqueada, resultado anterior preservado.
    page = work / "Capítulo 001/002.png"
    img = Image.open(page).convert("RGB")
    img.putpixel((1, 1), (0, 0, 0))
    img.save(page)
    calls: list[str] = []
    original = rp._render_entry

    def flaky(project: Path, entry: dict[str, Any], *args: Any, **kw: Any) -> str:
        calls.append(entry["path"])
        if entry["path"] == "Capítulo 002/001.png":
            raise RuntimeError("falha simulada")
        return original(project, entry, *args, **kw)

    monkeypatch.setattr(rp, "_render_entry", flaky)
    report = rp.render_project(out, options=make_options(profile="neutral"))
    assert report.blocked == ["Capítulo 001/002.png"]
    assert report.failed == ["Capítulo 002/001.png"]
    assert sorted(report.rendered) == ["Capítulo 001/001.png", "Capítulo 002/002.png"]
    assert (out / "chapters/Capítulo 001/002.png").read_bytes() == good
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    states = {e["path"]: e["render"]["state"] for e in manifest["pages"].values()}
    assert states["Capítulo 001/002.png"] == "blocked"
    assert states["Capítulo 002/001.png"] == "rendered", "falha não apaga o resultado anterior"


def test_project_render_respects_lock(translated: tuple[Path, Path, FakeEngine]) -> None:
    _work, out, _engine = translated
    original = pj.LOCK_WAIT_SECONDS
    pj.LOCK_WAIT_SECONDS = 0.2
    try:
        with OutputLock(out), pytest.raises(OutputLockedError):
            rp.render_project(out, options=V9)
    finally:
        pj.LOCK_WAIT_SECONDS = original
    assert not (out / "chapters").exists()


def test_visual_review_cli_persists_and_versions(
    translated: tuple[Path, Path, FakeEngine],
) -> None:
    _work, out, _engine = translated
    rp.render_project(out, options=V9)
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    pid = next(k for k, e in manifest["pages"].items() if e["path"] == "Capítulo 001/001.png")
    unit = f"{pid}/g001"
    res = run_cli("visual", "set", str(out), unit, "--font-size", "16", "--color", "#204080")
    assert res.returncode == 0, res.stderr
    res = run_cli("visual", "set", str(out), unit, "--mark", "approved")
    assert "v2" in res.stdout
    review = json.loads((out / "visual-review.json").read_text(encoding="utf-8"))
    entry = review["pages"][pid]["units"][unit]
    assert entry["version"] == 2 and entry["font_size"] == 16 and len(entry["history"]) == 1
    report = rp.render_project(out, options=V9)
    assert report.rendered == ["Capítulo 001/001.png"], "só a página corrigida é refeita"
    doc = json.loads((out / "pages/Capítulo 001/001.png.render.json").read_text("utf-8"))
    unit_doc = doc["units"][0]
    assert unit_doc["layout"]["size"] == 16 and unit_doc["colors"]["fill"] == "#204080"
    listing = run_cli("visual", "list", str(out), "--json")
    assert json.loads(listing.stdout)[0]["unit"] == unit
    bad = run_cli("visual", "set", str(out), unit, "--color", "vermelho")
    assert bad.returncode != 0


def test_new_translation_keeps_visual_review_but_flags_it(
    translated: tuple[Path, Path, FakeEngine],
) -> None:
    work, out, engine = translated
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    pid = next(k for k, e in manifest["pages"].items() if e["path"] == "Capítulo 001/001.png")
    unit = f"{pid}/g001"
    assert run_cli("visual", "set", str(out), unit, "--font-size", "15").returncode == 0
    # Nova tradução (outro provedor), mesmo balão → a correção visual continua valendo
    # (decisão do proprietário, 2026-12-29) e o balão fica para conferir o visual.
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en", style_id="pt-BR-v9")
    pj.run_project(work, out, opts, engine=engine, detector=FakeDetector(),
                   provider=DictProvider({"PAGE 1 OK": "página um ok"}))  # fmt: skip
    rp.render_project(out, options=V9)
    doc = json.loads((out / "pages/Capítulo 001/001.png.render.json").read_text("utf-8"))
    assert doc["units"][0]["state"] == "review"
    assert doc["units"][0]["reasons"] == ["visual_approval_outdated"]
    assert doc["units"][0]["text"] == "página um ok"
    review = json.loads((out / "visual-review.json").read_text(encoding="utf-8"))
    assert review["pages"][pid]["units"][unit]["font_size"] == 15


def test_export_images_zip_cbz(translated: tuple[Path, Path, FakeEngine], tmp_path: Path) -> None:
    _work, out, _engine = translated
    rp.render_project(out, options=V9)
    dest = tmp_path / "export-imgs"
    with pytest.raises(rp.ExportBlockedError, match="sem revisão humana"):
        rp.export_rendered_project(out, dest, fmt="images")  # modo assistido (padrão)
    assert not dest.exists(), "recusa não grava nada"
    result = rp.export_rendered_project(out, dest, fmt="images", confirm_unreviewed=True)
    assert result["images"] == 4 and result["mode"] == "assisted" and not result["partial"]
    assert result["unreviewed_units"] > 0 and (dest / "Capítulo 001/001.png").is_file()
    assert (dest / "render-report.md").is_file()
    with pytest.raises(OutputSafetyError):
        rp.export_rendered_project(out, dest, fmt="images", confirm_unreviewed=True)
    with pytest.raises(OutputSafetyError):
        rp.export_rendered_project(out, out / "exports" / "x", fmt="images")
    whole = rp.export_rendered_project(out, tmp_path / "obra.zip", fmt="zip", mode="automatic")
    with zipfile.ZipFile(whole["files"][0]) as zf:
        names = sorted(zf.namelist())
    assert "Capítulo 002/002.png" in names and "render-report.md" in names
    assert not any(n.endswith((".json", ".sqlite")) for n in names), "sem dados internos"
    cbz = rp.export_rendered_project(out, tmp_path / "cbz", fmt="cbz", per_chapter=True,
                                     mode="automatic")  # fmt: skip
    assert sorted(Path(f).name for f in cbz["files"]) == ["Capítulo 001.cbz", "Capítulo 002.cbz"]
    with zipfile.ZipFile(cbz["files"][0]) as zf:
        assert zf.namelist() == ["001.png", "002.png", "render-report.md"]
    # Imagem renderizada adulterada → exportação recusada.
    Image.new("RGB", (10, 10)).save(out / "chapters/Capítulo 001/001.png")
    with pytest.raises(Exception, match="adulterada"):
        rp.export_rendered_project(out, tmp_path / "x.zip", fmt="zip", mode="automatic")


def test_project_cli_render_status_export(
    translated: tuple[Path, Path, FakeEngine], tmp_path: Path
) -> None:
    work, out, _engine = translated
    dry = run_cli("project", "render", str(out), "--dry-run", "--json")
    assert dry.returncode == 0 and len(json.loads(dry.stdout)["plan"]) == 4
    assert not (out / "chapters").exists()
    res = run_cli("project", "render", str(out), "--input", str(work), "--json")
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout)["states"] == {"rendered": 4}
    status = run_cli("project", "render-status", str(out), "--verify", "--json")
    assert all(r["integrity_ok"] for r in json.loads(status.stdout)["pages"])
    blocked = run_cli("project", "export", str(out), "--format", "cbz", "--to",
                      str(tmp_path / "obra.cbz"))  # fmt: skip
    assert blocked.returncode != 0 and not (tmp_path / "obra.cbz").exists()
    assert "confirm-unreviewed" in blocked.stderr
    exp = run_cli("project", "export", str(out), "--format", "cbz", "--to",
                  str(tmp_path / "obra.cbz"), "--confirm-unreviewed", "--json")  # fmt: skip
    assert exp.returncode == 0 and (tmp_path / "obra.cbz").is_file()
    assert json.loads(exp.stdout)["partial"] is False
    legacy = run_cli("project", "export", str(out), "--zip", str(tmp_path / "textos.zip"))
    assert legacy.returncode == 0, "exportação textual da Fase 3 continua funcionando"


def test_hundred_pages_five_chapters(tmp_path: Path) -> None:
    """Gerenciamento com 100 páginas em 5 capítulos (renderização e retomada)."""
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    engine = make_work(work, 5, 20, base=300)
    run_translation(work, out, engine)
    started = time.perf_counter()
    report = rp.render_project(out, options=V9)
    first = time.perf_counter() - started
    assert len(report.rendered) == 100 and report.states == {"rendered": 100}
    started = time.perf_counter()
    again = rp.render_project(out, options=V9)
    assert len(again.reused) == 100
    assert time.perf_counter() - started < first, "retomada mais rápida que a renderização"
    only = rp.render_project(out, options=V9, chapters=["Capítulo 003"], force=["*"])
    assert len(only.rendered) == 20


def _migan_case(tmp_path: Path, name: str, art: str, options: Any) -> dict[str, Any]:
    image, units = make_page((800, 600), [
        Bubble(["WHAT?"], (300, 200), "o quê?", shape="none", ink=(255, 255, 255), font_size=40),
    ], art=art)  # fmt: skip
    src = tmp_path / name / "in" / "page.png"
    src.parent.mkdir(parents=True)
    src.write_bytes(png_bytes(image))
    tr = tmp_path / name / "t.json"
    tr.write_text(json.dumps(translation_doc(image, units, path="page.png")), encoding="utf-8")
    render_image(src, tr, tmp_path / name / "out", options=options)
    doc: dict[str, Any] = json.loads((tmp_path / name / "out/page.render.json").read_text("utf-8"))
    assert doc["check"]["changed_outside_authorized"] == 0
    assert doc["settings"]["inpainting"]["name"] == options.inpainting.name
    return doc


@pytest.mark.inpaint
def test_migan_inpainting_real(tmp_path: Path) -> None:
    """MI-GAN real (CPU). Na retícula regular ele deixa o "fantasma" das letras:
    o portão de qualidade rejeita e o original é preservado. Em fundo suave, o
    resultado é aceito e sempre sinalizado para revisão humana."""
    from mcp_translate_img.render.inpaint_models import InpaintModelError, load_provider

    try:
        provider = load_provider("migan", None)
    except InpaintModelError:
        pytest.skip("modelo MI-GAN não preparado (translate-img inpaint-models prepare migan)")
    # 004-D: em "auto" a retícula vai para a reconstrução pela trama; aqui a IA é
    # forçada para continuar exercitando o portão de qualidade.
    tone = _migan_case(tmp_path, "tone", "screentone",
                       make_options(profile="pt-BR-v9", inpainting=provider,
                                    clean_method="ai"))  # fmt: skip
    unit = tone["units"][0]
    assert unit["state"] == "preserved"
    assert any("resultado da IA rejeitado" in r for r in unit["reasons"]), unit["reasons"]
    soft = _migan_case(tmp_path, "soft", "gradient",
                       make_options(profile="pt-BR-v9", inpainting=provider,
                                    clean_method="ai"))  # fmt: skip
    unit = soft["units"][0]
    assert unit["clean"]["method"] == "ai", unit["reasons"]
    assert unit["state"] == "review" and "ai_inpainting" in unit["reasons"]


def _page_and_unit(out: Path, rel: str = "Capítulo 001/001.png") -> tuple[str, str]:
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    pid = next(k for k, e in manifest["pages"].items() if e["path"] == rel)
    return pid, f"{pid}/g001"


def test_visual_marks_locked_approved_and_lines(
    translated: tuple[Path, Path, FakeEngine],
) -> None:
    _work, out, _engine = translated
    rp.render_project(out, options=V9)
    _pid, unit = _page_and_unit(out)
    page_png = out / "chapters/Capítulo 001/001.png"
    doc_path = out / "pages/Capítulo 001/001.png.render.json"
    before = load_raster(page_png).pixels.copy()
    # locked: outro perfil muda o resto da obra, mas não a unidade travada.
    assert run_cli("visual", "set", str(out), unit, "--mark", "locked").returncode == 0
    report = rp.render_project(out, options=make_options(profile="neutral"))
    assert "Capítulo 001/001.png" in report.rendered
    unit_doc = json.loads(doc_path.read_text("utf-8"))["units"][0]
    assert unit_doc["state"] == "rendered" and unit_doc["reasons"] == ["locked"]
    assert np.array_equal(load_raster(page_png).pixels, before), "resultado travado mantido"
    other = json.loads((out / "pages/Capítulo 001/002.png.render.json").read_text("utf-8"))
    assert other["settings"]["profile"]["id"] == "neutral"
    # --lines só pode mudar as quebras; texto diferente é recusado na renderização.
    assert run_cli("visual", "set", str(out), unit, "--mark", "pending").returncode == 0
    res = run_cli("visual", "set", str(out), unit, "--mark", "approved",
                  "--lines", "tradução:\\npage 1 ok")  # fmt: skip
    assert res.returncode == 0, res.stderr
    rp.render_project(out, options=V9)
    unit_doc = json.loads(doc_path.read_text("utf-8"))["units"][0]
    assert unit_doc["state"] == "rendered", unit_doc["reasons"]
    assert [ln["text"] for ln in unit_doc["layout"]["lines"]] == ["tradução:", "page 1 ok"]
    refused = run_cli("visual", "set", str(out), unit, "--lines", "outro texto qualquer")
    assert refused.returncode != 0 and "review set --translation" in refused.stderr
    # Arquivo editado à mão com palavras diferentes: a renderização também recusa.
    vr_path = out / "visual-review.json"
    review = json.loads(vr_path.read_text(encoding="utf-8"))
    review["pages"][unit.split("/")[0]]["units"][unit]["lines"] = "outro texto qualquer"
    vr_path.write_text(json.dumps(review, ensure_ascii=False), encoding="utf-8")
    rp.render_project(out, options=V9)
    unit_doc = json.loads(doc_path.read_text("utf-8"))["units"][0]
    assert unit_doc["state"] == "preserved" and unit_doc["reasons"] == ["visual_lines_mismatch"]


def test_approved_mark_clears_soft_review_reasons(tmp_path: Path) -> None:
    from mcp_translate_img.render.review import load_visual_review, set_override, unit_basis

    image, units = make_page((800, 600), [
        Bubble(["THE NEXT DAY"], (400, 300), "no dia seguinte", shape="none", font_size=34),
    ], art="gradient")  # fmt: skip
    src = tmp_path / "in" / "page.png"
    src.parent.mkdir()
    src.write_bytes(png_bytes(image))
    doc = translation_doc(image, units, path="page.png")
    tr = tmp_path / "t.json"
    tr.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out"
    render_image(src, tr, out, options=V9)
    first = json.loads((out / "page.render.json").read_text("utf-8"))["units"][0]
    assert first["state"] == "review" and "no_bubble_found" in first["reasons"]
    review = load_visual_review(out / "visual-review.json")  # ausente → vazio
    page = doc["pages"][0] if "pages" in doc else doc["page"]
    basis = unit_basis(units[0], "no dia seguinte")
    set_override(review, page["id"], page["sha256"], units[0]["id"], basis, {"mark": "approved"})
    (out / "visual-review.json").write_text(json.dumps(review), encoding="utf-8")
    render_image(src, tr, out, options=V9, overwrite=True)
    second = json.loads((out / "page.render.json").read_text("utf-8"))["units"][0]
    assert second["state"] == "rendered" and second["reasons"] == []


def test_lama_experimental_needs_explicit_file_and_consent(tmp_path: Path) -> None:
    """004-D §21: LaMa experimental só com arquivo informado, SHA fixado e consentimento."""
    import os

    from mcp_translate_img.render.inpaint_models import InpaintModelError, load_provider

    with pytest.raises(InpaintModelError, match="experimental"):
        load_provider("lama-experimental", None)
    with pytest.raises(InpaintModelError, match="experimental"):
        load_provider("lama-experimental", None, experimental_path=tmp_path / "x.onnx")
    fake = tmp_path / "x.onnx"
    fake.write_bytes(b"nao e um modelo")
    with pytest.raises(InpaintModelError, match="SHA-256"):
        load_provider("lama-experimental", None, experimental_path=fake, accept_experimental=True)
    real = os.environ.get("TRANSLATE_IMG_LAMA_MODEL")
    if not real:
        pytest.skip("modelo LaMa experimental não informado (TRANSLATE_IMG_LAMA_MODEL)")
    provider = load_provider("lama-experimental", None, experimental_path=Path(real),
                             accept_experimental=True)  # fmt: skip
    soft = _migan_case(tmp_path, "soft", "gradient",
                       make_options(profile="pt-BR-v9", inpainting=provider,
                                    clean_method="ai"))  # fmt: skip
    unit = soft["units"][0]
    assert unit["clean"]["method"] == "ai", unit["reasons"]
    assert "ai_inpainting" in unit["reasons"] and "experimental_model" in unit["reasons"]


def test_sfx_typography_effects_are_editable_and_stay_inside_the_area(
    translated: tuple[Path, Path, FakeEngine],
) -> None:
    """004-D §25: contorno, sombra, curvatura e perspectiva por unidade; a camada
    continua obrigada a caber na área (senão, original e text_clipped)."""
    work, out, _engine = translated
    originals = _hash_tree(work)
    rp.render_project(out, options=V9)
    _pid, unit = _page_and_unit(out)
    doc_path = out / "pages/Capítulo 001/001.png.render.json"
    plain = json.loads(doc_path.read_text("utf-8"))["units"][0]
    res = run_cli("visual", "set", str(out), unit, "--mark", "approved", "--outline", "3",
                  "--shadow", '{"dx": 2, "dy": 2, "color": "#303030"}',
                  "--curve", "0.15", "--perspective", "0.2")  # fmt: skip
    assert res.returncode == 0, res.stderr
    rp.render_project(out, options=V9)
    styled = json.loads(doc_path.read_text("utf-8"))["units"][0]
    assert styled["colors"]["effects"] == {
        "outline": 3, "shadow": {"dx": 2, "dy": 2, "color": "#303030"},
        "curve": 0.15, "perspective": 0.2,
    }  # fmt: skip
    if styled["state"] == "rendered":
        assert styled["text_bbox"] != plain["text_bbox"], "efeito muda a camada de texto"
    else:  # efeito grande demais para a área: original preservado, nunca máscara maior
        assert any(r.startswith("text_clipped") for r in styled["reasons"])
    # Arquivo editado à mão com valor fora da faixa: recusado na leitura.
    bad = run_cli("visual", "set", str(out), unit, "--curve", "3")
    assert bad.returncode != 0
    assert _hash_tree(work) == originals, "originais intactos"


def _hash_tree(root: Path) -> dict[str, str]:
    import hashlib

    return {p.as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}  # fmt: skip


def test_complement_keeps_the_original_and_draws_only_in_the_given_area(
    translated: tuple[Path, Path, FakeEngine],
) -> None:
    """004-D §26: marca 'complement' exige área; nada é removido; pixels fora da área
    desenhada continuam idênticos ao original."""
    work, out, _engine = translated
    rp.render_project(out, options=V9)
    _pid, unit = _page_and_unit(out)
    doc_path = out / "pages/Capítulo 001/001.png.render.json"
    original = load_raster(work / "Capítulo 001/001.png").pixels
    res = run_cli("visual", "set", str(out), unit, "--mark", "complement")
    assert res.returncode == 0, res.stderr
    rp.render_project(out, options=V9)
    unit_doc = json.loads(doc_path.read_text("utf-8"))["units"][0]
    assert unit_doc["state"] == "preserved" and unit_doc["reasons"] == ["complement_needs_area"]
    area = [[20, 20], [400, 20], [400, 110], [20, 110]]
    res = run_cli("visual", "set", str(out), unit, "--area", json.dumps(area))
    assert res.returncode == 0, res.stderr
    rp.render_project(out, options=V9)
    unit_doc = json.loads(doc_path.read_text("utf-8"))["units"][0]
    assert unit_doc["complement"] is True and unit_doc["masks"]["removal"]["pixels"] == 0
    assert "complementary_translation" in unit_doc["reasons"]
    result = load_raster(out / "chapters/Capítulo 001/001.png").pixels
    inside = np.zeros(original.shape[:2], bool)
    inside[20:111, 20:401] = True
    changed = np.any(result != original, axis=2)
    assert changed.any() and not (changed & ~inside).any(), "só a área desenhada muda"
