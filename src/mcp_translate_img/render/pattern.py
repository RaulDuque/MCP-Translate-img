"""Reconstrução determinística de fundos periódicos (checkpoint 004-D §19, §20).

Retícula, hachura e trama de tela se repetem com um período. Se o período for
encontrado no fundo **conhecido** em volta da tinta, cada pixel da máscara recebe
o valor do pixel equivalente da trama (mesma posição no padrão) mais próximo fora
da máscara. Não há geração: só cópia de pixels do próprio fundo.

Duas salvaguardas antes de aceitar:

1. **força da periodicidade**: o pico da autocorrelação mascarada precisa passar
   de ``MIN_STRENGTH`` do valor na origem;
2. **autoverificação**: um anel de pixels conhecidos em volta da máscara é
   reconstruído como se fosse desconhecido; o erro médio precisa ficar abaixo de
   ``MAX_SELF_ERROR``. Sem isso, o método recusa (o chamador preserva o original).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from mcp_translate_img.render.raster import Mask, dilate, mask_bbox

PATTERN_VERSION = "1"
MAX_LAG = 24
MIN_STRENGTH = 0.45
MAX_SELF_ERROR = 18.0
MAX_STEPS = 12
PAD = 2 * MAX_LAG
#: Candidatos: deslocamentos com autocorrelação >= esta fração do pico principal.
SHIFT_FRACTION = 0.8
MAX_SHIFTS = 4000


@dataclass(frozen=True, slots=True)
class Lattice:
    vectors: tuple[tuple[int, int], ...]  # (dy, dx)
    strength: float
    #: Deslocamentos candidatos, do mais parecido (maior autocorrelação) ao menos.
    #: Períodos não inteiros: os múltiplos mais próximos de inteiros pontuam mais.
    shifts: tuple[tuple[int, int], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"vectors": [list(v) for v in self.vectors], "strength": round(self.strength, 3)}


def _masked_autocorrelation(gray: np.ndarray, known: np.ndarray) -> np.ndarray:
    """Autocorrelação normalizada só sobre pares de pixels conhecidos."""
    h, w = gray.shape
    size = (2 * h, 2 * w)
    k = known.astype(np.float64)
    mean = gray[known].mean() if known.any() else 0.0
    g = (gray - mean) * k
    fg = np.fft.rfft2(g, size)
    fk = np.fft.rfft2(k, size)
    num = np.fft.irfft2(fg * np.conj(fg), size)
    den = np.fft.irfft2(fk * np.conj(fk), size)
    ac = num / np.maximum(den, 1.0)
    ac[den < 0.25 * k.sum()] = 0.0  # poucos pares: não confiável
    return np.asarray(ac)


def find_lattice(gray: np.ndarray, known: np.ndarray) -> Lattice | None:
    """Até dois vetores de período (não colineares), ou None sem periodicidade."""
    if known.sum() < 200:
        return None
    ac = _masked_autocorrelation(gray, known)
    zero = ac[0, 0]
    if zero <= 1e-6:
        return None
    lags = []
    for dy in range(-MAX_LAG, MAX_LAG + 1):
        for dx in range(0, MAX_LAG + 1):
            if (dx == 0 and dy <= 0) or dy * dy + dx * dx < 4:
                continue
            lags.append((ac[dy % ac.shape[0], dx] / zero, dy, dx))
    lags.sort(key=lambda t: (-t[0], t[1] * t[1] + t[2] * t[2]))
    # Menor vetor entre os picos fortes (o período fundamental, não um múltiplo).
    strong = [t for t in lags if t[0] >= MIN_STRENGTH]
    if not strong:
        return None
    best = max(strong[0][0], 1e-6)
    near_best = [t for t in strong if t[0] >= 0.85 * best]
    first = min(near_best, key=lambda t: t[1] * t[1] + t[2] * t[2])
    vectors = [(first[1], first[2])]
    other = [t for t in strong if abs(t[1] * first[2] - t[2] * first[1]) > 2]  # não colinear
    if other:
        top = other[0][0]
        second = min((t for t in other if t[0] >= 0.85 * top),
                     key=lambda t: t[1] * t[1] + t[2] * t[2])  # fmt: skip
        vectors.append((second[1], second[2]))
    h2, w2 = ac.shape
    reach_y, reach_x = h2 // 2 - 1, w2 // 2 - 1
    ys, xs = np.mgrid[-reach_y : reach_y + 1, -reach_x : reach_x + 1]
    scores = ac[ys % h2, xs % w2] / zero
    far = ys * ys + xs * xs >= 4
    good = far & (scores >= max(MIN_STRENGTH, SHIFT_FRACTION * first[0]))
    order = np.lexsort(((ys[good] ** 2 + xs[good] ** 2), -np.round(scores[good], 2)))
    shifts = tuple(zip(ys[good][order].tolist(), xs[good][order].tolist(), strict=True))
    return Lattice(tuple(vectors), float(first[0]), shifts[:MAX_SHIFTS])


def _candidates(lattice: Lattice) -> list[tuple[int, int]]:
    out = set()
    v1 = lattice.vectors[0]
    v2 = lattice.vectors[1] if len(lattice.vectors) > 1 else (0, 0)
    for i in range(-MAX_STEPS, MAX_STEPS + 1):
        for j in range(-MAX_STEPS, MAX_STEPS + 1) if v2 != (0, 0) else (0,):
            if i == 0 and j == 0:
                continue
            out.add((i * v1[0] + j * v2[0], i * v1[1] + j * v2[1]))
    return sorted(out, key=lambda d: d[0] * d[0] + d[1] * d[1])


def _copy(values: np.ndarray, known: np.ndarray, target: np.ndarray,
          shifts: list[tuple[int, int]]) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """Para cada pixel de ``target``, o valor do equivalente conhecido mais próximo."""
    h, w = known.shape
    out = np.zeros(values.shape, dtype=np.float64)
    done = np.zeros((h, w), dtype=bool)
    ty, tx = np.nonzero(target)
    for dy, dx in shifts:
        todo = ~done[ty, tx]
        if not todo.any():
            break
        sy, sx = ty[todo] + dy, tx[todo] + dx
        inside = (sy >= 0) & (sy < h) & (sx >= 0) & (sx < w)
        ok = np.zeros(todo.sum(), dtype=bool)
        ok[inside] = known[sy[inside], sx[inside]]
        if not ok.any():
            continue
        py, px = ty[todo][ok], tx[todo][ok]
        out[py, px] = values[sy[ok], sx[ok]]
        done[py, px] = True
    return out, done


def pattern_fill(
    work: np.ndarray, context: Mask, removal: Mask
) -> tuple[np.ndarray, dict[str, Any]] | str:
    """Valores para os pixels de ``removal`` (na ordem de ``work[removal]``) ou motivo."""
    box = mask_bbox(removal)
    if box is None:
        return "máscara vazia"
    h, w = removal.shape
    y1, x1 = max(box["y"] - PAD, 0), max(box["x"] - PAD, 0)
    y2 = min(box["y"] + box["height"] + PAD, h)
    x2 = min(box["x"] + box["width"] + PAD, w)
    values = work[y1:y2, x1:x2].astype(np.float64)
    known = context[y1:y2, x1:x2] & ~removal[y1:y2, x1:x2]
    hole = removal[y1:y2, x1:x2]
    gray = values.mean(axis=2)
    lattice = find_lattice(gray, known)
    if lattice is None:
        return "sem periodicidade no fundo"
    shifts = list(lattice.shifts) or _candidates(lattice)
    # Autoverificação: um anel conhecido em volta da máscara, tratado como desconhecido.
    ring = dilate(hole, 4) & ~hole & known
    if ring.sum() < 20:
        return "anel de verificação insuficiente"
    probe_known = known & ~ring
    guess, ok = _copy(values, probe_known, ring, shifts)
    if ok[ring].mean() < 0.95:
        return "período não cobre o anel de verificação"
    error = float(np.sqrt(((guess[ring] - values[ring]) ** 2).sum(axis=1)).mean())
    if error > MAX_SELF_ERROR:
        return f"autoverificação falhou (erro {error:.1f})"
    filled, done = _copy(values, known, hole, shifts)
    if not done[hole].all():
        return "pixels sem equivalente conhecido na trama"
    info = {"lattice": lattice.to_dict(), "self_error": round(error, 2),
            "version": PATTERN_VERSION}  # fmt: skip
    full = np.zeros(work.shape, dtype=np.float64)
    full[y1:y2, x1:x2] = filled
    return np.clip(np.rint(full[removal]), 0, 255).astype(np.uint8), info
