"""API pública da renderização (Ordem 004, §19).

Operações reutilizáveis (CLI, MCP, futura GUI, projetos externos):

* :func:`detect_bubbles`, :func:`generate_text_masks`, :func:`clean_image`,
  :func:`layout_text` — componentes isolados sobre um raster;
* :func:`render_image` — imagem, pasta ou ZIP + ``translation.json`` → PNGs
  traduzidos e ``render.json`` numa pasta de saída nova;
* ``render_project`` / ``export_rendered_project`` (``render.project``) —
  obras inteiras integradas ao gerenciador de projetos da Fase 3;
* :func:`validate_render` — confere um ``render.json`` e seus arquivos.

Os originais nunca são abertos para escrita. ``dry_run`` não grava, não
baixa e não renderiza nada.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import (
    AnalysisOutputExistsError,
    InputValidationError,
    OutputSafetyError,
    TranslationInputError,
)
from mcp_translate_img.ingestion.ingest import ingest, natural_key
from mcp_translate_img.render.bubbles import BubbleResult
from mcp_translate_img.render.bubbles import detect_bubbles as _detect
from mcp_translate_img.render.clean import CleanResult, clean_unit
from mcp_translate_img.render.constants import LAYER_NAMES
from mcp_translate_img.render.document import (
    PageSpec,
    build_outputs,
    key_from_components,
    read_render,
    render_document,
    render_key_components,
    translation_pages,
    verify_render,
    write_file,
)
from mcp_translate_img.render.fonts import FontManager
from mcp_translate_img.render.geometry import validate_units
from mcp_translate_img.render.inpaint import InpaintingProvider
from mcp_translate_img.render.masks import UnitMasks, build_masks
from mcp_translate_img.render.page import PreviousRender, RenderOptions, render_page
from mcp_translate_img.render.profile import load_profile
from mcp_translate_img.render.raster import Raster, load_raster
from mcp_translate_img.render.review import (
    VISUAL_REVIEW_FILE,
    load_visual_review,
    page_overrides,
)
from mcp_translate_img.render.typeset import LayoutRequest, TextLayout
from mcp_translate_img.render.typeset import layout_text as _layout
from mcp_translate_img.safe_output import OutputLock, path_kind, require_real_dir

logger = logging.getLogger(__name__)
MAX_TRANSLATION_BYTES = 256 * 1024 * 1024


# ----------------------------------------------------------- componentes


def detect_bubbles(raster: Raster, units: Sequence[Mapping[str, Any]]) -> list[BubbleResult]:
    report = validate_units(units, page_id=None, width=raster.width, height=raster.height)
    return _detect(raster.rgb(), list(report.units.values()))


def generate_text_masks(raster: Raster, units: Sequence[Mapping[str, Any]]) -> dict[str, UnitMasks]:
    report = validate_units(units, page_id=None, width=raster.width, height=raster.height)
    valid = list(report.units.values())
    rgb = raster.rgb()
    out: dict[str, UnitMasks] = {}
    for bubble in _detect(rgb, valid):
        for uid in bubble.unit_ids:
            out[uid] = build_masks(rgb, report.units[uid], bubble)
    return out


def clean_image(
    raster: Raster,
    masks: Mapping[str, UnitMasks],
    *,
    method: str = "auto",
    inpainting: InpaintingProvider | None = None,
) -> tuple[Raster, dict[str, CleanResult]]:
    """Cópia limpa (o raster recebido não é alterado)."""
    pixels = raster.pixels.copy()
    results = {
        uid: clean_unit(pixels, m.authorized, m.removal, method=method, provider=inpainting)
        for uid, m in masks.items()
        if m.ok
    }
    return Raster(pixels, raster.mode, raster.sha256, raster.icc_profile), results


def layout_text(request: LayoutRequest, fonts: FontManager | None = None) -> TextLayout:
    return _layout(request, fonts or FontManager())


# ----------------------------------------------------------- arquivos


def load_translation(path: Path) -> tuple[dict[str, Any], str]:
    if path_kind(path) != "file":
        raise TranslationInputError(f"{path} não é arquivo comum")
    if path.stat().st_size > MAX_TRANSLATION_BYTES:
        raise TranslationInputError(f"{path.name} grande demais")
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TranslationInputError(f"{path.name} ilegível: {exc}") from exc
    if not isinstance(data, dict):
        raise TranslationInputError(f"{path.name}: objeto JSON esperado")
    return data, hashlib.sha256(raw).hexdigest()


def analysis_regions(path: Path) -> dict[str, dict[str, dict[str, Any]]]:
    """``{sha256 da imagem: {id da região: região}}`` de um ``analysis.json``."""
    data, _ = load_translation(path)
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for entry in data.get("images") or []:
        if isinstance(entry, dict) and isinstance(entry.get("sha256"), str):
            out[entry["sha256"]] = {
                str(r.get("id")): r for r in entry.get("regions") or [] if isinstance(r, dict)
            }
    return out


def output_names(paths: Sequence[str]) -> dict[str, str]:
    """Nome do PNG de saída por página; colisões (``a.jpg``/``a.png``) mantêm a extensão."""
    first: dict[str, list[str]] = {}
    for p in paths:
        first.setdefault(str(PurePosixPath(p).with_suffix(".png")).casefold(), []).append(p)
    out: dict[str, str] = {}
    for p in paths:
        plain = PurePosixPath(p).with_suffix(".png")
        clash = len(first[str(plain).casefold()]) > 1
        out[p] = f"{p}.png" if clash else str(plain)
    return out


@dataclass
class RenderReport:
    output: Path
    dry_run: bool
    pages: list[dict[str, Any]] = field(default_factory=list)
    plan: list[dict[str, Any]] = field(default_factory=list)
    unmatched_images: list[str] = field(default_factory=list)
    missing_pages: list[str] = field(default_factory=list)
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        states: dict[str, int] = {}
        for p in self.pages:
            states[p["state"]] = states.get(p["state"], 0) + 1
        return {
            "output": str(self.output),
            "dry_run": self.dry_run,
            "pages": self.pages,
            "plan": self.plan,
            "states": states,
            "unmatched_images": self.unmatched_images,
            "missing_pages": self.missing_pages,
            "seconds": round(self.seconds, 3),
        }


def make_options(
    *,
    profile: str = "neutral",
    profile_overrides: Path | None = None,
    include_unreviewed: bool = False,
    clean_method: str = "auto",
    inpainting: InpaintingProvider | None = None,
    layers: Sequence[str] = (),
) -> RenderOptions:
    unknown = set(layers) - set(LAYER_NAMES)
    if unknown:
        raise InputValidationError(f"camadas desconhecidas: {', '.join(sorted(unknown))}")
    from mcp_translate_img.render.profile import read_overrides

    data = read_overrides(profile_overrides) if profile_overrides is not None else {}
    loaded = load_profile(profile)
    return RenderOptions(
        profile=loaded.merged(data) if data else loaded,
        include_unreviewed=include_unreviewed,
        clean_method=clean_method,
        inpainting=inpainting,
        layers=frozenset(layers),
        profile_overridden=profile_overrides is not None,
        profile_overrides=tuple(sorted(data.items())),
    )


def load_previous(root: Path, out_name: str, doc_rel: str, raster: Raster) -> PreviousRender | None:
    """Resultado anterior para unidades travadas: só se for da MESMA imagem e íntegro."""
    try:
        doc = read_render(root / doc_rel)
        if doc is None:
            return None
        output = doc.get("output") or {}
        if doc.get("page", {}).get("sha256") != raster.sha256 or output.get("file") != out_name:
            return None
        image = load_raster(root / out_name, expected_sha256=str(output.get("sha256")))
        if image.pixels.shape != raster.pixels.shape:
            return None
    except (OSError, ValueError, InputValidationError):
        return None
    states = {str(u.get("unit_id")): str(u.get("state")) for u in doc.get("units", [])}
    return PreviousRender(image.pixels, states)


def render_one(
    *,
    root: Path,
    spec: PageSpec,
    raster: Raster,
    out_name: str,
    options: RenderOptions,
    fonts: FontManager,
    review: Mapping[str, Any],
    regions: Mapping[str, Mapping[str, Any]] | None,
    inputs: Mapping[str, Any],
    key: str,
    doc_rel: str | None = None,
    keep_previous_on_failure: bool = False,
    key_components: Mapping[str, Any] | None = None,
    patches: Sequence[Any] = (),
) -> dict[str, Any]:
    """Renderiza e grava uma página: PNG + camadas + ``render.json`` (por último).

    ``keep_previous_on_failure``: se a página reprovar na validação, nada é
    gravado (o resultado anterior íntegro continua valendo).
    """
    if spec.width is not None and (spec.width, spec.height) != (raster.width, raster.height):
        raise InputValidationError(f"{spec.path}: dimensões diferentes das da tradução")
    overrides = page_overrides(review, spec.id, raster.sha256)
    stem = str(PurePosixPath(out_name).with_suffix(""))
    previous = None
    if overrides is not None and any(o.mark == "locked" for o in overrides.units.values()):
        previous = load_previous(root, out_name, doc_rel or f"{stem}.render.json", raster)
    result = render_page(
        raster, spec.units, page_id=spec.id, options=options, fonts=fonts,
        overrides=overrides, analysis_regions=regions, previous=previous, patches=patches,
    )  # fmt: skip
    from mcp_translate_img.render.review import page_cuts

    cuts = [c for c in page_cuts(review, spec.id, raster.sha256) if c[0] < raster.height]
    cuts = [(y0, min(y1, raster.height)) for y0, y1 in cuts]
    if sum(y1 - y0 for y0, y1 in cuts) >= raster.height:
        cuts = []  # nunca uma página vazia
    final_png, layer_bytes, problems = build_outputs(raster, result, options, cuts)
    failed = final_png is None
    output = None
    layers: dict[str, Any] = {}
    if not (failed and keep_previous_on_failure):
        if final_png is not None:
            digest = write_file(root, out_name, final_png)
            output = {"file": out_name, "sha256": digest, "bytes": len(final_png),
                      "format": "PNG", "mode": raster.mode}  # fmt: skip
            if cuts:
                output["cuts"] = [[y0, y1] for y0, y1 in cuts]
                output["height"] = raster.height - sum(y1 - y0 for y0, y1 in cuts)
        for name, data in layer_bytes.items():
            rel = f"layers/{stem}.{name}.png"
            layers[name] = {"file": rel, "sha256": write_file(root, rel, data), "bytes": len(data)}
    doc = render_document(
        spec=spec, raster=raster, result=result, key=key, options=options, inputs=inputs,
        output=output, layers=layers, problems=problems, key_components=key_components,
    )  # fmt: skip
    if not (failed and keep_previous_on_failure):
        payload = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        write_file(root, doc_rel or f"{stem}.render.json", payload)
    return doc


def render_image(
    source: Path,
    translation: Path,
    output: Path,
    *,
    options: RenderOptions,
    analysis: Path | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    config: AppConfig | None = None,
    fonts: FontManager | None = None,
    progress: Callable[[str], None] | None = None,
) -> RenderReport:
    """Renderiza as páginas de ``translation.json`` encontradas em ``source``.

    As imagens são associadas às páginas pelo SHA-256 (imagem alterada após a
    análise não é renderizada). A pasta de saída recebe, por página,
    ``<caminho>.png``, ``<caminho>.render.json`` e camadas opcionais em ``layers/``.
    Resultados existentes só são substituídos com ``overwrite``.
    """
    config = config or AppConfig()
    say = progress or (lambda _m: None)
    started = time.perf_counter()
    doc, translation_sha = load_translation(translation)
    specs = translation_pages(doc)
    regions = analysis_regions(analysis) if analysis is not None else None
    names = output_names([s.path for s in specs])
    report = RenderReport(output=output, dry_run=dry_run)
    by_sha: dict[str, list[PageSpec]] = {}
    for spec in specs:
        by_sha.setdefault(spec.sha256, []).append(spec)
    if dry_run:
        report.plan = [{"page": s.path, "id": s.id, "output": names[s.path],
                        "units": len(s.units)} for s in specs]  # fmt: skip
        report.seconds = time.perf_counter() - started
        return report
    fonts = fonts or FontManager()
    output.mkdir(parents=True, exist_ok=True)
    require_real_dir(output, "pasta de saída")
    with OutputLock(output):
        require_real_dir(output, "pasta de saída")
        review = load_visual_review(output / VISUAL_REVIEW_FILE)
        existing = [n for n in names.values() if path_kind(output / n) != "missing"]
        if existing and not overwrite:
            raise AnalysisOutputExistsError(
                f"{output} já contém imagens renderizadas ({existing[0]}); use --overwrite"
            )
        seen: set[str] = set()
        with ingest(Path(source), config) as batch:
            items = sorted(batch.images, key=lambda i: natural_key(i.name))
            for item in items:
                candidates = by_sha.get(item.sha256) or []
                match = next((s for s in candidates if s.path == item.name), None) or (
                    candidates[0] if len(candidates) == 1 else None
                )
                if match is None:
                    report.unmatched_images.append(item.name)
                    continue
                seen.add(match.id)
                say(f"renderizando {match.path}")
                report.pages.append(
                    _render_safely(
                        output,
                        match,
                        item.path,
                        names[match.path],
                        options,
                        fonts,
                        review,
                        regions,
                        translation_sha,
                    )
                )
        report.missing_pages = [s.path for s in specs if s.id not in seen]
    report.seconds = time.perf_counter() - started
    return report


def _render_safely(
    root: Path,
    spec: PageSpec,
    image: Path,
    out_name: str,
    options: RenderOptions,
    fonts: FontManager,
    review: Mapping[str, Any],
    regions: Mapping[str, Mapping[str, Mapping[str, Any]]] | None,
    translation_sha: str,
) -> dict[str, Any]:
    try:
        raster = load_raster(image, expected_sha256=spec.sha256)
        page_regions = regions.get(raster.sha256) if regions is not None else None
        if regions is not None and page_regions is None:
            raise InputValidationError(f"{spec.path}: página ausente do analysis.json")
        page_review = (review.get("pages") or {}).get(spec.id)
        comps = render_key_components(
            image_sha256=raster.sha256, units=spec.units, analysis_digest=None,
            visual_review=page_review, options=options, fonts=fonts,
        )  # fmt: skip
        inputs = {"translation_sha256": translation_sha}
        doc = render_one(
            root=root, spec=spec, raster=raster, out_name=out_name, options=options,
            fonts=fonts, review=review, regions=page_regions, inputs=inputs,
            key=key_from_components(comps), key_components=comps,
        )  # fmt: skip
        return {"page": spec.path, "id": spec.id, "state": doc["state"],
                "output": (doc.get("output") or {}).get("file"), "summary": doc["summary"],
                "alerts": doc["alerts"]}  # fmt: skip
    except (InputValidationError, OutputSafetyError, TranslationInputError) as exc:
        logger.warning("página %s não renderizada: %s", spec.path, exc)
        return {"page": spec.path, "id": spec.id, "state": "failed", "output": None,
                "summary": None, "alerts": [str(exc)]}  # fmt: skip


def validate_render(path: Path) -> dict[str, Any]:
    """Valida um ``render.json`` e confere os arquivos citados (SHA-256)."""
    doc = read_render(path)
    if doc is None:
        return {"ok": False, "problems": ["render.json ausente, ilegível ou incompatível"]}
    problems = verify_render(path.parent if not _nested(doc) else _root_for(path, doc), doc)
    return {
        "ok": not problems and doc.get("state") != "failed",
        "state": doc.get("state"),
        "problems": problems,
        "summary": doc.get("summary"),
    }


def _nested(doc: Mapping[str, Any]) -> bool:
    out = (doc.get("output") or {}).get("file")
    return isinstance(out, str) and "/" in out


def _root_for(path: Path, doc: Mapping[str, Any]) -> Path:
    out = str((doc.get("output") or {}).get("file"))
    depth = len(PurePosixPath(out).parts) - 1
    root = path.parent
    for _ in range(depth):
        root = root.parent
    return root
