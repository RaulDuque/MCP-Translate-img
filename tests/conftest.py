"""Fixtures compartilhadas. Todas as imagens são sintéticas, geradas no teste."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]

try:  # Testes da Fase 4 exigem o extra [render] (OpenCV, NumPy, fontTools).
    import cv2  # noqa: F401
    import fontTools  # noqa: F401
except ImportError:
    collect_ignore_glob = ["test_render_*.py"]


def make_image(path: Path, fmt: str = "PNG", size: tuple[int, int] = (64, 48)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (255, 255, 255)).save(path, format=fmt)
    return path


@pytest.fixture
def image_factory(tmp_path: Path) -> Callable[..., Path]:
    def factory(name: str = "page.png", fmt: str = "PNG", size: tuple[int, int] = (64, 48)) -> Path:
        return make_image(tmp_path / "in" / name, fmt, size)

    return factory


@pytest.fixture
def png(image_factory: Callable[..., Path]) -> Path:
    return image_factory()


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    return tmp_path / "out"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isola os testes de variáveis MCP_TRANSLATE_IMG_* do ambiente do desenvolvedor."""
    import os

    for key in list(os.environ):
        if key.startswith("MCP_TRANSLATE_IMG_"):
            monkeypatch.delenv(key)
