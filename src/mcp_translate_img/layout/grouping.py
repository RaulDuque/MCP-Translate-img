"""Agrupamento heurístico de linhas e ordem de leitura.

**Isto não é detecção de balões.** A heurística junta linhas OCR próximas e
alinhadas, que *provavelmente* pertencem ao mesmo bloco de texto. Dois balões
encostados podem ser fundidos, e um balão com linhas muito espaçadas pode ser
dividido. O resultado é marcado com ``method="heuristic_proximity_v1"``.

Regras (``heuristic_proximity_v1``):

* Orientação da linha: vertical se a altura for maior que 1,5x a largura e
  houver 2 ou mais caracteres. Caso contrário, horizontal.
* Duas linhas horizontais se unem se:
  - a distância vertical entre elas for ≤ 0,8x a menor altura;
  - a sobreposição horizontal for ≥ 30% da menor largura, ou os centros
    horizontais estiverem a no máximo metade da maior largura;
  - a razão entre as alturas for ≤ 2.
* Colunas verticais seguem a regra simétrica (eixos trocados).
* Linhas de orientações diferentes nunca se unem.
* Dentro do grupo: horizontais de cima para baixo; verticais da direita para
  a esquerda (convenção do japonês e do chinês verticais).
* Entre grupos: faixas de cima para baixo. Dentro de cada faixa, da esquerda
  para a direita (``ltr``, ocidental) ou da direita para a esquerda (``rtl``,
  mangá).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from mcp_translate_img.models import BoundingBox, TextGroup, TextRegion

GROUPING_METHOD = "heuristic_proximity_v1"
_VERTICAL_RATIO = 1.5
_MAX_GAP = 0.8
_MIN_OVERLAP = 0.3
_MAX_SIZE_RATIO = 2.0
_ROW_OVERLAP = 0.5


@dataclass(frozen=True, slots=True)
class GroupingResult:
    regions: tuple[TextRegion, ...]
    groups: tuple[TextGroup, ...]


def region_orientation(region: TextRegion) -> str:
    box = region.bbox
    chars = len(region.text.strip())
    if box.height > _VERTICAL_RATIO * box.width and chars >= 2:
        return "vertical"
    return "horizontal"


def _overlap(a0: int, a1: int, b0: int, b1: int) -> int:
    return max(0, min(a1, b1) - max(a0, b0))


def _should_join(a: TextRegion, b: TextRegion) -> bool:
    if a.orientation != b.orientation:
        return False
    ba, bb = a.bbox, b.bbox
    if a.orientation == "horizontal":
        # Eixo "de empilhamento" = y; eixo "de alinhamento" = x.
        size_a, size_b = ba.height, bb.height
        top, bottom = (ba, bb) if ba.y <= bb.y else (bb, ba)
        gap = bottom.y - (top.y + top.height)
        across = _overlap(ba.x, ba.x + ba.width, bb.x, bb.x + bb.width)
        min_len, max_len = min(ba.width, bb.width), max(ba.width, bb.width)
        center_delta = abs((ba.x + ba.width / 2) - (bb.x + bb.width / 2))
    else:
        size_a, size_b = ba.width, bb.width
        left, right = (ba, bb) if ba.x <= bb.x else (bb, ba)
        gap = right.x - (left.x + left.width)
        across = _overlap(ba.y, ba.y + ba.height, bb.y, bb.y + bb.height)
        min_len, max_len = min(ba.height, bb.height), max(ba.height, bb.height)
        center_delta = abs((ba.y + ba.height / 2) - (bb.y + bb.height / 2))
    small, large = min(size_a, size_b), max(size_a, size_b)
    if large > _MAX_SIZE_RATIO * small:
        return False
    if gap > _MAX_GAP * small:
        return False
    aligned = across >= _MIN_OVERLAP * min_len or center_delta <= max_len / 2
    return aligned


def _union_bbox(boxes: Sequence[BoundingBox]) -> BoundingBox:
    x0 = min(b.x for b in boxes)
    y0 = min(b.y for b in boxes)
    x1 = max(b.x + b.width for b in boxes)
    y1 = max(b.y + b.height for b in boxes)
    return BoundingBox(x0, y0, x1 - x0, y1 - y0)


def _components(regions: Sequence[TextRegion]) -> list[list[int]]:
    parent = list(range(len(regions)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(regions)):
        for j in range(i + 1, len(regions)):
            if _should_join(regions[i], regions[j]):
                parent[find(i)] = find(j)
    buckets: dict[int, list[int]] = {}
    for i in range(len(regions)):
        buckets.setdefault(find(i), []).append(i)
    return list(buckets.values())


def _order_rows(boxes: Sequence[BoundingBox], direction: str) -> list[int]:
    """Índices em ordem de leitura: faixas de cima para baixo, depois ltr/rtl."""
    order = sorted(range(len(boxes)), key=lambda i: (boxes[i].y, boxes[i].x))
    rows: list[list[int]] = []
    row_y0 = row_y1 = 0
    for i in order:
        b = boxes[i]
        if rows:
            shared = _overlap(row_y0, row_y1, b.y, b.y + b.height)
            if shared >= _ROW_OVERLAP * min(b.height, row_y1 - row_y0):
                rows[-1].append(i)
                row_y1 = max(row_y1, b.y + b.height)
                continue
        rows.append([i])
        row_y0, row_y1 = b.y, b.y + b.height
    result: list[int] = []
    for row in rows:
        row.sort(
            key=lambda i: boxes[i].x + boxes[i].width / 2,
            reverse=(direction == "rtl"),
        )
        result.extend(row)
    return result


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (
        0x3000 <= code <= 0x30FF  # pontuação CJK, hiragana, katakana
        or 0x3400 <= code <= 0x9FFF  # Han
        or 0xAC00 <= code <= 0xD7AF  # Hangul (sílabas)
        or 0xFF00 <= code <= 0xFFEF  # largura total
    )


def join_lines(lines: Sequence[str]) -> str:
    """Junta linhas de um bloco num texto corrido.

    Entre dois caracteres CJK não entra espaço (japonês e chinês não separam
    palavras). Nos demais casos entra um espaço. Coreano usa espaços entre
    palavras, mas uma quebra de linha no meio da palavra é rara em balões, então
    o espaço é mantido.
    """
    result = ""
    for line in (s.strip() for s in lines):
        if not line:
            continue
        if result and not (_is_cjk(result[-1]) and _is_cjk(line[0]) and not _is_hangul(line[0])):
            result += " "
        result += line
    return result


def _is_hangul(ch: str) -> bool:
    return 0xAC00 <= ord(ch) <= 0xD7AF


def group_regions(regions: Sequence[TextRegion], *, direction: str = "ltr") -> GroupingResult:
    """Agrupa linhas OCR e define a ordem de leitura de grupos e linhas.

    Devolve cópias das regiões com ``orientation``, ``group_id`` e
    ``reading_order`` preenchidos. O texto, a confiança e as coordenadas ficam
    intactos.
    """
    if direction not in ("ltr", "rtl"):
        raise ValueError(f"direção de leitura inválida: {direction!r}")
    oriented = [replace(r, orientation=region_orientation(r)) for r in regions]
    components = _components(oriented)

    group_boxes = [_union_bbox([oriented[i].bbox for i in comp]) for comp in components]
    group_order = _order_rows(group_boxes, direction)

    final_regions: list[TextRegion] = []
    groups: list[TextGroup] = []
    line_counter = 0
    for g_rank, comp_index in enumerate(group_order, start=1):
        comp = components[comp_index]
        orientation = oriented[comp[0]].orientation
        if orientation == "horizontal":
            members = sorted(comp, key=lambda i: (oriented[i].bbox.y, oriented[i].bbox.x))
        else:
            members = sorted(comp, key=lambda i: (-oriented[i].bbox.x, oriented[i].bbox.y))
        group_id = f"g{g_rank:03d}"
        member_regions = []
        for i in members:
            line_counter += 1
            member_regions.append(
                replace(oriented[i], group_id=group_id, reading_order=line_counter)
            )
        final_regions.extend(member_regions)
        scores = [r.confidence for r in member_regions if r.confidence is not None]
        groups.append(
            TextGroup(
                id=group_id,
                region_ids=tuple(r.id for r in member_regions),
                bbox=group_boxes[comp_index],
                text="\n".join(r.text for r in member_regions),
                reading_order=g_rank,
                orientation=orientation,
                confidence=min(scores) if scores else None,
                method=GROUPING_METHOD,
            )
        )
    return GroupingResult(regions=tuple(final_regions), groups=tuple(groups))
