"""Constantes leves da renderização (importáveis sem OpenCV/NumPy)."""

from __future__ import annotations

CLEAN_METHODS = (
    "auto", "uniform", "gradient", "smooth", "pattern", "telea", "ns", "ai", "preserve",
)  # fmt: skip
LAYER_NAMES = ("original", "masks", "clean", "text", "bubbles", "ocr", "compare")
MARKS = ("approved", "pending", "preserve_original", "do_not_translate", "locked")
INPAINT_PROVIDERS = ("none", "migan", "lama-experimental")
