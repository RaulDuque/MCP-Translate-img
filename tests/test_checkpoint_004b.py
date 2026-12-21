"""Checkpoint 004-B: pendências de integridade da auditoria técnica (§6).

- §6.1 aprovação vinculada à origem e ao texto aprovados (tradução obsoleta);
- §6.2 modo profissional: aprovação não finaliza unidade não desenhada;
- §6.3 componentes não verificáveis não contam como atuais;
- §6.4 leituras consistentes e operações coletivas com conflitos relatados.

OCR e tradução simulados; só páginas sintéticas.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img import editor
from mcp_translate_img.render import integrity
from mcp_translate_img.render import project as rp
from mcp_translate_img.render.api import make_options
from mcp_translate_img.translation.review import (
    approval_basis,
    approval_state,
    translation_state,
)
from mcp_translate_img.workflow import page_standing, unit_standing
from tests.test_analysis import FakeEngine
from tests.test_checkpoint_004a import _first, _refresh, work_out  # noqa: F401
from tests.test_cli import run_cli
from tests.test_render_io import V9

# ------------------------------------------------------------------ §6.1


def test_stale_machine_translation_cannot_be_approved(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    work, out, engine = work_out
    pid, unit = _first(out)
    uid = unit["id"]
    editor.edit_source(out, uid, "PAGE ONE IS FINE", expected_revision=0)
    view = editor.get_unit(out, uid)
    assert view["translation_state"] == "obsolete", "a automática é da origem anterior"
    before = (out / "review.json").read_bytes()
    with pytest.raises(editor.InputValidationError, match="obsoleta"):
        editor.approve(out, uid, expected_revision=1)
    assert (out / "review.json").read_bytes() == before, "nada gravado"
    # A tradução manual continua disponível sem rodar o motor automático.
    editor.edit_translation(out, uid, "a página um está ok", expected_revision=1)
    assert editor.get_unit(out, uid)["translation_state"] == "current"
    editor.approve(out, uid, expected_revision=2)
    _refresh(work, out, engine, pid)
    view = editor.get_unit(out, uid)
    assert view["linguistic_approved"] and view["approval_state"] == "valid"
    assert view["layers"]["effective"] == "a página um está ok"


def test_revised_translation_becomes_obsolete_when_source_changes(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    work, out, engine = work_out
    pid, unit = _first(out)
    uid = unit["id"]
    editor.edit_translation(out, uid, "página um ok", expected_revision=0, approve=True)
    editor.edit_source(out, uid, "PAGE ONE IS BROKEN", expected_revision=1)
    view = editor.get_unit(out, uid)
    assert view["translation_state"] == "obsolete" and view["approval_state"] == "none"
    with pytest.raises(editor.InputValidationError, match="obsoleta"):
        editor.approve(out, uid, expected_revision=2)
    _refresh(work, out, engine, pid)
    view = editor.get_unit(out, uid)
    assert not view["linguistic_approved"] and view["needs_review"]
    assert view["layers"]["reviewed"] == "página um ok", "a revisão anterior não some"
    assert any("obsoleta" in r for r in view["review_reasons"])


def test_hand_edited_approval_is_invalidated_not_applied(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    work, out, engine = work_out
    pid, unit = _first(out)
    uid = unit["id"]
    editor.approve(out, uid, expected_revision=0)
    path = out / "review.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["units"][uid]["final_translation"] = "texto trocado à mão"  # sem nova aprovação
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert editor.get_unit(out, uid)["approval_state"] == "invalidated"
    _refresh(work, out, engine, pid)
    view = editor.get_unit(out, uid)
    assert not view["linguistic_approved"]
    assert any("aprovação invalidada" in r for r in view["review_reasons"])


def test_binding_helpers_and_legacy_approval() -> None:
    unit = {"source_text": "HELLO", "styled_translation": "olá"}
    assert translation_state({}, unit) == "current"
    assert translation_state({"source_text": "HELLO!"}, unit) == "obsolete"
    legacy = {"final_translation": "olá", "approved": True}
    assert approval_state(legacy, unit) == "legacy", "revisões anteriores ao 004-B valem"
    valid = {**legacy, "translation_source": "HELLO",
             "approved_basis": approval_basis("HELLO", "olá")}  # fmt: skip
    assert approval_state(valid, unit) == "valid"
    assert approval_state({**valid, "final_translation": "oi"}, unit) == "invalidated"


def test_cli_refuses_stale_approval(work_out: tuple[Path, Path, FakeEngine]) -> None:  # noqa: F811
    _work, out, _engine = work_out
    _pid, unit = _first(out)
    run_cli("review", "set", str(out), unit["id"], "--source-text", "OTHER TEXT")
    result = run_cli("review", "approve", str(out), unit["id"])
    assert result.returncode != 0 and "obsoleta" in (result.stderr + result.stdout)
    ok = run_cli("review", "set", str(out), unit["id"], "--translation", "outro", "--approve")
    assert ok.returncode == 0
    raw = json.loads((out / "review.json").read_text(encoding="utf-8"))["units"][unit["id"]]
    assert raw["translation_source"] == "OTHER TEXT"
    assert raw["approved_basis"] == approval_basis("OTHER TEXT", "outro")


# ------------------------------------------------------------------ §6.2


def _unit(state: str, reasons: list[str], **kw: Any) -> dict[str, Any]:
    return {"state": state, "reasons": reasons, "translation_status": "approved",
            "visual_approved": True, **kw}  # fmt: skip


def test_professional_needs_drawing_or_explicit_human_keep() -> None:
    failed = unit_standing(_unit("preserved", ["unsafe_background: fundo complexo"]))
    assert failed.disposition == "preserved_by_failure"
    assert not failed.finalized, "aprovada mas não desenhada por falha técnica"
    kept = unit_standing(_unit("preserved", ["manual_mark"], translation_status="translated"))
    assert kept.disposition == "kept_by_human" and kept.finalized
    drawn = unit_standing(_unit("rendered", []))
    assert drawn.disposition == "drawn" and drawn.finalized
    blocked = unit_standing(_unit("failed", ["erro"]))
    assert blocked.disposition == "blocked" and not blocked.finalized
    page = page_standing([_unit("preserved", ["overflow"]), _unit("rendered", [])])
    assert not page.finalized and page.not_drawn == 1


# ------------------------------------------------------------------ §6.3


def test_profile_overrides_are_recorded_and_verifiable(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
    tmp_path: Path,
) -> None:
    _work, out, _engine = work_out
    overrides = tmp_path / "over.yaml"
    overrides.write_text("max_size: 30\n", encoding="utf-8")
    options = make_options(profile="pt-BR-v9", profile_overrides=overrides)
    rp.render_project(out, options=options)
    rows = rp.render_status(out, verify=True)["pages"]
    assert all(r["current"] for r in rows), rows
    overrides.write_text("max_size: 20\n", encoding="utf-8")  # o arquivo não importa mais
    assert all(r["current"] for r in rp.render_status(out, verify=True)["pages"])


def test_unverifiable_component_is_not_current(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _work, out, _engine = work_out
    rp.render_project(out, options=V9)
    real = integrity._currency

    def with_unknown(*args: Any) -> list[str]:
        reasons = real(*args)
        args[-1].unverifiable.append("provedor de inpainting 'desconhecido'")
        return reasons

    monkeypatch.setattr(integrity, "_currency", with_unknown)
    rows = rp.render_status(out, verify=True)["pages"]
    assert rows and not any(r["current"] for r in rows)
    assert any("não verificável" in p for r in rows for p in r["problems"])
    with pytest.raises(rp.ExportBlockedError):
        rp.export_rendered_project(out, tmp_path / "x", mode="automatic")
    assert not (tmp_path / "x").exists()


def test_legacy_overridden_profile_without_values_is_unverifiable() -> None:
    out = integrity.PageCheck(page="p", page_id="p", chapter=None, output=None)
    comps = {"profile": {"id": "pt-BR-v9", "sha256": "x", "overridden": True}}
    integrity._currency(Path(), "p", {}, comps, _EmptyReview(), {}, _NoFonts(), out)
    assert out.unverifiable


class _EmptyReview:
    def page_digest(self, _page: str) -> str:
        return ""


class _NoFonts:
    pass


# ------------------------------------------------------------------ §6.4


def test_reads_retry_until_consistent(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _work, out, _engine = work_out
    ticks = iter(range(1000))
    real = editor._fingerprint
    monkeypatch.setattr(editor, "_fingerprint", lambda p: (next(ticks),))
    with pytest.raises(editor.EditConflictError, match="mudou durante"):
        editor.list_pages(out)
    calls = {"n": 0}

    def settles(p: Path) -> Any:
        calls["n"] += 1
        return (0,) if calls["n"] > 2 else (calls["n"],)

    monkeypatch.setattr(editor, "_fingerprint", settles)
    assert editor.list_pages(out)
    monkeypatch.setattr(editor, "_fingerprint", real)


def test_bulk_reports_partial_and_conflicts(
    work_out: tuple[Path, Path, FakeEngine],  # noqa: F811
) -> None:
    _work, out, _engine = work_out
    pages = editor.list_pages(out)
    first = editor.list_units(out, pages[0]["page_id"])[0]
    second = editor.list_units(out, pages[1]["page_id"])[0]
    # Outra pessoa edita a primeira unidade depois da leitura.
    editor.edit_translation(out, first["id"], "edição concorrente", expected_revision=0)
    result = editor._bulk(out, [(first["id"], 0), (second["id"], 0)], editor.approve)
    assert [d["id"] for d in result["done"]] == [second["id"]]
    assert [c["id"] for c in result["conflicts"]] == [first["id"]]
    assert result["partial"] and result["requested"] == 2
    view = editor.get_unit(out, first["id"])
    assert view["layers"]["reviewed"] == "edição concorrente", "a edição concorrente vale"
    assert view["approval_state"] == "none"


# ------------------------------------------------------------ §7/§8 linguística


def test_sentence_case_only_changes_machine_input() -> None:
    from mcp_translate_img.translation.casing import names_from_mixed_case, sentence_case

    assert sentence_case("MR. KANG, I'M HERE. WHAT?", "en") == ("Mr Kang, I'm here. What?", True)
    assert sentence_case("Already mixed Case", "en") == ("Already mixed Case", False)
    assert sentence_case("123 !!", "en")[1] is False
    known = names_from_mixed_case(["Then we met Kestrel at the gate."])
    assert sentence_case("KESTREL IS HERE.", "en", known_terms=known)[0] == "Kestrel is here."
    assert sentence_case("ПРИВЕТ, МИР.", "ru")[0] == "Привет, мир."


def test_engine_sends_sentence_case_and_keeps_source() -> None:
    from mcp_translate_img.translation.engine import TranslationSettings, translate_units
    from tests.test_translation_core import units_of

    seen: list[str] = []

    class Spy:
        name, is_remote, is_mock = "spy", False, False

        def route(self, s: str, t: str) -> list[str]:
            return [s, t]

        def translate_texts(self, texts: Any, s: str, t: str) -> list[str]:
            seen.extend(texts)
            return ["eu vou te derrotar." for _ in texts]

        def describe(self) -> dict[str, Any]:
            return {"name": "spy"}

    [res] = translate_units(units_of("I WILL DEFEAT YOU."), Spy(), TranslationSettings("pt-BR"))
    assert seen == ["I will defeat you."]
    assert res.source_text == "I WILL DEFEAT YOU.", "origem (OCR) intacta"
    seen.clear()
    off = TranslationSettings("pt-BR", normalize_case=False)
    translate_units(units_of("I WILL DEFEAT YOU."), Spy(), off)
    assert seen == ["I WILL DEFEAT YOU."], "desligável"


@pytest.mark.parametrize(
    ("source", "target", "fragment"),
    [
        ("I WILL DEFEAT YOU.", "eu vou defeat você.", "defeat"),
        ("THE HEAVENLY DEMON HAS ARRIVED.", "o heavenly demon chegou.", "heavenly demon"),
        ("WE CAN'T LET HIM ESCAPE.", "não podemos let him escape.", "let him escape"),
        ("HE WENT INTO THE ROOM.", "ele entrou na room.", "room"),
        ("IT HAS BEEN SLOWLY FADING.", "tem sido slowly fading.", "slowly fading"),
    ],
)
def test_residual_language_with_positions(source: str, target: str, fragment: str) -> None:
    from mcp_translate_img.translation.checks import check_translation

    [finding] = [f for f in check_translation(source, target, "en", "pt-BR")
                 if f.code == "residual_language"]  # fmt: skip
    assert finding.blocking
    start, end, text, _reason = finding.spans[0]
    assert target[start:end] == text == fragment
    assert finding.to_dict()["spans"][0][2] == fragment


def test_residual_language_respects_names_glossary_and_shared_words() -> None:
    from mcp_translate_img.translation.checks import check_translation

    def codes(src: str, tgt: str, **kw: Any) -> set[str]:
        return {f.code for f in check_translation(src, tgt, "en", "pt-BR", **kw)}

    assert "residual_language" not in codes("Kestrel Vane waits.", "Kestrel Vane espera.")
    assert "residual_language" not in codes("THE SKY DEMON ARRIVED.", "o sky demon chegou.",
                                            known_terms=["Sky Demon"])  # fmt: skip
    assert "residual_language" not in codes("IT IS A REAL HOTEL.", "é um hotel real.")
    assert "residual_language" not in codes("VISIT EXAMPLE.COM", "visite example.com")
    assert "residual_language" not in codes("GRRRR...", "grrrr...")


def test_residual_language_other_pairs_and_no_auto_fix() -> None:
    from mcp_translate_img.translation.checks import check_translation

    text = "ele entrou na room."
    found = check_translation("HE WENT INTO THE ROOM.", text, "en", "es")
    assert any(f.code == "residual_language" for f in found)
    assert text == "ele entrou na room.", "nada é corrigido"
    assert not [f for f in check_translation("こんにちは", "olá", "ja", "pt-BR")
                if f.code == "residual_language"]  # fmt: skip


@pytest.mark.parametrize(
    ("source", "target", "code"),
    [
        ("ONE WRONG STEP AND YOU FALL INTO THE RIVER.", "um passo errado e ele cai no rio.",
         "possible_person_shift"),
        ("I SAW HIM YESTERDAY.", "eu vi ela ontem.", "possible_gender_shift"),
        ("THE BRIDGE IS OLD AND THE ROPES ARE WEAK.", "a ponte, a ponte, a ponte, a ponte.",
         "possible_repetition"),
        ("WAIT.", "espere um pouco porque nós vamos todos juntos para a cidade grande amanhã "
         "cedo de manhã.", "possible_addition"),
        ("HELLO THERE.", "olá 안녕 amigo.", "possible_mixed_script"),
        ("WE WILL GO TO THE CASTLE.", "nós vamos ao castelo e", "possible_incomplete"),
        ("I CAN'T DO IT.", "eu posso fazer isso.", "possible_negation_loss"),
    ],
)  # fmt: skip
def test_extended_checks_flag(source: str, target: str, code: str) -> None:
    from mcp_translate_img.translation.checks import check_translation

    assert code in {f.code for f in check_translation(source, target, "en", "pt-BR")}


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("ONE WRONG STEP AND YOU FALL INTO THE RIVER.", "um passo errado e você cai no rio."),
        ("THANK YOU, SIR!", "obrigado, senhor!"),
        ("HE SAID HE WOULD COME.", "ele disse que viria."),
        ("HAHAHA! HAHAHA!", "hahaha! hahaha!"),
        ("NO, NO, NO!", "não, não, não!"),
    ],
)
def test_extended_checks_accept(source: str, target: str) -> None:
    from mcp_translate_img.translation.checks import check_translation

    assert not [f.code for f in check_translation(source, target, "en", "pt-BR")
                if f.blocking]  # fmt: skip
