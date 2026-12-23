"""Núcleo da tradução: unidades → tradução bruta → estilo → validação.

Sem E/S: recebe unidades já validadas (``analysis_input``) e devolve
``UnitResult``. Orquestração de arquivos, projetos e retomada ficam em
``pipeline`` e ``project``.

Garantias:

* Tradução aprovada (``status == approved``) nunca é refeita nem alterada.
* Idioma indeterminado não é "adivinhado": a unidade fica ``needs_review`` sem
  tradução.
* Provedor simulado (``is_mock``) marca tudo para revisão.
* Falha do provedor numa unidade não derruba as demais (isolamento por unidade).
* Texto idêntico à origem, vazio ou desproporcional é sinalizado para revisão,
  porque "o provedor devolveu texto" não significa "a tradução está correta".
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from mcp_translate_img.config import StyleProfile
from mcp_translate_img.errors import LanguagePairUnavailableError, TranslationUnavailableError
from mcp_translate_img.models import UNDETERMINED_LANGUAGE, normalize_language_tag
from mcp_translate_img.translation.analysis_input import SourceUnit
from mcp_translate_img.translation.base import TranslationProvider
from mcp_translate_img.translation.casing import names_from_mixed_case, sentence_case
from mcp_translate_img.translation.checks import check_translation
from mcp_translate_img.translation.classify import (
    PreservationPolicy,
    TextClass,
    classify,
    preservation_for,
)
from mcp_translate_img.translation.glossary import Glossary, Protected
from mcp_translate_img.translation.llm import ContextItem, PageContext
from mcp_translate_img.translation.reliability import INFO, MESSAGES, SUSPECT, source_alerts
from mcp_translate_img.translation.sfx import SFX_CLASSES, SFX_VERSION, SfxGlossary, adapt_sfx
from mcp_translate_img.translation.style import apply_style

logger = logging.getLogger(__name__)

UNIT_STATUSES = (
    "translated",  # tradução automática pronta (pode ter needs_review)
    "needs_review",  # exige atenção humana antes de usar
    "failed",  # erro do provedor
    "skipped",  # sem texto
    "reviewed",  # corrigida manualmente, ainda não aprovada
    "approved",  # aprovada: nunca sobrescrita sem autorização explícita
)
ORIGINS = ("machine", "memory", "manual", "sfx_glossary", "none")
MAX_LENGTH_RATIO = 4.0


@dataclass(frozen=True, slots=True)
class UnitOverride:
    """Correções manuais de uma unidade (vindas de ``review``)."""

    source_text: str | None = None
    source_language: str | None = None
    final_translation: str | None = None
    approved: bool = False
    needs_review: bool = False
    note: str = ""
    retranslate: bool = False  # nova tradução automática pedida: memória só como sugestão
    #: Tradução revisada obsoleta ou aprovação invalidada (004-B §6.1): motivo de revisão.
    stale: str = ""
    #: Classe do texto corrigida à mão (004-C §5) e decisão de preservar (§6).
    text_class: str | None = None
    preserve: bool | None = None
    #: 004-D §17 (L65): motor pedido para esta unidade (``fast`` ou ``contextual``).
    engine: str | None = None


@dataclass(frozen=True, slots=True)
class PreviousMachine:
    """Tradução automática anterior de uma unidade (004-A §2).

    Só é aproveitada se o texto efetivo de origem e o idioma forem os mesmos, e
    se o chamador garantir o mesmo provedor, as mesmas rotas e o mesmo destino.
    Assim, editar uma unidade não exige o motor de tradução, e a tradução
    automática fica guardada à parte da revisada.
    """

    source_text: str
    source_language: str
    raw_translation: str
    styled_translation: str | None = None


@dataclass(frozen=True, slots=True)
class MemoryHit:
    translation: str
    status: str  # approved | reviewed
    entry_id: str
    reusable: bool  # False quando há conflito de contexto (só sugestão)
    alternatives: tuple[str, ...] = ()


class MemoryLookup(Protocol):
    def lookup(
        self, source_text: str, source: str, target: str, context: tuple[str, str]
    ) -> MemoryHit | None: ...


@dataclass(frozen=True, slots=True)
class TranslationSettings:
    target_language: str
    source_language: str | None = None  # None: usa o idioma detectado por unidade
    style: StyleProfile | None = None
    glossary: Glossary = field(default_factory=Glossary)
    min_language_confidence: float = 0.0
    #: Normaliza texto em caixa alta antes do tradutor (004-B). Desligável.
    normalize_case: bool = True
    #: Política de preservação intencional (004-C §6).
    preservation: PreservationPolicy = field(default_factory=PreservationPolicy)
    #: 004-D §24: glossário de efeitos sonoros do idioma de destino (None: desligado).
    sfx: SfxGlossary | None = None
    #: 004-D §6-§10: registros de ``ocr-verification.json`` por unidade (opcional).
    ocr_verification: Mapping[str, Mapping[str, Any]] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "target_language", normalize_language_tag(self.target_language))
        if self.source_language is not None:
            object.__setattr__(
                self, "source_language", normalize_language_tag(self.source_language)
            )

    def describe(self) -> dict[str, Any]:
        return {
            "target_language": self.target_language,
            "source_language": self.source_language,
            "style": None if self.style is None else self.style.id,
            "style_locale": None if self.style is None else self.style.locale,
            "glossary": self.glossary.to_dict(),
            "min_language_confidence": self.min_language_confidence,
            "normalize_case": self.normalize_case,
            "preservation": self.preservation.to_dict(),
            "sfx": None if self.sfx is None else {
                "target": self.sfx.target, "entries": len(self.sfx.entries),
                "version": SFX_VERSION,
            },
            **({"ocr_verification": len(self.ocr_verification)}
               if self.ocr_verification else {}),
        }  # fmt: skip


@dataclass(frozen=True, slots=True)
class UnitResult:
    unit: SourceUnit
    source_language: str
    target_language: str
    source_text: str
    source_text_corrected: str | None = None
    raw_translation: str | None = None
    styled_translation: str | None = None
    final_translation: str | None = None
    status: str = "needs_review"
    origin: str = "none"
    route: tuple[str, ...] = ()
    applied_rules: tuple[str, ...] = ()
    not_applied_rules: tuple[str, ...] = ()
    glossary_terms: tuple[dict[str, str], ...] = ()
    glossary_violations: tuple[dict[str, Any], ...] = ()
    memory: dict[str, Any] | None = None
    warnings: tuple[str, ...] = ()
    review_reasons: tuple[str, ...] = ()
    note: str = ""
    #: Problemas de geometria (correção estrutural inválida, retângulo fora da página).
    geometry_issues: tuple[str, ...] = ()
    #: Achados das verificações linguísticas conservadoras (``checks.py``).
    checks: tuple[dict[str, str], ...] = ()
    #: Sinais de que o texto de origem pode ser arte lida pelo OCR (``reliability.py``).
    source_alerts: tuple[str, ...] = ()
    #: Outras traduções automáticas consideradas (motor híbrido, 004-B §9). Nunca
    #: substituem uma tradução revisada ou aprovada.
    alternatives: tuple[dict[str, Any], ...] = ()
    #: Classe do texto (004-C §5) e preservação intencional válida (§6).
    classification: dict[str, Any] | None = None
    preservation: dict[str, Any] | None = None
    #: 004-D §24: adaptação do efeito sonoro pelo glossário (original, leitura,
    #: adaptação, alternativas, tipo de som).
    sfx: dict[str, Any] | None = None
    #: 004-D: verificação do OCR por motores independentes que afetou a unidade.
    ocr_verification: dict[str, Any] | None = None

    @property
    def source_suspect(self) -> bool:
        return bool(SUSPECT & set(self.source_alerts))

    @property
    def geometry_valid(self) -> bool:
        return not self.geometry_issues

    @property
    def render_ready(self) -> bool:
        """Pronta para a Fase 4: texto final, sem pendências e com geometria válida."""
        return (
            self.geometry_valid
            and not self.needs_review
            and self.status in ("translated", "reviewed", "approved")
            and bool(self.text)
        )

    def with_review(self, *reasons: str, geometry: Sequence[str] = ()) -> UnitResult:
        """Acrescenta motivos de revisão (e problemas de geometria) a um resultado pronto."""
        status = "needs_review" if self.status == "translated" else self.status
        return replace(
            self,
            status=status,
            review_reasons=tuple(dict.fromkeys((*self.review_reasons, *reasons))),
            geometry_issues=tuple(dict.fromkeys((*self.geometry_issues, *geometry))),
        )

    @property
    def needs_review(self) -> bool:
        return bool(self.review_reasons) or self.status in ("needs_review", "failed")

    @property
    def text(self) -> str | None:
        """Texto a exportar: final (manual) > estilizado > bruto."""
        return self.final_translation or self.styled_translation or self.raw_translation

    def to_dict(self) -> dict[str, Any]:
        u = self.unit
        return {
            "id": u.id,
            "page_id": u.page_id,
            "chapter_id": u.chapter_id,
            "group_id": u.group_id,
            "region_ids": list(u.region_ids),
            "source_group_ids": list(u.source_group_ids or (u.group_id,)),
            "bbox": dict(u.bbox),
            "regions": [r.to_dict() for r in u.regions],
            "reading_order": u.reading_order,
            "orientation": u.orientation,
            "region_type": _single(u.region_types, "unknown"),
            "emotion": _single(u.emotions, "none"),
            "source_language": self.source_language,
            "language_confidence": u.language_confidence,
            "language_source": u.language_source,
            "target_language": self.target_language,
            "source_text": self.source_text,
            "source_text_corrected": self.source_text_corrected,
            "raw_translation": self.raw_translation,
            "styled_translation": self.styled_translation,
            "final_translation": self.final_translation,
            "status": self.status,
            "origin": self.origin,
            "needs_review": self.needs_review,
            "review_reasons": list(self.review_reasons),
            "route": list(self.route),
            "applied_rules": list(self.applied_rules),
            "not_applied_rules": list(self.not_applied_rules),
            "glossary_terms": [dict(t) for t in self.glossary_terms],
            "glossary_violations": [dict(v) for v in self.glossary_violations],
            "memory": self.memory,
            "warnings": list(self.warnings),
            "note": self.note,
            "geometry_valid": self.geometry_valid,
            "geometry_issues": list(self.geometry_issues),
            "linguistic_checks": [dict(c) for c in self.checks],
            "source_alerts": list(self.source_alerts),
            "source_suspect": self.source_suspect,
            "render_ready": self.render_ready,
            "alternatives": [dict(a) for a in self.alternatives],
            "classification": self.classification,
            "preservation": self.preservation,
            **({"sfx": self.sfx} if self.sfx is not None else {}),
            **({"ocr_verification": self.ocr_verification}
               if self.ocr_verification is not None else {}),
        }  # fmt: skip


def _single(values: tuple[str, ...], default: str) -> str:
    """Tipo/emoção só é afirmado quando todas as regiões concordam; senão, desconhecido."""
    return values[0] if len(values) == 1 else default


@dataclass
class _Work:
    result: UnitResult
    protected: Protected | None = None
    machine_input: str | None = None  # texto enviado ao tradutor (caixa normalizada)
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _initial(
    unit: SourceUnit, settings: TranslationSettings, override: UnitOverride | None
) -> _Work:
    corrected = override.source_text if override and override.source_text else None
    reasons: list[str] = []
    language = settings.source_language or unit.language
    if override and override.source_language:
        language = normalize_language_tag(override.source_language)
    elif (
        settings.source_language is None
        and unit.language_confidence is not None
        and unit.language_confidence < settings.min_language_confidence
    ):
        reasons.append(f"confiança do idioma baixa ({unit.language_confidence:.2f})")
    result = UnitResult(
        unit=unit,
        source_language=language,
        target_language=settings.target_language,
        source_text=unit.text,
        source_text_corrected=corrected,
        note=override.note if override else "",
    )
    if override and override.needs_review:
        reasons.append("marcada para revisão manualmente")
    if override and override.stale:
        reasons.append(override.stale)
    if corrected is None:  # texto corrigido por uma pessoa dispensa os sinais do OCR
        alerts = source_alerts(unit.text, unit.regions, unit.page_width, language)
        record = (settings.ocr_verification or {}).get(unit.id)
        verification = _verification(unit.text, alerts, record) if record else None
        if verification is not None:
            alerts = verification.pop("alerts")
            if verification.get("suggestion"):
                reasons.append(
                    "OCR: motores independentes confirmam outra leitura "
                    f"({verification['suggestion']!r}); corrija o texto de origem se for o caso"
                )
        result = replace(result, source_alerts=tuple(alerts), ocr_verification=verification)
        reasons.extend(f"OCR: {MESSAGES[a]}" for a in alerts if a not in INFO)
    effective = corrected if corrected is not None else unit.text
    if override and override.text_class:
        text_class = TextClass(override.text_class, 1.0, ("corrigida à mão",), "manual")
    else:
        keep = [e.source for e in settings.glossary.entries if e.keep]
        text_class = classify(effective, result.source_alerts, language, keep)
    preserved = preservation_for(
        text_class, settings.preservation, override.preserve if override else None
    )
    result = replace(
        result,
        classification=text_class.to_dict(),
        preservation=preserved.to_dict() if preserved else None,
    )
    work = _Work(result, reasons=reasons)
    work.warnings.extend(f"OCR: {MESSAGES[a]}" for a in result.source_alerts if a in INFO)
    if unit.language_source == "page" and not settings.source_language:
        work.warnings.append(f"idioma herdado da página ({unit.language}): frase curta")
    return work


def _finish(work: _Work, **changes: Any) -> UnitResult:
    reasons = tuple(dict.fromkeys(work.reasons))
    status = changes.pop("status", work.result.status)
    if status == "translated" and reasons:
        status = "needs_review"
    return replace(
        work.result,
        status=status,
        review_reasons=reasons,
        warnings=tuple(dict.fromkeys(work.warnings)),
        **changes,
    )


def _verification(text: str, alerts: list[str], record: Mapping[str, Any]) -> dict[str, Any] | None:
    """O que a verificação de OCR muda nesta unidade (``ocr/verify.py``).

    Só um registro do **mesmo** texto conta. ``confirmed`` com o mesmo texto tira a
    suspeita (entra ``ocr_verified``, que mantém a revisão). ``confirmed`` com outro
    texto vira sugestão: nada é trocado sem uma pessoa.
    """
    from mcp_translate_img.ocr.verify import text_digest

    if record.get("source_digest") != text_digest(text):
        return None
    info: dict[str, Any] = {
        "state": record.get("state"),
        "supported_by": list(record.get("supported_by") or []),
        "alerts": list(alerts),
    }
    if record.get("state") != "confirmed" or not isinstance(record.get("text"), str):
        return info
    if record.get("same_as_source"):
        lifted = [a for a in alerts if a in SUSPECT]
        info["alerts"] = [a for a in alerts if a not in SUSPECT] + ["ocr_verified"]
        info["lifted"] = lifted
    else:
        info["suggestion"] = record["text"]
    return info


def _effective_text(work: _Work) -> str:
    r = work.result
    return r.source_text_corrected if r.source_text_corrected is not None else r.source_text


SFX_EQUIVALENT_REASON = "efeito sonoro com forma já usada no destino (glossário de SFX)"


def _sfx_result(
    work: _Work, text: str, settings: TranslationSettings, override: UnitOverride | None
) -> UnitResult | None:
    """004-D §24: efeito sonoro adaptado pelo glossário (só leitura não suspeita).

    Origem suspeita não passa: a adaptação de uma leitura errada pareceria certa.
    Forma equivalente no destino (GRRR, CRASH) vira preservação intencional por
    política: conta como concluída, nunca como traduzida, e o original fica.
    """
    if settings.sfx is None or work.result.source_suspect:
        return None
    if override is not None and override.retranslate:
        return None
    cls = (work.result.classification or {}).get("class")
    if cls not in SFX_CLASSES:
        return None
    adapted = adapt_sfx(text, work.result.source_language, settings.sfx)
    if adapted is None:
        return None
    work.result = replace(work.result, sfx=adapted.to_dict())
    if adapted.equivalent:
        user = override.preserve if override is not None else None
        if user is False:  # pessoa pediu para não preservar: segue o caminho normal
            return None
        preservation = work.result.preservation or {
            "kind": "policy", "reason": SFX_EQUIVALENT_REASON,
        }  # fmt: skip
        return _finish(
            work, styled_translation=adapted.adaptation, status="translated",
            origin="sfx_glossary", preservation=preservation,
        )  # fmt: skip
    work.warnings.append(f"efeito sonoro adaptado pelo glossário de SFX ({adapted.entry})")
    if adapted.needs_review:
        work.reasons.append("efeito sonoro mimético (ação, não som): confira a adaptação")
    return _finish(
        work, styled_translation=adapted.adaptation, status="translated", origin="sfx_glossary"
    )


def translate_units(
    units: Sequence[SourceUnit],
    provider: TranslationProvider,
    settings: TranslationSettings,
    *,
    overrides: Mapping[str, UnitOverride] | None = None,
    memory: MemoryLookup | None = None,
    previous: Mapping[str, PreviousMachine] | None = None,
    context: PageContext | None = None,
    reviser: TranslationProvider | Sequence[TranslationProvider] | None = None,
) -> list[UnitResult]:
    """Traduz unidades na ordem recebida. Nunca lança por falha de uma unidade isolada.

    ``context``: contexto limitado (página anterior, glossário, aprovadas) para
    provedores contextuais. ``reviser``: motor contextual que dá uma segunda
    opinião só às unidades com problemas detectados (estratégia híbrida). Uma
    sequência é a **cascata** (004-D §12): cada motor só recebe as unidades que
    ainda têm problema depois do anterior.
    """
    overrides = overrides or {}
    previous = previous or {}
    if provider.is_remote:
        raise TranslationUnavailableError(
            f"provedor {provider.name!r} é remoto; não permitido sem opt-in explícito"
        )
    results: dict[str, UnitResult] = {}
    pending: dict[tuple[str, str], list[_Work]] = {}
    ordered = sorted(units, key=lambda u: (u.page_id, u.reading_order, u.group_id))
    texts = [u.text for u in ordered]
    # Grafia conhecida para restaurar após normalizar a caixa: glossário e nomes
    # vistos em frases de caixa mista do mesmo lote (004-B).
    known_spellings = names_from_mixed_case(texts) | {
        e.source for e in settings.glossary.entries if e.source.strip()
    }

    for index, unit in enumerate(ordered):
        override = overrides.get(unit.id)
        work = _initial(unit, settings, override)
        text = _effective_text(work)

        before = previous.get(unit.id)
        if before is not None and (
            before.source_text != text or before.source_language != work.result.source_language
        ):
            before = None
        if override and override.final_translation is not None:
            status = "approved" if override.approved else "reviewed"
            found: tuple[dict[str, str], ...] = ()
            if not override.approved:
                found = _soft_checks(work, text, override.final_translation, settings)
            results[unit.id] = _finish(
                work,
                final_translation=override.final_translation,
                # A tradução automática (se havia) fica guardada à parte da revisada.
                raw_translation=before.raw_translation if before else None,
                styled_translation=before.styled_translation if before else None,
                status=status,
                origin="manual",
                checks=found,
            )
            continue
        if not text.strip():
            results[unit.id] = _finish(work, status="skipped")
            continue
        sfx = _sfx_result(work, text, settings, override)
        if sfx is not None:
            results[unit.id] = sfx
            continue
        source = work.result.source_language
        if source == UNDETERMINED_LANGUAGE:
            work.reasons.append("idioma de origem indeterminado; informe --from ou corrija")
            results[unit.id] = _finish(work, status="needs_review")
            continue
        if source == settings.target_language:
            work.reasons.append("texto já está no idioma de destino")
            results[unit.id] = _finish(work, status="needs_review")
            continue
        try:
            route = tuple(provider.route(source, settings.target_language))
        except LanguagePairUnavailableError as exc:
            work.reasons.append(f"par indisponível: {exc}")
            results[unit.id] = _finish(work, status="failed")
            continue
        work.result = replace(work.result, route=route)

        if memory is not None:
            neighbours = (
                texts[index - 1] if index > 0 else "",
                texts[index + 1] if index + 1 < len(texts) else "",
            )
            hit = memory.lookup(text, source, settings.target_language, neighbours)
            if hit is not None:
                memo = {
                    "entry_id": hit.entry_id,
                    "status": hit.status,
                    "suggestion": hit.translation,
                    "reused": hit.reusable,
                    "alternatives": list(hit.alternatives),
                }
                retranslate = override is not None and override.retranslate
                if hit.reusable and not retranslate:
                    results[unit.id] = _finish(
                        work,
                        styled_translation=hit.translation,
                        status="translated",
                        origin="memory",
                        memory=memo,
                        checks=_soft_checks(work, text, hit.translation, settings),
                    )
                    continue
                work.warnings.append(
                    "retradução pedida: memória usada só como sugestão"
                    if retranslate
                    else "memória com traduções divergentes: usada só como sugestão"
                )
                work.result = replace(work.result, memory=memo)

        if before is not None and not (override is not None and override.retranslate):
            work.warnings.append("tradução automática anterior reaproveitada (mesma origem)")
            results[unit.id] = _post_process(work, before.raw_translation, provider, settings)
            continue
        machine_text = text
        if settings.normalize_case:
            machine_text, normalized = sentence_case(text, source, known_terms=known_spellings)
            if normalized:
                work.machine_input = machine_text
                work.warnings.append("caixa alta normalizada só na entrada do tradutor")
        glossary = settings.glossary.for_pair(source, settings.target_language)
        if glossary.entries and not getattr(provider, "contextual", False):
            # O motor contextual recebe o glossário no pedido, sem marcadores.
            work.protected = glossary.protect(machine_text)
        pending.setdefault((source, settings.target_language), []).append(work)

    for (source, target), batch in pending.items():
        _translate_batch(batch, provider, settings, source, target, results, context)

    chain = [] if reviser is None else ([reviser] if not isinstance(reviser, Sequence)
                                         else list(reviser))  # fmt: skip
    for stage, engine in enumerate(chain, start=1):
        _second_opinion(ordered, results, engine, settings, overrides, context,
                        stage=stage if len(chain) > 1 else None)  # fmt: skip
    if not chain and not getattr(provider, "contextual", False):
        for unit in ordered:
            override = overrides.get(unit.id)
            if override is not None and override.engine == "contextual":
                results[unit.id] = results[unit.id].with_review(
                    "motor contextual pedido para a unidade, mas o projeto não tem modelo "
                    "local configurado (use --contextual hybrid ou cascade)"
                )
    return [results[u.id] for u in ordered]


def engine_label(provider: TranslationProvider) -> str:
    """Nome do motor nos registros de decisão (com o modelo, quando houver)."""
    name = str(getattr(provider, "name", "contextual"))
    key = getattr(provider, "key", None)
    return f"{name}:{key}" if isinstance(key, str) and key else name


def _run_provider(
    provider: TranslationProvider, texts: list[str], source: str, target: str
) -> list[str | Exception]:
    """Traduz em lote; se o lote falhar, tenta unidade por unidade (isolamento)."""
    try:
        out = provider.translate_texts(texts, source, target)
        if len(out) != len(texts):
            raise RuntimeError("provedor devolveu quantidade diferente de textos")
        return list(out)
    except (TranslationUnavailableError, LanguagePairUnavailableError):
        raise
    except Exception:
        logger.warning("lote falhou; tentando unidade por unidade", exc_info=True)
    single: list[str | Exception] = []
    for text in texts:
        try:
            single.append(provider.translate_texts([text], source, target)[0])
        except Exception as exc:
            single.append(exc)
    return single


def _run_contextual(
    provider: TranslationProvider,
    batch: list[_Work],
    inputs: list[str],
    source: str,
    target: str,
    context: PageContext | None,
) -> list[str | Exception]:
    """Uma chamada com a página inteira; unidade sem resposta válida vira falha isolada."""
    items = [ContextItem(w.result.unit.id, text) for w, text in zip(batch, inputs, strict=True)]
    ctx = context or PageContext()
    translate = getattr(provider, "translate_in_context", None)
    if translate is None:
        return list(_run_provider(provider, inputs, source, target))
    try:
        found = translate(items, ctx, source, target)
    except (TranslationUnavailableError, LanguagePairUnavailableError):
        raise
    except Exception as exc:
        logger.warning("motor contextual falhou na página", exc_info=True)
        return [exc for _ in items]
    return [
        found[i.id] if i.id in found else RuntimeError("motor contextual sem resposta válida")
        for i in items
    ]


#: Achados que justificam a segunda opinião do motor contextual (estratégia híbrida).
REVISABLE_CHECKS = frozenset(
    {
        "residual_language",
        "possible_omission",
        "possible_negation_loss",
        "possible_person_shift",
        "possible_repetition",
        "possible_fragment",
        "possible_addition",
        "possible_incomplete",
        "possible_garbage",
        "possible_number_loss",
        "possible_name_loss",
        "possible_question_loss",
        "possible_untranslated",
    }
)


def routing_reasons(result: UnitResult) -> list[str]:
    """Por que a unidade vai ao motor contextual (004-C §15); vazio = não vai.

    Só tradução automática (não revisada) de origem confiável; motivos: achados
    linguísticos conservadores, tradução idêntica ao original e termo de glossário
    ausente ou alterado. Unidades sem problema detectado nunca são encaminhadas.
    """
    if result.origin != "machine" or result.source_suspect:
        return []
    if result.status not in ("translated", "needs_review"):
        return []
    reasons = sorted({str(c.get("code")) for c in result.checks} & REVISABLE_CHECKS)
    if "tradução idêntica ao original" in result.review_reasons:
        reasons.append("identical_to_source")
    if any(v.get("blocking") for v in result.glossary_violations):
        reasons.append("glossary_violation")
    return reasons


def _routed(result: UnitResult, override: UnitOverride | None, *, first: bool) -> list[str]:
    """Motivos de encaminhamento com a escolha de motor da pessoa (004-D §17, L65).

    ``fast``: a unidade nunca vai ao modelo. ``contextual``: vai ao primeiro motor de
    revisão mesmo sem problema detectado (origem suspeita e texto revisado, não).
    """
    engine = override.engine if override is not None else None
    if engine == "fast":
        return []
    reasons = routing_reasons(result)
    if (
        engine == "contextual"
        and first
        and result.origin == "machine"
        and not (result.source_suspect or result.status not in ("translated", "needs_review"))
    ):
        reasons.append("user_requested")
    return reasons


def needs_second_opinion(result: UnitResult) -> bool:
    """Tradução automática (não revisada) com problema linguístico detectado."""
    return bool(routing_reasons(result))


def _problem_codes(result: UnitResult) -> set[str]:
    """Problemas comparáveis entre os dois motores (códigos estáveis)."""
    codes = {str(c.get("code")) for c in result.checks if c.get("severity") != "aviso"}
    codes |= {str(c.get("code")) for c in result.checks} & REVISABLE_CHECKS
    if "tradução idêntica ao original" in result.review_reasons:
        codes.add("identical_to_source")
    if any(v.get("blocking") for v in result.glossary_violations):
        codes.add("glossary_violation")
    if result.status == "failed" or not result.text:
        codes.add("failed")
    return codes


def decide_second_opinion(
    current: UnitResult, alternative: UnitResult, routed: Sequence[str]
) -> dict[str, Any]:
    """Decide entre a tradução rápida e a contextual (004-C §15).

    Ter menos alertas **não basta**. A contextual só é adotada se resolver pelo
    menos um dos problemas que motivaram o encaminhamento e não introduzir
    nenhum problema novo; em qualquer caso a unidade continua pendente de
    revisão humana (é tradução automática, regra 21).
    """
    before = _problem_codes(current)
    after = _problem_codes(alternative)
    resolved = sorted(set(routed) & before - after)
    introduced = sorted(after - before)
    if alternative.status == "failed" or not alternative.text:
        adopt, reason = False, "contextual_failed"
    elif introduced:
        adopt, reason = False, "introduces_problems"
    elif "user_requested" in routed:
        # 004-D §17 (L65): uma pessoa pediu o motor contextual para esta unidade.
        adopt, reason = True, "user_requested"
    elif not resolved:
        adopt, reason = False, "no_routed_problem_resolved"
    else:
        adopt, reason = True, "resolves_routed_problem"
    same = (current.text or "").strip().casefold() == (alternative.text or "").strip().casefold()
    return {
        "routed": list(routed),
        "resolved": resolved,
        "introduced": introduced,
        "adopted": adopt,
        "reason": reason,
        "divergent": not same,
    }


def _second_opinion(
    ordered: Sequence[SourceUnit],
    results: dict[str, UnitResult],
    reviser: TranslationProvider,
    settings: TranslationSettings,
    overrides: Mapping[str, UnitOverride],
    context: PageContext | None,
    *,
    stage: int | None = None,
) -> None:
    """Estratégia híbrida (004-B §9, 004-C §15): o motor contextual revisa só as
    unidades sinalizadas. A decisão segue ``decide_second_opinion``; a tradução
    não adotada fica em ``alternatives`` e a divergência entre os motores é
    registrada. Revisadas e aprovadas nunca são tocadas."""
    routed = {u.id: _routed(results[u.id], overrides.get(u.id), first=stage in (None, 1))
              for u in ordered}  # fmt: skip
    flagged = [u for u in ordered if routed[u.id]]
    if not flagged:
        return
    flagged_ids = {u.id for u in flagged}
    base = context or PageContext()
    first = min(u.reading_order for u in flagged)
    before = base.before + tuple(
        (results[u.id].source_text, results[u.id].text or "")
        for u in ordered
        if u.id not in flagged_ids and u.reading_order < first and results[u.id].text
    )
    after = tuple(
        results[u.id].source_text
        for u in ordered
        if u.id not in flagged_ids and u.reading_order > first
    )
    ctx = replace(base, before=before[-12:], after=after[:6])
    by_lang: dict[str, list[SourceUnit]] = {}
    for unit in flagged:
        by_lang.setdefault(results[unit.id].source_language, []).append(unit)
    engine_name = engine_label(reviser)
    staged = {"stage": stage} if stage is not None else {}
    for source, units in by_lang.items():
        works = []
        for unit in units:
            work = _initial(unit, settings, overrides.get(unit.id))
            text = _effective_text(work)
            if settings.normalize_case:
                machine, changed = sentence_case(text, source)
                work.machine_input = machine if changed else None
            work.result = replace(work.result, route=(source, settings.target_language))
            works.append(work)
        inputs = [w.machine_input or _effective_text(w) for w in works]
        outputs = _run_contextual(reviser, works, inputs, source, settings.target_language, ctx)
        for work, out in zip(works, outputs, strict=True):
            uid = work.result.unit.id
            current = results[uid]
            if isinstance(out, Exception):
                note = f"segunda opinião indisponível: {out}"
                record = {"engine": engine_name, **staged, "routed": routed[uid],
                          "adopted": False, "reason": "contextual_unavailable"}  # fmt: skip
                results[uid] = replace(current, warnings=(*current.warnings, note),
                                       alternatives=(*current.alternatives, record))  # fmt: skip
                continue
            alt = _post_process(work, out, reviser, settings)
            decision = decide_second_opinion(current, alt, routed[uid])
            if decision["adopted"]:
                # Quem produziu o texto atual: o último motor que substituiu outro.
                previous_engine = next(
                    (a["replaced_by"] for a in reversed(current.alternatives)
                     if a.get("replaced_by")), None,
                )  # fmt: skip
                record = {
                    "engine": previous_engine or "motor rápido",
                    **staged,
                    "text": current.styled_translation,
                    "checks": [c.get("code") for c in current.checks],
                    **decision,
                    "adopted": False,
                }
                note = (
                    f"tradução do motor contextual ({engine_name}) adotada: resolve "
                    + ", ".join(decision["resolved"])
                )
                adopted = replace(
                    alt,
                    alternatives=(*current.alternatives, {**record, "replaced_by": engine_name}),
                    warnings=(*alt.warnings, note),
                )
                results[uid] = adopted.with_review("tradução contextual adotada: revisar")
            else:
                record = {
                    "engine": engine_name,
                    **staged,
                    "text": alt.styled_translation,
                    "checks": [c.get("code") for c in alt.checks],
                    **decision,
                }
                results[uid] = replace(current, alternatives=(*current.alternatives, record))


def _translate_batch(
    batch: list[_Work],
    provider: TranslationProvider,
    settings: TranslationSettings,
    source: str,
    target: str,
    results: dict[str, UnitResult],
    context: PageContext | None = None,
) -> None:
    inputs = [
        w.protected.text if w.protected else (w.machine_input or _effective_text(w)) for w in batch
    ]
    if getattr(provider, "contextual", False):
        outputs = _run_contextual(provider, batch, inputs, source, target, context)
    else:
        outputs = _run_provider(provider, inputs, source, target)
    retry: list[int] = []
    raws: list[str | None] = [None] * len(batch)
    for i, (work, out) in enumerate(zip(batch, outputs, strict=True)):
        if isinstance(out, Exception):
            work.reasons.append(f"falha do provedor: {type(out).__name__}: {out}")
            results[work.result.unit.id] = _finish(work, status="failed")
            continue
        text = out
        if work.protected and work.protected.placeholders:
            text, lost = Glossary.restore(out, work.protected, target)
            if lost:
                retry.append(i)
                work.warnings.append(
                    f"marcadores de glossário perdidos pelo modelo ({', '.join(lost)}); "
                    "retraduzida sem proteção"
                )
                continue
        raws[i] = text
    if retry:
        plain = [_effective_text(batch[i]) for i in retry]
        for i, out in zip(retry, _run_provider(provider, plain, source, target), strict=True):
            if isinstance(out, Exception):
                batch[i].reasons.append(f"falha do provedor: {type(out).__name__}: {out}")
                results[batch[i].result.unit.id] = _finish(batch[i], status="failed")
            else:
                raws[i] = out
    for work, raw in zip(batch, raws, strict=True):
        if raw is not None:
            results[work.result.unit.id] = _post_process(work, raw, provider, settings)


def _post_process(
    work: _Work, raw: str, provider: TranslationProvider, settings: TranslationSettings
) -> UnitResult:
    source_text = _effective_text(work)
    styled = apply_style(raw, source_text, settings.style)
    terms: list[dict[str, str]] = []
    violations: list[dict[str, Any]] = []
    glossary = settings.glossary.for_pair(work.result.source_language, settings.target_language)
    if glossary.entries:
        for match in glossary.find(source_text):
            term = {"term": match.text, "rendered": match.entry.rendered(match.text)}
            if not match.entry.verified:
                term["status"] = "sugestão não verificada"
            terms.append(term)
        found = glossary.validate(source_text, styled.text)
        violations = [v.to_dict() for v in found]
        blocking = [v.term for v in found if v.blocking]
        if blocking:
            work.reasons.append("termos do glossário ausentes ou alterados: " + ", ".join(blocking))
        for v in found:
            if v.kind == "fewer_occurrences":
                work.warnings.append(
                    f"termo {v.term!r}: {v.source_count} ocorrência(s) na origem e "
                    f"{v.target_count} no destino (confira se a omissão é legítima)"
                )
            elif v.kind == "unverified_missing":
                work.warnings.append(f"sugestão não verificada do glossário não usada: {v.term!r}")
    if provider.is_mock:
        work.reasons.append("provedor simulado (mock): não é tradução real")
    if not styled.text.strip():
        work.reasons.append("tradução vazia")
    elif styled.text.strip().casefold() == source_text.strip().casefold():
        work.reasons.append("tradução idêntica ao original")
    else:
        ratio = len(styled.text) / max(len(source_text), 1)
        if ratio > MAX_LENGTH_RATIO and len(styled.text) > 20:
            work.reasons.append(f"tradução {ratio:.1f}x mais longa que o original")
    if len(work.result.route) > 2:
        work.warnings.append(f"tradução via idioma intermediário: {' → '.join(work.result.route)}")
    findings = check_translation(
        source_text, styled.text, work.result.source_language, settings.target_language,
        known_terms=[t["term"] for t in terms],
    )  # fmt: skip
    for finding in findings:
        target = work.reasons if finding.blocking else work.warnings
        target.append(f"verificação linguística: {finding.message}")
    return _finish(
        work,
        raw_translation=raw,
        styled_translation=styled.text,
        status="translated",
        origin="machine",
        applied_rules=styled.applied,
        not_applied_rules=styled.not_applied,
        glossary_terms=tuple(terms),
        glossary_violations=tuple(violations),
        checks=tuple(f.to_dict() for f in findings),
    )


def _soft_checks(
    work: _Work, source_text: str, translation: str, settings: TranslationSettings
) -> tuple[dict[str, str], ...]:
    """Verificações em texto humano (revisado ou da memória): só avisos, sem bloquear."""
    findings = check_translation(
        source_text, translation, work.result.source_language, settings.target_language
    )
    for finding in findings:
        work.warnings.append(f"verificação linguística: {finding.message}")
    return tuple(f.to_dict() for f in findings)
