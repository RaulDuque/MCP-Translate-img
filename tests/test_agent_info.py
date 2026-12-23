"""translate-img agent: guia, catálogo gerado da CLI e verificação sem rede."""

from __future__ import annotations

import json

import pytest

from mcp_translate_img import cli
from mcp_translate_img.agent_info import command_catalog, guide_text, readiness


def test_guide_is_packaged_and_honest() -> None:
    text = guide_text()
    assert "translate-img agent commands --json" in text
    assert "Ainda não existe servidor MCP" in text, "não promete o que é da Fase 5"
    assert "pendente de revisão" in text


def test_catalog_lists_every_subcommand_from_real_parsers() -> None:
    catalog = command_catalog()
    names = {c["command"] for c in catalog["commands"]}
    assert {f"translate-img {s}" for s in cli.SUBCOMMANDS} <= names
    assert catalog["mcp_server"] is False and catalog["rest_api"] is False
    project = next(c for c in catalog["commands"] if c["command"] == "translate-img project")
    actions = {a["command"] for a in project["actions"]}
    assert "translate-img project side-by-side" in actions
    run = next(a for a in project["actions"] if a["command"] == "translate-img project run")
    flags = {o["name"] for o in run["options"]}
    assert {"--output", "--to", "--from"} <= flags


def test_readiness_never_uses_network(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    def refuse(*_a: object, **_k: object) -> None:
        raise AssertionError("agent check não pode usar a rede")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    data = readiness()
    assert set(data["extras"]) == {"ocr", "translate", "render", "inpaint"}
    assert isinstance(data["next_steps"], list)


def test_cli_agent_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["agent", "commands", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["program"] == "translate-img"
    assert cli.main(["agent", "guide"]) == 0
    assert capsys.readouterr().out.startswith("# translate-img")
    assert cli.main(["agent", "check", "--json"]) == 0
    assert "ready" in json.loads(capsys.readouterr().out)
