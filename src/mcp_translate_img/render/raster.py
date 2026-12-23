"""Raster de trabalho: leitura fiel da imagem original e máscaras geométricas.

A imagem original nunca é aberta para escrita. O raster de trabalho é uma
cópia em ``numpy`` com os **mesmos canais** do arquivo:

* ``RGB``, ``RGBA``, ``L`` e ``LA`` são usados como estão;
* ``P`` (paleta) vira ``RGBA`` (com transparência) ou ``RGB``; ``1`` vira ``L``.
  Os valores de cor são os mesmos; só a codificação muda (registrado em
  ``conversions``);
* modos sem conversão exata para 8 bits (``CMYK``, ``I;16``, ``I``, ``F``...) são
  recusados: a página fica preservada.

A orientação EXIF é ignorada (coordenadas = pixels armazenados, como na Fase
2). O perfil ICC é copiado para a saída PNG.
"""

from __future__ import annotations

import hashlib
import io
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.render.geometry import Box, Point, UnitGeom
from mcp_translate_img.safe_output import path_kind

Mask = NDArray[np.bool_]
Pixels = NDArray[np.uint8]

SUPPORTED_MODES = ("RGB", "RGBA", "L", "LA")
MAX_RENDER_PIXELS = 120_000_000  # webtoon 800 x 150 000


class UnsupportedImageError(InputValidationError):
    """A imagem não pode ser processada sem alterar seus valores (página preservada)."""


@dataclass
class Raster:
    pixels: Pixels  # (H, W, C) uint8, C = 1, 2, 3 ou 4
    mode: str  # modo de saída (um de SUPPORTED_MODES)
    sha256: str  # SHA-256 dos bytes do arquivo original
    icc_profile: bytes | None = None
    conversions: list[str] = field(default_factory=list)
    exif_orientation: int | None = None

    @property
    def width(self) -> int:
        return int(self.pixels.shape[1])

    @property
    def height(self) -> int:
        return int(self.pixels.shape[0])

    @property
    def has_alpha(self) -> bool:
        return self.mode in ("RGBA", "LA")

    def rgb(self) -> Pixels:
        """Visão RGB (cópia) para análise; nunca é gravada diretamente."""
        p = self.pixels
        if p.shape[2] in (1, 2):
            return np.repeat(p[:, :, :1], 3, axis=2)
        return p[:, :, :3].copy()

    def to_image(self, pixels: Pixels | None = None) -> Image.Image:
        data = self.pixels if pixels is None else pixels
        if data.shape[2] == 1:
            return Image.fromarray(data[:, :, 0], "L")
        return Image.fromarray(data, self.mode)


def read_bytes_checked(path: Path, max_bytes: int = 512 * 1024 * 1024) -> bytes:
    if path_kind(path) != "file":
        raise InputValidationError(f"{path} não é arquivo comum (links recusados)")
    data = path.read_bytes()
    if len(data) > max_bytes:
        raise InputValidationError(f"{path} excede {max_bytes} bytes")
    return data


def load_raster(path: Path, *, expected_sha256: str | None = None) -> Raster:
    """Lê a imagem original (sem alterá-la) e confere o SHA-256 esperado."""
    data = read_bytes_checked(path)
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise InputValidationError(
            f"{path.name}: a imagem mudou desde a análise/tradução (SHA-256 diferente); "
            "nada foi renderizado"
        )
    return raster_from_bytes(data, digest)


def raster_from_bytes(data: bytes, digest: str | None = None) -> Raster:
    # Limite conferido pelo cabeçalho, antes de decodificar, sem alterar o
    # ``Image.MAX_IMAGE_PIXELS`` global do Pillow (estado do processo inteiro).
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            opened_cm = Image.open(io.BytesIO(data))
        with opened_cm as opened:
            if opened.width * opened.height > MAX_RENDER_PIXELS:
                raise UnsupportedImageError("imagem grande demais para renderizar")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", Image.DecompressionBombWarning)
                opened.load()
            img: Image.Image = opened
            mode = img.mode
            icc = img.info.get("icc_profile")
            orientation = img.getexif().get(0x0112)
            conversions: list[str] = []
            if mode == "P":
                palette = img.palette
                has_alpha = "transparency" in img.info or (
                    palette is not None and palette.mode == "RGBA"
                )
                img = img.convert("RGBA" if has_alpha else "RGB")
                conversions.append(f"paleta → {img.mode} (mesmos valores de cor)")
            elif mode == "1":
                img = img.convert("L")
                conversions.append("1 bit → L (0/255)")
            elif mode not in SUPPORTED_MODES:
                raise UnsupportedImageError(
                    f"modo de imagem {mode!r} não suportado sem alterar cores; página preservada"
                )
            if img.width * img.height > MAX_RENDER_PIXELS:
                raise UnsupportedImageError("imagem grande demais para renderizar")
            array = np.array(img, dtype=np.uint8)
            out_mode = img.mode
    except (OSError, Image.DecompressionBombError) as exc:
        raise UnsupportedImageError(f"imagem ilegível: {exc}") from exc
    if array.ndim == 2:
        array = array[:, :, None]
    return Raster(
        pixels=np.ascontiguousarray(array),
        mode=out_mode,
        sha256=digest or hashlib.sha256(data).hexdigest(),
        icc_profile=icc if isinstance(icc, bytes) else None,
        conversions=conversions,
        exif_orientation=int(orientation) if isinstance(orientation, int) else None,
    )


def encode_png(raster: Raster, pixels: Pixels) -> bytes:
    """PNG sem perdas, com o mesmo modo e o perfil ICC do original."""
    buffer = io.BytesIO()
    kwargs: dict[str, object] = {"optimize": False, "compress_level": 6}
    if raster.icc_profile:
        kwargs["icc_profile"] = raster.icc_profile
    raster.to_image(pixels).save(buffer, "PNG", **kwargs)
    return buffer.getvalue()


# ------------------------------------------------------------------ máscaras


def empty_mask(height: int, width: int) -> Mask:
    return np.zeros((height, width), dtype=bool)


def polygon_mask(height: int, width: int, points: tuple[Point, ...] | list[Point]) -> Mask:
    canvas = np.zeros((height, width), dtype=np.uint8)
    cv2.fillPoly(canvas, [np.array(points, dtype=np.int32).reshape(-1, 1, 2)], 1)
    return canvas.astype(bool)


def box_mask(height: int, width: int, box: Box) -> Mask:
    mask = empty_mask(height, width)
    mask[box["y"] : box["y"] + box["height"], box["x"] : box["x"] + box["width"]] = True
    return mask


def unit_text_area(
    unit: UnitGeom,
    height: int,
    width: int,
    *,
    origin: tuple[int, int] = (0, 0),
    size: tuple[int, int] | None = None,
) -> Mask:
    """União dos polígonos das regiões (ou retângulos, se sem polígono).

    ``origin`` (x, y) e ``size`` (altura, largura): a máscara de um recorte da
    página, em coordenadas do recorte (004-C §21).
    """
    ox, oy = origin
    rows, cols = size if size is not None else (height, width)
    canvas = np.zeros((rows, cols), dtype=np.uint8)
    for region in unit.regions:
        if region.polygon:
            pts = np.array(region.polygon, dtype=np.int32).reshape(-1, 1, 2) - (ox, oy)
            cv2.fillPoly(canvas, [pts.astype(np.int32)], 1)
        else:
            box = region.bbox
            y0, x0 = max(0, box["y"] - oy), max(0, box["x"] - ox)
            y1 = min(rows, box["y"] + box["height"] - oy)
            x1 = min(cols, box["x"] + box["width"] - ox)
            if y1 > y0 and x1 > x0:
                canvas[y0:y1, x0:x1] = 1
    return canvas.astype(bool)


def _roi(mask: Mask, pad: int) -> tuple[slice, slice] | None:
    """Recorte que contém toda a máscara mais ``pad`` px (``None`` se vazia)."""
    rows = np.flatnonzero(mask.any(axis=1))
    if not len(rows):
        return None
    cols = np.flatnonzero(mask.any(axis=0))
    height, width = mask.shape
    return (
        slice(max(0, int(rows[0]) - pad), min(height, int(rows[-1]) + pad + 1)),
        slice(max(0, int(cols[0]) - pad), min(width, int(cols[-1]) + pad + 1)),
    )


LARGE_RADIUS = 10


def _morph(mask: Mask, radius: int, op: int) -> Mask:
    """Dilatação/erosão só no recorte da máscara (+raio). Resultado idêntico ao da
    página inteira, sem o custo de processar páginas longas (webtoon) inteiras."""
    if radius <= 0:
        return mask.copy()
    out = np.zeros_like(mask, dtype=bool)
    roi = _roi(mask, radius + 1)
    if roi is None:
        return out
    sub = mask[roi].astype(np.uint8)
    if radius >= LARGE_RADIUS and op == cv2.MORPH_DILATE:
        # Disco de raio grande: transformada de distância (custo linear, não r²).
        dist = cv2.distanceTransform((sub == 0).astype(np.uint8), cv2.DIST_L2, 5)
        out[roi] = dist <= radius
        return out
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
    out[roi] = cv2.morphologyEx(sub, op, kernel).astype(bool)
    return out


def dilate(mask: Mask, radius: int) -> Mask:
    return _morph(mask, radius, cv2.MORPH_DILATE)


def erode(mask: Mask, radius: int) -> Mask:
    return _morph(mask, radius, cv2.MORPH_ERODE)


def mask_bbox(mask: Mask) -> Box | None:
    roi = _roi(mask, 0)
    if roi is None:
        return None
    ys, xs = roi
    return {"x": xs.start, "y": ys.start, "width": xs.stop - xs.start,
            "height": ys.stop - ys.start}  # fmt: skip


def mask_digest(mask: Mask) -> str:
    """SHA-256 da máscara empacotada (forma + bits): identidade reproduzível."""
    packed = np.packbits(mask.astype(np.uint8), axis=None).tobytes()
    header = f"{mask.shape[0]}x{mask.shape[1]}:".encode()
    return hashlib.sha256(header + packed).hexdigest()


def color_distance_near(
    pixels: Pixels, color: NDArray[np.float64], near: Mask, pad: int, outside: float = 0.0
) -> NDArray[np.float64]:
    """``color_distance`` só no recorte de ``near`` (+``pad``); ``outside`` no resto.

    Em páginas longas, calcular a distância da página inteira para cada unidade
    dominava o tempo de renderização (avaliação real, 004-A).
    """
    out = np.full(pixels.shape[:2], outside, dtype=np.float64)
    roi = _roi(near, pad)
    if roi is not None:
        out[roi] = color_distance(pixels[roi], color)
    return out


def color_distance(pixels: Pixels, color: NDArray[np.float64]) -> NDArray[np.float64]:
    """Distância euclidiana RGB de cada pixel a uma cor."""
    diff = pixels.astype(np.float64) - color.reshape(1, 1, 3)
    distance: NDArray[np.float64] = np.sqrt((diff**2).sum(axis=2))
    return distance
