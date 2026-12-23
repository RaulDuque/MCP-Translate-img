"""Modos de trabalho: automático, assistido e profissional (checkpoint 004-A).

São modos de operação do **mesmo** motor. Podem ser trocados a qualquer momento
numa obra, e a escolha fica gravada no ``project.json``. O padrão é ``assisted``,
decisão do proprietário no complemento 004-A.1.

- ``automatic``: renderiza prévias de todas as traduções visualmente seguras. A
  exportação é permitida, e o pacote declara as unidades sem revisão humana.
- ``assisted``: renderiza da mesma forma. Exportar traduções não revisadas exige
  confirmação explícita (``confirm_unreviewed``).
- ``professional``: renderiza da mesma forma. Só exporta páginas finalizadas: toda
  unidade está **desenhada** na renderização atual com aprovação linguística **e**
  visual, ou tem uma decisão humana explícita de preservar o original. Uma unidade
  que não foi desenhada por falha técnica nunca conta como finalizada, mesmo
  aprovada (004-B §6.2).

Em nenhum modo as proteções de integridade e de preservação da arte são
desativadas:

- verificação de pixels fora das máscaras;
- unidades com origem suspeita não são desenhadas;
- renderizações obsoletas ou adulteradas não são exportadas.

A aprovação linguística (``review.json``) e a visual (``visual-review.json``) são
independentes. Nenhuma implica a outra.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp_translate_img.errors import InputValidationError

WORK_MODES = ("automatic", "assisted", "professional")
DEFAULT_WORK_MODE = "assisted"
ENV_WORK_MODE = "MCP_TRANSLATE_IMG_WORK_MODE"
#: Marcas visuais que são decisão humana de manter o original.
HUMAN_KEEP_MARKS = ("manual_mark", "locked")


def validate_mode(mode: str) -> str:
    if mode not in WORK_MODES:
        raise InputValidationError(f"modo desconhecido: {mode!r} (use {', '.join(WORK_MODES)})")
    return mode


def default_mode(env: Mapping[str, str] | None = None) -> str:
    """Modo de obras novas: variável ``MCP_TRANSLATE_IMG_WORK_MODE`` ou ``assisted``."""
    value = (env if env is not None else os.environ).get(ENV_WORK_MODE)
    return validate_mode(value) if value else DEFAULT_WORK_MODE


def project_mode(manifest: Mapping[str, Any]) -> str:
    mode = manifest.get("work_mode")
    return mode if isinstance(mode, str) and mode in WORK_MODES else default_mode()


#: Situação visual de uma unidade, separada da aprovação (004-B §6.2).
DISPOSITIONS = (
    "drawn",  # desenhada na renderização atual (final ou prévia)
    "kept_by_human",  # preservação intencional: decisão humana explícita
    "preserved_by_failure",  # preservada porque não havia método seguro
    "blocked",  # bloqueio técnico (falha, estado desconhecido)
)


@dataclass(frozen=True)
class UnitStanding:
    """Situação de uma unidade renderizada para a exportação."""

    drawn: bool
    human_reviewed: bool  # tradução revisada ou aprovada por uma pessoa
    linguistic_approved: bool
    visual_approved: bool
    kept_by_human: bool  # marca manual de manter o original
    disposition: str = "blocked"

    @property
    def finalized(self) -> bool:
        """Aprovação sozinha não finaliza: a unidade precisa estar desenhada, ou
        preservada por decisão humana."""
        if self.kept_by_human:
            return True
        return self.drawn and self.linguistic_approved and self.visual_approved


def unit_standing(unit: Mapping[str, Any]) -> UnitStanding:
    reasons = [str(r).split(":")[0] for r in unit.get("reasons") or []]
    state = unit.get("state")
    drawn = state in ("rendered", "review")
    status = unit.get("translation_status")
    kept = state == "preserved" and any(r in HUMAN_KEEP_MARKS for r in reasons)
    if drawn:
        disposition = "drawn"
    elif kept:
        disposition = "kept_by_human"
    elif state == "preserved":
        disposition = "preserved_by_failure"
    else:
        disposition = "blocked"
    return UnitStanding(
        drawn=drawn,
        human_reviewed=status in ("reviewed", "approved"),
        linguistic_approved=status == "approved",
        visual_approved=bool(unit.get("visual_approved")),
        kept_by_human=kept,
        disposition=disposition,
    )


@dataclass
class PageStanding:
    units: int = 0
    drawn: int = 0
    unreviewed_drawn: int = 0
    not_finalized: int = 0
    missing_linguistic: int = 0
    missing_visual: int = 0
    not_drawn: int = 0  # aprovadas ou não, sem desenho nem decisão de preservar

    @property
    def finalized(self) -> bool:
        return self.not_finalized == 0


def page_standing(units: Sequence[Mapping[str, Any]]) -> PageStanding:
    out = PageStanding()
    for raw in units:
        st = unit_standing(raw)
        out.units += 1
        out.drawn += st.drawn
        if st.drawn and not st.human_reviewed:
            out.unreviewed_drawn += 1
        if not st.finalized:
            out.not_finalized += 1
            out.missing_linguistic += not st.linguistic_approved
            out.missing_visual += not st.visual_approved
            out.not_drawn += not st.drawn
    return out


def set_project_mode(project: Path, mode: str) -> dict[str, Any]:
    """Grava o modo de trabalho no ``project.json`` (sob a trava da pasta).

    Trocar de modo não apaga nem altera traduções, revisões ou imagens: só muda
    as regras de exportação dali em diante.
    """
    from mcp_translate_img.safe_output import OutputLock
    from mcp_translate_img.translation import project as pj

    mode = validate_mode(mode)
    with OutputLock(project, timeout=pj.LOCK_WAIT_SECONDS):
        manifest = pj.load_manifest(project)
        if manifest is None:
            raise InputValidationError(f"{project} não contém um projeto (project.json)")
        previous = project_mode(manifest)
        manifest["work_mode"] = mode
        if previous != mode:
            manifest.setdefault("history", []).append(
                {"at": pj._now(), "action": "work_mode", "from": previous, "to": mode}
            )
        pj._save_manifest(project, manifest)
    return {"project": str(project), "work_mode": mode, "previous": previous}
