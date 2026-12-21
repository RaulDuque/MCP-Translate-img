"""Checkpoint 3.1: provedores de tradução e pacotes locais."""

from __future__ import annotations

import hashlib
import io
import json
import socket
import stat
import urllib.request
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img.cli import main
from mcp_translate_img.errors import LanguagePairUnavailableError, TranslationUnavailableError
from mcp_translate_img.translation import (
    MockTranslationProvider,
    TranslationProvider,
    make_provider,
)
from mcp_translate_img.translation import packages as pk
from mcp_translate_img.translation.argos import ArgosTranslationProvider, split_sentences

# ------------------------------------------------------------------------ mock


def test_mock_is_marked_and_never_looks_like_translation() -> None:
    mock = MockTranslationProvider()
    assert isinstance(mock, TranslationProvider)
    assert mock.is_mock and not mock.is_remote
    assert mock.translate_texts(["Hello", "⟦T0⟧ runs"], "en", "pt-br") == [
        "[mock→pt-BR] Hello",
        "[mock→pt-BR] ⟦T0⟧ runs",
    ]


def test_mock_pairs_and_failures() -> None:
    mock = MockTranslationProvider(pairs=[("en", "pt-BR")], fail_on=["BOOM"])
    with pytest.raises(LanguagePairUnavailableError):
        mock.translate_texts(["x"], "ko", "pt-BR")
    with pytest.raises(RuntimeError, match="falha simulada"):
        mock.translate_texts(["ok", "BOOM"], "en", "pt-BR")


def test_make_provider() -> None:
    assert make_provider("mock").is_mock
    assert make_provider("argos").name == "argos-ct2"
    with pytest.raises(Exception, match="desconhecido"):
        make_provider("google")


# --------------------------------------------------------------------- rotas


def test_routes_direct_pivot_and_unavailable() -> None:
    assert [p.key for p in pk.packages_for_pair("en", "pt-BR")] == ["en_pb"]
    assert [p.key for p in pk.packages_for_pair("ko", "pt-BR")] == ["ko_en", "en_pb"]
    assert [p.key for p in pk.packages_for_pair("zh-Hans", "pt-BR")] == ["zh_en", "en_pb"]
    with pytest.raises(LanguagePairUnavailableError, match="nenhum pacote"):
        pk.packages_for_pair("es", "pt-BR")  # es_en é BPE (não suportado)
    with pytest.raises(LanguagePairUnavailableError, match="iguais"):
        pk.packages_for_pair("en", "en")
    with pytest.raises(LanguagePairUnavailableError):
        pk.packages_for_pair("und", "pt-BR")


def test_catalog_license_flags() -> None:
    assert pk.CATALOG["en_pb"].license == "CC-BY-4.0" and pk.CATALOG["en_pb"].license_verified
    assert not pk.CATALOG["ko_en"].license_verified
    assert not pk.CATALOG["es_en"].supported


def test_split_sentences_keeps_interjections() -> None:
    assert split_sentences("Huh? What was that?") == ["Huh?", "What was that?"]
    assert split_sentences("どこ？ 止まれ！") == ["どこ？", "止まれ！"]
    assert split_sentences("  ") == []
    assert all(len(s) <= 400 for s in split_sentences("a" * 1000))


# ------------------------------------------------------------- pacotes falsos


def make_archive(
    path: Path,
    *,
    key: str = "en_pb",
    version: str = "1.9",
    extra: dict[str, bytes] | None = None,
    meta: dict[str, Any] | None = None,
    symlink: str | None = None,
) -> pk.MtPackage:
    top = f"translate-{key}-{version.replace('.', '_')}"
    src, tgt = key.split("_")
    metadata = {"package_version": version, "from_code": src, "to_code": tgt, **(meta or {})}
    files = {
        "metadata.json": json.dumps(metadata).encode(),
        "sentencepiece.model": b"spm",
        "model/model.bin": b"bin" * 100,
        "model/config.json": b"{}",
        "stanza/en/tokenize/ewt.pt": b"ignored",
        **(extra or {}),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(top + "/", b"")
        for rel, data in files.items():
            zf.writestr(f"{top}/{rel}" if not rel.startswith("/") else rel, data)
        if symlink:
            info = zipfile.ZipInfo(f"{top}/{symlink}")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "/etc/passwd")
    path.write_bytes(buf.getvalue())
    return replace(
        pk.CATALOG[key],
        sha256=hashlib.sha256(buf.getvalue()).hexdigest(),
        size=len(buf.getvalue()),
    )


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("acesso à rede proibido neste teste")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


def test_install_from_local_file(tmp_path: Path, no_network: None) -> None:
    archive = tmp_path / "a.argosmodel"
    package = make_archive(archive)
    models = tmp_path / "models"
    assert pk.install_package(package, models, from_file=archive)["method"] == "local_file"
    status = pk.check_package(package, models, verify=True)
    assert status.ok, status.problem
    installed = status.path
    assert not (installed / "stanza").exists(), "stanza é ignorada"
    record = json.loads((installed / pk.INSTALL_RECORD).read_text(encoding="utf-8"))
    assert record["license"] == "CC-BY-4.0" and record["archive_sha256"] == package.sha256
    # Idempotente e sem sobrescrever.
    assert pk.install_package(package, models, from_file=archive)["method"] == "already_present"
    assert [p.name for p in pk.translation_dir(models).iterdir()] == ["en_pb"]
    # Arquivo adulterado é detectado no --verify.
    (installed / "model" / "model.bin").write_bytes(b"bon" * 100)
    assert not pk.check_package(package, models, verify=True).ok
    assert pk.check_package(package, models).ok, "sem --verify só confere tamanho"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"extra": {"../evil.txt": b"x"}}, "inesperado|fora"),
        ({"extra": {"/abs.txt": b"x"}}, "inválido|fora"),
        ({"extra": {"model/evil.py": b"x"}}, "inesperado"),
        ({"symlink": "model/link"}, "especial"),
        ({"meta": {"to_code": "es"}}, "não corresponde"),
        ({"meta": {"package_version": "9.9"}}, "não corresponde"),
    ],
)
def test_install_rejects_bad_archives(
    tmp_path: Path, no_network: None, kwargs: dict[str, Any], message: str
) -> None:
    archive = tmp_path / "bad.argosmodel"
    package = make_archive(archive, **kwargs)
    models = tmp_path / "models"
    with pytest.raises(TranslationUnavailableError, match=message):
        pk.install_package(package, models, from_file=archive)
    base = pk.translation_dir(models)
    assert not (base / "en_pb").exists()
    assert list(base.iterdir()) == [], "temporários removidos, nada instalado"
    assert not (tmp_path / "evil.txt").exists()


def test_install_rejects_checksum_and_size(tmp_path: Path, no_network: None) -> None:
    archive = tmp_path / "a.argosmodel"
    package = make_archive(archive)
    models = tmp_path / "models"
    with pytest.raises(TranslationUnavailableError, match="SHA-256"):
        pk.install_package(replace(package, sha256="0" * 64), models, from_file=archive)
    with pytest.raises(TranslationUnavailableError, match="tamanho"):
        pk.install_package(replace(package, size=1), models, from_file=archive)


def test_existing_invalid_install_is_preserved(tmp_path: Path, no_network: None) -> None:
    archive = tmp_path / "a.argosmodel"
    package = make_archive(archive)
    models = tmp_path / "models"
    target = pk.translation_dir(models) / "en_pb"
    target.mkdir(parents=True)
    (target / "meu-arquivo.txt").write_text("não apagar", encoding="utf-8")
    with pytest.raises(TranslationUnavailableError, match="Nada foi alterado"):
        pk.install_package(package, models, from_file=archive)
    assert (target / "meu-arquivo.txt").read_text(encoding="utf-8") == "não apagar"


def test_license_gate_and_offline(tmp_path: Path, no_network: None) -> None:
    archive = tmp_path / "a.argosmodel"
    package = make_archive(archive, key="ko_en", version="1.1")
    models = tmp_path / "models"
    with pytest.raises(TranslationUnavailableError, match="accept-unverified-license"):
        pk.install_package(package, models, from_file=archive)
    pk.install_package(package, models, from_file=archive, accept_unverified_license=True)
    with pytest.raises(TranslationUnavailableError, match="offline"):
        pk.install_package(pk.CATALOG["en_pb"], models, allow_download=False)
    with pytest.raises(TranslationUnavailableError, match=r"BPE|bpe"):
        pk.install_package(pk.CATALOG["es_en"], models, allow_download=False)


def test_provider_never_downloads(tmp_path: Path, no_network: None) -> None:
    provider = ArgosTranslationProvider(tmp_path / "vazio")
    assert provider.route("ko", "pt-BR") == ["ko", "en", "pt-BR"]
    with pytest.raises(TranslationUnavailableError, match="mt-models prepare --package en_pb"):
        provider.translate_texts(["hi"], "en", "pt-BR")
    with pytest.raises(LanguagePairUnavailableError):
        provider.translate_texts(["hi"], "en", "fr")


def test_cli_mt_models(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["mt-models", "list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {r["key"] for r in rows} >= {"en_pb", "ko_en"}
    assert main(["mt-models", "status", "--models-dir", str(tmp_path), "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert not any(r["installed"] for r in status["packages"])
    code = main(["mt-models", "prepare", "--package", "en_pb", "--offline",
                 "--models-dir", str(tmp_path)])  # fmt: skip
    assert code == 6


# ------------------------------------------------------------ tradução real


def _real_provider() -> ArgosTranslationProvider:
    pytest.importorskip("ctranslate2")
    pytest.importorskip("sentencepiece")
    if not pk.check_package(pk.CATALOG["en_pb"]).ok:
        pytest.skip("pacote en_pb não preparado (translate-img mt-models prepare)")
    return ArgosTranslationProvider(threads=2)


@pytest.mark.translation
def test_real_offline_translation_en_ptbr(no_network: None) -> None:
    provider = _real_provider()
    out = provider.translate_texts(
        ["Where are you going?", "Huh? What was that?", ""], "en", "pt-BR"
    )
    assert out[0].lower().startswith(("aonde", "para onde", "onde"))
    assert out[1].startswith("Huh?"), "interjeição preservada pela segmentação"
    assert out[2] == ""
    assert provider.describe()["runtime"]["ctranslate2"]
