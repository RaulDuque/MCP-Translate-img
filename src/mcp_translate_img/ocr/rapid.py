"""Adaptador RapidOCR + ONNX Runtime (CPU).

* Importa ``rapidocr`` só ao construir o motor: ``import mcp_translate_img``
  e o ``--dry-run`` não carregam modelos nem bibliotecas de IA.
* Passa ``model_path`` explícito para det, cls e rec, conferidos por SHA-256
  em ``ocr.models``. Com isso o RapidOCR nunca tenta baixar nada.
* Recebe a imagem já decodificada como array BGR. Assim não há rotação EXIF
  implícita, e as coordenadas ficam no espaço de pixels do arquivo original.
* Imagens muito alongadas (webtoon) são divididas em blocos sobrepostos ao
  longo do eixo maior. Caixas duplicadas nas sobreposições são removidas.
* Uma instância é reutilizada para todas as imagens de um lote.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from PIL import Image

from mcp_translate_img.errors import OcrUnavailableError
from mcp_translate_img.models import BoundingBox, OcrResult, TextRegion
from mcp_translate_img.ocr.models import PreparedModels

logger = logging.getLogger(__name__)

# Threads do ONNX Runtime. Medido (Fase 2, CPU de 16 núcleos): o padrão do ORT
# (todos os núcleos) foi ~2,3x mais lento que 4 threads; 4 foi o melhor valor.
DEFAULT_THREADS = 4

# Divisão em blocos: aplicada quando o lado maior passa de TILE_TRIGGER x lado menor.
TILE_TRIGGER = 2.5
TILE_OVERLAP = 0.15
_DEDUP_IOU = 0.5


def _pkg_version(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


@dataclass(frozen=True, slots=True)
class _RawBox:
    quad: tuple[tuple[float, float], ...]
    text: str
    score: float

    def bounds(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.quad]
        ys = [p[1] for p in self.quad]
        return min(xs), min(ys), max(xs), max(ys)


def _iou(a: _RawBox, b: _RawBox) -> float:
    ax0, ay0, ax1, ay1 = a.bounds()
    bx0, by0, bx1, by1 = b.bounds()
    iw = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    ih = max(0.0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    if inter == 0:
        return 0.0
    area_a = (ax1 - ax0) * (ay1 - ay0)
    area_b = (bx1 - bx0) * (by1 - by0)
    # Usa a menor área: uma linha cortada no limite do bloco fica contida na inteira.
    return inter / max(1e-6, min(area_a, area_b))


def tile_spans(length: int, short_side: int) -> list[tuple[int, int]]:
    """Intervalos ``[início, fim)`` ao longo do eixo maior, com sobreposição."""
    if length <= TILE_TRIGGER * short_side:
        return [(0, length)]
    tile = int(2 * short_side)
    step = max(1, int(tile * (1 - TILE_OVERLAP)))
    spans: list[tuple[int, int]] = []
    start = 0
    while True:
        end = min(length, start + tile)
        spans.append((start, end))
        if end >= length:
            break
        start += step
    return spans


class RapidOcrEngine:
    """Motor OCR local (implementa ``interfaces.OcrEngine``)."""

    name = "rapidocr"
    is_remote = False

    def __init__(
        self,
        models: PreparedModels,
        *,
        min_score: float = 0.3,
        threads: int | None = None,
    ) -> None:
        try:
            from rapidocr import RapidOCR
        except ImportError as exc:
            raise OcrUnavailableError(
                'dependências de OCR ausentes; instale o extra: pip install -e ".[ocr]"'
            ) from exc
        self.models = models
        self.min_score = min_score
        self.threads = threads or min(DEFAULT_THREADS, os.cpu_count() or 1)
        params: dict[str, Any] = {
            "Global.log_level": "error",
            "Global.text_score": min_score,
            "Global.use_cls": True,
            "Det.model_path": str(models.det),
            "Cls.model_path": str(models.cls),
            "Rec.model_path": str(models.rec),
            "EngineConfig.onnxruntime.intra_op_num_threads": self.threads,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
        self._engine = RapidOCR(params=params)
        self._lock = threading.Lock()

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "rapidocr_version": _pkg_version("rapidocr"),
            "onnxruntime_version": _pkg_version("onnxruntime"),
            "execution": "CPU",
            "threads": self.threads,
            "profile": self.models.profile.name,
            "min_score": self.min_score,
            "models": self.models.describe(),
            "tiling": {"trigger_aspect_ratio": TILE_TRIGGER, "overlap": TILE_OVERLAP},
        }

    def _run(self, bgr: Any) -> list[_RawBox]:
        with self._lock:  # a sessão ONNX é compartilhada; serializa por segurança
            output = self._engine(bgr)
        boxes = getattr(output, "boxes", None)
        txts = getattr(output, "txts", None)
        scores = getattr(output, "scores", None)
        if boxes is None or txts is None or scores is None:
            return []
        result = []
        for quad, text, score in zip(boxes, txts, scores, strict=True):
            points = tuple((float(x), float(y)) for x, y in quad)
            result.append(_RawBox(quad=points, text=str(text), score=float(score)))
        return result

    def read(self, image: Image.Image) -> OcrResult:
        """Detecta e reconhece texto. Coordenadas no espaço de pixels de ``image``."""
        import numpy as np

        started = time.perf_counter()
        rgb = image if image.mode == "RGB" else image.convert("RGB")
        width, height = rgb.size
        array = np.asarray(rgb)
        vertical = height >= width
        spans = tile_spans(height if vertical else width, width if vertical else height)
        raw: list[_RawBox] = []
        for start, end in spans:
            crop = array[start:end, :, :] if vertical else array[:, start:end, :]
            bgr = np.ascontiguousarray(crop[:, :, ::-1])
            for box in self._run(bgr):
                if vertical:
                    quad = tuple((x, y + start) for x, y in box.quad)
                else:
                    quad = tuple((x + start, y) for x, y in box.quad)
                raw.append(_RawBox(quad=quad, text=box.text, score=box.score))
        warnings: list[str] = []
        if len(spans) > 1:
            before = len(raw)
            raw = self._dedupe(raw)
            warnings.append(
                f"imagem alongada processada em {len(spans)} blocos sobrepostos; "
                f"{before - len(raw)} detecção(ões) duplicada(s) removida(s)"
            )
        regions = self._to_regions(raw, width, height)
        return OcrResult(
            regions=tuple(regions),
            width=width,
            height=height,
            elapsed_seconds=round(time.perf_counter() - started, 4),
            engine={"name": self.name, "profile": self.models.profile.name},
            warnings=tuple(warnings),
        )

    @staticmethod
    def _dedupe(raw: list[_RawBox]) -> list[_RawBox]:
        kept: list[_RawBox] = []
        for box in sorted(raw, key=lambda b: (-len(b.text), -b.score)):
            if all(_iou(box, other) < _DEDUP_IOU for other in kept):
                kept.append(box)
        return kept

    @staticmethod
    def _to_regions(raw: list[_RawBox], width: int, height: int) -> list[TextRegion]:
        ordered = sorted(raw, key=lambda b: (b.bounds()[1], b.bounds()[0]))
        regions: list[TextRegion] = []
        for index, box in enumerate(ordered, start=1):
            polygon = tuple(
                (min(max(round(x), 0), width - 1), min(max(round(y), 0), height - 1))
                for x, y in box.quad
            )
            xs = [p[0] for p in polygon]
            ys = [p[1] for p in polygon]
            x0, y0 = min(xs), min(ys)
            bbox = BoundingBox(x0, y0, max(1, max(xs) - x0 + 1), max(1, max(ys) - y0 + 1))
            regions.append(
                TextRegion(
                    id=f"r{index:03d}",
                    bbox=bbox,
                    polygon=polygon if len(set(polygon)) >= 3 else (),
                    text=box.text,
                    confidence=round(min(max(box.score, 0.0), 1.0), 4),
                )
            )
        return regions
