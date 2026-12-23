"""União virtual de imagens consecutivas (checkpoint 004-C §10 a §13).

Um balão cortado entre a imagem *A* e a seguinte *B* vira uma **unidade
virtual**:

1. **Emenda candidata**: *A* e *B* são do mesmo capítulo, consecutivas na ordem
   original, e um grupo de texto encosta na borda de baixo de *A* ou na de cima
   de *B*.
2. **Elegibilidade explícita**: as duas imagens precisam ter a mesma largura e o
   mesmo modo de cor. Se não tiverem, nada é redimensionado ou deformado: as
   unidades ficam independentes e sinalizadas (``width_mismatch``,
   ``mode_mismatch``).
3. **Janela limitada**: as últimas ``ka`` linhas de *A* mais as primeiras ``kb``
   de *B*, sem gerar a imagem inteira. A janela fica só em memória, e o seu digest
   (pixels + forma) é registrado.
4. **OCR na janela**: só os grupos que **atravessam** a linha da emenda e
   continuam um grupo encostado na borda viram unidade virtual. Leitura
   implausível ou sem continuidade fica independente e sinalizada (``uncertain``).
5. **Mapeamento**: os grupos de *A* e *B* cobertos pela unidade virtual são
   ``merged`` (saem da tradução da página, com referência à unidade virtual).

Coordenadas: ``janela_y = y_A - (altura_A - ka)`` para *A* e ``janela_y = y_B + ka``
para *B*.

**Cadeias de 3 ou mais imagens (004-D §27, §28).** Uma fala pode atravessar uma
imagem curta inteira (*A* → *B* → *C*). A cadeia só existe quando cada imagem do
meio tem grupos encostados nas **duas** bordas e cabe inteira na janela. A
janela é a cauda de *A*, as imagens do meio inteiras e o começo da última,
limitada por ``max_images`` e ``max_window_pixels`` (área = memória). Os pares
dentro de uma cadeia não são processados de novo (sem duplicação).

Este módulo não grava arquivos e não conhece o projeto. A orquestração (cache,
tradução, renderização distribuída e consistência do par) fica em
``translation/project.py`` e ``render/project.py``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import PurePosixPath
from typing import Any

import numpy as np
from numpy.typing import NDArray

from mcp_translate_img.ocr.second_pass import plausibility

VIRTUAL_VERSION = "1"
VIRTUAL_DIR = "virtual"
VIRTUAL_SUFFIX = ".virtual"


@dataclass(frozen=True, slots=True)
class VirtualSettings:
    enabled: bool = True
    #: Distância máxima (px) da borda para um grupo "encostar" nela.
    edge_px: int = 6
    #: Altura de cada lado da janela: fator x a maior altura de grupo na borda, entre os limites.
    window_factor: float = 2.5
    min_window: int = 320
    max_window: int = 1400
    #: O grupo da janela precisa passar da emenda por pelo menos isto (px) dos dois lados.
    min_cross_px: int = 3
    #: Sobreposição horizontal mínima com um grupo da borda (continuidade).
    min_x_overlap: float = 0.3
    min_plausibility: float = 0.5
    #: Fração da área do grupo da página coberta pela unidade virtual para ser absorvido.
    min_merge_cover: float = 0.3
    #: 004-D §27: cadeia com no máximo N imagens (2 = só pares, como no 004-C).
    max_images: int = 4
    #: Área máxima da janela (px): limita a memória (largura x altura da janela).
    max_window_pixels: int = 12_000_000

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class SeamPlan:
    """Janela de uma emenda: linhas de *A* e *B* (nas coordenadas de cada arquivo)."""

    width: int
    a_height: int
    b_height: int
    ka: int
    kb: int
    a_edge: tuple[str, ...]
    b_edge: tuple[str, ...]

    @property
    def seam_y(self) -> int:
        return self.ka

    @property
    def a_offset(self) -> int:
        """Somado a y de *A* dá y na janela."""
        return self.ka - self.a_height

    @property
    def b_offset(self) -> int:
        return self.ka

    def to_dict(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "seam_y": self.seam_y,
            "a_rows": [self.a_height - self.ka, self.a_height],
            "b_rows": [0, self.kb],
            "a_edge_groups": list(self.a_edge),
            "b_edge_groups": list(self.b_edge),
        }


@dataclass
class Crossing:
    """Resultado da seleção na janela."""

    groups: list[str] = field(default_factory=list)
    uncertain: list[dict[str, Any]] = field(default_factory=list)


Box = tuple[int, int, int, int]  # x, y, w, h


def _box(item: Mapping[str, Any]) -> Box:
    b = item.get("bbox") or {}
    return int(b.get("x", 0)), int(b.get("y", 0)), int(b.get("width", 0)), int(b.get("height", 0))


def edge_groups(entry: Mapping[str, Any], side: str, edge_px: int) -> list[Mapping[str, Any]]:
    """Grupos que encostam na borda ``top`` ou ``bottom`` da imagem."""
    height = int(entry.get("height", 0))
    found = []
    for group in entry.get("groups") or []:
        _x, y, _w, h = _box(group)
        if (side == "bottom" and y + h >= height - edge_px) or (side == "top" and y <= edge_px):
            found.append(group)
    return found


def plan_seam(
    a: Mapping[str, Any], b: Mapping[str, Any], settings: VirtualSettings
) -> tuple[SeamPlan | None, dict[str, Any] | None]:
    """Plano da janela de emenda, ou diagnóstico de independência (ou nada a fazer)."""
    a_edge = edge_groups(a, "bottom", settings.edge_px)
    b_edge = edge_groups(b, "top", settings.edge_px)
    if not a_edge and not b_edge:
        return None, None
    ids_a = tuple(str(g.get("id")) for g in a_edge)
    ids_b = tuple(str(g.get("id")) for g in b_edge)
    if int(a.get("width", 0)) != int(b.get("width", 0)):
        return None, {
            "status": "independent",
            "reason": "width_mismatch",
            "detail": f"larguras {a.get('width')} e {b.get('width')}: sem redimensionar",
            "flagged": {"a": list(ids_a), "b": list(ids_b)},
        }
    extent = max(_box(g)[3] for g in [*a_edge, *b_edge])
    k = int(min(settings.max_window, max(settings.min_window, extent * settings.window_factor)))
    a_h, b_h = int(a.get("height", 0)), int(b.get("height", 0))
    plan = SeamPlan(int(a["width"]), a_h, b_h, min(k, a_h), min(k, b_h), ids_a, ids_b)
    return plan, None


def window_pixels(a: NDArray[np.uint8], b: NDArray[np.uint8], plan: SeamPlan) -> NDArray[np.uint8]:
    """Janela da emenda (cópia). As duas imagens precisam de largura e canais iguais."""
    if a.shape[1:] != b.shape[1:] or a.shape[1] != plan.width:
        raise ValueError("imagens com largura ou canais diferentes não são unidas")
    if a.shape[0] != plan.a_height or b.shape[0] != plan.b_height:
        raise ValueError("dimensões diferentes das do plano da emenda")
    return np.ascontiguousarray(np.concatenate([a[a.shape[0] - plan.ka :], b[: plan.kb]], axis=0))


def pixel_digest(pixels: NDArray[np.uint8]) -> str:
    """Digest dos pixels e da forma (independe de codificação de arquivo)."""
    h = hashlib.sha256()
    h.update(repr(tuple(pixels.shape)).encode("ascii"))
    h.update(np.ascontiguousarray(pixels).tobytes())
    return h.hexdigest()


def _x_overlap(a: Box, b: Box) -> float:
    inter = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    narrow = max(1, min(a[2], b[2]))
    return max(0, inter) / narrow


def _shift(box: Box, dy: int) -> Box:
    return box[0], box[1] + dy, box[2], box[3]


def select_crossing(
    window: Mapping[str, Any],
    plan: SeamPlan,
    a: Mapping[str, Any],
    b: Mapping[str, Any],
    settings: VirtualSettings,
) -> Crossing:
    """Grupos da janela que atravessam a emenda e continuam um grupo da borda."""
    out = Crossing()
    edge_boxes = [_shift(_box(g), plan.a_offset) for g in a.get("groups") or []
                  if str(g.get("id")) in plan.a_edge]  # fmt: skip
    edge_boxes += [_shift(_box(g), plan.b_offset) for g in b.get("groups") or []
                   if str(g.get("id")) in plan.b_edge]  # fmt: skip
    seam = plan.seam_y
    for group in window.get("groups") or []:
        box = _box(group)
        top, bottom = box[1], box[1] + box[3]
        if not (top <= seam - settings.min_cross_px and bottom >= seam + settings.min_cross_px):
            continue
        gid = str(group.get("id"))
        if not any(_x_overlap(box, e) >= settings.min_x_overlap for e in edge_boxes):
            out.uncertain.append({"group_id": gid, "reason": "sem continuidade com a borda"})
            continue
        language = str((group.get("language") or {}).get("language") or "und")
        text = str(group.get("text_joined") or group.get("text") or "")
        score = plausibility(text, language)
        if score < settings.min_plausibility:
            out.uncertain.append({"group_id": gid, "reason": f"leitura implausível ({score:.2f})"})
            continue
        out.groups.append(gid)
    return out


def merged_groups(
    page: Mapping[str, Any],
    offset: int,
    virtual_boxes: Sequence[Box],
    window_height: int,
    min_cover: float,
) -> list[str]:
    """Grupos da página (coords. do arquivo) cobertos por uma unidade virtual."""
    found = []
    for group in page.get("groups") or []:
        x, y, w, h = _shift(_box(group), offset)
        if w <= 0 or h <= 0 or y + h <= 0 or y >= window_height:
            continue
        area = w * h
        for vx, vy, vw, vh in virtual_boxes:
            ix = min(x + w, vx + vw) - max(x, vx)
            iy = min(y + h, vy + vh) - max(y, vy)
            if ix > 0 and iy > 0 and ix * iy >= min_cover * area:
                found.append(str(group.get("id")))
                break
    return found


def restrict_entry(entry: Mapping[str, Any], group_ids: Iterable[str]) -> dict[str, Any]:
    """Cópia da análise da janela só com os grupos escolhidos (e as suas regiões)."""
    keep = set(group_ids)
    groups = [g for g in entry.get("groups") or [] if str(g.get("id")) in keep]
    region_ids = {str(r) for g in groups for r in g.get("region_ids") or []}
    regions = [r for r in entry.get("regions") or [] if str(r.get("id")) in region_ids]
    return {**entry, "groups": groups, "regions": regions, "has_text": bool(regions)}


def virtual_name(a_path: str, b_path: str) -> str:
    """Nome estável da página virtual: ``<pasta>/<a>+<b>.virtual``."""
    a, b = PurePosixPath(a_path), PurePosixPath(b_path)
    name = f"{a.name}+{b.name}{VIRTUAL_SUFFIX}"
    return name if str(a.parent) in ("", ".") else f"{a.parent.as_posix()}/{name}"


def boxes_of(entry: Mapping[str, Any]) -> list[Box]:
    return [_box(g) for g in entry.get("groups") or []]


# ------------------------------------------------------------------ cadeias (004-D)


@dataclass(frozen=True, slots=True)
class ChainPart:
    page_index: int
    file_rows: tuple[int, int]
    window_rows: tuple[int, int]

    @property
    def offset(self) -> int:
        """Somado a y do arquivo dá y na janela."""
        return self.window_rows[0] - self.file_rows[0]


@dataclass(frozen=True, slots=True)
class ChainPlan:
    width: int
    parts: tuple[ChainPart, ...]
    #: y das emendas na janela (entre partes consecutivas).
    seams: tuple[int, ...]
    edges: tuple[tuple[str, ...], ...]  # grupos encostados em alguma emenda, por imagem

    @property
    def height(self) -> int:
        return self.parts[-1].window_rows[1]

    def to_dict(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "seams": list(self.seams),
            "parts": [{"file_rows": list(p.file_rows), "window_rows": list(p.window_rows)}
                      for p in self.parts],
            "edge_groups": [list(e) for e in self.edges],
        }  # fmt: skip


def passes_through(entry: Mapping[str, Any], settings: VirtualSettings) -> bool:
    """Imagem do meio de uma cadeia: grupos nas duas bordas e cabe inteira na janela."""
    return (
        int(entry.get("height", 0)) <= settings.max_window
        and bool(edge_groups(entry, "top", settings.edge_px))
        and bool(edge_groups(entry, "bottom", settings.edge_px))
    )


def plan_chain(
    entries: Sequence[Mapping[str, Any]], settings: VirtualSettings
) -> tuple[ChainPlan | None, dict[str, Any] | None]:
    """Plano da janela de uma cadeia (3+ imagens), ou diagnóstico de independência."""
    n = len(entries)
    if n < 3 or n > settings.max_images:
        return None, {"status": "independent", "reason": "chain_length", "detail": f"{n} imagens"}
    if not edge_groups(entries[0], "bottom", settings.edge_px) or not edge_groups(
        entries[-1], "top", settings.edge_px
    ):
        return None, None
    if any(not passes_through(e, settings) for e in entries[1:-1]):
        return None, None
    widths = {int(e.get("width", 0)) for e in entries}
    if len(widths) != 1:
        return None, {"status": "independent", "reason": "width_mismatch",
                      "detail": f"larguras {sorted(widths)}: sem redimensionar"}  # fmt: skip
    width = widths.pop()
    ends = list(edge_groups(entries[0], "bottom", settings.edge_px))
    ends += edge_groups(entries[-1], "top", settings.edge_px)
    extent = max(_box(g)[3] for g in ends)
    k = int(min(settings.max_window, max(settings.min_window, extent * settings.window_factor)))
    first_h, last_h = int(entries[0].get("height", 0)), int(entries[-1].get("height", 0))
    ka, kb = min(k, first_h), min(k, last_h)
    spans = [(first_h - ka, first_h)]
    spans += [(0, int(e.get("height", 0))) for e in entries[1:-1]]
    spans.append((0, kb))
    total = sum(b - a for a, b in spans)
    if width * total > settings.max_window_pixels:
        detail = f"{width}x{total} px acima de {settings.max_window_pixels}"
        return None, {"status": "independent", "reason": "window_too_large", "detail": detail}
    parts, y = [], 0
    for i, (f0, f1) in enumerate(spans):
        parts.append(ChainPart(i, (f0, f1), (y, y + f1 - f0)))
        y += f1 - f0
    seams = tuple(p.window_rows[0] for p in parts[1:])
    edges = []
    for i, e in enumerate(entries):
        found = []
        if i > 0:
            found += edge_groups(e, "top", settings.edge_px)
        if i < n - 1:
            found += edge_groups(e, "bottom", settings.edge_px)
        edges.append(tuple(dict.fromkeys(str(g.get("id")) for g in found)))
    return ChainPlan(width, tuple(parts), seams, tuple(edges)), None


def chain_window(arrays: Sequence[NDArray[np.uint8]], plan: ChainPlan) -> NDArray[np.uint8]:
    """Janela da cadeia (cópia). Larguras e canais iguais; nada é redimensionado."""
    if len({a.shape[1:] for a in arrays}) != 1 or arrays[0].shape[1] != plan.width:
        raise ValueError("imagens com largura ou canais diferentes não são unidas")
    pieces = [arrays[p.page_index][p.file_rows[0] : p.file_rows[1]] for p in plan.parts]
    return np.ascontiguousarray(np.concatenate(pieces, axis=0))


def select_crossing_chain(
    window: Mapping[str, Any],
    plan: ChainPlan,
    entries: Sequence[Mapping[str, Any]],
    settings: VirtualSettings,
) -> Crossing:
    """Grupos que atravessam ao menos uma emenda e continuam um grupo de borda."""
    out = Crossing()
    edge_boxes = [
        _shift(_box(g), part.offset)
        for part, entry, ids in zip(plan.parts, entries, plan.edges, strict=True)
        for g in entry.get("groups") or [] if str(g.get("id")) in ids
    ]  # fmt: skip
    for group in window.get("groups") or []:
        box = _box(group)
        top, bottom = box[1], box[1] + box[3]
        crossed = [
            s
            for s in plan.seams
            if top <= s - settings.min_cross_px and bottom >= s + settings.min_cross_px
        ]
        if not crossed:
            continue
        gid = str(group.get("id"))
        if not any(_x_overlap(box, e) >= settings.min_x_overlap for e in edge_boxes):
            out.uncertain.append({"group_id": gid, "reason": "sem continuidade com a borda"})
            continue
        language = str((group.get("language") or {}).get("language") or "und")
        text = str(group.get("text_joined") or group.get("text") or "")
        score = plausibility(text, language)
        if score < settings.min_plausibility:
            out.uncertain.append({"group_id": gid, "reason": f"leitura implausível ({score:.2f})"})
            continue
        out.groups.append(gid)
    return out


def chain_name(paths: Sequence[str]) -> str:
    """Nome estável: ``<pasta>/<a>+<b>+<c>.virtual``."""
    first = PurePosixPath(paths[0])
    name = "+".join(PurePosixPath(p).name for p in paths) + VIRTUAL_SUFFIX
    return name if str(first.parent) in ("", ".") else f"{first.parent.as_posix()}/{name}"
