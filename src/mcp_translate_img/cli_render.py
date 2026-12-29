"""Subcomandos de reconstrução visual e renderização da CLI (Fase 4).

* ``translate-img render INPUT --translation T --output DIR`` — imagem, pasta ou
  ZIP + translation.json → PNGs traduzidos + render.json;
* ``translate-img render --validate ARQ.render.json`` — confere um resultado;
* ``translate-img visual {list,set,clear}`` — revisão visual persistente;
* ``translate-img project render|render-status`` e ``project export --format``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from mcp_translate_img.cli_translate import _common, emit
from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.render.constants import CLEAN_METHODS, INPAINT_PROVIDERS, LAYER_NAMES, MARKS


def _layers(value: str | None) -> list[str]:
    if not value:
        return []
    if value == "all":
        return list(LAYER_NAMES)
    return [v.strip() for v in value.split(",") if v.strip()]


def _visual_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--profile", help="perfil visual (neutral, pt-BR-v9...); padrão: automático"
    )
    parser.add_argument("--profile-overrides", type=Path, metavar="YAML",
                        help="ajustes do perfil para esta obra")  # fmt: skip
    parser.add_argument(
        "--layers", metavar="LISTA",
        help=f"camadas extras: {','.join(LAYER_NAMES)} ou 'all' (padrão: nenhuma)",
    )  # fmt: skip
    parser.add_argument("--clean-method", choices=CLEAN_METHODS, default="auto")
    parser.add_argument(
        "--include-unreviewed", action="store_true",
        help="desenhar também traduções pendentes de revisão (ficam sinalizadas)",
    )  # fmt: skip
    parser.add_argument(
        "--inpainting", choices=INPAINT_PROVIDERS, default="none",
        help="inpainting por IA local (exige modelo preparado; padrão: none)",
    )  # fmt: skip
    parser.add_argument(
        "--inpainting-model",
        type=Path,
        metavar="ONNX",
        help="arquivo do modelo experimental (lama-experimental)",
    )
    parser.add_argument("--accept-experimental-weights", action="store_true",
                        help="usar modelo experimental com licença dos pesos não comprovada "
                        "(decisão do proprietário; só avaliação local)")  # fmt: skip


def _make_options(args: argparse.Namespace, config: AppConfig, style_id: str | None = None) -> Any:
    from mcp_translate_img.render.api import make_options
    from mcp_translate_img.render.profile import profile_for

    inpainting = None
    if args.inpainting != "none":
        from mcp_translate_img.render.inpaint_models import load_provider

        inpainting = load_provider(
            args.inpainting, config.models_dir,
            experimental_path=getattr(args, "inpainting_model", None),
            accept_experimental=bool(getattr(args, "accept_experimental_weights", False)),
        )  # fmt: skip
    return make_options(
        profile=args.profile or profile_for(None, style_id),
        profile_overrides=args.profile_overrides,
        include_unreviewed=args.include_unreviewed,
        clean_method=args.clean_method,
        inpainting=inpainting,
        layers=_layers(args.layers),
    )


# ----------------------------------------------------------------- render


def build_render_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img render",
        description=(
            "Gera imagens traduzidas a partir de translation.json. Os originais nunca são "
            "alterados; a saída é PNG sem perdas numa pasta separada."
        ),
    )
    parser.add_argument("input", nargs="?", type=Path, help="imagem, pasta ou ZIP original")
    parser.add_argument("--translation", type=Path, metavar="JSON", help="translation.json")
    parser.add_argument("--analysis", type=Path, metavar="JSON",
                        help="analysis.json (confere a geometria com a análise)")  # fmt: skip
    parser.add_argument("--output", type=Path, metavar="DIR")
    parser.add_argument("--overwrite", action="store_true", help="substituir imagens existentes")
    parser.add_argument("--dry-run", action="store_true", help="mostrar o plano; não grava nada")
    parser.add_argument("--validate", type=Path, metavar="RENDER_JSON",
                        help="validar um render.json e seus arquivos")  # fmt: skip
    _visual_options(parser)
    _common(parser)
    return parser


def run_render(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.render.api import render_image, validate_render

    if args.validate is not None:
        result = validate_render(args.validate)
        text = "válido" if result["ok"] else "INVÁLIDO:\n  " + "\n  ".join(result["problems"])
        emit(result, args.json, f"{text} (estado: {result.get('state')})")
        return 0 if result["ok"] else 1
    if args.input is None or args.translation is None or args.output is None:
        raise InputValidationError("informe INPUT, --translation e --output")
    style = None
    try:
        style = (json.loads(args.translation.read_text(encoding="utf-8")).get("settings")
                 or {}).get("style")  # fmt: skip
    except (OSError, ValueError, AttributeError):
        style = None
    options = _make_options(args, config, style if isinstance(style, str) else None)
    report = render_image(
        args.input, args.translation, args.output, options=options, analysis=args.analysis,
        overwrite=args.overwrite, dry_run=args.dry_run, config=config,
    )  # fmt: skip
    data = report.to_dict()
    if args.dry_run:
        lines = [f"plano (dry-run, nada foi gravado): {len(report.plan)} página(s)"]
        lines += [f"  {p['page']} -> {p['output']} ({p['units']} unidades)" for p in report.plan]
    else:
        lines = [f"{p['page']}: {p['state']} -> {p['output']}" for p in report.pages]
        lines.append(f"estados: {data['states']}")
        if report.unmatched_images:
            lines.append(f"imagens sem página correspondente: {report.unmatched_images}")
        if report.missing_pages:
            lines.append(f"páginas sem imagem: {report.missing_pages}")
    emit(data, args.json, "\n".join(lines))
    failed = any(p["state"] == "failed" for p in report.pages)
    return 1 if failed else 0


# ----------------------------------------------------------------- visual


def build_visual_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img visual",
        description=(
            "Revisão visual persistente (visual-review.json) de um projeto: fonte, tamanho, "
            "cor, rotação, posição, quebras, limpeza, máscaras e marcas por unidade."
        ),
    )
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="correções e estado visual das unidades")
    listing.add_argument("project", type=Path)
    listing.add_argument("--page", metavar="CAMINHO")
    _common(listing, models=False)
    setp = actions.add_parser("set", help="corrigir uma unidade (cria nova versão)")
    setp.add_argument("project", type=Path)
    setp.add_argument("unit", help="id da unidade (ex.: p1a2b3c4d5e6/g001)")
    setp.add_argument("--mark", choices=MARKS)
    setp.add_argument("--font", help="fonte (id embutido, system:ARQ ou file:CAMINHO)")
    setp.add_argument("--font-size", type=int)
    setp.add_argument("--color", help="#rrggbb")
    setp.add_argument("--stroke", choices=["auto", "none", "always"])
    setp.add_argument("--rotation", type=float)
    setp.add_argument("--offset", type=int, nargs=2, metavar=("DX", "DY"))
    setp.add_argument("--lines", help="quebras exatas, com \\n (o texto não muda)")
    setp.add_argument("--letter-spacing", type=float)
    setp.add_argument("--line-spacing", type=float)
    setp.add_argument("--clean-method", choices=CLEAN_METHODS)
    setp.add_argument("--area", metavar="JSON", help="polígono [[x,y],...] da área de texto")
    setp.add_argument("--bubble", metavar="JSON", help="polígono [[x,y],...] do balão")
    setp.add_argument("--removal-add", metavar="JSON", help="lista de polígonos a remover")
    setp.add_argument("--removal-subtract", metavar="JSON", help="polígonos a preservar")
    setp.add_argument("--outline", type=int, metavar="PX", help="contorno (0-20 px)")
    setp.add_argument("--shadow", metavar="JSON", help='sombra {"dx":2,"dy":2,"color":"#000000"}')
    setp.add_argument("--curve", type=float, help="curvatura (-1 a 1)")
    setp.add_argument("--perspective", type=float, help="perspectiva (-0.6 a 0.6)")
    _common(setp, models=False)
    clear = actions.add_parser("clear", help="remover a correção de uma unidade")
    clear.add_argument("project", type=Path)
    clear.add_argument("unit")
    _common(clear, models=False)
    return parser


def _find_unit(project: Path, unit_id: str) -> tuple[dict[str, Any], dict[str, Any], str]:
    from mcp_translate_img.render.page import unit_text
    from mcp_translate_img.translation import project as pj

    manifest = pj.load_manifest(project)
    if manifest is None:
        raise InputValidationError(f"{project} não contém um projeto")
    pid = unit_id.split("/")[0]
    entry = (manifest.get("pages") or {}).get(pid)
    path = pj.page_file(project, entry, ".translation.json") if entry else None
    data = pj._verified_translation(path, entry, pid, entry["path"]) if entry and path else None
    if entry is None or data is None:
        raise InputValidationError(f"página de {unit_id} sem tradução íntegra")
    unit = next((u for u in data["units"] if u.get("id") == unit_id), None)
    if unit is None:
        raise InputValidationError(f"unidade {unit_id} não encontrada")
    return entry, unit, unit_text(unit) or ""


def run_visual(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.render import review as vr
    from mcp_translate_img.render.document import write_file
    from mcp_translate_img.safe_output import OutputLock
    from mcp_translate_img.translation import project as pj

    del config
    project: Path = args.project
    if args.action == "list":
        review = vr.load_visual_review(project / vr.VISUAL_REVIEW_FILE)
        rows = []
        for pid, page in review["pages"].items():
            for uid, unit in (page.get("units") or {}).items():
                rows.append(
                    {
                        "page_id": pid,
                        "unit": uid,
                        **{k: v for k, v in unit.items() if k != "history"},
                    }
                )
        emit(rows, args.json, "\n".join(f"{r['unit']}: v{r.get('version')} "
                                        f"{r.get('mark') or ''}" for r in rows)
             or "nenhuma correção visual")  # fmt: skip
        return 0
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        review = vr.load_visual_review(project / vr.VISUAL_REVIEW_FILE)
        entry, unit, text = _find_unit(project, args.unit)
        pid = args.unit.split("/")[0]
        if args.action == "clear":
            page = review["pages"].get(pid) or {}
            (page.get("units") or {}).pop(args.unit, None)
            message = f"{args.unit}: correção visual removida"
            result: dict[str, Any] = {}
        else:
            changes: dict[str, Any] = {}
            for name in ("mark", "font", "font_size", "color", "stroke", "rotation", "lines",
                         "letter_spacing", "line_spacing", "clean_method", "outline",
                         "curve", "perspective"):  # fmt: skip
                value = getattr(args, name)
                if value is not None:
                    changes[name] = value.replace("\\n", "\n") if name == "lines" else value
            if args.offset is not None:
                changes["offset"] = list(args.offset)
            for name in ("area", "bubble", "removal_add", "removal_subtract", "shadow"):
                value = getattr(args, name)
                if value is not None:
                    try:
                        changes[name] = json.loads(value)
                    except ValueError as exc:
                        raise InputValidationError(
                            f"--{name.replace('_', '-')}: JSON inválido"
                        ) from exc
            if not changes:
                raise InputValidationError("nenhuma correção informada")
            lines = changes.get("lines")
            if isinstance(lines, str) and " ".join(lines.split()) != " ".join(text.split()):
                raise InputValidationError(
                    "--lines só muda as quebras de linha, mas as palavras diferem da tradução "
                    "atual. Para mudar o texto use 'review set --translation' (vai para "
                    "revisão linguística)"
                )
            basis = vr.unit_basis(unit, text)
            result = vr.set_override(
                review,
                pid,
                str(entry["sha256"]),
                args.unit,
                basis,
                changes,
                geometry=vr.geometry_basis(unit),
            )
            message = f"{args.unit}: correção visual v{result['version']} gravada"
        payload = (json.dumps(review, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        write_file(project, vr.VISUAL_REVIEW_FILE, payload)
    emit(result, args.json, message)
    return 0


# ---------------------------------------------------------- project render


def add_project_actions(actions: Any) -> None:
    rend = actions.add_parser("render", help="gerar as imagens traduzidas da obra")
    rend.add_argument("project", type=Path)
    rend.add_argument("--input", type=Path, help="local atual da obra original (se mudou)")
    rend.add_argument("--pages", action="append", metavar="PADRÃO")
    rend.add_argument("--chapters", action="append", metavar="PADRÃO")
    rend.add_argument("--force", action="append", metavar="PADRÃO", help="refazer páginas")
    rend.add_argument("--dry-run", action="store_true", help="mostrar o plano; não grava nada")
    rend.add_argument(
        "--skip-unreviewed", action="store_true",
        help="não desenhar traduções pendentes (padrão na obra: prévias sinalizadas)",
    )  # fmt: skip
    _visual_options(rend)
    _common(rend)
    mode = actions.add_parser("mode", help="ver ou trocar o modo de trabalho da obra")
    mode.add_argument("project", type=Path)
    mode.add_argument("mode", nargs="?", choices=["automatic", "assisted", "professional"])
    _common(mode, models=False)
    status = actions.add_parser("render-status", help="estado da renderização por página")
    status.add_argument("project", type=Path)
    status.add_argument("--verify", action="store_true", help="conferir SHA-256 dos arquivos")
    _common(status, models=False)


def run_project_render(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.render import project as rp
    from mcp_translate_img.translation import project as pj

    if args.action == "render-status":
        data = rp.render_status(args.project, verify=args.verify)
        lines = [f"{r['page']}: {r['render_state'] or 'não renderizada'}"
                 + ("" if r.get("integrity_ok", True) else " [ARQUIVOS ALTERADOS]")
                 for r in data["pages"]]  # fmt: skip
        emit(data, args.json, "\n".join(lines))
        return 0
    if args.action == "mode":
        from mcp_translate_img.workflow import project_mode, set_project_mode

        if args.mode is None:
            current = pj.load_manifest(args.project)
            if current is None:
                raise InputValidationError(f"{args.project} não contém um projeto")
            data = {"project": str(args.project), "work_mode": project_mode(current)}
        else:
            data = set_project_mode(args.project, args.mode)
        emit(data, args.json, f"modo de trabalho: {data['work_mode']}")
        return 0
    manifest = pj.load_manifest(args.project) or {}
    style = (manifest.get("settings") or {}).get("style_id")
    if args.skip_unreviewed and args.include_unreviewed:
        raise InputValidationError("use --include-unreviewed ou --skip-unreviewed, não os dois")
    # Na obra, todos os modos geram prévias (004-A §3); a exportação é que é controlada.
    args.include_unreviewed = not args.skip_unreviewed
    options = _make_options(args, config, style if isinstance(style, str) else None)
    report = rp.render_project(
        args.project, options=options, source=args.input, pages=args.pages or (),
        chapters=args.chapters or (), force=args.force or (), dry_run=args.dry_run,
        config=config, progress=None if args.json else print,
    )  # fmt: skip
    data = report.to_dict()
    text = (
        f"plano (dry-run): {len(report.plan)} página(s)"
        if args.dry_run
        else f"renderizadas {len(report.rendered)}, reaproveitadas {len(report.reused)}, "
        f"falhas {len(report.failed)}, bloqueadas {len(report.blocked)}; estados {report.states}"
    )
    emit(data, args.json, text)
    return 1 if report.failed else 0


def run_project_export(args: argparse.Namespace) -> int:
    from mcp_translate_img.render.project import export_rendered_project

    result = export_rendered_project(
        args.project, args.to, fmt=args.format, per_chapter=args.per_chapter,
        include_review=not args.exclude_review, overwrite=args.overwrite,
        mode=args.mode, allow_partial=args.allow_partial,
        confirm_unreviewed=args.confirm_unreviewed, chapters=args.chapters or (),
    )  # fmt: skip
    text = f"{result['images']} imagens exportadas ({result['format']}, modo {result['mode']})"
    if result["partial"]:
        text += f"; PARCIAL: {len(result['omitted'])} página(s) omitida(s)"
    if result["unreviewed_units"]:
        text += f"; {result['unreviewed_units']} unidade(s) sem revisão humana"
    emit(result, args.json, text)
    return 0


# ---------------------------------------------------------- inpaint-models


def build_inpaint_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translate-img inpaint-models",
        description=(
            "Modelos locais e opcionais de inpainting por IA (ONNX, CPU). Nada é baixado fora "
            "de 'prepare'. Sem modelo, a limpeza convencional continua funcionando."
        ),
    )
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list", help="catálogo: licenças, revisão, tamanho, SHA-256")
    _common(listing, models=False)
    prep = actions.add_parser("prepare", help="instalar um modelo (SHA-256 conferido)")
    prep.add_argument("model", choices=[p for p in INPAINT_PROVIDERS
                                        if p not in ("none", "lama-experimental")])  # fmt: skip
    prep.add_argument("--from-file", type=Path, metavar="ARQ", help="usar arquivo local")
    prep.add_argument("--offline", action="store_true", help="nunca baixar")
    _common(prep)
    status = actions.add_parser("status", help="modelos instalados")
    status.add_argument("--verify", action="store_true")
    _common(status)
    return parser


def run_inpaint_models(args: argparse.Namespace, config: AppConfig) -> int:
    from mcp_translate_img.render import inpaint_models as im

    if args.action == "list":
        rows = [m.to_dict() for m in im.CATALOG.values()]
        emit(rows, args.json, "\n".join(
            f"{r['key']}: código {r['code_license']}, pesos {r['weights_license']}, "
            f"{r['size']} bytes, rev {r['revision'][:10]}" for r in rows))  # fmt: skip
        return 0
    if args.action == "prepare":
        result = im.prepare_inpaint_model(
            args.model, config.models_dir, from_file=args.from_file, offline=args.offline
        )
        emit(result, args.json, f"{result['key']}: {result['status']}")
        return 0
    rows = im.inpaint_status(config.models_dir, verify=args.verify)
    emit(rows, args.json, "\n".join(f"{r['key']}: {'instalado' if r['installed'] else 'ausente'}"
                                    + ("" if r.get("sha256_ok", True) else " [SHA-256 DIVERGENTE]")
                                    for r in rows))  # fmt: skip
    return 0
