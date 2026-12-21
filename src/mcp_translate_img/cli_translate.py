"""Subcomandos de tradução da CLI (Fase 3).

Mantidos fora de ``cli.py`` para que a análise continue enxuta. Cada
``build_*_parser`` devolve o parser; cada ``run_*`` recebe ``(args, config)`` e
devolve o código de saída.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from mcp_translate_img.config import AppConfig

_LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"]


def _common(parser: argparse.ArgumentParser, *, models: bool = True) -> None:
    if models:
        parser.add_argument("--models-dir", type=Path, metavar="DIR", help="pasta dos modelos")
    parser.add_argument("--json", action="store_true", help="resultado em JSON no stdout")
    parser.add_argument("--log-level", choices=_LOG_LEVELS, type=str.upper)


def emit(data: Any, as_json: bool, text: str) -> None:
    if as_json:
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    elif text:
        sys.stdout.write(text + "\n")


# ------------------------------------------------------------------- mt-models


def build_mt_models_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img mt-models",
        description=(
            "Gerencia os pacotes de tradução local (formato Argos, executados por CTranslate2). "
            "Nenhum download acontece fora de 'prepare'. Pacotes ficam fora do repositório."
        ),
    )
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="catálogo: pares, tamanhos, licenças, qualidade")
    _common(listing, models=False)
    prep = actions.add_parser("prepare", help="instalar pacotes (conferindo SHA-256)")
    prep.add_argument("--package", action="append", metavar="KEY", help="ex.: en_pb; pode repetir")
    prep.add_argument("--pair", action="append", metavar="SRC:TGT", help="ex.: ko:pt-BR")
    prep.add_argument(
        "--from-dir", type=Path, metavar="DIR", help="usar .argosmodel locais (sem rede)"
    )
    prep.add_argument("--offline", action="store_true", help="nunca baixar")
    prep.add_argument(
        "--accept-unverified-license",
        action="store_true",
        help="permitir pacotes cuja licença não está declarada (decisão do proprietário)",
    )
    _common(prep)
    status = actions.add_parser("status", help="pacotes instalados e integridade")
    status.add_argument("--verify", action="store_true", help="recalcular SHA-256 dos arquivos")
    _common(status)
    return parser


def run_mt_models(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.translation import packages as pk

    if args.action == "list":
        rows = [p.to_dict() for p in pk.CATALOG.values()]
        lines = [
            f"{r['key']:6} {r['source']}→{r['target']:6} v{r['version']:4} "
            f"{r['size'] // 1048576:4} MiB  licença: {r['license']}"
            f"{'' if r['license_verified'] else ' (NÃO verificada)'}"
            f"{'' if r['supported'] else '  [não suportado]'}  qualidade: {r['quality_note']}"
            for r in rows
        ]
        emit(rows, args.json, "\n".join(lines))
        return 0
    if args.action == "status":
        status = pk.packages_status(config.models_dir, verify=args.verify)
        lines = [f"pasta: {status['translation_dir']}"]
        for row in status["packages"]:
            mark = "ok " if row["installed"] else "-- "
            lines.append(f"  {mark}{row['key']:6} {row['problem'] or ''}")
        emit(status, args.json, "\n".join(lines))
        return 0

    keys: list[str] = list(args.package or [])
    for pair in args.pair or []:
        source, _, target = pair.partition(":")
        keys.extend(p.key for p in pk.packages_for_pair(source, target))
    if not keys:
        keys = ["en_pb"]
    keys = list(dict.fromkeys(keys))
    quiet = args.json

    def progress(msg: str) -> None:
        if not quiet:
            print(msg, flush=True)

    results = pk.prepare_packages(
        keys,
        config.models_dir,
        from_dir=args.from_dir,
        allow_download=not args.offline,
        accept_unverified_license=args.accept_unverified_license,
        progress=progress,
    )
    emit(results, args.json, f"pacotes prontos: {', '.join(keys)}")
    return 0
