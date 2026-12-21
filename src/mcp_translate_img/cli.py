"""CLI ``translate-img``.

Códigos de saída:
  0  sucesso (``--dry-run``, ``--list-styles``, ``--show-config``, ``--version``)
  1  erro inesperado
  2  uso incorreto ou entrada/configuração inválida
  3  etapa do pipeline ainda não implementada (nenhum arquivo é gerado)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from mcp_translate_img import __version__
from mcp_translate_img.api import plan_job
from mcp_translate_img.config import AppConfig, list_styles, load_style_file
from mcp_translate_img.errors import NotImplementedStageError, TranslateImgError
from mcp_translate_img.models import InputKind

logger = logging.getLogger("mcp_translate_img")

EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_USAGE = 2
EXIT_NOT_IMPLEMENTED = 3

_DESCRIPTION = """\
Traduz imagens de mangás, manhwas e HQs preservando a arte.

ESTADO (v{version}): fundação. A validação de entrada/saída, os perfis de estilo
e o modo --dry-run funcionam. OCR, tradução e renderização AINDA NÃO estão
implementados: sem --dry-run, o comando valida tudo e termina com código 3
sem gerar nenhum arquivo.
"""

_EPILOG = """\
exemplos:
  translate-img pagina.png --to pt-BR --output saida --style pt-BR-v9 --dry-run
  translate-img capitulo.zip --to en --output saida --dry-run --json
  translate-img --list-styles

códigos de saída: 0 ok, 1 erro inesperado, 2 entrada inválida, 3 etapa não implementada.
variáveis de ambiente: veja .env.example (prefixo MCP_TRANSLATE_IMG_).
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img",
        description=_DESCRIPTION.format(version=__version__),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", nargs="?", type=Path, help="imagem (PNG/JPEG/WEBP), pasta ou ZIP")
    parser.add_argument(
        "-t", "--to", dest="target", metavar="LANG", help="idioma de destino (ex.: pt-BR, en)"
    )
    parser.add_argument(
        "-o", "--output", type=Path, metavar="DIR", help="pasta de saída (separada da entrada)"
    )
    parser.add_argument(
        "-s", "--style", metavar="ID", help="perfil de estilo, ex.: pt-BR-v9 (só para seu idioma)"
    )
    parser.add_argument(
        "--from",
        dest="source_language",
        metavar="LANG",
        help="idioma de origem; omitido = detecção automática (Fase 2)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="apenas validar e mostrar o plano; não grava nada"
    )
    parser.add_argument("--json", action="store_true", help="saída em JSON")
    parser.add_argument("--list-styles", action="store_true", help="listar perfis de estilo e sair")
    parser.add_argument(
        "--show-config", action="store_true", help="mostrar a configuração efetiva e sair"
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        type=str.upper,
        help="nível de log (padrão: MCP_TRANSLATE_IMG_LOG_LEVEL ou WARNING na CLI)",
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _configure_logging(level: str) -> None:
    root = logging.getLogger("mcp_translate_img")
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)
    root.propagate = False


def _emit(data: dict[str, Any] | list[Any], as_json: bool, text: str, out: TextIO) -> None:
    if as_json:
        out.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    else:
        out.write(text + "\n")


def _list_styles(config: AppConfig, as_json: bool) -> int:
    entries = []
    for style_id, path in sorted(list_styles(config).items()):
        try:
            profile = load_style_file(path)
            entries.append({"id": style_id, "locale": profile.locale, "path": str(path)})
        except TranslateImgError as exc:
            entries.append({"id": style_id, "error": str(exc), "path": str(path)})
    lines = [
        f"{e['id']}\t{e.get('locale', 'INVÁLIDO: ' + str(e.get('error')))}\t{e['path']}"
        for e in entries
    ]
    _emit(entries, as_json, "\n".join(lines) or "nenhum perfil encontrado", sys.stdout)
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config = AppConfig.from_env()
    except TranslateImgError as exc:
        _configure_logging("WARNING")
        logger.error("%s", exc)
        return exc.exit_code
    _configure_logging(
        args.log_level or ("WARNING" if config.log_level == "INFO" else config.log_level)
    )

    try:
        if args.show_config:
            data = config.to_dict()
            text = "\n".join(f"{k}: {v}" for k, v in data.items())
            _emit(data, args.json, text, sys.stdout)
            return EXIT_OK
        if args.list_styles:
            return _list_styles(config, args.json)

        missing = [
            flag
            for flag, value in (
                ("INPUT", args.input),
                ("--to", args.target),
                ("--output", args.output),
            )
            if value is None
        ]
        if missing:
            parser.error(f"argumentos obrigatórios ausentes: {', '.join(missing)}")

        job = plan_job(
            args.input,
            target_language=args.target,
            output=args.output,
            style=args.style,
            source_language=args.source_language,
            config=config,
        )
        if args.dry_run:
            text = "\n".join(
                [
                    "plano validado (dry-run, nada foi gravado):",
                    f"  entrada:  {job.source} [{job.input_kind.value}]",
                    f"  saída:    {job.output}",
                    f"  idioma:   {job.source_language or 'auto'} -> {job.target_language}",
                    f"  estilo:   {job.style_id or 'nenhum'}",
                ]
                + (
                    [f"  imagem:   {job.image_format} {job.width}x{job.height} sha256={job.sha256}"]
                    if job.input_kind is InputKind.IMAGE and job.image_format
                    else [f"  itens:    {job.options.get('member_count')}"]
                )
            )
            _emit({"dry_run": True, "job": job.to_dict()}, args.json, text, sys.stdout)
            return EXIT_OK
        stage = "detecção/OCR" if job.input_kind is InputKind.IMAGE else "ingestão em lote/OCR"
        raise NotImplementedStageError(stage, planned_phase=2)
    except TranslateImgError as exc:
        logger.error("%s", exc)
        return exc.exit_code
    except KeyboardInterrupt:
        logger.error("interrompido pelo usuário")
        return 130
    except Exception:
        logger.exception("erro inesperado")
        return EXIT_UNEXPECTED


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
