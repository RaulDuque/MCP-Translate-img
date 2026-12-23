"""Reconstrução visual e renderização (Fase 4).

Requer o extra ``[render]`` (OpenCV, NumPy, fontTools). Este ``__init__`` não
importa nada pesado: use os submódulos (``render.api``, ``render.project``...).
"""

from mcp_translate_img.render.constants import CLEAN_METHODS, LAYER_NAMES, MARKS

__all__ = ["CLEAN_METHODS", "LAYER_NAMES", "MARKS"]
