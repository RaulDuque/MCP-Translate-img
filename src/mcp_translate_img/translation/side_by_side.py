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
#: Filtro "só falas": balões de fala, pensamento e narração.
SPEECH_CLASSES = frozenset({"dialogue", "thought", "narration"})
CLASS_LABELS = {
    "dialogue": "fala", "narration": "narração", "thought": "pensamento", "notice": "aviso",
    "ambient": "texto do cenário", "onomatopoeia": "onomatopeia", "stylized_sfx": "efeito sonoro",
    "credit": "créditos", "proper_name": "nome", "url": "site", "brand_signature": "marca",
    "symbols_numbers": "números", "illegible": "ilegível", "text_over_art": "texto na arte",
    "art_no_text": "arte (não é texto)", "ocr_false_positive": "não é texto",
    "uncertain": "incerto",
}  # fmt: skip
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
    #: Altura do balão na imagem (0 a 1): o cartão fica ao lado dele.
    y: float = 1.0
    #: Classe do texto (``classify.py``): fala, narração, efeito sonoro, site...
    cls: str = "uncertain"

    @property
    def speech(self) -> bool:
        return self.cls in SPEECH_CLASSES

    @property
    def untranslated(self) -> bool:
        """Sem tradução, ou tradução igual ao original."""
        if not self.target or not self.target.strip():
            return True
        return " ".join(self.target.split()).casefold() == " ".join(self.source.split()).casefold()


@dataclass
class _Block:
    path: str
    image_rel: str
    width: int
    height: int
    boxes: list[tuple[int, dict[str, int]]] = field(default_factory=list)
    #: Cor automática por caixa (fundo, texto), medida na imagem original.
    colors: dict[int, tuple[str, str]] = field(default_factory=dict)
    source: Path | None = None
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
    project: Path,
    *,
    source: Path | None = None,
    destination: Path | None = None,
    files: Mapping[str, Path] | None = None,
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
    if files is None and src is not None and path_kind(src) == "file":
        # Obra em ZIP/CBZ: extraída com as mesmas proteções da ingestão (pasta
        # temporária); as imagens são copiadas para o destino antes da limpeza.
        from mcp_translate_img.ingestion.ingest import ingest

        with ingest(src) as batch:
            found = {item.name: item.path for item in batch.images}
            return build_side_by_side(project, source=src, destination=destination,
                                      files=found)  # fmt: skip
    if files is None and (src is None or path_kind(src) != "dir"):
        raise InputValidationError("informe --input: pasta ou arquivo da obra original")
    dest = destination or project / "exports" / SIDE_DIR
    if files is None and src is not None and _inside(dest, src):
        raise InputValidationError("o destino não pode ficar dentro da pasta da obra original")
    report = SideBySideReport(dest)
    pages: dict[str, Any] = manifest.get("pages") or {}
    blocks: dict[str, _Block] = {}
    by_chapter: dict[str, list[str]] = {}
    for pid, entry in sorted(pages.items(), key=lambda kv: natural_key(str(kv[1].get("path")))):
        rel = pj.safe_page_path(entry.get("path"))
        if rel is None or entry.get("state") == "missing":
            continue
        if files is not None:
            found_path = files.get(rel)
            if found_path is None:
                report.missing.append(rel)
                continue
            original = found_path
        else:
            if src is None:  # pragma: no cover - checado acima
                raise InputValidationError("informe --input")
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
        block = _Block(rel, f"{IMAGES_DIR}/{rel}", width, height, source=original)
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
            row = first.rows[-1]
            box = unit.get("bbox") or {}
            for part in parts:
                target = blocks.get(str(part.get("page_id")))
                if target is None or not box:
                    continue
                f0, f1 = (int(v) for v in part.get("file_rows") or [0, 0])
                y = int(box["y"]) - int(part.get("offset_y", 0))
                top, bottom = max(y, f0), min(y + int(box["height"]), f1)
                if bottom > top and target is first and row.y >= 1.0:
                    row.y = top / max(first.height, 1)
                if bottom > top:
                    target.boxes.append((number, {"x": int(box["x"]), "y": top,
                                                 "width": int(box["width"]),
                                                 "height": bottom - top}))  # fmt: skip
    for block in blocks.values():
        _auto_colors(block)
    dest.mkdir(parents=True, exist_ok=True)
    links = []
    order = sorted(by_chapter, key=natural_key)
    nav = [(_chapter_file(c), c) for c in order]
    for chapter in order:
        chosen = [blocks[p] for p in by_chapter[chapter]]
        name = _chapter_file(chapter)
        (dest / name).write_text(_chapter_html(chapter, chosen, nav), encoding="utf-8")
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
    klass = unit.get("classification")
    cls = str(klass.get("class")) if isinstance(klass, dict) and klass.get("class") else "uncertain"
    row = _Row(number, _source(unit), _text(unit), _pending(unit), note, cls=cls)
    block.rows.append(row)
    if isinstance(bbox, dict) and {"x", "y", "width", "height"} <= set(bbox):
        row.y = min(max(int(bbox["y"]) / max(block.height, 1), 0.0), 1.0)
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


# Interface: tudo embutido (CSS e um script pequeno); nenhum recurso externo.
def _asset(name: str) -> str:
    return (Path(__file__).parent / name).read_text(encoding="utf-8")


_CSS = _asset("side_by_side.css")
_JS = _asset("side_by_side.js")


def _auto_colors(block: _Block) -> None:
    """Fundo dominante sob cada caixa -> balão dessa cor, letra preta ou branca.

    Só lê a imagem original (nada é gravado). A mediana ignora os traços do
    texto, que ocupam a menor parte da caixa.
    """
    if block.source is None or not block.boxes:
        return
    import numpy as np
    from PIL import Image

    with Image.open(block.source) as image:
        rgb = np.asarray(image.convert("RGB"))
    height, width = rgb.shape[:2]
    for number, box in block.boxes:
        if number in block.colors:
            continue
        x0, y0 = max(int(box["x"]), 0), max(int(box["y"]), 0)
        x1 = min(x0 + max(int(box["width"]), 1), width)
        y1 = min(y0 + max(int(box["height"]), 1), height)
        if x1 <= x0 or y1 <= y0:
            continue
        crop = rgb[y0:y1, x0:x1].reshape(-1, 3)
        r, g, b = (int(v) for v in np.median(crop, axis=0))
        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
        block.colors[number] = (f"#{r:02x}{g:02x}{b:02x}", "#111111" if luma >= 140 else "#ffffff")


def _color_attrs(block: _Block, number: int) -> str:
    color = block.colors.get(number)
    return f' data-bg="{color[0]}" data-fg="{color[1]}"' if color else ""


def _flags(block: _Block, number: int) -> str:
    row = next((r for r in block.rows if r.number == number), None)
    if row is None:
        return ""
    return (" untr" if row.untranslated else "") + ("" if row.speech else " other")


def _card(r: _Row) -> str:
    e = html.escape
    classes = "card" + (" untr" if r.untranslated else "") + ("" if r.speech else " other")
    label = CLASS_LABELS.get(r.cls, r.cls)
    pending = (
        '<span class="dot" title="tradução automática, pendente de revisão"></span>'
        if r.pending else ""
    )  # fmt: skip
    untr = '<span class="tag bad">não traduzido</span>' if r.untranslated else ""
    note = f"<span>{e(r.note)}</span>" if r.note else ""
    target = e(r.target) if r.target else '<span class="none">sem tradução</span>'
    return (
        f'<div class="{classes}" data-n="{r.number}" data-y="{r.y:.5f}">'
        f'<div class="hd"><span class="n">{r.number}</span>{pending}'
        f'<span class="tag">{e(label)}</span>{untr}{note}'
        '<button class="cp" title="copiar tradução">copiar</button></div>'
        f'<div class="src">{e(r.source)}</div><div class="tgt">{target}</div></div>'
    )


def _head(title: str) -> str:
    return (
        '<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>{_CSS}</style></head>"
    )


def _chapter_html(chapter: str, blocks: list[_Block], nav: list[tuple[str, str]]) -> str:
    e = html.escape
    names = [n for n, _c in nav]
    here = names.index(_chapter_file(chapter)) if _chapter_file(chapter) in names else -1
    prev_link = (f'<a href="{e(names[here - 1])}" title="capítulo anterior">&lsaquo; anterior</a>'
                 if here > 0 else "")  # fmt: skip
    next_link = (f'<a href="{e(names[here + 1])}" title="próximo capítulo">próximo &rsaquo;</a>'
                 if 0 <= here < len(names) - 1 else "")  # fmt: skip
    current = _chapter_file(chapter)
    options = "".join(
        f'<option value="{e(n)}"{" selected" if n == current else ""}>{e(c)}</option>'
        for n, c in nav
    )
    bar = (
        f'<div class="bar"><a href="index.html" title="todos os capítulos">☰</a>'
        f'<span class="title">{e(chapter)}</span>{prev_link}'
        f'<select id="chapter" aria-label="capítulo">{options}</select>{next_link}'
        '<div class="grp" role="group" aria-label="exibição">'
        '<button data-mode="both">original + tradução</button>'
        '<button data-mode="tgt">só tradução</button>'
        '<button data-mode="src">só original</button></div>'
        '<div class="grp" role="group" aria-label="filtro">'
        '<button data-filter="all">tudo</button>'
        '<button data-filter="speech" title="só balões de fala, pensamento e narração">'
        "só falas</button>"
        '<button data-filter="untr" title="só textos sem tradução ou iguais ao original">'
        "só não traduzidos</button></div>"
        '<div class="grp"><button id="overlay" title="tradução em quadros móveis sobre a imagem">'
        "✎ editar balões</button>"
        '<button id="boxes" title="mostrar caixas na imagem">caixas</button>'
        '<button id="smaller" title="letra menor">A&minus;</button>'
        '<button id="bigger" title="letra maior">A+</button>'
        '<button id="theme" title="tema claro/escuro">☾</button></div>'
        '<input id="q" type="search" placeholder="buscar texto…"><span id="hits"></span>'
        '<span class="sp"></span>'
        '<div class="grp"><button id="copyall">copiar capítulo</button>'
        '<button id="save">baixar .txt</button></div>'
        '<span class="legend"><span><span class="dot"></span> pendente de revisão</span>'
        '<span><span class="dot bad"></span> não traduzido</span>'
        "<span>imagem original, não alterada</span></span>"
        '<div class="ovtools">'
        '<div class="grp"><button id="ovnew" title="criar um balão novo nesta imagem">'
        "+ novo balão</button>"
        '<button id="ovdel" class="danger" title="apagar o quadro selecionado (tecla Delete)">'
        "apagar</button>"
        '<button id="ovreset" title="voltar à posição, ao texto e ao estilo originais">'
        "restaurar</button></div>"
        '<div class="grp"><select id="font" aria-label="fonte">'
        '<option value="">fonte: quadrinhos</option>'
        '<option value="Arial, sans-serif">Arial</option>'
        '<option value="Verdana, sans-serif">Verdana</option>'
        '<option value="Trebuchet MS, sans-serif">Trebuchet</option>'
        '<option value="Georgia, serif">Georgia</option>'
        '<option value="Impact, sans-serif">Impact</option>'
        '<option value="Segoe Print, cursive">Segoe Print</option></select>'
        '<button id="ovsmall" title="texto menor">a&minus;</button>'
        '<button id="ovbig" title="texto maior">a+</button></div>'
        '<label title="cor do texto">texto <input id="fg" type="color" value="#111111"></label>'
        '<button id="pickfg" title="conta-gotas: pegar a cor do texto na tela">💧</button>'
        '<label title="cor do balão">balão <input id="bg" type="color" value="#ffffff"></label>'
        '<button id="pickbg" title="conta-gotas: pegar a cor do balão na tela">💧</button>'
        '<button id="clear" title="balão sem fundo (transparente)">sem fundo</button>'
        '<button id="auto" title="cor do balão igual ao fundo da imagem; letra preta ou branca">'
        "cor automática</button>"
        '<div class="grp"><button id="rotl" title="girar 5° para a esquerda">⟲</button>'
        '<input id="rot" type="range" min="-180" max="180" step="1" value="0" '
        'aria-label="girar"><button id="rotr" title="girar 5° para a direita">⟳</button>'
        '<span id="rotv">0°</span></div>'
        '<button id="ovexport" title="baixar a imagem que está na tela, com os balões">'
        "⤓ exportar imagem</button>"
        '<button id="exportall" title="baixar todas as imagens do capítulo num .zip">'
        "⤓ exportar capítulo (.zip)</button>"
        '<span id="selinfo"></span></div></div>'
    )
    sections = []
    for block in blocks:
        boxes = "".join(
            f'<div class="box{_flags(block, n)}" data-n="{n}"{_color_attrs(block, n)} '
            f'style="left:{100 * b["x"] / block.width:.3f}%;'
            f"top:{100 * b['y'] / block.height:.3f}%;width:{100 * b['width'] / block.width:.3f}%;"
            f'height:{100 * b["height"] / block.height:.3f}%"><b>{n}</b></div>'
            for n, b in block.boxes
        )
        ordered = sorted(block.rows, key=lambda r: (r.y, r.number))
        cards = "".join(_card(r) for r in ordered) or (
            '<p class="empty">nenhum texto nesta imagem</p>'
        )
        sections.append(
            f'<section class="page" data-path="{e(block.path)}">'
            f'<div class="pname">{e(block.path)}<button class="pexp" '
            'title="baixar esta imagem com os balões editados">⤓ exportar imagem</button></div>'
            f'<div class="stage"><img loading="lazy" src="{e(block.image_rel)}" '
            f'width="{block.width}" height="{block.height}" alt="{e(block.path)}">{boxes}</div>'
            f'<div class="notes">{cards}</div></section>'
        )
    return (
        _head(f"{chapter} — texto lado a lado")
        + f'<body class="m-both">{bar}<main>{"".join(sections)}</main>'
        + f'<div id="toast" class="toast"></div><script>{_JS}</script></body></html>'
    )


def _index_html(links: list[tuple[str, str, int, int, int]], report: SideBySideReport) -> str:
    e = html.escape
    cards = "".join(
        f'<a class="ch" href="{e(name)}"><strong>{e(chapter)}</strong>'
        f'<div class="meta">{images} imagens · {units} textos · {pending} pendentes</div>'
        f'<div class="prog" title="revisados"><i style="width:'
        f'{0 if not units else 100 * (units - pending) / units:.1f}%"></i></div></a>'
        for name, chapter, images, units, pending in links
    )
    missing = (
        f'<p class="sum">Imagens sem tradução íntegra (fora desta exportação): '
        f"{len(report.missing)}</p>" if report.missing else ""
    )  # fmt: skip
    return (
        _head("Texto lado a lado")
        + '<body><div class="bar"><span class="title">Texto lado a lado</span>'
        + '<span class="sp"></span><div class="grp">'
        + '<button id="theme" title="tema claro/escuro">☾</button></div></div>'
        + f'<div class="idx"><h1>Capítulos</h1><p class="sum">{report.images} imagens · '
        + f"{report.units} textos · {report.pending} pendentes de revisão · "
        + "a barra mostra quanto já foi revisado</p>"
        + f'<div class="cards">{cards}</div>{missing}</div>'
        + f"<script>{_JS}</script></body></html>"
    )
