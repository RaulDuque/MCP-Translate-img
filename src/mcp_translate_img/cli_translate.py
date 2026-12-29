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
from typing import Any, cast

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError

_LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"]


def _common(parser: argparse.ArgumentParser, *, models: bool = True) -> None:
    if models:
        parser.add_argument("--models-dir", type=Path, metavar="DIR", help="pasta dos modelos")
    parser.add_argument("--json", action="store_true", help="resultado em JSON no stdout")
    parser.add_argument("--log-level", choices=_LOG_LEVELS, type=str.upper)


def emit(data: Any, as_json: bool, text: str) -> None:
    if as_json:
        # JSON é sempre UTF-8, mesmo redirecionado no Windows (cp1252 por padrão).
        reconfigure = getattr(sys.stdout, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")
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
        help=(
            "permitir pacotes cuja licença não está declarada (decisão do proprietário; "
            "não é prova de autorização jurídica)"
        ),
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
        keys.extend(
            p.key
            for p in pk.packages_for_pair(
                source, target, allow_unverified=args.accept_unverified_license
            )
        )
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


# ------------------------------------------------------------------- translate


def _translation_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--to", dest="target", required=True, metavar="LANG", help="ex.: pt-BR")
    parser.add_argument("--from", dest="source", metavar="LANG", help="idioma de origem")
    parser.add_argument(
        "--provider", default="argos", help="argos (local, real) ou mock (simulado, só testes)"
    )
    parser.add_argument("--style", metavar="ID", help="perfil de estilo (ex.: pt-BR-v9) ou neutral")
    parser.add_argument(
        "--glossary", type=Path, metavar="ARQ", help="glossário global (menor precedência)"
    )
    parser.add_argument(
        "--work-glossary", type=Path, metavar="ARQ", help="glossário da obra (precede o global)"
    )


def build_translate_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img translate",
        description="Traduz um analysis.json (de 'translate-img analyze') → translation.json.",
    )
    parser.add_argument("analysis", type=Path, help="caminho do analysis.json")
    parser.add_argument("--output", type=Path, required=True, metavar="DIR")
    parser.add_argument("--overwrite", action="store_true", help="substituir tradução anterior")
    parser.add_argument(
        "--dry-run", action="store_true", help="só validar; não carrega modelos nem grava"
    )
    _translation_options(parser)
    _license_flag(parser)
    _common(parser)
    return parser


def run_translate(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.translation.analysis_input import load_analysis
    from mcp_translate_img.translation.pipeline import translate_analysis

    glossaries = tuple(p for p in (args.glossary, args.work_glossary) if p is not None)
    if args.dry_run:
        from mcp_translate_img.config import load_style
        from mcp_translate_img.translation.glossary import load_glossary_file

        parsed = load_analysis(args.analysis)
        if args.style and args.style != "neutral":
            load_style(args.style, args.target, config)
        for path in glossaries:
            load_glossary_file(path)
        units = sum(len(p.units) for p in parsed.pages)
        plan = {"pages": len(parsed.pages), "units": units, "dry_run": True}
        emit(
            plan, args.json, f"válido: {len(parsed.pages)} páginas, {units} unidades (nada gravado)"
        )
        return 0
    data = translate_analysis(
        args.analysis,
        output=args.output,
        target_language=args.target,
        source_language=args.source,
        provider=args.provider,
        style=args.style,
        glossaries=glossaries,
        overwrite=args.overwrite,
        config=config,
        accept_unverified_license=args.accept_unverified_license,
    )
    summary = data["summary"]
    emit(
        summary,
        args.json,
        f"traduzidas {summary['units']} unidades; {summary['needs_review']} precisam de revisão; "
        f"resultado em {args.output}",
    )
    return 0


# --------------------------------------------------------------------- project


def build_project_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img project",
        description=(
            "Obras completas: OCR + tradução por página, com manifesto, retomada e "
            "processamento incremental. Os originais nunca são alterados."
        ),
    )
    actions = parser.add_subparsers(dest="action", required=True)
    runp = actions.add_parser("run", help="processar (ou continuar) uma obra")
    runp.add_argument("input", type=Path, help="imagem, pasta ou ZIP da obra")
    runp.add_argument("--output", type=Path, required=True, metavar="DIR")
    _translation_options(runp)
    _project_selection(runp)
    runp.add_argument("--dry-run", action="store_true", help="mostrar o plano; não grava nada")
    _common(runp)
    resume = actions.add_parser("resume", help="retomar com as opções gravadas no manifesto")
    resume.add_argument("project", type=Path)
    resume.add_argument("--input", type=Path, help="local atual da obra (se mudou)")
    resume.add_argument("--provider", help="substituir o provedor gravado")
    resume.add_argument("--glossary", type=Path)
    resume.add_argument("--work-glossary", type=Path)
    _project_selection(resume)
    _common(resume)
    status = actions.add_parser("status", help="estado do projeto")
    status.add_argument("project", type=Path)
    _common(status, models=False)
    exp = actions.add_parser(
        "export", help="exportar: --zip (textos) ou --format images|zip|cbz --to DESTINO"
    )
    exp.add_argument("project", type=Path)
    exp.add_argument("--zip", type=Path, metavar="ARQ", help="ZIP com os resultados textuais")
    exp.add_argument("--format", choices=["images", "zip", "cbz"], help="imagens traduzidas")
    exp.add_argument("--to", type=Path, metavar="DESTINO", help="pasta ou arquivo de destino")
    exp.add_argument("--per-chapter", action="store_true", help="um ZIP/CBZ por capítulo")
    exp.add_argument("--exclude-review", action="store_true",
                     help="omitir páginas que ainda exigem revisão")  # fmt: skip
    exp.add_argument("--overwrite", action="store_true", help="substituir exportação existente")
    exp.add_argument("--mode", choices=["automatic", "assisted", "professional"],
                     help="modo de trabalho (padrão: o gravado no projeto)")  # fmt: skip
    exp.add_argument("--allow-partial", action="store_true",
                     help="exportar com páginas omitidas (pacote PARCIAL)")  # fmt: skip
    exp.add_argument("--confirm-unreviewed", action="store_true",
                     help="confirmar exportação de traduções não revisadas")  # fmt: skip
    exp.add_argument("--chapters", action="append", metavar="PADRÃO")
    _common(exp, models=False)
    from mcp_translate_img.cli_render import add_project_actions

    add_project_actions(actions)
    validate = actions.add_parser("validate", help="validar translation.json")
    validate.add_argument("file", type=Path)
    _common(validate, models=False)
    metrics = actions.add_parser(
        "metrics", help="métricas de cobertura da obra (docs/COVERAGE_METRICS.md)"
    )
    metrics.add_argument("project", type=Path)
    metrics.add_argument(
        "--preserve", metavar="CLASSES",
        help="classes preservadas de propósito, separadas por vírgula (padrão do projeto)",
    )  # fmt: skip
    _common(metrics, models=False)
    side = actions.add_parser(
        "side-by-side",
        help="extrair texto: imagem à esquerda, original e tradução à direita (HTML local)",
    )
    side.add_argument("project", type=Path)
    side.add_argument("--input", type=Path, help="pasta da obra original (se mudou)")
    side.add_argument("--to", type=Path, metavar="DIR",
                      help="destino (padrão: <projeto>/exports/lado-a-lado)")  # fmt: skip
    _common(side, models=False)
    clean = actions.add_parser(
        "clean",
        help="versão limpa do capítulo, sem texto (balões; ou balões e onomatopeias)",
    )
    clean.add_argument("project", type=Path)
    clean.add_argument("--level", choices=("baloes", "onomatopeias"), default="baloes",
                       help="o que apagar (padrão: baloes)")  # fmt: skip
    clean.add_argument("--input", type=Path, help="pasta ou arquivo da obra original (se mudou)")
    clean.add_argument("--to", type=Path, metavar="DIR", help="destino (padrão: <projeto>/clean)")
    clean.add_argument("--pages", nargs="*", default=[], metavar="CAMINHO",
                       help="só estas páginas (caminho relativo, ex.: Cap-01/001.png)")  # fmt: skip
    clean.add_argument("--inpainting", choices=("none", "migan"), default="none",
                       help="IA local de reconstrução (padrão: none)")  # fmt: skip
    _common(clean, models=False)
    verify = actions.add_parser(
        "verify-ocr",
        help="reler as unidades suspeitas com motores independentes (docs/MULTI_ENGINE_OCR.md)",
    )
    verify.add_argument("project", type=Path)
    verify.add_argument("--input", type=Path, help="local atual da obra (se mudou)")
    verify.add_argument(
        "--korean",
        action="store_true",
        help="reler com o perfil PP-OCR coreano (mesma família da 1ª passagem)",
    )
    verify.add_argument(
        "--parseq",
        type=Path,
        metavar="ONNX",
        help="PARSeq experimental (licença dos pesos não declarada)",
    )
    verify.add_argument("--vlm-server", type=Path, metavar="EXE", help="llama-server")
    verify.add_argument("--vlm-model", type=Path, metavar="GGUF", help="modelo visual local")
    verify.add_argument("--vlm-mmproj", type=Path, metavar="GGUF", help="projetor multimodal")
    verify.add_argument("--vlm-gpu-layers", type=int, default=0, metavar="N")
    verify.add_argument("--limit", type=int, metavar="N", help="no máximo N unidades")
    verify.add_argument("--force", action="store_true", help="reler mesmo com registro válido")
    verify.add_argument(
        "--accept-unverified-model",
        action="store_true",
        help="modelo fora do catálogo (decisão do proprietário)",
    )
    _common(verify, models=False)  # fmt: skip
    return parser


def _license_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--accept-unverified-license",
        action="store_true",
        help=(
            "usar pacotes de tradução sem licença declarada já instalados (decisão do "
            "proprietário; NÃO é prova de autorização jurídica). Padrão: bloqueados"
        ),
    )


def _project_selection(parser: argparse.ArgumentParser) -> None:
    _license_flag(parser)
    parser.add_argument("--chapters", action="append", metavar="PADRÃO", help="ex.: 'Cap-0*'")
    parser.add_argument("--pages", action="append", metavar="PADRÃO", help="ex.: 'Cap-01/00*'")
    parser.add_argument("--force", action="append", metavar="PADRÃO", help="refazer páginas")
    parser.add_argument(
        "--chapter-depth", type=int, metavar="N", help="0 = sem capítulos; N = níveis de pasta"
    )
    parser.add_argument("--no-memory", action="store_true", help="desativar memória de tradução")
    parser.add_argument("--memory", type=Path, metavar="ARQ", help="memória compartilhada (SQLite)")
    parser.add_argument("--no-retry-failed", action="store_true", help="não refazer falhas")
    parser.add_argument("--ocr-profile", choices=["auto", "multi", "korean"], help="padrão: auto")
    parser.add_argument(
        "--no-ocr-second-pass", action="store_true",
        help="desligar a segunda passagem seletiva de OCR (docs/ADVANCED_OCR.md)",
    )  # fmt: skip
    parser.add_argument(
        "--no-virtual-union", action="store_true",
        help="não unir balões cortados entre imagens consecutivas (docs/VIRTUAL_PAGES.md)",
    )  # fmt: skip
    parser.add_argument("--reading-order", choices=["ltr", "rtl"])
    llm = parser.add_argument_group(
        "motor contextual local (experimental; nada sai da máquina, sem download automático)"
    )
    llm.add_argument(
        "--contextual",
        choices=["off", "full", "hybrid", "cascade"],
        help="full: o modelo traduz tudo; hybrid: revisa só as sinalizadas; cascade: "
        "--llm-model revisa as sinalizadas e --cascade-model só o que continuar com "
        "problema, em etapas (nunca os dois modelos na GPU)",
    )
    llm.add_argument(
        "--engine-profile",
        choices=["economico", "equilibrado", "qualidade"],
        help="sugestão pronta: economico = rápido, equilibrado = hybrid, qualidade = full "
        "(--contextual, se informado, prevalece)",
    )
    llm.add_argument(
        "--contextual-fallback",
        choices=["fail", "fast"],
        default="fail",
        help="sem o modelo local instalado: fail (padrão) para; fast usa o motor rápido "
        "e registra o motor efetivo no manifesto",
    )
    llm.add_argument("--llm-server", type=Path, metavar="EXE", help="llama-server do llama.cpp")
    llm.add_argument("--llm-model", type=Path, metavar="GGUF", help="modelo local (.gguf)")
    llm.add_argument("--cascade-model", type=Path, metavar="GGUF",
                     help="segundo modelo local da cascata (.gguf)")  # fmt: skip
    llm.add_argument("--cascade-gpu-layers", type=int, default=None, metavar="N",
                     help="camadas na GPU do segundo modelo (padrão: as do primeiro)")  # fmt: skip
    llm.add_argument("--llm-gpu-layers", type=int, default=0, metavar="N",
                     help="camadas na GPU (0 = só CPU, padrão)")  # fmt: skip
    llm.add_argument("--llm-threads", type=int, default=0, metavar="N")
    llm.add_argument("--llm-context", type=int, default=4096, metavar="TOKENS")
    llm.add_argument(
        "--accept-unverified-model",
        action="store_true",
        help="usar modelo fora do catálogo (decisão do proprietário)",
    )
    llm.add_argument(
        "--accept-unverified-server",
        action="store_true",
        help="usar llama-server com SHA-256 fora do catálogo (decisão do proprietário)",
    )


def _contextual_mode(args: argparse.Namespace) -> str | None:
    if args.contextual is not None or args.engine_profile is None:
        return cast("str | None", args.contextual)
    from mcp_translate_img.translation.project import ENGINE_PROFILES

    return str(ENGINE_PROFILES[args.engine_profile]["contextual"])


def _llm_settings(args: argparse.Namespace) -> Any:
    if args.llm_server is None and args.llm_model is None:
        return None
    if args.llm_server is None or args.llm_model is None:
        raise InputValidationError("informe --llm-server e --llm-model juntos")
    from mcp_translate_img.translation.llm import LlmSettings

    return LlmSettings(
        server_binary=args.llm_server,
        model_path=args.llm_model,
        gpu_layers=args.llm_gpu_layers,
        threads=args.llm_threads,
        context_tokens=args.llm_context,
        accept_unverified_model=args.accept_unverified_model,
        accept_unverified_server=args.accept_unverified_server,
    )


def _cascade_settings(args: argparse.Namespace) -> Any:
    if args.cascade_model is None:
        return None
    first = _llm_settings(args)
    if first is None:
        raise InputValidationError("--cascade-model exige --llm-server e --llm-model")
    from dataclasses import replace

    layers = args.cascade_gpu_layers
    return replace(first, model_path=args.cascade_model,
                   gpu_layers=first.gpu_layers if layers is None else layers)  # fmt: skip


def _progress(quiet: bool) -> Any:
    def say(msg: str) -> None:
        if not quiet:
            print(msg, flush=True)

    return say


def _report_text(report: Any) -> str:
    return (
        f"páginas processadas: {len(report.processed)}, reaproveitadas: {len(report.reused)}, "
        f"com falha: {len(report.failed)}, ausentes: {len(report.missing)}; "
        f"unidades: {report.units} ({report.needs_review_units} para revisão); "
        f"{report.seconds:.1f}s"
    )


def _run_verify_ocr(args: argparse.Namespace, config: AppConfig) -> int:
    """004-D: verificação do OCR por motores independentes (só locais, opcionais)."""
    from mcp_translate_img.ocr.engines import (
        ParseqCropRecognizer,
        ParseqRecognizer,
        RapidCropRecognizer,
        VisionLlmRecognizer,
    )
    from mcp_translate_img.ocr.verify import verify_project

    recognizers: list[Any] = []
    engines: list[dict[str, Any]] = []
    server = None
    detector = None
    if args.korean or args.parseq is not None:
        from mcp_translate_img.ocr.models import resolve_models
        from mcp_translate_img.ocr.rapid import RapidOcrEngine

        if args.korean:
            detector = RapidCropRecognizer(
                RapidOcrEngine(resolve_models("korean", None), min_score=0.0), "korean"
            )
            recognizers.append(detector)
            engines.append(detector.describe())
        if args.parseq is not None:
            lines = detector or RapidCropRecognizer(
                RapidOcrEngine(resolve_models("multi", None), min_score=0.0), "multi"
            )
            parseq = ParseqCropRecognizer(ParseqRecognizer(args.parseq), lines)
            recognizers.append(parseq)
            engines.append(parseq.describe())
    if args.vlm_model is not None:
        if args.vlm_server is None or args.vlm_mmproj is None:
            raise InputValidationError("--vlm-model exige --vlm-server e --vlm-mmproj")
        from mcp_translate_img.translation.llm import LlamaServer, LlmSettings

        server = LlamaServer(LlmSettings(
            server_binary=args.vlm_server, model_path=args.vlm_model,
            mmproj_path=args.vlm_mmproj, gpu_layers=args.vlm_gpu_layers,
            accept_unverified_model=args.accept_unverified_model,
        ))  # fmt: skip
        vlm = VisionLlmRecognizer(server, args.vlm_model.stem)
        recognizers.append(vlm)
        engines.append(
            {
                "name": "vlm",
                "family": f"vlm:{args.vlm_model.stem}",
                "model": args.vlm_model.name,
                "mmproj": args.vlm_mmproj.name,
            }
        )
    if not recognizers:
        raise InputValidationError("escolha ao menos um motor: --korean, --parseq ou --vlm-model")
    try:
        report = verify_project(args.project, recognizers, engines, source=args.input,
                                config=config, limit=args.limit, force=args.force,
                                progress=_progress(args.json))  # fmt: skip
    finally:
        if server is not None:
            server.stop()
    data = report.to_dict()
    emit(data, args.json, f"relidas: {report.checked}, reaproveitadas: {report.reused}; "
                          f"estados: {data['states']}; {report.seconds:.1f}s")  # fmt: skip
    return 0


def _run_metrics(args: argparse.Namespace) -> int:
    from mcp_translate_img.coverage import compute
    from mcp_translate_img.translation.classify import DEFAULT_PRESERVE, PreservationPolicy

    if not (args.project / "pages").is_dir():
        raise InputValidationError(f"{args.project} não é uma pasta de saída de obra")
    classes = DEFAULT_PRESERVE
    if args.preserve is not None:
        classes = tuple(c.strip() for c in args.preserve.split(",") if c.strip())
    try:
        policy = PreservationPolicy(classes)
    except ValueError as exc:
        raise InputValidationError(str(exc)) from exc
    data = compute(args.project, policy)
    t = data["total"]
    integrity = data["visual_integrity"]

    def pct(value: float | None) -> str:
        return "n/d" if value is None else f"{value:.1f}%"

    lines = [
        f"unidades: {t['units']} (desenhadas {t['drawn']}, traduzíveis {t['translatable']}, "
        f"não texto {t['not_text']}, preservação intencional {t['intentional_preservation']})",
        f"cobertura visual do texto traduzível: {pct(t['translatable_visual_coverage'])}",
        f"cobertura visual sem efeitos sonoros/onomatopeias: "
        f"{pct(t['translatable_visual_coverage_without_sfx'])} "
        f"({t['sfx_translatable']} SFX fora da conta, {t['sfx_drawn']} desenhados)",
        f"cobertura linguística: {pct(t['linguistic_coverage'])} "
        f"(sem SFX: {pct(t['linguistic_coverage_without_sfx'])})",
        f"taxa de conclusão: {pct(t['completion_rate'])}; taxa de falha: {pct(t['failure_rate'])}",
        f"cobertura total (histórica): {pct(t['historical_total_coverage'])}",
        f"falsos positivos do OCR: {pct(t['false_positive_rate'])}",
        f"integridade visual: {integrity.get('pages_check_ok', 0)}/"
        f"{integrity.get('pages_rendered', 0)} páginas; "
        f"{integrity.get('pixels_outside_masks', 0)} pixels fora das máscaras",
        f"falhas: {t['failures']}",
        "cobertura do OCR: exige referência anotada (não estimada)",
    ]
    emit(data, args.json, "\n".join(lines))
    return 0


def run_project_cmd(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.translation import pipeline
    from mcp_translate_img.translation import project as pj

    if args.action == "status":
        status = pj.project_status(args.project)
        summary = status["summary"] or {}
        lines = [
            f"obra: {(status['work'] or {}).get('id')} → "
            f"{(status['languages'] or {}).get('target')}",
            f"páginas: {summary.get('pages')} {summary.get('states')}",
            f"unidades: {summary.get('units')} ({summary.get('needs_review_units')} para revisão)",
            f"capítulos: {len(status['chapters'])}; pendentes/falhas: "
            f"{len(status['pending_or_failed'])}",
        ]
        emit(status, args.json, "\n".join(lines))
        return 0
    if args.action in ("render", "render-status", "mode"):
        from mcp_translate_img.cli_render import run_project_render

        return run_project_render(args, config)
    if args.action == "export" and args.format is not None:
        from mcp_translate_img.cli_render import run_project_export

        if args.to is None or args.zip is not None:
            raise InputValidationError("use --format com --to (e sem --zip)")
        return run_project_export(args)
    if args.action == "export":
        if args.zip is None:
            raise InputValidationError("informe --zip ARQ (textos) ou --format ... --to DESTINO")
        result = pipeline.export_translation(args.project, args.zip)
        emit(result, args.json, f"{result['files']} arquivos em {result['zip']}")
        return 0
    if args.action == "metrics":
        return _run_metrics(args)
    if args.action == "side-by-side":
        from mcp_translate_img.translation.side_by_side import build_side_by_side

        side = build_side_by_side(args.project, source=args.input, destination=args.to)
        emit(side.to_dict(), args.json,
             f"{side.images} imagens, {side.units} textos ({side.pending} pendentes de "
             f"revisão) em {side.destination / 'index.html'}")  # fmt: skip
        return 0
    if args.action == "clean":
        from mcp_translate_img.render.clean_project import clean_project

        provider = None
        if args.inpainting != "none":
            from mcp_translate_img.render.inpaint_models import load_provider

            provider = load_provider(args.inpainting, config.models_dir)
        done = clean_project(args.project, level=args.level, source=args.input,
                             destination=args.to, pages=args.pages, provider=provider,
                             progress=_progress(args.json))  # fmt: skip
        emit(done.to_dict(), args.json,
             f"{done.pages} páginas limpas ({done.cleaned} textos apagados, {done.kept} "
             f"mantidos) em {done.destination}")  # fmt: skip
        return 0
    if args.action == "verify-ocr":
        return _run_verify_ocr(args, config)
    if args.action == "validate":
        result = pipeline.validate_translation(args.file)
        text = "válido" if result["valid"] else "INVÁLIDO:\n  " + "\n  ".join(result["problems"])
        emit(result, args.json, f"{text}\n{result['stats']}")
        return 0 if result["valid"] else 2

    selection: dict[str, Any] = {
        "chapters": tuple(args.chapters) if args.chapters else None,
        "pages": tuple(args.pages) if args.pages else None,
        "force": tuple(args.force) if args.force else None,
        "chapter_depth": args.chapter_depth,
        "use_memory": False if args.no_memory else None,
        "memory_path": args.memory,
        "retry_failed": False if args.no_retry_failed else None,
        "ocr_profile": args.ocr_profile,
        "ocr_second_pass": False if args.no_ocr_second_pass else None,
        "virtual_union": False if args.no_virtual_union else None,
        "reading_direction": args.reading_order,
        "global_glossary": args.glossary,
        "work_glossary": args.work_glossary,
        "accept_unverified_license": True if args.accept_unverified_license else None,
        "contextual": _contextual_mode(args),
        "llm": _llm_settings(args),
        "cascade_llm": _cascade_settings(args),
        "contextual_fallback": True if args.contextual_fallback == "fast" else None,
    }
    if args.action == "resume":
        manifest = pj.load_manifest(args.project)
        if manifest is None:
            raise InputValidationError(f"{args.project} não contém project.json")
        options = pj.options_from_manifest(manifest, provider=args.provider, **selection)
        source = args.input or pj.input_hint(args.project)
        if source is None:
            raise InputValidationError("informe --input com o local da obra")
        output = args.project
    else:
        options = pj.ProjectOptions(
            target_language=args.target,
            source_language=args.source,
            provider=args.provider,
            style_id=args.style,
            **{k: v for k, v in selection.items() if v is not None},
        )
        source, output = args.input, args.output
    if options.contextual_requested:
        # Fallback explícito (004-C §16): avisa antes de traduzir, sem esconder.
        print(
            f"AVISO: motor contextual '{options.contextual_requested}' indisponível "
            f"({options.contextual_fallback_reason}); traduzindo com o motor rápido. "
            "O manifesto registra o motor efetivo.",
            file=sys.stderr,
        )
    report = pj.run_project(
        source,
        output,
        options,
        config=config,
        dry_run=getattr(args, "dry_run", False),
        progress=_progress(args.json),
    )
    if report.dry_run:
        lines = [f"{p['chapter']}\t{p['page']}" for p in report.plan]
        emit(
            report.to_dict(), args.json, "\n".join(lines) + f"\n{len(lines)} páginas (nada gravado)"
        )
        return 0
    emit(report.to_dict(), args.json, _report_text(report))
    return 4 if report.failed else 0


# ---------------------------------------------------------------------- review


def build_review_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img review",
        description=(
            "Revisão manual (edita review.json do projeto). As mudanças valem na próxima "
            "'project resume'. Traduções aprovadas nunca são sobrescritas automaticamente."
        ),
    )
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="listar unidades")
    listing.add_argument("project", type=Path)
    listing.add_argument("--needs-review", action="store_true")
    listing.add_argument("--page", metavar="CAMINHO")
    _common(listing, models=False)
    setp = actions.add_parser("set", help="corrigir OCR, idioma ou tradução de uma unidade")
    setp.add_argument("project", type=Path)
    setp.add_argument("unit", help="id da unidade (ex.: p1a2b3c4d5e6/g001)")
    setp.add_argument("--source-text")
    setp.add_argument("--language")
    setp.add_argument("--translation")
    setp.add_argument("--approve", action="store_true")
    setp.add_argument("--note")
    _common(setp, models=False)
    for name, help_text in (
        ("approve", "aprovar a tradução atual"),
        ("flag", "marcar para revisão"),
        ("retranslate", "pedir nova tradução automática (autoriza sobrescrever)"),
        ("clear", "remover as correções da unidade"),
    ):
        sub = actions.add_parser(name, help=help_text)
        sub.add_argument("project", type=Path)
        sub.add_argument("unit")
        _common(sub, models=False)
    hist = actions.add_parser("history", help="versões anteriores das correções da unidade")
    hist.add_argument("project", type=Path)
    hist.add_argument("unit")
    _common(hist, models=False)
    rest = actions.add_parser("restore", help="voltar a uma versão anterior (cria versão nova)")
    rest.add_argument("project", type=Path)
    rest.add_argument("unit")
    rest.add_argument("revision", type=int)
    _common(rest, models=False)
    merge = actions.add_parser("merge", help="unir grupos do mesmo balão")
    merge.add_argument("project", type=Path)
    merge.add_argument("page_id")
    merge.add_argument("groups", nargs="+")
    _common(merge, models=False)
    split = actions.add_parser("split", help="dividir grupo por regiões: --part r001 --part r002")
    split.add_argument("project", type=Path)
    split.add_argument("page_id")
    split.add_argument("group")
    split.add_argument("--part", action="append", required=True, metavar="R1,R2")
    _common(split, models=False)
    order = actions.add_parser("order", help="nova ordem de leitura dos grupos")
    order.add_argument("project", type=Path)
    order.add_argument("page_id")
    order.add_argument("groups", nargs="+")
    _common(order, models=False)
    return parser


def _find_unit(project: Path, unit_id: str) -> dict[str, Any]:
    from mcp_translate_img.errors import TranslationInputError

    page_id = unit_id.split("/")[0]
    for unit in _page_units(project, page_id):
        if unit["id"] == unit_id:
            return dict(unit)
    raise TranslationInputError(f"unidade {unit_id!r} não encontrada na página {page_id}")


def _page_units(project: Path, page_id: str) -> list[dict[str, Any]]:
    """Unidades atuais de uma página (tradução verificada pelo SHA-256 do manifesto)."""
    from mcp_translate_img.errors import TranslationInputError
    from mcp_translate_img.translation import project as pj

    manifest = pj.load_manifest(project) or {}
    entry = (manifest.get("pages") or {}).get(page_id)
    if entry is None:
        raise TranslationInputError(f"página {page_id!r} não existe no projeto")
    path = pj.page_file(project, entry, ".translation.json")
    data = None if path is None else pj._verified_translation(path, entry, page_id, entry["path"])
    if data is None:
        raise TranslationInputError(
            f"tradução da página {page_id!r} ausente ou não confere com o manifesto; "
            "execute 'project resume' antes de revisar"
        )
    return [u for u in data["units"] if isinstance(u, dict)]


_REVIEW_COLUMNS = (
    "id",
    "status",
    "source_text",
    "styled_translation",
    "final_translation",
    "review_reasons",
)


def run_review(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.translation import project as pj
    from mcp_translate_img.translation.review import REVIEW_FILE, load_review, save_review

    project: Path = args.project
    if args.action == "list":
        manifest = pj.load_manifest(project) or {}
        rows = []
        for entry in (manifest.get("pages") or {}).values():
            if args.page and entry["path"] != args.page:
                continue
            path = pj.page_file(project, entry, ".translation.json")
            if path is None or not path.is_file() or path.is_symlink():
                continue
            for unit in json.loads(path.read_text(encoding="utf-8"))["units"]:
                if args.needs_review and not unit["needs_review"]:
                    continue
                rows.append({k: unit.get(k) for k in _REVIEW_COLUMNS})
        lines = [
            f"{r['id']}\t{r['status']}\t{r['source_text']}\t→ "
            f"{r['final_translation'] or r['styled_translation']}"
            for r in rows
        ]
        emit(rows, args.json, "\n".join(lines) or "nenhuma unidade")
        return 0

    if args.action in ("history", "restore"):
        from mcp_translate_img import editor

        if args.action == "history":
            versions = editor.history(project, args.unit)
            emit(versions, args.json, "\n".join(
                f"v{h.get('revision')} {h.get('at') or ''} {h.get('action')}: {h.get('state')}"
                for h in versions) or "sem histórico")  # fmt: skip
            return 0
        review_now = load_review(project / REVIEW_FILE)
        result = editor.restore(project, args.unit, args.revision,
                                expected_revision=review_now.units.get(args.unit, {})
                                .get("revision", 0))  # fmt: skip
        restored = (f"{args.unit}: versão {args.revision} restaurada "
                    f"(revisão {result['revision']}; aplique com 'project resume')")  # fmt: skip
        emit(result, args.json, restored)
        return 0
    import copy

    from mcp_translate_img.safe_output import OutputLock, require_real_dir
    from mcp_translate_img.translation.review import (
        approve_current,
        effective_source,
        record_translation,
        stamp_unit,
    )

    require_real_dir(project, "projeto")
    # Leitura e gravação do review.json sob a trava: nenhuma atualização concorrente se perde.
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        review = load_review(project / REVIEW_FILE)
        if args.action in ("merge", "split", "order"):
            from mcp_translate_img.translation.review import check_structure_command

            page_units = _page_units(project, args.page_id)
            groups = [args.group] if args.action == "split" else list(args.groups)
            parts = [p.split(",") for p in args.part] if args.action == "split" else []
            basis = check_structure_command(page_units, args.action, groups, parts)
            page = review.pages.setdefault(args.page_id, {})
            if args.action == "merge":
                page.setdefault("merge", []).append(list(args.groups))
            elif args.action == "split":
                page.setdefault("split", {})[args.group] = parts
            else:
                page["order"] = list(args.groups)
            page.setdefault("basis", {}).update(basis)
            message = f"página {args.page_id}: {args.action} registrado"
        else:
            unit = _find_unit(project, args.unit)
            snapshot = copy.deepcopy(review.units.get(args.unit))
            if args.action == "clear":
                review.units.pop(args.unit, None)
                message = f"{args.unit}: correções removidas"
            else:
                current = review.units.setdefault(
                    args.unit, {"expected_source": unit["source_text"]}
                )
                if args.action == "set":
                    if current.get("final_translation") and args.source_text is not None:
                        current.setdefault("translation_source", effective_source(current, unit))
                    for field_name, value in (
                        ("source_text", args.source_text),
                        ("source_language", args.language),
                        ("note", args.note),
                    ):
                        if value is not None:
                            current[field_name] = value
                    if args.translation is not None:
                        # Mesmas regras do editor: a tradução fica vinculada à origem atual.
                        record_translation(current, unit, args.translation, approve=args.approve)
                    elif args.approve:
                        approve_current(current, unit, args.unit)
                elif args.action == "approve":
                    approve_current(current, unit, args.unit)
                elif args.action == "flag":
                    current["needs_review"] = True
                elif args.action == "retranslate":
                    current.update(retranslate=True, approved=False)
                    current.pop("approved_basis", None)
                message = f"{args.unit}: {args.action} registrado"
            if args.action == "set" and snapshot is not None and not args.approve:
                # Conteúdo mudou sem nova aprovação explícita: a aprovação anterior cai.
                cur = review.units[args.unit]
                changed = any(
                    cur.get(k) != snapshot.get(k)
                    for k in ("source_text", "final_translation", "source_language")
                )
                if changed:
                    cur.pop("approved", None)
                    cur.pop("approved_basis", None)
            stamp_unit(review, args.unit, snapshot, args.action)
        save_review(project / REVIEW_FILE, load_review_from(review))
    emit({"ok": True, "message": message}, args.json, message + " (aplique com 'project resume')")
    return 0


def load_review_from(review: Any) -> Any:
    """Revalida o conteúdo antes de gravar (mesmas regras da leitura)."""
    from mcp_translate_img.translation.review import ReviewFile, _check_page, _check_unit

    return ReviewFile(
        units={k: _check_unit(k, v) for k, v in review.units.items()},
        pages={k: _check_page(k, v) for k, v in review.pages.items()},
    )


# ---------------------------------------------------------------------- memory


def build_memory_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img memory",
        description="Memória de tradução local (SQLite). Nada é enviado para fora.",
    )
    actions = parser.add_subparsers(dest="action", required=True)
    for name, help_text in (("stats", "contagens"), ("export", "exportar JSONL"),
                            ("import", "importar JSONL")):  # fmt: skip
        sub = actions.add_parser(name, help=help_text)
        sub.add_argument("memory", type=Path, help="arquivo .sqlite")
        if name != "stats":
            sub.add_argument("file", type=Path)
        _common(sub, models=False)
    return parser


def run_memory(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.translation.memory import TranslationMemory

    with TranslationMemory(args.memory) as tm:
        if args.action == "stats":
            stats = tm.stats()
            emit(stats, args.json, ", ".join(f"{k}: {v}" for k, v in stats.items()))
        elif args.action == "export":
            count = tm.export_jsonl(args.file)
            emit({"exported": count}, args.json, f"{count} entradas exportadas")
        else:
            count = tm.import_jsonl(args.file)
            emit({"imported": count}, args.json, f"{count} entradas importadas")
    return 0
