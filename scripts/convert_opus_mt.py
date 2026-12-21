"""Converte um modelo OPUS-MT (Helsinki-NLP) para CTranslate2 int8, de forma verificável.

Uso (num ambiente **separado**, que não precisa ser o do projeto)::

    python -m venv conv-env
    conv-env/Scripts/python -m pip install torch transformers safetensors ctranslate2 \\
        huggingface_hub sentencepiece
    conv-env/Scripts/python scripts/convert_opus_mt.py ko SAIDA/
    translate-img mt-models prepare --package opus_ko_en --from-dir SAIDA/

Por que existe: os modelos OPUS-MT ko→en e ja→en tiveram qualidade muito superior
aos pacotes Argos nas falas curtas avaliadas na Fase 3, mas são publicados apenas
como checkpoint PyTorch (pickle). Este script:

1. baixa a **revisão fixada** do Hugging Face e confere o SHA-256 do checkpoint;
2. inspeciona os opcodes do pickle **sem executá-lo** e só prossegue se os únicos
   objetos referenciados forem tensores (``collections.OrderedDict``,
   ``torch._utils._rebuild_tensor_v2`` e ``torch.*Storage``);
3. só então carrega o checkpoint, grava uma cópia em safetensors e converte com o
   conversor oficial do CTranslate2 (int8);
4. grava ``conversion.json`` com origem, revisão, SHA-256 e versões, que o
   ``mt-models prepare`` exige.

Os modelos convertidos **não** devem ser publicados no repositório. Licença dos
modelos: Apache-2.0 (Helsinki-NLP/OPUS-MT). Mantenha ``MODELS`` sincronizado com
``translation/packages.py`` (um teste confere).
"""

from __future__ import annotations

import argparse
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

MODELS = {
    "ko": (
        "Helsinki-NLP/opus-mt-ko-en",
        "e42d1f41b66194e6d10512f8a27bebc1f4f5097e",
        "4b2209fbd0c58a05e9c4b818b49b6b7e54406cdee93acdccf840752a94fe34f4",
    ),
    "ja": (
        "Helsinki-NLP/opus-mt-ja-en",
        "0770961a39ba6bd66305b149c3f4110bcafca2e6",
        "ed649116c143fc2d7aea690246f4b2b7caa814e9e00a8d5bbe047822b18de022",
    ),
}
FILES = [
    "pytorch_model.bin",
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
    parser.add_argument("lang", choices=sorted(MODELS))
    parser.add_argument("output", type=Path, help="pasta de destino (não pode existir)")
    parser.add_argument("--cache-dir", type=Path, help="cache do Hugging Face a reutilizar")
    args = parser.parse_args()
    repo, revision, expected = MODELS[args.lang]
    out: Path = args.output / f"opus-mt-{args.lang}-en"
    if out.exists():
        print(f"{out} já existe; nada foi alterado", file=sys.stderr)
        return 2

    import ctranslate2
    import torch
    from huggingface_hub import hf_hub_download
    from safetensors.torch import save_file

    with tempfile.TemporaryDirectory(prefix="opus-mt-conv-") as tmp:
        local = Path(tmp) / "hf"
        local.mkdir()
        for name in FILES:
            cache = args.cache_dir or Path(tmp) / "cache"
            src = hf_hub_download(repo, name, revision=revision, cache_dir=cache)
            shutil.copyfile(src, local / name)
        checkpoint = local / "pytorch_model.bin"
        actual = sha256(checkpoint)
        if actual != expected:
            print(f"SHA-256 divergente: {actual} (esperado {expected})", file=sys.stderr)
            return 3
        found = checkpoint_globals(checkpoint)
        unsafe = sorted(found - SAFE_GLOBALS)
        if unsafe or not found:
            print(
                f"pickle referencia objetos não permitidos: {unsafe or 'nenhum'}", file=sys.stderr
            )
            return 4
        state = torch.load(checkpoint, map_location="cpu", weights_only=False)
        seen: set[int] = set()
        tensors = {}
        for key, value in state.items():
            ptr = value.data_ptr()
            tensors[key] = value.clone() if ptr in seen else value.contiguous()
            seen.add(ptr)
        checkpoint.unlink()
        save_file(tensors, local / "model.safetensors", metadata={"format": "pt"})
        converter = ctranslate2.converters.TransformersConverter(
            str(local), copy_files=["source.spm", "target.spm", "README.md"]
        )
        converter.convert(str(out), quantization="int8")

    record = {
        "schema": "mcp-translate-img/opus-conversion",
        "source_repo": repo,
        "revision": revision,
        "source_sha256": expected,
        "pickle_globals": sorted(found),
        "quantization": "int8",
        "license": "Apache-2.0",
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
