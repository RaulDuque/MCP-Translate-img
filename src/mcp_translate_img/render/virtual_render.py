"""Renderização distribuída das unidades virtuais (004-C §12, §13).

1. **Janela**: refeita dos dois originais e conferida pelo digest registrado na
   análise virtual. Se não conferir, a união não é aplicada e o par segue
   independente.
2. **Render na janela**: o mesmo ``render_page`` das páginas (balão, máscaras,
   limpeza, composição, ``check_page`` na janela).
3. **Partes**: para cada arquivo, as linhas que lhe cabem, com a **máscara
   autorizada** da parte. Cada página aplica a sua parte e passa pela própria
   verificação de pixels. Uma colisão com algo que a página já alterou recusa a
   parte.
4. **Consistência do conjunto**: depois das páginas, a parte tem de estar aplicada
   em **todos** os arquivos (dois ou mais, 004-D) ou em nenhum. Se faltou algum, a
   união é recusada (``dropped``, com base registrada) e todos os arquivos dela são
   refeitos sem ela. Enquanto o
   par não é conciliado (por exemplo, após uma interrupção), o manifesto marca
   ``pending``, ``render-status`` mostra a inconsistência e a exportação recusa
   as duas imagens.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np

from mcp_translate_img.render.document import (
    key_from_components,
    render_document,
    render_key_components,
    translation_pages,
    write_file,
)
from mcp_translate_img.render.fonts import FontManager
from mcp_translate_img.render.page import (
    DRAWN,
    PageRender,
    RenderOptions,
    VirtualPatch,
    render_page,
)
from mcp_translate_img.render.raster import Raster, load_raster
from mcp_translate_img.render.review import page_overrides
from mcp_translate_img.safe_output import sha256_of
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.virtual_project import virtual_rel
from mcp_translate_img.virtual import pixel_digest

logger = logging.getLogger(__name__)
_DONE = ("translated", "needs_review")


def _patch_digest(mask: np.ndarray, pixels: np.ndarray) -> str:
    h = hashlib.sha256()
    h.update(repr(tuple(mask.shape)).encode("ascii"))
    h.update(np.packbits(mask).tobytes())
    h.update(np.ascontiguousarray(pixels[mask]).tobytes())
    return h.hexdigest()


def _analysis_regions(project: Path, ventry: Mapping[str, Any]) -> dict[str, Any] | None:
    data = pj._read_json(project / f"{virtual_rel(str(ventry['path']))}.analysis.json")
    images = (data or {}).get("images")
    if not isinstance(images, list) or len(images) != 1:
        return None
    if pj._digest(images) != ventry.get("analysis_sha256"):
        return None
    return {str(r.get("id")): r for r in images[0].get("regions") or [] if isinstance(r, dict)}


def prepare(
    project: Path,
    manifest: dict[str, Any],
    items: Mapping[str, Any],
    review: Mapping[str, Any],
    options: RenderOptions,
    fonts: FontManager,
    chapters: set[str] | None = None,
) -> dict[str, list[VirtualPatch]]:
    """Renderiza cada janela e devolve as partes por página (id → partes)."""
    pages: dict[str, Any] = manifest["pages"]
    patches: dict[str, list[VirtualPatch]] = {}
    for vpid, ventry in sorted((manifest.get("virtual") or {}).items()):
        record: dict[str, Any] = ventry.setdefault("render", {})
        if ventry.get("state") not in _DONE:
            record.clear()
            continue
        if chapters is not None and str(ventry.get("chapter", ".")) not in chapters:
            continue
        try:
            found = _render_window(project, vpid, ventry, pages, items, review, options, fonts)
        except Exception as exc:  # isolamento: a união falha, as páginas seguem
            logger.exception("falha ao renderizar a união virtual %s", vpid)
            record.clear()
            record.update(state="failed", errors=[f"{type(exc).__name__}: {exc}"])
            continue
        if found is None:
            continue
        parts, result = found
        basis = pj._digest(sorted((pid, p.digest) for pid, p in parts.items()))
        if record.get("dropped") and record.get("basis") == basis:
            _write_doc_state(project, ventry, "virtual_pair_failed: " + str(record.get("reason")))
            continue  # recusada antes com estas mesmas partes: não oferecer de novo
        record.pop("dropped", None)
        record.pop("reason", None)
        record.update(basis=basis, translation_sha256=ventry.get("translation_sha256"),
                      patches={pid: p.digest for pid, p in parts.items()},
                      state=result.state)  # fmt: skip
        for pid, patch in parts.items():
            patches.setdefault(pid, []).append(patch)
    return patches


def _render_window(
    project: Path,
    vpid: str,
    ventry: dict[str, Any],
    pages: Mapping[str, Any],
    items: Mapping[str, Any],
    review: Mapping[str, Any],
    options: RenderOptions,
    fonts: FontManager,
) -> tuple[dict[str, VirtualPatch], PageRender] | None:
    record: dict[str, Any] = ventry["render"]
    path = str(ventry["path"])
    data = pj._verified_translation(project / f"{virtual_rel(path)}.translation.json", ventry,
                                    vpid, path)  # fmt: skip
    block = (data or {}).get("virtual")
    regions = _analysis_regions(project, ventry)
    if (
        data is None
        or not isinstance(block, dict)
        or regions is None
        or ventry.get("translation_analysis_sha256") != ventry.get("analysis_sha256")
    ):
        record.clear()
        record.update(state="blocked", errors=["união virtual ausente, adulterada ou obsoleta"])
        return None
    parts = block.get("parts") or []
    arrays = []
    for part in parts:
        entry = pages.get(str(part.get("page_id"))) or {}
        item = items.get(str(entry.get("path")))
        if item is None or item.sha256 != part.get("sha256") or entry.get("sha256") != item.sha256:
            record.clear()
            record.update(state="blocked", errors=["imagem de uma das partes mudou ou sumiu"])
            return None
        raster = load_raster(item.path, expected_sha256=item.sha256)
        f0, f1 = (int(v) for v in part["file_rows"])
        arrays.append((raster, raster.pixels[f0:f1]))
    first = arrays[0][0]
    if any(r.mode != first.mode or r.width != first.width for r, _ in arrays):
        record.clear()
        record.update(state="blocked", errors=["partes com modo ou largura diferentes"])
        return None
    window = np.ascontiguousarray(np.concatenate([a for _, a in arrays], axis=0))
    digest = pixel_digest(window)
    if digest != block.get("window_sha256") or digest != ventry.get("sha256"):
        record.clear()
        record.update(state="blocked", errors=["janela difere da analisada; refaça o resume"])
        return None
    raster = Raster(pixels=window, mode=first.mode, sha256=digest, icc_profile=first.icc_profile)
    spec = translation_pages(data)[0]
    overrides = page_overrides(review, vpid, digest)
    result = render_page(raster, spec.units, page_id=vpid, options=options, fonts=fonts,
                         overrides=overrides, analysis_regions=regions)  # fmt: skip
    comps = render_key_components(
        image_sha256=digest, units=spec.units, analysis_digest=ventry.get("analysis_sha256"),
        visual_review=(review.get("pages") or {}).get(vpid), options=options, fonts=fonts,
    )  # fmt: skip
    doc = render_document(
        spec=spec, raster=raster, result=result, key=key_from_components(comps),
        options=options, inputs={"translation_sha256": ventry.get("translation_sha256"),
                                 "analysis_sha256": ventry.get("analysis_sha256")},
        output=None, layers={}, problems=[], key_components=comps,
    )  # fmt: skip
    doc["virtual"] = {"parts": parts, "window_sha256": digest}
    rel = f"{virtual_rel(path)}.render.json"
    write_file(project, rel, (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode())
    record.update(render_file=rel, render_sha256=sha256_of(project / rel), errors=[])
    out: dict[str, VirtualPatch] = {}
    drawn = any(o.state in DRAWN for o in result.outcomes)
    if not result.check.ok or not drawn:
        return {}, result
    for part in parts:
        w0, w1 = (int(v) for v in part["window_rows"])
        mask = np.ascontiguousarray(result.authorized[w0:w1])
        if not mask.any():
            continue
        pixels = np.ascontiguousarray(result.final[w0:w1])
        pid = str(part["page_id"])
        out[pid] = VirtualPatch(vpid, int(part["file_rows"][0]), pixels, mask,
                                _patch_digest(mask, pixels))  # fmt: skip
    return out, result


def _write_doc_state(project: Path, ventry: dict[str, Any], reason: str) -> None:
    """Unidade virtual não aplicada: o documento da janela passa a dizer isso."""
    record = ventry.get("render") or {}
    rel = record.get("render_file")
    if not isinstance(rel, str):
        return
    path = project.joinpath(*PurePosixPath(rel).parts)
    doc = pj._read_json(path)
    if doc is None:
        return
    for unit in doc.get("units") or []:
        if unit.get("state") in DRAWN:
            unit["state"] = "preserved"
            unit["reasons"] = [reason]
    doc["state"] = "preserved"
    doc.setdefault("alerts", []).append(reason)
    write_file(project, rel, (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode())
    record["render_sha256"] = sha256_of(path)


def applied_in(entry: Mapping[str, Any]) -> dict[str, str]:
    """Partes virtuais presentes na imagem renderizada atual (id → digest)."""
    applied = (entry.get("render") or {}).get("virtual_applied")
    return {str(k): str(v) for k, v in applied.items()} if isinstance(applied, dict) else {}


def consistency(manifest: Mapping[str, Any]) -> dict[str, str]:
    """Páginas com união virtual incompleta (id da página → motivo)."""
    pages = manifest.get("pages") or {}
    problems: dict[str, str] = {}
    for vpid, ventry in (manifest.get("virtual") or {}).items():
        record = ventry.get("render") or {}
        expected = record.get("patches") or {}
        if record.get("dropped") or not isinstance(expected, dict) or not expected:
            continue
        flags = [applied_in(pages.get(p) or {}).get(vpid) == d for p, d in expected.items()]
        if len(set(flags)) > 1:
            for pid in expected:
                problems[pid] = (
                    f"união virtual {ventry.get('path')} incompleta (par não conciliado)"
                )
    return problems


def reconcile(
    project: Path,
    manifest: dict[str, Any],
    offered: Mapping[str, list[VirtualPatch]],
    rerender: Any,
) -> list[str]:
    """Garante o par: aplicada nos dois arquivos ou em nenhum. Devolve as uniões recusadas."""
    pages = manifest["pages"]
    dropped: list[str] = []
    ids = {p.virtual_id for parts in offered.values() for p in parts}
    for vpid in sorted(ids):
        ventry = manifest["virtual"][vpid]
        record = ventry.setdefault("render", {})
        expected = record.get("patches") or {}
        flags = {pid: applied_in(pages.get(pid) or {}).get(vpid) == digest
                 for pid, digest in expected.items()}  # fmt: skip
        if all(flags.values()):
            record["pending"] = False
            record["applied"] = sorted(expected)
            continue
        reason = "; ".join(
            f"{pages[pid].get('path')}: {(pages[pid].get('render') or {}).get('state')}"
            for pid, ok in flags.items() if not ok
        )  # fmt: skip
        record.update(dropped=True, reason=reason, applied=[])
        dropped.append(vpid)
        for pid in flags:
            # Todas as partes são refeitas sem a união (004-D §29): também a que recusou,
            # cuja chave ainda contava com a parte oferecida (ficaria "obsoleta").
            rerender(pid, vpid)
        record["pending"] = False
        _write_doc_state(project, ventry, f"virtual_pair_failed: {reason}")
    return dropped
