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

Cadeias de 3+ imagens (004-D §27-§29): antes dos pares, procura sequências em que
as imagens do meio têm texto nas duas bordas (``virtual.plan_chain``). Cada cadeia
encontrada vira uma única página virtual com N partes; os pares dentro dela não
são processados de novo. Sem texto atravessando, a cadeia não existe e os pares
seguem como no 004-C.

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
    chain_name,
    chain_window,
    merged_groups,
    passes_through,
    pixel_digest,
    plan_chain,
    plan_seam,
    restrict_entry,
    select_crossing,
    select_crossing_chain,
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
            covered: set[tuple[str, str]] = set()
            for chain in _chains(order, selected, pages, out_dir, settings):
                try:
                    found = _chain_union(ctx, chain, selected, chapter, out_dir, manifest,
                                         settings)  # fmt: skip
                except (KeyboardInterrupt, SystemExit):
                    pj._save_manifest(out_dir, manifest)
                    raise
                except Exception:  # isolamento: a cadeia falha, os pares seguem
                    logger.exception("falha na cadeia %s", "|".join(chain))
                    continue
                if found is None:
                    continue
                vpid, merged = found
                produced.add(vpid)
                covered.update(pairwise(chain))
                for pid, groups in merged.items():
                    new_merged.setdefault(pid, {}).update(groups)
                say(f"cadeia de {len(chain)} imagens a partir de {pages[chain[0]].get('path')}: "
                    f"{virtual[vpid].get('units', 0)} unidade(s) virtual(is)")  # fmt: skip
                pj._save_manifest(out_dir, manifest)
            for pa, pb in pairwise(order):
                key = f"{pa}|{pb}"
                if (pa, pb) in covered:
                    continue
                if pa not in selected or pb not in selected:
                    if _carry(virtual, pa, pb, new_merged, produced):
                        covered.add((pa, pb))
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
           produced: set[str]) -> bool:  # fmt: skip
    """Par fora da seleção: mantém a união já calculada (nada é relido).

    Vale também para um par dentro de uma cadeia (004-D)."""
    carried = False
    for vpid, ventry in virtual.items():
        members = ventry.get("pages") or []
        inside = any(x == pa and y == pb for x, y in pairwise(members))
        if inside and ventry.get("state") in _DONE:
            produced.add(vpid)
            carried = True
            for part in ventry.get("parts") or []:
                pid = str(part.get("page_id"))
                for gid in part.get("merged") or []:
                    merged.setdefault(pid, {})[str(gid)] = vpid
    return carried


def _image_entry(out_dir: Path, pages: dict[str, Any], pid: str,
                 item: IngestedImage) -> dict[str, Any] | None:  # fmt: skip
    from mcp_translate_img.translation import project as pj

    analysis = pj._verified_analysis(out_dir / f"pages/{item.name}.analysis.json", pages[pid],
                                     item)  # fmt: skip
    return analysis["images"][0] if analysis is not None else None


def _chains(order: list[str], selected: dict[str, IngestedImage], pages: dict[str, Any],
            out_dir: Path, settings: VirtualSettings) -> list[list[str]]:  # fmt: skip
    """Sequências candidatas a cadeia (3..max_images), sem sobreposição."""
    if settings.max_images < 3:
        return []
    cache: dict[str, dict[str, Any] | None] = {}

    def image(pid: str) -> dict[str, Any] | None:
        if pid not in cache:
            ok = pid in selected and pages[pid].get("state") in _DONE
            cache[pid] = _image_entry(out_dir, pages, pid, selected[pid]) if ok else None
        return cache[pid]

    found: list[list[str]] = []
    i = 0
    while i < len(order) - 2:
        k = i + 1
        while (
            k < len(order) - 1
            and k - i + 1 < settings.max_images
            and (entry := image(order[k])) is not None
            and passes_through(entry, settings)
        ):
            k += 1  # fmt: skip
        if k - i >= 2 and all(image(p) is not None for p in order[i : k + 1]):
            found.append(order[i : k + 1])
            i = k
        else:
            i += 1
    return found


def _chain_union(
    ctx: _Context,
    chain: list[str],
    selected: dict[str, IngestedImage],
    chapter: str,
    out_dir: Path,
    manifest: dict[str, Any],
    settings: VirtualSettings,
) -> tuple[str, dict[str, dict[str, str]]] | None:
    from mcp_translate_img.translation import project as pj

    pages, virtual, seams = manifest["pages"], manifest["virtual"], manifest["seams"]
    if any((ctx.review.pages.get(p) or {}).get("seam_below") == "independent"
           for p in chain[:-1]):  # fmt: skip
        return None  # a pessoa separou alguma emenda: só pares
    items = [selected[p] for p in chain]
    entries = [_image_entry(out_dir, pages, p, it) for p, it in zip(chain, items, strict=True)]
    if any(e is None for e in entries):
        return None
    images: list[dict[str, Any]] = [e for e in entries if e is not None]
    plan, _diagnostic = plan_chain(images, settings)
    if plan is None:
        return None
    rasters = [load_raster(it.path, expected_sha256=it.sha256) for it in items]
    if len({r.mode for r in rasters}) != 1:
        return None
    pixels = chain_window([r.pixels for r in rasters], plan)
    digest = pixel_digest(pixels)
    vname = chain_name([it.name for it in items])
    vpid = pj.page_id_for(vname)
    rel = virtual_rel(vname)
    v_key = pj._digest({
        "version": VIRTUAL_VERSION, "settings": settings.to_dict(), "window": digest,
        "plan": plan.to_dict(), "pages": [pages[p].get("analysis_sha256") for p in chain],
        "ocr": pj.analysis_key(ctx, digest),
    })  # fmt: skip
    ventry: dict[str, Any] = virtual.get(vpid) or {"path": vname, "state": "pending"}
    analysis = None
    if ventry.get("analysis_key") == v_key:
        analysis = _verified_virtual(out_dir / f"{rel}.analysis.json", ventry)
    if analysis is None:
        if ctx.engine is None:
            ctx.engine, ctx.detector = ctx.make_ocr()
        rgb = pixels[:, :, :3] if pixels.shape[2] >= 3 else pixels[:, :, :1].repeat(3, axis=2)
        image = Image.fromarray(rgb, "RGB")
        info = _WindowInfo(items[0].info.format, image.width, image.height)
        item: Any = _WindowItem(1, "img-0001", vname, items[0].path, digest, info)
        full = pj._analyze_page(ctx, item, page_id=vpid, image=image)
        window_entry = full["images"][0]
        crossing = select_crossing_chain(window_entry, plan, images, settings)
        if not crossing.groups:
            return None  # sem texto atravessando: a cadeia não existe; os pares seguem
        kept = restrict_entry(window_entry, crossing.groups)
        boxes = boxes_of(kept)
        parts = []
        for part, pid, it, entry in zip(plan.parts, chain, items, images, strict=True):
            parts.append({
                "page_id": pid, "path": it.name, "sha256": it.sha256, "offset_y": part.offset,
                "window_rows": list(part.window_rows), "file_rows": list(part.file_rows),
                "merged": merged_groups(entry, part.offset, boxes, plan.height,
                                        settings.min_merge_cover),
            })  # fmt: skip
        block = {
            "version": VIRTUAL_VERSION, "window_sha256": digest,
            "window": {"width": plan.width, "height": plan.height, "mode": rasters[0].mode},
            "chain": plan.to_dict(), "parts": parts,
            "window_groups": len(window_entry.get("groups") or []),
            "uncertain": crossing.uncertain, "settings": settings.to_dict(),
        }  # fmt: skip
        analysis = {**full, "images": [kept], "virtual": block}
        pj._write_json(out_dir, f"{rel}.analysis.json", analysis)
        ventry.update(analysis_key=v_key, analysis_sha256=pj._digest(analysis["images"]),
                      sha256=digest, state="analyzed")  # fmt: skip
        ventry.pop("translation_key", None)
    virtual[vpid] = ventry
    block = analysis["virtual"]
    ventry.update(path=vname, chapter=chapter, pages=list(chain), version=VIRTUAL_VERSION,
                  parts=block["parts"], uncertain=block["uncertain"])  # fmt: skip
    previous = pj._verified_translation(out_dir / f"{rel}.translation.json", ventry, vpid, vname)
    pj._translate_entry(ctx, vname, vpid, chapter, ventry, out_dir, analysis, previous=previous,
                        rel=rel, extra={"virtual": block})  # fmt: skip
    for pa, pb in pairwise(chain):
        seams[f"{pa}|{pb}"] = {"status": "virtual", "virtual_page": vpid, "chain": len(chain),
                               "uncertain": block["uncertain"]}  # fmt: skip
    return vpid, {
        str(part["page_id"]): {str(g): vpid for g in part.get("merged") or []}
        for part in block["parts"]
    }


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
