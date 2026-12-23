"""Explicação do programa para agentes de IA (``translate-img agent``).

- ``guide``: guia em Markdown embutido no pacote (``agent_guide.md``);
- ``commands``: catálogo de comandos e opções gerado dos próprios parsers da CLI,
  portanto sempre igual à versão instalada;
- ``check``: o que está pronto nesta máquina (extras instalados, modelos OCR e de
  tradução), sem baixar nada e sem rede.

Não é um servidor MCP (Fase 5): só descreve a CLI, que é a interface estável.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

from mcp_translate_img import __version__

GUIDE_FILE = Path(__file__).with_name("agent_guide.md")
CATALOG_VERSION = 1
#: Extras do pacote -> módulo que prova que estão instalados.
EXTRAS = {
    "ocr": "rapidocr",
    "translate": "ctranslate2",
    "render": "cv2",
    "inpaint": "onnxruntime",
}


def guide_text() -> str:
    return GUIDE_FILE.read_text(encoding="utf-8")


def _options(parser: argparse.ArgumentParser) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for action in parser._actions:
        if isinstance(action, (argparse._HelpAction, argparse._SubParsersAction)):
            continue
        if isinstance(action, argparse._VersionAction):
            continue
        entry: dict[str, Any] = {
            "name": action.option_strings[0] if action.option_strings else action.dest,
            "positional": not action.option_strings,
            "required": bool(action.required) or not action.option_strings,
            "help": action.help or "",
        }
        if len(action.option_strings) > 1:
            entry["aliases"] = list(action.option_strings[1:])
        if action.choices is not None:
            entry["choices"] = [str(c) for c in action.choices]
        if action.nargs == 0:
            entry["flag"] = True
        out.append(entry)
    return out


def _describe(parser: argparse.ArgumentParser, name: str) -> dict[str, Any]:
    item: dict[str, Any] = {
        "command": name,
        "description": " ".join((parser.description or "").split()),
        "options": _options(parser),
    }
    subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if subs:
        helps = {c.dest: c.help or "" for c in subs[0]._choices_actions}
        item["actions"] = [
            {**_describe(sub, f"{name} {action}"), "summary": helps.get(action, "")}
            for action, sub in subs[0].choices.items()
        ]
    return item


def command_catalog() -> dict[str, Any]:
    """Todos os comandos da CLI, lidos dos parsers reais."""
    from mcp_translate_img import cli

    commands = [_describe(cli.build_parser(), "translate-img")]
    for name, (builder, _run) in cli.subcommand_builders().items():
        commands.append(_describe(builder(), f"translate-img {name}"))
    return {
        "catalog_version": CATALOG_VERSION,
        "program": "translate-img",
        "version": __version__,
        "interface": "cli",
        "mcp_server": False,
        "rest_api": False,
        "notes": [
            "Servidor MCP e API REST são da Fase 5 e ainda não existem.",
            "Use --json para ler resultados; logs vão para stderr.",
            "Exit: 0 ok, 1 inesperado, 2 entrada inválida, 3 não implementado, "
            "4 parcial, 5 OCR indisponível.",
        ],
        "commands": commands,
    }


def readiness() -> dict[str, Any]:
    """O que já funciona nesta máquina. Não baixa nada e não usa a rede."""
    extras = {name: importlib.util.find_spec(mod) is not None for name, mod in EXTRAS.items()}
    ocr: dict[str, Any] = {"ready": False}
    mt: dict[str, Any] = {"ready": False}
    try:
        from mcp_translate_img.config import AppConfig
        from mcp_translate_img.ocr.models import models_status

        config = AppConfig.from_env()
        status = models_status(config.models_dir)
        ready = sorted(n for n, p in status["profiles"].items() if p["ready"])
        ocr = {"ready": bool(ready), "profiles": ready, "models_dir": status["models_dir"]}
        from mcp_translate_img.translation.packages import packages_status

        rows = packages_status(config.models_dir)["packages"]
        installed = sorted(str(r.get("key")) for r in rows if r["installed"])
        mt = {"ready": bool(installed), "packages": installed}
    except Exception as exc:
        ocr.setdefault("error", str(exc))
    next_steps = []
    missing = [name for name in ("ocr", "translate", "render") if not extras[name]]
    if missing:
        next_steps.append(f'python -m pip install -e ".[{",".join(missing)}]"')
    if not ocr.get("ready"):
        next_steps.append("translate-img models prepare")
    if not mt.get("ready"):
        next_steps.append(
            "translate-img mt-models list  (escolha um pacote; o download pede consentimento)"
        )
    return {
        "version": __version__,
        "python": sys.version.split()[0],
        "extras": extras,
        "ocr_models": ocr,
        "translation_packages": mt,
        "ready": not next_steps,
        "next_steps": next_steps,
    }


def build_agent_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img agent",
        description=(
            "Explica o programa para agentes de IA (Claude, Codex, Cursor, Gemini...): "
            "guia de uso, catálogo de comandos gerado da própria CLI e verificação do "
            "que está instalado. Não baixa nada e não abre servidor."
        ),
    )
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("guide", help="guia em Markdown: instalar, conectar, tarefas, regras")
    commands = actions.add_parser("commands", help="todos os comandos e opções desta versão")
    commands.add_argument("--json", action="store_true", help="catálogo em JSON")
    check = actions.add_parser("check", help="o que está pronto nesta máquina")
    check.add_argument("--json", action="store_true", help="resultado em JSON")
    return parser


def _commands_text(catalog: dict[str, Any]) -> str:
    lines = [f"translate-img {catalog['version']} — comandos (interface: CLI)"]

    def walk(item: dict[str, Any], depth: int) -> None:
        summary = item.get("summary") or item["description"][:90]
        lines.append(f"{'  ' * depth}{item['command']}  — {summary}")
        for sub in item.get("actions", []):
            walk(sub, depth + 1)

    for item in catalog["commands"]:
        walk(item, 0)
    lines.append("detalhes: translate-img agent commands --json | translate-img <comando> --help")
    return "\n".join(lines)


def run_agent(args: argparse.Namespace) -> int:
    if args.action == "guide":
        sys.stdout.write(guide_text())
        return 0
    if args.action == "commands":
        catalog = command_catalog()
        text = (
            json.dumps(catalog, ensure_ascii=False, indent=2)
            if args.json
            else _commands_text(catalog)
        )
        sys.stdout.write(text + "\n")
        return 0
    data = readiness()
    if args.json:
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    else:
        state = "pronto" if data["ready"] else "faltam passos"
        lines = [f"translate-img {data['version']}: {state}"]
        lines += [f"  extra {k}: {'ok' if v else 'ausente'}" for k, v in data["extras"].items()]
        lines.append(f"  modelos OCR: {'ok' if data['ocr_models'].get('ready') else 'ausentes'}")
        lines.append(
            "  pacotes de tradução: "
            + (", ".join(data["translation_packages"].get("packages", [])) or "nenhum")
        )
        lines += [f"  próximo: {step}" for step in data["next_steps"]]
        sys.stdout.write("\n".join(lines) + "\n")
    return 0
