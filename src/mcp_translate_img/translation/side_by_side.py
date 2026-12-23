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
_CSS = """
:root{--bg:#f6f6f7;--panel:#fff;--ink:#17171a;--muted:#6b6b76;--line:#e4e4e9;
--accent:#4f46e5;--accent-soft:rgba(79,70,229,.10);--hot:#f59e0b;--hot-soft:rgba(245,158,11,.18);
--pend:#d97706;--fs:15px;--bar:#17171a;--bar-ink:#f4f4f5}
[data-theme=dark]{--bg:#111114;--panel:#1b1b20;--ink:#ececf1;--muted:#9a9aa6;--line:#2c2c34;
--accent:#818cf8;--accent-soft:rgba(129,140,248,.14);--bar:#0b0b0d}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:var(--fs)/1.45 system-ui,"Segoe UI",
Roboto,Arial,sans-serif}
.bar{position:sticky;top:0;z-index:20;background:var(--bar);color:var(--bar-ink);display:flex;
flex-wrap:wrap;gap:8px;align-items:center;padding:8px 14px;box-shadow:0 1px 0 rgba(0,0,0,.3)}
.bar a,.bar button,.bar select,.bar input{font:13px system-ui,"Segoe UI",sans-serif;color:inherit}
.bar a{text-decoration:none;opacity:.85}.bar a:hover{opacity:1}
.bar .title{font-weight:650;font-size:15px;margin-right:6px}
.grp{display:flex;gap:2px;background:rgba(255,255,255,.08);border-radius:8px;padding:2px}
.bar button,.bar select{background:transparent;border:0;border-radius:6px;padding:5px 9px;
cursor:pointer}.bar button:hover{background:rgba(255,255,255,.12)}
.bar button[aria-pressed=true]{background:#fff;color:#17171a}
.bar select{background:rgba(255,255,255,.08)}.bar select option{color:#17171a}
.bar input{background:rgba(255,255,255,.1);border:0;border-radius:6px;padding:5px 9px;
width:160px}.bar input::placeholder{color:#a1a1aa}.sp{flex:1}
.legend{font-size:12px;opacity:.8;display:flex;gap:10px;align-items:center}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--pend)}
main{max-width:1500px;margin:0 auto;padding:18px 14px 80px}
.page{display:grid;grid-template-columns:minmax(0,720px) minmax(300px,1fr);gap:22px;
margin-bottom:26px}
.pname{grid-column:1/-1;font-size:12px;color:var(--muted);border-bottom:1px solid var(--line);
padding-bottom:4px}
.stage{position:relative;align-self:start;background:var(--panel);border-radius:4px;
overflow:hidden}.stage img{display:block;width:100%;height:auto}
.box{position:absolute;border:2px solid var(--accent);border-radius:3px;
background:var(--accent-soft);transition:.15s;cursor:pointer}
.box b{position:absolute;right:-2px;bottom:100%;margin-bottom:1px;background:var(--accent);
color:#fff;font:600 11px/1 system-ui;padding:2px 5px;border-radius:3px 3px 0 0}
.box.hot{border-color:var(--hot);background:var(--hot-soft);box-shadow:0 0 0 3px var(--hot-soft)}
.box.hot b{background:var(--hot)}
.noboxes .box{opacity:0;pointer-events:none}
.notes{position:relative}
.card{position:absolute;left:0;right:0;background:var(--panel);border:1px solid var(--line);
border-left:3px solid var(--accent);border-radius:8px;padding:8px 10px 9px;
box-shadow:0 1px 2px rgba(0,0,0,.05);transition:border-color .15s,box-shadow .15s}
.notes.flow .card{position:static;margin-bottom:8px}
.card.hot{border-color:var(--hot);box-shadow:0 0 0 3px var(--hot-soft)}
.card .hd{display:flex;align-items:center;gap:6px;font-size:11px;color:var(--muted);
margin-bottom:3px}.card .n{color:var(--accent);font-weight:700;font-size:12px}
.card .src{color:var(--muted);font-size:.86em;white-space:pre-wrap}
.card .tgt{font-weight:560;white-space:pre-wrap;margin-top:2px}
.card .none{color:var(--muted);font-style:italic;font-weight:400}
.card .cp{margin-left:auto;border:0;background:transparent;color:var(--muted);cursor:pointer;
font-size:11px;padding:1px 4px;border-radius:4px}.card .cp:hover{background:var(--line)}
.m-tgt .src,.m-src .tgt{display:none}.m-src .src{font-size:1em;color:var(--ink)}
.card.dim{opacity:.25}.card.match{outline:2px solid var(--hot)}
.empty{color:var(--muted);font-size:13px}
.tag{font-size:10.5px;padding:0 6px;border-radius:9px;background:var(--line);color:var(--muted)}
.tag.bad{background:#dc2626;color:#fff}.dot.bad{background:#dc2626}
.card.untr{border-left-color:#dc2626}.box.untr{border-color:#dc2626;
background:rgba(220,38,38,.10)}.box.untr b{background:#dc2626}
.ov{position:absolute;display:none;align-items:center;justify-content:center;
text-align:center;background:#fff;color:#111;border:1px dashed transparent;border-radius:8px;
padding:2px 5px;line-height:1.15;overflow:hidden;resize:both;cursor:move;white-space:pre-wrap;
overflow-wrap:anywhere;user-select:none;touch-action:none;font-weight:700;
font-family:"Comic Sans MS","Comic Neue","Segoe Print",cursive;min-width:24px;min-height:16px}
.overlay .ov{display:flex}.overlay .box{display:none}.ov:hover{border-color:var(--accent)}
.ov.sel{border:2px solid var(--hot)}.ov[contenteditable=true]{cursor:text;user-select:text;
outline:2px solid var(--hot)}.ovtools{display:none}.overlay .ovtools{display:flex}
.f-speech .ov.other,.f-untr .ov:not(.untr){display:none}
.f-speech .card.other,.f-speech .box.other,.f-untr .card:not(.untr),
.f-untr .box:not(.untr){display:none}
.toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:#17171a;
color:#fff;padding:8px 14px;border-radius:8px;font-size:13px;opacity:0;transition:.2s;
pointer-events:none}.toast.on{opacity:1}
@media (max-width:900px){.page{grid-template-columns:1fr}.bar input{width:120px}}
.idx{max-width:960px;margin:0 auto;padding:24px 16px}.idx h1{font-size:22px;margin:0 0 4px}
.sum{color:var(--muted);margin:0 0 18px}.cards{display:grid;gap:12px;
grid-template-columns:repeat(auto-fill,minmax(220px,1fr))}
.ch{display:block;background:var(--panel);border:1px solid var(--line);border-radius:10px;
padding:14px;color:inherit;text-decoration:none;transition:.15s}
.ch:hover{border-color:var(--accent);box-shadow:0 2px 10px var(--accent-soft)}
.ch strong{font-size:16px}.ch .meta{color:var(--muted);font-size:13px;margin-top:4px}
.prog{height:6px;background:var(--line);border-radius:3px;margin-top:10px;overflow:hidden}
.prog i{display:block;height:100%;background:var(--accent)}
"""

_JS = """
(function(){
var root=document.documentElement,body=document.body;
function get(k,d){try{return localStorage.getItem('sbs.'+k)||d}catch(e){return d}}
function put(k,v){try{localStorage.setItem('sbs.'+k,v)}catch(e){}}
function theme(t){root.dataset.theme=t;put('theme',t);
 var b=document.getElementById('theme');if(b)b.textContent=t==='dark'?'☀':'☾'}
theme(get('theme',matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'));
var tb=document.getElementById('theme');if(tb)tb.onclick=function(){
 theme(root.dataset.theme==='dark'?'light':'dark')};
if(!document.querySelector('.page'))return;
function mode(m){body.classList.remove('m-both','m-tgt','m-src');body.classList.add('m-'+m);
 put('mode',m);document.querySelectorAll('[data-mode]').forEach(function(b){
 b.setAttribute('aria-pressed',b.dataset.mode===m)});layout()}
function boxes(on){body.classList.toggle('noboxes',!on);put('boxes',on?'1':'0');
 var b=document.getElementById('boxes');if(b)b.setAttribute('aria-pressed',on)}
function size(px){px=Math.max(12,Math.min(22,px));root.style.setProperty('--fs',px+'px');
 put('fs',px);layout()}
document.querySelectorAll('[data-mode]').forEach(function(b){
 b.onclick=function(){mode(b.dataset.mode)}});
document.getElementById('boxes').onclick=function(){
 boxes(body.classList.contains('noboxes'))};
document.getElementById('smaller').onclick=function(){size(parseFloat(get('fs','15'))-1)};
document.getElementById('bigger').onclick=function(){size(parseFloat(get('fs','15'))+1)};
var nav=document.getElementById('chapter');if(nav)nav.onchange=function(){location.href=nav.value};
function layout(){
 var narrow=matchMedia('(max-width:900px)').matches;
 document.querySelectorAll('.page').forEach(function(p){
  var img=p.querySelector('img'),notes=p.querySelector('.notes');
  var cards=notes.querySelectorAll('.card');
  if(narrow||!img.naturalWidth){notes.classList.add('flow');notes.style.height='';
   cards.forEach(function(c){c.style.top=''});return}
  notes.classList.remove('flow');
  var h=img.getBoundingClientRect().height,bottom=0;
  cards.forEach(function(c){if(getComputedStyle(c).display==='none')return;
   var want=parseFloat(c.dataset.y)*h,top=Math.max(want-6,bottom);
   c.style.top=top+'px';bottom=top+c.offsetHeight+8});
  notes.style.height=Math.max(h,bottom)+'px'})}
document.querySelectorAll('.page img').forEach(function(i){
 if(i.complete)layout();else i.addEventListener('load',layout)});
addEventListener('resize',layout);
function pair(el,on){var p=el.closest('.page'),n=el.dataset.n;
 p.querySelectorAll('[data-n="'+n+'"]').forEach(function(x){x.classList.toggle('hot',on)})}
document.querySelectorAll('.card,.box').forEach(function(el){
 el.addEventListener('mouseenter',function(){pair(el,true)});
 el.addEventListener('mouseleave',function(){pair(el,false)})});
document.querySelectorAll('.box').forEach(function(b){b.onclick=function(){
 var c=b.closest('.page').querySelector('.card[data-n="'+b.dataset.n+'"]');
 if(c)c.scrollIntoView({block:'center'})}});
var toast=document.getElementById('toast');
function say(t){toast.textContent=t;toast.classList.add('on');
 setTimeout(function(){toast.classList.remove('on')},1400)}
function copy(t){if(navigator.clipboard&&navigator.clipboard.writeText){
 navigator.clipboard.writeText(t).then(function(){say('copiado')},function(){old(t)})}else old(t)}
function old(t){var a=document.createElement('textarea');a.value=t;body.appendChild(a);a.select();
 try{document.execCommand('copy');say('copiado')}catch(e){say('não foi possível copiar')}
 a.remove()}
document.querySelectorAll('.cp').forEach(function(b){b.onclick=function(e){e.stopPropagation();
 copy(b.closest('.card').querySelector('.tgt').innerText)}});
function chapterText(){var out=[];document.querySelectorAll('.page').forEach(function(p){
 out.push('## '+p.dataset.path);p.querySelectorAll('.card').forEach(function(c){
 var t=c.querySelector('.tgt');out.push(c.dataset.n+'. '+(t?t.innerText:''))});out.push('')});
 return out.join('\\n')}
document.getElementById('copyall').onclick=function(){copy(chapterText())};
document.getElementById('save').onclick=function(){
 var a=document.createElement('a');a.href=URL.createObjectURL(new Blob([chapterText()],
 {type:'text/plain;charset=utf-8'}));a.download=document.title.split(' —')[0]+'.txt';a.click()};
var q=document.getElementById('q'),hits=[],at=-1;
function search(){var v=q.value.trim().toLowerCase();hits=[];at=-1;
 document.querySelectorAll('.card').forEach(function(c){c.classList.remove('dim','match');
  if(!v)return;var ok=c.innerText.toLowerCase().indexOf(v)>=0;
  c.classList.toggle('match',ok);c.classList.toggle('dim',!ok);if(ok)hits.push(c)});
 document.getElementById('hits').textContent=v?hits.length+' encontrado(s)':''}
q.addEventListener('input',search);q.addEventListener('keydown',function(e){
 if(e.key==='Enter'&&hits.length){at=(at+1)%hits.length;
 hits[at].scrollIntoView({block:'center'})}});
function filter(f){body.classList.remove('f-all','f-speech','f-untr');
 body.classList.add('f-'+f);put('filter',f);document.querySelectorAll('[data-filter]').forEach(
 function(b){b.setAttribute('aria-pressed',b.dataset.filter===f)});layout()}
document.querySelectorAll('[data-filter]').forEach(function(b){
 b.onclick=function(){filter(b.dataset.filter)}});
filter(get('filter','all'));
var sel=null;
function ovSave(o){var st=o.parentNode,w=st.clientWidth,h=st.clientHeight;
 var d={x:100*o.offsetLeft/w,y:100*o.offsetTop/h,w:100*o.offsetWidth/w,h:100*o.offsetHeight/h,
 fs:parseFloat(o.dataset.fs),font:o.style.fontFamily,text:o.dataset.edited?o.innerText:''};
 put(o.dataset.key,JSON.stringify(d))}
function ovFont(o){o.style.fontSize=(parseFloat(o.dataset.fs)*o.parentNode.clientWidth/100)+'px'}
function ovMake(st){var page=st.closest('.page'),path=page.dataset.path;
 st.querySelectorAll('.box').forEach(function(b){var n=b.dataset.n;
  var card=page.querySelector('.card[data-n="'+n+'"]');
  if(!card||st.querySelector('.ov[data-n="'+n+'"]'))return;
  var o=document.createElement('div'),d={};o.dataset.n=n;o.dataset.key='ov.'+path+'#'+n;
  o.className='ov'+(b.classList.contains('untr')?' untr':'')+
   (b.classList.contains('other')?' other':'');
  try{d=JSON.parse(get(o.dataset.key,'{}'))}catch(e){}
  o.dataset.orig=card.querySelector('.tgt').innerText;
  o.style.left=d.x!=null?d.x+'%':b.style.left;o.style.top=d.y!=null?d.y+'%':b.style.top;
  o.style.width=d.w!=null?d.w+'%':b.style.width;o.style.height=d.h!=null?d.h+'%':b.style.height;
  o.dataset.fs=d.fs||2.2;if(d.font)o.style.fontFamily=d.font;
  if(d.text){o.textContent=d.text;o.dataset.edited='1'}else o.textContent=o.dataset.orig;
  st.appendChild(o);ovFont(o);ovDrag(o)})}
function ovDrag(o){var sx,sy,ox,oy,moving=false,w0,h0;
 o.addEventListener('pointerdown',function(e){if(o.isContentEditable)return;select(o);
  var r=o.getBoundingClientRect();if(e.clientX>r.right-16&&e.clientY>r.bottom-16){
  w0=o.offsetWidth;h0=o.offsetHeight;return}
  moving=true;sx=e.clientX;sy=e.clientY;ox=o.offsetLeft;oy=o.offsetTop;
  o.setPointerCapture(e.pointerId);e.preventDefault()});
 o.addEventListener('pointermove',function(e){if(!moving)return;var st=o.parentNode;
  var x=Math.max(0,Math.min(st.clientWidth-o.offsetWidth,ox+e.clientX-sx));
  var y=Math.max(0,Math.min(st.clientHeight-o.offsetHeight,oy+e.clientY-sy));
  o.style.left=100*x/st.clientWidth+'%';o.style.top=100*y/st.clientHeight+'%'});
 o.addEventListener('pointerup',function(){if(moving){moving=false;ovSave(o)}
  else if(w0!=null&&(o.offsetWidth!==w0||o.offsetHeight!==h0)){ovSave(o)}w0=null});
 o.addEventListener('dblclick',function(){o.contentEditable='true';o.focus()});
 o.addEventListener('blur',function(){if(!o.isContentEditable)return;o.contentEditable='false';
  if(o.innerText!==o.dataset.orig)o.dataset.edited='1';ovSave(o)})}
function select(o){if(sel)sel.classList.remove('sel');sel=o;if(o)o.classList.add('sel');
 var f=document.getElementById('font');if(f)f.value=o?(o.style.fontFamily||''):''}
function targets(){return sel?[sel]:Array.prototype.slice.call(document.querySelectorAll('.ov'))}
function overlay(on){body.classList.toggle('overlay',on);put('overlay',on?'1':'0');
 document.getElementById('overlay').setAttribute('aria-pressed',on);
 if(on)document.querySelectorAll('.stage').forEach(function(st){ovMake(st)})}
document.getElementById('overlay').onclick=function(){
 overlay(!body.classList.contains('overlay'))};
document.getElementById('font').onchange=function(e){targets().forEach(function(o){
 o.style.fontFamily=e.target.value;ovSave(o)})};
function bump(k){targets().forEach(function(o){
 o.dataset.fs=Math.max(0.8,Math.min(8,parseFloat(o.dataset.fs)*k)).toFixed(2);ovFont(o);
 ovSave(o)})}
document.getElementById('ovsmall').onclick=function(){bump(1/1.1)};
document.getElementById('ovbig').onclick=function(){bump(1.1)};
document.getElementById('ovreset').onclick=function(){
 if(!sel&&!confirm('Nenhum quadro selecionado: restaurar TODOS os quadros desta página?'))return;
 targets().forEach(function(o){
 try{localStorage.removeItem('sbs.'+o.dataset.key)}catch(e){}var st=o.parentNode;o.remove();
 ovMake(st)});select(null)};
document.addEventListener('pointerdown',function(e){
 if(!e.target.closest('.ov')&&!e.target.closest('.bar'))select(null)});
addEventListener('resize',function(){document.querySelectorAll('.ov').forEach(ovFont)});
document.querySelectorAll('.page img').forEach(function(i){i.addEventListener('load',function(){
 i.parentNode.querySelectorAll('.ov').forEach(ovFont)})});
overlay(get('overlay','0')==='1');
mode(get('mode','both'));boxes(get('boxes','1')==='1');size(parseFloat(get('fs','15')));
})();
"""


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
        "sobrepor</button>"
        '<button id="boxes" title="mostrar caixas na imagem">caixas</button>'
        '<button id="smaller" title="letra menor">A&minus;</button>'
        '<button id="bigger" title="letra maior">A+</button>'
        '<button id="theme" title="tema claro/escuro">☾</button></div>'
        '<div class="grp ovtools" title="quadro selecionado (ou todos, se nenhum)">'
        '<select id="font" aria-label="fonte">'
        '<option value="">fonte: quadrinhos</option>'
        '<option value="Arial, sans-serif">Arial</option>'
        '<option value="Verdana, sans-serif">Verdana</option>'
        '<option value="Trebuchet MS, sans-serif">Trebuchet</option>'
        '<option value="Georgia, serif">Georgia</option>'
        '<option value="Impact, sans-serif">Impact</option>'
        '<option value="Segoe Print, cursive">Segoe Print</option></select>'
        '<button id="ovsmall" title="texto do quadro menor">a&minus;</button>'
        '<button id="ovbig" title="texto do quadro maior">a+</button>'
        '<button id="ovreset" title="voltar o quadro à posição e ao texto originais">'
        "restaurar</button></div>"
        '<input id="q" type="search" placeholder="buscar texto…"><span id="hits"></span>'
        '<span class="sp"></span>'
        '<div class="grp"><button id="copyall">copiar capítulo</button>'
        '<button id="save">baixar .txt</button></div>'
        '<span class="legend"><span><span class="dot"></span> pendente de revisão</span>'
        '<span><span class="dot bad"></span> não traduzido</span>'
        "<span>imagem original, não alterada</span></span></div>"
    )
    sections = []
    for block in blocks:
        boxes = "".join(
            f'<div class="box{_flags(block, n)}" data-n="{n}" '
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
            f'<div class="pname">{e(block.path)}</div>'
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
