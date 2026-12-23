"""Tradução real e offline com pacotes Argos executados por CTranslate2.

Por que não usar a biblioteca ``argostranslate`` diretamente (avaliação da Fase 3):

* ela instala torch, stanza e spacy (~1,1 GB, contra ~70 MB de
  ``ctranslate2`` + ``sentencepiece``);
* com o torch atual, o carregamento do segmentador stanza dos pacotes falha
  (``weights_only``), e contorná-lo exigiria desserialização insegura de pickle.

Este provedor lê os mesmos pacotes (modelo CTranslate2 + SentencePiece),
segmenta frases com uma regra simples de pontuação (adequada a balões curtos)
e usa os parâmetros de decodificação do Argos (beam 4, ``length_penalty`` 0,2).
Quando não há pacote direto, traduz via inglês (pivô), o que é registrado.
"""

from __future__ import annotations

import importlib.metadata
import json
import logging
import re
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from mcp_translate_img.errors import TranslationUnavailableError
from mcp_translate_img.models import normalize_language_tag
from mcp_translate_img.translation.packages import (
    MtPackage,
    canonical_tag,
    check_package,
    packages_for_pair,
)

logger = logging.getLogger(__name__)

_CJK_TARGETS = {"ja", "zh", "zh-Hant", "ko"}
# Fim de frase: pontuação final seguida de espaço (latim) ou pontuação CJK.
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|(?<=[。！？])")  # noqa: RUF001
_MAX_SENTENCE_CHARS = 400


def split_sentences(text: str) -> list[str]:
    """Segmenta por pontuação final. Mantém interjeições curtas (``Huh?``) separadas."""
    parts = [p.strip() for p in _SENTENCE_END.split(text.strip())]
    out: list[str] = []
    for part in parts:
        while len(part) > _MAX_SENTENCE_CHARS:  # evita entradas patológicas
            out.append(part[:_MAX_SENTENCE_CHARS])
            part = part[_MAX_SENTENCE_CHARS:]
        if part:
            out.append(part)
    return out


class _LoadedPackage:
    def __init__(self, package: MtPackage, path: Path, threads: int) -> None:
        try:
            import ctranslate2
            import sentencepiece
        except ImportError as exc:
            raise TranslationUnavailableError(
                'tradução local requer o extra [translate]: pip install -e ".[translate]"'
            ) from exc
        self.package = package
        converted = package.kind == "opus-ct2"
        # Modelos Marian convertidos esperam o </s> explícito no fim da entrada.
        self.suffix = ["</s>"] if converted else []
        # Modelos multilíngues: o token de idioma alvo vem antes da frase (ex.: >>por<<).
        self.prefix = [package.source_prefix] if package.source_prefix else []
        self.sp = sentencepiece.SentencePieceProcessor(
            model_file=str(path / ("source.spm" if converted else "sentencepiece.model"))
        )
        self.translator = ctranslate2.Translator(
            str(path if converted else path / "model"),
            device="cpu",
            inter_threads=1,
            intra_threads=threads,
        )
        self.target_prefix: str | None = None
        if not converted:
            meta = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
            prefix = meta.get("target_prefix")
            self.target_prefix = prefix if isinstance(prefix, str) and prefix else None

    def translate(self, sentences: list[str]) -> list[str]:
        if not sentences:
            return []
        tokens = [self.prefix + self.sp.encode(s, out_type=str) + self.suffix for s in sentences]
        results = self.translator.translate_batch(
            tokens,
            target_prefix=[[self.target_prefix]] * len(tokens) if self.target_prefix else None,
            beam_size=4,
            length_penalty=0.2,
            replace_unknowns=True,
            max_decoding_length=256,
        )
        out = []
        for result in results:
            value = "".join(result.hypotheses[0]).replace("▁", " ").strip()
            if self.target_prefix and value.startswith(self.target_prefix):
                value = value[len(self.target_prefix) :].strip()
            out.append(value)
        return out


class ArgosTranslationProvider:
    """Provedor local e offline. Nunca baixa pacotes: use ``translate-img mt-models prepare``."""

    name = "argos-ct2"
    is_remote = False
    is_mock = False

    def __init__(
        self,
        models_dir: Path | None = None,
        *,
        threads: int = 4,
        accept_unverified_license: bool = False,
    ) -> None:
        self.models_dir = models_dir
        self.threads = threads
        #: Pacotes sem licença declarada ficam fora das rotas, salvo consentimento explícito.
        self.accept_unverified_license = accept_unverified_license
        self._loaded: dict[str, _LoadedPackage] = {}
        self._lock = threading.Lock()

    def _packages(self, source: str, target: str) -> list[MtPackage]:
        return packages_for_pair(
            canonical_tag(normalize_language_tag(source)),
            canonical_tag(normalize_language_tag(target)),
            installed=lambda p: check_package(p, self.models_dir).ok,
            allow_unverified=self.accept_unverified_license,
        )

    def route(self, source: str, target: str) -> list[str]:
        packages = self._packages(source, target)
        return [packages[0].source, *(p.target for p in packages)]

    def _load(self, package: MtPackage) -> _LoadedPackage:
        with self._lock:
            if package.key not in self._loaded:
                status = check_package(package, self.models_dir)
                if not status.ok:
                    flag = "" if package.license_verified else " --accept-unverified-license"
                    raise TranslationUnavailableError(
                        f"pacote de tradução {package.key} indisponível em {status.path} "
                        f"({status.problem}). Execute: translate-img mt-models prepare "
                        f"--package {package.key}{flag}"
                    )
                self._loaded[package.key] = _LoadedPackage(package, status.path, self.threads)
            return self._loaded[package.key]

    def translate_texts(self, texts: Sequence[str], source: str, target: str) -> list[str]:
        packages = self._packages(source, target)
        loaded = [self._load(p) for p in packages]  # falha antes de traduzir qualquer coisa
        current = list(texts)
        for pkg in loaded:
            joiner = "" if pkg.package.target in _CJK_TARGETS else " "
            split = [split_sentences(t) for t in current]
            flat = [s for parts in split for s in parts]
            translated = iter(pkg.translate(flat))
            current = [joiner.join(next(translated) for _ in parts) for parts in split]
        return current

    def describe(self) -> dict[str, Any]:
        def version(dist: str) -> str | None:
            try:
                return importlib.metadata.version(dist)
            except importlib.metadata.PackageNotFoundError:
                return None

        return {
            "name": self.name,
            "is_mock": False,
            "runtime": {"ctranslate2": version("ctranslate2"),
                        "sentencepiece": version("sentencepiece")},
            "decoding": {"beam_size": 4, "length_penalty": 0.2, "segmentation": "punctuation_v1"},
            "accept_unverified_license": self.accept_unverified_license,
        }  # fmt: skip

    def describe_route(self, source: str, target: str) -> list[dict[str, Any]]:
        """Pacotes usados por um par (chave, versão, SHA-256 e licença): entra na validade."""
        return [
            {
                "key": p.key,
                "version": p.version,
                "sha256": p.sha256,
                "license": p.license,
                "license_verified": p.license_verified,
            }
            for p in self._packages(source, target)
        ]
