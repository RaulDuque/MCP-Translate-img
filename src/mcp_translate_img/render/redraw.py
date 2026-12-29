"""Redesenhar: a pessoa pinta na página o que deve sumir (onomatopeia sobre
personagem, marca d'água, balão sobre o cenário) e o fundo é reconstruído.

A área pintada é uma decisão explícita da pessoa: entra na máscara autorizada
da página e continua passando pela verificação de pixels (regra 17). O
preenchimento usa o provedor de inpainting configurado (local, licença
verificada); sem provedor, a reconstrução convencional do OpenCV (Telea).
Nada é baixado e nenhum serviço externo é usado.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence

import cv2
import numpy as np

from mcp_translate_img.render.clean import _ai_inpaint, _cv_inpaint, color_channels
from mcp_translate_img.render.inpaint import InpaintingProvider
from mcp_translate_img.render.raster import Mask, Pixels, empty_mask
from mcp_translate_img.render.review import RedrawStroke

#: Componentes menores que isto (pixels) são ignorados (clique acidental).
MIN_AREA = 4


def stroke_mask(strokes: Sequence[RedrawStroke], height: int, width: int) -> Mask:
    """Máscara das pinceladas, recortada à imagem."""
    canvas = np.zeros((height, width), dtype=np.uint8)
    for stroke in strokes:
        pts = [(min(max(x, 0), width - 1), min(max(y, 0), height - 1)) for x, y in stroke.points]
        for x, y in pts:
            cv2.circle(canvas, (x, y), stroke.radius, 255, thickness=-1)
        for (x0, y0), (x1, y1) in itertools.pairwise(pts):
            cv2.line(canvas, (x0, y0), (x1, y1), 255, thickness=2 * stroke.radius + 1)
    mask: Mask = canvas > 0
    if not mask.any():
        return empty_mask(height, width)
    return mask


def apply_redraw(
    work: Pixels, mask: Mask, provider: InpaintingProvider | None
) -> tuple[str, list[str]]:
    """Reconstrói ``work`` dentro de ``mask`` (no lugar). Devolve o método e alertas.

    Cada região conectada é preenchida separadamente, para o recorte enviado ao
    modelo ficar pequeno. Falha do provedor cai para o Telea, com alerta.
    """
    alerts: list[str] = []
    count, labels = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)
    channels = color_channels(work)
    color = np.ascontiguousarray(work[:, :, :channels])
    method = "ai" if provider is not None else "telea"
    for label in range(1, int(count)):
        region: Mask = np.asarray(labels) == label
        if int(region.sum()) < MIN_AREA:
            continue
        if provider is not None:
            try:
                _ai_inpaint(color, region, provider)
                continue
            except Exception as exc:  # qualquer falha do modelo cai no Telea
                alerts.append(f"redraw_ai_failed: {type(exc).__name__}")
                method = "telea"
        _cv_inpaint(color, region, "telea")
    work[:, :, :channels] = color
    return method, alerts
