"""Regressão da ingestão segura: pastas, ZIP em streaming, limites, limpeza e originais."""

from __future__ import annotations

import io
import stat
import struct
import sys
import tempfile
import unicodedata
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image

from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.ingestion import ingest, scan_directory, scan_zip
from mcp_translate_img.ingestion.ingest import TEMP_PREFIX, natural_key
from mcp_translate_img.models import InputKind
from mcp_translate_img.validation import sha256_file


def png_bytes(size: tuple[int, int] = (40, 30), color: int = 255) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (color, color, color)).save(buf, format="PNG")
    return buf.getvalue()


def make_zip(path: Path, members: dict[str, bytes], method: int = zipfile.ZIP_DEFLATED) -> Path:
    with zipfile.ZipFile(path, "w", method) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def patch_central_size(path: Path, member_index: int, new_size: int) -> None:
    """Falsifica o tamanho descompactado declarado no diretório central."""
    data = bytearray(path.read_bytes())
    offset = -1
    for _ in range(member_index + 1):
        offset = data.index(b"PK\x01\x02", offset + 1)
    struct.pack_into("<I", data, offset + 24, new_size)
    path.write_bytes(bytes(data))


def leftover_temp_dirs() -> set[str]:
    return {p.name for p in Path(tempfile.gettempdir()).glob(TEMP_PREFIX + "*")}


# --------------------------------------------------------------------------- pastas


def test_directory_natural_order_and_hashes(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    for name in ("p10.png", "p2.png", "p1.png"):
        (root / name).write_bytes(png_bytes())
    (root / "readme.txt").write_text("ignorado")
    before = {p.name: sha256_file(p) for p in root.iterdir()}
    with ingest(root) as batch:
        assert batch.kind is InputKind.DIRECTORY
        assert [i.name for i in batch.images] == ["p1.png", "p2.png", "p10.png"]
        assert [i.id for i in batch.images] == ["img-0001", "img-0002", "img-0003"]
        assert all(i.info.decoded for i in batch.images)
        assert batch.images[0].sha256 == before["p1.png"]
    assert {p.name: sha256_file(p) for p in root.iterdir()} == before


def test_directory_per_file_limit(tmp_path: Path) -> None:
    (tmp_path / "a.png").write_bytes(png_bytes((200, 200)))
    size = (tmp_path / "a.png").stat().st_size
    with pytest.raises(InputValidationError, match="limite por arquivo"):
        scan_directory(tmp_path, AppConfig(max_input_bytes=size - 1))


def test_directory_total_limit(tmp_path: Path) -> None:
    for i in range(3):
        (tmp_path / f"{i}.png").write_bytes(png_bytes())
    size = (tmp_path / "0.png").stat().st_size
    with pytest.raises(InputValidationError, match="limite total"):
        scan_directory(tmp_path, AppConfig(max_total_bytes=size * 2 + 1))


def test_directory_count_limit(tmp_path: Path) -> None:
    for i in range(3):
        (tmp_path / f"{i}.png").write_bytes(png_bytes())
    with pytest.raises(InputValidationError, match="mais de 2"):
        scan_directory(tmp_path, AppConfig(max_files=2))


@pytest.mark.skipif(sys.platform != "win32", reason="junctions só existem no Windows")
def test_directory_with_junction_rejected(tmp_path: Path) -> None:
    import _winapi

    root = tmp_path / "in"
    root.mkdir()
    (root / "p1.png").write_bytes(png_bytes())
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.png").write_bytes(png_bytes())
    _winapi.CreateJunction(str(outside), str(root / "link"))  # type: ignore[attr-defined]
    with pytest.raises(InputValidationError, match="junction"):
        scan_directory(root, AppConfig())


def test_directory_symlink_rejected(tmp_path: Path) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (tmp_path / "real.png").write_bytes(png_bytes())
    try:
        (root / "link.png").symlink_to(tmp_path / "real.png")
    except (OSError, NotImplementedError):
        pytest.skip("symlink indisponível sem privilégio (Windows)")
    with pytest.raises(InputValidationError, match="links"):
        scan_directory(root, AppConfig())


def test_directory_unicode_collision(tmp_path: Path) -> None:
    nfc = unicodedata.normalize("NFC", "página.png")
    nfd = unicodedata.normalize("NFD", "página.png")
    (tmp_path / nfc).write_bytes(png_bytes())
    try:
        (tmp_path / nfd).write_bytes(png_bytes(color=0))
    except OSError:
        pytest.skip("sistema de arquivos não aceita a variante NFD")
    if len(list(tmp_path.iterdir())) < 2:
        pytest.skip("sistema de arquivos normaliza Unicode (ex.: APFS)")
    with pytest.raises(InputValidationError, match="colisão"):
        scan_directory(tmp_path, AppConfig())


def test_directory_corrupt_image_isolated(tmp_path: Path) -> None:
    (tmp_path / "ok.png").write_bytes(png_bytes())
    (tmp_path / "broken.png").write_bytes(png_bytes()[:60])  # truncado
    with ingest(tmp_path) as batch:
        assert [i.name for i in batch.images] == ["ok.png"]
        assert [e.name for e in batch.errors] == ["broken.png"]
        assert (
            "corrompida ou truncada" in batch.errors[0].error
            or "não é PNG" in batch.errors[0].error
        )


# --------------------------------------------------------------------------- ZIP


def test_zip_extracted_streaming_and_cleaned(tmp_path: Path) -> None:
    archive = make_zip(
        tmp_path / "ch.zip", {"p2.png": png_bytes(), "p10.png": png_bytes(), "p1.png": png_bytes()}
    )
    before = sha256_file(archive)
    with ingest(archive) as batch:
        assert batch.kind is InputKind.ZIP
        work = batch.work_dir
        assert work is not None and work.is_dir()
        assert [i.name for i in batch.images] == ["p1.png", "p2.png", "p10.png"]
        # Nomes no disco são gerados pelo programa; o original é só rótulo.
        assert sorted(p.name for p in work.iterdir()) == ["0001.png", "0002.png", "0003.png"]
        assert all(i.path.parent == work for i in batch.images)
        assert batch.total_bytes == sum(len(png_bytes()) for _ in range(3))
    assert not work.exists(), "diretório temporário deve ser removido"
    assert sha256_file(archive) == before, "ZIP original não pode mudar"


def test_zip_temp_cleaned_on_error_and_interrupt(tmp_path: Path) -> None:
    archive = make_zip(tmp_path / "ch.zip", {"p1.png": png_bytes()})
    seen: list[Path] = []
    with pytest.raises(RuntimeError), ingest(archive) as batch:
        assert batch.work_dir is not None
        seen.append(batch.work_dir)
        raise RuntimeError("falha no meio da análise")
    with pytest.raises(KeyboardInterrupt), ingest(archive) as batch:
        assert batch.work_dir is not None
        seen.append(batch.work_dir)
        raise KeyboardInterrupt
    assert seen and not any(p.exists() for p in seen)


def test_zip_temp_cleaned_on_security_failure(tmp_path: Path) -> None:
    big = png_bytes((300, 300))
    archive = make_zip(tmp_path / "ch.zip", {"a.png": big, "b.png": big})
    before = leftover_temp_dirs()
    with (
        pytest.raises(InputValidationError, match="excede"),
        ingest(archive, AppConfig(max_total_bytes=len(big) + 10)),
    ):
        pass  # pragma: no cover
    assert leftover_temp_dirs() == before


def test_zip_lying_header_rejected_and_cleaned(tmp_path: Path) -> None:
    """Tamanho declarado falsificado para baixo: o membro é rejeitado (CRC ou
    contagem real) e nada fica no disco."""
    payload = png_bytes() + b"\0" * 300_000
    archive = make_zip(tmp_path / "liar.zip", {"a.png": payload})
    compressed = zipfile.ZipFile(archive).infolist()[0].compress_size
    patch_central_size(archive, 0, compressed)  # razão declarada ~1: passa no pré-filtro
    before = leftover_temp_dirs()
    with pytest.raises(InputValidationError), ingest(archive, AppConfig(max_input_bytes=100_000)):
        pass  # pragma: no cover
    assert leftover_temp_dirs() == before


class _LyingArchive:
    """Arquivo cujo membro entrega mais bytes do que declara (testa o contador real)."""

    def __init__(self, produced: int) -> None:
        self.produced = produced

    def open(self, _info: zipfile.ZipInfo) -> io.BytesIO:
        return io.BytesIO(b"\0" * self.produced)


@pytest.mark.parametrize(
    ("produced", "config_kwargs", "budget", "match"),
    [
        (5_000, {"max_input_bytes": 4_096}, 10**9, "limite por arquivo"),
        (5_000, {}, 4_096, "limite total do lote"),
    ],
)
def test_extract_counts_real_bytes(
    tmp_path: Path, produced: int, config_kwargs: dict[str, int], budget: int, match: str
) -> None:
    """Regressão: a contagem usa os bytes efetivamente lidos, não o cabeçalho."""
    from pathlib import PurePosixPath

    from mcp_translate_img.ingestion.ingest import ScannedFile, _extract_member

    item = ScannedFile(name=PurePosixPath("a.png"), size=10, zip_info=zipfile.ZipInfo("a.png"))
    with pytest.raises(InputValidationError, match=match):
        _extract_member(
            _LyingArchive(produced),  # type: ignore[arg-type]
            item,
            tmp_path / "0001.png",
            AppConfig(**config_kwargs),
            budget,
        )


def test_extract_refuses_overwrite(tmp_path: Path) -> None:
    from pathlib import PurePosixPath

    from mcp_translate_img.ingestion.ingest import ScannedFile, _extract_member

    target = tmp_path / "0001.png"
    target.write_bytes(b"existente")
    item = ScannedFile(name=PurePosixPath("a.png"), size=3, zip_info=zipfile.ZipInfo("a.png"))
    with pytest.raises(InputValidationError):
        _extract_member(_LyingArchive(3), item, target, AppConfig(), 10**9)  # type: ignore[arg-type]
    assert target.read_bytes() == b"existente"


def test_zip_declared_size_mismatch_rejected(tmp_path: Path) -> None:
    data = png_bytes()
    archive = make_zip(tmp_path / "liar.zip", {"a.png": data}, method=zipfile.ZIP_STORED)
    patch_central_size(archive, 0, len(data) + 50)  # declara mais do que existe
    with pytest.raises(InputValidationError), ingest(archive):
        pass  # pragma: no cover


@pytest.mark.parametrize(
    ("members", "match"),
    [
        ({"../evil.png": b"x"}, "traversal"),
        ({"/abs.png": b"x"}, "absoluto"),
        ({"C:/evil.png": b"x"}, "unidade"),
        ({"CON.png": b"x"}, "reservado"),
        ({"page.png:ads": b"x"}, "Alternate Data Stream"),
        ({"ok.png ": b"x"}, "ponto ou espaço"),
        ({"a.png": b"x", "A.PNG": b"y"}, "colisão"),
        ({"Página.png": b"x", unicodedata.normalize("NFD", "Página.png"): b"y"}, "colisão"),
        ({"a.png": b"x", "a.png/b.png": b"y"}, "pasta o nome do arquivo"),
        ({"nested.zip": b"PK"}, "inesperado"),
        ({"run.exe": b"MZ"}, "inesperado"),
    ],
)
def test_zip_malicious_members_rejected(
    tmp_path: Path, members: dict[str, bytes], match: str
) -> None:
    archive = make_zip(tmp_path / "bad.zip", members)
    before = leftover_temp_dirs()
    with pytest.raises(InputValidationError, match=match):
        scan_zip(archive, AppConfig())
    with pytest.raises(InputValidationError, match=match), ingest(archive):
        pass  # pragma: no cover
    assert leftover_temp_dirs() == before, "nada deve ser extraído"


def test_zip_symlink_and_encrypted_rejected(tmp_path: Path) -> None:
    link = tmp_path / "link.zip"
    with zipfile.ZipFile(link, "w") as zf:
        info = zipfile.ZipInfo("link.png")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(InputValidationError, match="symlink"):
        scan_zip(link, AppConfig())
    enc = make_zip(tmp_path / "enc.zip", {"a.png": b"x"}, method=zipfile.ZIP_STORED)
    data = bytearray(enc.read_bytes())
    data[data.index(b"PK\x01\x02") + 8] |= 0x1  # bit "criptografado" no diretório central
    enc.write_bytes(bytes(data))
    with pytest.raises(InputValidationError, match="criptografado"):
        scan_zip(enc, AppConfig())


def test_zip_bomb_ratio_rejected(tmp_path: Path) -> None:
    archive = make_zip(tmp_path / "bomb.zip", {"a.png": b"\0" * 5_000_000})
    with pytest.raises(InputValidationError, match="compressão"):
        scan_zip(archive, AppConfig())


def test_zip_count_limit(tmp_path: Path) -> None:
    archive = make_zip(tmp_path / "many.zip", {f"{i}.png": png_bytes() for i in range(5)})
    with pytest.raises(InputValidationError, match="entradas"):
        scan_zip(archive, AppConfig(max_files=4))


def test_zip_corrupt_image_isolated(tmp_path: Path) -> None:
    good = png_bytes()
    archive = make_zip(tmp_path / "ch.zip", {"1.png": good, "2.png": good[:70], "3.png": good})
    with ingest(archive) as batch:
        assert [i.name for i in batch.images] == ["1.png", "3.png"]
        assert [(e.name, e.id) for e in batch.errors] == [("2.png", "img-0002")]
        assert [i.id for i in batch.images] == ["img-0001", "img-0003"]


def test_zip_with_directories_accepted(tmp_path: Path) -> None:
    archive = make_zip(tmp_path / "ch.zip", {"cap1/": b"", "cap1/p1.png": png_bytes()})
    with ingest(archive) as batch:
        assert [i.name for i in batch.images] == ["cap1/p1.png"]


def test_single_image_corrupt_raises(tmp_path: Path) -> None:
    path = tmp_path / "x.png"
    path.write_bytes(png_bytes()[:50])
    with pytest.raises(InputValidationError), ingest(path):
        pass  # pragma: no cover


def test_missing_input(tmp_path: Path) -> None:
    with pytest.raises(InputValidationError, match="não encontrada"), ingest(tmp_path / "nope"):
        pass  # pragma: no cover


def test_natural_key_mixed() -> None:
    names = ["p10.png", "P2.png", "p1.png", "cover.png"]
    assert sorted(names, key=natural_key) == ["cover.png", "p1.png", "P2.png", "p10.png"]


def test_image_factory_fixture_unused(image_factory: Callable[..., Path]) -> None:
    assert image_factory().exists()
