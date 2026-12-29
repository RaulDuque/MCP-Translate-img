"""Fase 6: núcleo da interface em janela (sem abrir janela).

As tarefas longas usam uma linha de comando falsa: o teste confere os argumentos
que a interface montaria. A edição usa o contrato real do editor sobre páginas
sintéticas (nenhuma imagem de obra).
"""

from __future__ import annotations

import base64
import json
import threading
import zipfile
from collections.abc import Sequence
from pathlib import Path

import pytest

from mcp_translate_img.gui.backend import GuiBackend
from mcp_translate_img.gui.jobs import JobBusyError, JobRunner
from tests.test_analysis import FakeEngine
from tests.test_render_io import make_work, run_translation
from tests.test_safe_output import snapshot


class FakeCli:
    def __init__(self, code: int = 0, block: threading.Event | None = None) -> None:
        self.calls: list[list[str]] = []
        self.code = code
        self.block = block

    def __call__(self, argv: Sequence[str]) -> int:
        self.calls.append(list(argv))
        print("[1/2] pagina 1")
        if self.block is not None:
            for _ in range(200):
                if self.block.wait(0.01):
                    break
                print("trabalhando")
        print("[2/2] pagina 2")
        return self.code


def _backend(tmp_path: Path, cli: FakeCli | None = None) -> tuple[GuiBackend, FakeCli]:
    cli = cli or FakeCli()
    return GuiBackend(state_file=tmp_path / "gui.json", runner=JobRunner(cli)), cli


def _wait(backend: GuiBackend) -> None:
    backend._jobs.wait(10)


# ----------------------------------------------------------------- tarefas


def test_job_runner_captures_output_chains_steps_and_stops_on_error() -> None:
    cli = FakeCli()
    runner = JobRunner(cli)
    job = runner.start("teste", ["project", "run", "x"], then=[["project", "render", "x"]])
    runner.wait(10)
    assert job.exit_code == 0 and job.done
    assert cli.calls == [["project", "run", "x"], ["project", "render", "x"]]
    assert "[2/2] pagina 2" in job.lines
    assert job.view(since=len(job.lines))["lines"] == []

    failing = FakeCli(code=3)
    runner = JobRunner(failing)
    job = runner.start("falha", ["a"], then=[["b"]])
    runner.wait(10)
    assert job.exit_code == 3 and failing.calls == [["a"]], "o passo seguinte não roda"


def test_only_one_job_and_cancel_follows_ctrl_c_path() -> None:
    gate = threading.Event()
    cli = FakeCli(block=gate)
    runner = JobRunner(cli)
    job = runner.start("longa", ["x"])
    with pytest.raises(JobBusyError):
        runner.start("outra", ["y"])
    assert runner.cancel()
    runner.wait(10)
    assert job.cancelled and job.exit_code == 130
    assert any("cancelada" in line for line in job.lines)


# ----------------------------------------------------------------- argumentos


def test_start_run_builds_cli_arguments_and_remembers_project(tmp_path: Path) -> None:
    backend, cli = _backend(tmp_path)
    work = tmp_path / "obra"
    work.mkdir()
    (work / "1.png").write_bytes(b"x")
    out = tmp_path / "saida"
    res = backend.start_run({"input": str(work), "output": str(out), "target": "pt-BR",
                             "source_language": "en", "style": "pt-BR-v9",
                             "engine_profile": "economico", "render_after": True})  # fmt: skip
    assert res["ok"], res
    _wait(backend)
    run, render = cli.calls
    assert run[:4] == ["project", "run", str(work), "--output"]
    assert "--engine-profile" not in run and "--llm-model" not in run
    assert run[5:7] == ["--to", "pt-BR"] and "--style" in run
    assert render == ["project", "render", str(out), "--input", str(work)]
    recent = backend.recent_projects()["data"]
    assert recent[0]["input"] == str(work.resolve())
    assert "engine" not in recent[0], "motor rápido não grava modelo local"


def test_local_engine_is_remembered_and_passed_on_resume(tmp_path: Path) -> None:
    backend, cli = _backend(tmp_path)
    server, model, second = (tmp_path / n for n in ("srv.exe", "a.gguf", "b.gguf"))
    for f in (server, model, second):
        f.write_bytes(b"x")
    project = tmp_path / "proj"
    project.mkdir()
    assert (
        backend.set_engine(str(project), {"llm_server": str(tmp_path / "nao-existe")})["ok"]
        is False
    )
    saved = backend.set_engine(str(project), {"llm_server": str(server), "llm_model": str(model),
                                              "cascade_model": str(second), "gpu": True,
                                              "fallback_fast": True})  # fmt: skip
    assert saved["ok"]
    backend.start_resume(str(project))
    _wait(backend)
    (argv,) = cli.calls
    assert argv[:3] == ["project", "resume", str(project)]
    for flag, value in (("--llm-server", server), ("--llm-model", model),
                        ("--cascade-model", second)):  # fmt: skip
        assert argv[argv.index(flag) + 1] == str(value)
    assert argv[argv.index("--contextual-fallback") :][:2] == ["--contextual-fallback", "fast"]


def test_invalid_choices_are_refused_without_starting(tmp_path: Path) -> None:
    backend, cli = _backend(tmp_path)
    assert backend.start_export("p", "exe", "d")["ok"] is False
    assert backend.start_prepare_translation("en_pb; rm")["ok"] is False
    assert backend.start_prepare_ocr("outro")["ok"] is False
    assert backend.set_mode(str(tmp_path), "turbo")["ok"] is False
    assert backend.start_run({"input": str(tmp_path / "nada"), "output": "x"})["ok"] is False
    assert cli.calls == []


# ----------------------------------------------------------------- imagens


def _fake_project(tmp_path: Path, rel: str, output: str | None = None) -> Path:
    project = tmp_path / "proj"
    project.mkdir()
    entry: dict[str, object] = {"path": rel}
    if output:
        entry["render"] = {"output": output}
    (project / "project.json").write_text(json.dumps({"pages": {"p1": entry}}), "utf-8")
    return project


def test_page_images_never_leave_the_input_or_project(tmp_path: Path) -> None:
    backend, _ = _backend(tmp_path)
    secret = tmp_path / "segredo.png"
    secret.write_bytes(b"\x89PNG segredo")
    work = tmp_path / "obra"
    work.mkdir()
    project = _fake_project(tmp_path, "../segredo.png", output="../segredo.png")
    backend.set_input(str(project), str(work))
    data = backend.page_images(str(project), "p1")["data"]
    assert data["original"] is None and data["rendered"] is None


def test_page_images_read_from_folder_and_zip(tmp_path: Path) -> None:
    backend, _ = _backend(tmp_path)
    work = tmp_path / "obra"
    (work / "cap").mkdir(parents=True)
    (work / "cap" / "1.png").write_bytes(b"\x89PNG pasta")
    project = _fake_project(tmp_path, "cap/1.png")
    backend.set_input(str(project), str(work))
    url = backend.page_images(str(project), "p1")["data"]["original"]
    assert url.startswith("data:image/png;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == b"\x89PNG pasta"

    archive = tmp_path / "obra.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("cap/1.png", b"\x89PNG zip")
    backend.set_input(str(project), str(archive))
    url = backend.page_images(str(project), "p1")["data"]["original"]
    assert base64.b64decode(url.split(",", 1)[1]) == b"\x89PNG zip"


# ----------------------------------------------------------------- edição real


@pytest.fixture
def work_out(tmp_path: Path) -> tuple[Path, Path, FakeEngine]:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    engine = make_work(work, 2, 1)
    run_translation(work, out, engine)
    return work, out, engine


def test_edit_and_approve_through_the_editor_contract(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    work, out, _ = work_out
    originals = snapshot(work)
    backend, cli = _backend(tmp_path)
    backend.set_input(str(out), str(work))
    overview = backend.overview(str(out))["data"]
    assert overview["mode"] == "assisted" and overview["input"] == str(work.resolve())
    page = backend.pages(str(out))["data"][0]
    unit = backend.units(str(out), page["page_id"])["data"][0]
    assert unit["bbox"] and {"x", "y", "width", "height"} <= set(unit["bbox"])

    stale = backend.edit_translation(str(out), unit["id"], "texto", unit["revision"] + 5)
    assert stale["ok"] is False, "revisão esperada errada é recusada"
    saved = backend.edit_translation(str(out), unit["id"], "página um revisada", unit["revision"])
    assert saved["ok"], saved
    approved = backend.approve(str(out), unit["id"], saved["data"]["revision"])
    assert approved["ok"], approved
    view = backend.units(str(out), page["page_id"])["data"][0]
    assert view["layers"]["reviewed"] == "página um revisada"
    assert view["approval_state"] == "valid" and view["pending_refresh"]

    backend.apply_page(str(out), page["page_id"])
    _wait(backend)
    resume, render = cli.calls
    assert resume[:3] == ["project", "resume", str(out)] and "--pages" in resume
    assert render[:3] == ["project", "render", str(out)]
    assert resume[resume.index("--input") + 1] == str(work.resolve())
    assert snapshot(work) == originals, "originais intactos"


def test_restore_visual_approval_and_replace_from_the_window(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    """F6-03, F6-04 e F6-05: aprovação visual, buscar e substituir, restaurar versão."""
    work, out, _ = work_out
    originals = snapshot(work)
    backend, _ = _backend(tmp_path)
    page = backend.pages(str(out))["data"][0]
    unit = backend.units(str(out), page["page_id"])["data"][0]

    first = backend.edit_translation(str(out), unit["id"], "Olá, Mundo", unit["revision"])["data"]
    second = backend.edit_translation(str(out), unit["id"], "Oi, Mundo", first["revision"])["data"]
    restored = backend.restore(str(out), unit["id"], first["revision"], second["revision"])
    assert restored["ok"], restored
    view = backend.units(str(out), page["page_id"])["data"][0]
    assert view["layers"]["reviewed"] == "Olá, Mundo"
    stale = backend.restore(str(out), unit["id"], first["revision"], second["revision"])
    assert stale["ok"] is False, "revisão esperada antiga é recusada"

    hits = backend.search(str(out), "mundo")["data"]
    assert [h["id"] for h in hits] == [unit["id"]]
    assert backend.search(str(out), "mundo", True)["data"] == []
    replaced = backend.replace(str(out), "MUNDO", "Planeta", [unit["id"]])["data"]
    assert len(replaced["done"]) == 1 and not replaced["partial"]
    view = backend.units(str(out), page["page_id"])["data"][0]
    assert view["layers"]["reviewed"] == "Olá, Planeta"
    actions = [h["action"] for h in backend.history(str(out), unit["id"])["data"]]
    assert actions[-1] == "edit_translation", "a troca entra no histórico"
    assert backend.replace(str(out), "Planeta", "X", [])["data"]["requested"] == 0

    marked = backend.approve_visual(str(out), unit["id"], view["visual"]["version"] or 0)
    assert marked["ok"], marked
    view = backend.units(str(out), page["page_id"])["data"][0]
    assert view["visual"]["mark"] == "approved"
    assert view["approval_state"] != "valid", "a visual não aprova o conteúdo"
    wrong = backend.unapprove_visual(str(out), unit["id"], marked["data"]["version"] + 3)
    assert wrong["ok"] is False
    back = backend.unapprove_visual(str(out), unit["id"], marked["data"]["version"])
    assert back["ok"], back
    assert backend.units(str(out), page["page_id"])["data"][0]["visual"]["mark"] is None
    assert snapshot(work) == originals


def test_do_not_translate_button_keeps_the_original_and_is_reversible(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    """ "Não traduzir": preservação decidida pelo usuário, reversível, sem apagar nada."""
    work, out, _ = work_out
    originals = snapshot(work)
    backend, _ = _backend(tmp_path)
    page = backend.pages(str(out))["data"][0]
    unit = backend.units(str(out), page["page_id"])["data"][0]
    assert unit["preserve"] is None
    stale = backend.set_preserve(str(out), unit["id"], True, unit["revision"] + 3)
    assert stale["ok"] is False, "revisão esperada antiga é recusada"
    done = backend.set_preserve(str(out), unit["id"], True, unit["revision"])
    assert done["ok"], done
    view = backend.units(str(out), page["page_id"])["data"][0]
    assert view["preserve"] is True and view["pending_refresh"]
    undone = backend.set_preserve(str(out), unit["id"], None, view["revision"])
    assert undone["ok"], undone
    assert backend.units(str(out), page["page_id"])["data"][0]["preserve"] is None

    view = backend.units(str(out), page["page_id"])["data"][0]
    gone = backend.exclude(str(out), unit["id"], True, view["revision"])
    assert gone["ok"], gone
    view = backend.units(str(out), page["page_id"])["data"][0]
    assert (view["text_class"], view["preserve"]) == ("ocr_false_positive", True)
    back = backend.exclude(str(out), unit["id"], False, view["revision"])
    assert back["ok"], back
    view = backend.units(str(out), page["page_id"])["data"][0]
    assert (view["text_class"], view["preserve"]) == (None, None)
    assert snapshot(work) == originals


def test_create_unit_from_marked_area_by_ocr_or_typed_text(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    """Criar balão: área marcada, lida pelo OCR local ou com o texto escrito."""
    work, out, _ = work_out
    originals = snapshot(work)
    backend, _ = _backend(tmp_path)
    page = backend.pages(str(out))["data"][0]
    box = {"x": 5, "y": 5, "width": 60, "height": 30}
    reads = iter(["HELLO THERE", "", ""])
    backend._ocr_area = lambda *_a: next(reads)  # type: ignore[method-assign]
    by_ocr = backend.create_unit(str(out), page["page_id"], box, "ocr")
    assert by_ocr["ok"] and by_ocr["data"]["source"] == "HELLO THERE", by_ocr
    empty = backend.create_unit(str(out), page["page_id"], box, "ocr")
    assert empty["ok"] is False and "Escrever" in empty["error"]
    typed = backend.create_unit(str(out), page["page_id"], box, "manual", "Olá!")
    assert typed["ok"], typed
    assert typed["data"]["unit_id"].endswith("/m002")
    assert backend.create_unit(str(out), page["page_id"], box, "x")["ok"] is False
    removed = backend.remove_unit(str(out), typed["data"]["unit_id"])
    assert removed["ok"], removed
    assert snapshot(work) == originals


def test_preview_in_memory_uses_pending_edits_and_writes_nothing(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    """F6-02 (E4): prévia com a edição salva e ainda não aplicada, mais a da caixa."""
    work, out, _ = work_out
    backend, _ = _backend(tmp_path)
    backend.set_input(str(out), str(work))
    page = backend.pages(str(out))["data"][0]
    unit = backend.units(str(out), page["page_id"])["data"][0]
    backend.edit_translation(str(out), unit["id"], "salva e não aplicada", unit["revision"])
    before = snapshot(out)
    result = backend.preview(str(out), page["page_id"], {})
    assert result["ok"], result
    data = result["data"]
    assert data["image"].startswith("data:image/png;base64,")
    assert data["changed_outside_authorized"] == 0 and data["seconds"] < 2
    assert set(data["units"]) == {unit["id"]}
    typed = backend.preview(str(out), page["page_id"], {unit["id"]: "digitada agora"})["data"]
    assert typed["image"] != data["image"], "o texto da caixa muda a prévia"
    blank = backend.preview(str(out), page["page_id"], {unit["id"]: "  "})["data"]
    assert blank["image"] == data["image"], "caixa vazia não apaga a edição salva"
    assert snapshot(out) == before, "a prévia não grava nada"


def test_appearance_is_saved_previewed_and_reset_from_the_window(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    """F6-01 (E8/E9): aparência gravada no projeto, com versão esperada e prévia."""
    work, out, _ = work_out
    backend, _ = _backend(tmp_path)
    backend.set_input(str(out), str(work))
    fonts = backend.fonts()["data"]
    assert fonts and all(f["license"] for f in fonts)
    page = backend.units(str(out), backend.pages(str(out))["data"][0]["page_id"])["data"]
    unit = page[0]
    pid = unit["page_id"]
    plain = backend.preview(str(out), pid, {})["data"]
    look = {"font": fonts[0]["ref"], "font_size": 30, "color": "#aa0000", "stroke": None,
            "offset": [4, -3], "rotation": None, "lines": None}  # fmt: skip
    tried = backend.preview(str(out), pid, {}, {unit["id"]: look})["data"]
    assert tried["image"] != plain["image"] and tried["changed_outside_authorized"] == 0
    before = snapshot(out)
    assert backend.preview(str(out), pid, {}, {unit["id"]: look})["ok"]
    assert snapshot(out) == before, "a prévia da aparência não grava"

    saved = backend.set_visual(str(out), unit["id"], look, 0)
    assert saved["ok"], saved
    fields = backend.units(str(out), pid)["data"][0]["visual"]["fields"]
    assert fields == {"font": fonts[0]["ref"], "font_size": 30, "color": "#aa0000",
                      "offset": [4, -3]}  # fmt: skip
    assert backend.set_visual(str(out), unit["id"], {"font_size": 12}, 0)["ok"] is False
    bad = backend.set_visual(str(out), unit["id"], {"color": "vermelho"}, 1)
    assert bad["ok"] is False, "valor inválido é recusado"
    assert backend.set_visual(str(out), unit["id"], {"mark": "approved"}, 1)["ok"] is False
    reset = backend.set_visual(str(out), unit["id"], dict.fromkeys(look), 1)
    assert reset["ok"], reset
    assert backend.units(str(out), pid)["data"][0]["visual"]["fields"] == {}


def test_drawn_masks_and_area_are_saved_and_validated(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    """F6-01 (E9): polígonos desenhados na janela chegam ao projeto validados."""
    work, out, _ = work_out
    backend, _ = _backend(tmp_path)
    backend.set_input(str(out), str(work))
    unit = backend.units(str(out), backend.pages(str(out))["data"][0]["page_id"])["data"][0]
    box = unit["bbox"]
    x, y, w, h = box["x"], box["y"], box["width"], box["height"]
    area = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    keep = [[x, y], [x + 2, y], [x + 2, y + 2]]
    shapes = {"area": area, "removal_subtract": [keep], "removal_add": None, "bubble": None}
    tried = backend.preview(str(out), unit["page_id"], {}, {unit["id"]: shapes})["data"]
    assert tried["changed_outside_authorized"] == 0
    saved = backend.set_visual(str(out), unit["id"], shapes, 0)
    assert saved["ok"], saved
    fields = backend.units(str(out), unit["page_id"])["data"][0]["visual"]["fields"]
    assert fields == {"area": area, "removal_subtract": [keep]}
    two_points = backend.set_visual(str(out), unit["id"], {"area": area[:2]}, 1)
    assert two_points["ok"] is False, "polígono com menos de 3 pontos é recusado"
    negative = backend.set_visual(str(out), unit["id"], {"bubble": [[-1, 0], [5, 0], [5, 5]]}, 1)
    assert negative["ok"] is False


def test_orphan_correction_is_shown_and_can_be_reattached(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    from mcp_translate_img.translation.review import load_review, save_review

    work, out, _ = work_out
    backend, _cli = _backend(tmp_path)
    backend.set_input(str(out), str(work))
    page = backend.pages(str(out))["data"][0]
    unit = backend.units(str(out), page["page_id"])["data"][0]
    assert unit["orphan"] is False
    saved = backend.edit_translation(str(out), unit["id"], "minha tradução", unit["revision"])
    assert saved["ok"]
    # Simula uma releitura do OCR: a correção fica presa ao texto antigo.
    review = load_review(out / "review.json")
    review.units[unit["id"]]["expected_source"] = "LEITURA ANTIGA"
    save_review(out / "review.json", review)
    unit = next(u for u in backend.units(str(out), page["page_id"])["data"]
                if u["id"] == unit["id"])  # fmt: skip
    assert unit["orphan"] is True
    done = backend.reattach(str(out), unit["id"], unit["revision"])
    assert done["ok"], done
    unit = next(u for u in backend.units(str(out), page["page_id"])["data"]
                if u["id"] == unit["id"])  # fmt: skip
    assert unit["orphan"] is False and unit["layers"]["reviewed"] == "minha tradução"
    assert list((out / ".backup").glob("review-*.json")), "cópia de segurança guardada"


def test_redraw_strokes_are_saved_rendered_and_undone(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    work, out, _ = work_out
    backend, _cli = _backend(tmp_path)
    backend.set_input(str(out), str(work))
    pid = backend.pages(str(out))["data"][0]["page_id"]
    assert backend.redraw(str(out), pid) == {"ok": True, "data": []}
    stroke = {"radius": 12, "points": [[20, 20], [60, 30]]}
    saved = backend.set_redraw(str(out), pid, [stroke])
    assert saved["ok"], saved
    assert backend.redraw(str(out), pid)["data"] == [stroke]
    bad = backend.set_redraw(str(out), pid, [{"radius": 12, "points": [[10**6, 5]]}])
    assert not bad["ok"], "traço fora da imagem é recusado"
    assert backend.redraw(str(out), pid)["data"] == [stroke], "nada muda na recusa"
    assert backend.set_redraw(str(out), pid, [])["ok"]
    assert backend.redraw(str(out), pid)["data"] == []


def test_inpainting_is_off_by_default_and_needs_the_model(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine], monkeypatch: pytest.MonkeyPatch
) -> None:
    from mcp_translate_img.render import inpaint_models

    _work, out, _ = work_out
    backend, _cli = _backend(tmp_path)
    assert backend.inpainting(str(out))["data"]["provider"] == "none"
    assert backend._render_args(out) == []
    monkeypatch.setattr(inpaint_models, "inpaint_status",
                        lambda *_a, **_k: [{"key": "migan", "installed": False}])  # fmt: skip
    assert not backend.set_inpainting(str(out), "migan")["ok"], "sem modelo, recusa"
    assert not backend.set_inpainting(str(out), "lama-experimental")["ok"]
    monkeypatch.setattr(inpaint_models, "inpaint_status",
                        lambda *_a, **_k: [{"key": "migan", "installed": True}])  # fmt: skip
    assert backend.set_inpainting(str(out), "migan")["ok"]
    assert backend._render_args(out) == ["--inpainting", "migan"]
    assert backend.set_inpainting(str(out), "none")["ok"]
    assert backend._render_args(out) == []


def test_clean_job_uses_the_level_input_and_ai_choice(
    tmp_path: Path, work_out: tuple[Path, Path, FakeEngine]
) -> None:
    work, out, _ = work_out
    backend, cli = _backend(tmp_path)
    backend.set_input(str(out), str(work))
    assert not backend.start_clean(str(out), "tudo")["ok"]
    assert backend.start_clean(str(out), "onomatopeias")["ok"]
    _wait(backend)
    argv = cli.calls[-1]
    assert argv[:5] == ["project", "clean", str(out), "--level", "onomatopeias"]
    assert argv[argv.index("--input") + 1] == str(work.resolve())
    assert "--inpainting" not in argv, "IA desligada por padrão"
