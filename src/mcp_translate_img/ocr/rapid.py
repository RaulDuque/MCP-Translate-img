"""Adaptador RapidOCR + ONNX Runtime (CPU).

* Importa ``rapidocr`` só ao construir o motor: ``import mcp_translate_img``
  e o ``--dry-run`` não carregam modelos nem bibliotecas de IA.
* Passa ``model_path`` explícito para det, cls e rec, conferidos por SHA-256
  em ``ocr.models``. Com isso o RapidOCR nunca tenta baixar nada.
* Recebe a imagem já decodificada como array BGR. Assim não há rotação EXIF
  implícita, e as coordenadas ficam no espaço de pixels do arquivo original.
* Imagens muito altas (webtoon) são divididas em faixas horizontais
  sobrepostas, de no mínimo 256 px. Caixas duplicadas nas sobreposições são
  removidas. Imagens largas não são divididas, porque o corte vertical partiria
  as linhas de texto.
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

# Divisão em faixas: só para imagens altas (altura > TILE_TRIGGER x largura).
TILE_TRIGGER = 2.5
#: Lado menor abaixo disso não comporta texto legível. O detector amplia a imagem até
#: o lado menor atingir ~736 px, então uma faixa de 800x1 viraria ~590 000x736 px
#: (avaliação real, 004-A: 296 s e ~17 GB de memória numa única imagem).
MIN_OCR_SIDE = 8
TILE_OVERLAP = 0.15
MIN_OVERLAP_PX = 256
_DEDUP_IOU = 0.5
ADAPTER_VERSION = 2
#: Parâmetros explícitos de cada chamada ao RapidOCR, que guarda os da chamada anterior.
FULL_PIPELINE: dict[str, bool] = {"use_det": True, "use_cls": True, "use_rec": True}
LINE_ONLY: dict[str, bool] = {"use_det": False, "use_cls": False, "use_rec": True}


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


def tile_spans(height: int, width: int) -> list[tuple[int, int]]:
    """Faixas horizontais ``[y0, y1)`` sobrepostas para imagens **altas** (webtoon).

    Só o eixo vertical é dividido. Linhas horizontais atravessariam cortes
    verticais, e isso foi observado num teste: "FROM" virou "FRO ROM". Por isso
    imagens largas nunca são divididas. A sobreposição tem no mínimo
    ``MIN_OVERLAP_PX``, para que uma linha cortada numa faixa apareça inteira
    na vizinha.
    """
    if height <= TILE_TRIGGER * width:
        return [(0, height)]
    tile = int(2 * width)
    # 004-D: em imagens estreitas (largura < ~170 px) o mínimo de sobreposição passava
    # do próprio bloco e o passo caía para 1 px (centenas de leituras da mesma faixa).
    # A sobreposição nunca passa da metade do bloco.
    overlap = min(max(int(tile * TILE_OVERLAP), MIN_OVERLAP_PX), tile // 2)
    step = max(1, tile - overlap)
    spans: list[tuple[int, int]] = []
    start = 0
    while True:
        end = min(height, start + tile)
        spans.append((start, end))
        if end >= height:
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
            # 2 (F4-01): parâmetros explícitos em cada chamada. Muda a chave da análise:
            # análises feitas com o defeito (página sem detecção) são refeitas.
            "adapter_version": ADAPTER_VERSION,
            "rapidocr_version": _pkg_version("rapidocr"),
            "onnxruntime_version": _pkg_version("onnxruntime"),
            "execution": "CPU",
            "threads": self.threads,
            "profile": self.models.profile.name,
            "min_score": self.min_score,
            "models": self.models.describe(),
            "tiling": {
                "axis": "vertical (somente imagens altas)",
                "trigger_aspect_ratio": TILE_TRIGGER,
                "overlap": TILE_OVERLAP,
                "min_overlap_px": MIN_OVERLAP_PX,
            },
        }

    def _run(self, bgr: Any) -> list[_RawBox]:
        with self._lock:  # a sessão ONNX é compartilhada; serializa por segurança
            # F4-01: o RapidOCR **guarda** os parâmetros de cada chamada
            # (``update_params``). Depois de um ``read_line`` (sem detecção), uma
            # chamada sem parâmetros continuava sem detecção: a página seguinte
            # inteira era lida como uma linha só. Toda chamada diz o que quer.
            output = self._engine(bgr, **FULL_PIPELINE)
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

    def read_line(self, bgr: Any) -> tuple[str, float]:
        """Reconhece UMA linha já recortada (BGR uint8), sem detecção.

        Usado pela segunda passagem: o detector amplia o recorte até o lado menor
        ter ~736 px, e uma linha de 350x60 viraria ~4300x736 (segundos por
        tentativa). O reconhecimento direto leva milissegundos.
        """
        with self._lock:
            output = self._engine(bgr, **LINE_ONLY)
        txts = getattr(output, "txts", None) or ()
        scores = getattr(output, "scores", None) or ()
        if not txts:
            return "", 0.0
        return str(txts[0]), float(scores[0]) if scores else 0.0

    def read(self, image: Image.Image) -> OcrResult:
        """Detecta e reconhece texto. Coordenadas no espaço de pixels de ``image``."""
        import numpy as np

        started = time.perf_counter()
        rgb = image if image.mode == "RGB" else image.convert("RGB")
        width, height = rgb.size
        if min(width, height) < MIN_OCR_SIDE:
            return OcrResult(
                regions=(),
                width=width,
                height=height,
                elapsed_seconds=round(time.perf_counter() - started, 4),
                engine={"name": self.name, "profile": self.models.profile.name},
                warnings=(
                    f"imagem {width}x{height}: lado menor que {MIN_OCR_SIDE} px, sem espaço "
                    "para texto legível; OCR não executado",
                ),
            )
        array = np.asarray(rgb)
        spans = tile_spans(height, width)
        raw: list[_RawBox] = []
        for start, end in spans:
            bgr = np.ascontiguousarray(array[start:end, :, ::-1])
            for box in self._run(bgr):
                quad = tuple((x, y + start) for x, y in box.quad)
                raw.append(_RawBox(quad=quad, text=box.text, score=box.score))
        warnings: list[str] = []
        if width > TILE_TRIGGER * height:
            warnings.append(
                "imagem muito larga: processada inteira (sem divisão), com redução interna "
                "do RapidOCR se o lado maior passar de 2000 px; texto pequeno pode se perder"
            )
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
