"""Imagem de diagnóstico: cópia da página com regiões e grupos numerados.

Sempre gravada como **novo** arquivo PNG na pasta de saída; o original nunca é
aberto para escrita. Linhas OCR em azul, com contorno do polígono quando
existe. Grupos heurísticos em vermelho, com o número da ordem de leitura.
Regiões de baixa confiança em laranja.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from mcp_translate_img.models import TextGroup, TextRegion

_REGION = (30, 110, 255)
_LOW = (255, 140, 0)
_GROUP = (220, 20, 60)


def render_diagnostic(
    image: Image.Image,
    regions: Sequence[TextRegion],
    groups: Sequence[TextGroup],
    destination: Path,
    *,
    review_score: float,
) -> Path:
    canvas = image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    scale = max(1, round(min(canvas.size) / 500))
    font_size = max(18, round(min(canvas.size) / 28))
    font = ImageFont.load_default(size=font_size)
    for region in regions:
        low = region.confidence is not None and region.confidence < review_score
        color = _LOW if low else _REGION
        if region.polygon:
            draw.polygon(list(region.polygon), outline=color, width=scale)
        else:
            b = region.bbox
            draw.rectangle([b.x, b.y, b.x + b.width, b.y + b.height], outline=color, width=scale)
    for group in groups:
        b = group.bbox
        pad = 3 * scale
        draw.rectangle(
            [b.x - pad, b.y - pad, b.x + b.width + pad, b.y + b.height + pad],
            outline=_GROUP,
            width=2 * scale,
        )
        label = str(group.reading_order)
        tx, ty = max(0, b.x - pad), max(0, b.y - pad - font_size - 4)
        box = draw.textbbox((tx, ty), label, font=font)
        draw.rectangle((box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3), fill=_GROUP)
        draw.text((tx, ty), label, fill=(255, 255, 255), font=font)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as handle:  # nunca sobrescreve
        canvas.save(handle, format="PNG")
    return destination
