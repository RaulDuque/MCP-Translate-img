"""CLI ``translate-img``.

Formas de uso:
  translate-img INPUT --to LANG --output DIR [...]   (OCR + tradução + imagens traduzidas)
  translate-img analyze INPUT --output DIR [...]     (OCR + idioma → analysis.json)
  translate-img models {prepare,status}              (modelos OCR, fora do repositório)
  translate-img mt-models {list,prepare,status}      (pacotes de tradução, fora do repositório)
  translate-img translate ANALYSIS --to LANG --output DIR   (analysis.json → translation.json)
  translate-img project {run,resume,status,export,validate} (obras completas)
  translate-img review {list,set,approve,flag,retranslate,clear,merge,split,order}
  translate-img memory {stats,export,import}         (memória de tradução local)

Códigos de saída:
  0  sucesso
  1  erro inesperado
  2  uso incorreto ou entrada/configuração inválida
  3  etapa do pipeline ainda não implementada (nenhum arquivo é gerado)
  4  falhas nas imagens: parciais (JSON gravado com ``errors``) ou totais com
     ``--overwrite`` (o resultado anterior é preservado, nada é trocado)
  130 interrompido (Ctrl+C): resultado anterior intacto, temporários removidos
  5  OCR indisponível: extra ``[ocr]`` não instalado ou modelos não preparados
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, TextIO

from mcp_translate_img import __version__
from mcp_translate_img.api import plan_job
from mcp_translate_img.config import AppConfig, list_styles, load_style_file
from mcp_translate_img.errors import (
    InputValidationError,
    TranslateImgError,
)
from mcp_translate_img.models import InputKind

logger = logging.getLogger("mcp_translate_img")

EXIT_OK = 0
EXIT_UNEXPECTED = 1
EXIT_USAGE = 2
EXIT_NOT_IMPLEMENTED = 3
EXIT_PARTIAL = 4
EXIT_OCR_UNAVAILABLE = 5
SUBCOMMANDS = (
    "analyze", "models", "mt-models", "translate", "project", "review", "memory",
    "render", "visual", "inpaint-models", "agent", "gui",
)  # fmt: skip

_DESCRIPTION = """\
Traduz imagens de mangás, manhwas e HQs preservando a arte.

ESTADO (v{version}): fluxo local completo. A forma "translate-img INPUT --to
pt-BR -o SAIDA" faz OCR, tradução e renderização num projeto em SAIDA (os
originais nunca são alterados). Cada etapa também tem o seu subcomando.

Subcomandos: analyze, translate, project, review, memory, render, visual,
models, mt-models, inpaint-models, agent, gui (veja "translate-img SUBCOMANDO --help").
Agentes de IA: "translate-img agent guide" explica como usar o programa.
"""

_EPILOG = """\
exemplos:
  translate-img models prepare
  translate-img analyze pagina.png --output saida/analise --diagnostics
  translate-img analyze capitulo.zip --output saida/cap --from en --reading-order rtl
  translate-img pagina.png --to pt-BR --output saida --style pt-BR-v9 --dry-run
  translate-img capitulo.zip --to en --output saida --dry-run --json
  translate-img --list-styles

códigos de saída: 0 ok, 1 erro inesperado, 2 entrada inválida, 3 etapa não implementada,
4 lote com falhas parciais, 5 OCR indisponível (instale [ocr] / prepare os modelos).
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

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in SUBCOMMANDS:
        return _main_subcommand(argv)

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
        from mcp_translate_img.api import translate_batch

        result = translate_batch(
            args.input, target_language=args.target, output=args.output, style=args.style,
            source_language=args.source_language, config=config,
        )  # fmt: skip
        render = result.render
        text = "\n".join([
            f"projeto: {args.output}",
            f"  tradução: {len(result.translation.processed)} processadas, "
            f"{len(result.translation.reused)} reaproveitadas, "
            f"{len(result.translation.failed)} com falha",
            f"  imagens:  {dict(render.states)} em {args.output}/chapters",
            "  revise as páginas em 'review': translate-img project render-status "
            f"{args.output}",
        ])  # fmt: skip
        _emit(result.to_dict(), args.json, text, sys.stdout)
        failed = result.translation.failed or render.failed or render.blocked
        return EXIT_OK if not failed else EXIT_PARTIAL
    except TranslateImgError as exc:
        logger.error("%s", exc)
        return exc.exit_code
    except KeyboardInterrupt:
        logger.error("interrompido pelo usuário")
        return 130
    except Exception:
        logger.exception("erro inesperado")
        return EXIT_UNEXPECTED


# --------------------------------------------------------------------------- subcomandos


def build_analyze_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img analyze",
        description=(
            "Analisa imagem, pasta ou ZIP: OCR local (RapidOCR/ONNX Runtime, CPU), "
            "idioma e agrupamento heurístico de linhas. Grava OUTPUT/analysis.json "
            "e, com --diagnostics, cópias anotadas em OUTPUT/diagnostics/. "
            "Não traduz e não altera os originais."
        ),
        epilog=(
            'requer: pip install -e ".[ocr]" e translate-img models prepare.\n'
            "códigos de saída: 0 ok, 2 entrada inválida, 4 falhas parciais, 5 OCR indisponível."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", type=Path, help="imagem (PNG/JPEG/WEBP), pasta ou ZIP")
    parser.add_argument("-o", "--output", type=Path, required=True, metavar="DIR")
    parser.add_argument(
        "--from",
        dest="source_language",
        metavar="LANG",
        help="idioma de origem conhecido (desativa a detecção automática)",
    )
    parser.add_argument(
        "--reading-order",
        choices=["ltr", "rtl"],
        help="ordem dos blocos: ltr (ocidental) ou rtl (mangá). Padrão: configuração (ltr)",
    )
    parser.add_argument(
        "--profile",
        default=None,
        metavar="NAME",
        help="perfil OCR: auto (padrão: escolhe por evidência; --from ko usa korean), "
        "multi ou korean",
    )
    parser.add_argument(
        "--diagnostics", action="store_true", help="gerar cópias com caixas numeradas"
    )
    parser.add_argument(
        "--overwrite", action="store_true", help="substituir analysis.json existente"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="só validar entrada e saída: não grava nada e não carrega modelos",
    )
    parser.add_argument("--models-dir", type=Path, metavar="DIR", help="pasta dos modelos")
    parser.add_argument("--json", action="store_true", help="resumo em JSON no stdout")
    parser.add_argument(
        "--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"], type=str.upper
    )
    return parser


def build_models_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img models",
        description=(
            "Gerencia os modelos OCR (fora do repositório). 'prepare' copia os modelos "
            "embutidos no pacote rapidocr ou os baixa da URL oficial, sempre conferindo o "
            "SHA-256. Nenhum download acontece fora deste comando."
        ),
    )
    actions = parser.add_subparsers(dest="action", required=True)
    prep = actions.add_parser("prepare", help="preparar modelos de um ou mais perfis")
    prep.add_argument(
        "--profile",
        action="append",
        metavar="NAME",
        help="perfil: multi (padrão), korean ou all; pode repetir",
    )
    prep.add_argument(
        "--offline", action="store_true", help="nunca baixar; só copiar do pacote rapidocr"
    )
    prep.add_argument("--models-dir", type=Path, metavar="DIR")
    prep.add_argument("--json", action="store_true")
    status = actions.add_parser("status", help="mostrar perfis e integridade dos arquivos")
    status.add_argument("--models-dir", type=Path, metavar="DIR")
    status.add_argument("--json", action="store_true")
    for sub_parser in (prep, status):
        sub_parser.add_argument(
            "--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"], type=str.upper
        )
    return parser


def subcommand_builders() -> dict[str, Any]:
    """Subcomando -> (construtor do parser, executor)."""
    from mcp_translate_img import agent_info, cli_render, cli_translate

    return {
        "analyze": (build_analyze_parser, _run_analyze),
        "models": (build_models_parser, _run_models),
        "mt-models": (cli_translate.build_mt_models_parser, cli_translate.run_mt_models),
        "translate": (cli_translate.build_translate_parser, cli_translate.run_translate),
        "project": (cli_translate.build_project_parser, cli_translate.run_project_cmd),
        "review": (cli_translate.build_review_parser, cli_translate.run_review),
        "memory": (cli_translate.build_memory_parser, cli_translate.run_memory),
        "render": (cli_render.build_render_parser, cli_render.run_render),
        "visual": (cli_render.build_visual_parser, cli_render.run_visual),
        "inpaint-models": (cli_render.build_inpaint_parser, cli_render.run_inpaint_models),
        "agent": (agent_info.build_agent_parser, lambda args, _config: agent_info.run_agent(args)),
        "gui": (build_gui_parser, _run_gui),
    }


def build_gui_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img gui",
        description="Abrir a interface em janela (painel, editor e exportação). "
        'Requer o extra [gui]: python -m pip install -e ".[gui]".',
    )
    parser.add_argument("--debug", action="store_true", help="ferramentas de desenvolvedor")
    return parser


def _run_gui(args: argparse.Namespace, _config: AppConfig) -> int:
    from mcp_translate_img.gui.app import main as gui_main

    return gui_main(["--debug"] if args.debug else [])


def _main_subcommand(argv: list[str]) -> int:
    command, rest = argv[0], argv[1:]
    build, run = subcommand_builders()[command]
    parser = build()
    args = parser.parse_args(rest)
    try:
        config = AppConfig.from_env()
    except TranslateImgError as exc:
        _configure_logging("WARNING")
        logger.error("%s", exc)
        return exc.exit_code
    _configure_logging(
        getattr(args, "log_level", None)
        or ("WARNING" if config.log_level == "INFO" else config.log_level)
    )
    if getattr(args, "models_dir", None) is not None:
        config = replace(config, models_dir=args.models_dir)
    try:
        return int(run(args, config))
    except TranslateImgError as exc:
        logger.error("%s", exc)
        return exc.exit_code
    except KeyboardInterrupt:
        logger.error("interrompido; resultado anterior intacto, temporários removidos")
        return 130
    except Exception:
        logger.exception("erro inesperado")
        return EXIT_UNEXPECTED


def _run_analyze(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.validation import inspect_input, validate_output

    if args.dry_run:
        # Dry-run: só validação. Não importa OCR, não carrega modelos, não grava.
        info = inspect_input(args.input, config)
        out = validate_output(info, args.output)
        if args.source_language:
            from mcp_translate_img.models import normalize_language_tag

            try:
                normalize_language_tag(args.source_language)
            except ValueError as exc:
                raise InputValidationError(str(exc)) from exc
        members = list(info.members) if info.members else [info.path.name]
        data = {
            "dry_run": True,
            "input": str(info.path),
            "kind": info.kind.value,
            "output": str(out),
            "images": members,
            "total_bytes": info.total_bytes,
        }
        text = (
            f"plano de análise validado (dry-run, nada foi gravado):\n"
            f"  entrada: {info.path} [{info.kind.value}]\n"
            f"  saída:   {out}\n"
            f"  imagens: {len(members)}"
        )
        _emit(data, args.json, text, sys.stdout)
        return EXIT_OK

    from mcp_translate_img.analysis import analyze_batch
    from mcp_translate_img.ocr.auto import DEFAULT_ANALYSIS_PROFILE

    report = analyze_batch(
        args.input,
        output=args.output,
        source_language=args.source_language,
        reading_direction=args.reading_order,
        diagnostics=args.diagnostics,
        overwrite=args.overwrite,
        ocr_profile=args.profile or DEFAULT_ANALYSIS_PROFILE,
        config=config,
        progress=lambda msg: logger.info("%s", msg),
    )
    summary = report.data["summary"]
    data = {"json": str(report.json_path), **summary}
    lines = [
        f"análise gravada em {report.json_path}",
        f"  imagens: {summary['images']} (analisadas {summary['analyzed']}, "
        f"falhas {summary['failed']})",
        f"  com texto: {summary['with_text']}; linhas: {summary['regions']}; "
        f"grupos: {summary['groups']}; revisão: {summary['needs_review']}",
        f"  tempo: {summary['elapsed_seconds']} s",
    ]
    for image in report.data["images"]:
        lang = image["language"]
        lines.append(
            f"  [{image['id']}] {image['name']}: {len(image['regions'])} linha(s), "
            f"idioma {lang['language']}"
            + (f" ({lang['confidence']:.2f})" if lang["confidence"] is not None else "")
            + (" — revisar" if image["needs_review"] else "")
        )
    for error in report.data["errors"]:
        lines.append(f"  [{error['id']}] {error['name']}: ERRO {error['error']}")
    _emit(data, args.json, "\n".join(lines), sys.stdout)
    return EXIT_OK if report.ok else EXIT_PARTIAL


def _run_models(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.ocr.models import PROFILES, models_status, prepare_models

    if args.action == "status":
        status = models_status(config.models_dir)
        lines = [f"pasta de modelos: {status['models_dir']}"]
        for name, info in status["profiles"].items():
            lines.append(f"  {name}: {'pronto' if info['ready'] else 'NÃO preparado'}")
            for f in info["files"]:
                lines.append(f"    {'ok ' if f['ok'] else 'ERR'} {f['file']} {f['problem'] or ''}")
        _emit(status, args.json, "\n".join(lines), sys.stdout)
        return EXIT_OK

    requested = args.profile or ["multi"]
    profiles = list(PROFILES) if "all" in requested else requested
    messages: list[str] = []

    def progress(msg: str) -> None:
        messages.append(msg)
        if not args.json:
            print(msg, flush=True)

    manifest = prepare_models(
        profiles, config.models_dir, allow_download=not args.offline, progress=progress
    )
    if args.json:
        _emit(manifest, True, "", sys.stdout)
    else:
        print(f"modelos prontos para: {', '.join(profiles)}")
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
