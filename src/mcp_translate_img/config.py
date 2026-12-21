"""Configuração da aplicação e perfis de estilo.

``AppConfig`` lê somente variáveis de ambiente com prefixo
``MCP_TRANSLATE_IMG_`` (veja ``.env.example``). Não há leitura automática de
arquivo ``.env`` nem de chaves de API nesta fase.

Perfis de estilo são arquivos YAML (``config/styles/<id>.yaml``). Um perfil é
vinculado a um ``locale`` e só é aceito para esse idioma de destino: as regras
PT-BR v9 não são aplicadas a outras línguas.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from mcp_translate_img.errors import ConfigError, StyleProfileError
from mcp_translate_img.models import normalize_language_tag

logger = logging.getLogger(__name__)

ENV_PREFIX = "MCP_TRANSLATE_IMG_"
_LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_TRUE = {"1", "true", "yes", "on", "sim"}
_FALSE = {"0", "false", "no", "off", "nao", "não", ""}
_KNOWN_TRANSLATORS = ("none",)  # provedores reais chegam na Fase 3
_MAX_STYLE_FILE_BYTES = 1024 * 1024
_STYLE_CASES = ("lower", "upper", "preserve")


def _env_bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(ENV_PREFIX + name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ConfigError(f"{ENV_PREFIX}{name} deve ser booleano (true/false), recebido {raw!r}")


def _env_int(env: Mapping[str, str], name: str, default: int, minimum: int = 1) -> int:
    raw = env.get(ENV_PREFIX + name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip().replace("_", ""))
    except ValueError as exc:
        raise ConfigError(f"{ENV_PREFIX}{name} deve ser inteiro, recebido {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{ENV_PREFIX}{name} deve ser >= {minimum}, recebido {value}")
    return value


def _env_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(ENV_PREFIX + name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip().replace(",", "."))
    except ValueError as exc:
        raise ConfigError(f"{ENV_PREFIX}{name} deve ser número, recebido {raw!r}") from exc


READING_DIRECTIONS = ("ltr", "rtl")


@dataclass(frozen=True, slots=True, kw_only=True)
class AppConfig:
    """Configuração global. Padrões seguros: tudo local, nenhum provedor remoto.

    Limites de ingestão:
      * ``max_input_bytes``: por arquivo (imagem, ZIP ou membro extraído);
      * ``max_total_bytes``: soma de um lote (pasta ou ZIP descompactado, bytes reais);
      * ``max_files``: imagens por lote (e entradas no ZIP);
      * ``max_image_pixels``: largura x altura por imagem.
    """

    log_level: str = "INFO"
    styles_dir: Path | None = None
    translator: str = "none"
    allow_remote_providers: bool = False
    max_image_pixels: int = 64_000_000
    max_input_bytes: int = 200 * 1024 * 1024
    max_files: int = 1000
    max_total_bytes: int = 2 * 1024 * 1024 * 1024
    models_dir: Path | None = None
    ocr_min_score: float = 0.3
    review_score: float = 0.75
    language_min_confidence: float = 0.8
    reading_direction: str = "ltr"
    ocr_threads: int = 0  # 0 = automático: min(4, núcleos lógicos)

    def __post_init__(self) -> None:
        level = self.log_level.upper()
        if level not in _LOG_LEVELS:
            raise ConfigError(f"log_level inválido: {self.log_level!r}; use um de {_LOG_LEVELS}")
        object.__setattr__(self, "log_level", level)
        if self.translator not in _KNOWN_TRANSLATORS:
            raise ConfigError(
                f"tradutor desconhecido: {self.translator!r}; disponíveis nesta versão: "
                f"{', '.join(_KNOWN_TRANSLATORS)}"
            )
        for name in ("max_image_pixels", "max_input_bytes", "max_files", "max_total_bytes"):
            if getattr(self, name) < 1:
                raise ConfigError(f"{name} deve ser positivo")
        for name in ("ocr_min_score", "review_score", "language_min_confidence"):
            if not 0.0 <= getattr(self, name) <= 1.0:
                raise ConfigError(f"{name} deve estar entre 0 e 1")
        if self.ocr_threads < 0:
            raise ConfigError("ocr_threads não pode ser negativo (0 = automático)")
        if self.reading_direction not in READING_DIRECTIONS:
            raise ConfigError(
                f"reading_direction inválido: {self.reading_direction!r}; use ltr ou rtl"
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> AppConfig:
        """Constrói a configuração a partir de variáveis ``MCP_TRANSLATE_IMG_*``."""
        env = os.environ if env is None else env
        styles = env.get(ENV_PREFIX + "STYLES_DIR")
        models = env.get(ENV_PREFIX + "MODELS_DIR")
        defaults = cls()
        # MAX_UNCOMPRESSED_BYTES (v0.1) continua aceito como sinônimo de MAX_TOTAL_BYTES.
        total_name = (
            "MAX_TOTAL_BYTES"
            if env.get(ENV_PREFIX + "MAX_TOTAL_BYTES") is not None
            else "MAX_UNCOMPRESSED_BYTES"
        )
        return cls(
            log_level=env.get(ENV_PREFIX + "LOG_LEVEL", defaults.log_level),
            styles_dir=Path(styles) if styles else None,
            translator=env.get(ENV_PREFIX + "TRANSLATOR", defaults.translator).strip().lower(),
            allow_remote_providers=_env_bool(env, "ALLOW_REMOTE", False),
            max_image_pixels=_env_int(env, "MAX_IMAGE_PIXELS", defaults.max_image_pixels),
            max_input_bytes=_env_int(env, "MAX_INPUT_BYTES", defaults.max_input_bytes),
            max_files=_env_int(env, "MAX_FILES", defaults.max_files),
            max_total_bytes=_env_int(env, total_name, defaults.max_total_bytes),
            models_dir=Path(models) if models else None,
            ocr_min_score=_env_float(env, "OCR_MIN_SCORE", defaults.ocr_min_score),
            review_score=_env_float(env, "REVIEW_SCORE", defaults.review_score),
            language_min_confidence=_env_float(
                env, "LANGUAGE_MIN_CONFIDENCE", defaults.language_min_confidence
            ),
            ocr_threads=_env_int(env, "OCR_THREADS", defaults.ocr_threads, minimum=0),
            reading_direction=env.get(ENV_PREFIX + "READING_DIRECTION", defaults.reading_direction)
            .strip()
            .lower(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "log_level": self.log_level,
            "styles_dir": str(self.styles_dir) if self.styles_dir else None,
            "translator": self.translator,
            "allow_remote_providers": self.allow_remote_providers,
            "max_image_pixels": self.max_image_pixels,
            "max_input_bytes": self.max_input_bytes,
            "max_files": self.max_files,
            "max_total_bytes": self.max_total_bytes,
            "models_dir": str(self.models_dir) if self.models_dir else None,
            "ocr_min_score": self.ocr_min_score,
            "review_score": self.review_score,
            "language_min_confidence": self.language_min_confidence,
            "reading_direction": self.reading_direction,
            "ocr_threads": self.ocr_threads,
        }


# --------------------------------------------------------------------------- estilos


@dataclass(frozen=True, slots=True, kw_only=True)
class StyleProfile:
    """Perfil de estilo de tradução/renderização, vinculado a um idioma de destino."""

    id: str
    locale: str
    case: str = "preserve"
    prefer: dict[str, str] = field(default_factory=dict)
    glossary: dict[str, tuple[str, ...]] = field(default_factory=dict)
    context_terms: dict[str, tuple[str, ...]] = field(default_factory=dict)
    rendering: dict[str, Any] = field(default_factory=dict)
    metadata_tags: dict[str, str | None] = field(default_factory=dict)
    rules: dict[str, Any] = field(default_factory=dict)
    source_path: Path | None = None

    def is_compatible_with(self, target_language: str) -> bool:
        """Verdadeiro somente quando o idioma de destino é exatamente o ``locale`` do perfil."""
        return normalize_language_tag(target_language) == self.locale

    @property
    def protected_terms(self) -> frozenset[str]:
        """Todos os termos do glossário protegido, em minúsculas."""
        return frozenset(t.lower() for terms in self.glossary.values() for t in terms)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any], source_path: Path | None = None) -> StyleProfile:
        where = f" em {source_path}" if source_path else ""
        if not isinstance(data, Mapping):
            raise StyleProfileError(f"perfil de estilo{where} deve ser um mapeamento YAML")
        for key in ("id", "locale"):
            if not isinstance(data.get(key), str) or not data[key].strip():
                raise StyleProfileError(f"perfil de estilo{where} sem campo obrigatório '{key}'")
        try:
            locale = normalize_language_tag(data["locale"])
        except ValueError as exc:
            raise StyleProfileError(f"locale inválido{where}: {exc}") from exc

        case = data.get("case", "preserve")
        if case not in _STYLE_CASES:
            raise StyleProfileError(f"case inválido{where}: {case!r}; use um de {_STYLE_CASES}")

        prefer = data.get("prefer") or {}
        if not isinstance(prefer, Mapping) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in prefer.items()
        ):
            raise StyleProfileError(f"'prefer'{where} deve mapear texto → texto")

        glossary: dict[str, tuple[str, ...]] = {}
        context_terms: dict[str, tuple[str, ...]] = {}
        raw_glossary = data.get("glossary") or {}
        if not isinstance(raw_glossary, Mapping):
            raise StyleProfileError(f"'glossary'{where} deve ser um mapeamento")
        for group, terms in raw_glossary.items():
            if group == "context_terms":
                if not isinstance(terms, Mapping):
                    raise StyleProfileError(f"'glossary.context_terms'{where} deve ser mapeamento")
                context_terms = {str(k): _as_str_tuple(v, where) for k, v in terms.items()}
            else:
                glossary[str(group)] = _as_str_tuple(terms, where)

        rendering = data.get("rendering") or {}
        tags = data.get("metadata_tags") or {}
        if not isinstance(rendering, Mapping) or not isinstance(tags, Mapping):
            raise StyleProfileError(f"'rendering' e 'metadata_tags'{where} devem ser mapeamentos")

        known = {"id", "locale", "case", "prefer", "glossary", "rendering", "metadata_tags"}
        rules = {k: v for k, v in data.items() if k not in known}
        return cls(
            id=data["id"].strip(),
            locale=locale,
            case=case,
            prefer=dict(prefer),
            glossary=glossary,
            context_terms=context_terms,
            rendering=dict(rendering),
            metadata_tags={str(k): (None if v is None else str(v)) for k, v in tags.items()},
            rules=rules,
            source_path=source_path,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "locale": self.locale,
            "case": self.case,
            "prefer": dict(self.prefer),
            "glossary": {k: list(v) for k, v in self.glossary.items()},
            "context_terms": {k: list(v) for k, v in self.context_terms.items()},
            "rendering": dict(self.rendering),
            "metadata_tags": dict(self.metadata_tags),
            "rules": dict(self.rules),
            "source_path": str(self.source_path) if self.source_path else None,
        }


def _as_str_tuple(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise StyleProfileError(f"termos do glossário{where} devem ser lista de textos")
    return tuple(value)


def style_search_dirs(config: AppConfig | None = None) -> list[Path]:
    """Diretórios de perfis em ordem de prioridade.

    1. ``AppConfig.styles_dir`` / ``MCP_TRANSLATE_IMG_STYLES_DIR``;
    2. perfis embutidos no pacote instalado (wheel);
    3. ``config/styles`` do checkout do código-fonte (instalação editável).
    """
    config = config or AppConfig()
    dirs: list[Path] = []
    if config.styles_dir is not None:
        dirs.append(config.styles_dir)
    packaged = resources.files("mcp_translate_img").joinpath("_data", "styles")
    if isinstance(packaged, Path) and packaged.is_dir():
        dirs.append(packaged)
    source_checkout = Path(__file__).resolve().parents[2] / "config" / "styles"
    if source_checkout.is_dir() and source_checkout not in dirs:
        dirs.append(source_checkout)
    return dirs


def list_styles(config: AppConfig | None = None) -> dict[str, Path]:
    """Mapeia id de perfil → arquivo. Diretórios anteriores têm prioridade."""
    found: dict[str, Path] = {}
    for directory in style_search_dirs(config):
        if not directory.is_dir():
            logger.warning("diretório de estilos inexistente: %s", directory)
            continue
        for path in sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.yml")):
            found.setdefault(path.stem, path)
    return found


def load_style_file(path: Path) -> StyleProfile:
    """Carrega e valida um perfil YAML. O ``id`` precisa coincidir com o nome do arquivo."""
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise StyleProfileError(f"não foi possível ler o perfil {path}: {exc}") from exc
    if size > _MAX_STYLE_FILE_BYTES:
        raise StyleProfileError(f"perfil {path} excede {_MAX_STYLE_FILE_BYTES} bytes")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise StyleProfileError(f"perfil {path} inválido: {exc}") from exc
    profile = StyleProfile.from_mapping(data, source_path=path)
    if profile.id != path.stem:
        raise StyleProfileError(
            f"id do perfil ({profile.id!r}) difere do nome do arquivo ({path.stem!r})"
        )
    return profile


def load_style(
    style_id: str,
    target_language: str | None = None,
    config: AppConfig | None = None,
) -> StyleProfile:
    """Carrega um perfil por id e, se ``target_language`` for dado, exige compatibilidade."""
    styles = list_styles(config)
    if style_id not in styles:
        available = ", ".join(sorted(styles)) or "nenhum"
        raise StyleProfileError(
            f"perfil de estilo {style_id!r} não encontrado (disponíveis: {available})"
        )
    profile = load_style_file(styles[style_id])
    if target_language is not None and not profile.is_compatible_with(target_language):
        raise StyleProfileError(
            f"perfil {profile.id!r} é exclusivo de {profile.locale} e não pode ser usado "
            f"para {normalize_language_tag(target_language)}"
        )
    return profile
