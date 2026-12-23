"""004-D §27-§29: união virtual de 3+ imagens (cadeias).

Um balão sintético atravessa três arquivos: a imagem do meio é curta e tem texto
nas duas bordas. OCR falso por tamanho de imagem; frases inventadas.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from mcp_translate_img.render import project as rp
from mcp_translate_img.render.raster import load_raster
from mcp_translate_img.translation import project as pj
from mcp_translate_img.virtual import VirtualSettings, chain_window, plan_chain
from tests.render_synthetic import font
from tests.test_analysis import FakeDetector, FakeEngine
from tests.test_render_io import V9, DictProvider
from tests.test_safe_output import snapshot
from tests.test_virtual_union import _entry, _region

W, HA, HB, HC, HD = 400, 600, 200, 700, 500
KA = 320  # janela mínima
TOP = HA - KA  # y da janela no canvas
LINES = [("WE", 300), ("SAIL", 340), ("AT", 380), ("NOON", 420), ("WITH", 460),
         ("THE TIDE", 500)]  # fmt: skip
WINDOW = (W, KA + HB + KA)  # 840
SENTENCE = "WE SAIL AT NOON WITH THE TIDE"


def _work(root: Path) -> Path:
    folder = root / "Obra" / "Cap-1"
    folder.mkdir(parents=True)
    canvas = Image.new("RGB", (W, HA + HB + HC), (96, 120, 140))
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((70, TOP + 270, 330, TOP + 560), fill="white", outline="black", width=4)
    for text, y in LINES:
        draw.text((150, TOP + y), text, fill="black", font=font(24))
    canvas.crop((0, 0, W, HA)).save(folder / "001.png")
    canvas.crop((0, HA, W, HA + HB)).save(folder / "002.png")
    canvas.crop((0, HA + HB, W, HA + HB + HC)).save(folder / "003.png")
    Image.new("RGB", (W, HD), (96, 120, 140)).save(folder / "004.png")
    return root / "Obra"


def _tables() -> dict[tuple[int, int], list[Any]]:
    return {
        (W, HA): [_region("r001", 140, HA - 20, 120, 20, "WE", conf=0.4)],
        (W, HB): [
            _region("r001", 140, 0, 120, 10, "E", conf=0.3),
            _region("r002", 140, 20, 120, 30, "SAIL"),
            _region("r003", 140, 60, 120, 30, "AT"),
            _region("r004", 140, 100, 120, 30, "NOON"),
            _region("r005", 140, 140, 120, 30, "WITH"),
            _region("r006", 140, 180, 120, 20, "TH", conf=0.4),
        ],
        (W, HC): [_region("r001", 140, 0, 120, 10, "E TIDE", conf=0.3)],
        (W, HD): [_region("r001", 120, 200, 160, 30, "THE END.")],
        WINDOW: [_region(f"r{i + 1:03d}", 140, y, 120, 30, t) for i, (t, y) in enumerate(LINES)],
    }


def _run(work: Path, out: Path, engine: FakeEngine) -> pj.ProjectReport:
    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en", style_id="pt-BR-v9")
    table = {SENTENCE: "PARTIMOS AO MEIO-DIA COM A MARÉ", "THE END.": "FIM."}
    return pj.run_project(work, out, opts, engine=engine, detector=FakeDetector(),
                          provider=DictProvider(table))  # fmt: skip


def _manifest(out: Path) -> dict[str, Any]:
    return dict(json.loads((out / "project.json").read_text(encoding="utf-8")))


def test_plan_chain_limits_and_window() -> None:
    a = _entry(W, HA, [("g001", 140, HA - 20, 120, 20)])
    b = _entry(W, HB, [("g001", 140, 0, 120, HB)])
    c = _entry(W, HC, [("g001", 140, 0, 120, 10)])
    plan, diag = plan_chain([a, b, c], VirtualSettings())
    assert diag is None and plan is not None
    assert [p.file_rows for p in plan.parts] == [(HA - KA, HA), (0, HB), (0, KA)]
    assert plan.seams == (KA, KA + HB) and plan.height == WINDOW[1]
    arrays = [np.full((h, W, 3), i, np.uint8) for i, h in enumerate((HA, HB, HC))]
    window = chain_window(arrays, plan)
    assert window.shape == (WINDOW[1], W, 3)
    assert (window[KA : KA + HB] == 1).all() and (window[KA + HB :] == 2).all()
    # Limites: número de imagens, área (memória), largura e meio sem texto nas bordas.
    assert plan_chain([a, b, c], VirtualSettings(max_images=2))[0] is None
    small = VirtualSettings(max_window_pixels=W * 500)
    assert plan_chain([a, b, c], small)[1]["reason"] == "window_too_large"  # type: ignore[index]
    wide = _entry(W + 10, HB, [("g001", 140, 0, 120, HB)])
    assert plan_chain([a, wide, c], VirtualSettings())[1]["reason"] == "width_mismatch"  # type: ignore[index]
    quiet = _entry(W, HB, [("g001", 140, 50, 120, 30)])
    assert plan_chain([a, quiet, c], VirtualSettings()) == (None, None)
    tall = _entry(W, 5000, [("g001", 140, 0, 120, 5000)])
    assert plan_chain([a, tall, c], VirtualSettings()) == (None, None), "meio inteiro na janela"


def test_three_images_one_virtual_unit_rendered_in_each_file(tmp_path: Path) -> None:
    work = _work(tmp_path)
    out = tmp_path / "saida"
    engine = FakeEngine(_tables())
    _run(work, out, engine)
    manifest = _manifest(out)
    (vpid, ventry), = manifest["virtual"].items()  # fmt: skip
    p1, p2, p3, p4 = (pj.page_id_for(f"Cap-1/00{n}.png") for n in range(1, 5))
    assert ventry["path"] == "Cap-1/001.png+002.png+003.png.virtual"
    assert ventry["pages"] == [p1, p2, p3] and ventry["units"] == 1
    assert [p["file_rows"] for p in ventry["parts"]] == [[HA - KA, HA], [0, HB], [0, KA]]
    for pid in (p1, p2, p3):
        assert set(manifest["pages"][pid]["virtual_merged"].values()) == {vpid}
    assert "virtual_merged" not in manifest["pages"][p4]
    assert manifest["seams"][f"{p1}|{p2}"]["chain"] == 3
    assert manifest["seams"][f"{p2}|{p3}"]["virtual_page"] == vpid
    vdoc = json.loads((out / "virtual" / f"{ventry['path']}.translation.json").read_text("utf-8"))
    (unit,) = vdoc["units"]
    assert unit["source_text"] == SENTENCE, "uma única tradução efetiva, sem duplicação"
    # Retomada: nada é relido.
    calls = engine.calls
    _run(work, out, engine)
    assert engine.calls == calls
    # Renderização distribuída: cada arquivo muda só nas suas linhas; originais intactos.
    before = snapshot(work)
    report = rp.render_project(out, options=V9)
    assert snapshot(work) == before
    assert not report.failed and not report.virtual_dropped
    manifest = _manifest(out)
    rows = {p1: slice(HA - KA, HA), p2: slice(0, HB), p3: slice(0, KA)}
    for pid, band in rows.items():
        record = manifest["pages"][pid]["render"]
        assert vpid in record["virtual_applied"], pid
        doc = json.loads((out / record["render_file"]).read_text("utf-8"))
        assert doc["check"]["ok"] and doc["check"]["changed_outside_authorized"] == 0
        original = load_raster(work / manifest["pages"][pid]["path"]).pixels
        rendered = np.asarray(Image.open(out / record["output"]).convert("RGB"))
        assert rendered.shape == original.shape
        changed = (rendered != original).any(axis=2)
        outside = changed.copy()
        outside[band] = False
        assert not outside.any()
    assert any((np.asarray(Image.open(out / manifest["pages"][p2]["render"]["output"]))
                != load_raster(work / "Cap-1/002.png").pixels).any(axis=2).ravel())  # fmt: skip
    status = rp.render_status(out, verify=True)
    assert all(row["current"] for row in status["pages"])


def test_chain_can_be_limited_to_pairs(tmp_path: Path) -> None:
    """max_images=2 (configurável) volta ao comportamento do 004-C: só pares."""
    from mcp_translate_img.translation import virtual_project as vp

    work = _work(tmp_path)
    out = tmp_path / "saida"
    engine = FakeEngine(_tables())
    original = vp.VirtualSettings
    try:
        vp.VirtualSettings = lambda **kw: original(max_images=2, **kw)  # type: ignore[misc,assignment]
        _run(work, out, engine)
    finally:
        vp.VirtualSettings = original  # type: ignore[misc]
    assert not any("+003.png" in v["path"] and "001.png+" in v["path"]
                   for v in _manifest(out).get("virtual", {}).values())  # fmt: skip


def _chain_project(tmp_path: Path) -> tuple[Path, Path, FakeEngine]:
    work = _work(tmp_path)
    out = tmp_path / "saida"
    engine = FakeEngine(_tables())
    _run(work, out, engine)
    return work, out, engine


def test_failure_in_the_middle_file_reverts_every_part(tmp_path: Path, monkeypatch: Any) -> None:
    """§29: parte recusada no arquivo do meio → a união sai dos três (nunca parcial)."""
    from mcp_translate_img.render import page as page_mod

    _work_dir, out, _engine = _chain_project(tmp_path)
    original = page_mod._apply_patches

    def refuse_middle(final: Any, authorized: Any, patches: Any, alerts: list[str]) -> Any:
        if final.shape[0] == HB:
            return [], [p.virtual_id for p in patches]
        return original(final, authorized, patches, alerts)

    monkeypatch.setattr(page_mod, "_apply_patches", refuse_middle)
    report = rp.render_project(out, options=V9)
    manifest = _manifest(out)
    (vpid, ventry), = manifest["virtual"].items()  # fmt: skip
    assert report.virtual_dropped == [vpid]
    for pid in ventry["pages"]:
        assert vpid not in (manifest["pages"][pid]["render"].get("virtual_applied") or {})
    status = rp.render_status(out, verify=True)
    assert all(row["current"] for row in status["pages"])


def test_interruption_mid_chain_is_flagged_blocks_export_and_recovers(
    tmp_path: Path, monkeypatch: Any
) -> None:
    import pytest

    _work_dir, out, _engine = _chain_project(tmp_path)
    real = rp._render_entry
    calls: list[str] = []

    def stop_after_two(*args: Any, **kw: Any) -> str:
        if len(calls) == 2:
            raise KeyboardInterrupt
        calls.append(args[2])
        return real(*args, **kw)

    monkeypatch.setattr(rp, "_render_entry", stop_after_two)
    with pytest.raises(KeyboardInterrupt):
        rp.render_project(out, options=V9)
    monkeypatch.setattr(rp, "_render_entry", real)
    status = rp.render_status(out)
    assert status["virtual"][0]["pending"] is True
    with pytest.raises(rp.ExportBlockedError):
        rp.export_rendered_project(out, tmp_path / "x.cbz", fmt="cbz", mode="automatic")
    report = rp.render_project(out, options=V9)
    assert not report.virtual_dropped
    status = rp.render_status(out, verify=True)
    assert status["virtual"][0]["pending"] is False
    assert all(row["current"] and "virtual_problem" not in row for row in status["pages"])
