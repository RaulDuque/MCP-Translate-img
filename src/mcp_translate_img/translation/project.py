"""Projetos de tradução: obras inteiras, retomada e processamento incremental.

Estrutura da pasta de saída (os originais nunca são alterados)::

    <saída>/
      project.json                     manifesto versionado (sem caminhos absolutos)
      review.json                      correções manuais (opcional; nunca apagado)
      translation-memory.sqlite        memória local (opcional)
      pages/<caminho original>.analysis.json
      pages/<caminho original>.translation.json
      exports/<capítulo>/<página>.txt, capitulo.txt, capitulo.script.txt
      exports/review-report.md
      .mcp-translate-img.lock          trava contra execução concorrente
      .mcp-translate-img-local.json    dica local do caminho da entrada (não versionada)

Cada página tem um identificador estável derivado do seu caminho relativo e
chaves de validade:

* ``analysis_key``: SHA-256 da imagem + motor/modelos OCR + configurações;
* ``translation_key``: análise + provedor/modelos da rota + idiomas + perfil
  de estilo (conteúdo) + glossário (conteúdo) + correções manuais da página.

Na retomada, uma página só é reaproveitada se a chave atual for igual à
gravada **e** os arquivos passarem na verificação de integridade: esquema,
identificador e caminho da página, SHA-256 da imagem, digest da análise e
SHA-256 do ``translation.json`` gravado no manifesto. Arquivo ausente,
corrompido, adulterado ou incompatível é refeito; a existência do arquivo não
basta. Nada obsoleto é reutilizado em silêncio.

Concorrência: o manifesto, o ``review.json`` e a memória só são lidos **depois**
de adquirir a trava da pasta (``OutputLock``) e a pasta é revalidada com a
trava; toda escrita (execução, revisão, exportação) ocorre com a trava.
O ``dry_run`` não grava nem cria nada.

O manifesto é regravado (troca atômica) após cada página: uma interrupção
perde no máximo a página em andamento. Se uma nova tradução falhar, os
resultados anteriores íntegros são preservados (e as aprovações do
``review.json`` nunca são tocadas).
"""

from __future__ import annotations

import datetime as _dt
import fnmatch
import hashlib
import json
import logging
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

from mcp_translate_img.analysis import ANALYSIS_SCHEMA, SCHEMA_VERSION
from mcp_translate_img.config import AppConfig, StyleProfile, load_style
from mcp_translate_img.errors import (
    ConfigError,
    InputValidationError,
    OutputSafetyError,
    TranslateImgError,
    TranslationInputError,
)
from mcp_translate_img.ingestion.ingest import IngestedImage, ingest, natural_key
from mcp_translate_img.ingestion.paths import validate_relative_name
from mcp_translate_img.layout import GROUPING_METHOD
from mcp_translate_img.models import BoundingBox, OcrResult, TextRegion, normalize_language_tag
from mcp_translate_img.safe_output import (
    OutputLock,
    atomic_replace_file,
    path_kind,
    raise_if_blocked,
    recover,
    require_real_dir,
    sha256_of,
)
from mcp_translate_img.translation import export as exporter
from mcp_translate_img.translation.analysis_input import SourceUnit, parse_analysis
from mcp_translate_img.translation.base import TranslationProvider
from mcp_translate_img.translation.engine import (
    PreviousMachine,
    TranslationSettings,
    UnitOverride,
    translate_units,
)
from mcp_translate_img.translation.glossary import (
    Glossary,
    GlossaryLayer,
    load_glossary_file,
    merge_layers,
)
from mcp_translate_img.translation.llm import LlmContextProvider, LlmSettings, PageContext
from mcp_translate_img.translation.memory import TranslationMemory
from mcp_translate_img.translation.review import (
    REVIEW_FILE,
    ReviewFile,
    StructureResult,
    apply_structure,
    load_review,
    overrides_for,
)
from mcp_translate_img.validation import inspect_input, validate_output
from mcp_translate_img.workflow import default_mode

logger = logging.getLogger(__name__)

PROJECT_SCHEMA = "mcp-translate-img/project"
PROJECT_VERSION = "1.0"
TRANSLATION_SCHEMA = "mcp-translate-img/translation"
TRANSLATION_VERSION = "1.0"
ENGINE_VERSION = "phase4-c2"
#: Lógica que altera a ENTRADA do tradutor automático (proteção do glossário etc.).
MACHINE_INPUT_VERSION = "2"  # muda quando a lógica de tradução muda (invalida o cache)
PROJECT_FILE = "project.json"
LOCAL_FILE = ".mcp-translate-img-local.json"
MEMORY_FILE = "translation-memory.sqlite"
PAGE_STATES = (
    "pending",
    "analyzing",
    "analyzed",
    "translating",
    "translated",
    "needs_review",
    "failed",
    "missing",  # página registrada que não existe mais na entrada (resultados preservados)
)
#: Mantidos por compatibilidade com o esquema 1.0; a Fase 4 usa ``pages{}.render.state``.
FUTURE_PAGE_STATES = ("cleaning", "cleaned", "rendering", "rendered")
_MANAGED_TOP = {
    "pages", "exports", PROJECT_FILE, REVIEW_FILE, MEMORY_FILE, LOCAL_FILE,
    "chapters", "layers", "visual-review.json",  # Fase 4 (renderização)
    "virtual",  # 004-C: união virtual
}  # fmt: skip
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_HASH_FIELDS = (
    "sha256", "analysis_key", "analysis_sha256", "translation_key", "translation_sha256",
    "translation_analysis_sha256", "analysis_first_key",
)  # fmt: skip
#: Segundos que comandos de revisão/exportação esperam por outra execução na mesma pasta.
LOCK_WAIT_SECONDS = 30.0
#: Teto de imagens numa unidade virtual aceito na leitura do manifesto (004-D).
MAX_VIRTUAL_PAGES = 16


def _now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")


def _digest(data: Any) -> str:
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def page_id_for(path: str) -> str:
    """Identificador estável de página: depende só do caminho relativo."""
    return "p" + hashlib.sha256(path.encode("utf-8")).hexdigest()[:12]


def chapter_for(path: str, depth: int | None) -> str:
    """Capítulo de uma página.

    ``depth=None``: a pasta que contém a página (padrão).
    ``depth=0``: obra sem capítulos (tudo em ``"."``).
    ``depth=N``: os N primeiros níveis de pasta (ex.: ``Volume/Capítulo``).
    """
    parents = PurePosixPath(path).parent.parts
    if depth is None:
        return "/".join(parents) or "."
    return "/".join(parents[:depth]) or "."


#: Modos do motor contextual local (004-B §9 a §11).
CONTEXTUAL_MODES = ("off", "full", "hybrid", "cascade")

#: Perfis de motor (004-C §16): sugestões de configuração, não modos de trabalho.
#: Os modos automático/assistido/profissional continuam independentes do motor.
ENGINE_PROFILES: dict[str, dict[str, Any]] = {
    "economico": {"contextual": "off", "label": "Econômico: motor rápido",
                  "needs": "CPU; ~1-2 GB de RAM para o tradutor"},
    "equilibrado": {"contextual": "hybrid", "label": "Equilibrado: motor híbrido",
                    "needs": "motor rápido + modelo local só para unidades suspeitas"},
    "qualidade": {"contextual": "full", "label": "Qualidade contextual: motor contextual",
                  "needs": "modelo local em todas as unidades; mais RAM/VRAM e tempo"},
}  # fmt: skip


def suggest_engine_profile(ram_gb: float, vram_gb: float, model_available: bool) -> tuple[str, str]:
    """Sugestão de perfil pelo hardware (só sugestão; o usuário decide).

    Sem modelo local instalado, só o econômico é possível (sem download automático).
    Limites aproximados, medidos em 004-B/004-C com modelos de 4B a 12B quantizados.
    """
    if not model_available:
        return "economico", "modelo contextual local não instalado"
    if ram_gb < 8:
        return "economico", f"RAM de {ram_gb:.0f} GB: pouca para o modelo local"
    if vram_gb >= 8 or ram_gb >= 24:
        return "equilibrado", "recursos suficientes; o híbrido só consulta o modelo quando preciso"
    return "equilibrado", "recursos limitados: use modelo pequeno (4B) e o modo híbrido"


def contextual_missing(llm: LlmSettings | None) -> str | None:
    """Motivo de o motor contextual não estar disponível (``None`` = disponível)."""
    if llm is None:
        return "servidor e modelo locais não informados"
    if not Path(llm.model_path).is_file():
        return f"modelo local não encontrado: {Path(llm.model_path).name}"
    if not Path(llm.server_binary).is_file():
        return f"servidor local não encontrado: {Path(llm.server_binary).name}"
    return None


@dataclass(frozen=True)
class ProjectOptions:
    target_language: str
    source_language: str | None = None
    provider: str = "argos"
    style_id: str | None = None
    global_glossary: Path | None = None
    work_glossary: Path | None = None
    ocr_profile: str = "auto"
    reading_direction: str | None = None
    chapter_depth: int | None = None
    chapters: tuple[str, ...] = ()  # padrões fnmatch de capítulos
    pages: tuple[str, ...] = ()  # padrões fnmatch de caminhos de página
    use_memory: bool = True
    memory_path: Path | None = None
    retry_failed: bool = True
    force: tuple[str, ...] = ()  # padrões de páginas a refazer mesmo válidas
    work_id: str | None = None
    #: Consentimento explícito, por execução (não é gravado no manifesto).
    accept_unverified_license: bool = False
    #: Motor contextual local (004-B §9): ``off``, ``full`` (traduz tudo) ou ``hybrid``
    #: (motor rápido em tudo; o contextual dá segunda opinião às unidades sinalizadas).
    contextual: str = "off"
    llm: LlmSettings | None = None
    #: 004-D §12: segundo modelo da cascata (``contextual="cascade"``). O primeiro é
    #: ``llm``; o segundo só vê as unidades que continuam com problema.
    cascade_llm: LlmSettings | None = None
    #: Segunda passagem seletiva de OCR (004-C §7). Ligada por padrão.
    ocr_second_pass: bool = True
    #: União virtual de imagens consecutivas (004-C §10). Ligada por padrão.
    virtual_union: bool = True
    #: 004-D §24: glossário de efeitos sonoros do destino (embutido). Ligado por padrão.
    sfx_glossary: bool = True
    #: 004-C §16: sem o motor contextual instalado, usar o rápido (só com esta opção).
    #: O manifesto registra o modo pedido, o efetivo e o motivo; nunca se apresenta
    #: o resultado do motor rápido como tradução contextual.
    contextual_fallback: bool = False
    contextual_requested: str | None = None
    contextual_fallback_reason: str | None = None

    def __post_init__(self) -> None:
        if self.contextual not in CONTEXTUAL_MODES:
            raise ConfigError(f"modo contextual inválido: {self.contextual!r}")
        missing = contextual_missing(self.llm) if self.contextual != "off" else None
        if missing is None and self.contextual == "cascade":
            second = contextual_missing(self.cascade_llm)
            missing = None if second is None else f"segundo modelo da cascata: {second}"
        if missing is not None:
            if not self.contextual_fallback:
                raise ConfigError(
                    f"motor contextual indisponível ({missing}); nada é baixado "
                    "automaticamente. Instale o modelo ou use --contextual-fallback fast "
                    "para traduzir com o motor rápido"
                )
            logger.warning("motor contextual indisponível (%s): usando o motor rápido", missing)
            object.__setattr__(self, "contextual_requested", self.contextual)
            object.__setattr__(self, "contextual_fallback_reason", missing)
            object.__setattr__(self, "contextual", "off")
        object.__setattr__(self, "target_language", normalize_language_tag(self.target_language))
        if self.source_language:
            object.__setattr__(
                self, "source_language", normalize_language_tag(self.source_language)
            )

    def to_manifest(self) -> dict[str, Any]:
        """Configuração gravada no manifesto (caminhos só pelo nome, nunca absolutos)."""
        return {
            "target_language": self.target_language,
            "source_language": self.source_language,
            "provider": self.provider,
            "style_id": self.style_id,
            "global_glossary": self.global_glossary.name if self.global_glossary else None,
            "work_glossary": self.work_glossary.name if self.work_glossary else None,
            "ocr_profile": self.ocr_profile,
            "reading_direction": self.reading_direction,
            "chapter_depth": self.chapter_depth,
            "chapters": list(self.chapters),
            "pages": list(self.pages),
            "use_memory": self.use_memory,
            "memory": "project" if self.memory_path is None else "external",
            "contextual": self.contextual,
            "contextual_model": (
                self.llm.model_path.name if self.llm and self.contextual != "off" else None
            ),
            **(
                {"cascade_model": self.cascade_llm.model_path.name}
                if self.cascade_llm is not None and self.contextual == "cascade"
                else {}
            ),
            # 004-C §16: motor pedido x efetivo (só quando houve fallback).
            **(
                {
                    "contextual_requested": self.contextual_requested,
                    "contextual_fallback_reason": self.contextual_fallback_reason,
                }
                if self.contextual_requested
                else {}
            ),
            "ocr_second_pass": self.ocr_second_pass,
            "virtual_union": self.virtual_union,
            "sfx_glossary": self.sfx_glossary,
        }


@dataclass
class ProjectReport:
    output: Path
    processed: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    needs_review_units: int = 0
    units: int = 0
    seconds: float = 0.0
    page_seconds: dict[str, float] = field(default_factory=dict)
    interrupted: bool = False
    dry_run: bool = False
    plan: list[dict[str, str]] = field(default_factory=list)
    #: 004-C §22: tempo de parede por etapa (s) e unidades enviadas ao modelo local.
    stages: dict[str, float] = field(default_factory=dict)
    llm_units: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "output": str(self.output),
            "processed": self.processed,
            "reused": self.reused,
            "failed": self.failed,
            "missing": self.missing,
            "units": self.units,
            "needs_review_units": self.needs_review_units,
            "seconds": round(self.seconds, 3),
            "stages": {k: round(v, 3) for k, v in sorted(self.stages.items())},
            "llm_units": self.llm_units,
            "interrupted": self.interrupted,
            "dry_run": self.dry_run,
            "plan": self.plan,
        }


# ---------------------------------------------------------------- arquivos


def _safe_dir(root: Path, rel: PurePosixPath) -> Path:
    """Cria (se preciso) subpastas reais sob ``root``; recusa links e arquivos no caminho."""
    current = root
    for part in rel.parts:
        current = current / part
        kind = path_kind(current)
        if kind == "missing":
            current.mkdir()
        elif kind != "dir":
            raise OutputSafetyError(f"{current} existe e não é pasta comum; nada foi gravado")
    return current


def _write_json(root: Path, rel: str, data: Any) -> str:
    """Grava JSON de forma atômica e devolve o SHA-256 dos bytes gravados."""
    return _write_text(root, rel, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _write_text(root: Path, rel: str, text: str) -> str:
    rel_path = PurePosixPath(rel)
    folder = _safe_dir(root, rel_path.parent)
    target = folder / rel_path.name
    if path_kind(target) not in ("missing", "file"):
        raise OutputSafetyError(f"{target} não é arquivo comum; nada foi gravado")
    payload = text.encode("utf-8")

    def write(out: Any) -> None:
        out.write(payload)

    atomic_replace_file(target, write)
    return hashlib.sha256(payload).hexdigest()


def _read_json(path: Path) -> dict[str, Any] | None:
    if path_kind(path) != "file":
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def safe_page_path(path: Any) -> str | None:
    """Caminho relativo de página, validado; ``None`` se for inseguro ou inválido."""
    if not isinstance(path, str) or not path or len(path) > 1024:
        return None
    try:
        return validate_relative_name(path).as_posix()
    except InputValidationError:
        return None


def page_file(out_dir: Path, entry: dict[str, Any], suffix: str) -> Path | None:
    """``pages/<caminho><suffix>`` de uma entrada do manifesto (nunca fora do projeto)."""
    rel = safe_page_path(entry.get("path"))
    return (
        None
        if rel is None
        else out_dir.joinpath("pages", *rel.split("/")).with_name(PurePosixPath(rel).name + suffix)
    )


def validate_manifest(data: dict[str, Any], where: str) -> dict[str, Any]:
    """Confere identificadores, caminhos, estados e hashes de cada página do manifesto."""

    def fail(message: str) -> TranslationInputError:
        return TranslationInputError(f"{where}: manifesto inválido: {message}")

    pages = data.get("pages")
    if not isinstance(pages, dict):
        raise fail("'pages' deve ser objeto")
    for pid, entry in pages.items():
        if not isinstance(entry, dict):
            raise fail(f"página {pid!r}: objeto esperado")
        path = entry.get("path")
        if not isinstance(path, str) or not path or len(path) > 1024 or "\x00" in path:
            raise fail(f"página {pid!r}: caminho ausente ou inválido")
        if pid != page_id_for(path):
            raise fail(f"página {pid!r}: identificador não corresponde ao caminho {path!r}")
        state = entry.get("state")
        if state not in PAGE_STATES:
            raise fail(f"página {pid!r}: estado desconhecido {state!r}")
        if safe_page_path(path) is None and state != "failed":
            raise fail(f"página {pid!r}: caminho inseguro {path!r}")
        for name in _HASH_FIELDS:
            value = entry.get(name)
            if value is not None and (not isinstance(value, str) or not _SHA256.match(value)):
                raise fail(f"página {pid!r}: {name} inválido")
    for name in ("history", "chapters"):
        if name in data and not isinstance(data[name], list):
            raise fail(f"'{name}' deve ser lista")
    virtual = data.get("virtual", {})
    if not isinstance(virtual, dict):
        raise fail("'virtual' deve ser objeto")
    for vid, ventry in virtual.items():
        path = ventry.get("path") if isinstance(ventry, dict) else None
        if not isinstance(path, str) or safe_page_path(path) is None or vid != page_id_for(path):
            raise fail(f"página virtual {vid!r}: caminho ausente, inseguro ou sem correspondência")
        parts = ventry.get("pages")
        if parts is not None and (
            not isinstance(parts, list)
            or not 2 <= len(parts) <= MAX_VIRTUAL_PAGES
            or not all(p in pages for p in parts)
            or len(set(parts)) != len(parts)  # sem ciclos nem repetição (004-D §28)
        ):
            raise fail(f"página virtual {vid!r}: lista de páginas inválida")
        for name in _HASH_FIELDS:
            value = ventry.get(name)
            if value is not None and (not isinstance(value, str) or not _SHA256.match(value)):
                raise fail(f"página virtual {vid!r}: {name} inválido")
    return data


def load_manifest(out_dir: Path) -> dict[str, Any] | None:
    """Manifesto validado; ``None`` se não existir. Arquivo ilegível **não** é ignorado."""
    path = out_dir / PROJECT_FILE
    kind = path_kind(path)
    if kind == "missing":
        return None
    if kind != "file":
        raise OutputSafetyError(f"{path} não é arquivo comum (links recusados)")
    data = _read_json(path)
    if data is None:
        raise TranslationInputError(
            f"{path} está corrompido ou ilegível; nada foi alterado. Restaure uma cópia "
            "ou mova o arquivo para recomeçar o projeto"
        )
    if (
        data.get("schema") != PROJECT_SCHEMA
        or str(data.get("schema_version", "")).split(".")[0] != PROJECT_VERSION.split(".")[0]
    ):
        raise TranslationInputError(f"{path} não é um manifesto compatível")
    return validate_manifest(data, str(path))


def _check_output_dir(out_dir: Path) -> None:
    """A saída deve ser vazia, ou um projeto existente; nunca mistura com dados alheios."""
    if path_kind(out_dir) == "missing":
        return
    if path_kind(out_dir) != "dir":
        raise OutputSafetyError(f"{out_dir} não é pasta comum")
    if path_kind(out_dir / PROJECT_FILE) == "file":
        return
    foreign = [
        p.name
        for p in out_dir.iterdir()
        if p.name not in _MANAGED_TOP and not p.name.startswith(".mcp-translate-img")
    ]
    if foreign:
        raise OutputSafetyError(
            f"{out_dir} contém arquivos que não são de um projeto ({', '.join(sorted(foreign)[:5])}"
            "); escolha uma pasta vazia ou um projeto existente. Nada foi alterado"
        )


# ------------------------------------------------------------------- setup


@dataclass
class _Context:
    options: ProjectOptions
    config: AppConfig
    style: StyleProfile | None
    style_digest: str | None
    glossary: Glossary
    glossary_files: list[str]
    review: ReviewFile
    provider: TranslationProvider | None
    engine: Any
    detector: Any
    memory: TranslationMemory | None
    make_provider: Callable[[], TranslationProvider]
    make_ocr: Callable[[], tuple[Any, Any]]
    #: Motor contextual de segunda opinião (modo ``hybrid``), criado sob demanda; na
    #: cascata (004-D), a lista de motores do estágio atual.
    reviser: Any = None
    #: 004-D: estágio da cascata em execução (1: só o 1º modelo; 2: os dois).
    cascade_stage: int | None = None
    #: 004-D: motores do estágio 2 da última cascata concluída. Numa nova execução, o
    #: estágio 1 reaproveita as páginas que já terminaram o estágio 2 com eles.
    cascade_done: list[dict[str, Any]] | None = None
    #: Últimas falas traduzidas de cada capítulo (contexto; nunca cruza capítulos).
    recent: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    #: 004-C §22: tempos por etapa e unidades enviadas ao modelo local (relatório).
    stages: dict[str, float] = field(default_factory=dict)
    llm_units: int = 0
    #: 004-D: registros de ``ocr-verification.json`` (vazio sem verificação).
    ocr_verification: dict[str, dict[str, Any]] = field(default_factory=dict)

    def add_stage(self, name: str, seconds: float) -> None:
        self.stages[name] = self.stages.get(name, 0.0) + max(0.0, seconds)


def _load_glossary(options: ProjectOptions) -> tuple[Glossary, list[str]]:
    layers: list[GlossaryLayer] = []
    names = []
    if options.global_glossary:
        layers.append(load_glossary_file(options.global_glossary, "global"))
        names.append(options.global_glossary.name)
    if options.work_glossary:
        layers.append(load_glossary_file(options.work_glossary, "work"))
        names.append(options.work_glossary.name)
    glossary = merge_layers(
        layers, source_language=options.source_language, target_language=options.target_language
    )
    return glossary, names


def _style(options: ProjectOptions, config: AppConfig) -> tuple[StyleProfile | None, str | None]:
    if not options.style_id or options.style_id == "neutral":
        return None, None
    style = load_style(options.style_id, options.target_language, config)
    digest = (
        hashlib.sha256(style.source_path.read_bytes()).hexdigest()
        if style.source_path
        else _digest(style.to_dict())
    )
    return style, digest


def _second_pass_settings(ctx: _Context) -> Any:
    if not ctx.options.ocr_second_pass:
        return None
    from mcp_translate_img.ocr.second_pass import SecondPassSettings

    return SecondPassSettings()


def analysis_key(ctx: _Context, image_sha: str, *, first_only: bool = False) -> str:
    """Chave da análise. ``first_only``: só a primeira passagem (fórmula anterior ao
    004-C, para reaproveitar o OCR já feito e aplicar apenas a segunda passagem)."""
    ocr = ctx.engine.describe() if ctx.engine is not None else {"name": "não carregado"}
    detector = ctx.detector.describe() if ctx.detector is not None else None
    second = None if first_only else _second_pass_settings(ctx)
    return _digest(
        {
            **({"second_pass": second.to_dict()} if second is not None else {}),
            "image": image_sha,
            "ocr": ocr,
            "detector": detector,
            "ocr_profile": ctx.options.ocr_profile,
            "source_language": ctx.options.source_language,
            "reading_direction": ctx.options.reading_direction or ctx.config.reading_direction,
            "scores": [ctx.config.ocr_min_score, ctx.config.review_score,
                       ctx.config.language_min_confidence],
            "analysis_schema": SCHEMA_VERSION,
            "grouping": GROUPING_METHOD,
        }
    )  # fmt: skip


def machine_identity(ctx: _Context, languages: set[str]) -> str:
    """Identidade da tradução automática: provedor, rotas/modelos e idiomas."""
    provider = ctx.provider
    assert provider is not None
    routes: dict[str, Any] = {}
    for language in sorted(languages):
        try:
            routes[language] = provider.describe_route(language, ctx.options.target_language)
        except Exception as exc:
            routes[language] = f"indisponível: {exc}"
    return _digest(
        {
            "machine_input_version": MACHINE_INPUT_VERSION,
            "provider": provider.describe(),
            "routes": routes,
            "target": ctx.options.target_language,
            "source": ctx.options.source_language,
            # O glossário protege termos na ENTRADA do tradutor: muda a saída da máquina.
            "glossary": ctx.glossary.sha256,
            **_contextual_identity(ctx, machine=True),
        }
    )


def _previous_machine(
    previous: Mapping[str, Any] | None, identity: str
) -> dict[str, PreviousMachine]:
    """Traduções automáticas anteriores reaproveitáveis (mesma identidade da máquina)."""
    if not previous or previous.get("machine_identity") != identity:
        return {}
    out: dict[str, PreviousMachine] = {}
    for unit in previous.get("units") or []:
        if not isinstance(unit, dict) or unit.get("preserved_from_previous"):
            continue
        if any(
            isinstance(a, dict) and (a.get("replaced_by") or a.get("engine") == "motor rápido")
            for a in unit.get("alternatives") or []
        ):
            # 004-D: o texto atual veio de um modelo de revisão (adotado), não do motor
            # rápido; reaproveitá-lo como saída rápida falsearia a cascata e a decisão.
            continue
        raw = unit.get("raw_translation")
        if not isinstance(raw, str) or not raw.strip():
            continue
        corrected = unit.get("source_text_corrected")
        text = corrected if isinstance(corrected, str) else unit.get("source_text")
        styled = unit.get("styled_translation")
        if isinstance(text, str) and isinstance(unit.get("id"), str):
            out[unit["id"]] = PreviousMachine(
                text, str(unit.get("source_language")), raw,
                styled if isinstance(styled, str) else None,
            )  # fmt: skip
    return out


def translation_key(
    ctx: _Context,
    analysis_sha: str,
    page_id: str,
    languages: set[str],
    merged: Mapping[str, str] | None = None,
    *,
    as_done: bool = False,
) -> str:
    """Identidade da tradução de uma página. ``as_done``: a chave que a página teria
    ao fim do estágio 2 da última cascata concluída (``ctx.cascade_done``)."""
    provider = ctx.provider
    assert provider is not None
    routes: dict[str, Any] = {}
    for language in sorted(languages):
        try:
            routes[language] = provider.describe_route(language, ctx.options.target_language)
        except Exception as exc:  # par indisponível também entra na chave
            routes[language] = f"indisponível: {exc}"
    return _digest(
        {
            "analysis": analysis_sha,
            "engine_version": ENGINE_VERSION,
            "provider": provider.describe(),
            "routes": routes,
            "target": ctx.options.target_language,
            "source": ctx.options.source_language,
            "style": ctx.style_digest,
            "glossary": ctx.glossary.sha256,
            "review": ctx.review.page_digest(page_id),
            "chapter_depth": ctx.options.chapter_depth,
            "min_language_confidence": ctx.config.language_min_confidence,
            **(
                {"contextual": "cascade", "cascade_stage": 2, "reviser": ctx.cascade_done}
                if as_done
                else _contextual_identity(ctx)
            ),
            # 004-C: grupos absorvidos por unidades virtuais (só quando há algum).
            **({"virtual_merged": dict(sorted(merged.items()))} if merged else {}),
            # 004-D: glossário de efeitos sonoros (só quando ligado e existente).
            **({"sfx": _sfx_digest(ctx)} if _sfx_digest(ctx) else {}),
            # 004-D: verificação de OCR desta página (só quando existe).
            **({"ocr_verification": v} if (v := _verification_digest(ctx, page_id)) else {}),
        }
    )


def _verification_digest(ctx: _Context, page_id: str) -> str | None:
    from mcp_translate_img.ocr.verify import verification_digest

    prefix = f"{page_id}/"
    return verification_digest(
        {k: v for k, v in ctx.ocr_verification.items() if k.startswith(prefix)}
    )


def _sfx_glossary(ctx: _Context) -> Any:
    if not ctx.options.sfx_glossary:
        return None
    from mcp_translate_img.translation.sfx import load_sfx_glossary

    return load_sfx_glossary(ctx.options.target_language)


def _sfx_digest(ctx: _Context) -> str | None:
    glossary = _sfx_glossary(ctx)
    if glossary is None:
        return None
    return _digest([[e.id, e.source, e.target, e.type, e.keep_source, e.repeat,
                     e.unit, e.pattern.pattern if e.pattern else None]
                    for e in glossary.entries])  # fmt: skip


def _contextual_identity(ctx: _Context, *, machine: bool = False) -> dict[str, Any]:
    """Só entra na identidade com o motor contextual ligado (projetos antigos intactos).

    ``machine``: identidade da saída do motor rápido. Na cascata ela não depende dos
    modelos de revisão, e o estágio 2 reaproveita a saída rápida do estágio 1.
    """
    if ctx.options.contextual == "off":
        return {}
    if ctx.options.contextual == "cascade":
        if machine:
            return {"contextual": "cascade"}
        chain = ctx.reviser if isinstance(ctx.reviser, list) else [ctx.reviser]
        return {
            "contextual": "cascade",
            "cascade_stage": ctx.cascade_stage,
            "reviser": [r.describe() for r in chain if r is not None],
        }
    return {
        "contextual": ctx.options.contextual,
        "reviser": ctx.reviser.describe() if ctx.reviser is not None else None,
    }


#: Falas anteriores do mesmo capítulo enviadas como contexto ao motor contextual.
CONTEXT_BEFORE = 8


def _page_context(
    ctx: _Context,
    chapter: str,
    path: str,
    units: Sequence[SourceUnit],
    overrides: Mapping[str, UnitOverride],
) -> PageContext:
    """Contexto limitado: capítulo atual, falas anteriores, glossário e aprovadas."""
    pair = ctx.glossary.for_pair(ctx.options.source_language or "en", ctx.options.target_language)
    glossary = tuple((e.source, e.rendered(e.source)) for e in pair.entries if e.verified)[:60]
    approved = []
    for unit in units:
        override = overrides.get(unit.id)
        if override is not None and override.approved and override.final_translation:
            approved.append((override.source_text or unit.text, override.final_translation))
    return PageContext(
        chapter=chapter,
        page=path,
        before=tuple(ctx.recent.get(chapter, [])[-CONTEXT_BEFORE:]),
        glossary=glossary,
        approved=tuple(approved[:20]),
    )


def _context_lines(units: Sequence[Mapping[str, Any]]) -> list[tuple[str, str]]:
    """Falas (origem, tradução) que uma página deixa como contexto para as seguintes."""
    lines = []
    for unit in sorted(units, key=lambda u: int(u.get("reading_order") or 0)):
        text = unit.get("final_translation") or unit.get("styled_translation")
        if text and unit.get("source_text") and not unit.get("source_suspect"):
            lines.append((str(unit["source_text"]), str(text)))
    return lines


def _remember(
    ctx: _Context, chapter: str, units: Sequence[Mapping[str, Any]],
    lines: Sequence[Sequence[str]] | None = None,
) -> None:  # fmt: skip
    if ctx.options.contextual == "off":
        return
    recent = ctx.recent.setdefault(chapter, [])
    recent.extend((str(a), str(b)) for a, b in (lines if lines is not None
                                                else _context_lines(units)))  # fmt: skip
    del recent[:-CONTEXT_BEFORE]


# --------------------------------------------------------------- processamento


def _selected(path: str, chapter: str, options: ProjectOptions) -> bool:
    if options.chapters and not any(fnmatch.fnmatchcase(chapter, p) for p in options.chapters):
        return False
    return not options.pages or any(fnmatch.fnmatchcase(path, p) for p in options.pages)


def _first_pass_from(analysis: dict[str, Any], item: IngestedImage) -> OcrResult:
    """OCR da primeira passagem de uma análise gravada (sem reler a página)."""
    image = analysis["images"][0]
    raw = (image.get("ocr_second_pass") or {}).get("first_pass_regions") or image["regions"]
    regions = tuple(
        TextRegion(
            id=str(r["id"]),
            bbox=BoundingBox(**r["bbox"]),
            text=str(r.get("text") or ""),
            polygon=tuple((int(p[0]), int(p[1])) for p in r.get("polygon") or ()),
            confidence=r.get("confidence"),
        )
        for r in raw
    )
    item_warnings = set(item.info.warnings)
    return OcrResult(
        regions=regions,
        width=int(image["width"]),
        height=int(image["height"]),
        elapsed_seconds=float((image.get("timing") or {}).get("ocr_seconds") or 0.0),
        warnings=tuple(
            w for w in image.get("warnings") or ()
            if w not in item_warnings and w != "nenhum texto detectado nesta imagem"
        ),
    )  # fmt: skip


def _manual_protection(
    ctx: _Context, page_id: str, previous: dict[str, Any] | None
) -> tuple[frozenset[str], bool]:
    """Regiões com OCR corrigido à mão (não são relidas) e se a página aceita texto novo.

    Página com qualquer correção manual (texto ou estrutura) não ganha regiões novas:
    elas mudariam a numeração dos grupos e deixariam as correções órfãs.
    """
    prefix = page_id + "/"
    touched = [k for k in ctx.review.units if k.startswith(prefix)]
    corrected = {
        k[len(prefix):] for k in touched if (ctx.review.units[k] or {}).get("source_text")
    }  # fmt: skip
    protected: set[str] = set()
    if previous is not None and corrected:
        for group in previous["images"][0].get("groups") or []:
            if str(group.get("id")) in corrected:
                protected.update(str(r) for r in group.get("region_ids") or [])
    allow_new = not touched and page_id not in ctx.review.pages
    return frozenset(protected), allow_new


def _analyze_page(
    ctx: _Context,
    item: IngestedImage,
    *,
    page_id: str | None = None,
    previous: dict[str, Any] | None = None,
    reuse_first_pass: bool = False,
    image: Any = None,
) -> dict[str, Any]:
    from mcp_translate_img.analysis import _analyze_one  # reutiliza a Fase 2
    from mcp_translate_img.language.detect import manual_language

    manual = manual_language(ctx.options.source_language) if ctx.options.source_language else None
    single = replace(item, index=1, id="img-0001")
    protected, allow_new = (
        _manual_protection(ctx, page_id, previous) if page_id else (frozenset(), True)
    )
    entry, _ = _analyze_one(
        single,
        engine=ctx.engine,
        detector=None if manual else ctx.detector,
        manual=manual,
        direction=ctx.options.reading_direction or ctx.config.reading_direction,
        config=ctx.config,
        diagnostics_dir=None,
        second_pass=_second_pass_settings(ctx),
        protected_regions=protected,
        allow_new_regions=allow_new,
        first_pass=(_first_pass_from(previous, item) if reuse_first_pass and previous else None),
        image=image,
    )
    return {
        "schema": ANALYSIS_SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "created_at": _now(),
        "settings": {
            "source_language": ctx.options.source_language,
            "ocr_profile": ctx.options.ocr_profile,
            "grouping_method": GROUPING_METHOD,
            "grouping_note": "agrupamento heurístico de linhas; não é detecção de balões",
        },
        "engine": {"ocr": ctx.engine.describe()},
        "images": [entry],
        "errors": [],
    }


def _translate_page(
    ctx: _Context,
    analysis: dict[str, Any],
    page_id: str,
    path: str,
    chapter: str,
    *,
    previous: dict[str, Any] | None = None,
    forced: bool = False,
    merged: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    parsed = parse_analysis(analysis, chapter_override={path: chapter})
    page = parsed.pages[0]
    merged = merged or {}
    units = [
        replace(u, id=f"{page_id}/{u.group_id}", page_id=page_id, chapter_id=chapter)
        for u in page.units
        if u.group_id not in merged  # absorvido por uma unidade virtual (004-C)
    ]
    languages = [u.language for u in units if u.language and u.language != "und"]
    structure: StructureResult = apply_structure(
        units, ctx.review.pages.get(page_id, {}), page_size=(page.width, page.height),
        page_id=page_id, chapter_id=chapter,
        language=ctx.options.source_language
        or (max(set(languages), key=languages.count) if languages else "en"),
    )  # fmt: skip
    units = structure.units
    applied = overrides_for(units, ctx.review)
    settings = TranslationSettings(
        target_language=ctx.options.target_language,
        source_language=ctx.options.source_language,
        style=ctx.style,
        glossary=ctx.glossary,
        min_language_confidence=ctx.config.language_min_confidence,
        sfx=_sfx_glossary(ctx),
        ocr_verification=ctx.ocr_verification or None,
    )
    assert ctx.provider is not None
    identity = machine_identity(ctx, {u.language for u in units})
    reuse = {} if forced else _previous_machine(previous, identity)
    context = (
        _page_context(ctx, chapter, path, units, applied.overrides)
        if ctx.options.contextual != "off" else None
    )  # fmt: skip
    results = translate_units(
        units, ctx.provider, settings, overrides=applied.overrides, memory=ctx.memory,
        previous=reuse, context=context, reviser=ctx.reviser,
    )  # fmt: skip
    results = [
        r.with_review(
            *structure.flags.get(r.unit.group_id, ()),
            geometry=[
                reason
                for reason in structure.flags.get(r.unit.group_id, ())
                if r.unit.group_id in structure.invalid_geometry
            ],
        )
        if r.unit.group_id in structure.flags
        else r
        for r in results
    ]
    if ctx.memory is not None:
        _sync_memory(ctx, results)
    unit_dicts = _preserve_previous([r.to_dict() for r in results], previous)
    return {
        "schema": TRANSLATION_SCHEMA,
        "schema_version": TRANSLATION_VERSION,
        "created_at": _now(),
        "page": {
            "id": page_id,
            "path": path,
            "chapter": chapter,
            "sha256": page.sha256,
            "width": page.width,
            "height": page.height,
            "analysis_review_reasons": list(page.review_reasons),
        },
        "settings": settings.describe(),
        "provider": ctx.provider.describe(),
        "machine_identity": identity,
        "units": unit_dicts,
        "orphans": list(applied.orphans),
        "structure_issues": [i.to_dict() for i in structure.issues],
        "summary": _unit_summary(unit_dicts, len(structure.issues)),
        **(
            {"virtual_merged": [{"group_id": g, "virtual_page": v}
                                for g, v in sorted(merged.items())]}
            if merged else {}
        ),
    }  # fmt: skip


_PRESERVED_FIELDS = ("raw_translation", "styled_translation", "final_translation", "origin")


def _preserve_previous(
    units: list[dict[str, Any]], previous: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """Unidade cuja nova tradução falhou mantém o resultado anterior íntegro (em revisão)."""
    if previous is None:
        return units
    old = {u.get("id"): u for u in previous.get("units", []) if isinstance(u, dict)}
    kept: list[dict[str, Any]] = []
    for unit in units:
        before = old.get(unit["id"])
        if (
            unit["status"] == "failed"
            and before is not None
            and before.get("status") not in ("failed", "skipped", None)
            and before.get("source_text") == unit["source_text"]
            and (before.get("final_translation") or before.get("styled_translation"))
        ):
            reasons = [*unit["review_reasons"],
                       "nova tradução falhou; resultado anterior preservado"]  # fmt: skip
            unit = {
                **unit,
                **{k: before.get(k) for k in _PRESERVED_FIELDS},
                "status": "needs_review",
                "needs_review": True,
                "review_reasons": list(dict.fromkeys(reasons)),
                "render_ready": False,
                "preserved_from_previous": True,
            }
        kept.append(unit)
    return kept


def _sync_memory(ctx: _Context, results: Sequence[Any]) -> None:
    assert ctx.memory is not None
    texts = [r.source_text_corrected or r.source_text for r in results]
    work = ctx.options.work_id or ""
    for index, result in enumerate(results):
        context = (
            texts[index - 1] if index else "",
            texts[index + 1] if index + 1 < len(texts) else "",
        )
        if result.status in ("approved", "reviewed") and result.final_translation:
            status = result.status
            translation = result.final_translation
        elif result.origin == "machine" and result.styled_translation:
            status, translation = "machine", result.styled_translation
        else:
            continue
        ctx.memory.record(
            source_text=texts[index],
            translation=translation,
            source=result.source_language,
            target=result.target_language,
            status=status,
            context=context,
            work_id=work,
            unit_id=result.unit.id,
        )


def _unit_summary(units: Sequence[dict[str, Any]], structure_issues: int = 0) -> dict[str, int]:
    summary = {"units": len(units), "needs_review": 0, "render_ready": 0,
               "structure_issues": structure_issues}  # fmt: skip
    for unit in units:
        summary[unit["status"]] = summary.get(unit["status"], 0) + 1
        summary["needs_review"] += int(bool(unit["needs_review"]))
        summary["render_ready"] += int(bool(unit.get("render_ready")))
    return summary


def _page_state(summary: dict[str, int]) -> str:
    if summary.get("needs_review") or summary.get("structure_issues"):
        return "needs_review"
    return "translated"


# --------------------------------------------------------------------- API


def run_project(
    source: Path,
    output: Path,
    options: ProjectOptions,
    *,
    config: AppConfig | None = None,
    engine: Any = None,
    detector: Any = None,
    provider: TranslationProvider | None = None,
    reviser: TranslationProvider | None = None,
    dry_run: bool = False,
    progress: Callable[[str], None] | None = None,
) -> ProjectReport:
    """Processa (ou retoma) uma obra: imagem, pasta, ZIP ou pastas aninhadas.

    ``dry_run``: só valida a entrada e mostra o plano; não carrega modelos,
    não traduz e não grava nada.
    """
    config = config or AppConfig()
    say = progress or (lambda _m: None)
    started = time.perf_counter()
    info = inspect_input(source, config)
    out_dir = validate_output(info, output)
    _check_output_dir(out_dir)
    report = ProjectReport(output=out_dir, dry_run=dry_run)
    style, style_digest = _style(options, config)
    glossary, glossary_files = _load_glossary(options)

    def make_provider() -> TranslationProvider:
        from mcp_translate_img.translation import make_provider as factory

        if provider is None and options.contextual == "full":
            assert options.llm is not None
            return LlmContextProvider(options.llm)
        return provider or factory(
            options.provider,
            models_dir=config.models_dir,
            accept_unverified_license=options.accept_unverified_license,
        )

    def make_ocr() -> tuple[Any, Any]:
        ocr_engine, ocr_detector = engine, detector
        if ocr_engine is None:
            from mcp_translate_img.ocr.auto import build_engine

            ocr_engine = build_engine(
                options.ocr_profile,
                source_language=options.source_language,
                models_dir=config.models_dir,
                min_score=config.ocr_min_score,
                threads=config.ocr_threads or None,
            )
        if ocr_detector is None and not options.source_language:
            from mcp_translate_img.language.detect import LanguageDetector

            ocr_detector = LanguageDetector(min_confidence=config.language_min_confidence)
        return ocr_engine, ocr_detector

    if dry_run:
        with ingest(Path(source), config) as batch:
            for item in sorted(batch.images, key=lambda i: natural_key(i.name)):
                chapter = chapter_for(item.name, options.chapter_depth)
                if _selected(item.name, chapter, options):
                    report.plan.append({"page": item.name, "chapter": chapter,
                                        "id": page_id_for(item.name)})  # fmt: skip
        report.seconds = time.perf_counter() - started
        return report

    out_dir.mkdir(parents=True, exist_ok=True)
    with OutputLock(out_dir):
        # Estado persistente lido SÓ depois da trava; a pasta é revalidada com a trava.
        require_real_dir(out_dir, "pasta de saída")
        _check_output_dir(out_dir)
        raise_if_blocked(recover(out_dir, lambda _rel: False))
        review = load_review(out_dir / REVIEW_FILE)
        manifest = load_manifest(out_dir) or {
            "schema": PROJECT_SCHEMA,
            "schema_version": PROJECT_VERSION,
            "created_at": _now(),
            "work_mode": default_mode(),
            "pages": {},
            "history": [],
        }
        memory = None
        if options.use_memory:
            if options.memory_path is None:
                memory = TranslationMemory(out_dir / MEMORY_FILE, root=out_dir)
            else:
                memory = TranslationMemory(options.memory_path)
        ctx = _Context(
            options, config, style, style_digest, glossary, glossary_files, review,
            None, None, None, memory, make_provider, make_ocr, reviser,
        )  # fmt: skip
        from mcp_translate_img.ocr.verify import load_verification

        ctx.ocr_verification = load_verification(out_dir)
        try:
            if options.contextual == "cascade" and reviser is None:
                _run_cascade(ctx, Path(source), out_dir, manifest, report, say)
            else:
                _process(ctx, Path(source), out_dir, manifest, report, say)
        except KeyboardInterrupt:
            report.interrupted = True
            raise
        finally:
            report.seconds = time.perf_counter() - started
            _finalize_manifest(ctx, out_dir, manifest, info, report)
            if memory is not None:
                memory.close()
            _close_engines(ctx)
        _write_exports(ctx, out_dir, manifest)
        _write_text(out_dir, LOCAL_FILE, json.dumps({"input_hint": str(Path(source).resolve())}))
    return report


def _close_engines(ctx: _Context) -> None:
    """Encerra só os servidores locais iniciados por este processo."""
    chain = ctx.reviser if isinstance(ctx.reviser, list) else [ctx.reviser]
    for engine_in_use in (ctx.provider, *chain):
        closer = getattr(engine_in_use, "close", None)
        if callable(closer):
            closer()


def _run_cascade(
    ctx: _Context,
    source: Path,
    out_dir: Path,
    manifest: dict[str, Any],
    report: ProjectReport,
    say: Callable[[str], None],
) -> None:
    """Cascata em etapas (004-D §12-§16): nunca dois modelos na GPU ao mesmo tempo.

    1. o 1º modelo revisa as unidades sinalizadas de **todas** as páginas; cada
       resposta fica no cache local (``llm-cache.sqlite``, na pasta de saída);
    2. o 1º modelo é encerrado; as páginas são refeitas com o 1º modelo **só do
       cache** e o 2º modelo vivo, que recebe apenas o que continua com problema.

    O manifesto guarda o estágio: a retomada continua de onde parou. Ao terminar, o
    estágio vira 3 (concluída); uma nova execução (páginas novas ou ``--force``)
    recomeça pelo estágio 1, e o que já foi respondido vem do cache.
    """
    from mcp_translate_img.translation.llm_cache import CACHE_FILE

    assert ctx.options.llm is not None and ctx.options.cascade_llm is not None
    cache = out_dir / CACHE_FILE
    first = replace(ctx.options.llm, cache_path=cache, cache_only=False)
    second = replace(ctx.options.cascade_llm, cache_path=cache, cache_only=False)
    state = manifest.setdefault("cascade", {})
    state["models"] = [first.model_path.name, second.model_path.name]
    if state.get("stage") == 3 and isinstance(state.get("stage2_reviser"), list):
        ctx.cascade_done = state["stage2_reviser"]
    if state.get("stage") != 2:
        state.update(stage=1, stage1_started_at=_now())
        _save_manifest(out_dir, manifest)
        ctx.reviser, ctx.cascade_stage = [LlmContextProvider(first)], 1
        say("cascata — estágio 1: " + first.model_path.name)
        _process(ctx, source, out_dir, manifest, report, say)
        _close_engines(ctx)
        ctx.provider = None
        state.update(stage=2, stage1_finished_at=_now(),
                     stage1_summary={"processed": len(report.processed),
                                     "reused": len(report.reused),
                                     "failed": len(report.failed)})  # fmt: skip
        _save_manifest(out_dir, manifest)
        report.processed.clear()
        report.reused.clear()
    ctx.recent.clear()
    replay = replace(first, cache_only=True)
    ctx.reviser = [LlmContextProvider(replay), LlmContextProvider(second)]
    ctx.cascade_stage = 2
    say("cascata — estágio 2: " + second.model_path.name)
    _process(ctx, source, out_dir, manifest, report, say)
    misses = getattr(ctx.reviser[0], "problems", [])
    ctx.cascade_done = None
    state.update(stage=3, stage2_finished_at=_now(),
                 stage2_reviser=[r.describe() for r in ctx.reviser],
                 stage1_cache_misses=sum(1 for m in misses if "ausente no cache" in m))  # fmt: skip


def _process(
    ctx: _Context,
    source: Path,
    out_dir: Path,
    manifest: dict[str, Any],
    report: ProjectReport,
    say: Callable[[str], None],
) -> None:
    pages: dict[str, Any] = manifest["pages"]
    seen: set[str] = set()
    with ingest(source, ctx.config) as batch:
        if batch.errors:
            for err in batch.errors:
                pid = page_id_for(err.name)
                seen.add(pid)
                pages[pid] = {**pages.get(pid, {}), "path": err.name, "state": "failed",
                              "errors": [f"ingestão: {err.error}"]}  # fmt: skip
                report.failed.append(err.name)
        items = sorted(batch.images, key=lambda i: natural_key(i.name))
        total = len(items)
        selected: dict[str, IngestedImage] = {}
        for number, item in enumerate(items, start=1):
            pid = page_id_for(item.name)
            chapter = chapter_for(item.name, ctx.options.chapter_depth)
            seen.add(pid)
            if not _selected(item.name, chapter, ctx.options):
                continue
            selected[pid] = item
            entry = pages.setdefault(pid, {"path": item.name, "state": "pending"})
            entry.update(path=item.name, chapter=chapter)
            started = time.perf_counter()
            try:
                action = _process_page(ctx, item, pid, chapter, entry, out_dir)
            except (KeyboardInterrupt, SystemExit):
                entry["state"] = "pending"
                _save_manifest(out_dir, manifest)
                raise
            except Exception as exc:
                if isinstance(exc, TranslateImgError):
                    logger.error("falha na página %s: %s", item.name, exc)  # erro previsto
                else:
                    logger.exception("falha na página %s", item.name)
                entry.update(state="failed", errors=[f"{type(exc).__name__}: {exc}"])
                report.failed.append(item.name)
                action = "failed"
            elapsed = time.perf_counter() - started
            report.page_seconds[item.name] = elapsed
            if action == "reused":
                report.reused.append(item.name)
            elif action != "failed":
                report.processed.append(item.name)
                entry["seconds"] = round(elapsed, 4)
            say(f"[{number}/{total}] {item.name}: {action} ({entry['state']})")
            _save_manifest(out_dir, manifest)
        # 004-C §10: emendas entre imagens consecutivas (depois de todas as páginas).
        from mcp_translate_img.translation.virtual_project import process_virtual

        t0 = time.perf_counter()
        process_virtual(ctx, selected, out_dir, manifest, report, say)
        ctx.add_stage("virtual_union", time.perf_counter() - t0)
        report.stages, report.llm_units = dict(ctx.stages), ctx.llm_units
    for pid, entry in pages.items():
        if pid not in seen and entry.get("state") != "missing":
            entry["previous_state"] = entry.get("state")
            entry["state"] = "missing"
            report.missing.append(str(entry.get("path")))


def _verified_analysis(
    path: Path, entry: dict[str, Any], item: IngestedImage
) -> dict[str, Any] | None:
    """Análise gravada, só se íntegra: esquema válido, mesma imagem e digest do manifesto."""
    data = _read_json(path)
    if data is None:
        return None
    try:
        parsed = parse_analysis(data)
    except TranslationInputError as exc:
        logger.warning("análise de %s inválida; será refeita: %s", item.name, exc)
        return None
    page = parsed.pages[0] if len(parsed.pages) == 1 else None
    if (
        page is None
        or page.path != item.name
        or page.sha256 != item.sha256
        or entry.get("analysis_sha256") != _digest(data["images"])
    ):
        logger.warning("análise de %s não confere com o manifesto; será refeita", item.name)
        return None
    return data


def _verified_translation(
    path: Path, entry: dict[str, Any], pid: str, name: str
) -> dict[str, Any] | None:
    """Tradução gravada, só se o SHA-256 e a identidade conferirem com o manifesto."""
    expected = entry.get("translation_sha256")
    if not expected or path_kind(path) != "file":
        return None
    if sha256_of(path) != expected:
        logger.warning("tradução de %s alterada ou corrompida; será refeita", name)
        return None
    data = _read_json(path)
    page = (data or {}).get("page") or {}
    if (
        data is None
        or data.get("schema") != TRANSLATION_SCHEMA
        or str(data.get("schema_version", "")).split(".")[0] != TRANSLATION_VERSION.split(".")[0]
        or page.get("id") != pid
        or page.get("path") != name
        or not isinstance(data.get("units"), list)
    ):
        return None
    return data


def _matches_force(path: str, options: ProjectOptions) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in options.force)


def _process_page(
    ctx: _Context,
    item: IngestedImage,
    pid: str,
    chapter: str,
    entry: dict[str, Any],
    out_dir: Path,
) -> str:
    rel = f"pages/{item.name}"
    analysis_path = out_dir / f"{rel}.analysis.json"
    translation_path = out_dir / f"{rel}.translation.json"
    previous_translation = _verified_translation(translation_path, entry, pid, item.name)
    forced = _matches_force(item.name, ctx.options)
    if entry.get("state") == "failed" and not ctx.options.retry_failed and not forced:
        return "failed"
    if ctx.engine is None:
        # Carregado uma vez por execução: a descrição do motor/modelos entra na chave.
        ctx.engine, ctx.detector = ctx.make_ocr()

    # 1. Análise (OCR) — refeita se imagem, motor ou configuração mudaram.
    a_key = analysis_key(ctx, item.sha256)
    first_key = analysis_key(ctx, item.sha256, first_only=True)
    analysis = _verified_analysis(analysis_path, entry, item)
    if (
        forced
        or analysis is None
        or entry.get("sha256") != item.sha256
        or entry.get("analysis_key") != a_key
    ):
        # Mesma imagem e mesmo OCR da primeira passagem: só a segunda é refeita.
        reuse_first = (
            not forced
            and analysis is not None
            and entry.get("sha256") == item.sha256
            and first_key in (entry.get("analysis_key"), entry.get("analysis_first_key"))
        )
        entry["state"] = "analyzing"
        t0 = time.perf_counter()
        analysis = _analyze_page(
            ctx, item, page_id=pid, previous=analysis, reuse_first_pass=reuse_first
        )
        spent = time.perf_counter() - t0
        timing = analysis["images"][0].get("timing") or {}
        second = float(timing.get("ocr_second_pass_seconds") or 0.0)
        ctx.add_stage("ocr_second_pass", second)
        ctx.add_stage("ocr_first_pass_and_layout", spent - second)
        _write_json(out_dir, f"{rel}.analysis.json", analysis)
        entry.pop("virtual_merged", None)  # grupos mudaram: a emenda é refeita depois
        entry.update(sha256=item.sha256, analysis_key=a_key, analysis_first_key=first_key,
                     state="analyzed", analysis_sha256=_digest(analysis["images"]),
                     analysis_reused_first_pass=reuse_first)  # fmt: skip
        redo_translation = True
    else:
        redo_translation = False

    # 2. Tradução — refeita se a análise, o motor, o estilo, o glossário ou a revisão mudaram.
    return _translate_entry(
        ctx, item.name, pid, chapter, entry, out_dir, analysis,
        previous=previous_translation, forced=forced, redo=redo_translation,
    )  # fmt: skip


def merged_of(ctx: _Context, entry: Mapping[str, Any]) -> dict[str, str]:
    """Grupos da página absorvidos por unidades virtuais (vazio com a união desligada)."""
    merged = entry.get("virtual_merged")
    if not ctx.options.virtual_union or not isinstance(merged, dict):
        return {}
    return {str(k): str(v) for k, v in merged.items()}


def _translate_entry(
    ctx: _Context,
    name: str,
    pid: str,
    chapter: str,
    entry: dict[str, Any],
    out_dir: Path,
    analysis: dict[str, Any],
    *,
    previous: dict[str, Any] | None,
    forced: bool = False,
    redo: bool = False,
    rel: str | None = None,
    extra: Mapping[str, Any] | None = None,
) -> str:
    """Traduz (ou reaproveita) uma página, real ou virtual, e atualiza ``entry``."""
    rel = rel or f"pages/{name}"
    if ctx.provider is None:
        ctx.provider = ctx.make_provider()
    if ctx.options.contextual == "hybrid" and ctx.reviser is None:
        assert ctx.options.llm is not None
        ctx.reviser = LlmContextProvider(ctx.options.llm)
    languages = {
        str(g.get("language", {}).get("language") or "und") for g in analysis["images"][0]["groups"]
    }
    merged = merged_of(ctx, entry)
    t_key = translation_key(ctx, entry["analysis_sha256"], pid, languages, merged)
    if (
        not redo
        and not forced
        and (
            entry.get("translation_key") == t_key
            or (
                ctx.cascade_stage == 1
                and ctx.cascade_done is not None
                and entry.get("translation_key")
                == translation_key(
                    ctx, entry["analysis_sha256"], pid, languages, merged, as_done=True
                )
            )
        )
        and previous is not None
        and entry.get("translation_analysis_sha256") == entry["analysis_sha256"]
        and entry.get("state") in ("translated", "needs_review")
    ):
        _remember(ctx, chapter, previous.get("units") or [], previous.get("cascade_context"))
        return "reused"
    entry["state"] = "translating"
    t0 = time.perf_counter()
    translation = _translate_page(
        ctx, analysis, pid, name, chapter, previous=previous, forced=forced, merged=merged
    )
    ctx.add_stage("translation", time.perf_counter() - t0)
    if ctx.options.contextual == "full":
        ctx.llm_units += sum(1 for u in translation["units"] if u.get("origin") == "machine")
    elif ctx.options.contextual in ("hybrid", "cascade"):
        ctx.llm_units += sum(
            1
            for u in translation["units"]
            if any("routed" in a for a in u.get("alternatives") or [])
        )
    if extra:
        translation.update(extra)
    lines = None
    if ctx.options.contextual == "cascade":
        # 004-D: o contexto deixado para as páginas seguintes é sempre o do estágio 1.
        # O estágio 2 refaz o pedido ao 1º modelo idêntico ao original e lê a resposta
        # no cache (sem carregar o modelo), mesmo depois de uma retomada.
        lines = (
            previous.get("cascade_context")
            if ctx.cascade_stage == 2 and previous and "cascade_context" in previous
            else _context_lines(translation["units"])
        )
        translation["cascade_context"] = lines
    digest = _write_json(out_dir, f"{rel}.translation.json", translation)
    _remember(ctx, chapter, translation["units"], lines)
    summary = translation["summary"]
    entry.update(
        translation_key=t_key,
        translation_sha256=digest,
        translation_analysis_sha256=entry["analysis_sha256"],
        # Estado do review.json usado: edição posterior torna a tradução obsoleta.
        review_digest=ctx.review.page_digest(pid),
        structure_issues=len(translation["structure_issues"]),
        state=_page_state(summary),
        units=summary["units"],
        needs_review=summary["needs_review"],
        orphans=len(translation["orphans"]),
        errors=[],
    )
    return "processed"


def _save_manifest(out_dir: Path, manifest: dict[str, Any]) -> None:
    manifest["updated_at"] = _now()
    _write_json(out_dir, PROJECT_FILE, manifest)


def _finalize_manifest(
    ctx: _Context, out_dir: Path, manifest: dict[str, Any], info: Any, report: ProjectReport
) -> None:
    pages = manifest["pages"]
    chapters: dict[str, list[str]] = {}
    for pid, entry in sorted(pages.items(), key=lambda kv: natural_key(str(kv[1].get("path")))):
        if entry.get("state") != "missing":
            chapters.setdefault(str(entry.get("chapter", ".")), []).append(pid)
    ordered = sorted(chapters, key=natural_key)
    states: dict[str, int] = {}
    for entry in pages.values():
        states[entry["state"]] = states.get(entry["state"], 0) + 1
    live = [e for e in pages.values() if e["state"] != "missing"]
    live += [v for v in (manifest.get("virtual") or {}).values()
             if v.get("state") in ("translated", "needs_review")]  # fmt: skip
    report.units = sum(int(e.get("units", 0)) for e in live)
    report.needs_review_units = sum(int(e.get("needs_review", 0)) for e in live)
    manifest.update(
        work={
            "id": ctx.options.work_id or Path(info.path).stem,
            "input_name": Path(info.path).name,
            "input_kind": info.kind.value,
        },
        languages={"source": ctx.options.source_language, "target": ctx.options.target_language},
        style={"id": ctx.style.id if ctx.style else "neutral", "sha256": ctx.style_digest},
        glossary={**ctx.glossary.to_dict(), "files": ctx.glossary_files},
        engines={
            "ocr": ctx.engine.describe()
            if ctx.engine is not None
            else manifest.get("engines", {}).get("ocr"),
            "translation": ctx.provider.describe()
            if ctx.provider is not None
            else manifest.get("engines", {}).get("translation"),
        },
        settings=ctx.options.to_manifest(),
        reading_order=ctx.options.reading_direction or ctx.config.reading_direction,
        chapters=[{"id": c, "pages": chapters[c]} for c in ordered],
        summary={
            "pages": len([e for e in pages.values() if e["state"] != "missing"]),
            "states": dict(sorted(states.items())),
            "units": report.units,
            "needs_review_units": report.needs_review_units,
        },
        future_states=list(FUTURE_PAGE_STATES),
    )
    manifest.setdefault("history", []).append(
        {
            "at": _now(),
            "processed": len(report.processed),
            "reused": len(report.reused),
            "failed": len(report.failed),
            "missing": len(report.missing),
            "interrupted": report.interrupted,
            "seconds": round(report.seconds, 3),
        }
    )
    manifest["history"] = manifest["history"][-200:]
    _save_manifest(out_dir, manifest)


def _write_exports(ctx: _Context, out_dir: Path, manifest: dict[str, Any]) -> None:
    from mcp_translate_img.translation.virtual_project import virtual_units_of

    pages_data = []
    for chapter in manifest["chapters"]:
        chapter_plain: list[str] = []
        chapter_script: list[str] = []
        for pid in chapter["pages"]:
            entry = manifest["pages"][pid]
            if safe_page_path(entry.get("path")) is None:
                continue
            data = _verified_translation(
                out_dir / f"pages/{entry['path']}.translation.json", entry, pid, entry["path"]
            )
            if data is None or entry.get("translation_analysis_sha256") != entry.get(
                "analysis_sha256"
            ):
                continue  # ausente, adulterada ou de uma análise anterior: não exportar
            pages_data.append({"path": entry["path"], "units": data["units"],
                               "orphans": data.get("orphans", [])})  # fmt: skip
            plain = exporter.plain_text(data["units"])
            _write_text(out_dir, f"exports/{entry['path']}.txt", plain)
            header = f"=== {entry['path']} ==="
            chapter_plain.append(f"{header}\n\n{plain}")
            script = exporter.script_text(data["units"], ctx.style)
            if script is not None:
                chapter_script.append(f"{header}\n{script}")
            for vpid, ventry in sorted((manifest.get("virtual") or {}).items()):
                if (ventry.get("pages") or [None])[0] != pid:
                    continue
                vunits = virtual_units_of(out_dir, manifest, vpid)
                if not vunits:
                    continue
                vheader = f"=== {ventry['path']} (união virtual) ==="
                pages_data.append({"path": ventry["path"], "units": vunits, "orphans": []})
                chapter_plain.append(f"{vheader}\n\n{exporter.plain_text(vunits)}")
                vscript = exporter.script_text(vunits, ctx.style)
                if vscript is not None:
                    chapter_script.append(f"{vheader}\n{vscript}")
        folder = "" if chapter["id"] == "." else f"{chapter['id']}/"
        _write_text(out_dir, f"exports/{folder}capitulo.txt", "\n".join(chapter_plain))
        if chapter_script:
            _write_text(
                out_dir, f"exports/{folder}capitulo.script.txt", "\n\n".join(chapter_script)
            )
    title = str(manifest.get("work", {}).get("id", "obra"))
    _write_text(out_dir, "exports/review-report.md", exporter.review_report(pages_data, title))


def project_status(output: Path) -> dict[str, Any]:
    manifest = load_manifest(output)
    if manifest is None:
        raise InputValidationError(f"{output} não contém um projeto (project.json)")
    pages = manifest.get("pages", {})
    pending = [e["path"] for e in pages.values() if e.get("state") not in
               ("translated", "needs_review", "missing")]  # fmt: skip
    return {
        "work": manifest.get("work"),
        "languages": manifest.get("languages"),
        "style": manifest.get("style"),
        "summary": manifest.get("summary"),
        "chapters": [
            {"id": c["id"], "pages": len(c["pages"])} for c in manifest.get("chapters", [])
        ],
        "pending_or_failed": pending,
        "updated_at": manifest.get("updated_at"),
        "last_run": (manifest.get("history") or [None])[-1],
    }


def options_from_manifest(manifest: dict[str, Any], **overrides: Any) -> ProjectOptions:
    """Reconstrói as opções de uma execução anterior (para ``project resume``)."""
    s = manifest.get("settings") or {}
    base: dict[str, Any] = {
        "target_language": s.get("target_language"),
        "source_language": s.get("source_language"),
        "provider": s.get("provider", "argos"),
        "style_id": s.get("style_id"),
        "ocr_profile": s.get("ocr_profile", "auto"),
        "reading_direction": s.get("reading_direction"),
        "chapter_depth": s.get("chapter_depth"),
        "chapters": tuple(s.get("chapters") or ()),
        "pages": tuple(s.get("pages") or ()),
        "use_memory": bool(s.get("use_memory", True)),
        "work_id": (manifest.get("work") or {}).get("id"),
        # O modo é retomado; servidor e modelo (caminhos locais) vêm da linha de comando.
        # Depois de um fallback, a retomada volta a pedir o modo original.
        "contextual": s.get("contextual_requested") or s.get("contextual", "off"),
        "ocr_second_pass": bool(s.get("ocr_second_pass", True)),
        "virtual_union": bool(s.get("virtual_union", True)),
        "sfx_glossary": bool(s.get("sfx_glossary", True)),
    }
    base.update({k: v for k, v in overrides.items() if v is not None})
    if not base["target_language"]:
        raise TranslationInputError("manifesto sem idioma de destino")
    return ProjectOptions(**base)


def input_hint(output: Path) -> Path | None:
    data = _read_json(output / LOCAL_FILE)
    hint = data.get("input_hint") if data else None
    return Path(hint) if isinstance(hint, str) else None
