"""Regressão: nomes perigosos, colisões normalizadas e links (auditoria da Fase 1)."""

from __future__ import annotations

import sys
import unicodedata
from pathlib import Path, PurePosixPath

import pytest

from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.ingestion.paths import (
    CollisionGuard,
    collision_key,
    ensure_inside,
    is_link_or_reparse_point,
    is_reserved_windows_name,
    validate_relative_name,
)


@pytest.mark.parametrize(
    "name",
    ["CON", "con.png", "PRN.jpg", "aux.webp", "NUL", "nul.tar.png", "COM1.png", "lpt9.png",
     "COM\u00b9.png", "CONIN$", "conout$.png", "Con .png"],
)  # fmt: skip
def test_reserved_windows_names_detected(name: str) -> None:
    assert is_reserved_windows_name(name)
    with pytest.raises(InputValidationError):
        validate_relative_name(f"pasta/{name}")


@pytest.mark.parametrize("name", ["console.png", "COM10.png", "lpt0.png", "aux_1.png", "nulo.png"])
def test_similar_but_allowed_names(name: str) -> None:
    assert not is_reserved_windows_name(name)
    validate_relative_name(name)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("page.png:hidden", "Alternate Data Stream"),
        ("page.png::$DATA", "Alternate Data Stream"),
        ("dir:stream/page.png", "Alternate Data Stream"),
        ("../evil.png", "traversal"),
        ("a/../../evil.png", "traversal"),
        ("a/./b.png", "vazio"),
        ("a//b.png", "vazio"),
        ("/abs/evil.png", "absoluto"),
        ("\\\\server\\share\\evil.png", "absoluto"),
        ("C:/win.png", "unidade"),
        ("C:\\win.png", "unidade"),
        ("c:relative.png", "unidade"),
        ("page.png.", "ponto ou espaço"),
        ("page.png ", "ponto ou espaço"),
        ("dir./page.png", "ponto ou espaço"),
        ("a<b.png", "proibidos"),
        ('a"b.png', "proibidos"),
        ("a|b.png", "proibidos"),
        ("a?b.png", "proibidos"),
        ("a*b.png", "proibidos"),
        ("tab\there.png", "controle"),
        ("nul\x00.png", "controle"),
        ("", "vazio"),
    ],
)
def test_dangerous_names_rejected(name: str, reason: str) -> None:
    with pytest.raises(InputValidationError, match=reason):
        validate_relative_name(name)


def test_long_and_deep_names_rejected() -> None:
    with pytest.raises(InputValidationError, match="longo"):
        validate_relative_name("a" * 256 + ".png")
    with pytest.raises(InputValidationError, match="profundidade"):
        validate_relative_name("/".join(["d"] * 40) + "/p.png")


def test_valid_names_normalized_to_nfc() -> None:
    nfd = unicodedata.normalize("NFD", "capítulo 1/página 02.png")
    result = validate_relative_name(nfd.replace("/", "\\"))
    assert result == PurePosixPath(unicodedata.normalize("NFC", "capítulo 1/página 02.png"))


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("page.png", "PAGE.PNG"),
        ("Página.png", unicodedata.normalize("NFD", "Página.png")),
        ("page.png", "\uff50\uff41\uff47\uff45.png"),  # largura total
        ("dir/a.png", "DIR/A.png"),
        ("straße.png", "STRASSE.png"),  # casefold
    ],
)
def test_collisions_after_normalization(first: str, second: str) -> None:
    guard = CollisionGuard()
    guard.add(validate_relative_name(first), first)
    with pytest.raises(InputValidationError, match="colisão"):
        guard.add(validate_relative_name(second), second)


def test_file_directory_clash_both_orders() -> None:
    guard = CollisionGuard()
    guard.add(PurePosixPath("a.png"), "a.png")
    with pytest.raises(InputValidationError, match="pasta o nome do arquivo"):
        guard.add(PurePosixPath("A.PNG/b.png"), "A.PNG/b.png")
    guard = CollisionGuard()
    guard.add(PurePosixPath("x/b.png"), "x/b.png")
    with pytest.raises(InputValidationError, match="colisão"):
        guard.add(PurePosixPath("X"), "X")


def test_distinct_names_accepted() -> None:
    guard = CollisionGuard()
    for name in ("p1.png", "p2.png", "sub/p1.png", "sub2/p1.png"):
        guard.add(PurePosixPath(name), name)
    assert collision_key(PurePosixPath("ÁB.png")) == collision_key(PurePosixPath("áb.png"))


def test_ensure_inside(tmp_path: Path) -> None:
    assert ensure_inside(tmp_path, tmp_path / "a" / "b.png").is_relative_to(tmp_path.resolve())
    with pytest.raises(InputValidationError, match="escapa"):
        ensure_inside(tmp_path / "root", tmp_path / "root" / ".." / "x.png")


def test_regular_file_and_dir_are_not_links(tmp_path: Path) -> None:
    (tmp_path / "f.txt").write_text("x")
    assert not is_link_or_reparse_point(tmp_path / "f.txt")
    assert not is_link_or_reparse_point(tmp_path)
    assert is_link_or_reparse_point(tmp_path / "missing")  # erro de leitura → pior caso


@pytest.mark.skipif(sys.platform != "win32", reason="junctions só existem no Windows")
def test_windows_junction_detected_without_is_junction(tmp_path: Path) -> None:
    """Regressão: no Python 3.11 não existe Path.is_junction; a detecção usa
    st_file_attributes (FILE_ATTRIBUTE_REPARSE_POINT). Criar junction não exige
    privilégio de administrador."""
    import _winapi

    target = tmp_path / "target"
    target.mkdir()
    junction = tmp_path / "junction"
    _winapi.CreateJunction(str(target), str(junction))  # type: ignore[attr-defined]
    assert is_link_or_reparse_point(junction)
