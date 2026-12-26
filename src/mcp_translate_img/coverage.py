"""Métricas de cobertura de uma obra (checkpoint 004-C §23, §24).

Lê só os JSON de uma pasta de saída (``pages/**/*.translation.json`` e
``*.render.json``). Não abre imagens e não grava nada. Funciona também em saídas
anteriores ao 004-C: a classificação ausente é recalculada (origem ``metrics``).

Definições (numerador / denominador) em ``docs/COVERAGE_METRICS.md``:

- **N**: unidades com tradução e renderização.
- **não texto**: classe ``ocr_false_positive`` ou ``art_no_text``. Sai do
  denominador só com classificação fundamentada (motivos registrados).
- **preservação intencional**: preservada na renderização por política ou
  decisão do usuário. Nunca conta como traduzida. Falha técnica nunca vira
  preservação.
- **traduzível** T = N - não texto - preservação intencional. Onomatopeia, efeito
  estilizado, ilegível e incerto **ficam** em T.
- **desenhada**: unidade com a tradução composta na imagem (estado ``rendered``
  ou ``review``).
- **sem SFX** (decisão do proprietário, Fase 4): a meta da fase desconsidera
  efeitos sonoros e onomatopeias (classes ``SFX_CLASSES``). T_sem_sfx = T - SFX
  traduzíveis; desenhadas idem. A métrica com SFX continua publicada ao lado.
  A meta da fase é a **cobertura linguística sem SFX**: a parte visual é uma
  proposta automática que o usuário ajusta no editor.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from mcp_translate_img.translation.classify import (
    NOT_TEXT,
    PreservationPolicy,
    classify,
)
from mcp_translate_img.translation.sfx import SFX_CLASSES

COVERAGE_VERSION = "1"
_DRAWN = ("rendered", "review")
_MANUAL = ("reviewed", "approved")


def _load(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _pairs(output: Path) -> Iterator[tuple[dict[str, Any], dict[str, Any] | None]]:
    # 004-C: páginas virtuais (união de imagens) contam uma vez; os grupos absorvidos
    # saem das páginas reais.
    paths = [*sorted((output / "pages").rglob("*.translation.json")),
             *sorted((output / "virtual").rglob("*.translation.json"))]  # fmt: skip
    for path in paths:
        render = path.with_name(path.name.replace(".translation.json", ".render.json"))
        yield _load(path), (_load(render) if render.is_file() else None)


def _keep_terms(translation: dict[str, Any]) -> list[str]:
    glossary = (translation.get("settings") or {}).get("glossary") or {}
    entries = glossary.get("entries") if isinstance(glossary, dict) else None
    if not isinstance(entries, list):
        return []
    return [str(e.get("source")) for e in entries if isinstance(e, dict) and e.get("keep")]


def _reason_key(reason: str) -> str:
    return reason.split(":", 1)[0].strip() or "sem_motivo"


def _pct(num: int, den: int) -> float | None:
    return None if den <= 0 else round(100.0 * num / den, 1)


def _class_of(unit: dict[str, Any], keep: list[str]) -> tuple[str, str]:
    stored = unit.get("classification")
    if isinstance(stored, dict) and isinstance(stored.get("class"), str):
        return stored["class"], str(stored.get("origin", "auto"))
    corrected = unit.get("source_text_corrected")
    text = corrected if isinstance(corrected, str) else str(unit.get("source_text", ""))
    alerts = unit.get("source_alerts") or []
    language = str(unit.get("source_language") or "en")
    return classify(text, alerts, language, keep).value, "metrics"


def _intentional(unit: dict[str, Any], outcome: dict[str, Any], cls: str,
                 policy: PreservationPolicy) -> str | None:  # fmt: skip
    """Tipo de preservação intencional da unidade, se houver (só se preservada)."""
    if outcome.get("state") in _DRAWN:
        return None
    reasons = [str(r) for r in outcome.get("reasons") or []]
    stored = unit.get("preservation")
    if any(r.startswith("intentional_preservation") for r in reasons):
        return str(stored.get("kind", "policy")) if isinstance(stored, dict) else "policy"
    if any(r.startswith("manual_mark") for r in reasons):
        return "user_approved"
    if stored is None and "classification" not in unit and cls in policy.classes:
        return "policy"  # saída antiga: mesma política aplicada na contagem
    return None


def compute(output: Path, policy: PreservationPolicy | None = None) -> dict[str, Any]:
    """Métricas agregadas de uma pasta de saída (total e por capítulo)."""
    policy = policy or PreservationPolicy()
    totals: dict[str, Counter[str]] = {}
    integrity = Counter[str]()
    for translation, render in _pairs(output):
        page = translation.get("page") or {}
        chapter = str(page.get("chapter") or "")
        keep = _keep_terms(translation)
        outcomes = {}
        if render is not None:
            outcomes = {str(o.get("unit_id")): o for o in render.get("units") or []}
            check = render.get("check") or {}
            integrity["pages_rendered"] += 1
            integrity["pages_check_ok"] += 1 if check.get("ok") else 0
            integrity["pixels_outside_masks"] += int(check.get("changed_outside_authorized", 0))
        for name in (chapter, "*"):
            counter = totals.setdefault(name, Counter())
            for unit in translation.get("units") or []:
                _count(counter, unit, outcomes.get(str(unit.get("id"))), keep, policy)
    return {
        "version": COVERAGE_VERSION,
        "policy": policy.to_dict(),
        "total": _summary(totals.get("*", Counter())),
        "chapters": {k: _summary(v) for k, v in sorted(totals.items()) if k != "*"},
        "visual_integrity": {
            **dict(integrity),
            "pages_check_rate": _pct(integrity["pages_check_ok"], integrity["pages_rendered"]),
        },
        "ocr_coverage": None,
        "ocr_coverage_note": "exige referência anotada (texto real por página); não estimada",
    }


def _count(c: Counter[str], unit: dict[str, Any], outcome: dict[str, Any] | None,
           keep: list[str], policy: PreservationPolicy) -> None:  # fmt: skip
    c["units"] += 1
    cls, origin = _class_of(unit, keep)
    c[f"class:{cls}"] += 1
    c[f"class_origin:{origin}"] += 1
    if outcome is None:
        c["not_rendered"] += 1
        return
    state = str(outcome.get("state"))
    reasons = [str(r) for r in outcome.get("reasons") or []] or ["sem_motivo"]
    # métrica histórica do 004-B: excluía origem suspeita e idêntica do denominador
    if state not in _DRAWN and reasons[0].startswith(("ocr_suspect", "identical_to_source")):
        c["legacy_excluded"] += 1
    if cls in NOT_TEXT and state not in _DRAWN:
        c["not_text"] += 1
        return
    kind = _intentional(unit, outcome, cls, policy)
    if kind is not None:
        c["intentional"] += 1
        c[f"intentional:{kind}"] += 1
        return
    c["translatable"] += 1
    sfx = cls in SFX_CLASSES
    c["sfx_translatable"] += 1 if sfx else 0
    translated = str(unit.get("final_translation") or unit.get("styled_translation") or "").strip()
    source = str(unit.get("source_text_corrected") or unit.get("source_text") or "").strip()
    if translated and unit.get("status") != "failed" and translated.casefold() != source.casefold():
        c["linguistic_done"] += 1
        c["sfx_linguistic_done"] += 1 if sfx else 0
    if outcome.get("complement"):
        # 004-D §26: complemento ao lado do original não é substituição integral.
        c["complementary"] += 1
        c["failure:complementary_translation"] += 1
        c[f"failure_class:{cls}"] += 1
        return
    if state in _DRAWN:
        c["drawn"] += 1
        c["sfx_drawn"] += 1 if sfx else 0
        status = unit.get("status")
        if status in _MANUAL or unit.get("origin") == "manual":
            c["drawn:approved"] += 1
        elif outcome.get("needs_review") or unit.get("needs_review"):
            c["drawn:preview"] += 1
        else:
            c["drawn:automatic"] += 1
        if not unit.get("needs_review"):
            c["drawn_without_alert"] += 1
        return
    c[f"failure:{_reason_key(reasons[0])}"] += 1
    c[f"failure_class:{cls}"] += 1


def _summary(c: Counter[str]) -> dict[str, Any]:
    n = c["units"]
    drawn, t = c["drawn"], c["translatable"]
    legacy_den = n - c["legacy_excluded"]
    return {
        "units": n,
        "drawn": drawn,
        "translatable": t,
        "not_text": c["not_text"],
        "intentional_preservation": c["intentional"],
        "complementary_translations": c["complementary"],
        "historical_total_coverage": _pct(drawn, n),
        "legacy_translatable_coverage_004b": _pct(drawn, legacy_den),
        "translatable_visual_coverage": _pct(drawn, t),
        "sfx_translatable": c["sfx_translatable"],
        "sfx_drawn": c["sfx_drawn"],
        "translatable_visual_coverage_without_sfx": _pct(
            drawn - c["sfx_drawn"], t - c["sfx_translatable"]
        ),
        "linguistic_coverage": _pct(c["linguistic_done"], t),
        "linguistic_coverage_without_sfx": _pct(
            c["linguistic_done"] - c["sfx_linguistic_done"], t - c["sfx_translatable"]
        ),
        "completion_rate": _pct(drawn + c["intentional"], n - c["not_text"] - c["not_rendered"]),
        "failure_rate": _pct(t - drawn, t),
        "false_positive_rate": _pct(c["not_text"], n),
        "drawn_without_automatic_alert": _pct(c["drawn_without_alert"], drawn),
        "drawn_by_review_state": _prefixed(c, "drawn:"),
        "failures": _prefixed(c, "failure:"),
        "failures_by_class": _prefixed(c, "failure_class:"),
        "intentional_by_kind": _prefixed(c, "intentional:"),
        "classes": _prefixed(c, "class:"),
        "class_origin": _prefixed(c, "class_origin:"),
        "not_rendered": c["not_rendered"],
    }


def _prefixed(c: Counter[str], prefix: str) -> dict[str, int]:
    found = {k[len(prefix) :]: v for k, v in c.items() if k.startswith(prefix)}
    return dict(sorted(found.items(), key=lambda kv: (-kv[1], kv[0])))
