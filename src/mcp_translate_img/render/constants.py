"""Constantes leves da renderização (importáveis sem OpenCV/NumPy)."""

from __future__ import annotations

CLEAN_METHODS = (
    "auto", "uniform", "gradient", "smooth", "pattern", "telea", "ns", "ai", "preserve",
)  # fmt: skip
LAYER_NAMES = ("original", "masks", "clean", "text", "bubbles", "ocr", "compare")
#: ``complement`` (004-D §26): o original fica intacto e a tradução entra como
#: complemento na área desenhada pela pessoa (contada à parte nas métricas).
MARKS = ("approved", "pending", "preserve_original", "do_not_translate", "locked", "complement")
INPAINT_PROVIDERS = ("none", "migan", "lama-experimental")
