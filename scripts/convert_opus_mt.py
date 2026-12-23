"""Converte um modelo OPUS-MT (Helsinki-NLP) para CTranslate2 int8, de forma verificável.

Uso (num ambiente **separado**, que não precisa ser o do projeto)::

    python -m venv conv-env
    conv-env/Scripts/python -m pip install torch transformers safetensors ctranslate2 \\
        huggingface_hub sentencepiece
    conv-env/Scripts/python scripts/convert_opus_mt.py ko SAIDA/
    translate-img mt-models prepare --package opus_ko_en --from-dir SAIDA/

Modelos: ``ko`` e ``ja`` (→en, Fase 3); ``en_es``, ``es_en`` e ``itc`` (es↔pt)
(Fase 4, espanhol). Os pesos são publicados como checkpoint PyTorch (pickle) ou
safetensors. Este script:

1. baixa a **revisão fixada** do Hugging Face e confere o SHA-256 dos pesos;
2. para pickle, inspeciona os opcodes **sem executá-lo** e só prossegue se os
   únicos objetos referenciados forem tensores (``collections.OrderedDict``,
   ``torch._utils._rebuild_tensor_v2`` e ``torch.*Storage``); carrega com
   ``weights_only=True`` e grava uma cópia em safetensors;
3. converte com o conversor oficial do CTranslate2 (int8);
4. grava ``conversion.json`` com origem, revisão, SHA-256 e versões, que o
   ``mt-models prepare`` exige.

Os modelos convertidos **não** devem ser publicados no repositório. Licença dos
pesos: CC-BY 4.0 (OPUS-MT/Tatoeba-MT, Helsinki-NLP; atribuição obrigatória).
Mantenha ``MODELS`` sincronizado com ``translation/packages.py`` (um teste confere).
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import importlib.metadata
import io
import json
import pickletools
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path


@dataclasses.dataclass(frozen=True)
class Model:
    repo: str
    revision: str
    weights: str  # pytorch_model.bin (pickle, inspecionado) ou model.safetensors
    sha256: str
    license: str
    out_name: str


MODELS = {
    "ko": Model(
        "Helsinki-NLP/opus-mt-ko-en", "e42d1f41b66194e6d10512f8a27bebc1f4f5097e",
        "pytorch_model.bin", "4b2209fbd0c58a05e9c4b818b49b6b7e54406cdee93acdccf840752a94fe34f4",
        "CC-BY-4.0", "opus-mt-ko-en",
    ),
    "ja": Model(
        "Helsinki-NLP/opus-mt-ja-en", "0770961a39ba6bd66305b149c3f4110bcafca2e6",
        "pytorch_model.bin", "ed649116c143fc2d7aea690246f4b2b7caa814e9e00a8d5bbe047822b18de022",
        "CC-BY-4.0", "opus-mt-ja-en",
    ),
    # Fase 4 (espanhol). Licença CC-BY 4.0 no cartão E no LICENSE do zip original.
    "en_es": Model(
        "Helsinki-NLP/opus-mt-tc-big-en-es", "8f4d4924189681076e9c642b2fd85278d793fd4d",
        "model.safetensors", "1cc0d454aed713ccd07b4cb7801f08f72c1f885c79c6fd76d2b0d99ea0d3cd2b",
        "CC-BY-4.0", "opus-mt-tc-big-en-es",
    ),
    "es_en": Model(
        "Helsinki-NLP/opus-mt-tc-big-cat_oci_spa-en", "bf61da0ad53492bb780ec0b2c52981b9c95332e9",
        "pytorch_model.bin", "cbd1e70a9eb5ec95aaf1407319e91acfbe0e1b0d5f7855b3e4f3cfd2422ba7e3",
        "CC-BY-4.0", "opus-mt-tc-big-cat_oci_spa-en",
    ),
    # Multilíngue (línguas itálicas): o MESMO modelo convertido serve es→pt e pt→es; o
    # token de idioma alvo (>>por<< / >>spa<<) é aplicado pelo provedor na execução.
    "itc": Model(
        "Helsinki-NLP/opus-mt-tc-big-itc-itc", "a185ba7b3cac07bbd692dd517577b8c2dc7abb2c",
        "model.safetensors", "cba1cffd937f8e492097a15d07442edfe00b7cfadecd881c353dfe67d26debb5",
        "CC-BY-4.0", "opus-mt-tc-big-itc-itc",
    ),
}  # fmt: skip
TOKENIZER_FILES = [
    "config.json",
    "source.spm",
    "target.spm",
    "vocab.json",
    "tokenizer_config.json",
    "generation_config.json",
    "README.md",
]
SAFE_GLOBALS = {
    "collections.OrderedDict",
    "torch._utils._rebuild_tensor_v2",
    "torch.FloatStorage",
    "torch.HalfStorage",
    "torch.LongStorage",
}
_STRING_OPS = {"SHORT_BINUNICODE", "BINUNICODE", "UNICODE", "SHORT_BINSTRING", "BINSTRING"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def pickle_globals(raw: bytes) -> set[str]:
    """GLOBALs referenciados por todos os pickles concatenados em ``raw`` (sem executar)."""
    found: set[str] = set()
    stream = io.BytesIO(raw)
    while stream.tell() < len(raw):
        strings: list[str] = []
        start = stream.tell()
        try:
            for op, arg, _pos in pickletools.genops(stream):
                if op.name in _STRING_OPS:
                    strings.append(str(arg))
                elif op.name == "GLOBAL":
                    found.add(str(arg).replace(" ", "."))
                elif op.name == "STACK_GLOBAL" and len(strings) >= 2:
                    found.add(f"{strings[-2]}.{strings[-1]}")
                if op.name == "STOP":
                    break
        except ValueError:
            # Após os pickles vêm os bytes crus dos tensores (formato legado).
            stream.seek(start)
            break
    return found


def checkpoint_globals(path: Path) -> set[str]:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            name = next(n for n in zf.namelist() if n.endswith("data.pkl"))
            return pickle_globals(zf.read(name))
    return pickle_globals(path.read_bytes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", choices=sorted(MODELS))
    parser.add_argument("output", type=Path, help="pasta de destino (não pode existir)")
    parser.add_argument("--cache-dir", type=Path, help="cache do Hugging Face a reutilizar")
    args = parser.parse_args()
    model = MODELS[args.model]
    out: Path = args.output / model.out_name
    if out.exists():
        print(f"{out} já existe; nada foi alterado", file=sys.stderr)
        return 2

    import ctranslate2
    import torch
    from huggingface_hub import hf_hub_download
    from safetensors.torch import save_file

    found: set[str] = set()
    with tempfile.TemporaryDirectory(prefix="opus-mt-conv-") as tmp:
        local = Path(tmp) / "hf"
        local.mkdir()
        cache = args.cache_dir or Path(tmp) / "cache"
        for name in [model.weights, *TOKENIZER_FILES]:
            try:
                src = hf_hub_download(model.repo, name, revision=model.revision, cache_dir=cache)
            except Exception:
                if name in ("generation_config.json", "tokenizer_config.json"):
                    continue  # opcionais
                raise
            shutil.copyfile(src, local / name)
        weights = local / model.weights
        actual = sha256(weights)
        if actual != model.sha256:
            print(f"SHA-256 divergente: {actual} (esperado {model.sha256})", file=sys.stderr)
            return 3
        if model.weights.endswith(".bin"):
            found = checkpoint_globals(weights)
            unsafe = sorted(found - SAFE_GLOBALS)
            if unsafe or not found:
                print(f"pickle referencia objetos não permitidos: {unsafe or 'nenhum'}",
                      file=sys.stderr)  # fmt: skip
                return 4
            # weights_only=True: o carregador do torch também recusa objetos arbitrários.
            state = torch.load(weights, map_location="cpu", weights_only=True)
            seen: set[int] = set()
            tensors = {}
            for key, value in state.items():
                ptr = value.data_ptr()
                tensors[key] = value.clone() if ptr in seen else value.contiguous()
                seen.add(ptr)
            weights.unlink()
            save_file(tensors, local / "model.safetensors", metadata={"format": "pt"})
        converter = ctranslate2.converters.TransformersConverter(
            str(local), copy_files=["source.spm", "target.spm", "README.md"]
        )
        converter.convert(str(out), quantization="int8")

    record = {
        "schema": "mcp-translate-img/opus-conversion",
        "source_repo": model.repo,
        "revision": model.revision,
        "weights_file": model.weights,
        "source_sha256": model.sha256,
        "pickle_globals": sorted(found),
        "quantization": "int8",
        "license": model.license,
        "converted_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "versions": {
            dist: importlib.metadata.version(dist)
            for dist in ("torch", "transformers", "ctranslate2", "safetensors")
        },
    }
    (out / "conversion.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"ok: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
