from __future__ import annotations

import importlib

import pytest

import mcp_translate_img


def test_version_matches_metadata() -> None:
    from importlib.metadata import version

    assert mcp_translate_img.__version__ == version("mcp-translate-img")


@pytest.mark.parametrize(
    "module",
    [
        "mcp_translate_img.api",
        "mcp_translate_img.cli",
        "mcp_translate_img.config",
        "mcp_translate_img.errors",
        "mcp_translate_img.interfaces",
        "mcp_translate_img.models",
        "mcp_translate_img.validation",
    ],
)
def test_modules_import(module: str) -> None:
    assert importlib.import_module(module)


def test_public_api_exports_exist() -> None:
    for name in mcp_translate_img.__all__:
        assert hasattr(mcp_translate_img, name), name
