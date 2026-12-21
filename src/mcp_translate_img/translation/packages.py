"""Catálogo, preparação e verificação dos pacotes de tradução (formato Argos).

Um pacote ``.argosmodel`` é um ZIP com um modelo CTranslate2 (``model/``), o
tokenizador SentencePiece e ``metadata.json``. Este módulo o instala **sem**
a biblioteca ``argostranslate`` (que exige torch, stanza e spacy, ~1,1 GB). A
tradução usa ``ctranslate2`` + ``sentencepiece`` (``translation.argos``).

Regras (iguais às dos modelos OCR):

* Nada é baixado ao importar o pacote nem ao traduzir. Só
  ``translate-img mt-models prepare`` (ou ``prepare_packages``) obtém pacotes.
* Cada pacote tem SHA-256 e tamanho fixados no catálogo; divergência = recusa.
* Pacotes sem licença declarada ficam **bloqueados por padrão**: não são
  instalados nem entram nas rotas de tradução sem aceite explícito
  (``accept_unverified_license=True`` / ``--accept-unverified-license``). O aceite
  registra uma decisão do proprietário; **não** é prova de autorização jurídica,
  e esses pacotes não fazem parte de nenhuma distribuição oficial.
* A licença é registrada **por modelo**, com as fontes consultadas
  (``license_sources``); nunca se presume a mesma licença para todos os modelos
  de uma organização. Divergências entre fontes ficam em ``license_note`` e a
  regra mais restritiva é a adotada.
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
#: Arquivos de um modelo OPUS-MT convertido localmente (``scripts/convert_opus_mt.py``).
_ALLOWED_CT2 = re.compile(
    r"^(README\.md|config\.json|model\.bin|shared_vocabulary\.json|source\.spm|"
    r"target\.spm|conversion\.json)$"
)
CONVERSION_RECORD = "conversion.json"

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
    kind: str = "argos"  # argos (.argosmodel) | opus-ct2 (convertido localmente)
    rank: int = 50  # preferência entre pacotes do mesmo par (menor = preferido)
    license_sources: tuple[str, ...] = ()  # fontes oficiais consultadas (2026-12-21)
    license_note: str = ""
    #: Token de idioma alvo exigido por modelos multilíngues (ex.: ``>>por<<``).
    source_prefix: str = ""
    #: Nome sugerido da pasta de conversão (``scripts/convert_opus_mt.py <modelo>``).
    convert_as: str = ""

    @property
    def allowed(self) -> re.Pattern[str]:
        return _ALLOWED_CT2 if self.kind == "opus-ct2" else _ALLOWED

    @property
    def converted_dir(self) -> str:
        """Pasta gerada por ``scripts/convert_opus_mt.py`` (= nome do repositório HF)."""
        return self.url.split("/resolve/")[0].rsplit("/", 1)[1]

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
            "kind": self.kind,
            "rank": self.rank,
            "license_sources": list(self.license_sources),
            "license_note": self.license_note,
            "source_prefix": self.source_prefix,
            "convert_as": self.convert_as,
        }


_BASE = "https://argos-net.com/v1"


_ARGOS_INDEX = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"
_OPUS_TRAIN = "https://github.com/Helsinki-NLP/OPUS-MT-train/blob/master/README.md"


def _opus(
    key: str, version: str, sha: str, size: int, note: str, tok: str = "sentencepiece"
) -> MtPackage:
    src, tgt = key.split("_")
    url = f"{_BASE}/translate-{key}-{version.replace('.', '_')}.argosmodel"
    return MtPackage(
        key=key,
        source=ARGOS_TO_TAG[src],
        target=ARGOS_TO_TAG[tgt],
        version=version,
        url=url,
        sha256=sha,
        size=size,
        license=OPUS_LICENSE,
        license_verified=True,
        attribution=OPUS_ATTRIBUTION,
        tokenizer=tok,
        quality_note=note,
        rank=20,
        license_sources=(f"{url} (README.md do pacote)", _OPUS_TRAIN, _ARGOS_INDEX),
        license_note=(
            "o README do pacote declara: 'The original OPUS model from which this packaged "
            "model is derived is licensed CC-BY 4.0'; o pacote não identifica a versão exata "
            "do modelo OPUS de origem e o reempacotamento Argos não declara licença própria; "
            "o índice argospm não traz campo de licença"
        ),
    )


_HF = "https://huggingface.co/Helsinki-NLP"
#: O cartão do Hugging Face diz apache-2.0, mas o LICENSE dos pesos originais (zip
#: publicado pelo OPUS-MT/Tatoeba) diz CC-BY 4.0: adota-se o mais restritivo.
OPUS_HF_LICENSE = "CC-BY-4.0"
OPUS_HF_ATTRIBUTION = (
    "OPUS-MT (Helsinki-NLP; Tiedemann e Thottingal, 'OPUS-MT — Building open translation "
    "services for the World', EAMT 2020), CC-BY 4.0; convertido localmente para "
    "CTranslate2 int8 por scripts/convert_opus_mt.py"
)
_OPUS_HF_UPSTREAM = {
    "ko": (
        "https://object.pouta.csc.fi/Tatoeba-MT-models/kor-eng/opus-2020-06-17.zip "
        "(LICENSE dentro do zip: CC-BY 4.0)",
        "Tatoeba-Challenge kor-eng opus-2020-06-17; cite também Tiedemann, 'The Tatoeba "
        "Translation Challenge', WMT 2020",
    ),
    "ja": (
        "https://object.pouta.csc.fi/OPUS-MT-models/ja-en/opus-2019-12-18.zip "
        "(LICENSE dentro do zip: CC-BY 4.0)",
        "OPUS-MT-train ja-en opus-2019-12-18",
    ),
}


def _opus_hf(src: str, revision: str, sha: str, size: int, note: str) -> MtPackage:
    """Modelo OPUS-MT do Hugging Face (``src→en``), convertido localmente pelo usuário."""
    return MtPackage(
        key=f"opus_{src}_en",
        source=src,
        target="en",
        version=revision[:12],
        url=f"{_HF}/opus-mt-{src}-en/resolve/{revision}/pytorch_model.bin",
        sha256=sha,
        size=size,
        license=OPUS_HF_LICENSE,
        license_verified=True,
        attribution=OPUS_HF_ATTRIBUTION,
        tokenizer="sentencepiece",
        quality_note=note,
        kind="opus-ct2",
        rank=10,
        license_sources=(
            f"{_HF}/opus-mt-{src}-en/raw/{revision}/README.md (cartão: apache-2.0)",
            _OPUS_HF_UPSTREAM[src][0],
            _OPUS_TRAIN,
        ),
        license_note=(
            f"{_OPUS_HF_UPSTREAM[src][1]}. Divergência: o cartão do Hugging Face declara "
            "apache-2.0 e o LICENSE dos pesos originais declara CC-BY 4.0; adotada a CC-BY 4.0 "
            "(atribuição obrigatória)"
        ),
    )


_TC_ATTRIBUTION = (
    "OPUS-MT/Tatoeba-MT (Helsinki-NLP; Tiedemann et al., 'Democratizing neural machine "
    "translation with OPUS-MT', Language Resources and Evaluation, 2023; Tiedemann, 'The "
    "Tatoeba Translation Challenge', WMT 2020), CC-BY 4.0; convertido localmente para "
    "CTranslate2 int8 por scripts/convert_opus_mt.py"
)


def _opus_tc(
    key: str,
    pair: tuple[str, str],
    repo: str,
    revision: str,
    weights: tuple[str, str, int],
    upstream: str,
    note: str,
    *,
    convert_as: str,
    prefix: str = "",
) -> MtPackage:
    """Modelo OPUS-MT *tc-big* (Fase 4, espanhol), convertido localmente pelo usuário."""
    file, sha, size = weights
    return MtPackage(
        key=key,
        source=pair[0],
        target=pair[1],
        version=revision[:12],
        url=f"{_HF}/{repo}/resolve/{revision}/{file}",
        sha256=sha,
        size=size,
        license="CC-BY-4.0",
        license_verified=True,
        attribution=_TC_ATTRIBUTION,
        tokenizer="sentencepiece",
        quality_note=note,
        kind="opus-ct2",
        rank=10,
        license_sources=(
            f"{_HF}/{repo}/raw/{revision}/README.md (cartão: cc-by-4.0)",
            f"{upstream} (LICENSE dentro do zip: CC-BY 4.0)",
        ),
        license_note="cartão e LICENSE dos pesos originais concordam: CC-BY 4.0",
        source_prefix=prefix,
        convert_as=convert_as,
    )


_ITC = (
    "opus-mt-tc-big-itc-itc",
    "a185ba7b3cac07bbd692dd517577b8c2dc7abb2c",
    (
        "model.safetensors",
        "cba1cffd937f8e492097a15d07442edfe00b7cfadecd881c353dfe67d26debb5",
        425_074_422,
    ),
    "https://object.pouta.csc.fi/Tatoeba-MT-models/itc-itc/"
    "opusTCv20210807_transformer-big_2022-08-10.zip",
)
_ITC_NOTE = (
    "multilíngue (itálicas); Tatoeba BLEU por→spa 64,8 e spa→por 59,1 (cartão do modelo); "
    "variante do português não controlada; exige conversão local"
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
        rank=90,
        license_sources=(
            f"{_BASE}/translate-{key}-{version.replace('.', '_')}.argosmodel (README.md)",
            _ARGOS_INDEX,
        ),
        license_note=(
            "treinado pelo Argos Translate; nem o README do pacote nem o índice argospm "
            "declaram licença do modelo. Bloqueado por padrão; fora da distribuição oficial"
        ),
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
        _opus_hf(
            "ko",
            "e42d1f41b66194e6d10512f8a27bebc1f4f5097e",
            "4b2209fbd0c58a05e9c4b818b49b6b7e54406cdee93acdccf840752a94fe34f4",
            312_087_009,
            "boa em falas curtas (8/8 no teste da Fase 3); exige conversão local",
        ),
        _opus_hf(
            "ja",
            "0770961a39ba6bd66305b149c3f4110bcafca2e6",
            "ed649116c143fc2d7aea690246f4b2b7caa814e9e00a8d5bbe047822b18de022",
            303_294_189,
            "boa em falas curtas (8/8 no teste da Fase 3); exige conversão local",
        ),
        _opus_tc(
            "opus_tc_en_es",
            ("en", "es"),
            "opus-mt-tc-big-en-es",
            "8f4d4924189681076e9c642b2fd85278d793fd4d",
            (
                "model.safetensors",
                "1cc0d454aed713ccd07b4cb7801f08f72c1f885c79c6fd76d2b0d99ea0d3cd2b",
                465_549_630,
            ),
            "https://object.pouta.csc.fi/Tatoeba-MT-models/eng-spa/"
            "opusTCv20210807+bt_transformer-big_2022-03-13.zip",
            "ver relatório da Fase 4; exige conversão local",
            convert_as="en_es",
        ),
        _opus_tc(
            "opus_tc_es_en",
            ("es", "en"),
            "opus-mt-tc-big-cat_oci_spa-en",
            "bf61da0ad53492bb780ec0b2c52981b9c95332e9",
            (
                "pytorch_model.bin",
                "cbd1e70a9eb5ec95aaf1407319e91acfbe0e1b0d5f7855b3e4f3cfd2422ba7e3",
                577_085_891,
            ),
            "https://object.pouta.csc.fi/Tatoeba-MT-models/cat+oci+spa-eng/"
            "opusTCv20210807+bt_transformer-big_2022-03-13.zip",
            "ver relatório da Fase 4; checkpoint pickle inspecionado; exige conversão local",
            convert_as="es_en",
        ),
        _opus_tc("opus_itc_es_pt", ("es", "pt"), *_ITC, _ITC_NOTE, convert_as="itc",
                 prefix=">>por<<"),
        _opus_tc("opus_itc_pt_es", ("pt", "es"), *_ITC, _ITC_NOTE, convert_as="itc",
                 prefix=">>spa<<"),
        _opus_tc("opus_itc_pb_es", ("pt-BR", "es"), *_ITC, _ITC_NOTE, convert_as="itc",
                 prefix=">>spa<<"),
    )
}  # fmt: skip


def translation_dir(models_dir: Path | None = None) -> Path:
    return resolve_models_dir(models_dir) / SUBDIR


def get_package(key: str) -> MtPackage:
    try:
        return CATALOG[key]
    except KeyError as exc:
        raise TranslationUnavailableError(
            f"pacote de tradução desconhecido: {key!r} (catálogo: {', '.join(CATALOG)})"
        ) from exc


def packages_for_pair(
    source: str,
    target: str,
    installed: Callable[[MtPackage], bool] | None = None,
    *,
    allow_unverified: bool = False,
) -> list[MtPackage]:
    """Pacotes do catálogo para ``source→target``: direto, senão via inglês.

    Entre pacotes do mesmo par, escolhe o instalado de menor ``rank`` (se
    ``installed`` for dado); sem nenhum instalado, o de menor ``rank``. Pacotes
    sem licença verificada só entram com ``allow_unverified=True``.

    Raises:
        LanguagePairUnavailableError: sem rota no catálogo.
    """
    src, tgt = canonical_tag(source), canonical_tag(target)
    by_pair: dict[tuple[str, str], list[MtPackage]] = {}
    for package in sorted(CATALOG.values(), key=lambda p: p.rank):
        if package.supported and (package.license_verified or allow_unverified):
            by_pair.setdefault((package.source, package.target), []).append(package)

    def best(pair: tuple[str, str]) -> MtPackage:
        options = by_pair[pair]
        if installed is not None:
            ready = [p for p in options if installed(p)]
            if ready:
                return ready[0]
        return options[0]

    if src == tgt:
        raise LanguagePairUnavailableError(f"origem e destino iguais ({src})")
    if (src, tgt) in by_pair:
        return [best((src, tgt))]
    if (src, "en") in by_pair and ("en", tgt) in by_pair:
        return [best((src, "en")), best(("en", tgt))]
    raise LanguagePairUnavailableError(
        f"nenhum pacote de tradução para {src}→{tgt} (nem via inglês)"
        f"{'' if allow_unverified else ' com licença verificada'}. "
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
        if (
            not isinstance(rel, str)
            or not package.allowed.match(rel)
            or not isinstance(expected, dict)
        ):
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


def _obtain_archive(
    package: MtPackage,
    work: Path,
    from_file: Path | None,
    allow_download: bool,
    say: Callable[[str], None],
) -> tuple[dict[str, dict[str, Any]], str]:
    """Obtém o ``.argosmodel`` (arquivo local ou download), confere e extrai em ``work/pkg``."""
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
    return _extract(archive, package, staging), method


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
    staging = work / "pkg"
    try:
        if package.kind == "opus-ct2":
            if from_file is None:
                raise TranslationUnavailableError(
                    f"{package.key} exige conversão local: execute scripts/convert_opus_mt.py "
                    f"{package.convert_as or package.source} SAIDA/ "
                    f"e depois translate-img mt-models prepare --package {package.key} "
                    "--from-dir <pasta com a saída da conversão>"
                )
            staging.mkdir()
            files = _copy_converted(package, from_file, staging)
            method = "local_conversion"
        else:
            files, method = _obtain_archive(package, work, from_file, allow_download, say)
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


def _copy_converted(package: MtPackage, source_dir: Path, staging: Path) -> dict[str, Any]:
    """Valida e copia um modelo OPUS-MT convertido. Recusa links e arquivos inesperados."""
    if path_kind(source_dir) != "dir":
        raise TranslationUnavailableError(f"{source_dir} não é uma pasta comum")
    record_path = source_dir / CONVERSION_RECORD
    if path_kind(record_path) != "file":
        raise TranslationUnavailableError(
            f"{source_dir} sem {CONVERSION_RECORD}: converta com scripts/convert_opus_mt.py"
        )
    conversion = json.loads(record_path.read_text(encoding="utf-8"))
    if conversion.get("source_sha256") != package.sha256:
        raise TranslationUnavailableError(
            f"{source_dir}: o checkpoint convertido não é o do catálogo ({package.key})"
        )
    files: dict[str, dict[str, Any]] = {}
    for entry in sorted(source_dir.iterdir()):
        kind = path_kind(entry)
        if kind != "file" or not package.allowed.match(entry.name):
            raise TranslationUnavailableError(f"item inesperado no modelo convertido: {entry}")
        digest = hashlib.sha256()
        written = 0
        with entry.open("rb") as src, (staging / entry.name).open("xb") as out:
            while chunk := src.read(_CHUNK):
                written += len(chunk)
                digest.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        files[entry.name] = {"sha256": digest.hexdigest(), "size": written}
    missing = {"model.bin", "source.spm", "shared_vocabulary.json"} - set(files)
    if missing:
        raise TranslationUnavailableError(f"modelo convertido incompleto: {sorted(missing)}")
    return files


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
            name = package.converted_dir if package.kind == "opus-ct2" else Path(package.url).name
            candidate = from_dir / name
            local = candidate if path_kind(candidate) in ("file", "dir") else None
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
