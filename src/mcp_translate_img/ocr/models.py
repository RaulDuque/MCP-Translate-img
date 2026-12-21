"""Catálogo, preparação e verificação dos modelos OCR.

Regras:

* Os modelos **nunca** são baixados ao importar o pacote nem ao analisar.
  Só ``translate-img models prepare`` (ou ``prepare_models``) obtém arquivos.
* Cada arquivo tem SHA-256 fixado neste catálogo. Um arquivo divergente é
  rejeitado e nunca é carregado.
* Fonte preferencial: a cópia embutida no wheel ``rapidocr``, sem rede. Se
  não houver cópia local, o arquivo é baixado da URL oficial do RapidOCR
  (ModelScope) e conferido pelo SHA-256 antes de ser movido para o lugar.
* Os modelos ficam fora do repositório, na pasta de usuário (veja
  ``default_models_dir``) ou em ``MCP_TRANSLATE_IMG_MODELS_DIR``.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import logging
import os
import shutil
import sys
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from mcp_translate_img.errors import OcrUnavailableError
from mcp_translate_img.safe_output import atomic_replace_file, path_kind

logger = logging.getLogger(__name__)

MANIFEST_NAME = "manifest.json"
_DOWNLOAD_LIMIT = 200 * 1024 * 1024
_CHUNK = 1024 * 1024
_MODEL_LICENSE = "Apache-2.0"
_LICENSE_SOURCE = (
    "PaddleOCR (https://github.com/PaddlePaddle/PaddleOCR, Apache-2.0), convertido para ONNX "
    "e distribuído por RapidOCR (https://github.com/RapidAI/RapidOCR, Apache-2.0)"
)
_BASE_URL = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx"


@dataclass(frozen=True, slots=True)
class ModelFile:
    key: str
    role: str  # det | cls | rec
    filename: str
    version: str
    url: str
    sha256: str
    size: int
    bundled_in_rapidocr: bool


CATALOG: dict[str, ModelFile] = {
    m.key: m
    for m in (
        ModelFile(
            key="det_ppocrv6_small",
            role="det",
            filename="PP-OCRv6_det_small.onnx",
            version="PP-OCRv6 det small (multilíngue)",
            url=f"{_BASE_URL}/PP-OCRv6/det/PP-OCRv6_det_small.onnx",
            sha256="090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f",
            size=9_929_594,
            bundled_in_rapidocr=True,
        ),
        ModelFile(
            key="cls_ppocr_mobile_v2",
            role="cls",
            filename="ch_ppocr_mobile_v2.0_cls_mobile.onnx",
            version="PP-OCR mobile v2.0 cls (orientação 0°/180°)",
            url=f"{_BASE_URL}/PP-OCRv4/cls/ch_ppocr_mobile_v2.0_cls_mobile.onnx",
            sha256="e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c",
            size=585_532,
            bundled_in_rapidocr=True,
        ),
        ModelFile(
            key="rec_ppocrv6_small",
            role="rec",
            filename="PP-OCRv6_rec_small.onnx",
            version="PP-OCRv6 rec small (multilíngue: latim, chinês, japonês; sem Hangul)",
            url=f"{_BASE_URL}/PP-OCRv6/rec/PP-OCRv6_rec_small.onnx",
            sha256="6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884",
            size=21_234_383,
            bundled_in_rapidocr=True,
        ),
        ModelFile(
            key="rec_ppocrv5_korean_mobile",
            role="rec",
            filename="korean_PP-OCRv5_rec_mobile.onnx",
            version="PP-OCRv5 rec mobile coreano",
            url=f"{_BASE_URL}/PP-OCRv5/rec/korean_PP-OCRv5_rec_mobile.onnx",
            sha256="cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b",
            size=13_488_748,
            bundled_in_rapidocr=False,
        ),
    )
}


@dataclass(frozen=True, slots=True)
class ModelProfile:
    name: str
    description: str
    det: str
    cls: str
    rec: str
    rec_lang_type: str
    rec_ocr_version: str


PROFILES: dict[str, ModelProfile] = {
    "multi": ModelProfile(
        name="multi",
        description="PP-OCRv6 small multilíngue: inglês, português e outros latinos, "
        "chinês e japonês. Não reconhece coreano.",
        det="det_ppocrv6_small",
        cls="cls_ppocr_mobile_v2",
        rec="rec_ppocrv6_small",
        rec_lang_type="ch",
        rec_ocr_version="PP-OCRv6",
    ),
    "korean": ModelProfile(
        name="korean",
        description="Detector PP-OCRv6 small + reconhecedor PP-OCRv5 coreano (Hangul e latim).",
        det="det_ppocrv6_small",
        cls="cls_ppocr_mobile_v2",
        rec="rec_ppocrv5_korean_mobile",
        rec_lang_type="korean",
        rec_ocr_version="PP-OCRv5",
    ),
}
DEFAULT_PROFILE = "multi"


def default_models_dir() -> Path:
    """Pasta de modelos do usuário (fora do repositório)."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "AndvarionForge" / "mcp-translate-img" / "models"
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "mcp-translate-img" / "models"


def resolve_models_dir(models_dir: Path | None) -> Path:
    return (models_dir or default_models_dir()).expanduser()


def get_profile(name: str) -> ModelProfile:
    try:
        return PROFILES[name]
    except KeyError as exc:
        raise OcrUnavailableError(
            f"perfil de modelos desconhecido: {name!r} (disponíveis: {', '.join(PROFILES)})"
        ) from exc


def _profile_files(profile: ModelProfile) -> list[ModelFile]:
    return [CATALOG[profile.det], CATALOG[profile.cls], CATALOG[profile.rec]]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _bundled_path(model: ModelFile) -> Path | None:
    """Caminho do modelo dentro do pacote rapidocr instalado, se existir."""
    if not model.bundled_in_rapidocr:
        return None
    try:
        import importlib.util

        spec = importlib.util.find_spec("rapidocr")
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.submodule_search_locations:
        return None
    candidate = Path(next(iter(spec.submodule_search_locations))) / "models" / model.filename
    return candidate if candidate.is_file() else None


@dataclass(frozen=True, slots=True)
class FileStatus:
    model: ModelFile
    path: Path
    ok: bool
    problem: str | None = None


def check_file(model: ModelFile, models_dir: Path) -> FileStatus:
    path = models_dir / model.filename
    kind = path_kind(path)
    if kind == "link":
        return FileStatus(model, path, False, "é link/junction (recusado)")
    if kind != "file":
        return FileStatus(model, path, False, "ausente")
    size = path.stat().st_size
    if size != model.size:
        return FileStatus(model, path, False, f"tamanho {size} ≠ esperado {model.size}")
    if file_sha256(path) != model.sha256:
        return FileStatus(model, path, False, "SHA-256 divergente")
    return FileStatus(model, path, True)


def _download(url: str, target: Path, expected_sha: str, expected_size: int) -> None:
    """Baixa para um temporário exclusivo, com limite de tamanho e SHA-256 conferido.

    Só depois da conferência o arquivo assume o nome final (troca atômica).
    """
    request = urllib.request.Request(url, headers={"User-Agent": "mcp-translate-img"})

    def write(out: BinaryIO) -> None:
        digest = hashlib.sha256()
        received = 0
        with urllib.request.urlopen(request, timeout=60) as response:
            while chunk := response.read(_CHUNK):
                received += len(chunk)
                if received > min(_DOWNLOAD_LIMIT, expected_size * 2):
                    raise OcrUnavailableError(f"download de {url} excedeu o tamanho esperado")
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != expected_sha:
            raise OcrUnavailableError(
                f"SHA-256 do download de {target.name} não confere; arquivo descartado"
            )

    try:
        atomic_replace_file(target, write)
    except OSError as exc:
        raise OcrUnavailableError(f"falha ao baixar {url}: {exc}") from exc


def _write_all(out: BinaryIO, payload: bytes) -> None:
    out.write(payload)


def _copy_bundled(source: Path, target: Path) -> None:
    def write(out: BinaryIO) -> None:
        with source.open("rb") as src:
            shutil.copyfileobj(src, out, _CHUNK)

    atomic_replace_file(target, write)


def prepare_models(
    profile_names: list[str],
    models_dir: Path | None = None,
    *,
    allow_download: bool = True,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Garante os modelos dos perfis pedidos e grava ``manifest.json``.

    Ordem para cada arquivo: já presente e íntegro → cópia do wheel
    ``rapidocr`` (offline) → download da URL oficial (se ``allow_download``).
    """
    say = progress or (lambda _msg: None)
    target_dir = resolve_models_dir(models_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    wanted: dict[str, ModelFile] = {}
    for name in profile_names:
        for model in _profile_files(get_profile(name)):
            wanted[model.key] = model

    records: list[dict[str, Any]] = []
    for model in wanted.values():
        status = check_file(model, target_dir)
        method = "already_present"
        if not status.ok:
            bundled = _bundled_path(model)
            if bundled is not None and file_sha256(bundled) == model.sha256:
                say(f"copiando {model.filename} do pacote rapidocr (offline)")
                _copy_bundled(bundled, status.path)
                method = "copied_from_rapidocr_wheel"
            elif allow_download:
                say(f"baixando {model.filename} de {model.url}")
                _download(model.url, status.path, model.sha256, model.size)
                method = "downloaded"
            else:
                raise OcrUnavailableError(
                    f"{model.filename} não está disponível localmente e o download foi desativado"
                )
            status = check_file(model, target_dir)
            if not status.ok:
                raise OcrUnavailableError(
                    f"{model.filename} inválido após preparo: {status.problem}"
                )
        say(f"ok {model.filename} sha256={model.sha256[:12]}… ({method})")
        records.append(
            {
                "key": model.key,
                "role": model.role,
                "file": model.filename,
                "version": model.version,
                "sha256": model.sha256,
                "size": model.size,
                "license": _MODEL_LICENSE,
                "source": _LICENSE_SOURCE,
                "url": model.url,
                "obtained_by": method,
            }
        )

    manifest_path = target_dir / MANIFEST_NAME
    previous: dict[str, Any] = {}
    if path_kind(manifest_path) == "file":
        try:
            previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = {}
    files = {r["key"]: r for r in previous.get("files", []) if r.get("key") in CATALOG}
    files.update({r["key"]: r for r in records})
    profiles = sorted(set(previous.get("profiles", [])) | set(profile_names))
    manifest = {
        "schema": "mcp-translate-img/models",
        "schema_version": "1.0",
        "prepared_at": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
        "profiles": profiles,
        "files": sorted(files.values(), key=lambda r: r["key"]),
    }
    payload = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    atomic_replace_file(manifest_path, lambda out: _write_all(out, payload))
    return manifest


@dataclass(frozen=True, slots=True)
class PreparedModels:
    profile: ModelProfile
    models_dir: Path
    det: Path
    cls: Path
    rec: Path

    def describe(self) -> list[dict[str, str]]:
        return [
            {"role": m.role, "file": m.filename, "version": m.version, "sha256": m.sha256}
            for m in _profile_files(self.profile)
        ]


def resolve_models(profile_name: str, models_dir: Path | None = None) -> PreparedModels:
    """Localiza e confere os modelos de um perfil. Nunca baixa nada.

    Raises:
        OcrUnavailableError: com o comando exato para preparar os modelos.
    """
    profile = get_profile(profile_name)
    target_dir = resolve_models_dir(models_dir)
    problems = [
        f"{s.model.filename}: {s.problem}"
        for s in (check_file(m, target_dir) for m in _profile_files(profile))
        if not s.ok
    ]
    if problems:
        raise OcrUnavailableError(
            f"modelos do perfil {profile_name!r} não preparados em {target_dir} "
            f"({'; '.join(problems)}). Execute: translate-img models prepare --profile "
            f"{profile_name}"
        )
    return PreparedModels(
        profile=profile,
        models_dir=target_dir,
        det=target_dir / CATALOG[profile.det].filename,
        cls=target_dir / CATALOG[profile.cls].filename,
        rec=target_dir / CATALOG[profile.rec].filename,
    )


def models_status(models_dir: Path | None = None) -> dict[str, Any]:
    target_dir = resolve_models_dir(models_dir)
    profiles: dict[str, Any] = {}
    for name, profile in PROFILES.items():
        statuses = [check_file(m, target_dir) for m in _profile_files(profile)]
        profiles[name] = {
            "ready": all(s.ok for s in statuses),
            "description": profile.description,
            "files": [
                {"file": s.model.filename, "ok": s.ok, "problem": s.problem} for s in statuses
            ],
        }
    return {"models_dir": str(target_dir), "profiles": profiles}
