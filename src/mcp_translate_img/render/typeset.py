"""Motor tipográfico: ajuste do texto traduzido à área do balão (Ordem 004, §13).

* Medidas reais dos glifos (``FreeTypeFont.getlength``/``getbbox``), nunca
  contagem de caracteres.
* Para cada linha candidata, a largura disponível é a do **contorno real** da
  área útil naquela faixa vertical: balões ovais ganham linhas mais curtas no
  topo e na base.
* Tamanhos do máximo ao mínimo; para cada tamanho, quantidades crescentes de
  linhas; a primeira composição que cabe vence (maior fonte possível).
* Quebras só entre palavras, em quebras explícitas (``\\n``) ou, com
  ``hyphenate``, depois de hífens já existentes. Nunca se corta uma palavra.
* Se nada couber no tamanho mínimo: ``overflow`` — a unidade vai para revisão
  e **não** é desenhada. O texto aprovado nunca é resumido nem reescrito.
* Texto vertical (ja/zh) em colunas da direita para a esquerda.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFont

from mcp_translate_img.render.fonts import FontManager, FontSource
from mcp_translate_img.render.raster import Mask, mask_bbox

ImageFontT = ImageFont.FreeTypeFont


@dataclass
class Line:
    text: str
    x: int
    y: int  # topo da linha (âncora "la")
    width: int


@dataclass
class TextLayout:
    font: FontSource | None
    size: int
    lines: list[Line] = field(default_factory=list)
    line_height: int = 0
    vertical: bool = False
    fits: bool = False
    stroke_width: int = 0
    reason: str = ""
    #: 004-D §31: composição apertada (espaçamento reduzido) depois de não caber no
    #: normal; o texto é o mesmo. ``letter_spacing`` é o efetivamente usado.
    tight: bool = False
    letter_spacing: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            **({"tight": True, "letter_spacing": self.letter_spacing} if self.tight else {}),
            "font": self.font.to_dict() if self.font else None,
            "size": self.size,
            "vertical": self.vertical,
            "fits": self.fits,
            "line_height": self.line_height,
            "stroke_width": self.stroke_width,
            "lines": [{"text": ln.text, "x": ln.x, "y": ln.y, "width": ln.width}
                      for ln in self.lines],
            "reason": self.reason,
        }  # fmt: skip


@dataclass(frozen=True)
class LayoutRequest:
    text: str
    area: Mask
    chain: Sequence[str]
    min_size: int
    max_size: int
    line_spacing: float = 1.08
    letter_spacing: float = 0.0
    align: str = "center"
    stroke_ratio: float = 0.0
    language: str | None = None
    vertical: bool = False
    hyphenate: bool = False
    fixed_size: int | None = None
    explicit_lines: bool = False  # \n do texto são as quebras exatas (correção manual)
    #: 004-D §31: sem caber, tenta de novo com espaçamento apertado (sinalizado).
    tight_fallback: bool = False


#: Redução do espaço entre letras (fração do corpo) e entrelinha máxima no aperto.
TIGHT_TRACKING = 0.06
TIGHT_LINE_SPACING = 0.98


def text_width(font: ImageFontT, text: str, letter_spacing: float = 0.0) -> float:
    width = float(font.getlength(text))
    if letter_spacing and len(text) > 1:
        width += letter_spacing * (len(text) - 1)
    return width


def tokens(text: str, hyphenate: bool) -> list[list[str]]:
    """Parágrafos (quebras explícitas) → palavras (com hífens opcionais)."""
    out: list[list[str]] = []
    for para in text.split("\n"):
        words: list[str] = []
        for word in para.split():
            if hyphenate and "-" in word.strip("-"):
                pieces = word.split("-")
                words += [p + "-" for p in pieces[:-1]] + [pieces[-1]]
            else:
                words.append(word)
        out.append(words)
    return out


def _row_span(area: Mask, y1: int, y2: int, cx: int) -> tuple[int, int] | None:
    """Maior intervalo [x1, x2) livre em todas as linhas de pixels y1..y2 em volta de cx."""
    band = area[max(y1, 0) : max(y2, 0)]
    if band.shape[0] == 0 or band.shape[0] < (y2 - y1):
        return None
    cols: NDArray[np.bool_] = np.asarray(band.all(axis=0), dtype=bool)
    if not cols[cx]:
        idx = np.flatnonzero(cols)
        if not len(idx):
            return None
        cx = int(idx[np.argmin(np.abs(idx - cx))])
    left = cx
    while left > 0 and cols[left - 1]:
        left -= 1
    right = cx
    while right + 1 < len(cols) and cols[right + 1]:
        right += 1
    return left, right + 1


def _fill(
    paragraphs: list[list[str]],
    spans: list[tuple[int, int]],
    font: ImageFontT,
    spacing: float,
    pad: int,
) -> list[str] | None:
    lines: list[str] = []
    for words in paragraphs:
        current = ""
        for word in words:
            joiner = "" if current.endswith("-") or not current else " "
            trial = current + joiner + word
            index = len(lines)
            if index >= len(spans):
                return None
            limit = spans[index][1] - spans[index][0] - 2 * pad
            if text_width(font, trial, spacing) <= limit:
                current = trial
                continue
            if not current:
                return None  # uma palavra sozinha não cabe: não se corta palavra
            lines.append(current)
            index = len(lines)
            if index >= len(spans):
                return None
            limit = spans[index][1] - spans[index][0] - 2 * pad
            if text_width(font, word, spacing) > limit:
                return None
            current = word
        lines.append(current)
        if len(lines) > len(spans):
            return None
    return lines


def layout_text(request: LayoutRequest, fonts: FontManager) -> TextLayout:
    """Composição; sem caber, tenta o aperto (se permitido) e só então ``overflow``.

    O aperto nunca muda o texto, a fonte nem o tamanho mínimo: só reduz um pouco o
    espaço entre letras e a entrelinha, e o resultado fica marcado (``tight``).
    """
    normal = _layout(request, fonts)
    if normal.fits or normal.reason != "overflow" or not request.tight_fallback:
        return normal
    if request.fixed_size or request.vertical or request.explicit_lines:
        return normal
    for size in range(request.max_size, request.min_size - 1, -1):
        tracking = round(request.letter_spacing - TIGHT_TRACKING * size, 2)
        tight = replace(
            request, letter_spacing=tracking, fixed_size=size,
            line_spacing=min(request.line_spacing, TIGHT_LINE_SPACING),
        )  # fmt: skip
        found = _layout(tight, fonts)
        if found.fits:
            return replace(found, tight=True, letter_spacing=tracking)
    return normal


def _layout(request: LayoutRequest, fonts: FontManager) -> TextLayout:
    text = request.text.strip()
    source, missing, _warnings = fonts.choose(list(request.chain), text, request.language)
    if source is None:
        return TextLayout(None, 0, reason="missing_glyphs: " + "".join(missing[:20]))
    box = mask_bbox(request.area)
    if box is None or not text:
        return TextLayout(source, 0, reason="empty_area" if box is None else "empty_text")
    ys, xs = np.nonzero(request.area)
    cy, cx = int(ys.mean()), int(xs.mean())
    sizes = (
        [request.fixed_size]
        if request.fixed_size
        else list(range(request.max_size, request.min_size - 1, -1))
    )
    paragraphs = (
        [[p] for p in text.split("\n")] if request.explicit_lines else
        tokens(text, request.hyphenate)
    )  # fmt: skip
    # L57: uma composição desalinhada só é aceita se nenhuma alinhada couber com
    # até 20% a menos de fonte; nesse caso fica a de menor desvio.
    fallback: tuple[int, list[Line], int, int] | None = None
    for size in sizes:
        if fallback is not None and size < fallback[0] * 0.8:
            break
        font = fonts.load(source, size)
        pad = round(size * request.stroke_ratio) + 1
        if request.vertical:
            vertical = _vertical(text, font, size, request, box, cx, cy, pad)
            found = None if vertical is None else (*vertical, 0)
        else:
            found = _horizontal(paragraphs, font, size, request, box, cx, cy, pad)
        if found is None:
            continue
        lines, lh, deviation = found
        if deviation <= max(2, lh // 10):
            return TextLayout(source, size, lines, lh, request.vertical, True,
                              round(size * request.stroke_ratio))  # fmt: skip
        if fallback is None or deviation < fallback[3]:
            fallback = (size, lines, lh, deviation)
    if fallback is not None:
        size, lines, lh, _deviation = fallback
        return TextLayout(source, size, lines, lh, request.vertical, True,
                          round(size * request.stroke_ratio))  # fmt: skip
    return TextLayout(source, request.min_size, reason="overflow")


def _common_axis(
    widths: Sequence[int], spans: Sequence[tuple[int, int]], cx: int, pad: int, align: str
) -> tuple[list[int], int]:
    """Posições x das linhas e o desvio do eixo comum (0 = todas no mesmo eixo).

    L57 (004-C): cada linha ficava centrada sozinha na sua faixa livre; uma faixa
    estreitada só no topo empurrava a primeira linha para fora do eixo das demais.
    Aqui, o centro é escolhido entre os que servem a **todas** as linhas.
    """
    if align == "left":
        return [s[0] + pad for s in spans], 0
    if align == "right":
        return [s[1] - pad - w for w, s in zip(widths, spans, strict=True)], 0
    lo = max(s[0] + pad + w / 2 for w, s in zip(widths, spans, strict=True))
    hi = min(s[1] - pad - w / 2 for w, s in zip(widths, spans, strict=True))
    center = min(max(float(cx), lo), hi) if lo <= hi else (lo + hi) / 2
    xs = [int(min(max(round(center - w / 2), s[0] + pad), s[1] - pad - w))
          for w, s in zip(widths, spans, strict=True)]  # fmt: skip
    return xs, 0 if lo <= hi else int(np.ceil(lo - hi))


def _tops(cy: int, total: int, box: dict[str, int], pad: int, step: int, limit: int) -> list[int]:
    """Posições verticais do bloco: centrada primeiro, depois alternando para cima e baixo."""
    low = box["y"] + pad
    high = box["y"] + box["height"] - total - pad
    if high < low:
        return [max(low, min(cy - total // 2, high))]
    first = max(low, min(cy - total // 2, high))
    out = [first]
    k = 1
    while len(out) < limit and (first - k * step >= low or first + k * step <= high):
        for top in (first + k * step, first - k * step):
            if low <= top <= high:
                out.append(top)
        k += 1
    return out[:limit]


def _horizontal(
    paragraphs: list[list[str]],
    font: ImageFontT,
    size: int,
    request: LayoutRequest,
    box: dict[str, int],
    cx: int,
    cy: int,
    pad: int,
) -> tuple[list[Line], int, int] | None:
    """Linhas, altura de linha e desvio do eixo comum (px; 0 = alinhadas)."""
    ascent, descent = font.getmetrics()
    lh = ascent + descent
    gap = round(lh * (request.line_spacing - 1.0))
    min_lines = sum(1 for p in paragraphs) if paragraphs else 1
    max_lines = max(1, (box["height"] + gap) // max(lh + gap, 1))

    def spans_at(top: int, count: int) -> list[tuple[int, int]] | None:
        found = []
        for i in range(count):
            y1 = top + i * (lh + gap) - pad
            span = _row_span(request.area, y1, y1 + lh + 2 * pad, cx)
            if span is None:
                return None
            found.append(span)
        return found

    tolerance = max(2, lh // 10)
    fallback: tuple[list[Line], int, int] | None = None
    for count in range(min_lines, max_lines + 1):
        total = count * lh + (count - 1) * gap
        best: tuple[int, int, list[Line]] | None = None
        for order, top in enumerate(_tops(cy, total, box, pad, max(2, lh // 4), 25)):
            # Só a posição centrada decide se o tamanho cabe; as outras servem apenas
            # para alinhar um bloco que já cabe (nunca para ganhar tamanho de fonte).
            spans = spans_at(top, count)
            lines = (
                None
                if spans is None
                else _fill(paragraphs, spans, font, request.letter_spacing, pad)
            )
            if spans is None or lines is None:
                if order == 0:
                    break
                continue
            # Com menos linhas que o previsto, o bloco é recentrado e as faixas
            # são medidas de novo nas posições finais (antes ficavam as antigas).
            used = len(lines)
            final_top = top + (count - used) * (lh + gap) // 2
            final_spans = spans_at(final_top, used)
            if final_spans is None:
                continue
            widths = [int(np.ceil(text_width(font, t, request.letter_spacing))) for t in lines]
            if any(w > s[1] - s[0] - 2 * pad for w, s in zip(widths, final_spans, strict=True)):
                continue
            xs, deviation = _common_axis(widths, final_spans, cx, pad, request.align)
            rows = enumerate(zip(lines, xs, widths, strict=True))
            placed = [Line(t, x, final_top + i * (lh + gap), w) for i, (t, x, w) in rows]
            if best is None or (deviation, order) < (best[0], best[1]):
                best = (deviation, order, placed)
            if deviation <= tolerance:
                break  # a posição mais central em que todas as linhas dividem o eixo
        if best is not None and best[0] <= tolerance:
            return best[2], lh, best[0]
        if best is not None and (fallback is None or best[0] < fallback[2]):
            fallback = (best[2], lh, best[0])
    return fallback


def _vertical(
    text: str,
    font: ImageFontT,
    size: int,
    request: LayoutRequest,
    box: dict[str, int],
    cx: int,
    cy: int,
    pad: int,
) -> tuple[list[Line], int] | None:
    chars = [c for c in text if not c.isspace()]
    step = round(size * request.line_spacing)
    col_w = round(size * 1.15)
    max_cols = max(1, box["width"] // col_w)
    for cols in range(1, max_cols + 1):
        per_col = -(-len(chars) // cols)
        height = per_col * step
        top = cy - height // 2
        left = cx - (cols * col_w) // 2
        ok = True
        for c in range(cols):
            x1 = left + c * col_w
            band = request.area[max(top - pad, 0) : top + height + pad, max(x1, 0) : x1 + col_w]
            if top - pad < 0 or band.shape[0] < height + 2 * pad or not band.all():
                ok = False
                break
        if not ok:
            continue
        lines: list[Line] = []
        for c in range(cols):
            column = "".join(chars[c * per_col : (c + 1) * per_col])
            # Colunas da direita para a esquerda.
            x = left + (cols - 1 - c) * col_w + (col_w - size) // 2
            lines.append(Line(column, int(x), int(top), size))
        return lines, step
    return None


@dataclass(frozen=True, slots=True)
class TextEffects:
    """Tipografia editável de efeitos sonoros e letreiros (004-D §25).

    Tudo acontece **dentro da camada de texto**: a camada continua obrigada a caber
    na área autorizada (``text_clipped`` caso contrário), e nenhum efeito amplia a
    máscara de remoção.

    * ``outline``: contorno em px (0 = o do perfil);
    * ``shadow``: deslocamento ``(dx, dy)`` e cor da sombra;
    * ``curve``: arco de -1 a 1 (fração da altura do bloco; positivo = sorriso);
    * ``perspective``: -0,6 a 0,6 (lado direito maior que o esquerdo, se positivo).
    """

    outline: int = 0
    shadow: tuple[int, int] | None = None
    shadow_color: tuple[int, int, int] = (0, 0, 0)
    curve: float = 0.0
    perspective: float = 0.0

    @property
    def active(self) -> bool:
        return bool(self.outline or self.shadow or self.curve or self.perspective)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if self.outline:
            data["outline"] = self.outline
        if self.shadow:
            color = "#{:02x}{:02x}{:02x}".format(*self.shadow_color)
            data["shadow"] = {"dx": self.shadow[0], "dy": self.shadow[1], "color": color}
        if self.curve:
            data["curve"] = round(self.curve, 3)
        if self.perspective:
            data["perspective"] = round(self.perspective, 3)
        return data


def _warp(layer: Image.Image, effects: TextEffects) -> Image.Image:
    """Curvatura e perspectiva por remapeamento do bloco de texto (sem sair da camada)."""
    import cv2
    import numpy as np

    box = layer.getbbox()
    if box is None:
        return layer
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    pad = int(abs(effects.curve) * h + abs(effects.perspective) * h / 2) + 2
    top, bottom = max(0, y0 - pad), min(layer.height, y1 + pad)
    region = np.asarray(layer.crop((x0, top, x1, bottom)))
    rh = bottom - top
    xs, ys = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(rh, dtype=np.float32))
    u = (2 * xs / max(w - 1, 1)) - 1  # -1 a 1
    cy = (y0 + y1) / 2 - top
    scale = 1 + effects.perspective * u
    lift = effects.curve * h * (1 - u * u)  # sorriso: as pontas sobem
    src_y = cy + (ys - cy + lift - effects.curve * h) / np.maximum(scale, 0.2)
    out = cv2.remap(region, xs, src_y.astype(np.float32), cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))  # fmt: skip
    result = layer.copy()
    result.paste(Image.fromarray(np.ascontiguousarray(out), "RGBA"), (x0, top))
    return result


def _with_shadow(layer: Image.Image, effects: TextEffects) -> Image.Image:
    assert effects.shadow is not None
    dx, dy = effects.shadow
    alpha = layer.getchannel("A")
    shadow = Image.new("RGBA", layer.size, (*effects.shadow_color, 0))
    moved = Image.new("L", layer.size, 0)
    moved.paste(alpha, (dx, dy))
    shadow.putalpha(moved)
    return Image.alpha_composite(shadow, layer)


def draw_layout(
    layout: TextLayout,
    fonts: FontManager,
    canvas_size: tuple[int, int],
    *,
    fill: tuple[int, int, int],
    stroke_fill: tuple[int, int, int] | None,
    letter_spacing: float = 0.0,
    rotation: float = 0.0,
    center: tuple[int, int] | None = None,
    effects: TextEffects | None = None,
) -> Image.Image:
    """Camada RGBA transparente com o texto (para composição e exportação)."""
    layer = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
    if layout.font is None or not layout.fits:
        return layer
    font = fonts.load(layout.font, layout.size)
    draw = ImageDraw.Draw(layer)
    stroke = layout.stroke_width if stroke_fill is not None else 0
    if effects is not None and effects.outline:
        stroke = effects.outline
        if stroke_fill is None:  # contorno pedido sem cor: o oposto do preenchimento
            stroke_fill = (0, 0, 0) if sum(fill) > 382 else (255, 255, 255)
    for line in layout.lines:
        if layout.vertical:
            for i, ch in enumerate(line.text):
                draw.text((line.x, line.y + i * layout.line_height), ch, font=font,
                          fill=(*fill, 255), stroke_width=stroke,
                          stroke_fill=(*(stroke_fill or fill), 255))  # fmt: skip
        elif letter_spacing:
            x = float(line.x)
            for ch in line.text:
                draw.text((x, line.y), ch, font=font, fill=(*fill, 255), stroke_width=stroke,
                          stroke_fill=(*(stroke_fill or fill), 255))  # fmt: skip
                x += float(font.getlength(ch)) + letter_spacing
        else:
            draw.text((line.x, line.y), line.text, font=font, fill=(*fill, 255),
                      stroke_width=stroke, stroke_fill=(*(stroke_fill or fill), 255))  # fmt: skip
    if effects is not None and (effects.curve or effects.perspective):
        layer = _warp(layer, effects)
    if effects is not None and effects.shadow:
        layer = _with_shadow(layer, effects)
    if rotation:
        layer = layer.rotate(rotation, resample=Image.Resampling.BICUBIC, center=center)
    return layer
