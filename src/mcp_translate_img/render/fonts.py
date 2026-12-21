"""Gerenciamento de fontes (Ordem 004, §12).

Fontes aceitas, nesta ordem de confiança:

* **embutidas** no projeto (``assets/fonts``; licença OFL-1.1, verificada e
  registrada em ``BUNDLED`` com SHA-256): Comic Neue, Bangers e Noto Sans;
* **do usuário**: ``file:<caminho>`` num perfil ou ``--font`` (o usuário
  responde pela licença; o arquivo é validado e o SHA-256 registrado);
* **do sistema**: ``system:<nome do arquivo>`` procurado só nas pastas de
  fontes padrão do sistema operacional (nunca é copiado nem distribuído).

Para cada texto, a cadeia de fontes do perfil é percorrida e a primeira que
cobre **todos** os caracteres é usada (cobertura pela tabela ``cmap``). Se
nenhuma cobre, a unidade fica com ``missing_glyphs`` e não é renderizada.
Para japonês, coreano e chinês o gerenciador procura fontes CJK do sistema
(Noto Sans CJK/JP/KR/SC, Meiryo, Malgun Gothic, Microsoft YaHei...).

Sem libraqm, o Pillow usa layout básico: sem shaping complexo (árabe,
hebraico, índicas) nem bidi. Essas escritas **não** são suportadas.
"""

from __future__ import annotations

import hashlib
import os
import sys
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

from PIL import ImageFont

from mcp_translate_img.errors import InputValidationError
from mcp_translate_img.safe_output import path_kind

MAX_FONT_BYTES = 64 * 1024 * 1024
_FONT_SUFFIXES = (".ttf", ".otf", ".ttc", ".otc")
_GOOGLE_FONTS = "https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl"


@dataclass(frozen=True, slots=True)
class BundledFont:
    id: str
    file: str  # relativo a assets/fonts
    family: str
    sha256: str
    size: int
    license: str
    copyright: str
    source: str


BUNDLED: dict[str, BundledFont] = {
    f.id: f
    for f in (
        BundledFont(
            "comic-neue-regular", "comic-neue/ComicNeue-Regular.ttf", "Comic Neue",
            "a0ee5a37c8b27c4db0700137d928598b1e23b0089e1546a8961909176b779360", 57_248,
            "OFL-1.1", "Copyright 2014 The Comic Neue Project Authors",
            f"{_GOOGLE_FONTS}/comicneue",
        ),
        BundledFont(
            "comic-neue-bold", "comic-neue/ComicNeue-Bold.ttf", "Comic Neue",
            "3e7e5fccfd7e0788f317b43312151c1bd5cf058c9697a8d83eac3939050bd61e", 55_716,
            "OFL-1.1", "Copyright 2014 The Comic Neue Project Authors",
            f"{_GOOGLE_FONTS}/comicneue",
        ),
        BundledFont(
            "bangers", "bangers/Bangers-Regular.ttf", "Bangers",
            "4160a7311de9342674cce9160cde9fcbb30f48190397d86ff1b70b455af65824", 93_148,
            "OFL-1.1", "Copyright 2010 The Bangers Project Authors",
            f"{_GOOGLE_FONTS}/bangers",
        ),
        BundledFont(
            "noto-sans", "noto-sans/NotoSans[wdth,wght].ttf", "Noto Sans",
            "bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d", 2_049_096,
            "OFL-1.1", "Copyright 2022 The Noto Project Authors",
            f"{_GOOGLE_FONTS}/notosans",
        ),
    )
}  # fmt: skip

#: Fontes CJK procuradas no sistema (nunca distribuídas pelo projeto).
SYSTEM_CJK: dict[str, tuple[str, ...]] = {
    "ja": ("NotoSansJP-Regular.ttf", "NotoSansCJK-Regular.ttc", "meiryo.ttc", "YuGothM.ttc",
           "msgothic.ttc"),
    "ko": ("NotoSansKR-Regular.ttf", "NotoSansCJK-Regular.ttc", "malgun.ttf"),
    "zh": ("NotoSansSC-Regular.ttf", "NotoSansCJK-Regular.ttc", "msyh.ttc", "simsun.ttc"),
    "zh-Hant": ("NotoSansTC-Regular.ttf", "NotoSansCJK-Regular.ttc", "msjh.ttc", "mingliu.ttc"),
}  # fmt: skip


class FontError(InputValidationError):
    """Fonte ausente, inválida, adulterada ou sem os glifos necessários."""


@dataclass(frozen=True, slots=True)
class FontSource:
    ref: str  # como foi pedida (ex.: "comic-neue-bold", "system:msgothic.ttc")
    path: Path
    name: str  # nome do arquivo (sem caminho absoluto)
    sha256: str
    origin: str  # bundled | user | system
    license: str
    family: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "file": self.name,
            "sha256": self.sha256,
            "origin": self.origin,
            "license": self.license,
            "family": self.family,
        }


def bundled_dir() -> Path:
    packaged = resources.files("mcp_translate_img").joinpath("_data", "fonts")
    if isinstance(packaged, Path) and packaged.is_dir():
        return packaged
    return Path(__file__).resolve().parents[3] / "assets" / "fonts"


def system_font_dirs() -> list[Path]:
    dirs: list[Path] = []
    if sys.platform == "win32":
        windir = Path(os.environ.get("WINDIR", "C:/Windows"))
        dirs.append(windir / "Fonts")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        dirs += [Path("/System/Library/Fonts"), Path("/Library/Fonts")]
    else:
        dirs += [Path("/usr/share/fonts"), Path("/usr/local/share/fonts")]
    return [d for d in dirs if d.is_dir()]


def _find_system(name: str) -> Path | None:
    if Path(name).name != name or not name.lower().endswith(_FONT_SUFFIXES):
        raise FontError(f"nome de fonte do sistema inválido: {name!r}")
    for folder in system_font_dirs():
        direct = folder / name
        if direct.is_file():
            return direct
        if sys.platform != "win32":
            for found in folder.rglob(name):
                return found
    return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


@lru_cache(maxsize=64)
def _cmap(path: str, mtime_ns: int) -> frozenset[int]:
    from fontTools.ttLib import TTCollection, TTFont

    try:
        if path.lower().endswith((".ttc", ".otc")):
            font = TTCollection(path, lazy=True).fonts[0]
        else:
            font = TTFont(path, lazy=True)
        cmap = font.getBestCmap() or {}
    except Exception as exc:  # fontTools levanta vários tipos para arquivos inválidos
        raise FontError(f"fonte inválida ({Path(path).name}): {exc}") from exc
    return frozenset(cmap)


def coverage(source: FontSource) -> frozenset[int]:
    return _cmap(str(source.path), source.path.stat().st_mtime_ns)


def missing_chars(source: FontSource, text: str) -> list[str]:
    cmap = coverage(source)
    out = []
    for ch in dict.fromkeys(text):
        if ch.isspace() or unicodedata.category(ch) in ("Cc", "Cf", "Mn"):
            continue
        if ord(ch) not in cmap:
            out.append(ch)
    return out


class FontManager:
    """Resolve referências de fonte, valida arquivos e escolhe fontes por cobertura."""

    def __init__(self, user_fonts: dict[str, Path] | None = None) -> None:
        self._user = dict(user_fonts or {})
        self._cache: dict[str, FontSource] = {}
        self._loaded: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}

    def resolve(self, ref: str) -> FontSource:
        if ref in self._cache:
            return self._cache[ref]
        source = self._resolve(ref)
        self._cache[ref] = source
        return source

    def _resolve(self, ref: str) -> FontSource:
        if ref in BUNDLED:
            spec = BUNDLED[ref]
            path = bundled_dir().joinpath(*spec.file.split("/"))
            digest = self._check_file(path)
            if digest != spec.sha256:
                raise FontError(f"fonte embutida {ref} adulterada (SHA-256 diferente)")
            return FontSource(ref, path, path.name, digest, "bundled", spec.license, spec.family)
        if ref.startswith("system:"):
            path_found = _find_system(ref.removeprefix("system:"))
            if path_found is None:
                raise FontError(f"fonte do sistema não encontrada: {ref}")
            digest = self._check_file(path_found)
            return FontSource(ref, path_found, path_found.name, digest, "system",
                              "do sistema (não distribuída)", path_found.stem)  # fmt: skip
        if ref.startswith("file:") or ref in self._user:
            path = self._user.get(ref) or Path(ref.removeprefix("file:"))
            digest = self._check_file(path)
            return FontSource(ref, path, path.name, digest, "user",
                              "fornecida pelo usuário", path.stem)  # fmt: skip
        raise FontError(f"fonte desconhecida: {ref!r}")

    @staticmethod
    def _check_file(path: Path) -> str:
        if path.suffix.lower() not in _FONT_SUFFIXES:
            raise FontError(f"{path.name}: extensão de fonte não aceita")
        if path_kind(path) != "file":
            raise FontError(f"{path.name}: fonte ausente ou não é arquivo comum")
        size = path.stat().st_size
        if not 100 <= size <= MAX_FONT_BYTES:
            raise FontError(f"{path.name}: tamanho de fonte inválido ({size} bytes)")
        return _sha256(path)

    def load(self, source: FontSource, size: int) -> ImageFont.FreeTypeFont:
        key = (source.ref, size)
        if key not in self._loaded:
            try:
                self._loaded[key] = ImageFont.truetype(str(source.path), size)
            except OSError as exc:
                raise FontError(f"fonte inválida ({source.name}): {exc}") from exc
        return self._loaded[key]

    def choose(
        self, chain: list[str], text: str, language: str | None = None
    ) -> tuple[FontSource | None, list[str], list[str]]:
        """Primeira fonte da cadeia que cobre todo o texto.

        Devolve ``(fonte, caracteres ausentes, avisos)``; ``fonte`` é ``None`` se
        nenhuma cobrir tudo.
        """
        refs = list(chain)
        base = (language or "").split("-")[0]
        key = "zh-Hant" if language in ("zh-Hant", "zh-TW") else base
        refs += [f"system:{n}" for n in SYSTEM_CJK.get(key, ())]
        if not any(r.startswith("system:") for r in chain):
            # Último recurso: fontes CJK do sistema (cobrem ideogramas e também símbolos
            # como ♥ ♪ →). A fonte vale para o texto inteiro e fica registrada (origem
            # "system"); sem nenhuma, a unidade fica com missing_glyphs.
            for names in SYSTEM_CJK.values():
                refs += [f"system:{n}" for n in names]
        warnings: list[str] = []
        best: list[str] | None = None
        for ref in dict.fromkeys(refs):
            try:
                source = self.resolve(ref)
                missing = missing_chars(source, text)
            except FontError as exc:
                if not ref.startswith("system:"):
                    warnings.append(str(exc))
                continue
            if not missing:
                return source, [], warnings
            if best is None or len(missing) < len(best):
                best = missing
        return None, best or [], warnings
