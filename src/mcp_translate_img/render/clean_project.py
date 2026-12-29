"""Clean: versão limpa do capítulo, sem texto escrito por cima.

Nível ``baloes``: apaga o texto dos balões (fala, narração, pensamento,
avisos). Nível ``onomatopeias``: também as onomatopeias e o texto sobre a arte.
Os traços do "Redesenhar" da página também valem.

Usa as mesmas máscaras e a mesma limpeza da renderização. Fundo inseguro não é
limpo: o texto fica e é listado no relatório (nunca se sacrifica a arte). A
verificação de pixels fora das máscaras autorizadas vale em cada página; uma
página reprovada sai igual ao original. Saída: ``<projeto>/clean/``, com
relatório; o original nunca muda.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.render.inpaint import InpaintingProvider
from mcp_translate_img.render.raster import Raster, empty_mask
from mcp_translate_img.render.review import PageOverrides

CLEAN_DIR = "clean"
REPORT_NAME = "limpeza.md"
BALLOON_CLASSES = frozenset({"dialogue", "narration", "thought", "notice"})
SFX_CLASSES = frozenset({"onomatopoeia", "stylized_sfx", "ambient", "text_over_art"})
LEVELS: dict[str, frozenset[str]] = {
    "baloes": BALLOON_CLASSES,
    "onomatopeias": BALLOON_CLASSES | SFX_CLASSES,
}


@dataclass
class CleanPage:
    final: Any
    cleaned: list[str] = field(default_factory=list)
    kept: list[tuple[str, str]] = field(default_factory=list)  # (unidade, motivo)
    redraw: bool = False
    check_ok: bool = True


@dataclass
class CleanReport:
    destination: Path
    level: str
    pages: int = 0
    cleaned: int = 0
    kept: int = 0
    failed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    rows: list[tuple[str, CleanPage]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"destination": str(self.destination), "level": self.level,
                "pages": self.pages, "cleaned": self.cleaned, "kept": self.kept,
                "failed": self.failed, "missing": self.missing}  # fmt: skip


def unit_class(raw: Mapping[str, Any]) -> str:
    klass = raw.get("classification")
    if isinstance(klass, Mapping) and klass.get("class"):
        return str(klass["class"])
    return "uncertain"


def clean_page(
    raster: Raster,
    units: Sequence[Mapping[str, Any]],
    *,
    level: str,
    page_id: str | None = None,
    overrides: PageOverrides | None = None,
    analysis_regions: Mapping[str, Mapping[str, Any]] | None = None,
    provider: InpaintingProvider | None = None,
    clean_method: str = "auto",
) -> CleanPage:
    """Limpa uma página em memória. Nada é gravado."""
    from mcp_translate_img.render import bubbles as bubble_mod
    from mcp_translate_img.render.clean import clean_unit
    from mcp_translate_img.render.geometry import validate_units
    from mcp_translate_img.render.masks import build_masks
    from mcp_translate_img.render.raster import unit_text_area
    from mcp_translate_img.render.redraw import apply_redraw, stroke_mask
    from mcp_translate_img.render.validate import check_page

    if level not in LEVELS:
        raise InputValidationError(f"nível de limpeza desconhecido: {level}")
    classes = LEVELS[level]
    height, width = raster.height, raster.width
    rgb = raster.rgb()
    work = raster.pixels.copy()
    authorized = empty_mask(height, width)
    result = CleanPage(final=work)
    geometry = validate_units(units, page_id=page_id, width=width, height=height,
                              analysis_regions=analysis_regions)  # fmt: skip
    valid = sorted(geometry.units.values(), key=lambda u: (u.reading_order, u.id))
    by_id = {str(u.get("id")): u for u in units if isinstance(u, Mapping)}
    detected = bubble_mod.detect_bubbles(rgb, valid)
    bubble_of = {uid: b for b in detected for uid in b.unit_ids}
    page_text = empty_mask(height, width)
    for geom in valid:
        page_text |= unit_text_area(geom, height, width)
    marks = overrides.units if overrides is not None and overrides.image_matches else {}
    for geom in valid:
        raw = by_id[geom.id]
        cls = unit_class(raw)
        if cls not in classes:
            continue
        ov = marks.get(geom.id)
        if ov is not None and ov.mark in ("do_not_translate", "preserve_original"):
            result.kept.append((geom.id, "marcado para manter o original"))
            continue
        bubble = bubble_of[geom.id]
        own = unit_text_area(geom, height, width)
        masks = build_masks(rgb, geom, bubble,
                            add=ov.removal_add if ov else (),
                            subtract=ov.removal_subtract if ov else (),
                            known_text=page_text & ~own)  # fmt: skip
        if not masks.ok:
            result.kept.append((geom.id, ", ".join(masks.alerts) or "máscara insegura"))
            continue
        exclude = ~bubble.interior if bubble.kind == "bubble" else None
        method = ov.clean_method if ov is not None and ov.clean_method else clean_method
        cleaned = clean_unit(work, masks.authorized, masks.removal, method=method,
                             provider=provider, exclude=exclude)  # fmt: skip
        if not cleaned.applied:
            result.kept.append((geom.id, f"fundo inseguro: {cleaned.reason}"))
            continue
        authorized |= masks.authorized
        result.cleaned.append(geom.id)
    if overrides is not None and overrides.redraw:
        area = stroke_mask(overrides.redraw, height, width)
        if area.any():
            apply_redraw(work, area, provider)
            authorized |= area
            result.redraw = True
    check = check_page(raster, work, authorized)
    if not check.ok:
        result.final = raster.pixels.copy()
        result.check_ok = False
        result.kept += [(uid, "verificação de pixels reprovou a página") for uid in result.cleaned]
        result.cleaned = []
        result.redraw = False
    return result


def clean_project(
    project: Path,
    *,
    level: str,
    source: Path | None = None,
    destination: Path | None = None,
    pages: Sequence[str] = (),
    provider: InpaintingProvider | None = None,
    progress: Callable[[str], None] | None = None,
) -> CleanReport:
    """Gera a versão limpa das páginas do projeto em ``<projeto>/clean``."""
    from mcp_translate_img.ingestion.ingest import ingest, natural_key
    from mcp_translate_img.render.document import translation_pages
    from mcp_translate_img.render.project import _analysis_regions
    from mcp_translate_img.render.raster import load_raster
    from mcp_translate_img.render.review import (
        VISUAL_REVIEW_FILE,
        load_visual_review,
        page_overrides,
    )
    from mcp_translate_img.safe_output import path_kind, require_real_dir
    from mcp_translate_img.translation import project as pj

    if level not in LEVELS:
        raise InputValidationError(f"nível de limpeza desconhecido: {level}")
    say = progress or (lambda _m: None)
    require_real_dir(project, "projeto")
    manifest = pj.load_manifest(project)
    if manifest is None:
        raise InputValidationError(f"{project} não contém um projeto (project.json)")
    src = source or pj.input_hint(project)
    if src is None or path_kind(src) not in ("dir", "file"):
        raise InputValidationError("informe --input: pasta ou arquivo da obra original")
    dest = destination or project / CLEAN_DIR
    report = CleanReport(dest, level)
    review = load_visual_review(project / VISUAL_REVIEW_FILE)
    entries = sorted(((pid, e) for pid, e in (manifest.get("pages") or {}).items()),
                     key=lambda kv: natural_key(str(kv[1].get("path"))))  # fmt: skip
    chosen = [(pid, e) for pid, e in entries
              if not pages or str(e.get("path")) in pages]  # fmt: skip

    def run(files: Mapping[str, Path] | None) -> None:
        total = len(chosen)
        for n, (pid, entry) in enumerate(chosen, 1):
            rel = pj.safe_page_path(entry.get("path"))
            if rel is None or entry.get("state") == "missing":
                continue
            assert src is not None
            original = (
                files.get(rel) if files is not None else src.joinpath(*PurePosixPath(rel).parts)
            )
            path = pj.page_file(project, entry, ".translation.json")
            data = pj._verified_translation(path, entry, pid, rel) if path else None
            if original is None or path_kind(original) != "file" or data is None:
                report.missing.append(rel)
                continue
            raster = load_raster(original, expected_sha256=str(entry["sha256"]))
            spec = translation_pages(data)[0]
            page = clean_page(
                raster, spec.units, level=level, page_id=pid,
                overrides=page_overrides(review, pid, raster.sha256),
                analysis_regions=_analysis_regions(project, entry), provider=provider,
            )  # fmt: skip
            buf = io.BytesIO()
            raster.to_image(page.final).save(buf, "PNG")
            target = dest / PurePosixPath(rel).with_suffix(".png")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(buf.getvalue())
            report.pages += 1
            report.cleaned += len(page.cleaned)
            report.kept += len(page.kept)
            if not page.check_ok:
                report.failed.append(rel)
            report.rows.append((rel, page))
            say(f"[{n}/{total}] {rel}: {len(page.cleaned)} limpos, {len(page.kept)} mantidos")

    if path_kind(src) == "file":
        with ingest(src) as batch:
            run({item.name: item.path for item in batch.images})
    else:
        if _inside(dest, src):
            raise InputValidationError("o destino não pode ficar dentro da obra original")
        run(None)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / REPORT_NAME).write_text(_report_md(report), encoding="utf-8")
    return report


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _report_md(report: CleanReport) -> str:
    names = {"baloes": "balões", "onomatopeias": "balões e onomatopeias"}
    lines = [f"# Limpeza ({names[report.level]})", "",
             f"{report.pages} páginas, {report.cleaned} textos apagados, "
             f"{report.kept} mantidos (fundo inseguro ou marcados).", ""]  # fmt: skip
    if report.failed:
        lines += ["Páginas que voltaram ao original (verificação de pixels):", ""]
        lines += [f"- {r}" for r in report.failed] + [""]
    if report.missing:
        lines += ["Páginas sem original ou sem tradução:", ""]
        lines += [f"- {r}" for r in report.missing] + [""]
    for rel, page in report.rows:
        if page.kept:
            lines.append(f"## {rel}")
            lines += [f"- {uid}: {why}" for uid, why in page.kept]
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"
