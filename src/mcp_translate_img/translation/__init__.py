"""Tradução: provedores plugáveis, pacotes locais e (nas camadas seguintes) pipeline.

Importar este pacote não carrega modelos nem dependências opcionais.
"""

from mcp_translate_img.translation.base import MockTranslationProvider, TranslationProvider

__all__ = ["MockTranslationProvider", "TranslationProvider", "make_provider"]


def make_provider(name: str, **kwargs: object) -> TranslationProvider:
    """Cria um provedor pelo nome: ``argos`` (real, offline) ou ``mock`` (simulado)."""
    from mcp_translate_img.errors import ConfigError

    if name == "mock":
        return MockTranslationProvider()
    if name in ("argos", "argos-ct2"):
        from pathlib import Path

        from mcp_translate_img.translation.argos import ArgosTranslationProvider

        models_dir = kwargs.get("models_dir")
        threads = kwargs.get("threads", 4)
        return ArgosTranslationProvider(
            models_dir if isinstance(models_dir, Path) else None,
            threads=threads if isinstance(threads, int) else 4,
            accept_unverified_license=kwargs.get("accept_unverified_license") is True,
        )
    raise ConfigError(f"provedor de tradução desconhecido: {name!r} (use argos ou mock)")
