"""F6: balão criado à mão numa área marcada (texto lido ou escrito pelo usuário).

Frases inventadas; nenhuma obra real.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_translate_img import editor
from mcp_translate_img.render import project as rp
from mcp_translate_img.translation.review import _check_page
from tests.test_analysis import FakeEngine
from tests.test_checkpoint_004a import _first, _refresh, work_out  # noqa: F401
from tests.test_render_io import V9
from tests.test_safe_output import snapshot


def _digest(out: Path, pid: str) -> str:
    return str(editor.page_structure(out, pid)["digest"])


def test_added_unit_is_translated_rendered_and_removable(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    work, out, engine = work_out
    originals = snapshot(work)
    pid, _unit = _first(out)
    before = len(editor.list_units(out, pid))
    box = {"x": 10, "y": 10, "width": 120, "height": 50}
    done = editor.add_unit(out, pid, box, "WE MUST GO", expected_digest=_digest(out, pid),
                           translation="Precisamos ir")  # fmt: skip
    uid = done["unit_id"]
    assert uid == f"{pid}/m001"
    _refresh(work, out, engine, pid)
    units = editor.list_units(out, pid)
    assert len(units) == before + 1
    view = next(u for u in units if u["id"] == uid)
    assert view["layers"]["ocr_raw"] == "WE MUST GO"
    assert view["layers"]["effective"] == "Precisamos ir"
    assert view["bbox"] == box

    rp.render_project(out, options=V9)
    doc = next((out / "pages").rglob("*.render.json"))
    for path in (out / "pages").rglob("*.render.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if any(o["unit_id"] == uid for o in data["units"]):
            doc = path
    data = json.loads(doc.read_text(encoding="utf-8"))
    outcome = next(o for o in data["units"] if o["unit_id"] == uid)
    assert outcome["state"] in ("rendered", "review"), outcome
    assert data["check"]["ok"] and data["check"]["changed_outside_authorized"] == 0

    second = editor.add_unit(out, pid, box, "AGAIN", expected_digest=_digest(out, pid))
    assert second["unit_id"] == f"{pid}/m002"
    editor.remove_added_unit(out, uid, expected_digest=_digest(out, pid))
    _refresh(work, out, engine, pid)
    ids = [u["id"] for u in editor.list_units(out, pid)]
    assert uid not in ids and f"{pid}/m002" in ids
    assert snapshot(work) == originals, "originais intactos"


def test_added_unit_validation(work_out: tuple[Path, Path, FakeEngine]) -> None:  # noqa: F811
    _work, out, _engine = work_out
    pid, unit = _first(out)
    with pytest.raises(editor.InputValidationError, match="sai da imagem"):
        editor.add_unit(out, pid, {"x": 0, "y": 0, "width": 99999, "height": 10}, "X",
                        expected_digest=_digest(out, pid))  # fmt: skip
    with pytest.raises(editor.EditConflictError):
        editor.add_unit(out, pid, {"x": 0, "y": 0, "width": 20, "height": 20}, "X",
                        expected_digest="0" * 16)  # fmt: skip
    with pytest.raises(editor.InputValidationError, match="não é um balão criado"):
        editor.remove_added_unit(out, unit["id"], expected_digest=_digest(out, pid))
    bad = [
        {"add": [{"id": "g001", "bbox": {"x": 0, "y": 0, "width": 9, "height": 9}, "text": "A"}]},
        {"add": [{"id": "m1", "bbox": {"x": 0, "y": 0, "width": 2, "height": 9}, "text": "A"}]},
        {"add": [{"id": "m1", "bbox": {"x": 0, "y": 0, "width": 9, "height": 9}, "text": " "}]},
    ]
    for page in bad:
        with pytest.raises(Exception, match="add"):
            _check_page("p", page)


def test_page_cuts_remove_bands_only_from_the_output(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    """✂ Cortar faixa: a imagem traduzida perde a faixa; o original e a checagem não mudam."""
    from PIL import Image

    work, out, _engine = work_out
    originals = snapshot(work)
    pid, _unit = _first(out)
    rp.render_project(out, options=V9)
    doc_path = next(
        p for p in (out / "pages").rglob("*.render.json")
        if json.loads(p.read_text(encoding="utf-8"))["page"]["id"] == pid
    )  # fmt: skip
    height = json.loads(doc_path.read_text(encoding="utf-8"))["page"]["height"]
    done = editor.set_page_cuts(out, pid, [[10, 30], [25, 40], [height - 5, height]])
    assert done["cuts"] == [[10, 40], [height - 5, height]], "faixas unidas e ordenadas"
    assert editor.page_cuts(out, pid) == done["cuts"]
    rp.render_project(out, options=V9)
    doc = json.loads(doc_path.read_text(encoding="utf-8"))
    assert doc["check"]["ok"] and doc["check"]["changed_outside_authorized"] == 0
    assert doc["output"]["cuts"] == done["cuts"]
    with Image.open(out / doc["output"]["file"]) as img:
        assert img.height == height - 35 == doc["output"]["height"]
    assert rp.render_status(out, verify=True)["pages"], "status continua legível"
    with pytest.raises(editor.InputValidationError, match="inteira"):
        editor.set_page_cuts(out, pid, [[0, height]])
    with pytest.raises(editor.InputValidationError, match="altura"):
        editor.set_page_cuts(out, pid, [[0, height + 9]])
    assert editor.set_page_cuts(out, pid, [])["cuts"] == []
    assert snapshot(work) == originals, "originais intactos"


def test_approving_a_suspect_reading_confirms_it(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quem aprova olhou a imagem: a aprovação confirma a leitura suspeita do OCR."""
    _work, out, _engine = work_out
    _pid, unit = _first(out)
    real = editor._translation

    def suspect(project: Path, manifest: object, page_id: str) -> dict[str, object]:
        data = real(project, manifest, page_id)  # type: ignore[arg-type]
        for u in data["units"]:
            if u["id"] == unit["id"]:
                u["source_suspect"] = True
        return data

    monkeypatch.setattr(editor, "_translation", suspect)
    done = editor.approve(out, unit["id"], expected_revision=unit["revision"])
    assert done["revision"] == unit["revision"] + 1
    monkeypatch.undo()
    view = editor.get_unit(out, unit["id"])
    assert view["layers"]["ocr_corrected"] == view["layers"]["ocr_raw"]
    assert view["approval_state"] == "valid"


def test_page_done_mark_is_listed_and_reversible(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    """🏁 Concluir página: só uma marcação; aparece na lista e pode ser retirada."""
    work, out, _engine = work_out
    originals = snapshot(work)
    pid, _unit = _first(out)
    assert editor.set_page_done(out, pid, True)["done"]
    row = next(p for p in editor.list_pages(out) if p["page_id"] == pid)
    assert row["done"]
    rp.render_project(out, options=V9)  # a marcação não atrapalha a renderização
    assert editor.set_page_done(out, pid, False)["done"] is None
    assert not next(p for p in editor.list_pages(out) if p["page_id"] == pid)["done"]
    assert snapshot(work) == originals


def test_force_flag_is_saved_through_the_editor(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    """O botão "⚡ Forçar tradução" grava ``force`` e "↺ Não forçar" retira."""
    _work, out, _engine = work_out
    _pid, unit = _first(out)
    done = editor.set_visual(out, unit["id"], {"force": True}, expected_version=0)
    assert done["version"] == 1
    view = editor.get_unit(out, unit["id"])
    assert view["visual"]["fields"]["force"] is True
    editor.set_visual(out, unit["id"], {"force": None}, expected_version=done["version"])
    assert "force" not in editor.get_unit(out, unit["id"])["visual"]["fields"]
