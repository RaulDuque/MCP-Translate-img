"""Limpeza convencional do texto original (Ordem 004, §9).

O método é escolhido pelas características do fundo **em volta** da tinta
(pixels autorizados que não são tinta):

* ``uniform`` — fundo liso: preenche a tinta com a cor mediana local;
* ``gradient`` — fundo com degradê suave: ajusta um plano por canal
  (mínimos quadrados) e preenche com ele;
* ``telea`` / ``ns`` — inpainting convencional do OpenCV para fundos com
  pouca textura e áreas pequenas;
* ``ai`` — provedor de inpainting local, se configurado;
* ``preserve`` — fundo complexo sem método seguro: **nada** é alterado e a
  unidade vai para revisão (o texto original permanece).

Só os pixels da máscara de remoção mudam; canais de transparência nunca são
alterados pela limpeza.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from mcp_translate_img.render.constants import CLEAN_METHODS
from mcp_translate_img.render.inpaint import InpaintingProvider
from mcp_translate_img.render.raster import Mask, Pixels, dilate, mask_bbox

FLAT_STD = 2.0  # fundo praticamente liso: cor mediana
UNIFORM_MAX_STD = 7.0
GRADIENT_MAX_RMS = 6.0
CV_INPAINT_MAX_STD = 24.0
CV_INPAINT_MAX_PIXELS = 60_000
AI_MAX_STD = 80.0
MAX_TEXTURE_UNIFORM = 0.01  # até 1% do contexto fora da cor mediana
MAX_TEXTURE_CV = 0.02


@dataclass
class CleanResult:
    method: str
    applied: bool
    reason: str
    context_std: float
    pixels: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "applied": self.applied,
            "reason": self.reason,
            "context_std": round(self.context_std, 2),
            "pixels": self.pixels,
        }


def color_channels(pixels: Pixels) -> int:
    """Número de canais de cor (sem alfa)."""
    return {1: 1, 2: 1, 3: 3, 4: 3}[pixels.shape[2]]


def _context(authorized: Mask, removal: Mask) -> Mask:
    ring = dilate(removal, 6) & ~dilate(removal, 1)
    context = (authorized | ring) & ~dilate(removal, 1)
    return context


def texture_fraction(
    samples: np.ndarray, threshold: float = 30.0, residual: np.ndarray | None = None
) -> float:
    """Fração do contexto que foge do fundo liso/degradê (linhas, retícula, textura).

    Com ``residual`` (diferença para o plano ajustado), um degradê suave não conta
    como textura; sem ele, mede-se a distância à cor mediana.
    """
    if not len(samples):
        return 1.0
    if residual is not None and len(residual) == len(samples):
        return float(np.mean(np.sqrt((residual**2).sum(axis=1)) > threshold))
    median = np.median(samples, axis=0)
    return float(np.mean(np.sqrt(((samples - median) ** 2).sum(axis=1)) > threshold))


def _plane_residual(work: np.ndarray, context: Mask) -> np.ndarray | None:
    ys, xs = np.nonzero(context)
    if len(xs) < 12:
        return None
    design = np.column_stack([xs, ys, np.ones_like(xs)]).astype(np.float64)
    values = work[context].astype(np.float64)
    coef, *_ = np.linalg.lstsq(design, values, rcond=None)
    return np.asarray(values - design @ coef)


def _std(samples: np.ndarray) -> float:
    if not len(samples):
        return float("inf")
    median = np.median(samples, axis=0)
    return float(np.sqrt(((samples - median) ** 2).sum(axis=1)).mean())


def _plane_fill(work: np.ndarray, context: Mask, removal: Mask) -> tuple[np.ndarray, float] | None:
    ys, xs = np.nonzero(context)
    if len(xs) < 12:
        return None
    design = np.column_stack([xs, ys, np.ones_like(xs)]).astype(np.float64)
    values = work[context].astype(np.float64)
    coef, *_ = np.linalg.lstsq(design, values, rcond=None)
    residual = values - design @ coef
    rms = float(np.sqrt((residual**2).sum(axis=1).mean()))
    ty, tx = np.nonzero(removal)
    target = np.column_stack([tx, ty, np.ones_like(tx)]).astype(np.float64) @ coef
    return np.clip(np.rint(target), 0, 255), rms


def clean_unit(
    pixels: Pixels,
    authorized: Mask,
    removal: Mask,
    *,
    method: str = "auto",
    provider: InpaintingProvider | None = None,
    exclude: Mask | None = None,
) -> CleanResult:
    """Limpa a tinta de uma unidade **in place** em ``pixels`` (cópia de trabalho).

    ``exclude``: pixels que não devem ser usados como amostra de fundo.
    """
    if method not in CLEAN_METHODS:
        raise ValueError(f"método de limpeza desconhecido: {method}")
    count = int(removal.sum())
    if count == 0:
        return CleanResult("none", False, "máscara vazia", 0.0, 0)
    channels = color_channels(pixels)
    work = pixels[:, :, :channels]
    context = _context(authorized, removal)
    if exclude is not None:
        # Tinta de outros textos (ex.: linha vizinha no mesmo balão) não é fundo.
        context &= ~exclude
    samples = work[context].astype(np.float64)
    std = _std(samples)
    plane_fit = _plane_fill(work, context, removal)
    texture = texture_fraction(samples, residual=_plane_residual(work, context))
    if method == "preserve":
        return CleanResult("preserve", False, "preservação solicitada", std, 0)

    chosen = method
    if method == "auto":
        plane = plane_fit
        if std <= FLAT_STD and texture <= MAX_TEXTURE_UNIFORM:
            chosen = "uniform"
        elif plane is not None and plane[1] <= GRADIENT_MAX_RMS and texture <= MAX_TEXTURE_CV:
            chosen = "gradient"
        elif (
            std <= CV_INPAINT_MAX_STD
            and texture <= MAX_TEXTURE_CV
            and count <= CV_INPAINT_MAX_PIXELS
        ):
            chosen = "telea"
        elif provider is not None and std <= AI_MAX_STD:
            chosen = "ai"
        else:
            reason = "fundo complexo sem método seguro; original mantido"
            return CleanResult("preserve", False, reason, std, 0)

    if chosen == "uniform":
        work[removal] = np.median(work[context], axis=0).astype(np.uint8)
    elif chosen == "gradient":
        plane = _plane_fill(work, context, removal)
        if plane is None:
            return CleanResult("preserve", False, "contexto insuficiente para degradê", std, 0)
        work[removal] = plane[0].astype(np.uint8).reshape(-1, channels)
    elif chosen in ("telea", "ns"):
        _cv_inpaint(work, removal, chosen)
    elif chosen == "ai":
        if provider is None:
            return CleanResult("preserve", False, "nenhum provedor de IA configurado", std, 0)
        _ai_inpaint(work, removal, provider)
    return CleanResult(chosen, True, "", std, count)


def _crop_box(removal: Mask, pad: int) -> tuple[int, int, int, int]:
    box = mask_bbox(removal)
    assert box is not None
    h, w = removal.shape
    x1, y1 = max(box["x"] - pad, 0), max(box["y"] - pad, 0)
    x2 = min(box["x"] + box["width"] + pad, w)
    y2 = min(box["y"] + box["height"] + pad, h)
    return x1, y1, x2, y2


def _cv_inpaint(work: np.ndarray, removal: Mask, method: str) -> None:
    x1, y1, x2, y2 = _crop_box(removal, 12)
    crop = np.ascontiguousarray(work[y1:y2, x1:x2])
    mask = removal[y1:y2, x1:x2].astype(np.uint8) * 255
    flag = cv2.INPAINT_TELEA if method == "telea" else cv2.INPAINT_NS
    src = crop[:, :, 0] if crop.shape[2] == 1 else crop
    out = cv2.inpaint(src, mask, 3, flag)
    if out.ndim == 2:
        out = out[:, :, None]
    region = removal[y1:y2, x1:x2]
    work[y1:y2, x1:x2][region] = out[region]


def _ai_inpaint(work: np.ndarray, removal: Mask, provider: InpaintingProvider) -> None:
    x1, y1, x2, y2 = _crop_box(removal, 48)
    crop = np.ascontiguousarray(work[y1:y2, x1:x2])
    rgb = np.repeat(crop, 3, axis=2) if crop.shape[2] == 1 else crop
    region = removal[y1:y2, x1:x2]
    out = provider.inpaint(rgb, region)
    if out.shape != rgb.shape or out.dtype != np.uint8:
        raise ValueError("provedor de inpainting devolveu formato inesperado")
    if crop.shape[2] == 1:
        out = np.rint(out.astype(np.float64).mean(axis=2, keepdims=True)).astype(np.uint8)
    # Só dentro da máscara: qualquer alteração externa do modelo é descartada.
    work[y1:y2, x1:x2][region] = out[region]
