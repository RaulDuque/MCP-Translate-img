"""Integridade e atualidade das renderizações de um projeto (checkpoint 004-A, §4).

Uma imagem só pode ser exportada como **atual** se cumprir quatro condições.

1. **Identidade:** os caminhos do manifesto são os esperados para a página
   (``chapters/…`` e ``pages/….render.json``), sem ``..``, sem caminho absoluto e
   sem link ou junction em nenhuma pasta intermediária. O ``render.json`` declara
   o mesmo id, caminho e SHA-256 da página, a mesma saída e a mesma chave do
   manifesto.
2. **Integridade:** o SHA-256 do ``render.json`` e o da imagem conferem com o
   manifesto. A imagem é lida **uma vez** e esses mesmos bytes são exportados, sem
   janela entre verificar e copiar.
3. **Atualidade:** cada componente da chave de validade é recalculado a partir do
   estado atual:
   - a tradução, cujo SHA-256 é conferido;
   - a revisão linguística (``review.json``) usada na tradução;
   - a revisão visual;
   - as fontes (SHA-256);
   - o perfil visual;
   - o modelo de inpainting;
   - a versão do motor.

   Qualquer diferença torna a imagem **obsoleta**. O arquivo antigo íntegro é
   mantido, mas nunca apresentado como atual.
4. **Estado:** ``rendered``, ``review`` ou ``preserved``. Páginas ``failed`` ou
   ``blocked`` não têm imagem atual.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mcp_translate_img.render.document import (
    RENDER_ENGINE_VERSION,
    _digest,
    key_from_components,
    real_relative_path,
    translation_pages,
)
from mcp_translate_img.render.fonts import FontError, FontManager
from mcp_translate_img.render.profile import RenderProfileError, load_profile
from mcp_translate_img.safe_output import path_kind
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.review import ReviewFile

EXPORTABLE_STATES = ("rendered", "review", "preserved")


@dataclass
class PageCheck:
    page: str
    page_id: str
    chapter: str
    output: str | None = None
    current: bool = False
    #: Íntegra mas desatualizada (há um arquivo antigo válido).
    stale: bool = False
    reasons: list[str] = field(default_factory=list)
    unverifiable: list[str] = field(default_factory=list)
    units: list[dict[str, Any]] = field(default_factory=list)
    state: str | None = None
    data: bytes | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "page": self.page,
            "page_id": self.page_id,
            "chapter": self.chapter,
            "state": self.state,
            "current": self.current,
            "stale": self.stale,
            "reasons": self.reasons,
            "unverifiable": self.unverifiable,
            "output": self.output,
        }


def _read_once(path: Path) -> tuple[bytes, str] | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return data, hashlib.sha256(data).hexdigest()


def check_page(
    project: Path,
    page_id: str,
    entry: Mapping[str, Any],
    *,
    expected_output: str,
    review: ReviewFile,
    visual_review: Mapping[str, Any],
    fonts: FontManager,
    load_bytes: bool = False,
) -> PageCheck:
    """Verifica identidade, integridade e atualidade de uma página (nada é gravado)."""
    path = str(entry.get("path"))
    out = PageCheck(path, page_id, str(entry.get("chapter", ".")))
    record = entry.get("render") or {}
    out.state = record.get("state")
    if entry.get("state") == "missing":
        out.reasons.append("página ausente da entrada")
        return out
    if not record:
        out.reasons.append("não renderizada")
        return out
    if record.get("state") not in EXPORTABLE_STATES:
        out.reasons.append(f"estado {record.get('state')}: sem imagem atual")
        return out
    # 1. identidade dos caminhos
    expected_doc = f"pages/{path}.render.json"
    if record.get("output") != expected_output or record.get("render_file") != expected_doc:
        out.reasons.append("caminho registrado no manifesto difere do esperado para a página")
        return out
    out.output = expected_output
    doc_path = real_relative_path(project, expected_doc)
    png_path = real_relative_path(project, expected_output)
    if doc_path is None or png_path is None:
        out.reasons.append("caminho inseguro (link, junction ou pasta inválida no caminho)")
        return out
    if path_kind(doc_path) != "file" or path_kind(png_path) != "file":
        out.reasons.append("arquivo renderizado ausente ou não comum")
        return out
    # 2. integridade (cada arquivo lido uma única vez)
    doc_read = _read_once(doc_path)
    if doc_read is None or doc_read[1] != record.get("render_sha256"):
        out.reasons.append("render.json alterado ou ilegível")
        return out
    try:
        doc = json.loads(doc_read[0].decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        out.reasons.append("render.json ilegível")
        return out
    page = doc.get("page") or {}
    output = doc.get("output") or {}
    if (
        page.get("id") != page_id
        or page.get("path") != path
        or page.get("sha256") != entry.get("sha256")
        or output.get("file") != expected_output
        or output.get("sha256") != record.get("output_sha256")
        or doc.get("render_key") != record.get("key")
    ):
        out.reasons.append("render.json não corresponde à página do manifesto")
        return out
    png_read = _read_once(png_path)
    if png_read is None or png_read[1] != record.get("output_sha256"):
        out.reasons.append("imagem renderizada adulterada ou corrompida")
        return out
    out.units = [u for u in doc.get("units") or [] if isinstance(u, dict)]
    # 3. atualidade
    out.stale = True  # até prova em contrário
    comps = doc.get("key_components")
    if not isinstance(comps, dict) or key_from_components(comps) != doc.get("render_key"):
        out.reasons.append("renderização sem componentes verificáveis (versão anterior do motor)")
        return out
    reasons = _currency(project, page_id, entry, comps, review, visual_review, fonts, out)
    if out.unverifiable:
        # 004-B §6.3: o que não pode ser verificado não é considerado atual.
        reasons += [f"componente não verificável: {item}" for item in out.unverifiable]
    if reasons:
        out.reasons += reasons
        return out
    out.stale = False
    out.current = True
    if load_bytes:
        out.data = png_read[0]
    return out


def _virtual_currency(project: Path, page_id: str, comps: Mapping[str, Any]) -> list[str]:
    """004-C: a parte virtual aplicada ainda é a atual (mesma tradução, mesma janela)."""
    manifest = pj.load_manifest(project) or {}
    expected: dict[str, str] = {}
    current = True
    for vpid, ventry in (manifest.get("virtual") or {}).items():
        record = ventry.get("render") or {}
        patches = record.get("patches") or {}
        if (
            ventry.get("state") in ("translated", "needs_review")
            and not record.get("dropped")
            and isinstance(patches, dict)
            and page_id in patches
        ):
            expected[vpid] = str(patches[page_id])
            if record.get("translation_sha256") != ventry.get("translation_sha256"):
                current = False
    recorded = {str(v.get("id")): str(v.get("digest")) for v in comps.get("virtual") or []
                if isinstance(v, Mapping)}  # fmt: skip
    reasons = []
    if recorded != expected:
        reasons.append("união virtual alterada depois da renderização")
    if not current:
        reasons.append("tradução da união virtual alterada depois da renderização")
    return reasons


def _currency(
    project: Path,
    page_id: str,
    entry: Mapping[str, Any],
    comps: Mapping[str, Any],
    review: ReviewFile,
    visual_review: Mapping[str, Any],
    fonts: FontManager,
    out: PageCheck,
) -> list[str]:
    reasons: list[str] = []
    if comps.get("engine") != RENDER_ENGINE_VERSION:
        reasons.append("motor de renderização atualizado desde então")
    if comps.get("image") != entry.get("sha256"):
        reasons.append("imagem de origem diferente")
    if comps.get("analysis") != entry.get("analysis_sha256"):
        reasons.append("análise refeita depois da renderização")
    if entry.get("review_digest") != review.page_digest(page_id):
        reasons.append("revisão linguística alterada após a tradução (execute project resume)")
    tr_path = pj.page_file(project, dict(entry), ".translation.json")
    data = (
        pj._verified_translation(tr_path, dict(entry), page_id, str(entry.get("path")))
        if tr_path is not None
        else None
    )
    if data is None:
        reasons.append("tradução ausente ou alterada")
    elif _digest(list(translation_pages(data)[0].units)) != comps.get("units"):
        reasons.append("tradução alterada depois da renderização")
    reasons += _virtual_currency(project, page_id, comps)
    page_review = (visual_review.get("pages") or {}).get(page_id)
    if _digest(page_review or {}) != comps.get("visual_review"):
        reasons.append("revisão visual alterada depois da renderização")
    for ref, sha in comps.get("fonts") or []:
        try:
            now = fonts.resolve(str(ref)).sha256
        except FontError:
            now = None
        if now != sha:
            reasons.append(f"fonte {ref} mudou ou não está mais disponível")
    profile = comps.get("profile") or {}
    overrides = profile.get("overrides")
    if profile.get("overridden") and not isinstance(overrides, dict):
        out.unverifiable.append("perfil com sobreposições do usuário não registradas")
    else:
        try:
            loaded = load_profile(str(profile.get("id")))
            if overrides:
                loaded = loaded.merged(overrides)
            if loaded.digest() != profile.get("sha256"):
                reasons.append("perfil visual alterado")
        except (RenderProfileError, TypeError, ValueError):
            reasons.append("perfil visual indisponível ou sobreposições inválidas")
    inpainting = comps.get("inpainting")
    if isinstance(inpainting, dict) and not inpainting.get("is_mock"):
        from mcp_translate_img.render.inpaint_models import catalog_describe

        known = catalog_describe(str(inpainting.get("name")))
        if known is None:
            out.unverifiable.append(f"provedor de inpainting {inpainting.get('name')!r}")
        elif known != inpainting:
            reasons.append("modelo de inpainting do catálogo mudou")
    return reasons
