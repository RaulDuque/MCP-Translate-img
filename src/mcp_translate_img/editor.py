"""API de edição manual: o contrato do futuro editor lateral (checkpoint 004-A, §1 e §2).

O editor gráfico da Fase 6 deve usar **só** estas funções. Ele nunca edita os
JSON internos diretamente. Aqui não há interface gráfica.

As camadas de texto de cada unidade ficam separadas e nenhuma sobrescreve outra:

- ``ocr_raw``: texto do OCR, no ``analysis.json``/``translation.json``; nunca é alterado;
- ``ocr_corrected``: correção humana do OCR (``review.json``);
- ``machine``: tradução automática, guardada mesmo quando há tradução revisada;
- ``reviewed``: tradução revisada por uma pessoa (``review.json``);
- ``effective``: o texto que vale para a página (``translation.json``);
- ``rendered``: o texto realmente desenhado (``render.json``).

Regras:

- **Concorrência:** toda alteração recebe ``expected_revision`` (a revisão lida pelo
  editor). Se outra edição chegou antes, a operação é recusada com
  ``EditConflictError`` e nada é gravado. A gravação acontece sob a trava da pasta.
- **Histórico:** cada alteração guarda a versão anterior, e ``restore`` volta a
  qualquer uma delas, criando uma versão nova; nada é apagado.
- **Invalidação:** mudar o conteúdo (OCR corrigido ou tradução) retira a aprovação
  linguística. A revisão visual da unidade fica obsoleta, porque sua ``basis``
  inclui o texto, e a renderização anterior deixa de ser atual.
- **Aprovações:** a aprovação linguística (``approve``) e a visual
  (``approve_visual``) são independentes, e uma nunca implica a outra.
- **Aplicação:** as edições valem depois de ``refresh``, que reprocessa só as
  páginas afetadas. A tradução automática anterior é reaproveitada quando a
  origem não mudou, então o tradutor só roda quando é preciso.
- **Prévia:** ``preview_page`` renderiza em memória, sem gravar nada.
"""

from __future__ import annotations

import fnmatch
import io
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from mcp_translate_img.errors import InputValidationError, TranslationInputError
from mcp_translate_img.ingestion.ingest import natural_key
from mcp_translate_img.safe_output import OutputLock, require_real_dir
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.review import (
    EDIT_METADATA,
    REVIEW_FILE,
    ReviewFile,
    _check_unit,
    approval_state,
    approve_current,
    content_of,
    effective_source,
    load_review,
    record_translation,
    save_review,
    stamp_unit,
    translation_state,
    unit_revision,
)

EDITOR_API_VERSION = "3"


class EditConflictError(InputValidationError):
    """Outra edição chegou antes (revisão diferente da esperada). Nada foi gravado."""


# ------------------------------------------------------------------ leitura


def _manifest(project: Path) -> dict[str, Any]:
    require_real_dir(project, "projeto")
    manifest = pj.load_manifest(project)
    if manifest is None:
        raise InputValidationError(f"{project} não contém um projeto (project.json)")
    return manifest


def _entry(manifest: Mapping[str, Any], page_id: str) -> dict[str, Any]:
    """Página real ou virtual (004-C: união de imagens consecutivas)."""
    entry = (manifest.get("pages") or {}).get(page_id)
    if entry is None:
        entry = (manifest.get("virtual") or {}).get(page_id)
    if entry is None:
        raise InputValidationError(f"página {page_id!r} não existe no projeto")
    return dict(entry)


def _is_virtual(manifest: Mapping[str, Any], page_id: str) -> bool:
    return page_id in (manifest.get("virtual") or {})


def _translation(project: Path, manifest: Mapping[str, Any], page_id: str) -> dict[str, Any]:
    entry = _entry(manifest, page_id)
    if _is_virtual(manifest, page_id):
        from mcp_translate_img.translation.virtual_project import virtual_rel

        path: Path | None = project / f"{virtual_rel(str(entry['path']))}.translation.json"
    else:
        path = pj.page_file(project, entry, ".translation.json")
    data = None if path is None else pj._verified_translation(path, entry, page_id, entry["path"])
    if data is None:
        raise InputValidationError(
            f"tradução da página {page_id!r} ausente ou alterada; execute refresh/resume"
        )
    return data


def _rendered(project: Path, entry: Mapping[str, Any]) -> dict[str, Any]:
    """Texto desenhado por unidade, do ``render.json`` íntegro (ou vazio)."""
    record = entry.get("render") or {}
    rel = record.get("render_file")
    if not isinstance(rel, str):
        return {}
    from mcp_translate_img.render.document import real_relative_path
    from mcp_translate_img.render.integrity import _read_once

    path = real_relative_path(project, rel)
    read = None if path is None else _read_once(path)
    if read is None or read[1] != record.get("render_sha256"):
        return {}
    try:
        doc = json.loads(read[0].decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {}
    return {str(u.get("unit_id")): u for u in doc.get("units") or [] if isinstance(u, dict)}


def _visual(project: Path) -> dict[str, Any]:
    from mcp_translate_img.render.review import VISUAL_REVIEW_FILE, load_visual_review

    return load_visual_review(project / VISUAL_REVIEW_FILE)


def _is_orphan(raw: Mapping[str, Any], unit: Mapping[str, Any]) -> bool:
    """Correção feita para outra leitura do OCR (não vale até ser religada)."""
    expected = raw.get("expected_source")
    return (
        expected is not None and str(expected).strip() != str(unit.get("source_text") or "").strip()
    )


def _unit_view(
    unit: Mapping[str, Any],
    review: ReviewFile,
    visual_page: Mapping[str, Any],
    rendered: Mapping[str, Any],
    page_applied: bool,
) -> dict[str, Any]:
    uid = str(unit.get("id"))
    raw = review.units.get(uid) or {}
    vis = (visual_page.get("units") or {}).get(uid) or {}
    drawn = rendered.get(uid) or {}
    effective = unit.get("final_translation") or unit.get("styled_translation")
    return {
        "id": uid,
        "page_id": uid.split("/")[0],
        "revision": int(raw.get("revision", 0)),
        # Fase 6: caixa da unidade na imagem (x, y, width, height), para selecionar.
        "bbox": dict(unit["bbox"]) if isinstance(unit.get("bbox"), Mapping) else None,
        "layers": {
            "ocr_raw": unit.get("source_text"),
            "ocr_corrected": raw.get("source_text"),
            "machine": unit.get("raw_translation"),
            "machine_styled": unit.get("styled_translation"),
            "reviewed": raw.get("final_translation"),
            "effective": effective,
            "rendered": drawn.get("text") if drawn.get("state") in ("rendered", "review") else None,
        },
        "status": unit.get("status"),
        # Correção feita para outra leitura do OCR: não vale até ser religada.
        "orphan": _is_orphan(raw, unit),
        "source_language": unit.get("source_language"),
        "origin": unit.get("origin"),
        "needs_review": bool(unit.get("needs_review")),
        "review_reasons": list(unit.get("review_reasons") or []),
        "linguistic_checks": list(unit.get("linguistic_checks") or []),
        "source_suspect": bool(unit.get("source_suspect")),
        "linguistic_approved": unit.get("status") == "approved",
        # 004-B §6.1: a tradução corresponde à origem atual? A aprovação ainda vale?
        "translation_state": translation_state(raw, unit),
        "approval_state": approval_state(raw, unit),
        "retranslate_requested": bool(raw.get("retranslate")),
        # Decisão manual "não traduzir" (preservação intencional aprovada pelo usuário).
        "preserve": raw.get("preserve"),
        "text_class": raw.get("text_class"),
        "engine_requested": raw.get("engine"),
        "visual": {
            "version": vis.get("version"),
            "mark": vis.get("mark"),
            "approved": bool(drawn.get("visual_approved")),
            "render_state": drawn.get("state"),
            "render_reasons": list(drawn.get("reasons") or []),
            # F6-01: os ajustes de aparência gravados (para preencher a janela).
            "fields": {k: v for k, v in vis.items() if k in _VISUAL_FIELDS and k != "mark"},
        },
        # Edições gravadas em review.json ainda não aplicadas (execute refresh).
        "pending_refresh": not page_applied,
    }


def _visual_fields() -> tuple[str, ...]:
    from mcp_translate_img.render.review import EDITABLE_FIELDS

    return EDITABLE_FIELDS


_VISUAL_FIELDS = frozenset(_visual_fields())

#: Arquivos de estado compartilhados entre motor e editor.
_STATE_FILES = ("project.json", REVIEW_FILE, "visual-review.json")
SNAPSHOT_ATTEMPTS = 5


def _fingerprint(project: Path) -> tuple[tuple[int, int] | None, ...]:
    out: list[tuple[int, int] | None] = []
    for name in _STATE_FILES:
        try:
            st = (project / name).stat()
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _consistent(project: Path, read: Callable[[], Any]) -> Any:
    """Leitura sem trava, mas consistente (004-B §6.4).

    Os arquivos são gravados por substituição atômica; se algum deles mudar
    durante a leitura, ela é refeita. Uma edição concorrente nunca produz uma
    visão que mistura manifesto, tradução e revisões de momentos diferentes.
    """
    for _ in range(SNAPSHOT_ATTEMPTS):
        before = _fingerprint(project)
        result = read()
        if _fingerprint(project) == before:
            return result
    raise EditConflictError(
        f"{project}: o projeto mudou durante {SNAPSHOT_ATTEMPTS} leituras seguidas; tente de novo"
    )


def list_pages(project: Path) -> list[dict[str, Any]]:
    return list(_consistent(project, lambda: _list_pages(project)))


def _list_pages(project: Path) -> list[dict[str, Any]]:
    manifest = _manifest(project)
    review = load_review(project / REVIEW_FILE)
    visual_pages = _visual(project).get("pages") or {}
    rows = []
    for pid, entry in sorted(manifest["pages"].items(),
                             key=lambda kv: natural_key(str(kv[1].get("path")))):  # fmt: skip
        record = entry.get("render") or {}
        rows.append({
            "page_id": pid, "path": entry.get("path"), "chapter": entry.get("chapter"),
            "translation_state": entry.get("state"), "units": entry.get("units"),
            "needs_review": entry.get("needs_review"), "render_state": record.get("state"),
            "pending_refresh": entry.get("review_digest") != review.page_digest(pid),
            "done": (visual_pages.get(pid) or {}).get("done"),
        })  # fmt: skip
    for vid, ventry in sorted((manifest.get("virtual") or {}).items()):
        if ventry.get("state") not in ("translated", "needs_review"):
            continue
        record = ventry.get("render") or {}
        rows.append({
            "page_id": vid, "path": ventry.get("path"), "chapter": ventry.get("chapter"),
            "virtual": True, "pages": ventry.get("pages"),
            "translation_state": ventry.get("state"), "units": ventry.get("units"),
            "needs_review": ventry.get("needs_review"), "render_state": record.get("state"),
            "pending_refresh": ventry.get("review_digest") != review.page_digest(vid),
        })  # fmt: skip
    return rows


def list_units(project: Path, page_id: str, *, pending_only: bool = False) -> list[dict[str, Any]]:
    """Unidades da página com todas as camadas de texto. ``pending_only``: só as que
    ainda exigem ação humana (em revisão ou sem aprovação linguística)."""
    return list(_consistent(project, lambda: _list_units(project, page_id, pending_only)))


def _list_units(project: Path, page_id: str, pending_only: bool) -> list[dict[str, Any]]:
    manifest = _manifest(project)
    data = _translation(project, manifest, page_id)
    review = load_review(project / REVIEW_FILE)
    visual_page = (_visual(project).get("pages") or {}).get(page_id) or {}
    entry = _entry(manifest, page_id)
    rendered = _rendered(project, entry)
    applied = entry.get("review_digest") == review.page_digest(page_id)
    views = [_unit_view(u, review, visual_page, rendered, applied)
             for u in data["units"] if isinstance(u, dict)]  # fmt: skip
    if pending_only:
        views = [v for v in views if v["status"] != "skipped"
                 and (v["needs_review"] or not v["linguistic_approved"])]  # fmt: skip
    return views


def get_unit(project: Path, unit_id: str) -> dict[str, Any]:
    def read() -> dict[str, Any]:
        for view in _list_units(project, unit_id.split("/")[0], False):
            if view["id"] == unit_id:
                view["history"] = history(project, unit_id)
                return view
        raise InputValidationError(f"unidade {unit_id!r} não encontrada")

    return dict(_consistent(project, read))


def history(project: Path, unit_id: str) -> list[dict[str, Any]]:
    """Versões anteriores das correções linguísticas (mais antiga primeiro)."""
    raw = load_review(project / REVIEW_FILE).units.get(unit_id) or {}
    return [dict(h) for h in raw.get("history") or []]


def search(
    project: Path, needle: str, *, layer: str = "effective", case_sensitive: bool = False
) -> list[dict[str, Any]]:
    """Busca em uma camada de texto de todas as páginas traduzidas.

    ``layer="current"`` é o que o revisor vê: a revisada, se houver, senão a
    efetiva (a revisada só vira efetiva quando a página é aplicada).
    """
    out = []
    key = needle if case_sensitive else needle.casefold()
    for page in list_pages(project):
        try:
            units = list_units(project, page["page_id"])
        except InputValidationError:
            continue
        for view in units:
            layers = view["layers"]
            if layer == "current":
                text = layers.get("reviewed") or layers.get("effective") or ""
            else:
                text = layers.get(layer) or ""
            if key in (text if case_sensitive else text.casefold()):
                out.append({"id": view["id"], "revision": view["revision"], "text": text})
    return out


# ------------------------------------------------------------ edição linguística


def _edit(
    project: Path,
    unit_id: str,
    expected_revision: int,
    action: str,
    change: Callable[[dict[str, Any], dict[str, Any]], None],
) -> dict[str, Any]:
    """Lê, confere a revisão, altera e grava ``review.json`` sob a trava."""
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        manifest = _manifest(project)
        page_id = unit_id.split("/")[0]
        data = _translation(project, manifest, page_id)
        unit = next((u for u in data["units"] if u.get("id") == unit_id), None)
        if unit is None:
            raise InputValidationError(f"unidade {unit_id!r} não encontrada")
        review = load_review(project / REVIEW_FILE)
        current_rev = unit_revision(review, unit_id)
        if current_rev != expected_revision:
            raise EditConflictError(
                f"{unit_id}: revisão atual {current_rev}, esperada {expected_revision}; "
                "outra edição chegou antes. Recarregue a unidade; nada foi gravado"
            )
        before = review.units.get(unit_id)
        snapshot = json.loads(json.dumps(before)) if before is not None else None
        current = dict(content_of(before))
        current.setdefault("expected_source", unit.get("source_text"))
        change(current, unit)
        current = {k: v for k, v in current.items() if v is not None}
        meta = {k: v for k, v in (before or {}).items() if k in EDIT_METADATA}
        merged = {**meta, **current}
        _check_unit(unit_id, merged)
        review.units[unit_id] = merged
        stamped = stamp_unit(review, unit_id, snapshot, action)
        save_review(project / REVIEW_FILE, review)
        return {"id": unit_id, "revision": int((stamped or {}).get("revision", 0)),
                "action": action, "pending_refresh": True}  # fmt: skip


def edit_source(
    project: Path,
    unit_id: str,
    text: str,
    *,
    expected_revision: int,
    language: str | None = None,
) -> dict[str, Any]:
    """Corrige o texto de origem (o OCR bruto continua intacto no arquivo de análise).

    A aprovação linguística é retirada. Se havia tradução revisada, ela é mantida
    mas volta para revisão, porque a origem mudou.
    """

    def change(cur: dict[str, Any], unit: Mapping[str, Any]) -> None:
        previous = effective_source(cur, unit)
        if cur.get("final_translation"):
            # A tradução revisada foi escrita para a origem anterior.
            cur.setdefault("translation_source", previous)
        if text.strip() == str(unit.get("source_text") or "").strip():
            cur.pop("source_text", None)  # voltou ao OCR: sem correção
        else:
            cur["source_text"] = text
        if language is not None:
            cur["source_language"] = language
        cur.pop("approved", None)
        cur.pop("approved_basis", None)
        cur.pop("retranslate", None)
        if cur.get("final_translation"):
            # Fica obsoleta (translation_source != origem nova) até ser reescrita.
            cur["needs_review"] = True

    return _edit(project, unit_id, expected_revision, "edit_source", change)


def edit_translation(
    project: Path, unit_id: str, text: str, *, expected_revision: int, approve: bool = False
) -> dict[str, Any]:
    """Grava a tradução revisada. A automática continua guardada à parte."""
    if not text.strip():
        raise InputValidationError("tradução vazia: use clear_translation ou marque a unidade")

    def change(cur: dict[str, Any], unit: Mapping[str, Any]) -> None:
        record_translation(cur, unit, text, approve=approve)

    return _edit(project, unit_id, expected_revision, "edit_translation", change)


def clear_translation(project: Path, unit_id: str, *, expected_revision: int) -> dict[str, Any]:
    """Remove a tradução revisada: volta a valer a automática (em revisão)."""

    def change(cur: dict[str, Any], _unit: Mapping[str, Any]) -> None:
        for key in ("final_translation", "translation_source", "approved", "approved_basis"):
            cur.pop(key, None)

    return _edit(project, unit_id, expected_revision, "clear_translation", change)


def reattach(project: Path, unit_id: str, *, expected_revision: int) -> dict[str, Any]:
    """Religa uma correção órfã à leitura atual do OCR (decisão da pessoa).

    Uma releitura do OCR muda o texto bruto e a correção (origem e tradução da
    pessoa) deixa de valer. Religar diz: "a minha correção continua certa para
    esta região". A aprovação linguística é mantida como estava.
    """

    def change(cur: dict[str, Any], unit: Mapping[str, Any]) -> None:
        cur["expected_source"] = unit.get("source_text")

    return _edit(project, unit_id, expected_revision, "reattach", change)


def approve(project: Path, unit_id: str, *, expected_revision: int) -> dict[str, Any]:
    """Aprovação linguística do texto atual (revisado ou, se não houver, o automático).

    Não aprova o visual nem autoriza máscara insegura.
    """

    def change(cur: dict[str, Any], unit: Mapping[str, Any]) -> None:
        if unit.get("source_suspect") and not cur.get("source_text"):
            # Decisão do proprietário (2026-12-26): quem aprova olhou a imagem. A
            # aprovação confirma a leitura do OCR como texto de origem (fica no
            # histórico como origem revisada); não é preciso reescrevê-la.
            cur["source_text"] = str(unit.get("source_text") or "")
        try:
            approve_current(cur, unit, unit_id)
        except TranslationInputError as exc:
            raise InputValidationError(str(exc)) from exc

    return _edit(project, unit_id, expected_revision, "approve", change)


def unapprove(project: Path, unit_id: str, *, expected_revision: int) -> dict[str, Any]:
    def change(cur: dict[str, Any], _unit: Mapping[str, Any]) -> None:
        cur.pop("approved", None)
        cur.pop("approved_basis", None)

    return _edit(project, unit_id, expected_revision, "unapprove", change)


def request_retranslation(
    project: Path, unit_id: str, *, expected_revision: int, engine: str | None = None
) -> dict[str, Any]:
    """Pede nova tradução automática da unidade (a revisada fica no histórico).

    ``engine`` (004-D §17, L65): ``fast`` (só o motor rápido) ou ``contextual`` (o
    modelo local revisa esta unidade mesmo sem problema detectado; exige o projeto em
    ``hybrid`` ou ``cascade``). ``None`` mantém a escolha anterior, se houver.
    """
    from mcp_translate_img.translation.review import UNIT_ENGINES

    if engine is not None and engine not in UNIT_ENGINES:
        raise InputValidationError(f"motor inválido {engine!r}: use {', '.join(UNIT_ENGINES)}")

    def change(cur: dict[str, Any], _unit: Mapping[str, Any]) -> None:
        cur.update(retranslate=True)
        if engine is not None:
            cur["engine"] = engine
        for key in ("approved", "approved_basis", "final_translation", "translation_source"):
            cur.pop(key, None)

    return _edit(project, unit_id, expected_revision, "retranslate", change)


def restore(
    project: Path, unit_id: str, revision: int, *, expected_revision: int
) -> dict[str, Any]:
    """Volta o conteúdo de uma versão anterior (cria uma versão nova; nada se perde)."""
    versions = {int(h.get("revision", -1)): h for h in history(project, unit_id)}
    if revision not in versions:
        raise InputValidationError(f"{unit_id}: versão {revision} não está no histórico")
    state = dict(versions[revision]["state"])

    def change(cur: dict[str, Any], _unit: Mapping[str, Any]) -> None:
        cur.clear()
        cur.update(state)

    return _edit(project, unit_id, expected_revision, f"restore:{revision}", change)


def _bulk(
    project: Path, targets: Iterable[tuple[str, int]], action: Callable[..., dict[str, Any]]
) -> dict[str, Any]:
    """Aplica ``action`` unidade a unidade, cada uma com a revisão que foi lida.

    Nunca aborta no meio sem relatório: o resultado lista o que foi feito
    (``done``), o que foi pulado e por quê (``skipped``) e as unidades que outra
    edição alterou antes (``conflicts``, nada gravado nelas). ``partial`` indica
    que nem todas as unidades pedidas foram alteradas (004-B §6.4).
    """
    done: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    total = 0
    for uid, revision in targets:
        total += 1
        try:
            done.append(action(project, uid, expected_revision=revision))
        except EditConflictError as exc:
            conflicts.append({"id": uid, "reason": str(exc)})
        except InputValidationError as exc:
            skipped.append({"id": uid, "reason": str(exc)})
    return {"done": done, "skipped": skipped, "conflicts": conflicts,
            "requested": total, "partial": len(done) != total}  # fmt: skip


def replace_text(
    project: Path,
    needle: str,
    replacement: str,
    *,
    ids: Iterable[str] | None = None,
    case_sensitive: bool = False,
) -> dict[str, Any]:
    """Buscar e substituir (E13) na tradução de todas as páginas.

    Cada troca é uma edição comum (``edit_translation``), com histórico e na
    revisão em que a unidade foi lida; a aprovação da unidade é retirada, porque
    o texto mudou. ``ids`` limita às ocorrências que o revisor confirmou.
    """
    if not needle:
        raise InputValidationError("informe o texto a buscar")
    pattern = re.compile(re.escape(needle), 0 if case_sensitive else re.IGNORECASE)
    wanted = None if ids is None else set(ids)
    hits = [h for h in search(project, needle, layer="current", case_sensitive=case_sensitive)
            if wanted is None or h["id"] in wanted]  # fmt: skip
    new_text = {h["id"]: pattern.sub(lambda _m: replacement, h["text"]) for h in hits}

    def action(project: Path, uid: str, *, expected_revision: int) -> dict[str, Any]:
        return edit_translation(project, uid, new_text[uid], expected_revision=expected_revision)

    return _bulk(project, [(h["id"], h["revision"]) for h in hits], action)


def approve_page(project: Path, page_id: str) -> dict[str, Any]:
    """Aprovação coletiva: aprova cada unidade traduzível da página como está.

    Cada unidade é aprovada na revisão em que foi lida; se outra edição chegar
    antes, a unidade entra em ``conflicts`` e não é aprovada. Unidades sem
    tradução, com tradução obsoleta ou com origem suspeita são puladas, com o motivo.
    """
    targets = [(v["id"], v["revision"]) for v in list_units(project, page_id)
               if v["status"] not in ("skipped",) and not v["linguistic_approved"]]  # fmt: skip
    return _bulk(project, targets, approve)


def approve_chapter(project: Path, chapter: str) -> dict[str, Any]:
    result: dict[str, Any] = {"done": [], "skipped": [], "conflicts": [], "requested": 0}
    for page in list_pages(project):
        if fnmatch.fnmatchcase(str(page["chapter"]), chapter):
            part = approve_page(project, page["page_id"])
            for key in ("done", "skipped", "conflicts"):
                result[key] += part[key]
            result["requested"] += part["requested"]
    result["partial"] = len(result["done"]) != result["requested"]
    return result


# ---------------------------------------------------------------- edição visual


def _visual_edit(
    project: Path,
    unit_id: str,
    changes: Mapping[str, Any],
    expected_version: int | None,
) -> dict[str, Any]:
    from mcp_translate_img.render import review as vr
    from mcp_translate_img.render.document import write_file
    from mcp_translate_img.render.page import unit_text

    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        manifest = _manifest(project)
        page_id = unit_id.split("/")[0]
        data = _translation(project, manifest, page_id)
        unit = next((u for u in data["units"] if u.get("id") == unit_id), None)
        if unit is None:
            raise InputValidationError(f"unidade {unit_id!r} não encontrada")
        text = unit_text(unit) or ""
        lines = changes.get("lines")
        if isinstance(lines, str) and " ".join(lines.split()) != " ".join(text.split()):
            raise InputValidationError(
                "'lines' só muda as quebras de linha; as palavras diferem da tradução atual. "
                "Para mudar o texto use edit_translation (vai para revisão linguística)"
            )
        review = _visual(project)
        page = (review.get("pages") or {}).get(page_id) or {}
        current = int(((page.get("units") or {}).get(unit_id) or {}).get("version", 0) or 0)
        if expected_version is not None and current != expected_version:
            raise EditConflictError(
                f"{unit_id}: versão visual atual {current}, esperada {expected_version}; "
                "nada foi gravado"
            )
        entry = _entry(manifest, page_id)
        result = vr.set_override(review, page_id, str(entry["sha256"]), unit_id,
                                 vr.unit_basis(unit, text), dict(changes),
                                 geometry=vr.geometry_basis(unit))  # fmt: skip
        payload = (json.dumps(review, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        write_file(project, vr.VISUAL_REVIEW_FILE, payload)
        return {"id": unit_id, "version": result["version"], "pending_render": True}


def set_visual(
    project: Path, unit_id: str, changes: Mapping[str, Any], *, expected_version: int
) -> dict[str, Any]:
    """Fonte, tamanho, cor, posição, quebras, máscaras etc. (só aparência).

    Valem na próxima renderização da página. ``lines`` não pode mudar palavras.
    """
    if "mark" in changes and changes["mark"] == "approved":
        raise InputValidationError("use approve_visual para a aprovação visual")
    return _visual_edit(project, unit_id, changes, expected_version)


def approve_visual(project: Path, unit_id: str, *, expected_version: int) -> dict[str, Any]:
    """Aprovação visual: não aprova o conteúdo; a tradução continua com seu estado."""
    return _visual_edit(project, unit_id, {"mark": "approved"}, expected_version)


def unapprove_visual(project: Path, unit_id: str, *, expected_version: int) -> dict[str, Any]:
    return _visual_edit(project, unit_id, {"mark": None}, expected_version)


# ------------------------------------------- alternativas, classe e estrutura (004-C §25)


def _analysis(project: Path, manifest: Mapping[str, Any], page_id: str) -> dict[str, Any]:
    """Análise íntegra da página (real ou virtual): mesmo digest do manifesto."""
    entry = _entry(manifest, page_id)
    if _is_virtual(manifest, page_id):
        from mcp_translate_img.translation.virtual_project import virtual_rel

        path: Path | None = project / f"{virtual_rel(str(entry['path']))}.analysis.json"
    else:
        path = pj.page_file(project, entry, ".analysis.json")
    data = None if path is None else pj._read_json(path)
    if (
        data is None
        or not isinstance(data.get("images"), list)
        or entry.get("analysis_sha256") != pj._digest(data["images"])
    ):
        raise InputValidationError(f"análise da página {page_id!r} ausente ou alterada")
    return data


def _ocr_options(analysis: Mapping[str, Any], unit: Mapping[str, Any]) -> list[dict[str, Any]]:
    image = (analysis.get("images") or [{}])[0]
    second = image.get("ocr_second_pass") or {}
    targets = {str(t.get("region_id")): t for t in second.get("targets") or []}
    out = []
    for region in unit.get("regions") or []:
        rid = str(region.get("id"))
        current = str(region.get("text") or "")
        options: list[dict[str, Any]] = [{"origin": "current", "text": current,
                                          "confidence": region.get("confidence")}]  # fmt: skip
        target = targets.get(rid) or {}
        first = target.get("first_pass") or {}
        candidates = [("first_pass", first)] if first else []
        candidates += [(str(a.get("strategy")), a) for a in target.get("attempts") or []]
        for origin, item in candidates:
            text = str(item.get("text") or "").strip()
            if text and all(text != o["text"] for o in options):
                options.append({"origin": origin, "text": text,
                                "confidence": item.get("confidence")})  # fmt: skip
        out.append({"region_id": rid, "options": options})
    return out


def _translation_options(unit: Mapping[str, Any], raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    options: list[dict[str, Any]] = []
    machine = unit.get("styled_translation")
    alts = unit.get("alternatives") or []
    replaced = [a.get("replaced_by") for a in alts if a.get("replaced_by")]
    adopted = replaced or [a for a in alts if a.get("engine") == "motor rápido"]
    if machine:
        engine = (replaced[-1] if replaced else "contextual") if adopted else "automático"
        options.append({"origin": "machine", "engine": engine, "text": machine})
    for alt in unit.get("alternatives") or []:
        text = alt.get("text")
        if text and all(text != o["text"] for o in options):
            options.append({
                "origin": "alternative", "engine": alt.get("engine"), "text": text,
                "decision": alt.get("reason"), "checks": alt.get("checks"),
            })  # fmt: skip
    reviewed = raw.get("final_translation")
    if reviewed and all(reviewed != o["text"] for o in options):
        options.append({"origin": "reviewed", "engine": "pessoa", "text": reviewed})
    return options


def alternatives(project: Path, unit_id: str) -> dict[str, Any]:
    """Alternativas de OCR (por região) e de tradução (por motor) de uma unidade.

    OCR: a leitura atual, a da primeira passagem e as tentativas da segunda
    passagem (``ocr_second_pass``). Tradução: a automática, as alternativas
    registradas pelo motor híbrido (com a decisão) e a revisada.
    """

    def read() -> dict[str, Any]:
        manifest = _manifest(project)
        page_id = unit_id.split("/")[0]
        data = _translation(project, manifest, page_id)
        unit = next((u for u in data["units"] if u.get("id") == unit_id), None)
        if unit is None:
            raise InputValidationError(f"unidade {unit_id!r} não encontrada")
        review = load_review(project / REVIEW_FILE)
        raw = review.units.get(unit_id) or {}
        analysis = _analysis(project, manifest, page_id)
        return {
            "id": unit_id,
            "revision": unit_revision(review, unit_id),
            "ocr": _ocr_options(analysis, unit),
            "translation": _translation_options(unit, raw),
        }

    return dict(_consistent(project, read))


def select_ocr_alternative(
    project: Path, unit_id: str, region_id: str, index: int, *, expected_revision: int
) -> dict[str, Any]:
    """Usa outra leitura de OCR para uma região (vira correção de origem).

    A troca só é feita se a leitura atual da região aparece exatamente uma vez no
    texto da unidade; caso contrário, use ``edit_source`` com o texto completo.
    """
    found = alternatives(project, unit_id)
    region = next((r for r in found["ocr"] if r["region_id"] == region_id), None)
    if region is None or not 0 <= index < len(region["options"]):
        raise InputValidationError(f"{unit_id}: alternativa de OCR inexistente")
    current, chosen = region["options"][0]["text"], region["options"][index]["text"]
    unit = get_unit(project, unit_id)
    source = unit["layers"]["ocr_corrected"] or unit["layers"]["ocr_raw"] or ""
    if not current or source.count(current) != 1:
        raise InputValidationError(
            f"{unit_id}: a leitura da região não aparece uma única vez no texto; "
            "use edit_source com o texto completo"
        )
    return edit_source(
        project, unit_id, source.replace(current, chosen), expected_revision=expected_revision
    )


def select_translation_alternative(
    project: Path, unit_id: str, index: int, *, expected_revision: int, approve: bool = False
) -> dict[str, Any]:
    """Escolhe uma tradução alternativa (de outro motor): passa a ser a revisada."""
    options = alternatives(project, unit_id)["translation"]
    if not 0 <= index < len(options):
        raise InputValidationError(f"{unit_id}: alternativa de tradução inexistente")
    return edit_translation(project, unit_id, str(options[index]["text"]),
                            expected_revision=expected_revision, approve=approve)  # fmt: skip


def set_classification(
    project: Path,
    unit_id: str,
    *,
    expected_revision: int,
    text_class: str | None = None,
    preserve: bool | None = None,
) -> dict[str, Any]:
    """Classe textual manual e preservação intencional aprovada pelo usuário (§5/§6).

    ``None`` remove a decisão manual (volta a valer a classificação automática).
    Muda só a tradução e a renderização desta página.
    """

    def change(cur: dict[str, Any], _unit: Mapping[str, Any]) -> None:
        cur["text_class"] = text_class
        cur["preserve"] = preserve

    return _edit(project, unit_id, expected_revision, "set_classification", change)


def page_structure(project: Path, page_id: str) -> dict[str, Any]:
    """Correções estruturais da página (uniões, divisões, emenda) e seu digest."""

    def read() -> dict[str, Any]:
        _entry(_manifest(project), page_id)
        review = load_review(project / REVIEW_FILE)
        page = review.pages.get(page_id) or {}
        return {"page_id": page_id, "structure": dict(page),
                "digest": review.page_digest(page_id)}  # fmt: skip

    return dict(_consistent(project, read))


def set_page_structure(
    project: Path,
    page_id: str,
    *,
    expected_digest: str,
    merge: Sequence[Sequence[str]] | None = None,
    split: Mapping[str, Sequence[Sequence[str]]] | None = None,
    seam_below: str | None = None,
) -> dict[str, Any]:
    """Une ou separa unidades (grupos do OCR) e decide a emenda com a próxima imagem.

    ``None`` mantém o valor atual; lista ou mapa vazio, ou ``"auto"`` na emenda,
    remove a correção. Só esta página (e, na emenda, o par virtual) é refeita; as
    aprovações de unidades que não mudam continuam valendo, porque estão
    vinculadas ao conteúdo.
    """
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        _entry(_manifest(project), page_id)
        review = load_review(project / REVIEW_FILE)
        if review.page_digest(page_id) != expected_digest:
            raise EditConflictError(
                f"{page_id}: a estrutura da página mudou; recarregue. Nada foi gravado"
            )
        page = dict(review.pages.get(page_id) or {})
        if merge is not None:
            page["merge"] = [list(g) for g in merge]
        if split is not None:
            page["split"] = {k: [list(p) for p in v] for k, v in split.items()}
        if seam_below is not None:
            page["seam_below"] = seam_below
        page = {k: v for k, v in page.items()
                if v not in ([], {}, None) and not (k == "seam_below" and v == "auto")}  # fmt: skip
        try:
            from mcp_translate_img.translation.review import _check_page

            checked = _check_page(page_id, page)
        except TranslationInputError as exc:
            raise InputValidationError(str(exc)) from exc
        if checked:
            review.pages[page_id] = checked
        else:
            review.pages.pop(page_id, None)
        save_review(project / REVIEW_FILE, review)
        return {"page_id": page_id, "digest": review.page_digest(page_id),
                "pending_refresh": True}  # fmt: skip


# ---------------------------------------------- página concluída pela pessoa (F6)


def set_page_done(project: Path, page_id: str, done: bool) -> dict[str, Any]:
    """Marca (ou desmarca) a página como concluída pela pessoa.

    É só uma marcação de acompanhamento: não aprova balões nem muda a imagem.
    """
    import datetime as _dt

    from mcp_translate_img.render import review as vr
    from mcp_translate_img.render.document import write_file

    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        entry = _entry(_manifest(project), page_id)
        review = _visual(project)
        page = review["pages"].setdefault(
            page_id, {"image_sha256": str(entry["sha256"]), "units": {}}
        )
        when = _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds") if done else None
        if when:
            page["done"] = when
        else:
            page.pop("done", None)
        payload = (json.dumps(review, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        write_file(project, vr.VISUAL_REVIEW_FILE, payload)
        return {"page_id": page_id, "done": when}


# ------------------------------------------------- cortes da imagem final (F6)


def page_cuts(project: Path, page_id: str) -> list[list[int]]:
    """Faixas horizontais cortadas da imagem traduzida desta página."""
    from mcp_translate_img.render import review as vr

    entry = _entry(_manifest(project), page_id)
    return [[a, b] for a, b in vr.page_cuts(_visual(project), page_id, str(entry["sha256"]))]


def set_page_cuts(project: Path, page_id: str, cuts: Sequence[Sequence[int]]) -> dict[str, Any]:
    """Grava as faixas cortadas (largura inteira) da imagem traduzida. Lista vazia limpa.

    O original nunca muda; a verificação de pixels roda na página inteira, antes do
    corte. Vale na próxima renderização da página.
    """
    from mcp_translate_img.render import review as vr
    from mcp_translate_img.render.document import write_file

    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        manifest = _manifest(project)
        entry = _entry(manifest, page_id)
        size = _translation(project, manifest, page_id).get("page") or {}
        height = int(size.get("height") or 0)
        if height <= 0:
            raise InputValidationError("altura da página desconhecida")
        review = _visual(project)
        try:
            bands = vr.set_cuts(review, page_id, str(entry["sha256"]),
                                [list(c) for c in cuts], height)  # fmt: skip
        except vr.VisualReviewError as exc:
            raise InputValidationError(str(exc)) from exc
        payload = (json.dumps(review, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        write_file(project, vr.VISUAL_REVIEW_FILE, payload)
        return {"page_id": page_id, "cuts": [[a, b] for a, b in bands], "height": height}


_PROVIDERS: dict[str, Any] = {}


def _provider(name: str) -> Any:
    """Provedor local de inpainting (carregado uma vez; nada é baixado)."""
    if name in ("", "none"):
        return None
    if name not in _PROVIDERS:
        from mcp_translate_img.render.inpaint_models import load_provider

        _PROVIDERS[name] = load_provider(name, None)
    return _PROVIDERS[name]


def _strokes_view(strokes: Sequence[Any]) -> list[dict[str, Any]]:
    return [{"radius": s.radius, "points": [list(p) for p in s.points]} for s in strokes]


def page_redraw(project: Path, page_id: str) -> list[dict[str, Any]]:
    """Traços do "Redesenhar" desta página (pixels da imagem original)."""
    from mcp_translate_img.render import review as vr

    entry = _entry(_manifest(project), page_id)
    return _strokes_view(vr.page_redraw(_visual(project), page_id, str(entry["sha256"])))


def set_page_redraw(project: Path, page_id: str, strokes: Sequence[Any]) -> dict[str, Any]:
    """Grava os traços do "Redesenhar" (lista vazia desfaz). O original nunca muda;
    vale na próxima renderização da página, que reconstrói o fundo só ali."""
    from mcp_translate_img.render import review as vr
    from mcp_translate_img.render.document import write_file

    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        manifest = _manifest(project)
        entry = _entry(manifest, page_id)
        size = _translation(project, manifest, page_id).get("page") or {}
        width, height = int(size.get("width") or 0), int(size.get("height") or 0)
        review = _visual(project)
        try:
            parsed = vr.set_redraw(review, page_id, str(entry["sha256"]), list(strokes))
        except vr.VisualReviewError as exc:
            raise InputValidationError(str(exc)) from exc
        if width > 0 and height > 0:
            for stroke in parsed:
                if any(x > width or y > height for x, y in stroke.points):
                    raise InputValidationError("traço fora da imagem")
        payload = (json.dumps(review, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        write_file(project, vr.VISUAL_REVIEW_FILE, payload)
        return {"page_id": page_id, "redraw": _strokes_view(parsed)}


# ----------------------------------------------------- balões criados à mão (F6)


def add_unit(
    project: Path,
    page_id: str,
    bbox: Mapping[str, Any],
    text: str,
    *,
    expected_digest: str,
    translation: str | None = None,
) -> dict[str, Any]:
    """Cria um balão numa área marcada pelo usuário.

    ``text`` é o texto de origem (lido pelo OCR da área ou escrito pelo usuário).
    ``translation``, se houver, é gravada como tradução revisada (não aprovada).
    Vale na próxima aplicação da página; a imagem original não muda.
    """
    from mcp_translate_img.translation.review import ADDED_ID, _check_page

    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        manifest = _manifest(project)
        _entry(manifest, page_id)
        size = _translation(project, manifest, page_id).get("page") or {}
        box = {k: int(bbox[k]) for k in ("x", "y", "width", "height")}
        width, height = int(size.get("width") or 0), int(size.get("height") or 0)
        if width and height and (box["x"] + box["width"] > width
                                 or box["y"] + box["height"] > height):  # fmt: skip
            raise InputValidationError("a área marcada sai da imagem")
        review = load_review(project / REVIEW_FILE)
        if review.page_digest(page_id) != expected_digest:
            raise EditConflictError(
                f"{page_id}: a estrutura da página mudou; recarregue. Nada foi gravado"
            )
        page = dict(review.pages.get(page_id) or {})
        added = [dict(a) for a in page.get("add", [])]
        used = [int(str(a["id"])[1:]) for a in added if ADDED_ID.fullmatch(str(a["id"]))]
        mid = f"m{(max(used) + 1) if used else 1:03d}"
        source = " ".join(text.split())
        added.append({"id": mid, "bbox": box, "text": source})
        page["add"] = added
        try:
            review.pages[page_id] = _check_page(page_id, page)
        except TranslationInputError as exc:
            raise InputValidationError(str(exc)) from exc
        uid = f"{page_id}/{mid}"
        if translation is not None and translation.strip():
            cur: dict[str, Any] = {"expected_source": source}
            record_translation(cur, {"source_text": source}, translation.strip(), approve=False)
            review.units[uid] = cur
            stamp_unit(review, uid, None, "add_unit")
        save_review(project / REVIEW_FILE, review)
        return {"unit_id": uid, "digest": review.page_digest(page_id), "pending_refresh": True}


def remove_added_unit(project: Path, unit_id: str, *, expected_digest: str) -> dict[str, Any]:
    """Remove um balão criado à mão (só esses; os do OCR usam "excluir")."""
    from mcp_translate_img.translation.review import _check_page

    page_id, _, mid = unit_id.partition("/")
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        review = load_review(project / REVIEW_FILE)
        if review.page_digest(page_id) != expected_digest:
            raise EditConflictError(
                f"{page_id}: a estrutura da página mudou; recarregue. Nada foi gravado"
            )
        page = dict(review.pages.get(page_id) or {})
        added = [a for a in page.get("add", []) if a.get("id") != mid]
        if len(added) == len(page.get("add", [])):
            raise InputValidationError(f"{unit_id} não é um balão criado à mão")
        page["add"] = added
        page = {k: v for k, v in page.items() if v not in ([], {}, None)}
        if page:
            review.pages[page_id] = _check_page(page_id, page)
        else:
            review.pages.pop(page_id, None)
        review.units.pop(unit_id, None)
        save_review(project / REVIEW_FILE, review)
        return {"unit_id": unit_id, "digest": review.page_digest(page_id), "pending_refresh": True}


# ----------------------------------------------------------- prévia e aplicação


def preview_page(
    project: Path,
    page_id: str,
    *,
    source: Path | None = None,
    translations: Mapping[str, str] | None = None,
    visual_changes: Mapping[str, Mapping[str, Any]] | None = None,
    profile: str | None = None,
    inpainting: str = "none",
) -> dict[str, Any]:
    """Renderiza a página em memória com edições ainda não gravadas. Nada é gravado.

    ``translations``: ``{unit_id: texto}`` a experimentar. ``visual_changes``:
    ``{unit_id: {campo: valor}}``. Devolve o PNG (bytes) e o estado das unidades.
    A verificação de pixels fora das máscaras vale também na prévia.
    """
    from mcp_translate_img.render import review as vr
    from mcp_translate_img.render.api import make_options
    from mcp_translate_img.render.document import translation_pages
    from mcp_translate_img.render.fonts import FontManager
    from mcp_translate_img.render.page import render_page, unit_text
    from mcp_translate_img.render.profile import profile_for
    from mcp_translate_img.render.raster import load_raster

    manifest = _manifest(project)
    if _is_virtual(manifest, page_id):
        raise InputValidationError("prévia de união virtual: renderize as duas imagens do par")
    data = json.loads(json.dumps(_translation(project, manifest, page_id)))
    entry = manifest["pages"][page_id]
    for unit in data["units"]:
        new = (translations or {}).get(unit.get("id"))
        if new is not None:
            unit.update(final_translation=new, status="reviewed", origin="manual",
                        needs_review=False)  # fmt: skip
    review = _visual(project)
    for uid, changes in (visual_changes or {}).items():
        unit = next((u for u in data["units"] if u.get("id") == uid), None)
        if unit is None:
            raise InputValidationError(f"unidade {uid!r} não encontrada")
        text = unit_text(unit) or ""
        vr.set_override(review, page_id, str(entry["sha256"]), uid, vr.unit_basis(unit, text),
                        dict(changes), geometry=vr.geometry_basis(unit))  # fmt: skip
    base = source or pj.input_hint(project)
    if base is None:
        raise InputValidationError("informe source: local da obra original")
    from mcp_translate_img.config import AppConfig
    from mcp_translate_img.ingestion.ingest import ingest
    from mcp_translate_img.render.project import _analysis_regions

    regions = _analysis_regions(project, entry)
    if regions is None:
        raise InputValidationError(f"análise da página {page_id!r} ausente ou alterada")
    with ingest(Path(base), AppConfig()) as batch:
        item = next((i for i in batch.images if i.name == entry["path"]), None)
        if item is None or item.sha256 != entry.get("sha256"):
            raise InputValidationError(f"original de {entry['path']!r} ausente ou diferente")
        raster = load_raster(item.path, expected_sha256=item.sha256)
    style = (manifest.get("settings") or {}).get("style_id")
    options = make_options(profile=profile or profile_for(None, style if isinstance(style, str)
                                                          else None),
                           include_unreviewed=True,
                           inpainting=_provider(inpainting))  # fmt: skip
    spec = translation_pages(data)[0]
    overrides = vr.page_overrides(review, page_id, str(entry["sha256"]))
    result = render_page(raster, spec.units, page_id=page_id, options=options,
                         fonts=FontManager(), overrides=overrides,
                         analysis_regions=regions)  # fmt: skip
    buffer = io.BytesIO()
    from PIL import Image

    Image.fromarray(result.final).save(buffer, format="PNG")
    return {
        "png": buffer.getvalue(),
        "units": [o.to_dict() for o in result.outcomes],
        "changed_outside_authorized": int(result.check.changed_outside),
        "written": False,
    }


def refresh(
    project: Path,
    page_ids: Sequence[str],
    *,
    source: Path | None = None,
    **run_kwargs: Any,
) -> dict[str, Any]:
    """Aplica as edições: reprocessa só as páginas indicadas (retomada segura).

    Traduções automáticas anteriores são reaproveitadas quando a origem não
    mudou; aprovações nunca são sobrescritas pela máquina. Depois, renderize de
    novo as mesmas páginas para atualizar as imagens.
    """
    manifest = _manifest(project)
    paths = []
    for pid in page_ids:
        if _is_virtual(manifest, pid):  # união virtual: as duas imagens do par
            for real in _entry(manifest, pid).get("pages") or []:
                paths.append(str(manifest["pages"][real]["path"]))
            continue
        entry = (manifest.get("pages") or {}).get(pid)
        if entry is None:
            raise InputValidationError(f"página {pid!r} não existe no projeto")
        paths.append(str(entry["path"]))
    base = source or pj.input_hint(project)
    if base is None:
        raise InputValidationError("informe source: local da obra original")
    options = pj.options_from_manifest(manifest, pages=tuple(paths))
    report = pj.run_project(base, project, options, **run_kwargs)
    return report.to_dict()
