"""Modelos locais de inpainting por IA (Ordem 004, §10) — opcionais.

Regras (iguais às dos modelos OCR e de tradução):

* nada é baixado automaticamente: só ``translate-img inpaint-models prepare``
  (ou :func:`prepare_inpaint_model`) obtém um modelo, da **revisão fixada**,
  conferindo tamanho e SHA-256; divergência = arquivo descartado;
* formato ONNX (sem pickle/código executável); executado por ONNX Runtime em
  CPU, sem GPU obrigatória;
* licença verificada **por modelo** e registrada no catálogo; modelos sem
  licença declarada não entram no catálogo;
* sem serviço externo como alternativa: sem modelo preparado, o provedor
  simplesmente não existe e a limpeza convencional é usada.

Catálogo (verificado em 2026-12-21, ver docs/INPAINTING.md):

* ``migan`` — MI-GAN (Picsart AI Research, ICCV 2023). Código MIT; pesos MIT
  (arquivo ``LICENSE-WEIGHTS`` do repositório oficial). ONNX "pipeline v2"
  publicado pelo autor no Hugging Face (``andraniksargsyan/migan``), 28 MB:
  recebe imagem RGB uint8 e máscara uint8 (255 = conhecido, 0 = buraco).
  Treinado em Places2 (cenas naturais), **não** em quadrinhos.
"""

from __future__ import annotations

import hashlib
import json
import logging
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

import numpy as np

from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.ocr.models import file_sha256, resolve_models_dir
from mcp_translate_img.render.raster import Mask, Pixels
from mcp_translate_img.safe_output import atomic_replace_file, path_kind

logger = logging.getLogger(__name__)
SUBDIR = "inpainting"
_CHUNK = 1 << 20


class InpaintModelError(InputValidationError):
    """Modelo de inpainting ausente, adulterado ou incompatível."""


@dataclass(frozen=True)
class InpaintModel:
    key: str
    file: str
    url: str
    revision: str
    sha256: str
    size: int
    code_license: str
    weights_license: str
    license_sources: tuple[str, ...]
    attribution: str
    training_data: str
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in self.__dict__.items()}


_MIGAN_REV = "406830d0fa60666da0071c342ad2fbc8f30c5c64"
CATALOG: dict[str, InpaintModel] = {
    "migan": InpaintModel(
        key="migan",
        file="migan_pipeline_v2.onnx",
        url=f"https://huggingface.co/andraniksargsyan/migan/resolve/{_MIGAN_REV}/migan_pipeline_v2.onnx",
        revision=_MIGAN_REV,
        sha256="6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5c8a48c40b",
        size=28_079_181,
        code_license="MIT",
        weights_license="MIT",
        license_sources=(
            "https://github.com/Picsart-AI-Research/MI-GAN/blob/2b793c5ece43f4253e32d4afc257120a5deed6f5/LICENSE",
            "https://github.com/Picsart-AI-Research/MI-GAN/blob/2b793c5ece43f4253e32d4afc257120a5deed6f5/LICENSE-WEIGHTS",
            f"https://huggingface.co/andraniksargsyan/migan/blob/{_MIGAN_REV}/README.md",
        ),
        attribution=(
            "MI-GAN: A Simple Baseline for Image Inpainting on Mobile Devices "
            "(Sargsyan et al., ICCV 2023), Picsart AI Research — MIT"
        ),
        training_data="Places2 (cenas naturais); não treinado em quadrinhos",
        notes="ONNX pipeline v2 (pré/pós-processamento embutidos); entrada RGB + máscara",
    ),
}  # fmt: skip


def model_path(key: str, models_dir: Path | None) -> Path:
    if key not in CATALOG:
        raise InpaintModelError(f"modelo de inpainting desconhecido: {key!r}")
    return resolve_models_dir(models_dir) / SUBDIR / key / CATALOG[key].file


def inpaint_status(models_dir: Path | None, *, verify: bool = False) -> list[dict[str, Any]]:
    rows = []
    for key, model in CATALOG.items():
        path = model_path(key, models_dir)
        kind = path_kind(path)
        row: dict[str, Any] = {"key": key, "installed": kind == "file",
                               "license": model.weights_license, "size": model.size}  # fmt: skip
        if kind == "file" and verify:
            row["sha256_ok"] = file_sha256(path) == model.sha256
        rows.append(row)
    return rows


def prepare_inpaint_model(
    key: str, models_dir: Path | None, *, from_file: Path | None = None, offline: bool = False
) -> dict[str, Any]:
    """Instala o modelo (download explícito ou arquivo local), conferindo o SHA-256."""
    model = CATALOG.get(key)
    if model is None:
        raise InpaintModelError(f"modelo desconhecido: {key!r} (disponíveis: {', '.join(CATALOG)})")
    target = model_path(key, models_dir)
    if path_kind(target) == "file":
        if file_sha256(target) != model.sha256:
            raise InpaintModelError(
                f"{target} existe mas o SHA-256 não confere; remova-o manualmente"
            )
        return {"key": key, "status": "already_installed", "path": str(target)}
    target.parent.mkdir(parents=True, exist_ok=True)
    if from_file is not None:
        if path_kind(from_file) != "file" or from_file.stat().st_size != model.size:
            raise InpaintModelError(f"{from_file}: arquivo ausente ou de tamanho inesperado")
        if file_sha256(from_file) != model.sha256:
            raise InpaintModelError(f"{from_file}: SHA-256 não confere com o catálogo")
        data_path = from_file

        def copy(out: BinaryIO) -> None:
            with data_path.open("rb") as src:
                while chunk := src.read(_CHUNK):
                    out.write(chunk)

        atomic_replace_file(target, copy)
    else:
        if offline:
            raise InpaintModelError("modelo não instalado e --offline impede o download")
        _download(model, target)
    record = {**model.to_dict(), "installed_from": "file" if from_file else "download"}
    (target.parent / "install.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"key": key, "status": "installed", "path": str(target)}


def _download(model: InpaintModel, target: Path) -> None:
    request = urllib.request.Request(model.url, headers={"User-Agent": "mcp-translate-img"})

    def write(out: BinaryIO) -> None:
        digest = hashlib.sha256()
        received = 0
        with urllib.request.urlopen(request, timeout=120) as response:
            while chunk := response.read(_CHUNK):
                received += len(chunk)
                if received > model.size:
                    raise InpaintModelError("download maior que o esperado; descartado")
                digest.update(chunk)
                out.write(chunk)
        if received != model.size or digest.hexdigest() != model.sha256:
            raise InpaintModelError("SHA-256/tamanho do download não confere; descartado")

    atomic_replace_file(target, write)


class MiganProvider:
    """Inpainting MI-GAN via ONNX Runtime (CPU). Nunca acessa a rede."""

    name = "migan"
    is_remote = False

    def __init__(self, path: Path, *, threads: int | None = None) -> None:
        import onnxruntime as ort

        if file_sha256(path) != CATALOG["migan"].sha256:
            raise InpaintModelError(f"{path.name}: SHA-256 não confere (modelo adulterado?)")
        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        self._session = ort.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        inputs = self._session.get_inputs()
        if len(inputs) != 2:
            raise InpaintModelError("modelo MI-GAN com entradas inesperadas")
        self._image_name, self._mask_name = inputs[0].name, inputs[1].name

    def inpaint(self, rgb: Pixels, mask: Mask) -> Pixels:
        image = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.uint8)
        known = np.where(mask, 0, 255).astype(np.uint8)[None, None]
        out = self._session.run(None, {self._image_name: image, self._mask_name: known})[0]
        result = np.asarray(out)
        if result.ndim == 4:
            result = result[0].transpose(1, 2, 0)
        clipped: Pixels = np.clip(result, 0, 255).astype(np.uint8)
        return clipped

    def describe(self) -> dict[str, Any]:
        described = catalog_describe(self.name)
        assert described is not None
        return described


# ------------------------------------------------------------------ experimentais (004-D §21)

#: Modelos **experimentais**: autorização individual do proprietário, só para
#: avaliação local. Licença dos pesos não comprovada integralmente; fora da
#: distribuição comercial; nunca baixados por este programa (o arquivo é
#: informado pelo caminho) e desligados por padrão.
EXPERIMENTAL: dict[str, dict[str, Any]] = {
    "lama-experimental": {
        "file": "inpainting_lama_2025jan.onnx",
        "sha256": "7df918ac3921d3daf0aae1d219776cf0dc4e4935f035af81841b40adcf74fdf2",
        "size": 92_591_623,
        "source": "OpenCV Zoo (models/inpainting_lama), conversão ONNX de LaMa",
        "code_license": "Apache-2.0 (LaMa, advimman/lama)",
        "weights_license": "não comprovada integralmente (uso experimental individual "
        "autorizado; fora da distribuição comercial)",
        "training_data": "Places2 (cenas naturais); não treinado em quadrinhos",
        "input": "RGB 512x512 float [0,1] + máscara float (1 = buraco); saída [0,255]",
    },
}
LAMA_SIZE = 512


class LamaExperimentalProvider:
    """LaMa (ONNX do OpenCV Zoo), CPU, **experimental**. Nunca acessa a rede.

    O recorte é redimensionado para 512x512 e o resultado volta ao tamanho original;
    ``clean.py`` só copia os pixels da máscara e o portão de qualidade continua valendo.
    """

    name = "lama-experimental"
    is_remote = False

    def __init__(self, path: Path, *, threads: int | None = None) -> None:
        import onnxruntime as ort

        spec = EXPERIMENTAL[self.name]
        if path_kind(path) != "file" or file_sha256(path) != spec["sha256"]:
            raise InpaintModelError(f"{path}: ausente ou SHA-256 diferente do fixado")
        options = ort.SessionOptions()
        options.log_severity_level = 3
        if threads:
            options.intra_op_num_threads = threads
        self._session = ort.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        names = [i.name for i in self._session.get_inputs()]
        if names != ["image", "mask"]:
            raise InpaintModelError(f"modelo LaMa com entradas inesperadas: {names}")

    def inpaint(self, rgb: Pixels, mask: Mask) -> Pixels:
        import cv2

        h, w = mask.shape
        size = (LAMA_SIZE, LAMA_SIZE)
        image = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        hole = cv2.resize(mask.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
        hole = np.maximum(
            hole, cv2.dilate(hole, np.ones((3, 3), np.uint8))
        )  # cobre o reescalonamento
        feed = {"image": image.transpose(2, 0, 1)[None],
                "mask": hole.astype(np.float32)[None, None]}  # fmt: skip
        out = np.asarray(self._session.run(None, feed)[0])[0].transpose(1, 2, 0)
        back = cv2.resize(np.clip(out, 0, 255).astype(np.uint8), (w, h),
                          interpolation=cv2.INTER_CUBIC)  # fmt: skip
        result: Pixels = np.ascontiguousarray(back)
        return result

    def describe(self) -> dict[str, Any]:
        spec = EXPERIMENTAL[self.name]
        return {"name": self.name, "ai": True, "experimental": True, "model": spec["file"],
                "sha256": spec["sha256"], "license": spec["weights_license"]}  # fmt: skip


def catalog_describe(key: str) -> dict[str, Any] | None:
    """Identidade do modelo pelo catálogo, sem carregá-lo (usada na exportação)."""
    model = CATALOG.get(key)
    if model is None:
        if key in EXPERIMENTAL:
            spec = EXPERIMENTAL[key]
            return {"name": key, "ai": True, "experimental": True, "model": spec["file"],
                    "sha256": spec["sha256"], "license": spec["weights_license"]}  # fmt: skip
        return None
    return {"name": key, "ai": True, "model": model.key, "revision": model.revision,
            "sha256": model.sha256, "license": model.weights_license}  # fmt: skip


def load_provider(
    key: str, models_dir: Path | None, *, experimental_path: Path | None = None,
    accept_experimental: bool = False,
) -> Any:  # fmt: skip
    if key in EXPERIMENTAL:
        if not accept_experimental or experimental_path is None:
            raise InpaintModelError(
                f"{key} é experimental (licença dos pesos não comprovada): informe o arquivo "
                "com --inpainting-model e confirme com --accept-experimental-weights"
            )
        return LamaExperimentalProvider(experimental_path)
    path = model_path(key, models_dir)
    if path_kind(path) != "file":
        raise InpaintModelError(
            f"modelo {key!r} não preparado; execute 'translate-img inpaint-models prepare {key}'"
        )
    if key == "migan":
        return MiganProvider(path)
    raise InpaintModelError(f"provedor desconhecido: {key!r}")
