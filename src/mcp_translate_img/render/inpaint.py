"""Contrato opcional de inpainting por IA local (Ordem 004, §10).

O motor funciona **sem** nenhum provedor: a limpeza convencional
(``render.clean``) é sempre a base. Um provedor só é usado se o usuário o
configurar e o modelo tiver sido preparado explicitamente (nunca há download
automático nem serviço externo como alternativa).

O resultado de qualquer provedor só é aplicado **dentro** da máscara de
remoção; pixels alterados fora dela são descartados na composição.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from mcp_translate_img.render.raster import Mask, Pixels


@runtime_checkable
class InpaintingProvider(Protocol):
    name: str
    is_remote: bool

    def inpaint(self, rgb: Pixels, mask: Mask) -> Pixels:
        """Recebe um recorte RGB (H, W, 3) e a máscara (H, W); devolve RGB do mesmo tamanho."""
        ...

    def describe(self) -> dict[str, Any]: ...


class NoInpainting:
    """Ausência explícita de inpainting por IA."""

    name = "none"
    is_remote = False

    def inpaint(self, rgb: Pixels, mask: Mask) -> Pixels:
        raise RuntimeError("nenhum provedor de inpainting configurado")

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "ai": False}
