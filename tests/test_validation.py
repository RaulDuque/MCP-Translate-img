from __future__ import annotations

import stat
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.models import ImageFormat, InputKind
from mcp_translate_img.validation import (
    check_zip_member_name,
    inspect_input,
    sha256_file,
    validate_output,
)


@pytest.mark.parametrize(
    ("name", "fmt", "expected"),
    [
        ("a.png", "PNG", ImageFormat.PNG),
        ("a.jpg", "JPEG", ImageFormat.JPEG),
        ("a.webp", "WEBP", ImageFormat.WEBP),
    ],
)
def test_image_formats_detected_by_content(
    image_factory: Callable[..., Path], name: str, fmt: str, expected: ImageFormat
) -> None:
    info = inspect_input(image_factory(name, fmt, (30, 20)))
    assert info.kind is InputKind.IMAGE
    assert info.image is not None
    assert info.image.format is expected
    assert (info.image.width, info.image.height) == (30, 20)


def test_mismatched_extension_uses_real_content(image_factory: Callable[..., Path]) -> None:
    info = inspect_input(image_factory("disguised.png", "JPEG"))
    assert info.image is not None and info.image.format is ImageFormat.JPEG


def test_non_image_rejected(tmp_path: Path) -> None:
    fake = tmp_path / "fake.png"
    fake.write_bytes(b"not an image at all")
    with pytest.raises(InputValidationError, match="não é PNG"):
        inspect_input(fake)


def test_unsupported_image_format_rejected(image_factory: Callable[..., Path]) -> None:
    with pytest.raises(InputValidationError):
        inspect_input(image_factory("a.bmp", "BMP"))


def test_empty_and_missing_rejected(tmp_path: Path) -> None:
    empty = tmp_path / "e.png"
    empty.touch()
    with pytest.raises(InputValidationError, match="vazio"):
        inspect_input(empty)
    with pytest.raises(InputValidationError, match="não encontrada"):
        inspect_input(tmp_path / "missing.png")


def test_pixel_and_size_limits(image_factory: Callable[..., Path]) -> None:
    path = image_factory(size=(100, 100))
    with pytest.raises(InputValidationError, match="pixels"):
        inspect_input(path, AppConfig(max_image_pixels=9_999))
    with pytest.raises(InputValidationError, match="bytes"):
        inspect_input(path, AppConfig(max_input_bytes=10))


def test_directory_input(image_factory: Callable[..., Path], tmp_path: Path) -> None:
    image_factory("p1.png")
    image_factory("sub/p2.jpg", "JPEG")
    (tmp_path / "in" / "notes.txt").write_text("ignored")
    info = inspect_input(tmp_path / "in")
    assert info.kind is InputKind.DIRECTORY
    assert info.members == ("p1.png", "sub/p2.jpg")
    with pytest.raises(InputValidationError, match="mais de 1"):
        inspect_input(tmp_path / "in", AppConfig(max_files=1))


def test_empty_directory_rejected(tmp_path: Path) -> None:
    with pytest.raises(InputValidationError, match="nenhuma imagem"):
        inspect_input(tmp_path)


def test_directory_with_symlink_rejected(
    image_factory: Callable[..., Path], tmp_path: Path
) -> None:
    target = image_factory("p1.png")
    try:
        (tmp_path / "in" / "link.png").symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("criação de symlink indisponível neste sistema (Windows sem privilégio)")
    with pytest.raises(InputValidationError, match="simbólicos"):
        inspect_input(tmp_path / "in")


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def test_zip_input_listed_not_extracted(png: Path, tmp_path: Path) -> None:
    archive = _zip(tmp_path / "ch.zip", {"001.png": png.read_bytes(), "002.png": png.read_bytes()})
    info = inspect_input(archive)
    assert info.kind is InputKind.ZIP
    assert info.members == ("001.png", "002.png")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ch.zip", "in"]


@pytest.mark.parametrize(
    "name",
    ["../evil.png", "a/../../evil.png", "/abs.png", "C:/win.png", "C:\\win.png", "a\x01.png"],
)
def test_zip_member_names_rejected(name: str) -> None:
    with pytest.raises(InputValidationError):
        check_zip_member_name(name)


def test_zip_with_traversal_rejected(png: Path, tmp_path: Path) -> None:
    archive = _zip(tmp_path / "bad.zip", {"../evil.png": png.read_bytes()})
    with pytest.raises(InputValidationError, match="traversal"):
        inspect_input(archive)


def test_zip_with_unexpected_file_rejected(png: Path, tmp_path: Path) -> None:
    archive = _zip(tmp_path / "bad.zip", {"001.png": png.read_bytes(), "run.exe": b"MZ"})
    with pytest.raises(InputValidationError, match="inesperado"):
        inspect_input(archive)


def test_zip_with_symlink_rejected(tmp_path: Path) -> None:
    path = tmp_path / "link.zip"
    with zipfile.ZipFile(path, "w") as zf:
        info = zipfile.ZipInfo("link.png")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(InputValidationError, match="symlink"):
        inspect_input(path)


def test_zip_bomb_ratio_rejected(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "bomb.zip", {"a.png": b"\0" * 5_000_000})
    with pytest.raises(InputValidationError, match="compressão"):
        inspect_input(archive)


def test_zip_uncompressed_limit(png: Path, tmp_path: Path) -> None:
    archive = _zip(tmp_path / "big.zip", {"a.png": png.read_bytes(), "b.png": png.read_bytes()})
    with pytest.raises(InputValidationError, match="descompactado"):
        inspect_input(archive, AppConfig(max_uncompressed_bytes=png.stat().st_size + 1))


def test_zip_duplicate_names_rejected(png: Path, tmp_path: Path) -> None:
    archive = _zip(tmp_path / "dup.zip", {"A.png": png.read_bytes(), "a.png": png.read_bytes()})
    with pytest.raises(InputValidationError, match="duplicada"):
        inspect_input(archive)


def test_output_rules(png: Path, tmp_path: Path) -> None:
    info = inspect_input(png)
    assert validate_output(info, tmp_path / "out") == (tmp_path / "out").resolve()
    with pytest.raises(InputValidationError, match="própria entrada"):
        validate_output(info, png)
    with pytest.raises(InputValidationError, match="separada"):
        validate_output(info, png.parent)
    with pytest.raises(InputValidationError, match="dentro da pasta de saída"):
        validate_output(info, tmp_path)
    existing_file = tmp_path / "file.txt"
    existing_file.write_text("x")
    with pytest.raises(InputValidationError, match="é um arquivo"):
        validate_output(info, existing_file)


def test_output_inside_input_directory_rejected(png: Path) -> None:
    info = inspect_input(png.parent)
    with pytest.raises(InputValidationError, match="dentro da pasta de entrada"):
        validate_output(info, png.parent / "out")


def test_sha256_file(tmp_path: Path) -> None:
    path = tmp_path / "x.bin"
    path.write_bytes(b"abc")
    assert sha256_file(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
