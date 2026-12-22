"""União virtual no projeto: emendas, cache, tradução única e absorção (004-C §10 a §13).

Roda depois que todas as páginas selecionadas foram analisadas e traduzidas.
Para cada par consecutivo do mesmo capítulo:

1. planeja a janela da emenda (``virtual.plan_seam``). Se as larguras ou os modos
   diferem, o par fica independente e sinalizado em ``manifest.seams``;
2. lê a janela com o mesmo OCR das páginas (primeira e segunda passagem). O
   resultado fica em cache pelo digest dos pixels da janela e das análises das
   duas páginas;
3. grava ``virtual/<a>+<b>.virtual.analysis.json`` só com os grupos que
   atravessam a emenda, mais o bloco ``virtual`` (partes, linhas, deslocamentos,
   grupos absorvidos, incertezas);
4. traduz a página virtual uma única vez (mesmo motor, memória, revisão e
   verificações das páginas reais). A unidade virtual tem ID estável
   ``<id da página virtual>/gNNN``;
5. as páginas *A* e *B* são retraduzidas sem os grupos absorvidos
   (``virtual_merged``). As traduções automáticas anteriores são reaproveitadas
   e o tradutor não é chamado de novo.

Correção manual: ``review.json → pages[<id de A>].seam_below = "independent"``
desliga a emenda abaixo de *A*. Com ``virtual_union`` desligado, nada é unido e
as páginas voltam a ter todos os grupos.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

from mcp_translate_img.ingestion.ingest import IngestedImage, natural_key
from mcp_translate_img.render.raster import load_raster
from mcp_translate_img.virtual import (
    VIRTUAL_DIR,
    VIRTUAL_VERSION,
    VirtualSettings,
    boxes_of,
    merged_groups,
    pixel_digest,
    plan_seam,
    restrict_entry,
    select_crossing,
    virtual_name,
    window_pixels,
)

if TYPE_CHECKING:  # pragma: no cover
    from mcp_translate_img.translation.project import ProjectReport, _Context

logger = logging.getLogger(__name__)
_DONE = ("translated", "needs_review")


@dataclass(frozen=True, slots=True)
class _WindowInfo:
    format: Any
    width: int
    height: int
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _WindowItem:
    """Imagem em memória com a mesma interface que ``_analyze_one`` usa."""

    index: int
    id: str
    name: str
    path: Path
    sha256: str
    info: _WindowInfo


def virtual_rel(path: str) -> str:
    return f"{VIRTUAL_DIR}/{path}"


def process_virtual(
    ctx: _Context,
    selected: dict[str, IngestedImage],
    out_dir: Path,
    manifest: dict[str, Any],
    report: ProjectReport,
    say: Callable[[str], None],
) -> None:
    from mcp_translate_img.translation import project as pj

    pages: dict[str, Any] = manifest["pages"]
    virtual: dict[str, Any] = manifest.setdefault("virtual", {})
    seams: dict[str, Any] = manifest.setdefault("seams", {})
    settings = VirtualSettings(enabled=ctx.options.virtual_union)
    chapters = {str(pages[p].get("chapter", ".")) for p in selected if p in pages}
    new_merged: dict[str, dict[str, str]] = {}
    produced: set[str] = set()
    if settings.enabled:
        for chapter in sorted(chapters, key=natural_key):
            order = sorted(
                (p for p, e in pages.items()
                 if str(e.get("chapter", ".")) == chapter and e.get("state") != "missing"),
                key=lambda p: natural_key(str(pages[p].get("path"))),
            )  # fmt: skip
            for pa, pb in pairwise(order):
                key = f"{pa}|{pb}"
                if pa not in selected or pb not in selected:
                    _carry(virtual, pa, pb, new_merged, produced)
                    continue
                if pages[pa].get("state") not in _DONE or pages[pb].get("state") not in _DONE:
                    continue
                try:
                    found = _seam(ctx, selected[pa], selected[pb], pa, pb, chapter, out_dir,
                                  manifest, settings)  # fmt: skip
                except (KeyboardInterrupt, SystemExit):
                    pj._save_manifest(out_dir, manifest)
                    raise
                except Exception as exc:  # isolamento: a emenda falha, as páginas seguem
                    logger.exception("falha na emenda %s", key)
                    seams[key] = {"status": "failed", "reason": f"{type(exc).__name__}: {exc}"}
                    continue
                if found is None:
                    continue
                vpid, merged = found
                produced.add(vpid)
                for pid, groups in merged.items():
                    new_merged.setdefault(pid, {}).update(groups)
                say(f"emenda {pages[pa].get('path')} + {pages[pb].get('path')}: "
                    f"{virtual[vpid].get('units', 0)} unidade(s) virtual(is)")  # fmt: skip
                pj._save_manifest(out_dir, manifest)
    for vpid, ventry in virtual.items():
        if (
            vpid not in produced
            and str(ventry.get("chapter", ".")) in chapters
            and ventry.get("state") in _DONE
        ):
            ventry["state"] = "disabled" if not settings.enabled else "superseded"
    for pid, item in selected.items():
        entry = pages.get(pid)
        if entry is None or entry.get("state") not in _DONE:
            continue
        new = new_merged.get(pid, {})
        if new == (entry.get("virtual_merged") or {}):
            continue
        if new:
            entry["virtual_merged"] = dict(sorted(new.items()))
        else:
            entry.pop("virtual_merged", None)
        rel = f"pages/{item.name}"
        analysis = pj._verified_analysis(out_dir / f"{rel}.analysis.json", entry, item)
        if analysis is None:
            continue
        previous = pj._verified_translation(out_dir / f"{rel}.translation.json", entry, pid,
                                            item.name)  # fmt: skip
        pj._translate_entry(ctx, item.name, pid, str(entry.get("chapter", ".")), entry, out_dir,
                            analysis, previous=previous)  # fmt: skip
        say(f"{item.name}: retraduzida ({len(new)} grupo(s) na união virtual)")
        pj._save_manifest(out_dir, manifest)


def _carry(virtual: dict[str, Any], pa: str, pb: str, merged: dict[str, dict[str, str]],
           produced: set[str]) -> None:  # fmt: skip
    """Par fora da seleção: mantém a união já calculada (nada é relido)."""
    for vpid, ventry in virtual.items():
        if ventry.get("pages") == [pa, pb] and ventry.get("state") in _DONE:
            produced.add(vpid)
            for part in ventry.get("parts") or []:
                pid = str(part.get("page_id"))
                for gid in part.get("merged") or []:
                    merged.setdefault(pid, {})[str(gid)] = vpid


def _seam(
    ctx: _Context,
    a: IngestedImage,
    b: IngestedImage,
    pa: str,
    pb: str,
    chapter: str,
    out_dir: Path,
    manifest: dict[str, Any],
    settings: VirtualSettings,
) -> tuple[str, dict[str, dict[str, str]]] | None:
    from mcp_translate_img.translation import project as pj

    pages, virtual, seams = manifest["pages"], manifest["virtual"], manifest["seams"]
    key = f"{pa}|{pb}"
    if (ctx.review.pages.get(pa) or {}).get("seam_below") == "independent":
        seams[key] = {"status": "independent", "reason": "manual"}
        return None
    a_an = pj._verified_analysis(out_dir / f"pages/{a.name}.analysis.json", pages[pa], a)
    b_an = pj._verified_analysis(out_dir / f"pages/{b.name}.analysis.json", pages[pb], b)
    if a_an is None or b_an is None:
        return None
    a_img, b_img = a_an["images"][0], b_an["images"][0]
    plan, diagnostic = plan_seam(a_img, b_img, settings)
    if plan is None:
        if diagnostic is not None:
            seams[key] = diagnostic
        else:
            seams.pop(key, None)
        return None
    ra = load_raster(a.path, expected_sha256=a.sha256)
    rb = load_raster(b.path, expected_sha256=b.sha256)
    if ra.mode != rb.mode:
        seams[key] = {"status": "independent", "reason": "mode_mismatch",
                      "detail": f"modos {ra.mode} e {rb.mode}: sem converter",
                      "flagged": {"a": list(plan.a_edge), "b": list(plan.b_edge)}}  # fmt: skip
        return None
    pixels = window_pixels(ra.pixels, rb.pixels, plan)
    digest = pixel_digest(pixels)
    vname = virtual_name(a.name, b.name)
    vpid = pj.page_id_for(vname)
    rel = virtual_rel(vname)
    ventry: dict[str, Any] = virtual.setdefault(vpid, {"path": vname, "state": "pending"})
    v_key = pj._digest({
        "version": VIRTUAL_VERSION, "settings": settings.to_dict(), "window": digest,
        "plan": plan.to_dict(), "a": pages[pa].get("analysis_sha256"),
        "b": pages[pb].get("analysis_sha256"), "ocr": pj.analysis_key(ctx, digest),
    })  # fmt: skip
    analysis = None
    if ventry.get("analysis_key") == v_key:
        analysis = _verified_virtual(out_dir / f"{rel}.analysis.json", ventry)
    if analysis is None:
        if ctx.engine is None:
            ctx.engine, ctx.detector = ctx.make_ocr()
        rgb = pixels[:, :, :3] if pixels.shape[2] >= 3 else pixels[:, :, :1].repeat(3, axis=2)
        image = Image.fromarray(rgb, "RGB")
        item: Any = _WindowItem(1, "img-0001", vname, a.path, digest,
                                _WindowInfo(a.info.format, image.width, image.height))  # fmt: skip
        full = pj._analyze_page(ctx, item, page_id=vpid, image=image)
        window_entry = full["images"][0]
        crossing = select_crossing(window_entry, plan, a_img, b_img, settings)
        kept = restrict_entry(window_entry, crossing.groups)
        boxes = boxes_of(kept)
        height = int(pixels.shape[0])
        merged_a = merged_groups(a_img, plan.a_offset, boxes, height, settings.min_merge_cover)
        merged_b = merged_groups(b_img, plan.b_offset, boxes, height, settings.min_merge_cover)
        block = {
            "version": VIRTUAL_VERSION,
            "window_sha256": digest,
            "window": {"width": plan.width, "height": height, "mode": ra.mode},
            "seam": plan.to_dict(),
            "parts": [
                {"page_id": pa, "path": a.name, "sha256": a.sha256, "offset_y": plan.a_offset,
                 "window_rows": [0, plan.ka], "file_rows": [plan.a_height - plan.ka,
                                                            plan.a_height],
                 "merged": merged_a},
                {"page_id": pb, "path": b.name, "sha256": b.sha256, "offset_y": plan.b_offset,
                 "window_rows": [plan.ka, plan.ka + plan.kb], "file_rows": [0, plan.kb],
                 "merged": merged_b},
            ],
            "window_groups": len(window_entry.get("groups") or []),
            "uncertain": crossing.uncertain,
            "settings": settings.to_dict(),
        }  # fmt: skip
        analysis = {**full, "images": [kept], "virtual": block}
        pj._write_json(out_dir, f"{rel}.analysis.json", analysis)
        ventry.update(analysis_key=v_key, analysis_sha256=pj._digest(analysis["images"]),
                      sha256=digest, state="analyzed")  # fmt: skip
        ventry.pop("translation_key", None)
    block = analysis["virtual"]
    ventry.update(path=vname, chapter=chapter, pages=[pa, pb], version=VIRTUAL_VERSION,
                  parts=block["parts"], uncertain=block["uncertain"])  # fmt: skip
    if not analysis["images"][0]["groups"]:
        ventry.update(state="none", units=0)
        seams[key] = {"status": "independent", "reason": "no_crossing_text",
                      "uncertain": block["uncertain"],
                      "flagged": {"a": list(plan.a_edge), "b": list(plan.b_edge)}}  # fmt: skip
        return None
    previous = pj._verified_translation(out_dir / f"{rel}.translation.json", ventry, vpid, vname)
    pj._translate_entry(ctx, vname, vpid, chapter, ventry, out_dir, analysis, previous=previous,
                        rel=rel, extra={"virtual": block})  # fmt: skip
    seams[key] = {"status": "virtual", "virtual_page": vpid, "uncertain": block["uncertain"]}
    merged = {
        str(part["page_id"]): {str(g): vpid for g in part.get("merged") or []}
        for part in block["parts"]
    }
    return vpid, merged


def _verified_virtual(path: Path, ventry: dict[str, Any]) -> dict[str, Any] | None:
    from mcp_translate_img.translation import project as pj

    data = pj._read_json(path)
    if (
        data is None
        or not isinstance(data.get("images"), list)
        or not isinstance(data.get("virtual"), dict)
        or ventry.get("analysis_sha256") != pj._digest(data["images"])
    ):
        return None
    return data


def virtual_units_of(out_dir: Path, manifest: dict[str, Any], vpid: str) -> list[dict[str, Any]]:
    """Unidades traduzidas de uma página virtual íntegra (vazio se ausente ou alterada)."""
    from mcp_translate_img.translation import project as pj

    ventry = (manifest.get("virtual") or {}).get(vpid) or {}
    path = ventry.get("path")
    if ventry.get("state") not in _DONE or not isinstance(path, str):
        return []
    data = pj._verified_translation(out_dir / f"{virtual_rel(path)}.translation.json", ventry,
                                    vpid, path)  # fmt: skip
    return list(data.get("units") or []) if data else []


__all__ = ["process_virtual", "virtual_rel", "virtual_units_of"]
