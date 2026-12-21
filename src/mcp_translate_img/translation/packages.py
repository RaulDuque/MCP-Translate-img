"""Catálogo, preparação e verificação dos pacotes de tradução (formato Argos).

Um pacote ``.argosmodel`` é um ZIP com um modelo CTranslate2 (``model/``), o
tokenizador SentencePiece e ``metadata.json``. Este módulo o instala **sem**
a biblioteca ``argostranslate`` (que exige torch, stanza e spacy, ~1,1 GB). A
tradução usa ``ctranslate2`` + ``sentencepiece`` (``translation.argos``).

Regras (iguais às dos modelos OCR):

* Nada é baixado ao importar o pacote nem ao traduzir. Só
  ``translate-img mt-models prepare`` (ou ``prepare_packages``) obtém pacotes.
* Cada pacote tem SHA-256 e tamanho fixados no catálogo; divergência = recusa.
* Pacotes sem licença declarada só são instalados com aceite explícito
  (``accept_unverified_license=True`` / ``--accept-unverified-license``).
* A extração é restrita: só os arquivos esperados, sem caminhos absolutos,
  ``..``, links ou tamanho excessivo, numa pasta temporária exclusiva que só
  assume o nome final depois de validada. Pacotes já instalados nunca são
  sobrescritos: um pacote corrompido deve ser removido manualmente.
* Os pacotes ficam fora do repositório, em ``<models_dir>/translation``.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import logging
import os
import re
import stat
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp_translate_img.errors import LanguagePairUnavailableError, TranslationUnavailableError
from mcp_translate_img.ocr.models import file_sha256, resolve_models_dir
from mcp_translate_img.safe_output import path_kind, safe_remove_tree, write_new_file

logger = logging.getLogger(__name__)

SUBDIR = "translation"
INSTALL_RECORD = "install.json"
INSTALL_SCHEMA = "mcp-translate-img/mt-package"
_CHUNK = 1024 * 1024
_TEMP_PREFIX = ".mcp-translate-img-mtpkg-"
_MAX_MEMBERS = 64
_MAX_RATIO = 20  # razão de compressão máxima por membro (anti zip-bomb)
_MAX_MEMBER_BYTES = 1024 * 1024 * 1024

OPUS_LICENSE = "CC-BY-4.0"
OPUS_ATTRIBUTION = (
    "OPUS-MT, Jörg Tiedemann e Santhosh Thottingal, EAMT 2020 (CC-BY 4.0); "
    "convertido para CTranslate2 e empacotado por Argos Translate (MIT/CC0)"
)
ARGOS_TRAINED_LICENSE = "não declarada"
ARGOS_TRAINED_ATTRIBUTION = (
    "treinado por Argos Translate com dados compilados pelo OPUS (CCAligned, WikiMatrix, "
    "OpenSubtitles) e tokenizador Stanza; o pacote não declara licença do modelo"
)

#: Arquivos aceitos dentro do pacote (relativos à pasta de topo). ``stanza/`` é ignorada.
_ALLOWED = re.compile(
    r"^(README\.md|metadata\.json|sentencepiece\.model|bpe\.model|"
    r"model/(config\.json|model\.bin|shared_vocabulary\.(json|txt)|"
    r"source_vocabulary\.(json|txt)|target_vocabulary\.(json|txt)))$"
)
_SKIPPED_PREFIX = "stanza/"

#: Códigos Argos → tags BCP 47 usadas pelo projeto.
ARGOS_TO_TAG = {
    "en": "en",
    "pb": "pt-BR",
    "pt": "pt",
    "es": "es",
    "ja": "ja",
    "ko": "ko",
    "zh": "zh",
    "zt": "zh-Hant",
}
TAG_ALIASES = {"zh-Hans": "zh", "zh-CN": "zh", "zh-TW": "zh-Hant", "pt-PT": "pt"}


def canonical_tag(tag: str) -> str:
    """Tag usada nas rotas: ``zh-Hans`` → ``zh``, ``pt-PT`` → ``pt``."""
    return TAG_ALIASES.get(tag, tag)


@dataclass(frozen=True, slots=True)
class MtPackage:
    key: str  # ex.: "en_pb"
    source: str  # tag BCP 47
    target: str
    version: str
    url: str
    sha256: str
    size: int
    license: str
    license_verified: bool
    attribution: str
    tokenizer: str  # sentencepiece | bpe
    quality_note: str

    @property
    def supported(self) -> bool:
        """Só pacotes SentencePiece são suportados (BPE exigiria subword-nmt/sacremoses)."""
        return self.tokenizer == "sentencepiece"

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "source": self.source,
            "target": self.target,
            "version": self.version,
            "url": self.url,
            "sha256": self.sha256,
            "size": self.size,
            "license": self.license,
            "license_verified": self.license_verified,
            "attribution": self.attribution,
            "tokenizer": self.tokenizer,
            "supported": self.supported,
            "quality_note": self.quality_note,
        }


_BASE = "https://argos-net.com/v1"


def _opus(
    key: str, version: str, sha: str, size: int, note: str, tok: str = "sentencepiece"
) -> MtPackage:
    src, tgt = key.split("_")
    return MtPackage(
        key=key,
        source=ARGOS_TO_TAG[src],
        target=ARGOS_TO_TAG[tgt],
        version=version,
        url=f"{_BASE}/translate-{key}-{version.replace('.', '_')}.argosmodel",
        sha256=sha,
        size=size,
        license=OPUS_LICENSE,
        license_verified=True,
        attribution=OPUS_ATTRIBUTION,
        tokenizer=tok,
        quality_note=note,
    )


def _argos(key: str, version: str, sha: str, size: int, note: str) -> MtPackage:
    src, tgt = key.split("_")
    return MtPackage(
        key=key,
        source=ARGOS_TO_TAG[src],
        target=ARGOS_TO_TAG[tgt],
        version=version,
        url=f"{_BASE}/translate-{key}-{version.replace('.', '_')}.argosmodel",
        sha256=sha,
        size=size,
        license=ARGOS_TRAINED_LICENSE,
        license_verified=False,
        attribution=ARGOS_TRAINED_ATTRIBUTION,
        tokenizer="sentencepiece",
        quality_note=note,
    )


#: SHA-256 e tamanhos medidos nos downloads de avaliação (2026-12-20).
CATALOG: dict[str, MtPackage] = {
    p.key: p
    for p in (
        _opus(
            "en_pb",
            "1.9",
            "1d1cd5e9540c6b38c258bed002a42d3b311b8a189acb74feaa311ef30d175c5b",
            66_179_201,
            "boa em diálogos curtos; ver relatório da Fase 3",
        ),
        _opus(
            "pb_en",
            "1.9",
            "578e9c504595ac85f8e8e0b31e4f53c84e38e7638db8c3c8df384d05eac2671b",
            69_447_841,
            "boa",
        ),
        _opus(
            "zh_en",
            "1.9",
            "62e7af5a3a48b530e47b7b3e5c78c2de79073ecd815750d2bf3ab35b4a67da2d",
            74_481_402,
            "razoável em falas curtas",
        ),
        _opus(
            "en_zh",
            "1.9",
            "433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab",
            70_743_021,
            "não avaliada por falante nativo",
        ),
        _opus(
            "es_en",
            "1.9",
            "c54df2b62fceaf54a3ce5d97db6bf56efd7940063329f6778f4212d2acb370d4",
            285_208_831,
            "não suportado: tokenizador BPE",
            tok="bpe",
        ),
        _argos(
            "en_es",
            "1.0",
            "d698d0ef87ad70d5d184b7fa6965905bf4368f09a2bb9ffb165a79bac96af0c4",
            87_503_191,
            "não avaliada",
        ),
        _argos(
            "ja_en",
            "1.1",
            "623e3477959a815eb0a5ef53e09079ae8f1f9d3bbcd230473baf28c03fb83335",
            117_155_716,
            "fraca: erros graves em falas curtas",
        ),
        _argos(
            "en_ja",
            "1.1",
            "16300cc4eaa85320520cabcf433b63d01be40ef6966251de72043a083408f716",
            120_470_284,
            "não avaliada",
        ),
        _argos(
            "ko_en",
            "1.1",
            "6da8f3db6ca40f42b1875570a1c06856f6e17c7ef62845d85de217ba548c1471",
            118_852_077,
            "fraca: erros graves em falas curtas",
        ),
        _argos(
            "en_ko",
            "1.1",
            "e03d8e65e6d44525ec5808c3409fcf8728c76c2c76925372b6d3dc3278de17fc",
            120_789_009,
            "não avaliada",
        ),
    )
}


def translation_dir(models_dir: Path | None = None) -> Path:
    return resolve_models_dir(models_dir) / SUBDIR


def get_package(key: str) -> MtPackage:
    try:
        return CATALOG[key]
    except KeyError as exc:
        raise TranslationUnavailableError(
            f"pacote de tradução desconhecido: {key!r} (catálogo: {', '.join(CATALOG)})"
        ) from exc


def packages_for_pair(source: str, target: str) -> list[MtPackage]:
    """Pacotes do catálogo para ``source→target``: direto, senão via inglês.

    Raises:
        LanguagePairUnavailableError: sem rota no catálogo.
    """
    src, tgt = canonical_tag(source), canonical_tag(target)
    by_pair = {(p.source, p.target): p for p in CATALOG.values() if p.supported}
    if src == tgt:
        raise LanguagePairUnavailableError(f"origem e destino iguais ({src})")
    if (src, tgt) in by_pair:
        return [by_pair[(src, tgt)]]
    if (src, "en") in by_pair and ("en", tgt) in by_pair:
        return [by_pair[(src, "en")], by_pair[("en", tgt)]]
    raise LanguagePairUnavailableError(
        f"nenhum pacote de tradução para {src}→{tgt} (nem via inglês). "
        f"Pares disponíveis: {', '.join(sorted(f'{a}→{b}' for a, b in by_pair))}"
    )


# ------------------------------------------------------------------ verificação


@dataclass(frozen=True, slots=True)
class PackageStatus:
    package: MtPackage
    path: Path
    ok: bool
    problem: str | None = None
    record: dict[str, Any] | None = None


def _read_record(path: Path) -> dict[str, Any] | None:
    record_path = path / INSTALL_RECORD
    if path_kind(record_path) != "file" or record_path.stat().st_size > 1024 * 1024:
        return None
    try:
        data = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def check_package(
    package: MtPackage, models_dir: Path | None = None, *, verify: bool = False
) -> PackageStatus:
    """Confere a instalação. ``verify=True`` recalcula o SHA-256 de cada arquivo."""
    path = translation_dir(models_dir) / package.key
    kind = path_kind(path)
    if kind == "link":
        return PackageStatus(package, path, False, "é link/junction (recusado)")
    if kind != "dir":
        return PackageStatus(package, path, False, "não instalado")
    record = _read_record(path)
    if (
        record is None
        or record.get("schema") != INSTALL_SCHEMA
        or record.get("key") != package.key
        or record.get("archive_sha256") != package.sha256
        or not isinstance(record.get("files"), dict)
    ):
        return PackageStatus(package, path, False, "registro de instalação ausente ou divergente")
    for rel, expected in record["files"].items():
        if not isinstance(rel, str) or not _ALLOWED.match(rel) or not isinstance(expected, dict):
            return PackageStatus(package, path, False, f"registro inválido: {rel!r}")
        file_path = path / rel
        if path_kind(file_path) != "file":
            return PackageStatus(package, path, False, f"{rel} ausente ou não é arquivo comum")
        if file_path.stat().st_size != expected.get("size"):
            return PackageStatus(package, path, False, f"{rel}: tamanho divergente")
        if verify and file_sha256(file_path) != expected.get("sha256"):
            return PackageStatus(package, path, False, f"{rel}: SHA-256 divergente")
    return PackageStatus(package, path, True, record=record)


# ------------------------------------------------------------------- instalação


def _download(package: MtPackage, dest: Path, say: Callable[[str], None]) -> None:
    request = urllib.request.Request(package.url, headers={"User-Agent": "mcp-translate-img"})
    received = 0
    with urllib.request.urlopen(request, timeout=60) as response, dest.open("wb") as out:
        while chunk := response.read(_CHUNK):
            received += len(chunk)
            if received > package.size:
                raise TranslationUnavailableError(
                    f"download de {package.url} excedeu o tamanho esperado"
                )
            out.write(chunk)
            if received % (32 * _CHUNK) < _CHUNK:
                say(f"  {package.key}: {received // _CHUNK} MiB")
        out.flush()
        os.fsync(out.fileno())


def _member_rel(info: zipfile.ZipInfo, top: str) -> str | None:
    """Caminho relativo à pasta de topo; ``None`` para pastas e itens ignorados."""
    name = info.filename
    if "\\" in name or name.startswith("/") or ":" in name:
        raise TranslationUnavailableError(f"membro inválido no pacote: {name!r}")
    parts = name.split("/")
    if parts[0] != top or any(p in ("", ".", "..") for p in parts[1:-1]):
        raise TranslationUnavailableError(f"membro fora da pasta do pacote: {name!r}")
    mode = (info.external_attr >> 16) & 0o170000
    if mode and mode not in (stat.S_IFREG, stat.S_IFDIR):
        raise TranslationUnavailableError(f"membro especial (link?) no pacote: {name!r}")
    if info.is_dir():
        return None
    rel = "/".join(parts[1:])
    if rel.startswith(_SKIPPED_PREFIX):
        return None
    if not _ALLOWED.match(rel):
        raise TranslationUnavailableError(f"arquivo inesperado no pacote: {name!r}")
    ratio = info.file_size / info.compress_size if info.compress_size else 0
    if info.file_size > _MAX_MEMBER_BYTES or (info.file_size > _CHUNK and ratio > _MAX_RATIO):
        raise TranslationUnavailableError(f"membro excede os limites: {name!r}")
    return rel


def _extract(archive: Path, package: MtPackage, staging: Path) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}
    with zipfile.ZipFile(archive) as zf:
        infos = zf.infolist()
        if not infos or len(infos) > _MAX_MEMBERS:
            raise TranslationUnavailableError(f"pacote {package.key}: número de membros inválido")
        top = infos[0].filename.split("/")[0]
        for info in infos:
            rel = _member_rel(info, top)
            if rel is None:
                continue
            if rel in files:
                raise TranslationUnavailableError(f"membro duplicado: {info.filename!r}")
            target = staging / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            written = 0
            with zf.open(info) as src, target.open("xb") as out:
                while chunk := src.read(_CHUNK):
                    written += len(chunk)
                    if written > info.file_size:
                        raise TranslationUnavailableError(f"membro maior que o declarado: {rel}")
                    digest.update(chunk)
                    out.write(chunk)
                out.flush()
                os.fsync(out.fileno())
            files[rel] = {"sha256": digest.hexdigest(), "size": written}
    required = {"metadata.json", "model/model.bin"}  # config.json falta nos pacotes 1.0/1.1
    if package.tokenizer == "sentencepiece":
        required.add("sentencepiece.model")
    missing = required - set(files)
    if missing:
        raise TranslationUnavailableError(f"pacote {package.key} incompleto: {sorted(missing)}")
    meta = json.loads((staging / "metadata.json").read_text(encoding="utf-8"))
    codes = f"{meta.get('from_code')}_{meta.get('to_code')}"
    if codes != package.key or str(meta.get("package_version")) != package.version:
        raise TranslationUnavailableError(
            f"metadata.json do pacote ({codes} v{meta.get('package_version')}) "
            f"não corresponde ao catálogo ({package.key} v{package.version})"
        )
    return files


def install_package(
    package: MtPackage,
    models_dir: Path | None = None,
    *,
    from_file: Path | None = None,
    allow_download: bool = True,
    accept_unverified_license: bool = False,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Instala um pacote (ou confirma que já está instalado). Nunca sobrescreve."""
    say = progress or (lambda _m: None)
    if not package.supported:
        raise TranslationUnavailableError(
            f"pacote {package.key} usa tokenizador {package.tokenizer!r}, não suportado"
        )
    if not package.license_verified and not accept_unverified_license:
        raise TranslationUnavailableError(
            f"pacote {package.key}: licença {package.license!r} ({package.attribution}). "
            "Instale só após decisão do proprietário, com --accept-unverified-license"
        )
    status = check_package(package, models_dir)
    if status.ok:
        say(f"ok {package.key} já instalado")
        return {"key": package.key, "method": "already_present"}
    if path_kind(status.path) != "missing":
        raise TranslationUnavailableError(
            f"{status.path} existe mas não é uma instalação válida ({status.problem}). "
            "Nada foi alterado: confira e remova a pasta manualmente antes de preparar de novo"
        )
    base = translation_dir(models_dir)
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=_TEMP_PREFIX, dir=base))
    try:
        if from_file is not None:
            archive = from_file
            method = "local_file"
        elif allow_download:
            archive = work / "download.argosmodel"
            say(f"baixando {package.key} ({package.size // _CHUNK} MiB) de {package.url}")
            try:
                _download(package, archive, say)
            except OSError as exc:
                raise TranslationUnavailableError(f"falha ao baixar {package.url}: {exc}") from exc
            method = "downloaded"
        else:
            raise TranslationUnavailableError(
                f"{package.key} não está instalado e o download foi desativado (--offline)"
            )
        if path_kind(archive) != "file" or archive.stat().st_size != package.size:
            raise TranslationUnavailableError(f"{archive}: tamanho diferente do catálogo")
        if file_sha256(archive) != package.sha256:
            raise TranslationUnavailableError(f"{archive}: SHA-256 diferente do catálogo")
        staging = work / "pkg"
        staging.mkdir()
        files = _extract(archive, package, staging)
        record = {
            "schema": INSTALL_SCHEMA,
            "schema_version": "1.0",
            "installed_at": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
            "obtained_by": method,
            "archive_sha256": package.sha256,
            "files": files,
            **package.to_dict(),
        }
        write_new_file(
            staging / INSTALL_RECORD,
            (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
        if path_kind(status.path) != "missing":
            raise TranslationUnavailableError(f"{status.path} surgiu durante a instalação")
        staging.rename(status.path)
        say(f"ok {package.key} instalado ({method})")
        return {"key": package.key, "method": method}
    finally:
        if path_kind(work) == "dir":
            safe_remove_tree(work)


def prepare_packages(
    keys: list[str],
    models_dir: Path | None = None,
    *,
    from_dir: Path | None = None,
    allow_download: bool = True,
    accept_unverified_license: bool = False,
    progress: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Instala os pacotes pedidos. ``from_dir`` procura ``translate-<key>-<ver>.argosmodel``."""
    results = []
    for key in keys:
        package = get_package(key)
        local = None
        if from_dir is not None:
            candidate = from_dir / Path(package.url).name
            local = candidate if path_kind(candidate) == "file" else None
        results.append(
            install_package(
                package,
                models_dir,
                from_file=local,
                allow_download=allow_download,
                accept_unverified_license=accept_unverified_license,
                progress=progress,
            )
        )
    return results


def packages_status(models_dir: Path | None = None, *, verify: bool = False) -> dict[str, Any]:
    base = translation_dir(models_dir)
    rows = []
    for package in CATALOG.values():
        status = check_package(package, models_dir, verify=verify)
        rows.append({**package.to_dict(), "installed": status.ok, "problem": status.problem})
    return {"translation_dir": str(base), "verified_sha256": verify, "packages": rows}
