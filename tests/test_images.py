"""Regressão: decodificação integral, bombas de pixels e normalização de modos."""

from __future__ import annotations

import io
import struct
import zlib
from pathlib import Path

import pytest
from PIL import Image

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.ingestion import inspect_image, load_rgb


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def huge_png_header(width: int, height: int) -> bytes:
    """PNG minúsculo em bytes que *declara* dimensões gigantes (bomba de pixels)."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    idat = zlib.compress(b"\0" * 64)
    return (
        b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    )


def test_pixel_bomb_rejected_before_decoding(tmp_path: Path) -> None:
    path = tmp_path / "bomb.png"
    path.write_bytes(huge_png_header(60_000, 60_000))
    assert path.stat().st_size < 500
    with pytest.raises(InputValidationError, match="pixels"):
        inspect_image(path, AppConfig())


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_truncated_image_rejected(tmp_path: Path, fmt: str) -> None:
    buf = io.BytesIO()
    Image.effect_noise((256, 256), 64).convert("RGB").save(buf, format=fmt)
    data = buf.getvalue()
    path = tmp_path / f"cut.{fmt.lower()}"
    path.write_bytes(data[: int(len(data) * 0.6)])
    if fmt == "JPEG":
        # Cabeçalho íntegro: só a decodificação integral percebe o corte.
        assert inspect_image(path, AppConfig(), decode=False).width == 256
    # PNG (EXIF/zTXt lidos na abertura) e WEBP (decodificador criado na abertura)
    # já falham antes; em todos os casos a decodificação integral recusa.
    with pytest.raises(InputValidationError, match="corrompida ou truncada"):
        inspect_image(path, AppConfig(), decode=True)


def test_garbage_after_valid_header_rejected(tmp_path: Path) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), "white").save(buf, format="PNG")
    data = bytearray(buf.getvalue())
    idat = data.index(b"IDAT")
    data[idat + 4 : idat + 20] = b"\xff" * 16  # corrompe o fluxo comprimido
    path = tmp_path / "garbage.png"
    path.write_bytes(bytes(data))
    with pytest.raises(InputValidationError):
        inspect_image(path, AppConfig())


def test_exif_orientation_reported_not_applied(tmp_path: Path) -> None:
    img = Image.new("RGB", (80, 40), "white")
    exif = Image.Exif()
    exif[0x0112] = 6  # rotacionar 90° na exibição
    path = tmp_path / "rot.jpg"
    img.save(path, format="JPEG", exif=exif.tobytes())
    info = inspect_image(path, AppConfig())
    assert (info.width, info.height) == (80, 40)
    assert any("Orientation=6" in w for w in info.warnings)
    assert load_rgb(path).size == (80, 40), "coordenadas ficam no espaço dos pixels armazenados"


def test_rgba_composited_on_white_and_original_untouched(tmp_path: Path) -> None:
    path = tmp_path / "alpha.png"
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(path)
    before = path.read_bytes()
    rgb = load_rgb(path)
    assert rgb.mode == "RGB"
    assert rgb.getpixel((5, 5)) == (255, 255, 255)
    assert path.read_bytes() == before


@pytest.mark.parametrize("mode", ["L", "P", "CMYK", "I;16"])
def test_modes_converted_to_rgb(tmp_path: Path, mode: str) -> None:
    img = Image.new(mode, (12, 12))
    fmt = "JPEG" if mode == "CMYK" else "PNG"
    path = tmp_path / f"m.{fmt.lower()}"
    img.save(path, format=fmt)
    assert load_rgb(path).mode == "RGB"


def test_extension_mismatch_warned(tmp_path: Path) -> None:
    path = tmp_path / "pic.bin"
    Image.new("RGB", (5, 5)).save(path, format="PNG")
    info = inspect_image(path, AppConfig())
    assert any("extensão" in w for w in info.warnings)
