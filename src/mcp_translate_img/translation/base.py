"""Contrato dos provedores de tradução automática.

Um provedor só traduz textos de um idioma para outro. Ele não conhece glossário,
perfil de estilo, memória de tradução, OCR ou imagens: essas camadas ficam no
pipeline (``translation.pipeline``). Assim o motor pode ser trocado sem alterar
ingestão, OCR ou a futura renderização.

Regras:

* ``is_remote = True`` declara que o provedor envia texto para fora da máquina.
  O pipeline recusa provedores remotos, salvo ``AppConfig.allow_remote_providers``.
  Nenhum provedor remoto existe nesta versão.
* ``is_mock = True`` declara que a saída **não é tradução**. O pipeline marca
  todas as unidades como ``needs_review`` e a exportação avisa em destaque.
* Nenhum provedor pode baixar modelos durante ``translate_texts``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

from mcp_translate_img.errors import LanguagePairUnavailableError
from mcp_translate_img.models import normalize_language_tag

#: Placeholders de termos protegidos (ver ``glossary``): ``⟦T0⟧``, ``⟦T1⟧``...
PLACEHOLDER_OPEN = "⟦"
PLACEHOLDER_CLOSE = "⟧"


@runtime_checkable
class TranslationProvider(Protocol):
    """Motor de tradução automática plugável."""

    name: str
    is_remote: bool
    is_mock: bool

    def route(self, source: str, target: str) -> list[str]:
        """Sequência de idiomas usada (``[src, tgt]`` direto, ``[src, en, tgt]`` via inglês).

        Raises:
            LanguagePairUnavailableError: se não houver rota.
        """
        ...

    def translate_texts(self, texts: Sequence[str], source: str, target: str) -> list[str]:
        """Traduz cada texto; o resultado tem o mesmo tamanho e ordem da entrada."""
        ...

    def describe(self) -> dict[str, Any]:
        """Nome, versões, modelos e checksums, para o manifesto e a validade do cache."""
        ...

    def describe_route(self, source: str, target: str) -> list[dict[str, Any]]:
        """Modelos usados no par (chave, versão, SHA-256): entram na validade dos resultados."""
        ...


class MockTranslationProvider:
    """Provedor **simulado** para testes e ensaios de orquestração.

    A saída é ``[mock→pt-BR] texto original`` e nunca é apresentada como tradução:
    ``is_mock`` faz o pipeline marcar tudo para revisão. Preserva os placeholders
    de termos protegidos para que os testes de glossário funcionem.
    """

    name = "mock"
    is_remote = False
    is_mock = True

    def __init__(
        self,
        pairs: Sequence[tuple[str, str]] | None = None,
        *,
        fail_on: Sequence[str] = (),
        version: str = "1",
    ) -> None:
        self._pairs = (
            None
            if pairs is None
            else {(normalize_language_tag(a), normalize_language_tag(b)) for a, b in pairs}
        )
        self._fail_on = tuple(fail_on)
        self.version = version
        self.calls = 0

    def route(self, source: str, target: str) -> list[str]:
        src, tgt = normalize_language_tag(source), normalize_language_tag(target)
        if self._pairs is not None and (src, tgt) not in self._pairs:
            raise LanguagePairUnavailableError(f"mock: par {src}→{tgt} indisponível")
        return [src, tgt]

    def translate_texts(self, texts: Sequence[str], source: str, target: str) -> list[str]:
        self.route(source, target)
        self.calls += 1
        out: list[str] = []
        for text in texts:
            if any(marker.casefold() in text.casefold() for marker in self._fail_on):
                raise RuntimeError(f"mock: falha simulada em {text!r}")
            out.append(f"[mock→{normalize_language_tag(target)}] {text}")
        return out

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "version": self.version, "is_mock": True, "models": []}

    def describe_route(self, source: str, target: str) -> list[dict[str, Any]]:
        self.route(source, target)
        return [{"key": "mock", "version": self.version}]
