"""Páginas sintéticas próprias para os testes de renderização (Fase 4).

Tudo é desenhado na hora com as fontes embutidas do projeto (OFL); nenhuma
arte de terceiros. Cada página devolve também as unidades no formato do
``translation.json`` (regiões com retângulo e polígono exatos do texto).
"""

from __future__ import annotations

import hashlib
import io
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from mcp_translate_img.render.fonts import FontManager

FONTS = FontManager()


def font(size: int, ref: str = "noto-sans") -> ImageFont.FreeTypeFont:
    return FONTS.load(FONTS.resolve(ref), size)


@dataclass
class Bubble:
    lines: Sequence[str]
    center: tuple[int, int]
    translation: str
    size: tuple[int, int] = (300, 170)  # largura/altura do balão
    shape: str = "ellipse"  # ellipse | rect | none | burst
    fill: tuple[int, int, int] = (255, 255, 255)
    ink: tuple[int, int, int] = (0, 0, 0)
    font_size: int = 26
    font_ref: str = "noto-sans"
    region_type: str = "speech"
    emotion: str = "none"
    status: str = "translated"
    needs_review: bool = False
    angle: float = 0.0


def draw_art(page: Image.Image, kind: str) -> None:
    draw = ImageDraw.Draw(page)
    w, h = page.size
    if kind == "hatch":
        for x in range(-h, w, 36):
            draw.line([(x, 0), (x + h, h)], fill=(150, 150, 150), width=3)
    elif kind == "screentone":
        for y in range(0, h, 6):
            for x in range(0, w, 6):
                draw.ellipse([x, y, x + 2, y + 2], fill=(90, 90, 90))
    elif kind == "gradient":
        for y in range(h):
            v = 120 + int(100 * y / h)
            draw.line([(0, y), (w, y)], fill=(v, v // 2 + 60, 200 - v // 3))


def make_page(
    size: tuple[int, int],
    bubbles: Sequence[Bubble],
    *,
    art: str = "hatch",
    background: tuple[int, int, int] = (205, 205, 205),
    mode: str = "RGB",
    page_id: str = "p000000000001",
    target: str = "pt-BR",
) -> tuple[Image.Image, list[dict[str, Any]]]:
    page = Image.new("RGB", size, background)
    draw_art(page, art)
    draw = ImageDraw.Draw(page)
    units: list[dict[str, Any]] = []
    rid = 0
    for index, b in enumerate(bubbles, start=1):
        cx, cy = b.center
        bw, bh = b.size
        box = [cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2]
        if b.shape == "ellipse":
            draw.ellipse(box, fill=b.fill, outline=(0, 0, 0), width=4)
        elif b.shape == "rect":
            draw.rectangle(box, fill=b.fill, outline=(0, 0, 0), width=4)
        elif b.shape == "burst":
            pts = []
            for k in range(28):
                ang = 2 * math.pi * k / 28
                r = 1.0 if k % 2 == 0 else 0.78
                pts.append((cx + r * bw / 2 * math.cos(ang), cy + r * bh / 2 * math.sin(ang)))
            draw.polygon(pts, fill=b.fill, outline=(0, 0, 0), width=4)
        f = font(b.font_size, b.font_ref)
        metrics = [draw.textbbox((0, 0), line, font=f) for line in b.lines]
        line_h = max(m[3] - m[1] for m in metrics) + 6
        top = cy - (line_h * len(b.lines)) // 2
        regions = []
        for line, m in zip(b.lines, metrics, strict=True):
            lw = m[2] - m[0]
            x = cx - lw // 2 - m[0]
            y = top - m[1]
            polygon = None
            if b.angle:
                layer = Image.new("L", size, 0)
                ImageDraw.Draw(layer).text((x, y), line, font=f, fill=255)
                tb = draw.textbbox((x, y), line, font=f)
                layer = layer.rotate(b.angle, center=(cx, cy), resample=Image.Resampling.BICUBIC)
                page.paste(Image.new("RGB", size, b.ink), (0, 0), layer)
                bbox = layer.getbbox()
                assert bbox is not None
                rad = math.radians(b.angle)
                corners = [
                    (tb[0] - 3, tb[1] - 3),
                    (tb[2] + 3, tb[1] - 3),
                    (tb[2] + 3, tb[3] + 3),
                    (tb[0] - 3, tb[3] + 3),
                ]
                polygon = [
                    [
                        round(cx + (px - cx) * math.cos(rad) + (py - cy) * math.sin(rad)),
                        round(cy - (px - cx) * math.sin(rad) + (py - cy) * math.cos(rad)),
                    ]
                    for px, py in corners
                ]
            else:
                draw.text((x, y), line, font=f, fill=b.ink)
                tb = draw.textbbox((x, y), line, font=f)
                bbox = (tb[0], tb[1], tb[2], tb[3])
            rid += 1
            x1, y1 = max(bbox[0] - 3, 0), max(bbox[1] - 3, 0)
            x2, y2 = min(bbox[2] + 3, size[0]), min(bbox[3] + 3, size[1])
            if polygon is not None:
                x1 = min(x1, *(p[0] for p in polygon))
                y1 = min(y1, *(p[1] for p in polygon))
                x2 = max(x2, *(p[0] for p in polygon))
                y2 = max(y2, *(p[1] for p in polygon))
            regions.append({
                "id": f"r{rid:03d}",
                "bbox": {"x": x1, "y": y1, "width": x2 - x1, "height": y2 - y1},
                "polygon": polygon or [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
                "text": line,
            })  # fmt: skip
            top += line_h
        xs = [r["bbox"]["x"] for r in regions]
        ys = [r["bbox"]["y"] for r in regions]
        x2s = [r["bbox"]["x"] + r["bbox"]["width"] for r in regions]
        y2s = [r["bbox"]["y"] + r["bbox"]["height"] for r in regions]
        units.append({
            "id": f"{page_id}/g{index:03d}",
            "page_id": page_id,
            "group_id": f"g{index:03d}",
            "region_ids": [r["id"] for r in regions],
            "bbox": {"x": min(xs), "y": min(ys), "width": max(x2s) - min(xs),
                     "height": max(y2s) - min(ys)},
            "regions": regions,
            "reading_order": index,
            "orientation": "horizontal",
            "region_type": b.region_type,
            "emotion": b.emotion,
            "source_language": "en",
            "target_language": target,
            "source_text": " ".join(b.lines),
            "raw_translation": b.translation,
            "styled_translation": b.translation,
            "final_translation": None,
            "status": b.status,
            "needs_review": b.needs_review,
            "review_reasons": ["x"] if b.needs_review else [],
            "geometry_valid": True,
            "geometry_issues": [],
            "render_ready": not b.needs_review,
        })  # fmt: skip
    if mode != "RGB":
        page = page.convert(mode)
    return page, units


def png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def translation_doc(
    image: Image.Image,
    units: list[dict[str, Any]],
    *,
    path: str = "page.png",
    page_id: str = "p000000000001",
) -> dict[str, Any]:
    data = png_bytes(image)
    return {
        "schema": "mcp-translate-img/translation",
        "schema_version": "1.0",
        "page": {"id": page_id, "path": path, "chapter": ".", "sha256": sha(data),
                 "width": image.width, "height": image.height},
        "units": units,
        "orphans": [],
        "structure_issues": [],
    }  # fmt: skip


NAH = Bubble(["NAH, I'D WIN."], (260, 160), "não, eu ganharia.", size=(330, 150))
