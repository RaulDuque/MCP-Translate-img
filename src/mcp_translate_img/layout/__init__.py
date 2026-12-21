"""Agrupamento heurístico e ordem de leitura (Fase 2). Não é detecção de balões."""

from mcp_translate_img.layout.grouping import (
    GROUPING_METHOD,
    GroupingResult,
    group_regions,
    join_lines,
    region_orientation,
)

__all__ = ["GROUPING_METHOD", "GroupingResult", "group_regions", "join_lines", "region_orientation"]
