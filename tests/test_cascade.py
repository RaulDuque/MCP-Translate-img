"""004-D §12-§16: cascata de motores locais e cache das respostas do modelo."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img.translation.engine import engine_label, translate_units
from mcp_translate_img.translation.llm import (
    ContextItem,
    LlmContextProvider,
    LlmSettings,
    PageContext,
)
from mcp_translate_img.translation.llm_cache import LlmCache, request_key
from tests.test_contextual_translation import (
    SETTINGS,
    DictProvider,
    FakeContextual,
    _answer,
    _units,
)


class Named(FakeContextual):
    def __init__(self, key: str, table: dict[str, str]) -> None:
        super().__init__(table)
        self.key = key


def test_cascade_second_engine_only_sees_units_still_flagged() -> None:
    fast = DictProvider({"I won't go.": "Eu vou.", "I can't stay.": "Eu fico.",
                         "Thank you.": "Obrigado."})  # fmt: skip
    first = Named("qwen", {"I won't go.": "Eu não vou."})  # resolve só a 1ª
    second = Named("gemma", {"I can't stay.": "Eu não posso ficar."})
    a, b, c = translate_units(_units("I won't go.", "I can't stay.", "Thank you."), fast,
                              SETTINGS, reviser=[first, second])  # fmt: skip
    ((items1, _),) = first.calls
    ((items2, _),) = second.calls
    assert sorted(i.text for i in items1) == ["I can't stay.", "I won't go."]
    assert [i.text for i in items2] == ["I can't stay."], "resolvida no estágio 1 não sobe"
    assert a.text == "Eu não vou." and b.text == "Eu não posso ficar." and c.text == "Obrigado."
    # Registros: cada estágio identificado; quem foi substituído e por quem.
    rec_b = b.alternatives
    assert [r["stage"] for r in rec_b] == [1, 2]
    assert rec_b[0]["engine"] == "fake-llm:qwen" and rec_b[0]["adopted"] is False
    assert rec_b[1]["engine"] == "motor rápido" and rec_b[1]["replaced_by"] == "fake-llm:gemma"
    assert a.alternatives[0]["replaced_by"] == "fake-llm:qwen"
    assert a.needs_review and b.needs_review, "adotadas continuam pendentes (regra 21)"


def test_cascade_records_who_wrote_the_text_being_replaced() -> None:
    fast = DictProvider({"I won't go.": "Eu vou."})
    first = Named("qwen", {"I won't go.": "Eu não vou embora."})
    second = Named("gemma", {"I won't go.": "Eu não vou."})
    (out,) = translate_units(_units("I won't go."), fast, SETTINGS, reviser=[first, second])
    # A 1ª já resolve: a 2ª nem é chamada (nenhum problema restante).
    assert out.text == "Eu não vou embora." and not second.calls


def test_engine_label() -> None:
    assert engine_label(Named("qwen", {})) == "fake-llm:qwen"
    assert engine_label(DictProvider({})) == str(DictProvider({}).name)


# ------------------------------------------------------------------- cache


def _provider(tmp_path: Path, **kw: Any) -> LlmContextProvider:
    (tmp_path / "m.gguf").write_bytes(b"x")
    return LlmContextProvider(LlmSettings(
        server_binary=tmp_path / "s.exe", model_path=tmp_path / "m.gguf",
        accept_unverified_model=True, **kw,
    ))  # fmt: skip


def test_cache_replays_without_server_and_is_revalidated(tmp_path: Path) -> None:
    cache = tmp_path / "llm-cache.sqlite"
    live = _provider(tmp_path, cache_path=cache)
    calls: list[int] = []

    def chat(messages: Any, schema: Any, temperature: float, max_tokens: int | None = None) -> str:
        calls.append(1)
        return _answer(("u1", "um"))

    live.server.start = lambda: None  # type: ignore[method-assign]
    live.server.chat = chat  # type: ignore[method-assign]
    items = [ContextItem("p/g1", "One.")]
    assert live.translate_in_context(items, PageContext(), "en", "pt") == {"p/g1": "um"}
    live.close()
    replay = _provider(tmp_path, cache_path=cache, cache_only=True)

    def boom() -> None:
        raise AssertionError("servidor não pode iniciar em modo somente-cache")

    replay.server.start = boom  # type: ignore[method-assign]
    assert replay.translate_in_context(items, PageContext(), "en", "pt") == {"p/g1": "um"}
    assert calls == [1]
    # Pedido diferente (outro texto): falta no cache vira falha da unidade, sem servidor.
    other = [ContextItem("p/g2", "Two.")]
    assert replay.translate_in_context(other, PageContext(), "en", "pt") == {}
    assert any("ausente no cache" in p for p in replay.problems)
    replay.close()


def test_cache_key_covers_every_request_detail() -> None:
    base = {"messages": [{"role": "user", "content": "a"}], "temperature": 0.2, "max_tokens": 10}
    k = request_key("m", "sha", base)
    assert k == request_key("m", "sha", dict(base))
    assert k != request_key("m2", "sha", base)
    assert k != request_key("m", "sha2", base)
    assert k != request_key("m", "sha", {**base, "temperature": 0.3})
    assert k != request_key("m", "sha", {**base, "max_tokens": 11})


def test_cache_only_requires_a_path(tmp_path: Path) -> None:
    from mcp_translate_img.errors import ConfigError

    with pytest.raises(ConfigError):
        _provider(tmp_path, cache_only=True)


def test_cache_store(tmp_path: Path) -> None:
    c = LlmCache(tmp_path / "c.sqlite")
    assert c.get("k") is None
    c.put("k", "m", "raw")
    assert c.get("k") == "raw" and c.count() == 1 and c.count("m") == 1
    c.put("big", "m", "x" * (5 << 20))  # acima do teto: não guarda
    assert c.get("big") is None
    c.close()


# ------------------------------------------------------- cascata no projeto inteiro


class EchoProvider:
    """Motor rápido que devolve a origem: toda unidade fica 'idêntica' (encaminhada)."""

    name = "echo"
    is_remote = False
    is_mock = False

    def route(self, source: str, target: str) -> list[str]:
        return [source, target]

    def translate_texts(self, texts: Any, source: str, target: str) -> list[str]:
        return list(texts)

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "version": "1"}

    def describe_route(self, source: str, target: str) -> list[dict[str, Any]]:
        return [self.describe()]


def _fake_server(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """Servidor falso no nível HTTP: o cache real e as validações reais são usados."""
    import json

    from mcp_translate_img.translation import llm as llm_mod

    log: dict[str, list[str]] = {"started": [], "asked": []}

    def start(self: Any) -> None:
        log["started"].append(self.settings.model_path.name)

    def chat(self: Any, messages: Any, schema: Any, temperature: float,
             max_tokens: int | None = None) -> str:  # fmt: skip
        model = self.settings.model_path.name
        payload = json.loads(messages[1]["content"].split("Dados (JSON):\n", 1)[1])
        out = []
        for unit in payload["unidades"]:
            log["asked"].append(f"{model}:{unit['texto']}")
            if model == "a.gguf":  # resolve só o capítulo 1
                src = unit["texto"]
                text = (src.replace("Chapter", "Capítulo").replace("page", "página")
                        if "Chapter 1" in src else src)  # fmt: skip
            else:
                text = re.sub(r"Chapter (\d+) page (\d+)", r"Cap. \1, pág. \2", unit["texto"])
                text = text.replace("Jack Valantier activates the warp drive!",
                                    "Jack Valantier ativa o motor de dobra!")  # fmt: skip
            out.append({"id": unit["id"], "texto": text})
        return json.dumps({"traducoes": out})

    monkeypatch.setattr(llm_mod.LlamaServer, "start", start)
    monkeypatch.setattr(llm_mod.LlamaServer, "chat", chat)
    monkeypatch.setattr(llm_mod.LlamaServer, "stop", lambda self: None)
    return log


def _cascade_options(tmp_path: Path) -> Any:
    from mcp_translate_img.translation import project as pj

    (tmp_path / "llama-server.exe").write_bytes(b"x")
    for name in ("a.gguf", "b.gguf"):
        (tmp_path / name).write_bytes(b"x")

    def llm(name: str) -> LlmSettings:
        return LlmSettings(server_binary=tmp_path / "llama-server.exe",
                           model_path=tmp_path / name, accept_unverified_model=True,
                           accept_unverified_server=True)  # fmt: skip

    return pj.ProjectOptions(target_language="pt-BR", source_language="en",
                             contextual="cascade", llm=llm("a.gguf"),
                             cascade_llm=llm("b.gguf"))  # fmt: skip


def test_project_cascade_runs_in_stages_and_resumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from mcp_translate_img.translation import project as pj
    from tests.test_analysis import FakeDetector
    from tests.test_project import fake_engine, make_work

    log = _fake_server(monkeypatch)
    monkeypatch.setattr(pj, "verify_server_binary", lambda s: None, raising=False)
    work = make_work(tmp_path / "obra", chapters=2, pages=2)
    out = tmp_path / "saida"
    opts = _cascade_options(tmp_path)
    report = pj.run_project(work, out, opts, engine=fake_engine(2, 2),
                            detector=FakeDetector(), provider=EchoProvider())  # fmt: skip
    assert not report.failed
    # O 1º modelo nunca é iniciado no estágio 2 (respostas só do cache).
    assert log["started"].count("a.gguf") >= 1
    first_b = log["started"].index("b.gguf")
    assert "a.gguf" not in log["started"][first_b:]
    asked_b = [a for a in log["asked"] if a.startswith("b.gguf:")]
    assert asked_b and not any("Chapter 1 page" in a for a in asked_b), (
        "o que o 1º modelo resolveu não sobe para o 2º"
    )
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    assert manifest["cascade"]["stage"] == 3 and manifest["cascade"]["stage1_cache_misses"] == 0
    assert manifest["settings"]["cascade_model"] == "b.gguf"
    assert (out / "llm-cache.sqlite").is_file()
    page = json.loads((out / "pages/Capitulo-1/1.png.translation.json").read_text("utf-8"))
    unit = page["units"][0]
    assert unit["final_translation"] is None
    assert unit["styled_translation"] == "Capítulo 1 página 1."
    assert unit["alternatives"][0]["replaced_by"] == "llamacpp:a.gguf"
    assert unit["needs_review"], "tradução de modelo continua pendente (regra 21)"
    other = json.loads((out / "pages/Capitulo-2/1.png.translation.json").read_text("utf-8"))
    stages = [a.get("stage") for a in other["units"][0]["alternatives"]]
    assert stages == [1, 2] and other["units"][0]["styled_translation"] == "Cap. 2, pág. 1."
    # Retomada: nada é refeito e nenhum modelo é iniciado.
    log["started"].clear()
    log["asked"].clear()
    again = pj.run_project(work, out, opts, engine=fake_engine(2, 2),
                           detector=FakeDetector(), provider=EchoProvider())  # fmt: skip
    assert len(again.reused) == 4 and not again.processed
    assert log["started"] == [] and log["asked"] == []


def test_cascade_rerun_after_completion_asks_first_model_for_new_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Concluída a cascata, páginas novas passam de novo pelo 1º modelo (estágio 1)."""
    import json

    from mcp_translate_img.translation import project as pj
    from tests.test_analysis import FakeDetector
    from tests.test_project import fake_engine, make_work

    log = _fake_server(monkeypatch)
    monkeypatch.setattr(pj, "verify_server_binary", lambda s: None, raising=False)
    work = make_work(tmp_path / "obra", chapters=2, pages=1)
    out = tmp_path / "saida"
    opts = _cascade_options(tmp_path)
    pj.run_project(work, out, opts, engine=fake_engine(2, 2),
                   detector=FakeDetector(), provider=EchoProvider())  # fmt: skip
    make_work(work, chapters=2, pages=2)  # chega uma página nova por capítulo
    log["asked"].clear()
    again = pj.run_project(work, out, opts, engine=fake_engine(2, 2),
                           detector=FakeDetector(), provider=EchoProvider())  # fmt: skip
    assert not again.failed
    assert any(a.startswith("a.gguf:") and "Chapter 1 page 2" in a for a in log["asked"])
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    assert manifest["cascade"]["stage"] == 3 and manifest["cascade"]["stage1_cache_misses"] == 0


def test_cascade_requires_both_models(tmp_path: Path) -> None:
    from mcp_translate_img.errors import ConfigError
    from mcp_translate_img.translation import project as pj

    opts = _cascade_options(tmp_path)
    with pytest.raises(ConfigError, match="segundo modelo"):
        pj.ProjectOptions(target_language="pt-BR", contextual="cascade", llm=opts.llm)


# --------------------------------------------------- motor por unidade (L65, §17)


def test_person_can_send_one_unit_to_the_contextual_engine() -> None:
    from mcp_translate_img.translation.engine import UnitOverride

    fast = DictProvider({"Thank you.": "Obrigado.", "See you.": "Até."})
    llm = Named("qwen", {"Thank you.": "Valeu.", "See you.": "Até mais."})
    a, b = translate_units(_units("Thank you.", "See you."), fast, SETTINGS, reviser=llm,
                           overrides={"p1/g000": UnitOverride(engine="contextual")})  # fmt: skip
    ((items, _),) = llm.calls
    assert [i.text for i in items] == ["Thank you."], "sem problema, só vai quem foi pedido"
    assert a.text == "Valeu." and a.alternatives[0]["reason"] == "user_requested"
    assert a.needs_review, "tradução de modelo continua pendente"
    assert b.text == "Até." and not b.alternatives


def test_person_can_keep_one_unit_on_the_fast_engine() -> None:
    from mcp_translate_img.translation.engine import UnitOverride

    fast = DictProvider({"I won't go.": "Eu vou."})
    llm = Named("qwen", {"I won't go.": "Eu não vou."})
    (out,) = translate_units(_units("I won't go."), fast, SETTINGS, reviser=llm,
                             overrides={"p1/g000": UnitOverride(engine="fast")})  # fmt: skip
    assert not llm.calls and out.text == "Eu vou." and out.needs_review


def test_user_request_still_rejects_new_problems() -> None:
    from mcp_translate_img.translation.engine import UnitOverride

    fast = DictProvider({"I have 3 swords.": "Eu tenho 3 espadas."})
    llm = Named("qwen", {"I have 3 swords.": "Eu tenho espadas."})
    (out,) = translate_units(_units("I have 3 swords."), fast, SETTINGS, reviser=llm,
                             overrides={"p1/g000": UnitOverride(engine="contextual")})  # fmt: skip
    assert out.text == "Eu tenho 3 espadas."
    assert out.alternatives[0]["reason"] == "introduces_problems"


def test_contextual_request_without_model_is_flagged() -> None:
    from mcp_translate_img.translation.engine import UnitOverride

    fast = DictProvider({"Thank you.": "Obrigado."})
    (out,) = translate_units(_units("Thank you."), fast, SETTINGS,
                             overrides={"p1/g000": UnitOverride(engine="contextual")})  # fmt: skip
    assert out.needs_review and any("não tem modelo" in r for r in out.review_reasons)


def test_review_file_and_editor_accept_only_known_engines(tmp_path: Path) -> None:
    from mcp_translate_img.errors import TranslationInputError
    from mcp_translate_img.translation.review import _check_unit

    assert _check_unit("p/g1", {"engine": "contextual"})["engine"] == "contextual"
    with pytest.raises(TranslationInputError, match="engine"):
        _check_unit("p/g1", {"engine": "gpt"})
    from mcp_translate_img import editor

    with pytest.raises(editor.InputValidationError, match="motor inválido"):
        editor.request_retranslation(tmp_path, "p/g1", expected_revision=0, engine="gpt")
