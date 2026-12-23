"""União virtual de imagens consecutivas (004-C §10 a §13, §33).

Arte sintética: um balão desenhado sobre a emenda de duas imagens e cortado
entre elas. O OCR é falso (regiões fixas por tamanho de imagem; a janela tem
tamanho próprio). Frases inventadas.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw

from mcp_translate_img.models import BoundingBox, TextRegion
from mcp_translate_img.render import project as rp
from mcp_translate_img.render.raster import load_raster
from mcp_translate_img.translation import project as pj
from mcp_translate_img.virtual import (
    VirtualSettings,
    merged_groups,
    pixel_digest,
    plan_seam,
    select_crossing,
    virtual_name,
    window_pixels,
)
from tests.render_synthetic import font
from tests.test_analysis import FakeDetector, FakeEngine
from tests.test_render_io import V9, DictProvider
from tests.test_safe_output import snapshot

W = 400
H1, H2, H3 = 600, 700, 660
WINDOW = (W, 640)  # ka = kb = 320 (mínimo da janela)
LINES = [("WE SAIL AT", 268), ("NOON", 304), ("TODAY", 340)]  # y na janela
SEAM = 320


def _region(rid: str, x: int, y: int, w: int, h: int, text: str, conf: float = 0.95
            ) -> TextRegion:  # fmt: skip
    return TextRegion(id=rid, bbox=BoundingBox(x, y, w, h), text=text, confidence=conf)


def _canvas() -> Image.Image:
    """Página longa com o balão sobre a emenda (y = H1)."""
    image = Image.new("RGB", (W, H1 + H2), (96, 120, 140))
    draw = ImageDraw.Draw(image)
    top = H1 - SEAM  # janela começa aqui
    draw.ellipse((90, top + 230, 310, top + 410), fill="white", outline="black", width=4)
    for text, y in LINES:
        draw.text((140, top + y), text, fill="black", font=font(26))
    return image


def _ocr_tables(*, crossing: str = "NOON") -> dict[tuple[int, int], list[TextRegion]]:
    top = H1 - SEAM
    return {
        (W, H1): [
            _region("r001", 130, top + 268, 140, 30, "WE SAIL AT"),
            _region("r002", 130, top + 304, 140, SEAM - 304, "NO", conf=0.4),
        ],
        (W, H2): [
            _region("r001", 130, 0, 140, 334 - SEAM, "ON", conf=0.4),
            _region("r002", 130, 340 - SEAM, 140, 30, "TODAY"),
        ],
        (W, H3): [_region("r001", 120, 300, 160, 30, "THE TIDE TURNS.")],
        WINDOW: [
            _region("r001", 130, 268, 140, 30, "WE SAIL AT"),
            _region("r002", 130, 304, 140, 30, crossing),
            _region("r003", 130, 340, 140, 30, "TODAY"),
        ],
    }


def _work(root: Path, *, width2: int = W) -> Path:
    folder = root / "Obra" / "Cap-1"
    folder.mkdir(parents=True)
    canvas = _canvas()
    canvas.crop((0, 0, W, H1)).save(folder / "001.png")
    second = canvas.crop((0, H1, W, H1 + H2))
    if width2 != W:
        second = second.resize((width2, H2))
    second.save(folder / "002.png")
    Image.new("RGB", (W, H3), (96, 120, 140)).save(folder / "003.png")
    return root / "Obra"


def _run(work: Path, out: Path, engine: FakeEngine, **kw: Any) -> pj.ProjectReport:
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en",
                             style_id="pt-BR-v9", **kw)  # fmt: skip
    table = {"WE SAIL AT NOON TODAY": "PARTIMOS AO MEIO-DIA DE HOJE"}
    return pj.run_project(work, out, opts, engine=engine, detector=FakeDetector(),
                          provider=DictProvider(table))  # fmt: skip


def _manifest(out: Path) -> dict[str, Any]:
    return dict(json.loads((out / "project.json").read_text(encoding="utf-8")))


def _units(out: Path, name: str) -> list[dict[str, Any]]:
    doc = json.loads((out / "pages" / "Cap-1" / f"{name}.translation.json").read_text("utf-8"))
    return list(doc["units"])


@pytest.fixture
def project(tmp_path: Path) -> tuple[Path, Path, FakeEngine]:
    work = _work(tmp_path)
    out = tmp_path / "saida"
    engine = FakeEngine(_ocr_tables())
    _run(work, out, engine)
    return work, out, engine


# --------------------------------------------------------------- núcleo


def _entry(width: int, height: int, groups: list[tuple[str, int, int, int, int]]
           ) -> dict[str, Any]:  # fmt: skip
    return {"width": width, "height": height,
            "groups": [{"id": g, "bbox": {"x": x, "y": y, "width": w, "height": h},
                        "text_joined": "WE SAIL AT NOON", "language": {"language": "en"}}
                       for g, x, y, w, h in groups]}  # fmt: skip


def test_plan_requires_edge_text_and_equal_width() -> None:
    settings = VirtualSettings()
    a = _entry(W, 600, [("g001", 130, 548, 140, 52)])
    b = _entry(W, 700, [("g001", 130, 0, 140, 50)])
    plan, diag = plan_seam(a, b, settings)
    assert plan is not None and diag is None
    assert (plan.ka, plan.kb, plan.seam_y) == (320, 320, 320)
    assert plan.to_dict()["a_rows"] == [280, 600]
    inner = _entry(W, 600, [("g001", 130, 100, 140, 52)])
    assert plan_seam(inner, _entry(W, 700, []), settings) == (None, None)
    plan, diag = plan_seam(a, _entry(W + 20, 700, [("g001", 130, 0, 140, 50)]), settings)
    assert plan is None and diag is not None and diag["reason"] == "width_mismatch"
    assert diag["flagged"] == {"a": ["g001"], "b": ["g001"]}


def test_window_is_bounded_and_digest_tracks_pixels() -> None:
    settings = VirtualSettings(max_window=400)
    a = _entry(W, 3000, [("g001", 0, 2000, 10, 1000)])
    b = _entry(W, 3000, [])
    plan, _ = plan_seam(a, b, settings)
    assert plan is not None and plan.ka == 400 and plan.kb == 400
    pa = np.zeros((3000, W, 3), np.uint8)
    pb = np.full((3000, W, 3), 9, np.uint8)
    window = window_pixels(pa, pb, plan)
    assert window.shape == (800, W, 3)
    assert pixel_digest(window) != pixel_digest(window[::-1].copy())
    with pytest.raises(ValueError, match="largura"):
        window_pixels(pa, np.zeros((3000, W + 1, 3), np.uint8), plan)


def test_crossing_needs_continuity_and_plausible_text() -> None:
    settings = VirtualSettings()
    a = _entry(W, 600, [("g001", 130, 548, 140, 52)])
    b = _entry(W, 700, [("g001", 130, 0, 140, 50)])
    plan, _ = plan_seam(a, b, settings)
    assert plan is not None
    window = _entry(W, 640, [("g001", 130, 268, 140, 100), ("g002", 10, 300, 40, 60)])
    found = select_crossing(window, plan, a, b, settings)
    assert found.groups == ["g001"]
    assert found.uncertain == [{"group_id": "g002", "reason": "sem continuidade com a borda"}]
    window["groups"][0]["text_joined"] = "QXZJ WQPR"
    found = select_crossing(window, plan, a, b, settings)
    assert not found.groups and "implausível" in found.uncertain[0]["reason"]
    assert merged_groups(a, plan.a_offset, [(130, 268, 140, 100)], 640, 0.3) == ["g001"]
    assert merged_groups(b, plan.b_offset, [(130, 268, 140, 100)], 640, 0.3) == ["g001"]
    assert virtual_name("Cap/001.png", "Cap/002.png") == "Cap/001.png+002.png.virtual"


# --------------------------------------------------------------- projeto


def test_virtual_unit_single_translation_and_merged_pages(
    project: tuple[Path, Path, FakeEngine],
) -> None:
    _work, out, _engine = project
    manifest = _manifest(out)
    (vpid, ventry), = manifest["virtual"].items()  # fmt: skip
    assert ventry["path"] == "Cap-1/001.png+002.png.virtual"
    assert ventry["state"] in ("translated", "needs_review") and ventry["units"] == 1
    p1, p2 = (pj.page_id_for(f"Cap-1/{n}") for n in ("001.png", "002.png"))
    assert ventry["pages"] == [p1, p2]
    assert manifest["pages"][p1]["virtual_merged"] == {"g001": vpid}
    assert set(manifest["pages"][p2]["virtual_merged"].values()) == {vpid}
    assert _units(out, "001.png") == [] and _units(out, "002.png") == []
    vdoc = json.loads((out / "virtual" / f"{ventry['path']}.translation.json").read_text("utf-8"))
    (unit,) = vdoc["units"]
    assert unit["id"] == f"{vpid}/g001"
    assert unit["source_text"] == "WE SAIL AT NOON TODAY"
    assert unit["final_translation"] or unit["styled_translation"]
    parts = vdoc["virtual"]["parts"]
    assert [p["file_rows"] for p in parts] == [[280, 600], [0, 320]]
    assert manifest["seams"][f"{p1}|{p2}"]["status"] == "virtual"
    exported = (out / "exports" / "Cap-1" / "capitulo.txt").read_text(encoding="utf-8")
    assert "união virtual" in exported


def test_rerun_reuses_everything(project: tuple[Path, Path, FakeEngine]) -> None:
    work, out, engine = project
    calls = engine.calls
    report = _run(work, out, engine)
    assert engine.calls == calls, "nem as páginas nem a janela foram relidas"
    assert len(report.reused) == 3


def test_render_distributes_parts_and_checks_each_file(
    project: tuple[Path, Path, FakeEngine], tmp_path: Path
) -> None:
    work, out, _engine = project
    before = snapshot(work)
    report = rp.render_project(out, options=V9)
    assert snapshot(work) == before, "originais intactos"
    assert not report.failed and not report.virtual_dropped
    manifest = _manifest(out)
    (vpid, ventry), = manifest["virtual"].items()  # fmt: skip
    p1, p2 = ventry["pages"]
    for pid, rows in ((p1, slice(280, 600)), (p2, slice(0, 320))):
        record = manifest["pages"][pid]["render"]
        assert vpid in record["virtual_applied"]
        doc = json.loads((out / record["render_file"]).read_text("utf-8"))
        assert doc["check"]["ok"] and doc["check"]["changed_outside_authorized"] == 0
        original = load_raster(work / manifest["pages"][pid]["path"]).pixels
        rendered = np.asarray(Image.open(out / record["output"]).convert("RGB"))
        assert rendered.shape == original.shape, "mesmas dimensões, sem redimensionar"
        changed = (rendered != original).any(axis=2)
        assert changed[rows].any(), "a parte da unidade virtual foi aplicada"
        outside = changed.copy()
        outside[rows] = False
        assert not outside.any(), "nada muda fora das linhas da janela"
    status = rp.render_status(out, verify=True)
    assert all(row["current"] for row in status["pages"])
    assert status["virtual"][0]["pending"] is False
    rp.export_rendered_project(out, tmp_path / "exp", fmt="images", mode="automatic")
    exported = sorted(p.name for p in (tmp_path / "exp").rglob("*.png"))
    assert exported == ["001.png", "002.png", "003.png"], "exportação separada por arquivo"


def test_editing_virtual_unit_invalidates_only_its_pages(
    project: tuple[Path, Path, FakeEngine],
) -> None:
    work, out, engine = project
    rp.render_project(out, options=V9)
    manifest = _manifest(out)
    (vpid, _ventry), = manifest["virtual"].items()  # fmt: skip
    from mcp_translate_img import editor

    editor.edit_translation(out, f"{vpid}/g001", "ZARPAMOS AO MEIO-DIA", expected_revision=0)
    _run(work, out, engine)
    report = rp.render_project(out, options=V9)
    names = sorted(Path(n).name for n in report.rendered)
    assert names == ["001.png", "002.png"], "só as duas imagens do par são refeitas"
    assert [Path(n).name for n in report.reused] == ["003.png"]


def test_pair_failure_reverts_the_other_side(
    project: tuple[Path, Path, FakeEngine], monkeypatch: pytest.MonkeyPatch
) -> None:
    _work, out, _engine = project
    from mcp_translate_img.render import page as page_mod

    original = page_mod._apply_patches

    def refuse_second(final: Any, authorized: Any, patches: Any, alerts: list[str]) -> Any:
        if final.shape[0] == H2:  # a segunda imagem recusa a sua parte
            return [], [p.virtual_id for p in patches]
        return original(final, authorized, patches, alerts)

    monkeypatch.setattr(page_mod, "_apply_patches", refuse_second)
    report = rp.render_project(out, options=V9)
    manifest = _manifest(out)
    (vpid, ventry), = manifest["virtual"].items()  # fmt: skip
    assert report.virtual_dropped == [vpid]
    assert ventry["render"]["dropped"] is True
    for pid in ventry["pages"]:
        assert vpid not in (manifest["pages"][pid]["render"].get("virtual_applied") or {})
    vdoc = json.loads((out / ventry["render"]["render_file"]).read_text("utf-8"))
    assert all(u["state"] == "preserved" for u in vdoc["units"])
    monkeypatch.setattr(page_mod, "_apply_patches", original)
    again = rp.render_project(out, options=V9)
    assert not again.virtual_dropped and "Cap-1/001.png" in again.reused
    third = rp.render_project(out, options=V9)
    assert len(third.reused) == 3, "recusa lembrada: nada é refeito"
    status = rp.render_status(out, verify=True)
    assert all(row["current"] for row in status["pages"])


def test_interruption_between_sides_is_flagged_and_recovered(
    project: tuple[Path, Path, FakeEngine],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _work, out, _engine = project
    real = rp._render_entry
    calls: list[str] = []

    def stop_after_first(*args: Any, **kw: Any) -> str:
        if calls:
            raise KeyboardInterrupt
        calls.append(args[2])
        return real(*args, **kw)

    monkeypatch.setattr(rp, "_render_entry", stop_after_first)
    with pytest.raises(KeyboardInterrupt):
        rp.render_project(out, options=V9)
    monkeypatch.setattr(rp, "_render_entry", real)
    status = rp.render_status(out)
    assert status["virtual"][0]["pending"] is True
    assert any("incompleta" in str(r.get("virtual_problem")) for r in status["pages"])
    with pytest.raises(rp.ExportBlockedError):
        rp.export_rendered_project(out, tmp_path / "x.cbz", fmt="cbz", mode="automatic")
    report = rp.render_project(out, options=V9)
    assert not report.virtual_dropped
    status = rp.render_status(out, verify=True)
    assert status["virtual"][0]["pending"] is False
    assert all(row["current"] and "virtual_problem" not in row for row in status["pages"])


def test_width_mismatch_and_disabled_union_stay_independent(tmp_path: Path) -> None:
    work = _work(tmp_path, width2=W + 20)
    tables = _ocr_tables()
    tables[(W + 20, H2)] = tables.pop((W, H2))
    out = tmp_path / "saida"
    _run(work, out, FakeEngine(tables))
    manifest = _manifest(out)
    assert not [v for v in manifest["virtual"].values() if v.get("state") == "translated"]
    (seam,) = [s for s in manifest["seams"].values() if s.get("reason") == "width_mismatch"]
    assert seam["status"] == "independent" and seam["flagged"]["a"] == ["g001"]
    assert len(_units(out, "001.png")) == 1, "unidade da borda continua na página"


def test_union_can_be_disabled_and_reenabled(project: tuple[Path, Path, FakeEngine]) -> None:
    work, out, engine = project
    _run(work, out, engine, virtual_union=False)
    manifest = _manifest(out)
    assert all(v["state"] == "disabled" for v in manifest["virtual"].values())
    assert all("virtual_merged" not in e for e in manifest["pages"].values())
    assert len(_units(out, "001.png")) == 1 and len(_units(out, "002.png")) >= 1
    _run(work, out, engine)
    manifest = _manifest(out)
    assert [v["state"] for v in manifest["virtual"].values()] in (["translated"],
                                                                  ["needs_review"])  # fmt: skip
    assert _units(out, "001.png") == []


def test_manual_independent_seam(project: tuple[Path, Path, FakeEngine]) -> None:
    work, out, engine = project
    p1 = pj.page_id_for("Cap-1/001.png")
    review = {"schema": "mcp-translate-img/review", "version": 1, "units": {},
              "pages": {p1: {"seam_below": "independent"}}}  # fmt: skip
    (out / "review.json").write_text(json.dumps(review), encoding="utf-8")
    _run(work, out, engine)
    manifest = _manifest(out)
    assert manifest["seams"][f"{p1}|{pj.page_id_for('Cap-1/002.png')}"]["reason"] == "manual"
    assert len(_units(out, "001.png")) == 1


def test_false_continuity_is_not_merged(tmp_path: Path) -> None:
    work = _work(tmp_path)
    tables = _ocr_tables(crossing="XQZT PRKV")
    tables[WINDOW] = [_region("r001", 130, 304, 140, 30, "XQZT PRKV")]
    out = tmp_path / "saida"
    _run(work, out, FakeEngine(tables))
    manifest = _manifest(out)
    (ventry,) = manifest["virtual"].values()
    assert ventry["state"] == "none"
    (seam,) = manifest["seams"].values()
    assert seam["reason"] == "no_crossing_text" and seam["uncertain"]
    assert len(_units(out, "001.png")) == 1


def test_chapter_boundary_is_never_crossed(tmp_path: Path) -> None:
    root = tmp_path / "Obra"
    canvas = _canvas()
    for chapter, (box, name) in {"Cap-1": ((0, 0, W, H1), "009.png"),
                                 "Cap-2": ((0, H1, W, H1 + H2), "001.png")}.items():  # fmt: skip
        (root / chapter).mkdir(parents=True)
        canvas.crop(box).save(root / chapter / name)
    out = tmp_path / "saida"
    _run(root, out, FakeEngine(_ocr_tables()))
    manifest = _manifest(out)
    assert not manifest.get("virtual") and not manifest.get("seams")


def test_coverage_counts_virtual_unit_once(project: tuple[Path, Path, FakeEngine]) -> None:
    from mcp_translate_img.coverage import compute

    _work, out, _engine = project
    rp.render_project(out, options=V9)
    total = compute(out)["total"]
    assert total["units"] == 2, "1 unidade virtual + 1 da terceira imagem"
    assert total["drawn"] >= 1
