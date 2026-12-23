"""Extração de texto lado a lado: imagem à esquerda, original e tradução à direita.

Gera páginas HTML **locais** (sem servidor, sem internet, sem JavaScript externo)
a partir de um projeto já traduzido (``project run``). A imagem **não é
alterada**: é copiada byte a byte para a pasta da exportação, e as caixas
numeradas são desenhadas por CSS por cima dela, só na tela.

Estrutura::

    <destino>/index.html                 lista de capítulos
    <destino>/<capítulo>.html            uma página por capítulo
    <destino>/imagens/<caminho original> cópias idênticas (SHA-256 conferido)

Cada imagem vira um bloco: a figura com as caixas numeradas e, ao lado, a tabela
``nº | original | tradução``. Traduções automáticas ainda não revisadas aparecem
marcadas como **pendentes**. Unidades da união virtual (balão cortado entre
imagens) aparecem na primeira imagem, com a caixa desenhada em cada parte.
"""

from __future__ import annotations

import hashlib
import html
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from mcp_translate_img.errors import InputValidationError

SIDE_DIR = "lado-a-lado"
IMAGES_DIR = "imagens"


@dataclass
class SideBySideReport:
    destination: Path
    chapters: int = 0
    images: int = 0
    units: int = 0
    pending: int = 0
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"destination": str(self.destination), "chapters": self.chapters,
                "images": self.images, "units": self.units, "pending_review": self.pending,
                "missing": list(self.missing)}  # fmt: skip


@dataclass
class _Row:
    number: int
    source: str
    target: str | None
    pending: bool
    note: str = ""


@dataclass
class _Block:
    path: str
    image_rel: str
    width: int
    height: int
    boxes: list[tuple[int, dict[str, int]]] = field(default_factory=list)
    rows: list[_Row] = field(default_factory=list)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _text(unit: Mapping[str, Any]) -> str | None:
    for key in ("final_translation", "styled_translation", "raw_translation"):
        value = unit.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _source(unit: Mapping[str, Any]) -> str:
    corrected = unit.get("source_text_corrected")
    return str(
        corrected if isinstance(corrected, str) and corrected else unit.get("source_text", "")
    )


def _pending(unit: Mapping[str, Any]) -> bool:
    return bool(unit.get("needs_review")) or unit.get("status") not in ("reviewed", "approved")


def build_side_by_side(
    project: Path, *, source: Path | None = None, destination: Path | None = None
) -> SideBySideReport:
    """Gera as páginas lado a lado de um projeto traduzido."""
    from mcp_translate_img.ingestion.ingest import natural_key
    from mcp_translate_img.safe_output import path_kind, require_real_dir
    from mcp_translate_img.translation import project as pj
    from mcp_translate_img.translation.virtual_project import virtual_units_of

    require_real_dir(project, "projeto")
    manifest = pj.load_manifest(project)
    if manifest is None:
        raise InputValidationError(f"{project} não contém um projeto (project.json)")
    src = source or pj.input_hint(project)
    if src is None or path_kind(src) != "dir":
        raise InputValidationError("informe --input: pasta da obra original")
    dest = destination or project / "exports" / SIDE_DIR
    if _inside(dest, src):
        raise InputValidationError("o destino não pode ficar dentro da pasta da obra original")
    report = SideBySideReport(dest)
    pages: dict[str, Any] = manifest.get("pages") or {}
    blocks: dict[str, _Block] = {}
    by_chapter: dict[str, list[str]] = {}
    for pid, entry in sorted(pages.items(), key=lambda kv: natural_key(str(kv[1].get("path")))):
        rel = pj.safe_page_path(entry.get("path"))
        if rel is None or entry.get("state") == "missing":
            continue
        original = src.joinpath(*PurePosixPath(rel).parts)
        if path_kind(original) != "file" or _sha256(original) != entry.get("sha256"):
            report.missing.append(rel)
            continue
        path = pj.page_file(project, entry, ".translation.json")
        data = pj._verified_translation(path, entry, pid, rel) if path is not None else None
        if data is None:
            report.missing.append(rel)
            continue
        copy = dest / IMAGES_DIR / PurePosixPath(rel)
        copy.parent.mkdir(parents=True, exist_ok=True)
        if not (copy.exists() and _sha256(copy) == entry["sha256"]):
            shutil.copyfile(original, copy)
            if _sha256(copy) != entry["sha256"]:  # pragma: no cover - defensivo
                raise InputValidationError(f"cópia de {rel} difere do original")
        page = data.get("page") or {}
        width, height = _size(original, page, entry)
        block = _Block(rel, f"{IMAGES_DIR}/{rel}", width, height)
        for unit in data.get("units") or []:
            _add(block, unit, unit.get("bbox"))
        blocks[pid] = block
        by_chapter.setdefault(str(entry.get("chapter", ".")), []).append(pid)
        report.images += 1
    for vpid, ventry in sorted((manifest.get("virtual") or {}).items()):
        parts = ventry.get("parts") or []
        vunits = virtual_units_of(project, manifest, vpid)
        if not parts or not vunits:
            continue
        first = blocks.get(str(parts[0].get("page_id")))
        if first is None:
            continue
        for unit in vunits:
            number = _add(first, unit, None, note="balão em mais de uma imagem")
            box = unit.get("bbox") or {}
            for part in parts:
                target = blocks.get(str(part.get("page_id")))
                if target is None or not box:
                    continue
                f0, f1 = (int(v) for v in part.get("file_rows") or [0, 0])
                y = int(box["y"]) - int(part.get("offset_y", 0))
                top, bottom = max(y, f0), min(y + int(box["height"]), f1)
                if bottom > top:
                    target.boxes.append((number, {"x": int(box["x"]), "y": top,
                                                 "width": int(box["width"]),
                                                 "height": bottom - top}))  # fmt: skip
    dest.mkdir(parents=True, exist_ok=True)
    links = []
    for chapter in sorted(by_chapter, key=natural_key):
        chosen = [blocks[p] for p in by_chapter[chapter]]
        name = _chapter_file(chapter)
        (dest / name).write_text(_chapter_html(chapter, chosen), encoding="utf-8")
        units = sum(len(b.rows) for b in chosen)
        pending = sum(r.pending for b in chosen for r in b.rows)
        report.units += units
        report.pending += pending
        links.append((name, chapter, len(chosen), units, pending))
        report.chapters += 1
    (dest / "index.html").write_text(_index_html(links, report), encoding="utf-8")
    return report


def _size(original: Path, page: Mapping[str, Any], entry: Mapping[str, Any]) -> tuple[int, int]:
    width = page.get("width") or entry.get("width")
    height = page.get("height") or entry.get("height")
    if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
        return width, height
    from PIL import Image

    with Image.open(original) as image:  # só o cabeçalho; nada é gravado
        return image.size


def _add(block: _Block, unit: Mapping[str, Any], bbox: Any, note: str = "") -> int:
    number = len(block.rows) + 1
    block.rows.append(_Row(number, _source(unit), _text(unit), _pending(unit), note))
    if isinstance(bbox, dict) and {"x", "y", "width", "height"} <= set(bbox):
        block.boxes.append((number, {k: int(bbox[k]) for k in ("x", "y", "width", "height")}))
    return number


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def _chapter_file(chapter: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in chapter) or "obra"
    return f"{safe}.html"


_CSS = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;
background:#f4f4f5;color:#18181b}header{position:sticky;top:0;z-index:5;background:#18181b;
color:#fff;padding:10px 16px;display:flex;gap:16px;align-items:center}header a{color:#a5b4fc}
.block{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;padding:16px;
border-bottom:1px solid #d4d4d8}.fig{position:relative;align-self:start}
.fig img{display:block;width:100%;height:auto}.box{position:absolute;border:2px solid #e11d48;
background:rgba(225,29,72,.08)}.box span{position:absolute;top:-2px;left:-2px;background:#e11d48;
color:#fff;font:600 12px/1 system-ui;padding:2px 4px}.side{align-self:start;position:sticky;
top:56px;max-height:calc(100vh - 72px);overflow:auto}h2{font-size:14px;margin:0 0 8px;
color:#52525b}table{width:100%;border-collapse:collapse;background:#fff}
th,td{border:1px solid #e4e4e7;padding:6px 8px;vertical-align:top;font-size:14px;
white-space:pre-wrap}th{background:#fafafa;text-align:left}td.n{width:2.5em;color:#e11d48;
font-weight:600}.pend{display:inline-block;margin-top:4px;font-size:11px;color:#92400e;
background:#fef3c7;border-radius:4px;padding:1px 5px}.note{font-size:11px;color:#52525b}
.none{color:#a1a1aa}@media (max-width:800px){.block{grid-template-columns:1fr}
.side{position:static;max-height:none}}
"""


def _chapter_html(chapter: str, blocks: list[_Block]) -> str:
    e = html.escape
    body = []
    for block in blocks:
        boxes = "".join(
            f'<div class="box" style="left:{100 * b["x"] / block.width:.3f}%;'
            f"top:{100 * b['y'] / block.height:.3f}%;width:{100 * b['width'] / block.width:.3f}%;"
            f'height:{100 * b["height"] / block.height:.3f}%"><span>{n}</span></div>'
            for n, b in block.boxes
        )
        rows = (
            "".join(
                f'<tr><td class="n">{r.number}</td><td>{e(r.source)}</td>'
                f"<td>{e(r.target) if r.target else '<span class=none>(sem tradução)</span>'}"
                f"{'<br><span class=pend>pendente de revisão</span>' if r.pending else ''}"
                f"{f'<br><span class=note>{e(r.note)}</span>' if r.note else ''}</td></tr>"
                for r in block.rows
            )
            or '<tr><td colspan="3" class="none">nenhum texto encontrado</td></tr>'
        )
        body.append(
            f'<section class="block"><div class="fig"><img loading="lazy" '
            f'src="{e(block.image_rel)}" alt="{e(block.path)}">{boxes}</div>'
            f'<div class="side"><h2>{e(block.path)}</h2><table><thead><tr><th>nº</th>'
            f"<th>Original</th><th>Tradução (pt-BR)</th></tr></thead><tbody>{rows}"
            f"</tbody></table></div></section>"
        )
    return (
        f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{e(chapter)} — texto lado a lado</title><style>{_CSS}</style></head><body>"
        f'<header><a href="index.html">← capítulos</a><strong>{e(chapter)}</strong>'
        f"<span>imagem original (não alterada) · original · tradução</span></header>"
        f"{''.join(body)}</body></html>"
    )


def _index_html(links: list[tuple[str, str, int, int, int]], report: SideBySideReport) -> str:
    e = html.escape
    items = "".join(
        f'<tr><td><a href="{e(name)}">{e(chapter)}</a></td><td>{images}</td><td>{units}</td>'
        f"<td>{pending}</td></tr>"
        for name, chapter, images, units, pending in links
    )
    missing = (
        f"<p>Imagens sem tradução íntegra (fora desta exportação): {len(report.missing)}</p>"
        if report.missing else ""
    )  # fmt: skip
    return (
        f'<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">'
        f"<title>Texto lado a lado</title><style>{_CSS}</style></head><body>"
        f"<header><strong>Texto lado a lado</strong></header><div style='padding:16px'>"
        f"<table><thead><tr><th>Capítulo</th><th>Imagens</th><th>Textos</th>"
        f"<th>Pendentes de revisão</th></tr></thead><tbody>{items}</tbody></table>"
        f"{missing}</div></body></html>"
    )
