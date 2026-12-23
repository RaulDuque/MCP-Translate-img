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
    assert [p.key for p in pk.packages_for_pair("ko", "pt-BR")] == ["opus_ko_en", "en_pb"]
    assert [p.key for p in pk.packages_for_pair("zh-Hans", "pt-BR")] == ["zh_en", "en_pb"]
    with pytest.raises(LanguagePairUnavailableError, match="nenhum pacote"):
        pk.packages_for_pair("ja", "zh-Hant")  # sem en→zh-Hant no catálogo
    # es_en do Argos é BPE (não suportado); a rota da Fase 4 usa o OPUS-MT tc-big.
    assert "es_en" not in [p.key for p in pk.packages_for_pair("es", "en")]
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


# ------------------------------------------------- OPUS-MT convertido localmente


def make_converted(path: Path, package: pk.MtPackage, **extra: bytes) -> Path:
    path.mkdir(parents=True)
    files = {
        "model.bin": b"ct2" * 50,
        "config.json": b"{}",
        "shared_vocabulary.json": b"[]",
        "source.spm": b"spm",
        "target.spm": b"spm",
        **extra,
    }
    for name, data in files.items():
        (path / name).write_bytes(data)
    record = {"source_sha256": package.sha256, "revision": "x"}
    (path / pk.CONVERSION_RECORD).write_text(json.dumps(record), encoding="utf-8")
    return path


def test_converted_opus_model_install(tmp_path: Path, no_network: None) -> None:
    package = pk.CATALOG["opus_ko_en"]
    # Cartão HF diz apache-2.0, LICENSE dos pesos originais diz CC-BY 4.0: vale o mais restritivo.
    assert package.license == "CC-BY-4.0" and package.kind == "opus-ct2"
    assert "apache-2.0" in package.license_note and package.license_sources
    models = tmp_path / "models"
    with pytest.raises(TranslationUnavailableError, match="convert_opus_mt"):
        pk.install_package(package, models)
    src = make_converted(tmp_path / "conv" / "opus-mt-ko-en", package)
    result = pk.prepare_packages(["opus_ko_en"], models, from_dir=tmp_path / "conv")
    assert result == [{"key": "opus_ko_en", "method": "local_conversion"}]
    assert pk.check_package(package, models, verify=True).ok
    assert (src / "model.bin").exists(), "a origem não é movida nem alterada"


def test_converted_opus_model_rejections(tmp_path: Path, no_network: None) -> None:
    package = pk.CATALOG["opus_ja_en"]
    models = tmp_path / "models"
    wrong = make_converted(tmp_path / "a", replace(package, sha256="1" * 64))
    with pytest.raises(TranslationUnavailableError, match="não é o do catálogo"):
        pk.install_package(package, models, from_file=wrong)
    extra = make_converted(tmp_path / "b", package, **{"run.py": b"print()"})
    with pytest.raises(TranslationUnavailableError, match="inesperado"):
        pk.install_package(package, models, from_file=extra)
    assert list(pk.translation_dir(models).iterdir()) == []


def test_route_prefers_installed_opus_over_argos(tmp_path: Path) -> None:
    keys = [p.key for p in pk.packages_for_pair("ko", "pt-BR")]
    assert keys == ["opus_ko_en", "en_pb"], "preferido pelo rank mesmo sem instalação"
    only_argos = [
        p.key for p in pk.packages_for_pair("ko", "pt-BR", installed=lambda p: p.key == "ko_en")
    ]
    assert only_argos == ["opus_ko_en", "en_pb"], "licença não declarada: bloqueado por padrão"
    accepted = [
        p.key
        for p in pk.packages_for_pair(
            "ko", "pt-BR", installed=lambda p: p.key == "ko_en", allow_unverified=True
        )
    ]
    assert accepted == ["ko_en", "en_pb"]


def test_conversion_script_matches_catalog() -> None:
    import runpy

    script = (Path(__file__).parents[1] / "scripts" / "convert_opus_mt.py").read_text("utf-8")
    for package in pk.CATALOG.values():
        if package.kind != "opus-ct2":
            continue
        assert package.sha256 in script, package.key
        assert package.url.split("/resolve/")[1].split("/")[0] in script, package.key
        assert package.url.rsplit("/", 1)[1] in script, package.key
    module = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "convert_opus_mt.py"))
    for package in pk.CATALOG.values():
        if package.convert_as:
            assert module["MODELS"][package.convert_as].sha256 == package.sha256


def test_spanish_routes() -> None:
    """Fase 4: en↔es e es↔pt diretos (tc-big, CC-BY 4.0); es→pt-BR via inglês."""
    assert [p.key for p in pk.packages_for_pair("en", "es")] == ["opus_tc_en_es"]
    assert [p.key for p in pk.packages_for_pair("es", "en")] == ["opus_tc_es_en"]
    es_pt = pk.packages_for_pair("es", "pt")
    assert [p.key for p in es_pt] == ["opus_itc_es_pt"] and es_pt[0].source_prefix == ">>por<<"
    pb_es = pk.packages_for_pair("pt-BR", "es")
    assert [p.key for p in pb_es] == ["opus_itc_pb_es"] and pb_es[0].source_prefix == ">>spa<<"
    assert [p.key for p in pk.packages_for_pair("es", "pt-BR")] == ["opus_tc_es_en", "en_pb"]
    for key in ("opus_tc_en_es", "opus_tc_es_en", "opus_itc_es_pt"):
        package = pk.CATALOG[key]
        assert package.license == "CC-BY-4.0" and package.license_verified
        assert all(s.startswith("https://") for s in package.license_sources)


def test_conversion_script_pickle_scanner(tmp_path: Path) -> None:
    import pickle
    import runpy

    module = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "convert_opus_mt.py"))
    scan = module["pickle_globals"]
    assert scan(pickle.dumps({"a": 1})) == set()
    evil = pickle.dumps(print)  # referencia builtins.print
    assert "builtins.print" in scan(evil)


@pytest.mark.translation
def test_real_spanish_routes(no_network: None) -> None:
    """Fase 4: tc-big en↔es e itc-itc es↔pt com token de idioma (pacotes convertidos)."""
    pytest.importorskip("ctranslate2")
    keys = ("opus_tc_en_es", "opus_tc_es_en", "opus_itc_es_pt", "opus_itc_pb_es")
    if not all(pk.check_package(pk.CATALOG[k]).ok for k in keys):
        pytest.skip("pacotes de espanhol não preparados (scripts/convert_opus_mt.py)")
    provider = ArgosTranslationProvider(threads=2)
    assert provider.translate_texts(["Thank you."], "en", "es") == ["Gracias."]
    assert provider.translate_texts(["¿Dónde está la llave?"], "es", "pt") == ["Onde está a chave?"]
    assert provider.translate_texts(["Obrigado."], "pt-BR", "es") == ["Gracias."]
    # Sem o token >>por<<, o modelo multilíngue não saberia o idioma de saída.
    assert provider.route("es", "pt-BR") == ["es", "en", "pt-BR"]
