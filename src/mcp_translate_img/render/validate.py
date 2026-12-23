"""Controle de qualidade visual automático (Ordem 004, §11 e §21).

Verificações de página (todas objetivas, sobre o raster):

* dimensões, modo de cor e número de canais iguais aos do original;
* **nenhum pixel alterado fora** da união das máscaras autorizadas
  (remoção + composição das unidades renderizadas) — falha = página não é
  gravada;
* transparência preservada fora das áreas autorizadas;
* o PNG gravado decodifica para exatamente os mesmos pixels (sem perdas).

As verificações por unidade (texto cortado, sobreposição, glifos ausentes,
overflow, contraste) ficam no compositor (``render.page``) e aparecem nos
alertas de cada unidade. OCR da imagem final não é usado como prova.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image

from mcp_translate_img.render.raster import Mask, Pixels, Raster, mask_bbox


@dataclass
class PageCheck:
    ok: bool
    changed_pixels: int
    changed_outside: int
    authorized_pixels: int
    problems: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "changed_pixels": self.changed_pixels,
            "changed_outside_authorized": self.changed_outside,
            "authorized_pixels": self.authorized_pixels,
            "problems": self.problems,
        }


def changed_mask(original: Pixels, final: Pixels) -> Mask:
    return np.asarray((original != final).any(axis=2))


def check_page(original: Raster, final: Pixels, authorized: Mask) -> PageCheck:
    problems: list[str] = []
    if final.shape != original.pixels.shape or final.dtype != np.uint8:
        return PageCheck(False, -1, -1, int(authorized.sum()),
                         [f"dimensões/canais alterados: {final.shape} != "
                          f"{original.pixels.shape}"])  # fmt: skip
    changed = changed_mask(original.pixels, final)
    outside = changed & ~authorized
    count_out = int(outside.sum())
    if count_out:
        box = mask_bbox(outside)
        problems.append(f"{count_out} pixels alterados fora das máscaras autorizadas em {box}")
    if original.has_alpha:
        alpha_changed = (original.pixels[:, :, -1] != final[:, :, -1]) & ~authorized
        if alpha_changed.any():
            problems.append("transparência alterada fora das áreas autorizadas")
    return PageCheck(not problems, int(changed.sum()), count_out, int(authorized.sum()), problems)


def check_png_roundtrip(data: bytes, expected: Pixels, mode: str) -> list[str]:
    """Decodifica o PNG gerado e compara pixel a pixel com o raster final."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            if img.format != "PNG" or img.mode != mode:
                return [f"PNG final com formato/modo inesperado: {img.format} {img.mode}"]
            array = np.array(img, dtype=np.uint8)
    except OSError as exc:
        return [f"PNG final ilegível: {exc}"]
    if array.ndim == 2:
        array = array[:, :, None]
    if array.shape != expected.shape or not np.array_equal(array, expected):
        return ["PNG final não corresponde ao raster composto"]
    return []
