"""Perfis visuais de renderização (Ordem 004, §12-§14).

Um perfil define fontes por tipo de fala, tamanhos, espaçamentos, caixa do
texto, cores e contornos. Ficam em ``config/render/<id>.yaml`` (embutidos no
wheel em ``_data/render``) ou numa pasta indicada pelo usuário. O perfil
``neutral`` não aplica regras de nenhum idioma; ``pt-BR-v9`` codifica as
regras visuais do manual v9 (minúsculas preservadas, marcadores ``#..#`` e
``&..&`` tratados como metadados e nunca impressos).

Configuração em três níveis, do mais geral ao mais específico:
perfil (global) → ``overrides`` da obra (arquivo YAML do usuário) → correção
manual por unidade (``visual-review.json``).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from mcp_translate_img.errors import InputValidationError

KINDS = ("speech", "shout", "thought", "narration", "sfx", "sign", "no_bubble")
CASES = ("keep", "upper", "lower")
ALIGNS = ("center", "left", "right")
MAX_PROFILE_BYTES = 256 * 1024


class RenderProfileError(InputValidationError):
    """Perfil visual ausente ou inválido."""


@dataclass(frozen=True)
class RenderProfile:
    id: str
    description: str = ""
    fonts: dict[str, tuple[str, ...]] = field(default_factory=dict)
    min_size: int = 11
    max_size: int = 64
    max_size_ratio: float = 1.35  # tamanho máximo relativo à altura da linha original
    line_spacing: float = 1.08
    letter_spacing: float = 0.0  # em px por caractere
    align: str = "center"
    case: str = "keep"
    hyphenate: bool = False  # só quebra em hífens já existentes
    #: 004-D §31: sem caber, tenta espaçamento apertado (marcado para revisão).
    tight_fallback: bool = True
    color: str = "auto"  # auto | #rrggbb
    stroke: str = "auto"  # auto | none | always
    stroke_ratio: float = 0.09
    min_contrast: float = 4.5
    strip_markers: tuple[str, ...] = ()  # pares "#…#", "&…&" tratados como metadados
    shout_scale: float = 1.0
    vertical_languages: tuple[str, ...] = ("ja", "zh", "zh-Hant")

    def chain(self, kind: str) -> list[str]:
        return list(self.fonts.get(kind) or self.fonts.get("speech") or ("noto-sans",))

    def digest(self) -> str:
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        raw = json.dumps(data, sort_keys=True, ensure_ascii=False, default=list).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "sha256": self.digest()}

    def merged(self, overrides: Mapping[str, Any]) -> RenderProfile:
        return replace(self, **_parse_fields(overrides, f"overrides de {self.id}"))


def _parse_fields(data: Mapping[str, Any], where: str) -> dict[str, Any]:
    known = {f.name: f for f in fields(RenderProfile)}
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key == "id":
            continue
        if key not in known:
            raise RenderProfileError(f"{where}: chave desconhecida {key!r}")
        if key == "fonts":
            if not isinstance(value, Mapping) or not all(
                k in KINDS and isinstance(v, list) and all(isinstance(x, str) for x in v)
                for k, v in value.items()
            ):
                raise RenderProfileError(f"{where}: 'fonts' deve mapear tipos {KINDS} a listas")
            out[key] = {k: tuple(v) for k, v in value.items()}
        elif key in ("strip_markers", "vertical_languages"):
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                raise RenderProfileError(f"{where}: {key!r} deve ser lista de textos")
            out[key] = tuple(value)
        elif key in ("min_size", "max_size"):
            if not isinstance(value, int) or isinstance(value, bool) or not 4 <= value <= 400:
                raise RenderProfileError(f"{where}: {key} deve ser inteiro entre 4 e 400")
            out[key] = value
        elif key in ("max_size_ratio", "line_spacing", "letter_spacing", "stroke_ratio",
                     "min_contrast", "shout_scale"):  # fmt: skip
            if (
                not isinstance(value, int | float)
                or isinstance(value, bool)
                or not (-20 <= value <= 50)
            ):
                raise RenderProfileError(f"{where}: {key} deve ser número")
            out[key] = float(value)
        elif key in ("hyphenate", "tight_fallback"):
            if not isinstance(value, bool):
                raise RenderProfileError(f"{where}: {key} deve ser booleano")
            out[key] = value
        else:
            allowed = {"case": CASES, "align": ALIGNS, "stroke": ("auto", "none", "always")}
            if not isinstance(value, str) or (key in allowed and value not in allowed[key]):
                raise RenderProfileError(f"{where}: valor inválido para {key}: {value!r}")
            if key == "color" and value != "auto" and parse_color(value) is None:
                raise RenderProfileError(f"{where}: cor inválida {value!r}")
            out[key] = value
    for marker in out.get("strip_markers", ()):
        if len(marker) != 1 or marker.isalnum() or marker.isspace():
            raise RenderProfileError(f"{where}: marcador deve ser um único símbolo: {marker!r}")
    return out


def parse_color(value: str) -> tuple[int, int, int] | None:
    text = value.strip().lstrip("#")
    if len(text) != 6:
        return None
    try:
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except ValueError:
        return None


def profile_from_mapping(data: Any, where: str) -> RenderProfile:
    if not isinstance(data, Mapping) or not isinstance(data.get("id"), str):
        raise RenderProfileError(f"{where}: perfil visual sem 'id'")
    parsed = _parse_fields(data, where)
    profile = RenderProfile(id=str(data["id"]), **parsed)
    if profile.min_size > profile.max_size:
        raise RenderProfileError(f"{where}: min_size maior que max_size")
    return profile


def _read_yaml(path: Path) -> Any:
    try:
        if path.stat().st_size > MAX_PROFILE_BYTES:
            raise RenderProfileError(f"{path.name}: arquivo grande demais")
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise RenderProfileError(f"{path.name}: ilegível: {exc}") from exc


def profile_dirs(extra: Path | None = None) -> list[Path]:
    dirs = [extra] if extra is not None else []
    packaged = resources.files("mcp_translate_img").joinpath("_data", "render")
    if isinstance(packaged, Path) and packaged.is_dir():
        dirs.append(packaged)
    checkout = Path(__file__).resolve().parents[3] / "config" / "render"
    if checkout.is_dir() and checkout not in dirs:
        dirs.append(checkout)
    return dirs


def load_profile(
    profile_id: str, *, extra_dir: Path | None = None, overrides: Path | None = None
) -> RenderProfile:
    if not profile_id or Path(profile_id).name != profile_id or profile_id.startswith("."):
        raise RenderProfileError(f"id de perfil visual inválido: {profile_id!r}")
    for folder in profile_dirs(extra_dir):
        path = folder / f"{profile_id}.yaml"
        if path.is_file():
            profile = profile_from_mapping(_read_yaml(path), path.name)
            if profile.id != profile_id:
                raise RenderProfileError(f"{path.name}: id {profile.id!r} difere do nome")
            break
    else:
        raise RenderProfileError(f"perfil visual {profile_id!r} não encontrado")
    if overrides is not None:
        data = _read_yaml(overrides)
        if not isinstance(data, Mapping):
            raise RenderProfileError(f"{overrides.name}: mapeamento esperado")
        profile = profile.merged(data)
    return profile


def read_overrides(path: Path) -> dict[str, Any]:
    """Sobreposições de perfil (YAML), validadas pelos mesmos campos do perfil."""
    data = _read_yaml(path)
    if not isinstance(data, Mapping):
        raise RenderProfileError(f"{path.name}: mapeamento esperado")
    _parse_fields(data, f"overrides em {path.name}")
    loaded: dict[str, Any] = json.loads(json.dumps(dict(data), ensure_ascii=False, default=list))
    return loaded


def profile_for(target_language: str | None, style_id: str | None) -> str:
    """Perfil visual padrão: o de mesmo id do estilo de tradução, se existir; senão neutro."""
    if style_id and style_id != "neutral":
        for folder in profile_dirs():
            if (folder / f"{style_id}.yaml").is_file():
                return style_id
    return "neutral"
