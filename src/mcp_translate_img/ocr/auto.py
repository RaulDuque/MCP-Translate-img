"""Seleção automática do reconhecedor OCR (perfil ``auto``), com foco em coreano.

Problema (Fase 2): o reconhecedor padrão (``multi``) não conhece Hangul; ele
devolve outros caracteres com confiança baixa. Procurar Hangul no resultado dele
nunca funciona. Já o reconhecedor coreano lê Hangul e latim, mas estraga japonês
e chinês. Nenhum dos dois serve sozinho para todas as páginas.

Estratégia (medida em páginas sintéticas; ver docs/OCR_SELECTION.md):

1. Idioma informado (``--from``): ``ko`` → perfil ``korean``; outro → ``multi``.
   Nada de segunda tentativa.
2. Sem idioma: lê com ``multi``. Se houver **sinais de falha** — regiões com
   confiança abaixo de ``suspicious_below``, ou nenhuma linha reconhecida (o
   RapidOCR descarta linhas que o reconhecedor devolve vazias, o que acontece
   com Hangul) — e o perfil ``korean`` estiver preparado, lê a página de novo
   com o reconhecedor coreano.
3. Compara região a região (sobreposição das caixas, IoU): fica a leitura com
   maior confiança; o reconhecedor coreano só vence com folga
   (``margin``). Regiões encontradas só na segunda leitura entram se a
   confiança passar de ``suspicious_below``. Páginas multilíngues ficam com a
   melhor leitura por região.

Custo: a segunda leitura dobra o tempo **só** nas páginas com sinais de falha
(inclusive páginas sem texto). Limitação: numa página com texto latino/japonês
confiável, linhas em Hangul descartadas por inteiro não geram sinal; nesse
caso use ``--from ko`` ou ``--ocr-profile korean``.
Os modelos são carregados sob demanda; nada é baixado.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from typing import Any, Protocol

from PIL import Image

from mcp_translate_img.models import BoundingBox, OcrResult, TextRegion

logger = logging.getLogger(__name__)

DEFAULT_ANALYSIS_PROFILE = "auto"
SUSPICIOUS_BELOW = 0.75
MARGIN = 0.05
MIN_IOU = 0.3


class _Engine(Protocol):
    def read(self, image: Image.Image) -> OcrResult: ...

    def describe(self) -> dict[str, Any]: ...


def iou(a: BoundingBox, b: BoundingBox) -> float:
    x1, y1 = max(a.x, b.x), max(a.y, b.y)
    x2 = min(a.x + a.width, b.x + b.width)
    y2 = min(a.y + a.height, b.y + b.height)
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = a.width * a.height + b.width * b.height - inter
    return inter / union if union else 0.0


def _conf(region: TextRegion) -> float:
    return region.confidence if region.confidence is not None else 0.0


def merge_readings(
    primary: tuple[TextRegion, ...],
    secondary: tuple[TextRegion, ...],
    *,
    suspicious_below: float = SUSPICIOUS_BELOW,
    margin: float = MARGIN,
) -> tuple[list[TextRegion], dict[str, int]]:
    """Melhor leitura por região. Devolve as regiões (renumeradas) e contagens."""
    used: set[int] = set()
    chosen: list[TextRegion] = []
    stats = {"kept_primary": 0, "replaced": 0, "added": 0}
    for region in primary:
        best, best_iou = None, MIN_IOU
        for index, other in enumerate(secondary):
            if index in used:
                continue
            overlap = iou(region.bbox, other.bbox)
            if overlap >= best_iou:
                best, best_iou = index, overlap
        if best is not None:
            used.add(best)
            other = secondary[best]
            if _conf(other) > _conf(region) + margin:
                chosen.append(other)
                stats["replaced"] += 1
                continue
        chosen.append(region)
        stats["kept_primary"] += 1
    for index, other in enumerate(secondary):
        if index not in used and _conf(other) >= suspicious_below:
            chosen.append(other)
            stats["added"] += 1
    chosen.sort(key=lambda r: (r.bbox.y, r.bbox.x))
    renumbered = [replace(r, id=f"r{i:03d}") for i, r in enumerate(chosen, start=1)]
    return renumbered, stats


class AutoOcrEngine:
    """Motor OCR que escolhe o reconhecedor por evidência (implementa ``OcrEngine``)."""

    name = "rapidocr-auto"
    is_remote = False

    def __init__(
        self,
        make_primary: Callable[[], _Engine],
        make_secondary: Callable[[], _Engine] | None,
        *,
        suspicious_below: float = SUSPICIOUS_BELOW,
        margin: float = MARGIN,
        min_score: float = 0.0,
        secondary_note: str = "",
    ) -> None:
        self._make_primary = make_primary
        self._make_secondary = make_secondary
        self._primary: _Engine | None = None
        self._secondary: _Engine | None = None
        self.suspicious_below = suspicious_below
        self.margin = margin
        self.min_score = min_score  # aplicado depois da comparação
        self.secondary_note = secondary_note
        self.second_passes = 0

    @property
    def primary(self) -> _Engine:
        if self._primary is None:
            self._primary = self._make_primary()
        return self._primary

    def describe(self) -> dict[str, Any]:
        secondary = None
        if self._make_secondary is not None:
            if self._secondary is None:
                self._secondary = self._make_secondary()
            secondary = self._secondary.describe()
        return {
            "name": self.name,
            "strategy": "multi primeiro; reconhecedor coreano por sinais de falha; "
            "melhor leitura por região",
            "suspicious_below": self.suspicious_below,
            "margin": self.margin,
            "min_score": self.min_score,
            "primary": self.primary.describe(),
            "secondary": secondary,
            "secondary_note": self.secondary_note,
        }

    def _final(self, result: OcrResult, regions: Any, **info: Any) -> OcrResult:
        kept = [r for r in regions if _conf(r) >= self.min_score]
        dropped = len(regions) - len(kept)
        kept = [replace(r, id=f"r{i:03d}") for i, r in enumerate(kept, start=1)]
        return replace(result, regions=tuple(kept), engine={**info, "below_min_score": dropped})

    def read(self, image: Image.Image) -> OcrResult:
        # Os leitores rodam sem limite de confiança: linhas descartadas pelo
        # limite seriam justamente o sinal de falha (ex.: Hangul no "multi").
        first = self.primary.read(image)
        suspicious = [r for r in first.regions if _conf(r) < self.suspicious_below]
        # O RapidOCR descarta linhas cujo reconhecimento sai vazio (Hangul no
        # "multi" costuma sumir inteiro): página sem texto também é sinal.
        empty_page = not first.regions
        if not suspicious and not empty_page:
            return self._final(first, first.regions, selection="primary", suspicious=0)
        if self._make_secondary is None:
            warning = (
                f"{len(suspicious)} região(ões) com confiança baixa; o reconhecedor coreano "
                "não está preparado (translate-img models prepare --profile korean)"
            )
            if empty_page:
                return self._final(first, first.regions, selection="primary", suspicious=0)
            return self._final(
                replace(first, warnings=(*first.warnings, warning)),
                first.regions,
                selection="primary",
                suspicious=len(suspicious),
            )
        if self._secondary is None:
            self._secondary = self._make_secondary()
        second = self._secondary.read(image)
        self.second_passes += 1
        regions, stats = merge_readings(
            first.regions, second.regions,
            suspicious_below=self.suspicious_below, margin=self.margin,
        )  # fmt: skip
        logger.info("segunda leitura (coreano): %s", stats)
        merged = OcrResult(
            regions=(),
            width=first.width,
            height=first.height,
            elapsed_seconds=first.elapsed_seconds + second.elapsed_seconds,
            warnings=(
                *first.warnings,
                f"segunda leitura com reconhecedor coreano: {stats['replaced']} região(ões) "
                f"substituída(s), {stats['added']} acrescentada(s)",
            ),
        )
        return self._final(
            merged,
            regions,
            selection="compared",
            suspicious=len(suspicious),
            empty_primary=empty_page,
            **stats,
        )


def profile_for_language(language: str | None) -> str:
    """Perfil direto quando o idioma é informado pelo usuário."""
    if language and language.split("-")[0].lower() == "ko":
        return "korean"
    return "multi"


def build_engine(
    profile: str,
    *,
    source_language: str | None,
    models_dir: Any,
    min_score: float,
    threads: int | None,
) -> Any:
    """Cria o motor para ``multi``, ``korean`` ou ``auto`` (sem baixar nada)."""
    from mcp_translate_img.ocr.models import models_status, resolve_models
    from mcp_translate_img.ocr.rapid import RapidOcrEngine

    def make(name: str, score: float = 0.0) -> Callable[[], _Engine]:
        def factory() -> _Engine:
            return RapidOcrEngine(
                resolve_models(name, models_dir), min_score=score, threads=threads
            )

        return factory

    if profile != "auto":
        return make(profile, min_score)()
    if source_language:
        return make(profile_for_language(source_language), min_score)()
    korean_ready = bool(models_status(models_dir)["profiles"]["korean"]["ready"])
    primary = make("multi")()  # carregado já: modelos ausentes falham antes de gravar
    return AutoOcrEngine(
        lambda: primary,
        make("korean") if korean_ready else None,
        min_score=min_score,
        secondary_note="" if korean_ready else "perfil korean não preparado",
    )
