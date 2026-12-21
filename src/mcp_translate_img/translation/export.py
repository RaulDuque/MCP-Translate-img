"""Exportações textuais dos resultados (nenhuma imagem é gerada nesta fase).

* **simples** (``.txt``): uma fala por bloco, na ordem de leitura;
* **roteiro conforme o perfil** (``.script.txt``): quando o perfil declara
  ``chat_script_format`` (ex.: PT-BR v9), usa bloco de código e N linhas em
  branco entre balões. Marcadores ``#texto#`` (grito) e ``&texto&`` (narração)
  só aparecem quando o tipo/emoção da região é **conhecido**; hoje o OCR não
  classifica balões, então nenhum marcador é inventado. Notas ``n/t:`` ficam
  fora do bloco.
* **relatório de revisão** (``review-report.md``): unidades que exigem atenção.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from mcp_translate_img.config import StyleProfile

UNTRANSLATED = "[sem tradução]"


def unit_text(unit: dict[str, Any]) -> str:
    text = unit.get("final_translation") or unit.get("styled_translation")
    return str(text or unit.get("raw_translation") or UNTRANSLATED)


def plain_text(units: Sequence[dict[str, Any]], *, with_source: bool = False) -> str:
    blocks = []
    for unit in units:
        if unit.get("status") == "skipped":
            continue
        line = unit_text(unit)
        if with_source:
            source = unit.get("source_text_corrected") or unit.get("source_text") or ""
            line = f"{source}\n→ {line}"
        blocks.append(line)
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _tagged(unit: dict[str, Any], profile: StyleProfile) -> str:
    text = unit_text(unit)
    tags = profile.metadata_tags
    kind = unit.get("region_type")
    emotion = unit.get("emotion")
    template = None
    if kind == "narration":
        template = tags.get("narration")
    elif emotion == "shout":
        template = tags.get("shout")
    return template.replace("texto", text) if template else text


def script_text(units: Sequence[dict[str, Any]], profile: StyleProfile | None) -> str | None:
    """Roteiro no formato do perfil; ``None`` se o perfil não define formato de roteiro."""
    if profile is None:
        return None
    fmt = profile.rules.get("chat_script_format")
    if not isinstance(fmt, dict):
        return None
    gap = int(fmt.get("blank_lines_between_balloons", 1))
    balloons = [_tagged(u, profile) for u in units if u.get("status") != "skipped"]
    body = ("\n" * (gap + 1)).join(balloons)
    if fmt.get("code_block"):
        body = f"```\n{body}\n```"
    notes = [f"n/t: {u['note']}" for u in units if u.get("note")]
    return body + "\n" + ("\n" + "\n".join(notes) + "\n" if notes else "")


def review_report(pages: Sequence[dict[str, Any]], title: str) -> str:
    lines = [f"# Revisão pendente — {title}", ""]
    total = 0
    for page in pages:
        flagged = [u for u in page["units"] if u.get("needs_review")]
        if not flagged and not page.get("orphans"):
            continue
        lines.append(f"## {page['path']}")
        for unit in flagged:
            total += 1
            reasons = "; ".join(unit.get("review_reasons") or [])
            lines.append(f"- `{unit['id']}` ({unit['status']}): {reasons}")
            lines.append(f"  - origem: {unit.get('source_text_corrected') or unit['source_text']}")
            lines.append(f"  - tradução: {unit_text(unit)}")
        for orphan in page.get("orphans", []):
            total += 1
            lines.append(f"- correção manual órfã preservada: `{orphan}`")
        lines.append("")
    lines.insert(2, f"Unidades que precisam de revisão: **{total}**\n")
    return "\n".join(lines)
