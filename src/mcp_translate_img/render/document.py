"""``render.json``, chave de validade e gravação dos resultados de uma página.

Formato ``mcp-translate-img/render`` versão ``1.0`` (docs/JSON_FORMATS.md).
Nenhum caminho absoluto é gravado: só nomes relativos à pasta de saída.

Gravação por página: imagem final e camadas opcionais primeiro (troca
atômica de cada arquivo), ``render.json`` por último. O ``render.json`` traz
o SHA-256 de cada arquivo; uma interrupção entre as trocas deixa um
``render.json`` antigo que não confere com a imagem nova, e a página é
refeita na próxima execução (``verify_render``). Nada é reutilizado sem
conferir os hashes.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

import cv2
import numpy as np
import PIL
from PIL import Image

from mcp_translate_img.errors import OutputSafetyError, TranslationInputError
from mcp_translate_img.render.bubbles import BUBBLE_SCHEMA_VERSION
from mcp_translate_img.render.bubbles import METHOD as BUBBLE_METHOD
from mcp_translate_img.render.fonts import FontError, FontManager
from mcp_translate_img.render.page import (
    PageRender,
    RenderOptions,
    compare_image,
    diagnostic_bubbles,
    diagnostic_masks,
    diagnostic_ocr,
)
from mcp_translate_img.render.raster import Raster, encode_png
from mcp_translate_img.render.validate import check_png_roundtrip
from mcp_translate_img.safe_output import (
    BACKUP_NAMES,
    atomic_replace_file,
    keep_backup,
    path_kind,
    sha256_of,
)

RENDER_SCHEMA = "mcp-translate-img/render"
RENDER_VERSION = "1.0"
# Muda quando a lógica visual muda (invalida o cache).
RENDER_ENGINE_VERSION = "phase6-texto-editado"


@dataclass(frozen=True)
class PageSpec:
    """Página de um translation.json (formato do projeto ou do comando translate)."""

    id: str
    path: str
    chapter: str
    sha256: str
    width: int | None
    height: int | None
    units: list[dict[str, Any]]


def translation_pages(doc: Mapping[str, Any]) -> list[PageSpec]:
    if (
        doc.get("schema") != "mcp-translate-img/translation"
        or str(doc.get("schema_version", "")).split(".")[0] != "1"
    ):
        raise TranslationInputError("translation.json com esquema incompatível")
    raw_pages: list[tuple[Mapping[str, Any], Any]] = []
    if isinstance(doc.get("page"), Mapping):
        raw_pages.append((doc["page"], doc.get("units")))
    elif isinstance(doc.get("pages"), list):
        raw_pages += [(p, p.get("units")) for p in doc["pages"] if isinstance(p, Mapping)]
    else:
        raise TranslationInputError("translation.json sem páginas")
    out = []
    for page, units in raw_pages:
        pid, path, sha = page.get("id"), page.get("path"), page.get("sha256")
        if not (isinstance(pid, str) and isinstance(path, str) and isinstance(sha, str)):
            raise TranslationInputError("página sem id, caminho ou SHA-256")
        if not isinstance(units, list) or not all(isinstance(u, dict) for u in units):
            raise TranslationInputError(f"página {pid}: 'units' inválido")
        w, h = page.get("width"), page.get("height")
        out.append(PageSpec(
            pid, path, str(page.get("chapter") or "."), sha,
            w if isinstance(w, int) and not isinstance(w, bool) else None,
            h if isinstance(h, int) and not isinstance(h, bool) else None,
            units,
        ))  # fmt: skip
    return out


def _digest(data: Any) -> str:
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def font_identity(
    options: RenderOptions, fonts: FontManager, extra: Sequence[str] = ()
) -> list[Any]:
    refs = sorted({r for chain in options.profile.fonts.values() for r in chain} | set(extra))
    out: list[Any] = []
    for ref in refs:
        try:
            out.append([ref, fonts.resolve(ref).sha256])
        except FontError:
            out.append([ref, None])
    return out


def render_key_components(
    *,
    image_sha256: str,
    units: Sequence[Mapping[str, Any]],
    analysis_digest: str | None,
    visual_review: Mapping[str, Any] | None,
    options: RenderOptions,
    fonts: FontManager,
    virtual: Sequence[Mapping[str, str]] = (),
) -> dict[str, Any]:
    """Componentes da chave de validade, gravados no ``render.json``.

    A exportação recalcula cada componente a partir do estado atual. Assim,
    detecta renderização obsoleta: tradução, revisão visual, fontes, perfil,
    modelo ou motor diferentes dos usados.
    """
    override_fonts = [
        str(u.get("font"))
        for u in ((visual_review or {}).get("units") or {}).values()
        if isinstance(u, Mapping) and u.get("font")
    ]
    return {
        "engine": RENDER_ENGINE_VERSION,
        "image": image_sha256,
        "units": _digest(list(units)),
        "analysis": analysis_digest,
        "visual_review": _digest(visual_review or {}),
        "profile": {
            **options.profile.to_dict(),
            "overridden": options.profile_overridden,
            "overrides": dict(options.profile_overrides),
        },
        "fonts": font_identity(options, fonts, override_fonts),
        "inpainting": options.inpainting.describe() if options.inpainting else None,
        "clean_method": options.clean_method,
        "include_unreviewed": options.include_unreviewed,
        "layers": sorted(options.layers),
        # 004-C: partes de unidades virtuais oferecidas a esta imagem (id + digest).
        **({"virtual": sorted((dict(v) for v in virtual), key=lambda v: v["id"])}
           if virtual else {}),
    }  # fmt: skip


def key_from_components(comps: Mapping[str, Any]) -> str:
    return _digest(dict(comps))


def render_key(
    *,
    image_sha256: str,
    units: Sequence[Mapping[str, Any]],
    analysis_digest: str | None,
    visual_review: Mapping[str, Any] | None,
    options: RenderOptions,
    fonts: FontManager,
) -> str:
    """Chave de validade: muda se qualquer entrada visual relevante mudar."""
    return key_from_components(render_key_components(
        image_sha256=image_sha256, units=units, analysis_digest=analysis_digest,
        visual_review=visual_review, options=options, fonts=fonts,
    ))  # fmt: skip


def components() -> dict[str, str]:
    return {
        "engine": RENDER_ENGINE_VERSION,
        "bubbles": f"{BUBBLE_METHOD} (schema {BUBBLE_SCHEMA_VERSION})",
        "opencv": str(cv2.__version__),
        "numpy": str(np.__version__),
        "pillow": str(PIL.__version__),
    }


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def real_relative_path(root: Path, rel: Any) -> Path | None:
    """``root/rel`` se ``rel`` for relativo e seguro e cada pasta intermediária for
    pasta comum (sem link, junction ou reparse point); senão ``None``."""
    if not isinstance(rel, str) or not rel or "\\" in rel:
        return None
    pure = PurePosixPath(rel)
    if pure.is_absolute() or any(p in ("", ".", "..") for p in pure.parts) or ":" in rel:
        return None
    current = root
    for part in pure.parts[:-1]:
        current = current / part
        if path_kind(current) != "dir":
            return None
    return current / pure.parts[-1]


def write_file(root: Path, rel: str, data: bytes) -> str:
    """Troca atômica de ``root/rel`` (subpastas reais criadas; links recusados)."""
    parts = PurePosixPath(rel).parts
    if not parts or any(p in ("", ".", "..") for p in parts) or PurePosixPath(rel).is_absolute():
        raise OutputSafetyError(f"caminho de saída inválido: {rel!r}")
    current = root
    for part in parts[:-1]:
        current = current / part
        kind = path_kind(current)
        if kind == "missing":
            current.mkdir()
        elif kind != "dir":
            raise OutputSafetyError(f"{current} existe e não é pasta comum; nada foi gravado")
    target = current / parts[-1]
    if path_kind(target) not in ("missing", "file"):
        raise OutputSafetyError(f"{target} não é arquivo comum; nada foi gravado")

    def write(out: BinaryIO) -> None:
        out.write(data)

    if len(parts) == 1 and parts[0] in BACKUP_NAMES:
        keep_backup(target)
    atomic_replace_file(target, write)
    return hashlib.sha256(data).hexdigest()


def cut_rows(pixels: Any, cuts: Sequence[tuple[int, int]]) -> Any:
    """Remove as faixas horizontais ``[y0, y1)`` (largura inteira) de uma imagem."""
    if not cuts:
        return pixels
    import numpy as np

    keep = np.ones(pixels.shape[0], dtype=bool)
    for y0, y1 in cuts:
        keep[y0:y1] = False
    return pixels[keep]


def build_outputs(
    raster: Raster,
    result: PageRender,
    options: RenderOptions,
    cuts: Sequence[tuple[int, int]] = (),
) -> tuple[bytes | None, dict[str, bytes], list[str]]:
    """Bytes da imagem final e das camadas pedidas; confere o PNG sem perdas.

    ``cuts``: faixas cortadas pela pessoa, aplicadas só na imagem final e DEPOIS da
    verificação de pixels (feita na página inteira, contra o original).
    """
    problems: list[str] = []
    final_png: bytes | None = None
    if result.state != "failed":
        final = cut_rows(result.final, cuts)
        final_png = encode_png(raster, final)
        problems += check_png_roundtrip(final_png, final, raster.mode)
        if problems:
            final_png = None
    layers: dict[str, bytes] = {}
    wanted = options.layers
    if "original" in wanted:
        layers["original"] = encode_png(raster, raster.pixels)
    if "clean" in wanted:
        layers["clean"] = encode_png(raster, result.clean)
    if "text" in wanted:
        layers["text"] = _png(result.text_layer)
    if "masks" in wanted:
        layers["masks"] = _png(diagnostic_masks(result))
    if "bubbles" in wanted:
        layers["bubbles"] = _png(diagnostic_bubbles(raster, result))
    if "ocr" in wanted:
        layers["ocr"] = _png(diagnostic_ocr(raster, result))
    if "compare" in wanted:
        layers["compare"] = _png(compare_image(raster, result.final))
    return final_png, layers, problems


def render_document(
    *,
    spec: PageSpec,
    raster: Raster,
    result: PageRender,
    key: str,
    options: RenderOptions,
    inputs: Mapping[str, Any],
    output: Mapping[str, Any] | None,
    layers: Mapping[str, Any],
    problems: Sequence[str],
    key_components: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    state = "failed" if problems else result.state
    return {
        "schema": RENDER_SCHEMA,
        "schema_version": RENDER_VERSION,
        "created_at": _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds"),
        "components": components(),
        "render_key": key,
        "key_components": dict(key_components) if key_components else None,
        "page": {
            "id": spec.id,
            "path": spec.path,
            "chapter": spec.chapter,
            "sha256": raster.sha256,
            "width": raster.width,
            "height": raster.height,
            "mode": raster.mode,
            "conversions": raster.conversions,
            "exif_orientation": raster.exif_orientation,
            "icc_profile": raster.icc_profile is not None,
        },
        "inputs": dict(inputs),
        "settings": {
            "profile": options.profile.to_dict(),
            "clean_method": options.clean_method,
            "include_unreviewed": options.include_unreviewed,
            "inpainting": options.inpainting.describe() if options.inpainting else None,
            "layers": sorted(options.layers),
        },
        "state": state,
        "alerts": [*result.alerts, *problems, *result.check.problems],
        "summary": result.summary,
        "check": result.check.to_dict(),
        "geometry_issues": [i.to_dict() for i in result.geometry.issues],
        "bubbles": [b.to_dict() for b in result.bubbles],
        "units": [o.to_dict() for o in result.outcomes],
        **(
            {
                "virtual": {
                    "applied": list(result.virtual_applied),
                    "conflicts": list(result.virtual_conflicts),
                }
            }
            if result.virtual_applied or result.virtual_conflicts
            else {}
        ),
        "output": dict(output) if output else None,
        "layers": dict(layers),
        "metrics": {
            "seconds": round(result.seconds, 4),
            "changed_pixels": result.check.changed_pixels,
            "changed_outside_authorized": result.check.changed_outside,
            "authorized_pixels": result.check.authorized_pixels,
            "output_bytes": (output or {}).get("bytes"),
        },
    }


def read_render(path: Path) -> dict[str, Any] | None:
    if path_kind(path) != "file":
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if (
        not isinstance(data, dict)
        or data.get("schema") != RENDER_SCHEMA
        or str(data.get("schema_version", "")).split(".")[0] != RENDER_VERSION.split(".")[0]
    ):
        return None
    return data


def verify_render(root: Path, doc: Mapping[str, Any]) -> list[str]:
    """Confere se os arquivos citados no ``render.json`` existem e não foram alterados."""
    problems: list[str] = []
    entries = []
    if doc.get("output"):
        entries.append(("imagem final", doc["output"]))
    entries += [(f"camada {k}", v) for k, v in (doc.get("layers") or {}).items()]
    for label, entry in entries:
        rel = entry.get("file") if isinstance(entry, Mapping) else None
        if not isinstance(rel, str):
            problems.append(f"{label}: registro inválido")
            continue
        path = real_relative_path(root, rel)
        if path is None:  # absoluto, "..", ou pasta intermediária que é link/junction
            problems.append(f"{label}: caminho inseguro")
            continue
        if path_kind(path) != "file":
            problems.append(f"{label} ausente: {rel}")
        elif sha256_of(path) != entry.get("sha256"):
            problems.append(f"{label} alterada ou corrompida: {rel}")
    return problems
