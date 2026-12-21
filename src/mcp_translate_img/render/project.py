"""Renderização de obras completas no projeto da Fase 3 (Ordem 004, §17, §18, §22).

Estrutura acrescentada à pasta do projeto (nada da Fase 3 é removido)::

    <projeto>/
      chapters/<caminho original>.png          imagem traduzida (PNG sem perdas)
      pages/<caminho original>.render.json     resultado por página (render.json)
      layers/<caminho>.<camada>.png            camadas/diagnósticos opcionais
      visual-review.json                       correções visuais (nunca apagado)

Cada página do ``project.json`` ganha a entrada ``render``::

    {"key": "...", "state": "rendered|review|preserved|failed|blocked",
     "render_sha256": "...", "output": "chapters/...png", "output_sha256": "...",
     "units": {...}, "seconds": 0.4, "errors": []}

A chave (``render_key``) cobre imagem, análise, tradução, revisão visual,
perfil, fontes (SHA-256), inpainting, limpeza, camadas e versão do motor. Uma
página só é reaproveitada se a chave for igual **e** os arquivos conferirem
(SHA-256 do ``render.json`` no manifesto e de cada arquivo no ``render.json``).

Concorrência: a trava da pasta é adquirida **antes** de ler o manifesto e a
revisão visual. O manifesto é regravado (troca atômica) após cada página.
Falha numa página não apaga o resultado anterior íntegro dela nem afeta as
demais.
"""

from __future__ import annotations

import fnmatch
import json
import logging
import os
import tempfile
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import (
    InputValidationError,
    OutputSafetyError,
    TranslationInputError,
)
from mcp_translate_img.ingestion.ingest import ingest, natural_key
from mcp_translate_img.ingestion.paths import validate_relative_name
from mcp_translate_img.render.api import output_names, render_one
from mcp_translate_img.render.document import (
    read_render,
    render_key,
    translation_pages,
    verify_render,
)
from mcp_translate_img.render.fonts import FontManager
from mcp_translate_img.render.page import RenderOptions
from mcp_translate_img.render.raster import load_raster
from mcp_translate_img.render.review import VISUAL_REVIEW_FILE, load_visual_review
from mcp_translate_img.safe_output import (
    OutputLock,
    path_kind,
    raise_if_blocked,
    recover,
    require_real_dir,
    sha256_of,
)
from mcp_translate_img.translation import project as pj

logger = logging.getLogger(__name__)

RENDER_STATES = ("rendered", "review", "preserved", "failed", "blocked")
CHAPTERS_DIR = "chapters"
EXPORT_FORMATS = ("images", "zip", "cbz")


@dataclass
class RenderProjectReport:
    project: Path
    dry_run: bool
    rendered: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    plan: list[dict[str, Any]] = field(default_factory=list)
    states: dict[str, int] = field(default_factory=dict)
    page_seconds: dict[str, float] = field(default_factory=dict)
    seconds: float = 0.0
    interrupted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "project": str(self.project),
            "dry_run": self.dry_run,
            "rendered": self.rendered,
            "reused": self.reused,
            "failed": self.failed,
            "blocked": self.blocked,
            "skipped": self.skipped,
            "plan": self.plan,
            "states": self.states,
            "page_seconds": {k: round(v, 4) for k, v in self.page_seconds.items()},
            "seconds": round(self.seconds, 3),
            "interrupted": self.interrupted,
        }


def _selected(path: str, chapter: str, pages: Sequence[str], chapters: Sequence[str]) -> bool:
    if chapters and not any(fnmatch.fnmatchcase(chapter, p) for p in chapters):
        return False
    return not pages or any(fnmatch.fnmatchcase(path, p) for p in pages)


def _analysis_regions(root: Path, entry: Mapping[str, Any]) -> dict[str, dict[str, Any]] | None:
    path = pj.page_file(root, dict(entry), ".analysis.json")
    if path is None or path_kind(path) != "file":
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    images = data.get("images") if isinstance(data, dict) else None
    if not isinstance(images, list) or len(images) != 1 or not isinstance(images[0], dict):
        return None
    if pj._digest(images) != entry.get("analysis_sha256"):
        return None  # análise alterada desde a tradução: não confiar
    return {str(r.get("id")): r for r in images[0].get("regions") or [] if isinstance(r, dict)}


def _previous_ok(root: Path, entry: Mapping[str, Any], key: str) -> bool:
    record = entry.get("render") or {}
    rel = record.get("render_file")
    if record.get("key") != key or not isinstance(rel, str):
        return False
    path = root.joinpath(*PurePosixPath(rel).parts)
    if path_kind(path) != "file" or sha256_of(path) != record.get("render_sha256"):
        return False
    doc = read_render(path)
    return doc is not None and doc.get("render_key") == key and not verify_render(root, doc)


def render_project(
    project: Path,
    *,
    options: RenderOptions,
    source: Path | None = None,
    pages: Sequence[str] = (),
    chapters: Sequence[str] = (),
    force: Sequence[str] = (),
    dry_run: bool = False,
    config: AppConfig | None = None,
    fonts: FontManager | None = None,
    progress: Callable[[str], None] | None = None,
) -> RenderProjectReport:
    """Renderiza (ou retoma) as páginas traduzidas de um projeto."""
    config = config or AppConfig()
    say = progress or (lambda _m: None)
    started = time.perf_counter()
    report = RenderProjectReport(project=project, dry_run=dry_run)
    require_real_dir(project, "projeto")
    if path_kind(project / pj.PROJECT_FILE) != "file":
        raise InputValidationError(f"{project} não contém um projeto (project.json)")
    if dry_run:
        manifest = pj.load_manifest(project) or {}
        for entry in sorted((manifest.get("pages") or {}).values(),
                            key=lambda e: natural_key(str(e.get("path")))):  # fmt: skip
            path, chapter = str(entry.get("path")), str(entry.get("chapter", "."))
            if _selected(path, chapter, pages, chapters):
                report.plan.append(
                    {
                        "page": path,
                        "chapter": chapter,
                        "translation_state": entry.get("state"),
                        "render_state": (entry.get("render") or {}).get("state"),
                    }
                )
        report.seconds = time.perf_counter() - started
        return report  # fmt: skip
    fonts = fonts or FontManager()
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        # Estado lido SÓ depois da trava.
        require_real_dir(project, "projeto")
        raise_if_blocked(recover(project, lambda _rel: False))
        loaded = pj.load_manifest(project)
        if loaded is None:
            raise InputValidationError(f"{project} não contém um projeto (project.json)")
        manifest = loaded
        review = load_visual_review(project / VISUAL_REVIEW_FILE)
        src = source or pj.input_hint(project)
        if src is None:
            raise InputValidationError("informe --input: local da obra original")
        try:
            _render_all(project, manifest, review, src, options, fonts, config, report,
                        pages, chapters, force, say)  # fmt: skip
        except KeyboardInterrupt:
            report.interrupted = True
            raise
        finally:
            states: dict[str, int] = {}
            for entry in manifest["pages"].values():
                state = (entry.get("render") or {}).get("state")
                if state and entry.get("state") != "missing":
                    states[state] = states.get(state, 0) + 1
            report.states = dict(sorted(states.items()))
            report.seconds = time.perf_counter() - started
            manifest["render_summary"] = {
                "states": report.states,
                "profile": options.profile.to_dict(),
                "updated_at": pj._now(),
                "last_run": {"rendered": len(report.rendered), "reused": len(report.reused),
                             "failed": len(report.failed), "blocked": len(report.blocked),
                             "interrupted": report.interrupted,
                             "seconds": round(report.seconds, 3)},
            }  # fmt: skip
            pj._save_manifest(project, manifest)
    return report


def _render_all(
    project: Path,
    manifest: dict[str, Any],
    review: Mapping[str, Any],
    source: Path,
    options: RenderOptions,
    fonts: FontManager,
    config: AppConfig,
    report: RenderProjectReport,
    pages: Sequence[str],
    chapters: Sequence[str],
    force: Sequence[str],
    say: Callable[[str], None],
) -> None:
    entries: dict[str, dict[str, Any]] = manifest["pages"]
    names = output_names([str(e.get("path")) for e in entries.values()
                          if pj.safe_page_path(e.get("path"))])  # fmt: skip
    with ingest(Path(source), config) as batch:
        items = sorted(batch.images, key=lambda i: natural_key(i.name))
        total = len(items)
        for number, item in enumerate(items, start=1):
            pid = pj.page_id_for(item.name)
            entry = entries.get(pid)
            if entry is None or entry.get("state") == "missing":
                report.skipped.append(item.name)
                continue
            chapter = str(entry.get("chapter", "."))
            if not _selected(item.name, chapter, pages, chapters):
                continue
            t0 = time.perf_counter()
            try:
                action = _render_entry(project, entry, pid, item, names[item.name], review,
                                       options, fonts, force)  # fmt: skip
            except (KeyboardInterrupt, SystemExit):
                pj._save_manifest(project, manifest)
                raise
            except Exception as exc:  # isolamento: a falha fica nesta página
                logger.exception("falha ao renderizar %s", item.name)
                record = entry.setdefault("render", {})
                record["errors"] = [f"{type(exc).__name__}: {exc}"]
                record["last_failure"] = pj._now()
                if record.get("state") not in ("rendered", "review", "preserved"):
                    record["state"] = "failed"
                action = "failed"
            report.page_seconds[item.name] = time.perf_counter() - t0
            {
                "rendered": report.rendered,
                "reused": report.reused,
                "failed": report.failed,
                "blocked": report.blocked,
                "skipped": report.skipped,
            }[action].append(item.name)
            say(f"[{number}/{total}] {item.name}: {action} "
                f"({(entry.get('render') or {}).get('state')})")  # fmt: skip
            pj._save_manifest(project, manifest)


def _render_entry(
    project: Path,
    entry: dict[str, Any],
    pid: str,
    item: Any,
    out_png: str,
    review: Mapping[str, Any],
    options: RenderOptions,
    fonts: FontManager,
    force: Sequence[str],
) -> str:
    record: dict[str, Any] = entry.setdefault("render", {})
    if entry.get("sha256") != item.sha256:
        record.update(
            state="blocked",
            errors=[
                "a imagem mudou desde a análise; refaça o 'project resume' antes de renderizar"
            ],
        )
        return "blocked"  # fmt: skip
    translation_path = pj.page_file(project, entry, ".translation.json")
    data = (
        pj._verified_translation(translation_path, entry, pid, item.name)
        if translation_path is not None
        else None
    )
    if data is None or entry.get("translation_analysis_sha256") != entry.get("analysis_sha256"):
        record.update(state="blocked", errors=["tradução ausente, adulterada ou obsoleta"])
        return "blocked"
    spec = translation_pages(data)[0]
    regions = _analysis_regions(project, entry)
    if regions is None:
        record.update(state="blocked", errors=["análise ausente ou adulterada"])
        return "blocked"
    page_review = (review.get("pages") or {}).get(pid)
    key = render_key(image_sha256=item.sha256, units=spec.units,
                     analysis_digest=entry.get("analysis_sha256"), visual_review=page_review,
                     options=options, fonts=fonts)  # fmt: skip
    forced = any(fnmatch.fnmatchcase(item.name, p) for p in force)
    if not forced and _previous_ok(project, entry, key):
        return "reused"
    raster = load_raster(item.path, expected_sha256=item.sha256)
    doc_rel = f"pages/{item.name}.render.json"
    inputs = {"translation_sha256": entry.get("translation_sha256"),
              "analysis_sha256": entry.get("analysis_sha256")}  # fmt: skip
    doc = render_one(
        root=project, spec=spec, raster=raster, out_name=f"{CHAPTERS_DIR}/{out_png}",
        options=options, fonts=fonts, review=review, regions=regions, inputs=inputs, key=key,
        doc_rel=doc_rel, keep_previous_on_failure=_previous_valid_output(project, record),
    )  # fmt: skip
    if doc["state"] == "failed" and _previous_valid_output(project, record):
        record["errors"] = list(doc["alerts"]) or ["falha de validação"]
        record["last_failure"] = pj._now()
        return "failed"  # resultado anterior íntegro preservado
    doc_path = project.joinpath(*PurePosixPath(doc_rel).parts)
    output = doc.get("output") or {}
    record.clear()
    record.update(
        key=key, state=doc["state"], render_file=doc_rel, render_sha256=sha256_of(doc_path),
        output=output.get("file"), output_sha256=output.get("sha256"), units=doc["summary"],
        seconds=doc["metrics"]["seconds"], errors=list(doc["alerts"]), updated_at=pj._now(),
    )  # fmt: skip
    return "failed" if doc["state"] == "failed" else "rendered"


def _previous_valid_output(project: Path, record: Mapping[str, Any]) -> bool:
    rel = record.get("render_file")
    if not isinstance(rel, str) or record.get("state") not in ("rendered", "review", "preserved"):
        return False
    path = project.joinpath(*PurePosixPath(rel).parts)
    if path_kind(path) != "file" or sha256_of(path) != record.get("render_sha256"):
        return False
    doc = read_render(path)
    return doc is not None and not verify_render(project, doc)


def render_status(project: Path, *, verify: bool = False) -> dict[str, Any]:
    manifest = pj.load_manifest(project)
    if manifest is None:
        raise InputValidationError(f"{project} não contém um projeto (project.json)")
    rows = []
    for entry in sorted(manifest["pages"].values(), key=lambda e: natural_key(str(e["path"]))):
        record = entry.get("render") or {}
        row = {"page": entry["path"], "chapter": entry.get("chapter"),
               "translation_state": entry.get("state"), "render_state": record.get("state"),
               "output": record.get("output"), "units": record.get("units")}  # fmt: skip
        if verify and record.get("render_file"):
            row["integrity_ok"] = _previous_valid_output(project, record)
        rows.append(row)
    return {"summary": manifest.get("render_summary"), "pages": rows}


# ------------------------------------------------------------- exportação


def _export_items(
    project: Path, manifest: Mapping[str, Any], include_review: bool
) -> list[tuple[str, Path, str]]:
    """``(nome no pacote, arquivo, capítulo)`` só de imagens íntegras e verificadas."""
    out = []
    for entry in sorted(manifest["pages"].values(), key=lambda e: natural_key(str(e["path"]))):
        record = entry.get("render") or {}
        if entry.get("state") == "missing" or not record.get("output"):
            continue
        if record.get("state") not in ("rendered", "preserved", "review"):
            continue
        if record.get("state") == "review" and not include_review:
            continue
        if not _previous_valid_output(project, record):
            raise TranslationInputError(
                f"{entry['path']}: imagem renderizada ausente ou adulterada; renderize de novo"
            )
        rel = str(record["output"])
        inner = PurePosixPath(rel).relative_to(CHAPTERS_DIR).as_posix()
        validate_relative_name(inner)
        out.append((inner, project.joinpath(*PurePosixPath(rel).parts),
                    str(entry.get("chapter", "."))))  # fmt: skip
    return out


def _report_text(manifest: Mapping[str, Any], items: Sequence[tuple[str, Path, str]]) -> str:
    lines = [f"# Renderização — {(manifest.get('work') or {}).get('id', 'obra')}", ""]
    for entry in sorted(manifest["pages"].values(), key=lambda e: natural_key(str(e["path"]))):
        record = entry.get("render") or {}
        lines.append(f"- {entry['path']}: {record.get('state', 'não renderizada')} "
                     f"{record.get('units') or ''}")  # fmt: skip
    lines += ["", f"Imagens exportadas: {len(items)}"]
    return "\n".join(lines) + "\n"


def export_rendered_project(
    project: Path,
    destination: Path,
    *,
    fmt: str = "images",
    per_chapter: bool = False,
    include_review: bool = True,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Exporta as imagens traduzidas (pasta, ZIP ou CBZ) num destino **novo**.

    Nunca inclui originais, ``project.json`` com caminhos, SQLite, revisões,
    configurações locais nem modelos: só PNGs verificados e um relatório.
    """
    if fmt not in EXPORT_FORMATS:
        raise InputValidationError(f"formato desconhecido: {fmt} (use {', '.join(EXPORT_FORMATS)})")
    require_real_dir(project, "projeto")
    if _inside(destination.resolve(), project.resolve()):
        raise OutputSafetyError("a exportação não pode ser gravada dentro do projeto")
    if path_kind(destination) != "missing" and not overwrite:
        raise OutputSafetyError(f"{destination} já existe; nada foi alterado (use --overwrite)")
    if path_kind(destination) == "link":
        raise OutputSafetyError(f"{destination} é link; recusado")
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        manifest = pj.load_manifest(project)
        if manifest is None:
            raise InputValidationError(f"{project} não contém um projeto")
        items = _export_items(project, manifest, include_review)
        report = _report_text(manifest, items)
        if fmt == "images":
            return _export_folder(destination, items, report, overwrite)
        return _export_archives(destination, items, report, fmt, per_chapter, overwrite)


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
    except ValueError:
        return False
    return True


def _export_folder(
    destination: Path, items: Sequence[tuple[str, Path, str]], report: str, overwrite: bool
) -> dict[str, Any]:
    from mcp_translate_img.render.document import write_file

    if path_kind(destination) == "missing":
        destination.mkdir(parents=True)
    require_real_dir(destination, "destino")
    if not overwrite and any(destination.iterdir()):
        raise OutputSafetyError(f"{destination} não está vazia")
    for inner, path, _chapter in items:
        write_file(destination, inner, path.read_bytes())
    write_file(destination, "render-report.md", report.encode("utf-8"))
    return {"format": "images", "destination": str(destination), "images": len(items)}


def _write_zip(target: Path, members: Sequence[tuple[str, Path | bytes]], overwrite: bool) -> None:
    """ZIP sem compressão (PNG já é comprimido), lido um membro por vez."""
    if path_kind(target) not in ("missing", "file") or (
        path_kind(target) == "file" and not overwrite
    ):
        raise OutputSafetyError(f"{target} já existe; nada foi alterado")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".part", dir=target.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            # Grava direto no arquivo temporário (sem montar o pacote inteiro na memória).
            with zipfile.ZipFile(handle, "w", zipfile.ZIP_STORED) as zf:
                for name, source in members:
                    validate_relative_name(name)
                    zf.writestr(name, source if isinstance(source, bytes) else source.read_bytes())
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(target)
    finally:
        if path_kind(tmp) == "file":
            tmp.unlink()


def _export_archives(
    destination: Path,
    items: Sequence[tuple[str, Path, str]],
    report: str,
    fmt: str,
    per_chapter: bool,
    overwrite: bool,
) -> dict[str, Any]:
    suffix = ".cbz" if fmt == "cbz" else ".zip"
    written: list[str] = []
    if not per_chapter:
        target = (
            destination if destination.suffix.lower() == suffix else destination.with_suffix(suffix)
        )
        members: list[tuple[str, Path | bytes]] = [(inner, path) for inner, path, _ in items]
        if fmt == "zip":
            members.append(("render-report.md", report.encode("utf-8")))
        _write_zip(target, members, overwrite)
        written.append(str(target))
    else:
        if path_kind(destination) == "missing":
            destination.mkdir(parents=True)
        require_real_dir(destination, "destino")
        groups: dict[str, list[tuple[str, Path]]] = {}
        for inner, path, chapter in items:
            groups.setdefault(chapter, []).append((inner, path))
        for chapter, files in sorted(groups.items(), key=lambda kv: natural_key(kv[0])):
            label = "obra" if chapter == "." else chapter.replace("/", "_")
            validate_relative_name(label + suffix)
            prefix = "" if chapter == "." else chapter + "/"
            data: list[tuple[str, Path | bytes]] = [
                (name.removeprefix(prefix), file) for name, file in files
            ]
            target = destination / (label + suffix)
            _write_zip(target, data, overwrite)
            written.append(str(target))
    digests = {Path(w).name: sha256_of(Path(w)) for w in written}
    return {"format": fmt, "files": written, "images": len(items), "sha256": digests}
