"""Checkpoint 004-A: API do editor, modos de trabalho, integridade da exportação,
verificações linguísticas conservadoras e confiabilidade da origem (§10).

OCR e tradução são simulados (motor falso e provedor de dicionário), como em
``test_render_io.py``. Nenhuma imagem de obra é usada: só páginas sintéticas.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img import editor
from mcp_translate_img.errors import InputValidationError, OutputLockedError
from mcp_translate_img.render import project as rp
from mcp_translate_img.safe_output import OutputLock
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.analysis_input import RegionRef
from mcp_translate_img.translation.checks import check_translation
from mcp_translate_img.translation.engine import (
    PreviousMachine,
    TranslationSettings,
    translate_units,
)
from mcp_translate_img.translation.reliability import source_alerts
from mcp_translate_img.workflow import page_standing, set_project_mode
from tests.test_analysis import FakeDetector, FakeEngine
from tests.test_cli import run_cli
from tests.test_render_io import V9, DictProvider, make_work, run_translation
from tests.test_safe_output import snapshot
from tests.test_translation_core import units_of


@pytest.fixture
def work_out(tmp_path: Path) -> tuple[Path, Path, FakeEngine]:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    engine = make_work(work, 2, 1)
    run_translation(work, out, engine)
    return work, out, engine


def _refresh(work: Path, out: Path, engine: FakeEngine, pid: str) -> dict[str, Any]:
    return editor.refresh(out, [pid], source=work, engine=engine, detector=FakeDetector(),
                          provider=DictProvider({}))  # fmt: skip


def _first(out: Path) -> tuple[str, dict[str, Any]]:
    page = editor.list_pages(out)[0]
    return page["page_id"], editor.list_units(out, page["page_id"])[0]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- editor: texto


def test_layers_manual_edits_history_and_restore(work_out: tuple[Path, Path, FakeEngine]) -> None:
    work, out, engine = work_out
    originals = snapshot(work)
    pid, unit = _first(out)
    uid = unit["id"]
    assert unit["revision"] == 0 and unit["layers"]["ocr_raw"] == "PAGE 1 OK"
    machine = unit["layers"]["machine"]
    assert machine and unit["layers"]["effective"] == "tradução: page 1 ok"
    analysis = next((out / "pages").rglob("*.analysis.json"))
    analysis_sha = _sha(analysis)

    r1 = editor.edit_source(out, uid, "PAGE ONE OK", expected_revision=0)
    assert r1["revision"] == 1 and editor.get_unit(out, uid)["pending_refresh"]
    r2 = editor.edit_translation(out, uid, "página um ok", expected_revision=1)
    assert r2["revision"] == 2
    _refresh(work, out, engine, pid)
    view = editor.get_unit(out, uid)
    assert view["layers"]["ocr_raw"] == "PAGE 1 OK", "OCR bruto nunca é sobrescrito"
    assert view["layers"]["ocr_corrected"] == "PAGE ONE OK"
    assert view["layers"]["reviewed"] == "página um ok" == view["layers"]["effective"]
    assert view["status"] == "reviewed" and not view["linguistic_approved"]
    assert not view["pending_refresh"]
    assert _sha(analysis) == analysis_sha
    # Histórico: as duas versões anteriores, recuperáveis.
    versions = view["history"]
    assert [h["revision"] for h in versions] == [0, 1]
    assert versions[1]["state"]["source_text"] == "PAGE ONE OK"
    r3 = editor.restore(out, uid, 1, expected_revision=2)
    assert r3["revision"] == 3
    raw = json.loads((out / "review.json").read_text(encoding="utf-8"))["units"][uid]
    assert "final_translation" not in raw and raw["source_text"] == "PAGE ONE OK"
    assert len(raw["history"]) == 3, "a restauração também vira versão; nada se perde"
    assert snapshot(work) == originals, "originais intactos"


def test_machine_translation_kept_and_reused(work_out: tuple[Path, Path, FakeEngine]) -> None:
    work, out, engine = work_out
    pid, unit = _first(out)
    editor.edit_translation(out, unit["id"], "revisada", expected_revision=0)

    class Counting(DictProvider):
        calls = 0

        def translate_texts(self, texts: Any, source: str, target: str) -> list[str]:
            Counting.calls += len(texts)
            return super().translate_texts(texts, source, target)

    editor.refresh(out, [pid], source=work, engine=engine, detector=FakeDetector(),
                   provider=Counting({}))  # fmt: skip
    view = editor.get_unit(out, unit["id"])
    assert Counting.calls == 0, "editar não exige o tradutor"
    assert view["layers"]["machine"] == unit["layers"]["machine"]
    assert view["layers"]["reviewed"] == "revisada"


def test_engine_reuse_requires_same_source_and_respects_retranslate() -> None:
    [unit] = units_of("HELLO")

    class Never(DictProvider):
        def translate_texts(self, texts: Any, source: str, target: str) -> list[str]:
            raise AssertionError("não deveria chamar o tradutor")

    settings = TranslationSettings("pt-BR")
    prev = {unit.id: PreviousMachine("HELLO", "en", "olá")}
    [res] = translate_units([unit], Never({}), settings, previous=prev)
    assert res.raw_translation == "olá" and res.origin == "machine"
    changed = {unit.id: PreviousMachine("HELLO THERE", "en", "olá")}
    [res2] = translate_units([unit], DictProvider({"HELLO": "oi"}), settings, previous=changed)
    assert res2.raw_translation == "oi", "origem diferente: tradução nova"


def test_approval_invalidated_by_content_change(work_out: tuple[Path, Path, FakeEngine]) -> None:
    work, out, engine = work_out
    pid, unit = _first(out)
    editor.approve(out, unit["id"], expected_revision=0)
    _refresh(work, out, engine, pid)
    assert editor.get_unit(out, unit["id"])["linguistic_approved"]
    editor.edit_translation(out, unit["id"], "outro texto", expected_revision=1)
    _refresh(work, out, engine, pid)
    view = editor.get_unit(out, unit["id"])
    assert not view["linguistic_approved"], "mudança de conteúdo retira a aprovação"
    editor.approve(out, unit["id"], expected_revision=2)
    editor.edit_source(out, unit["id"], "PAGE 1 OK!", expected_revision=3)
    _refresh(work, out, engine, pid)
    view = editor.get_unit(out, unit["id"])
    assert not view["linguistic_approved"] and view["needs_review"]
    assert view["layers"]["reviewed"] == "outro texto", "tradução revisada nunca some"


def test_concurrent_edit_is_rejected(
    work_out: tuple[Path, Path, FakeEngine], monkeypatch: pytest.MonkeyPatch
) -> None:
    _work, out, _engine = work_out
    _pid, unit = _first(out)
    seen = unit["revision"]
    editor.edit_translation(out, unit["id"], "editor A", expected_revision=seen)
    before = (out / "review.json").read_bytes()
    with pytest.raises(editor.EditConflictError, match="outra edição"):
        editor.edit_translation(out, unit["id"], "editor B", expected_revision=seen)
    assert (out / "review.json").read_bytes() == before, "nada gravado no conflito"
    monkeypatch.setattr(pj, "LOCK_WAIT_SECONDS", 0.2)
    with OutputLock(out), pytest.raises(OutputLockedError):
        editor.edit_translation(out, unit["id"], "editor C", expected_revision=seen + 1)


def test_lines_cannot_change_words(work_out: tuple[Path, Path, FakeEngine]) -> None:
    _work, out, _engine = work_out
    _pid, unit = _first(out)
    with pytest.raises(InputValidationError, match="edit_translation"):
        editor.set_visual(out, unit["id"], {"lines": "texto\ndiferente"}, expected_version=0)
    done = editor.set_visual(out, unit["id"], {"lines": "tradução:\npage 1 ok"},
                             expected_version=0)  # fmt: skip
    assert done["version"] == 1
    with pytest.raises(editor.EditConflictError):
        editor.set_visual(out, unit["id"], {"font_size": 20}, expected_version=0)
    with pytest.raises(InputValidationError, match="approve_visual"):
        editor.set_visual(out, unit["id"], {"mark": "approved"}, expected_version=1)


def test_preview_writes_nothing(work_out: tuple[Path, Path, FakeEngine]) -> None:
    work, out, _engine = work_out
    pid, unit = _first(out)
    before = snapshot(out)
    result = editor.preview_page(out, pid, source=work,
                                 translations={unit["id"]: "prévia"})  # fmt: skip
    assert result["png"].startswith(b"\x89PNG") and not result["written"]
    assert result["changed_outside_authorized"] == 0
    assert result["units"][0]["text"] == "prévia"
    assert snapshot(out) == before


# ------------------------------------------------------------ integridade e exportação


def test_stale_render_blocked_and_partial_labelled(
    work_out: tuple[Path, Path, FakeEngine], tmp_path: Path
) -> None:
    work, out, engine = work_out
    rp.render_project(out, options=V9)
    status = rp.render_status(out, verify=True)
    assert all(p["current"] for p in status["pages"])
    pid, unit = _first(out)
    # Edição gravada, sem resume: a renderização dessa página fica obsoleta.
    editor.edit_translation(out, unit["id"], "nova", expected_revision=0)
    row = next(p for p in rp.render_status(out, verify=True)["pages"] if not p["current"])
    assert row["stale"] and row["integrity_ok"]
    assert "revisão linguística" in row["problems"][0]
    with pytest.raises(rp.ExportBlockedError, match="incompleta"):
        rp.export_rendered_project(out, tmp_path / "a.cbz", fmt="cbz", mode="automatic")
    assert not (tmp_path / "a.cbz").exists() and not (tmp_path / "a-PARCIAL.cbz").exists()
    # Depois do resume e sem nova renderização: continua obsoleta (tradução mudou).
    _refresh(work, out, engine, pid)
    row = next(p for p in rp.render_status(out, verify=True)["pages"] if not p["current"])
    assert "tradução alterada" in " ".join(row["problems"])
    part = rp.export_rendered_project(out, tmp_path / "b.cbz", fmt="cbz", mode="automatic",
                                      allow_partial=True)  # fmt: skip
    assert part["partial"] and len(part["omitted"]) == 1
    assert Path(part["files"][0]).name == "b-PARCIAL.cbz"
    with zipfile.ZipFile(part["files"][0]) as zf:
        report = zf.read("render-report.md").decode("utf-8")
        assert len([n for n in zf.namelist() if n.endswith(".png")]) == 1
    assert "PARCIAL" in report and "obsoleta" in report
    per = rp.export_rendered_project(out, tmp_path / "per", fmt="cbz", per_chapter=True,
                                     mode="automatic", allow_partial=True)  # fmt: skip
    names = sorted(Path(f).name for f in per["files"])
    assert names == ["Capítulo 002.cbz"], "capítulo sem nenhuma página atual não aparece"
    # Renderizar de novo deixa tudo atual.
    rp.render_project(out, options=V9)
    full = rp.export_rendered_project(out, tmp_path / "c.cbz", fmt="cbz", mode="automatic")
    assert not full["partial"] and Path(full["files"][0]).name == "c.cbz"


def test_tampered_paths_and_document_divergence(
    work_out: tuple[Path, Path, FakeEngine], tmp_path: Path
) -> None:
    _work, out, _engine = work_out
    rp.render_project(out, options=V9)
    manifest_path = out / "project.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pid, entry = next(iter(manifest["pages"].items()))
    # 1. Caminho do manifesto trocado para outra página/fora da pasta.
    for bad in ("../fora.png", "chapters/Capítulo 002/001.png", "C:/x.png"):
        changed = json.loads(json.dumps(manifest))
        changed["pages"][pid]["render"]["output"] = bad
        manifest_path.write_text(json.dumps(changed), encoding="utf-8")
        row = next(r for r in rp.render_status(out, verify=True)["pages"]
                   if r["page"] == entry["path"])  # fmt: skip
        assert not row["current"] and "caminho" in row["problems"][0]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    # 2. render.json que declara outra página (SHA do manifesto atualizado junto).
    doc_path = out / entry["render"]["render_file"]
    doc = json.loads(doc_path.read_text(encoding="utf-8"))
    doc["page"]["id"] = "p000000000000"
    doc_path.write_text(json.dumps(doc), encoding="utf-8")
    manifest["pages"][pid]["render"]["render_sha256"] = _sha(doc_path)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    row = next(r for r in rp.render_status(out, verify=True)["pages"]
               if r["page"] == entry["path"])  # fmt: skip
    assert "não corresponde" in row["problems"][0]
    # 3. Arquivo ausente.
    (out / entry["render"]["output"]).unlink()
    with pytest.raises(rp.ExportBlockedError):
        rp.export_rendered_project(out, tmp_path / "x.zip", fmt="zip", mode="automatic")


def test_modes_gate_export(work_out: tuple[Path, Path, FakeEngine], tmp_path: Path) -> None:
    work, out, engine = work_out
    assert json.loads((out / "project.json").read_text("utf-8"))["work_mode"] == "assisted"
    rp.render_project(out, options=V9)
    auto = rp.export_rendered_project(out, tmp_path / "auto", mode="automatic")
    assert auto["unreviewed_units"] == 2
    report = (tmp_path / "auto" / "render-report.md").read_text(encoding="utf-8")
    assert "sem revisão humana" in report
    with pytest.raises(rp.ExportBlockedError, match="confirm-unreviewed"):
        rp.export_rendered_project(out, tmp_path / "assist")
    set_project_mode(out, "professional")
    with pytest.raises(rp.ExportBlockedError, match="não finalizada"):
        rp.export_rendered_project(out, tmp_path / "pro")
    # Aprovação linguística sozinha não basta; a visual sozinha também não.
    for page in editor.list_pages(out):
        editor.approve_page(out, page["page_id"])
        _refresh(work, out, engine, page["page_id"])
    rp.render_project(out, options=V9)
    with pytest.raises(rp.ExportBlockedError, match="sem aprovação visual"):
        rp.export_rendered_project(out, tmp_path / "pro")
    for page in editor.list_pages(out):
        for unit in editor.list_units(out, page["page_id"]):
            editor.approve_visual(out, unit["id"], expected_version=0)
    rp.render_project(out, options=V9)
    final = rp.export_rendered_project(out, tmp_path / "pro")
    assert final["mode"] == "professional" and not final["partial"]
    assert final["unreviewed_units"] == 0
    cli = run_cli("project", "mode", str(out), "--json")
    assert json.loads(cli.stdout)["work_mode"] == "professional"


def test_visual_approval_does_not_approve_content(
    work_out: tuple[Path, Path, FakeEngine],
) -> None:
    _work, out, _engine = work_out
    pid, unit = _first(out)
    editor.approve_visual(out, unit["id"], expected_version=0)
    rp.render_project(out, options=V9)
    doc_units = list(json.loads(next((out / "pages").rglob("*.render.json"))
                                .read_text("utf-8"))["units"])  # fmt: skip
    standing = page_standing(doc_units)
    assert doc_units[0]["visual_approved"] and not doc_units[0]["linguistic_approved"]
    assert not standing.finalized and standing.missing_linguistic == 1
    assert not editor.get_unit(out, unit["id"])["linguistic_approved"]
    del pid


def test_exported_text_matches_rendered(work_out: tuple[Path, Path, FakeEngine]) -> None:
    _work, out, _engine = work_out
    rp.render_project(out, options=V9)
    for page in editor.list_pages(out):
        for view in editor.list_units(out, page["page_id"]):
            assert view["layers"]["rendered"] == view["layers"]["effective"]


def test_cli_json_is_utf8_without_pythonioencoding(work_out: tuple[Path, Path, FakeEngine]) -> None:
    _work, out, _engine = work_out
    res = run_cli("project", "mode", str(out), "--json", env={"PYTHONIOENCODING": ""})
    assert res.returncode == 0 and json.loads(res.stdout)["work_mode"] == "assisted"
    pages = run_cli("review", "list", str(out), "--json", env={"PYTHONIOENCODING": ""})
    assert "tradução" in json.loads(pages.stdout)[0]["styled_translation"]


# ------------------------------------------------- verificações linguísticas (§6)


@pytest.mark.parametrize(
    ("src", "tgt", "sl", "tl", "code"),
    [
        ("NAH, I'D WIN.", "eu ganharia.", "en", "pt-BR", "possible_negation_loss"),
        ("I can't go.", "Eu posso ir.", "en", "pt-BR", "possible_negation_loss"),
        ("Não vou.", "I will go.", "pt", "en", "possible_negation_loss"),
        ("No quiero.", "Eu quero.", "es", "pt-BR", "possible_negation_loss"),
        ("行かない", "Eu vou.", "ja", "pt-BR", "possible_negation_loss"),
        ("가지 않아", "Eu vou.", "ko", "pt-BR", "possible_negation_loss"),
        ("我不去", "Eu vou.", "zh", "pt-BR", "possible_negation_loss"),
        ("3,000 men", "homens", "en", "pt-BR", "possible_number_loss"),
        ("Where is he?", "Ele está lá.", "en", "pt-BR", "possible_question_loss"),
        ("火火火", "♪ ♪ ♪", "zh", "pt-BR", "possible_garbage"),
        ("visit example.gg/abc", "visite o exemplo", "en", "pt-BR", "possible_link_loss"),
        (
            "RETREAT! ALL UNITS,",
            "retreat! todas as unidades,",
            "en",
            "pt-BR",
            "possible_untranslated",
        ),
        (
            "MOVE OUT! PROTECT THE VILLAGE!",
            "eu, t s, t proteger a vila!",
            "en",
            "pt-BR",
            "possible_fragment",
        ),
    ],
)
def test_conservative_checks_flag(src: str, tgt: str, sl: str, tl: str, code: str) -> None:
    assert code in {f.code for f in check_translation(src, tgt, sl, tl)}


@pytest.mark.parametrize(
    ("src", "tgt", "sl", "tl"),
    [
        ("NAH, I'D WIN.", "não, eu ganharia.", "en", "pt-BR"),
        ("I can't go.", "Eu não posso ir.", "en", "pt-BR"),
        ("行かない", "Eu não vou.", "ja", "pt-BR"),
        ("3,000 men", "3.000 homens", "en", "pt-BR"),
        ("Where is he?", "Onde ele está?", "en", "pt-BR"),
        (
            "IF WE WAIT, THE BRIDGE WILL FALL!",
            "se esperarmos, a ponte vai cair!",
            "en",
            "pt-BR",
        ),
        ("A normal hotel.", "Um hotel normal.", "en", "pt-BR"),
    ],
)
def test_conservative_checks_accept(src: str, tgt: str, sl: str, tl: str) -> None:
    assert check_translation(src, tgt, sl, tl) == []


def test_checks_never_change_the_text() -> None:
    [unit] = units_of("NAH, I'D WIN.")
    [res] = translate_units([unit], DictProvider({"NAH, I'D WIN.": "eu ganharia."}),
                            TranslationSettings("pt-BR"))  # fmt: skip
    assert res.styled_translation is not None and "ganharia" in res.styled_translation
    assert res.status == "needs_review", "sinaliza; não corrige"
    assert any("negação" in r for r in res.review_reasons)


# -------------------------------------------------------- confiabilidade da origem


def _region(text: str, w: int, h: int, conf: float) -> RegionRef:
    return RegionRef("r", {"x": 0, "y": 0, "width": w, "height": h}, (), text, conf)


def test_source_alerts() -> None:
    assert "possible_drawn_sfx" in source_alerts("OH", [_region("OH", 300, 900, 0.9)], 720, "en")
    assert "ocr_too_few_letters" in source_alerts("T", [_region("T", 40, 60, 0.99)], 720, "en")
    assert "ocr_script_mismatch" in source_alerts("山山山", [_region("山山山", 60, 30, 0.9)], 720,
                                                  "en")  # fmt: skip
    assert "ocr_very_low_confidence" in source_alerts(
        "SOMETHING HERE", [_region("SOMETHING HERE", 200, 30, 0.5)], 720, "en"
    )
    assert source_alerts("SERGEANT! THE BRIDGE IS OPEN", [_region("x", 300, 33, 0.99)],
                         720, "en") == []  # fmt: skip
    assert source_alerts("山山山", [_region("山山山", 60, 30, 0.99)], 720, "zh") == []


# ------------------------------------------- imagem degenerada (avaliação real)


def test_degenerate_image_skips_ocr() -> None:
    """Faixa de 800x1 px custou 296 s e ~17 GB no detector; agora nem é lida."""
    from types import SimpleNamespace

    from PIL import Image

    from mcp_translate_img.ocr.rapid import MIN_OCR_SIDE, RapidOcrEngine

    engine = object.__new__(RapidOcrEngine)
    engine.models = SimpleNamespace(profile=SimpleNamespace(name="multi"))  # type: ignore[assignment]

    def boom(_bgr: Any) -> list[Any]:
        raise AssertionError("o detector não deveria rodar")

    engine._run = boom  # type: ignore[method-assign]
    for size in ((800, 1), (3, 500), (800, MIN_OCR_SIDE - 1)):
        result = engine.read(Image.new("RGB", size, "white"))
        assert result.regions == () and "OCR não executado" in result.warnings[0]


def test_untranslated_is_warning_and_respects_glossary_and_onomatopoeia() -> None:
    [finding] = check_translation("CHARGE!", "charge!", "en", "pt-BR")
    assert finding.code == "possible_untranslated" and not finding.blocking
    assert finding.to_dict()["severity"] == "aviso"
    assert check_translation("GRRRR... KWAHAHAHA", "grrrr... kwahahaha", "en", "pt-BR") == []
    assert check_translation("JOHNSON, LOOK!", "johnson, olha!", "en", "pt-BR",
                             known_terms=["Johnson"]) == []  # fmt: skip
    [unit] = units_of("CHARGE THEM NOW!")
    [res] = translate_units([unit], DictProvider({"CHARGE THEM NOW!": "charge eles agora!"}),
                            TranslationSettings("pt-BR"))  # fmt: skip
    assert res.status == "translated", "aviso não põe em revisão"
    assert any("não traduzido" in w for w in res.warnings)
    assert res.checks and res.checks[0]["code"] == "possible_untranslated"


def test_confident_large_lettering_is_not_suspect() -> None:
    from mcp_translate_img.translation.reliability import SUSPECT

    shout = source_alerts("HOLD ON!", [_region("HOLD ON!", 345, 152, 1.0)], 720, "en")
    assert shout == ["large_lettering"] and not SUSPECT & set(shout)
    art = source_alerts("OH", [_region("OH", 720, 900, 0.87)], 720, "en")
    assert "possible_drawn_sfx" in art
