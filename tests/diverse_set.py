"""Conjunto D (F4-01): páginas variadas, sintéticas e publicáveis, com gabarito.

Gera, de forma determinística, páginas que imitam formatos diferentes de
quadrinhos: mangá P&B, webtoon longo colorido, HQ ocidental com quadros e
tirinha. Variam o tipo de balão, o fundo do balão, o estilo do texto, as
degradações e o idioma de origem. Todo o texto é inventado. A arte é feita de
formas geométricas e as fontes latinas são as embutidas (OFL). As fontes CJK vêm
do sistema e são usadas só para **gerar** localmente, nunca distribuídas. Sem
fonte, o idioma é pulado e isso fica registrado.

Cada página tem um gabarito por item: texto, caixa da tinta, caixa do balão e
etiquetas por eixo. Ele mede detecção, OCR, tradução e cobertura **por
categoria** (``scripts/eval_diverse.py``).
"""

from __future__ import annotations

import io
import math
import random
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from mcp_translate_img.render.fonts import FontManager

# ------------------------------------------------------------------ eixos

FORMATS = ("manga", "webtoon", "comic", "strip")
BUBBLES = ("ellipse", "rect", "cloud", "burst", "narration", "none")
BUBBLE_BGS = ("white", "color", "gradient", "screentone", "noise", "dark")
TEXT_STYLES = ("dark", "colored", "outlined", "small", "large", "rotated", "light")
DEGRADATIONS = ("none", "jpeg85", "jpeg60", "scale07", "scale14", "noise")
LANGUAGES = ("en", "es", "pt-BR", "ja", "ko", "zh")

#: Itens "padrão": balão comum com fundo claro e liso ou degradê suave, texto
#: legível e sem degradação pesada. A meta de cobertura ≥ 90% vale para eles
#: (docs/proximos-passos/FASE_4.md, critério 2).
STANDARD = {
    "bubble": {"ellipse", "rect", "cloud", "narration"},
    "bubble_bg": {"white", "color", "gradient"},
    "text_style": {"dark", "colored", "large"},
    "degradation": {"none", "jpeg85"},
}

#: Frases inventadas (curtas, estilo diálogo e narração).
PHRASES: dict[str, tuple[str, ...]] = {
    "en": (
        "WHERE ARE YOU GOING?", "WAIT FOR ME!", "I TOLD YOU SO.", "THE DOOR IS LOCKED.",
        "WE HAVE NO TIME LEFT.", "Look at the sky tonight.", "Did you bring the map?",
        "THIS IS MY CHANCE!", "Stay behind me.", "IT'S TOO QUIET HERE...",
        "The train leaves at noon.", "I WILL FIND A WAY.", "Don't touch that button!",
        "WHO LEFT THE LIGHTS ON?", "We should rest for a while.", "THAT WAS CLOSE!",
        "Thank you for waiting.", "Meanwhile, at the old harbor...", "THE NEXT MORNING",
        "ARE YOU HUNGRY?", "Keep your voice down.", "I CAN'T SEE ANYTHING!",
        "Tomorrow we leave the city.", "HE IS STRONGER THAN BEFORE.",
    ),
    "es": (
        "¿A DÓNDE VAS?", "¡ESPÉRAME!", "La puerta está cerrada.", "NO TENEMOS TIEMPO.",
        "¿Trajiste el mapa?", "Quédate detrás de mí.", "El tren sale al mediodía.",
        "GRACIAS POR ESPERAR.", "¡ESO ESTUVO CERCA!", "Mientras tanto, en el puerto...",
        "¿TIENES HAMBRE?", "Habla más bajo.",
    ),
    "pt-BR": (
        "AONDE VOCÊ VAI?", "ESPERE POR MIM!", "A porta está trancada.", "NÃO TEMOS TEMPO.",
        "Você trouxe o mapa?", "Fique atrás de mim.", "O trem sai ao meio-dia.",
        "OBRIGADO POR ESPERAR.", "ESSA FOI POR POUCO!", "Enquanto isso, no porto...",
        "VOCÊ ESTÁ COM FOME?", "Fale mais baixo.",
    ),
    "ja": (
        "どこへ行くの？", "待って！", "ドアが閉まっている。", "時間がない。",
        "地図を持ってきた？", "私の後ろにいて。", "電車は正午に出る。",
        "待ってくれてありがとう。", "危なかった！", "その頃、港では…",
    ),
    "ko": (
        "어디 가?", "기다려!", "문이 잠겨 있어.", "시간이 없어.", "지도 가져왔어?",
        "내 뒤에 있어.", "기차는 정오에 떠나.", "기다려 줘서 고마워.", "큰일 날 뻔했어!",
        "그 무렵, 항구에서는...",
    ),
    "zh": (
        "你要去哪里？", "等等我！", "门锁上了。", "我们没有时间了。", "你带地图了吗？",
        "待在我后面。", "火车中午出发。", "谢谢你等我。", "好险！", "与此同时，在港口……",
    ),
}  # fmt: skip

LATIN_FONTS = ("comic-neue-bold", "comic-neue-regular", "bangers", "noto-sans")
#: Fontes CJK procuradas no sistema (só para gerar; nunca distribuídas).
CJK_FONTS: dict[str, tuple[str, ...]] = {
    "ja": ("YuGothB.ttc", "msgothic.ttc", "NotoSansCJK-Bold.ttc", "NotoSansCJK-Regular.ttc"),
    "ko": ("malgunbd.ttf", "malgun.ttf", "NotoSansCJK-Bold.ttc", "NotoSansCJK-Regular.ttc"),
    "zh": ("msyhbd.ttc", "msyh.ttc", "NotoSansCJK-Bold.ttc", "NotoSansCJK-Regular.ttc"),
}
FONT_DIRS = (
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/opentype/noto"),
    Path("/usr/share/fonts/noto-cjk"),
    Path("/System/Library/Fonts"),
)

_FONTS = FontManager()


def cjk_font_path(lang: str) -> Path | None:
    for name in CJK_FONTS.get(lang, ()):
        for folder in FONT_DIRS:
            path = folder / name
            if path.is_file():
                return path
    return None


def available_languages() -> tuple[list[str], dict[str, str]]:
    """Idiomas que dá para gerar aqui e o motivo dos pulados."""
    ok, skipped = [], {}
    for lang in LANGUAGES:
        if lang in CJK_FONTS and cjk_font_path(lang) is None:
            skipped[lang] = "sem fonte CJK no sistema"
        else:
            ok.append(lang)
    return ok, skipped


def load_font(lang: str, ref: str, size: int) -> ImageFont.FreeTypeFont:
    if lang in CJK_FONTS:
        path = cjk_font_path(lang)
        assert path is not None
        return ImageFont.truetype(str(path), size)
    return _FONTS.load(_FONTS.resolve(ref), size)


# ------------------------------------------------------------------ modelo


@dataclass
class Item:
    """Um texto da página (gabarito)."""

    text: str
    lines: list[str]
    lang: str
    bubble: str
    bubble_bg: str
    text_style: str
    font_ref: str
    font_size: int
    angle: float = 0.0
    text_bbox: list[int] = field(default_factory=list)  # x, y, largura, altura
    bubble_bbox: list[int] = field(default_factory=list)


@dataclass
class PageSpec:
    rel: str  # caminho relativo dentro da pasta do idioma
    lang: str
    format: str
    degradation: str
    seed: int
    items: list[Item]


def wrap(text: str, lang: str, width: int) -> list[str]:
    if lang in ("ja", "zh"):
        step = max(4, width // 2)
        lines = [text[i : i + step] for i in range(0, len(text), step)]
        if len(lines) > 1 and len(lines[-1]) <= 2:  # pontuação sozinha na última linha
            tail = lines.pop()
            lines[-1] += tail
        return lines
    if lang == "ko":
        width = max(5, width // 2)
    words, lines, line = text.split(), [], ""
    for word in words:
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return [*lines, line] if line else lines


# ------------------------------------------------------------------ desenho


def _palette(rng: random.Random, light: bool) -> tuple[int, int, int]:
    base = 200 if light else 40
    spread = 55 if light else 80
    return tuple(base + rng.randrange(spread) for _ in range(3))  # type: ignore[return-value]


def _art(draw: ImageDraw.ImageDraw, rng: random.Random, box: tuple[int, int, int, int],
         color: bool) -> None:  # fmt: skip
    """Arte genérica: formas, hachura, retícula e linhas de velocidade."""
    x0, y0, x1, y1 = box
    kind = rng.choice(("shapes", "hatch", "screentone", "speed"))
    bg = _palette(rng, True) if color else (235, 235, 235)
    draw.rectangle(box, fill=bg)
    if kind == "hatch":
        for x in range(x0 - (y1 - y0), x1, 14):
            draw.line([(x, y1), (x + (y1 - y0), y0)], fill=(150, 150, 150), width=2)
    elif kind == "screentone":
        for y in range(y0, y1, 7):
            for x in range(x0 + (y // 7 % 2) * 3, x1, 7):
                draw.ellipse([x, y, x + 2, y + 2], fill=(110, 110, 110))
    elif kind == "speed":
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        for k in range(48):
            ang = 2 * math.pi * k / 48
            r = max(x1 - x0, y1 - y0)
            draw.line([(cx + 0.35 * r * math.cos(ang), cy + 0.35 * r * math.sin(ang)),
                       (cx + r * math.cos(ang), cy + r * math.sin(ang))],
                      fill=(70, 70, 70), width=2)  # fmt: skip
    for _ in range(rng.randrange(3, 7)):
        w, h = rng.randrange(40, 220), rng.randrange(40, 220)
        x, y = rng.randrange(x0, max(x0 + 1, x1 - 20)), rng.randrange(y0, max(y0 + 1, y1 - 20))
        fill = _palette(rng, False) if color else (rng.randrange(60, 160),) * 3
        shape = [x, y, min(x + w, x1), min(y + h, y1)]
        if shape[2] <= shape[0] or shape[3] <= shape[1]:
            continue
        if rng.random() < 0.5:
            draw.ellipse(shape, fill=fill, outline=(20, 20, 20), width=3)
        else:
            draw.rectangle(shape, fill=fill, outline=(20, 20, 20), width=3)
    draw.rectangle(box, outline=(0, 0, 0), width=5)


def _shape_mask(kind: str, size: tuple[int, int], rng: random.Random) -> Image.Image:
    w, h = size
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    if kind in ("ellipse", "none"):
        d.ellipse([0, 0, w - 1, h - 1], fill=255)
    elif kind in ("rect", "narration"):
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=12 if kind == "rect" else 2, fill=255)
    elif kind == "cloud":
        d.ellipse([w * 0.08, h * 0.12, w * 0.92, h * 0.88], fill=255)
        for k in range(14):
            ang = 2 * math.pi * k / 14
            cx, cy = w / 2 + 0.40 * w * math.cos(ang), h / 2 + 0.36 * h * math.sin(ang)
            r = min(w, h) * 0.14
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    elif kind == "burst":
        pts = []
        for k in range(24):
            ang = 2 * math.pi * k / 24
            r = 0.5 if k % 2 == 0 else 0.36 + rng.random() * 0.05
            pts.append((w / 2 + r * w * math.cos(ang), h / 2 + r * h * math.sin(ang)))
        d.polygon(pts, fill=255)
    return mask


def _noise(size: tuple[int, int], sigma: float, rng: random.Random) -> Image.Image:
    """Ruído gaussiano em torno de 128, com semente (``Image.effect_noise`` não tem)."""
    values = np.random.default_rng(rng.randrange(1 << 30)).normal(128, sigma, (size[1], size[0]))
    return Image.fromarray(np.clip(values, 0, 255).astype(np.uint8)).convert("RGB")


def _fill(kind: str, size: tuple[int, int], rng: random.Random) -> Image.Image:
    w, h = size
    if kind == "white":
        return Image.new("RGB", size, (255, 255, 255))
    if kind == "color":
        return Image.new("RGB", size, _palette(rng, True))
    if kind == "dark":
        return Image.new("RGB", size, (20 + rng.randrange(25), 20 + rng.randrange(25), 40))
    if kind == "gradient":
        a, b = _palette(rng, True), _palette(rng, True)
        img = Image.new("RGB", size)
        d = ImageDraw.Draw(img)
        for y in range(h):
            t = y / max(1, h - 1)
            d.line([(0, y), (w, y)], fill=tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3)))
        return img
    if kind == "screentone":
        img = Image.new("RGB", size, (255, 255, 255))
        d = ImageDraw.Draw(img)
        for y in range(0, h, 5):
            for x in range((y // 5 % 2) * 2, w, 5):
                d.point([(x, y), (x + 1, y)], fill=(185, 185, 185))
        return img
    # noise: papel com textura fina
    img = _noise(size, 18, rng)
    return Image.blend(Image.new("RGB", size, (250, 248, 240)), img, 0.18)


def _text_layer(item: Item, rng: random.Random) -> tuple[Image.Image, Image.Image]:
    """Camadas da tinta (RGBA) e do alfa, já giradas quando o estilo é ``rotated``."""
    font = load_font(item.lang, item.font_ref, item.font_size)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    metrics = [probe.textbbox((0, 0), line, font=font, stroke_width=3) for line in item.lines]
    line_h = int(max(m[3] - m[1] for m in metrics)) + item.font_size // 5
    width = int(max(m[2] - m[0] for m in metrics)) + 12
    height = line_h * len(item.lines) + 12
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    ink: tuple[int, int, int] = (10, 10, 10)
    stroke, stroke_fill = 0, (0, 0, 0)
    if item.text_style == "colored":
        ink = rng.choice(((170, 20, 30), (20, 60, 160), (20, 110, 40), (120, 30, 140)))
    elif item.text_style == "light":
        ink = (250, 250, 250)
    elif item.text_style == "outlined":
        ink, stroke, stroke_fill = (255, 255, 255), 3, (0, 0, 0)
    for k, (line, m) in enumerate(zip(item.lines, metrics, strict=True)):
        x = (width - (m[2] - m[0])) // 2 - m[0]
        d.text((x, 6 + k * line_h - m[1]), line, font=font, fill=ink,
               stroke_width=stroke, stroke_fill=stroke_fill)  # fmt: skip
    if item.angle:
        layer = layer.rotate(item.angle, expand=True, resample=Image.Resampling.BICUBIC)
    return layer, layer.getchannel("A")


def _bubble_size(item: Item, text: Image.Image) -> tuple[int, int]:
    tw, th = text.size
    factor = {"ellipse": (1.55, 1.9), "cloud": (1.75, 2.1), "burst": (1.9, 2.3),
              "rect": (1.25, 1.45), "narration": (1.2, 1.35), "none": (1.0, 1.0)}  # fmt: skip
    fx, fy = factor[item.bubble]
    return max(60, round(tw * fx)), max(50, round(th * fy))


# ------------------------------------------------------------------ páginas


Box = tuple[int, int, int, int]


def _panels(fmt: str, rng: random.Random) -> tuple[tuple[int, int], list[Box]]:
    if fmt == "manga":
        w, h = 1000, 1400
        rows = [(30, 470), (490, 930), (950, 1370)]
        cols_by_row = [((30, 480), (500, 970)), ((30, 970),), ((30, 600), (620, 970))]
        return (w, h), [(c0, r0, c1, r1) for (r0, r1), cols in zip(rows, cols_by_row, strict=True)
                        for c0, c1 in cols]  # fmt: skip
    if fmt == "webtoon":
        w, h = 800, 4800
        return (w, h), [(0, y, w, y + 900) for y in range(0, h, 1200)]
    if fmt == "comic":
        w, h = 1300, 2000
        return (w, h), [(40, 40, 640, 700), (660, 40, 1260, 700), (40, 720, 1260, 1300),
                        (40, 1320, 760, 1960), (780, 1320, 1260, 1960)]  # fmt: skip
    w, h = 2100, 720
    return (w, h), [(30, 30, 690, 690), (720, 30, 1380, 690), (1410, 30, 2070, 690)]


def _place(page: Image.Image, item: Item, panel: tuple[int, int, int, int],
           rng: random.Random, taken: list[tuple[int, int, int, int]]) -> bool:  # fmt: skip
    """Desenha balão e texto dentro do quadro, sem encostar em outro item."""
    while True:
        text, alpha = _text_layer(item, rng)
        bw, bh = _bubble_size(item, text)
        px0, py0, px1, py1 = panel
        if bw <= px1 - px0 - 30 and bh <= py1 - py0 - 30:
            break
        if item.font_size <= 14:
            return False
        item.font_size = max(14, int(item.font_size * 0.85))
    for _ in range(40):
        x = rng.randrange(px0 + 15, px1 - bw - 14)
        y = rng.randrange(py0 + 15, py1 - bh - 14)
        box = (x - 8, y - 8, x + bw + 8, y + bh + 8)
        if all(box[2] <= t[0] or box[0] >= t[2] or box[3] <= t[1] or box[1] >= t[3]
               for t in taken):  # fmt: skip
            break
    else:
        return False
    taken.append(box)
    if item.bubble != "none":
        pad = 4
        shape = _shape_mask(item.bubble, (bw, bh), rng)
        mask = Image.new("L", (bw + 2 * pad, bh + 2 * pad), 0)
        mask.paste(shape, (pad, pad))
        width = 2 if item.bubble == "narration" else 3
        outline = mask.filter(ImageFilter.MaxFilter(2 * width + 1))
        page.paste((0, 0, 0), (x - pad, y - pad), outline)
        page.paste(_fill(item.bubble_bg, mask.size, rng), (x - pad, y - pad), mask)
    tx = x + (bw - text.width) // 2
    ty = y + (bh - text.height) // 2
    page.paste(text, (tx, ty), alpha)
    ink = alpha.getbbox()
    assert ink is not None
    item.text_bbox = [tx + ink[0], ty + ink[1], ink[2] - ink[0], ink[3] - ink[1]]
    item.bubble_bbox = [x, y, bw, bh]
    return True


def _make_item(rng: random.Random, lang: str, text: str, hard: int | None) -> Item:
    """Um item padrão (``hard=None``: valores de ``STANDARD``) ou difícil.

    Os difíceis percorrem os eixos em ciclos independentes (índice ``hard``), para
    que todo valor apareça várias vezes.
    """
    if hard is None:
        bubble = rng.choice(sorted(STANDARD["bubble"]))
        bg = rng.choice(sorted(STANDARD["bubble_bg"]))
        style = rng.choice(sorted(STANDARD["text_style"]))
    else:
        bubble = BUBBLES[hard % len(BUBBLES)]
        bg = BUBBLE_BGS[(hard // len(BUBBLES) + hard) % len(BUBBLE_BGS)]
        style = TEXT_STYLES[(hard + hard // len(TEXT_STYLES)) % len(TEXT_STYLES)]
    if style == "light":
        bg = "dark"
    elif bg == "dark":
        style = "light"
    if bubble == "none":
        bg = "none"
        if style in ("dark", "light", "colored"):
            style = "outlined"
    if bubble == "narration" and bg == "white":
        bg = "color"
    size = {"small": 15, "large": 44}.get(style, rng.choice((22, 26, 30)))
    lines = wrap(text, lang, 14 if size < 40 else 10)
    angle = rng.choice((-9.0, -6.0, 6.0, 9.0)) if style == "rotated" else 0.0
    return Item(text, lines, lang, bubble, bg, style, rng.choice(LATIN_FONTS), size, angle)


#: Degradações pesadas: uma página em cada três.
_HEAVY = ("jpeg60", "scale07", "scale14", "noise")


def plan(languages: list[str], seed: int = 7) -> list[PageSpec]:
    """Plano determinístico. Inglês: os quatro formatos, 6 páginas cada (2 com
    degradação pesada), 60% dos itens padrão. Outros idiomas: 2 páginas (HQ e
    mangá), 70% dos itens padrão."""
    rng = random.Random(seed)
    specs: list[PageSpec] = []
    heavy = hard = 0
    for lang in languages:
        main = lang == "en"
        formats = FORMATS if main else ("comic", "manga")
        pages_per_format = 6 if main else 1
        phrases = list(PHRASES[lang])
        rng.shuffle(phrases)
        cursor = 0
        for fmt in formats:
            for n in range(pages_per_format):
                if n % 3 == 0:
                    deg = "none"
                elif n % 3 == 1:
                    deg = "jpeg85"
                else:
                    deg = _HEAVY[heavy % len(_HEAVY)]
                    heavy += 1
                items = []
                for _ in range(5 if fmt != "strip" else 3):
                    text = phrases[cursor % len(phrases)]
                    cursor += 1
                    if rng.random() < (0.6 if main else 0.7):
                        items.append(_make_item(rng, lang, text, None))
                    else:
                        items.append(_make_item(rng, lang, text, hard))
                        hard += 1
                ext = "jpg" if deg.startswith("jpeg") else "png"
                specs.append(PageSpec(f"{fmt}/{n + 1:02d}.{ext}", lang, fmt, deg,
                                      rng.randrange(1 << 30), items))  # fmt: skip
    return specs


def render_page(spec: PageSpec) -> tuple[Image.Image, list[Item]]:
    rng = random.Random(spec.seed)
    size, panels = _panels(spec.format, rng)
    color = spec.format != "manga"
    page = Image.new("RGB", size, (255, 255, 255) if spec.format != "webtoon" else (240, 244, 250))
    for panel in panels:
        # Arte desenhada num recorte do quadro: nada vaza para a margem da página.
        x0, y0, x1, y1 = panel
        tile = Image.new("RGB", (x1 - x0, y1 - y0))
        _art(ImageDraw.Draw(tile), rng, (0, 0, x1 - x0 - 1, y1 - y0 - 1), color)
        page.paste(tile, (x0, y0))
    placed: list[Item] = []
    taken: list[tuple[int, int, int, int]] = []
    for k, item in enumerate(spec.items):
        if _place(page, item, panels[k % len(panels)], rng, taken):
            placed.append(item)
    if not color:
        page = page.convert("L").convert("RGB")
    return _degrade(page, placed, spec.degradation, rng)


def _degrade(page: Image.Image, items: list[Item], kind: str,
             rng: random.Random) -> tuple[Image.Image, list[Item]]:  # fmt: skip
    if kind in ("scale07", "scale14"):
        f = 0.7 if kind == "scale07" else 1.4
        page = page.resize((round(page.width * f), round(page.height * f)),
                           Image.Resampling.LANCZOS)  # fmt: skip
        for item in items:
            item.text_bbox = [round(v * f) for v in item.text_bbox]
            item.bubble_bbox = [round(v * f) for v in item.bubble_bbox]
            item.font_size = round(item.font_size * f)
    elif kind == "noise":
        noise = _noise(page.size, 10, rng)
        page = Image.blend(page, noise, 0.06)
    return page, items


def encode(page: Image.Image, spec: PageSpec) -> bytes:
    buffer = io.BytesIO()
    if spec.degradation.startswith("jpeg"):
        page.save(buffer, "JPEG", quality=int(spec.degradation[4:]))
    else:
        page.save(buffer, "PNG")
    return buffer.getvalue()


def is_standard(item: Item, degradation: str) -> bool:
    return (item.bubble in STANDARD["bubble"] and item.bubble_bg in STANDARD["bubble_bg"]
            and item.text_style in STANDARD["text_style"]
            and degradation in STANDARD["degradation"])  # fmt: skip


def generate(root: Path, languages: list[str] | None = None, seed: int = 7) -> dict[str, Any]:
    """Grava as páginas em ``root/<idioma>/<formato>/NN.ext`` e devolve o gabarito."""
    ok, skipped = available_languages()
    chosen = [lang for lang in (languages or ok) if lang in ok]
    for lang in languages or ():
        if lang not in ok and lang not in skipped:
            raise ValueError(f"idioma desconhecido: {lang}")
    pages = []
    unplaced = 0
    for spec in plan(chosen, seed):
        planned = len(spec.items)
        image, items = render_page(spec)
        unplaced += planned - len(items)
        target = root / spec.lang / spec.rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(encode(image, spec))
        pages.append({
            "lang": spec.lang, "rel": spec.rel, "format": spec.format,
            "degradation": spec.degradation, "width": image.width, "height": image.height,
            "items": [{**asdict(i), "standard": is_standard(i, spec.degradation)}
                      for i in items],
        })  # fmt: skip
    return {
        "schema": "mcp-translate-img/diverse-set",
        "schema_version": "1.0",
        "seed": seed,
        "languages": chosen,
        "skipped_languages": {k: v for k, v in skipped.items() if k not in chosen},
        "unplaced_items": unplaced,
        "pages": pages,
    }


def _overlap(a: dict[str, int], b: list[int]) -> float:
    """Fração da caixa ``a`` (unidade do OCR) que cai dentro de ``b`` (gabarito)."""
    w = min(a["x"] + a["width"], b[0] + b[2]) - max(a["x"], b[0])
    h = min(a["y"] + a["height"], b[1] + b[3]) - max(a["y"], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return (w * h) / max(1, a["width"] * a["height"])


def match_target(items: list[dict[str, Any]], units: list[dict[str, Any]],
                 pad: int = 12) -> dict[int, list[int]]:  # fmt: skip
    """Cada unidade do OCR vai para o item cuja caixa de tinta (com folga) mais a cobre.

    Exige ao menos 50% da unidade dentro da caixa. Unidades sem item ficam de fora.
    """
    matched: dict[int, list[int]] = {}
    for u_index, unit in enumerate(units):
        best, score = None, 0.5
        for i_index, item in enumerate(items):
            x, y, w, h = item["text_bbox"]
            value = _overlap(unit["bbox"], [x - pad, y - pad, w + 2 * pad, h + 2 * pad])
            if value >= score:
                best, score = i_index, value
        if best is not None:
            matched.setdefault(best, []).append(u_index)
    return matched


if __name__ == "__main__":  # pragma: no cover - uso manual
    import json

    out = Path(sys.argv[1])
    truth = generate(out, sys.argv[2:] or None)
    (out / "gabarito.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), "utf-8")
    print(f"{len(truth['pages'])} páginas em {out}")
