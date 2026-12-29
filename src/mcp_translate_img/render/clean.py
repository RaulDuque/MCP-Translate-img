"""Limpeza convencional do texto original (Ordem 004, §9).

O método é escolhido pelas características do fundo **em volta** da tinta
(pixels autorizados que não são tinta):

* ``uniform`` — fundo liso: preenche a tinta com a cor mediana local;
* ``gradient`` — fundo com degradê suave: ajusta um plano por canal
  (mínimos quadrados) e preenche com ele;
* ``pattern`` — fundo periódico (retícula, hachura, trama): cópia do pixel
  equivalente da própria trama, com autoverificação (004-D, ``pattern.py``);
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
GRADIENT_MAX_RMS = 6.0
#: Fundo de baixa variação (brilho suave, ruído de compressão) sem textura: média
#: gaussiana ponderada do fundo vizinho, para qualquer tamanho de máscara (004-B §18).
SMOOTH_MAX_STD = 8.0
CV_INPAINT_MAX_STD = 24.0
CV_INPAINT_MAX_PIXELS = 60_000
AI_MAX_STD = 80.0
MAX_TEXTURE_UNIFORM = 0.01  # até 1% do contexto fora da cor mediana
MAX_TEXTURE_CV = 0.02
#: Portão de qualidade do resultado da IA (comparado ao contexto em volta).
AI_MAX_MEAN_SHIFT = 14.0  # distância RGB entre a média preenchida e a do contexto
AI_MIN_TEXTURE_RATIO = 0.5  # textura preenchida / textura do contexto (fundo texturizado)
AI_TEXTURED_CONTEXT_STD = 8.0  # contexto acima disso é considerado texturizado
AI_HOLE_GROW = 4  # px de folga do buraco entregue à IA (cobre a franja de antialiasing)


@dataclass
class CleanResult:
    method: str
    applied: bool
    reason: str
    context_std: float
    pixels: int
    #: 004-D §18: classe do fundo (tipo, confiança, motivos e estratégia).
    background: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "applied": self.applied,
            "reason": self.reason,
            "context_std": round(self.context_std, 2),
            "pixels": self.pixels,
            **({"background": self.background} if self.background else {}),
        }


BACKGROUND_KINDS = ("flat", "gradient", "smooth", "periodic", "textured", "complex")


def classify_background(
    std: float, texture: float, plane_rms: float | None, pattern: Any = None
) -> dict[str, Any]:
    """Classe do fundo em volta da tinta, com confiança e motivos (004-D §18)."""
    reasons = [f"desvio {std:.1f}", f"textura {texture:.3f}"]
    if plane_rms is not None:
        reasons.append(f"resíduo do plano {plane_rms:.1f}")
    if std <= FLAT_STD and texture <= MAX_TEXTURE_UNIFORM:
        kind, confidence, strategy = "flat", 0.95, "uniform"
    elif plane_rms is not None and plane_rms <= GRADIENT_MAX_RMS and texture <= MAX_TEXTURE_CV:
        kind, confidence, strategy = "gradient", 0.85, "gradient"
    elif std <= SMOOTH_MAX_STD and texture <= MAX_TEXTURE_CV:
        kind, confidence, strategy = "smooth", 0.75, "smooth"
    elif isinstance(pattern, tuple):
        info = pattern[1]
        reasons.append(f"período {info['lattice']['vectors']}, erro {info['self_error']}")
        kind, strategy = "periodic", "pattern"
        confidence = round(min(1.0, float(info["lattice"]["strength"])), 3)
    elif std <= CV_INPAINT_MAX_STD and texture <= MAX_TEXTURE_CV:
        kind, confidence, strategy = "textured", 0.6, "telea"
    else:
        if isinstance(pattern, str):
            reasons.append(pattern)
        kind, confidence, strategy = "complex", 0.5, "ai_or_preserve"
    return {"kind": kind, "confidence": confidence, "reasons": reasons, "strategy": strategy}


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

    pattern: Any = None
    smooth_enough = std <= SMOOTH_MAX_STD and texture <= MAX_TEXTURE_CV
    planar = plane_fit is not None and plane_fit[1] <= GRADIENT_MAX_RMS
    if method == "pattern" or (
        method == "auto" and texture > MAX_TEXTURE_CV and not smooth_enough and not planar
    ):
        from mcp_translate_img.render.pattern import pattern_fill

        pattern = pattern_fill(work, context, removal)
    background = classify_background(
        std, texture, plane_fit[1] if plane_fit is not None else None, pattern
    )
    result = _clean(work, context, removal, samples, std, texture, plane_fit, pattern,
                    method, provider, authorized, count, channels)  # fmt: skip
    result.background = background
    return result


def _clean(
    work: np.ndarray, context: Mask, removal: Mask, samples: np.ndarray, std: float,
    texture: float, plane_fit: Any, pattern: Any, method: str,
    provider: InpaintingProvider | None, authorized: Mask, count: int, channels: int,
) -> CleanResult:  # fmt: skip
    chosen = method
    if method == "auto":
        plane = plane_fit
        if std <= FLAT_STD and texture <= MAX_TEXTURE_UNIFORM:
            chosen = "uniform"
        elif plane is not None and plane[1] <= GRADIENT_MAX_RMS and texture <= MAX_TEXTURE_CV:
            chosen = "gradient"
        elif std <= SMOOTH_MAX_STD and texture <= MAX_TEXTURE_CV:
            chosen = "smooth"
        elif isinstance(pattern, tuple):
            chosen = "pattern"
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
    elif chosen == "smooth":
        filled = _smooth_fill(work, context, removal)
        if filled is None:
            reason = "contexto insuficiente para preenchimento"
            return CleanResult("preserve", False, reason, std, 0)
        problem = ai_fill_problem(filled.astype(np.float64), samples)
        if problem:
            return CleanResult("preserve", False, f"preenchimento rejeitado: {problem}", std, 0)
        work[removal] = filled
    elif chosen == "pattern":
        if not isinstance(pattern, tuple):
            reason = pattern if isinstance(pattern, str) else "sem periodicidade no fundo"
            return CleanResult("preserve", False, f"trama não reconstruída: {reason}", std, 0)
        filled = pattern[0]
        problem = ai_fill_problem(filled.astype(np.float64), samples)
        if problem:
            return CleanResult("preserve", False, f"trama rejeitada: {problem}", std, 0)
        work[removal] = filled
    elif chosen in ("telea", "ns"):
        _cv_inpaint(work, removal, chosen)
    elif chosen == "ai":
        if provider is None:
            return CleanResult("preserve", False, "nenhum provedor de IA configurado", std, 0)
        # Buraco um pouco maior que a tinta (sempre dentro da autorizada): sem isso a
        # franja clara do antialiasing fica como "conhecida" e a IA a propaga.
        hole = dilate(removal, AI_HOLE_GROW) & authorized
        trial = work.copy()
        _ai_inpaint(trial, hole, provider)
        around = work[context & ~hole].astype(np.float64)
        problem = ai_fill_problem(trial[hole].astype(np.float64), around)
        if problem:
            return CleanResult("preserve", False, f"resultado da IA rejeitado: {problem}", std, 0)
        work[hole] = trial[hole]
        return CleanResult(chosen, True, "", std, int(hole.sum()))
    return CleanResult(chosen, True, "", std, count)


def ai_fill_problem(filled: np.ndarray, context: np.ndarray) -> str:
    """Portão de qualidade: o preenchimento precisa parecer com o fundo em volta.

    Rejeita (1) cor média deslocada e (2) textura apagada: fundo texturizado
    (retícula, hachura) reconstruído como mancha lisa deixa o "fantasma" das letras.
    """
    if not len(filled) or not len(context):
        return "sem amostras"
    shift = float(np.sqrt(((filled.mean(axis=0) - context.mean(axis=0)) ** 2).sum()))
    if shift > AI_MAX_MEAN_SHIFT:
        return f"cor média deslocada ({shift:.1f})"
    if filled.shape[1] >= 3:
        # Cor inventada: contexto em tons de cinza, preenchimento com croma visível.
        context_chroma = np.ptp(context[:, :3], axis=1)
        filled_chroma = np.ptp(filled[:, :3], axis=1)
        if np.percentile(context_chroma, 99) <= 12 and np.mean(filled_chroma > 24) > 0.003:
            return "cor inventada em fundo sem cor"
    context_std, filled_std = _std(context), _std(filled)
    if context_std > AI_TEXTURED_CONTEXT_STD and filled_std < AI_MIN_TEXTURE_RATIO * context_std:
        return f"textura não reconstruída ({filled_std:.1f} vs {context_std:.1f})"
    return ""


def _crop_box(removal: Mask, pad: int) -> tuple[int, int, int, int]:
    box = mask_bbox(removal)
    assert box is not None
    h, w = removal.shape
    x1, y1 = max(box["x"] - pad, 0), max(box["y"] - pad, 0)
    x2 = min(box["x"] + box["width"] + pad, w)
    y2 = min(box["y"] + box["height"] + pad, h)
    return x1, y1, x2, y2


def _smooth_fill(work: np.ndarray, context: Mask, removal: Mask) -> np.ndarray | None:
    """Convolução normalizada: cada pixel da máscara recebe a média gaussiana do
    fundo conhecido em volta. O raio acompanha a maior distância até o fundo."""
    bx1, by1, bx2, by2 = _crop_box(removal, 2)
    inside = np.ascontiguousarray(removal[by1:by2, bx1:bx2]).astype(np.uint8)
    far = float(np.max(np.asarray(cv2.distanceTransform(inside, cv2.DIST_L2, 3))))
    sigma = max(2.0, far)
    pad = int(3 * sigma) + 2
    x1, y1, x2, y2 = _crop_box(removal, pad)
    known = context[y1:y2, x1:x2].astype(np.float32)
    values = work[y1:y2, x1:x2].astype(np.float32)
    weight = cv2.GaussianBlur(known, (0, 0), sigma)
    region = removal[y1:y2, x1:x2]
    if float(np.min(np.asarray(weight)[region])) < 1e-3:
        return None
    channels = []
    for c in range(values.shape[2]):
        total = cv2.GaussianBlur(values[:, :, c] * known, (0, 0), sigma)
        channels.append(total / np.maximum(weight, 1e-6))
    filled = np.stack(channels, axis=2)[region]
    result: np.ndarray = np.clip(np.rint(filled), 0, 255).astype(np.uint8)
    return result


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
