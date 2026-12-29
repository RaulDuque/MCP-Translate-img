"""Núcleo da interface em janela (Fase 6): tudo o que o painel chama.

Testável sem janela. Regras:

- operações longas (processar, renderizar, exportar, preparar modelos) rodam
  pela linha de comando (:mod:`mcp_translate_img.gui.jobs`), com as mesmas
  validações e consentimentos;
- edições de texto passam pelo contrato do editor (:mod:`mcp_translate_img.editor`),
  com revisão esperada (concorrência otimista); a interface nunca grava os JSON
  internos;
- nada é baixado sem um clique explícito no painel de modelos, e nenhum dado sai
  da máquina;
- as imagens originais só são lidas.

Cada método devolve dados simples (JSON). Erros previstos voltam como
``{"ok": False, "error": "..."}`` para o painel mostrar.
"""

from __future__ import annotations

import base64
import functools
import json
import logging
import os
import sys
import time
import zipfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, TypeVar

from mcp_translate_img import __version__
from mcp_translate_img.errors import TranslateImgError
from mcp_translate_img.gui.jobs import JobBusyError, JobRunner

logger = logging.getLogger(__name__)

STATE_ENV = "MCP_TRANSLATE_IMG_GUI_STATE"
MAX_RECENT = 20
#: Teto de uma imagem enviada ao painel (originais e renderizadas).
MAX_IMAGE_BYTES = 64 * 2**20
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp"}  # fmt: skip
ENGINE_PROFILES = ("economico", "equilibrado", "qualidade")
MODES = ("automatic", "assisted", "professional")
ENGINE_KEYS = ("llm_server", "llm_model", "cascade_model", "gpu", "fallback_fast")

T = TypeVar("T")


def default_state_file() -> Path:
    env = os.environ.get(STATE_ENV)
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / "AndvarionForge" / "mcp-translate-img" / "gui.json"
    return Path.home() / ".config" / "mcp-translate-img" / "gui.json"


def _safe(func: Callable[..., T]) -> Callable[..., dict[str, Any]]:
    """Erros previstos viram resposta para o painel; os demais também, com log."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            result = func(*args, **kwargs)
        except (TranslateImgError, JobBusyError, OSError, ValueError, KeyError) as exc:
            return {"ok": False, "error": str(exc) or type(exc).__name__}
        except Exception as exc:
            logger.exception("falha inesperada em %s", func.__name__)
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        if isinstance(result, dict) and "ok" in result:
            return result
        return {"ok": True, "data": result}

    return wrapper


class GuiBackend:
    """Métodos expostos ao painel (pywebview ``js_api``)."""

    def __init__(self, state_file: Path | None = None, runner: JobRunner | None = None) -> None:
        self._state_file = state_file or default_state_file()
        self._jobs = runner or JobRunner()
        self._ocr: dict[str, Any] = {}  # motor de OCR por perfil (criar balão)

    # ------------------------------------------------------------------ estado local

    def _load_state(self) -> dict[str, Any]:
        try:
            data = json.loads(self._state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"recent": []}
        if not isinstance(data, dict) or not isinstance(data.get("recent"), list):
            return {"recent": []}
        return data

    def _save_state(self, data: Mapping[str, Any]) -> None:
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self._state_file)

    def _remember(
        self, project: Path, source: Path | None, engine: Mapping[str, Any] | None = None
    ) -> None:
        data = self._load_state()
        key = str(project.resolve())
        old: dict[str, Any] = next((r for r in data["recent"] if r.get("project") == key), {})
        entry = {**old, "project": key}
        if source is not None:
            entry["input"] = str(source.resolve())
        if engine is not None:
            entry["engine"] = {k: engine.get(k) for k in ENGINE_KEYS if engine.get(k)}
        data["recent"] = [entry] + [r for r in data["recent"] if r.get("project") != key]
        data["recent"] = data["recent"][:MAX_RECENT]
        self._save_state(data)

    def _entry_of(self, project: Path) -> dict[str, Any]:
        key = str(project.resolve())
        return next((r for r in self._load_state()["recent"] if r.get("project") == key), {})

    def _render_args(self, project: Path) -> list[str]:
        """IA local de reconstrução, só se a pessoa ligou para o projeto (regra 18)."""
        if self._entry_of(project).get("inpainting") == "migan":
            return ["--inpainting", "migan"]
        return []

    def _engine_args(self, project: Path) -> list[str]:
        """Motor local do projeto (caminhos ficam só nesta máquina, fora do manifesto)."""
        engine = self._entry_of(project).get("engine") or {}
        args: list[str] = []
        for flag, key in (("--llm-server", "llm_server"), ("--llm-model", "llm_model"),
                          ("--cascade-model", "cascade_model")):  # fmt: skip
            if engine.get(key):
                args += [flag, str(engine[key])]
        if engine.get("gpu"):
            args += ["--llm-gpu-layers", "99"]
            if engine.get("cascade_model"):
                args += ["--cascade-gpu-layers", "99"]
        if engine.get("fallback_fast"):
            # Fallback explícito (regra 23): o motor efetivo fica registrado no manifesto.
            args += ["--contextual-fallback", "fast"]
        return args

    def _input_of(self, project: Path) -> Path | None:
        key = str(project.resolve())
        for row in self._load_state()["recent"]:
            if row.get("project") == key and row.get("input"):
                return Path(row["input"])
        return None

    # ------------------------------------------------------------------ painel inicial

    @_safe
    def status(self) -> dict[str, Any]:
        from mcp_translate_img.agent_info import readiness
        from mcp_translate_img.config import list_styles

        info = readiness()
        # "neutral" é embutido (sem arquivo); as regras v9 valem só para pt-BR (regra 12).
        info["styles"] = ["neutral", *sorted(set(list_styles()) - {"neutral"})]
        info["engine_profiles"] = list(ENGINE_PROFILES)
        info["modes"] = list(MODES)
        info["gui_version"] = __version__
        return info

    @_safe
    def recent_projects(self) -> list[dict[str, Any]]:
        rows = []
        for row in self._load_state()["recent"]:
            project = Path(str(row.get("project")))
            manifest = project / "project.json"
            rows.append({**row, "name": project.name, "exists": manifest.is_file()})
        return rows

    @_safe
    def forget_project(self, project: str) -> list[dict[str, Any]]:
        """Tira da lista de recentes. Não apaga nenhum arquivo."""
        data = self._load_state()
        key = str(Path(project).resolve())
        data["recent"] = [r for r in data["recent"] if r.get("project") != key]
        self._save_state(data)
        return list(data["recent"])

    @_safe
    def inspect_input(self, path: str) -> dict[str, Any]:
        """Quantas imagens há na entrada (sem abrir as imagens)."""
        source = Path(path)
        if source.is_file() and source.suffix.lower() == ".zip":
            with zipfile.ZipFile(source) as zf:
                names = [n for n in zf.namelist() if Path(n).suffix.lower() in IMAGE_TYPES]
            return {"kind": "zip", "images": len(names), "name": source.name}
        if source.is_file():
            return {"kind": "image", "images": int(source.suffix.lower() in IMAGE_TYPES),
                    "name": source.name}  # fmt: skip
        if source.is_dir():
            count = sum(1 for p in source.rglob("*")
                        if p.is_file() and p.suffix.lower() in IMAGE_TYPES)  # fmt: skip
            return {"kind": "directory", "images": count, "name": source.name}
        raise ValueError(f"entrada inexistente: {path}")

    # ------------------------------------------------------------------ tarefas

    def _start(self, title: str, argv: list[str], **kw: Any) -> dict[str, Any]:
        job = self._jobs.start(title, argv, **kw)
        return job.view()

    @_safe
    def start_run(self, params: Mapping[str, Any]) -> dict[str, Any]:
        """Processar uma obra (OCR + tradução). ``params`` vem do formulário."""
        source = Path(str(params["input"]))
        output = Path(str(params["output"]))
        if not source.exists():
            raise ValueError(f"entrada inexistente: {source}")
        argv = ["project", "run", str(source), "--output", str(output),
                "--to", str(params.get("target") or "pt-BR")]  # fmt: skip
        if params.get("source_language"):
            argv += ["--from", str(params["source_language"])]
        if params.get("style"):
            argv += ["--style", str(params["style"])]
        if params.get("reading_order") in ("ltr", "rtl"):
            argv += ["--reading-order", str(params["reading_order"])]
        if params.get("ocr_profile") in ("auto", "multi", "korean"):
            argv += ["--ocr-profile", str(params["ocr_profile"])]
        profile = params.get("engine_profile")
        if profile and profile != "economico":
            if profile not in ENGINE_PROFILES:
                raise ValueError(f"perfil desconhecido: {profile}")
            argv += ["--engine-profile", str(profile)]
            for flag, key in (("--llm-server", "llm_server"), ("--llm-model", "llm_model")):
                if params.get(key):
                    argv += [flag, str(params[key])]
            if params.get("llm_gpu"):
                argv += ["--llm-gpu-layers", "99"]
        engine = {"llm_server": params.get("llm_server"), "llm_model": params.get("llm_model"),
                  "gpu": bool(params.get("llm_gpu"))}  # fmt: skip
        self._remember(output, source, engine if profile and profile != "economico" else None)
        then = []
        if params.get("render_after"):
            then.append(["project", "render", str(output), "--input", str(source),
                         *self._render_args(output)])  # fmt: skip
        return self._start(f"Processar {source.name}", argv, then=then)

    @_safe
    def start_resume(self, project: str) -> dict[str, Any]:
        path = Path(project)
        argv = ["project", "resume", str(path), *self._engine_args(path)]
        if (src := self._input_of(path)) is not None:
            argv += ["--input", str(src)]
        return self._start(f"Retomar {path.name}", argv)

    @_safe
    def set_engine(self, project: str, engine: Mapping[str, Any]) -> dict[str, Any]:
        """Grava o motor local do projeto (só no estado desta interface)."""
        for key in ("llm_server", "llm_model", "cascade_model"):
            value = engine.get(key)
            if value and not Path(str(value)).is_file():
                raise ValueError(f"arquivo inexistente: {value}")
        self._remember(Path(project), None, engine)
        return dict(self._entry_of(Path(project)).get("engine") or {})

    @_safe
    def inpainting(self, project: str) -> dict[str, Any]:
        """IA local de reconstrução (MI-GAN, MIT) do projeto: ligada e instalada?"""
        from mcp_translate_img.render.inpaint_models import inpaint_status

        installed = any(r["key"] == "migan" and r["installed"] for r in inpaint_status(None))
        chosen = self._entry_of(Path(project)).get("inpainting") or "none"
        return {"provider": chosen, "migan_installed": installed}

    @_safe
    def set_inpainting(self, project: str, provider: str) -> dict[str, Any]:
        """Liga/desliga a IA local de reconstrução no projeto (nada é baixado aqui)."""
        from mcp_translate_img.render.inpaint_models import inpaint_status

        if provider not in ("none", "migan"):
            raise ValueError(f"provedor desconhecido: {provider}")
        if provider == "migan" and not any(
            r["key"] == "migan" and r["installed"] for r in inpaint_status(None)
        ):
            raise ValueError("MI-GAN não está preparado neste computador")
        path = Path(project)
        self._remember(path, None)
        data = self._load_state()
        key = str(path.resolve())
        for entry in data["recent"]:
            if entry.get("project") == key:
                entry["inpainting"] = provider
        self._save_state(data)
        return {"provider": provider}

    @_safe
    def start_render(self, project: str, include_unreviewed: bool = False) -> dict[str, Any]:
        path = Path(project)
        argv = ["project", "render", str(path), *self._render_args(path)]
        if (src := self._input_of(path)) is not None:
            argv += ["--input", str(src)]
        if include_unreviewed:
            argv.append("--include-unreviewed")
        return self._start(f"Renderizar {path.name}", argv)

    @_safe
    def start_clean(self, project: str, level: str) -> dict[str, Any]:
        """🧽 Clean: versão limpa do capítulo em ``<projeto>/clean`` (original intacto)."""
        if level not in ("baloes", "onomatopeias"):
            raise ValueError(f"nível desconhecido: {level}")
        path = Path(project)
        argv = ["project", "clean", str(path), "--level", level, *self._render_args(path)]
        if (src := self._input_of(path)) is not None:
            argv += ["--input", str(src)]
        return self._start(f"Clean {path.name} ({level})", argv)

    @_safe
    def start_side_by_side(self, project: str) -> dict[str, Any]:
        path = Path(project)
        argv = ["project", "side-by-side", str(path)]
        if (src := self._input_of(path)) is not None:
            argv += ["--input", str(src)]
        return self._start(f"Lado a lado {path.name}", argv)

    @_safe
    def start_export(
        self,
        project: str,
        fmt: str,
        dest: str,
        confirm_unreviewed: bool = False,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        if fmt not in ("images", "zip", "cbz"):
            raise ValueError(f"formato desconhecido: {fmt}")
        argv = ["project", "export", project, "--format", fmt, "--to", dest]
        if confirm_unreviewed:
            argv.append("--confirm-unreviewed")
        if overwrite:
            argv.append("--overwrite")
        return self._start(f"Exportar {Path(project).name} ({fmt})", argv)

    @_safe
    def start_prepare_ocr(self, profile: str = "multi") -> dict[str, Any]:
        """Preparar modelos de OCR (clique explícito; ``korean`` baixa 13,5 MB)."""
        if profile not in ("multi", "korean"):
            raise ValueError(f"perfil desconhecido: {profile}")
        return self._start(f"Preparar OCR ({profile})",
                           ["models", "prepare", "--profile", profile])  # fmt: skip

    @_safe
    def start_prepare_translation(self, package: str) -> dict[str, Any]:
        """Baixar um pacote de tradução (clique explícito; SHA-256 conferido)."""
        if not package.replace("_", "").isalnum():
            raise ValueError(f"pacote inválido: {package}")
        argv = ["mt-models", "prepare", "--package", package]
        return self._start(f"Baixar pacote {package}", argv)

    @_safe
    def job(self, job_id: int, since: int = 0) -> dict[str, Any]:
        job = self._jobs.get(int(job_id))
        if job is None:
            raise ValueError(f"tarefa {job_id} inexistente")
        return job.view(int(since))

    @_safe
    def current_job(self) -> dict[str, Any] | None:
        job = self._jobs.current
        return job.view() if job is not None else None

    @_safe
    def cancel_job(self) -> bool:
        return self._jobs.cancel()

    # ------------------------------------------------------------------ modelos

    @_safe
    def models(self) -> dict[str, Any]:
        from mcp_translate_img.config import AppConfig
        from mcp_translate_img.ocr.models import models_status
        from mcp_translate_img.translation.packages import packages_status

        config = AppConfig.from_env()
        ocr = models_status(config.models_dir)
        packages = [{k: row.get(k) for k in ("key", "source", "target", "size", "license",
                                              "license_verified", "supported", "quality_note",
                                              "installed")}
                    for row in packages_status(config.models_dir)["packages"]]  # fmt: skip
        return {
            "models_dir": str(ocr.get("models_dir") or config.models_dir),
            "ocr": {
                name: {"ready": p["ready"], "description": p.get("description")}
                for name, p in ocr["profiles"].items()
            },
            "translation": packages,
        }

    # ------------------------------------------------------------------ projeto

    @_safe
    def overview(self, project: str) -> dict[str, Any]:
        from mcp_translate_img import coverage
        from mcp_translate_img.translation.project import project_status
        from mcp_translate_img.workflow import project_mode

        path = Path(project)
        status = project_status(path)
        manifest = json.loads((path / "project.json").read_text(encoding="utf-8"))
        try:
            metrics = coverage.compute(path)["total"]
        except Exception as exc:  # projeto sem renderização ainda
            metrics = {"error": str(exc)}
        source = self._input_of(path)
        self._remember(path, source)
        side = path / "exports" / "lado-a-lado" / "index.html"
        return {
            "project": str(path.resolve()),
            "name": path.name,
            "input": str(source) if source else None,
            "engine": self._entry_of(path).get("engine") or {},
            "contextual": (manifest.get("settings") or {}).get("contextual", "off"),
            "mode": project_mode(manifest),
            "status": status,
            "metrics": metrics,
            "side_by_side": str(side) if side.is_file() else None,
            "render_summary": manifest.get("render_summary"),
        }

    @_safe
    def set_mode(self, project: str, mode: str) -> dict[str, Any]:
        from mcp_translate_img.workflow import set_project_mode

        if mode not in MODES:
            raise ValueError(f"modo desconhecido: {mode}")
        return set_project_mode(Path(project), mode)

    @_safe
    def set_input(self, project: str, source: str) -> str:
        """Informa onde estão os originais (quando a obra mudou de lugar)."""
        path = Path(source)
        if not path.exists():
            raise ValueError(f"entrada inexistente: {source}")
        self._remember(Path(project), path)
        return str(path.resolve())

    @_safe
    def pages(self, project: str) -> list[dict[str, Any]]:
        from mcp_translate_img import editor

        return editor.list_pages(Path(project))

    @_safe
    def units(self, project: str, page_id: str, pending_only: bool = False) -> list[Any]:
        from mcp_translate_img import editor

        return editor.list_units(Path(project), page_id, pending_only=pending_only)

    @_safe
    def page_images(self, project: str, page_id: str) -> dict[str, Any]:
        """Original e renderizada da página, como data URLs (só leitura)."""
        path = Path(project)
        manifest = json.loads((path / "project.json").read_text(encoding="utf-8"))
        entry = (manifest.get("pages") or {}).get(page_id)
        if entry is None:
            raise ValueError("página virtual: abra as imagens reais do par")
        rel = str(entry.get("path") or "")
        original = self._read_original(path, rel)
        rendered = None
        output = (entry.get("render") or {}).get("output")
        if output:
            target = _inside(path, path / str(output))
            if target is not None and target.is_file():
                rendered = _data_url(target.suffix, _read_limited(target))
        return {"path": rel, "original": original, "rendered": rendered,
                "input_known": self._input_of(path) is not None}  # fmt: skip

    def _read_original(self, project: Path, rel: str) -> str | None:
        data = self._original_bytes(project, rel)
        return None if data is None else _data_url(Path(rel).suffix, data)

    def _original_bytes(self, project: Path, rel: str) -> bytes | None:
        """Bytes da imagem original (pasta, arquivo único ou ZIP), só leitura."""
        source = self._input_of(project)
        if source is None or not rel:
            return None
        if source.is_file() and source.suffix.lower() == ".zip":
            with zipfile.ZipFile(source) as zf:
                try:
                    info = zf.getinfo(rel)
                except KeyError:
                    return None
                if info.file_size > MAX_IMAGE_BYTES:
                    raise ValueError("imagem grande demais para o painel")
                return zf.read(info)
        if source.is_file():
            return _read_limited(source) if source.name == rel else None
        target = _inside(source, source / rel)
        if target is None or not target.is_file():
            return None
        return _read_limited(target)

    def _ocr_area(self, project: Path, page_id: str, box: Mapping[str, int]) -> str:
        """Lê com o OCR local só a área marcada da imagem original."""
        import io

        from PIL import Image

        from mcp_translate_img.config import AppConfig
        from mcp_translate_img.ocr.auto import build_engine

        manifest = json.loads((project / "project.json").read_text(encoding="utf-8"))
        entry = (manifest.get("pages") or {}).get(page_id) or {}
        data = self._original_bytes(project, str(entry.get("path") or ""))
        if data is None:
            raise ValueError("imagem original indisponível: informe a pasta dos originais")
        with Image.open(io.BytesIO(data)) as img:
            crop = img.convert("RGB").crop(
                (box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"])
            )
        settings = manifest.get("settings") or {}
        profile = str(settings.get("ocr_profile") or "auto")
        source_language = settings.get("source_language")
        key = f"{profile}:{source_language}"
        if key not in self._ocr:
            config = AppConfig.from_env()
            self._ocr[key] = build_engine(
                profile, source_language=source_language, models_dir=config.models_dir,
                min_score=config.ocr_min_score, threads=config.ocr_threads or None,
            )  # fmt: skip
        result = self._ocr[key].read(crop)
        regions = sorted(result.regions, key=lambda r: (r.bbox.y, r.bbox.x))
        return " ".join(r.text for r in regions if r.text).strip()

    # ------------------------------------------------------------------ edição

    @_safe
    def edit_translation(self, project: str, unit_id: str, text: str,
                         expected_revision: int) -> dict[str, Any]:  # fmt: skip
        from mcp_translate_img import editor

        return editor.edit_translation(Path(project), unit_id, text,
                                       expected_revision=int(expected_revision))  # fmt: skip

    @_safe
    def edit_source(self, project: str, unit_id: str, text: str,
                    expected_revision: int) -> dict[str, Any]:  # fmt: skip
        from mcp_translate_img import editor

        return editor.edit_source(Path(project), unit_id, text,
                                  expected_revision=int(expected_revision))  # fmt: skip

    @_safe
    def approve(self, project: str, unit_id: str, expected_revision: int) -> dict[str, Any]:
        from mcp_translate_img import editor

        return editor.approve(Path(project), unit_id, expected_revision=int(expected_revision))

    @_safe
    def unapprove(self, project: str, unit_id: str, expected_revision: int) -> dict[str, Any]:
        from mcp_translate_img import editor

        return editor.unapprove(Path(project), unit_id, expected_revision=int(expected_revision))

    @_safe
    def approve_page(self, project: str, page_id: str) -> dict[str, Any]:
        from mcp_translate_img import editor

        return editor.approve_page(Path(project), page_id)

    @_safe
    def retranslate(self, project: str, unit_id: str, expected_revision: int,
                    engine: str | None = None) -> dict[str, Any]:  # fmt: skip
        from mcp_translate_img import editor

        kwargs: dict[str, Any] = {"expected_revision": int(expected_revision)}
        if engine in ("fast", "contextual"):
            kwargs["engine"] = engine
        return editor.request_retranslation(Path(project), unit_id, **kwargs)

    # ------------------------------------------------------- versões (informal/formal)

    def _gemini(self) -> tuple[str, str, str]:
        """(chave, modelo, origem). A chave fica só no estado local desta interface
        (ou na variável GEMINI_API_KEY); nunca no projeto nem no Git."""
        from mcp_translate_img.translation.versions import GEMINI_DEFAULT_MODEL

        saved = self._load_state().get("gemini") or {}
        model = str(saved.get("model") or GEMINI_DEFAULT_MODEL)
        if saved.get("api_key"):
            return str(saved["api_key"]), model, "saved"
        env = os.environ.get("GEMINI_API_KEY", "")
        return env, model, "env" if env else ""

    @_safe
    def gemini_status(self) -> dict[str, Any]:
        key, model, origin = self._gemini()
        return {"configured": bool(key), "model": model, "origin": origin,
                "hint": (key[:4] + "…" + key[-3:]) if len(key) > 10 else ""}  # fmt: skip

    @_safe
    def set_gemini(self, api_key: str, model: str = "") -> dict[str, Any]:
        """Grava (ou apaga, com chave vazia) a chave do Gemini no estado local."""
        data = self._load_state()
        key = (api_key or "").strip()
        if key:
            data["gemini"] = {"api_key": key, "model": (model or "").strip() or None}
        else:
            data.pop("gemini", None)
        self._save_state(data)
        return self.gemini_status()

    @_safe
    def suggest_versions(self, project: str, unit_id: str, engine: str) -> dict[str, Any]:
        """Duas versões (informal e formal) de UM balão, lendo as falas da página.

        ``engine="local"``: modelo local do projeto (nada sai da máquina).
        ``engine="gemini"``: ENVIA o texto dos balões da página ao Google (só se a
        pessoa escolher). Nada é gravado: a pessoa escolhe e salva.
        """
        from mcp_translate_img import editor
        from mcp_translate_img.translation import versions as tv

        path = Path(project)
        page_id = unit_id.split("/")[0]
        units = editor.list_units(path, page_id)
        unit = next((u for u in units if u["id"] == unit_id), None)
        if unit is None:
            raise ValueError(f"balão {unit_id!r} não encontrado")

        def src(u: Mapping[str, Any]) -> str:
            layers = u.get("layers") or {}
            return str(layers.get("ocr_corrected") or layers.get("ocr_raw") or "").strip()

        target = src(unit)
        if not target:
            raise ValueError("o balão não tem texto original; corrija o OCR antes")
        page = [src(u) for u in units
                if src(u) and not (u.get("text_class") == "ocr_false_positive"
                                   and u.get("preserve") is True)]  # fmt: skip
        language = str(unit.get("source_language") or "en")
        if engine == "gemini":
            key, model, _origin = self._gemini()
            return tv.suggest_gemini(key, target, page, model=model,
                                     source_language=language).to_dict()  # fmt: skip
        from mcp_translate_img.translation.llm import LlmSettings

        eng = self._entry_of(path).get("engine") or {}
        if not eng.get("llm_server") or not eng.get("llm_model"):
            raise ValueError(
                "modelo local não configurado: em Projeto → Motor, informe o "
                "llama-server e o modelo (.gguf)"
            )
        settings = LlmSettings(
            server_binary=Path(str(eng["llm_server"])), model_path=Path(str(eng["llm_model"])),
            gpu_layers=99 if eng.get("gpu") else 0,
        )  # fmt: skip
        return tv.suggest_local(settings, target, page, source_language=language).to_dict()

    @_safe
    def reattach(self, project: str, unit_id: str, expected_revision: int) -> dict[str, Any]:
        from mcp_translate_img import editor

        return editor.reattach(Path(project), unit_id, expected_revision=int(expected_revision))

    @_safe
    def history(self, project: str, unit_id: str) -> list[dict[str, Any]]:
        from mcp_translate_img import editor

        return editor.history(Path(project), unit_id)

    @_safe
    def preview(
        self,
        project: str,
        page_id: str,
        edits: Mapping[str, str],
        visual: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """E4: a página renderizada em memória com as edições ainda não aplicadas.

        Vale o que está gravado em ``review.json`` e ainda não foi aplicado,
        mais ``edits`` (texto da caixa de edição, nem salvo ainda) e ``visual``
        (ajustes de aparência ainda não salvos, por unidade). Nada é
        gravado; a verificação de pixels fora das máscaras vale também aqui.
        """
        from mcp_translate_img import editor

        path = Path(project)
        units = editor.list_units(path, page_id)
        texts = {str(u["id"]): str(u["layers"]["reviewed"])
                 for u in units if u["layers"].get("reviewed")}  # fmt: skip
        texts.update({str(k): str(v) for k, v in (edits or {}).items() if str(v).strip()})
        started = time.perf_counter()
        result = editor.preview_page(path, page_id, source=self._input_of(path),
                                     translations=texts,
                                     visual_changes={str(k): dict(v) for k, v
                                                     in (visual or {}).items()},
                                     inpainting=self._entry_of(path).get("inpainting")
                                     or "none")  # fmt: skip
        return {
            "image": _data_url(".png", result["png"]),
            "units": {
                str(o["unit_id"]): {"state": o.get("state"), "reasons": o.get("reasons") or []}
                for o in result["units"]
            },
            "changed_outside_authorized": result["changed_outside_authorized"],
            "seconds": round(time.perf_counter() - started, 2),
        }

    @_safe
    def fonts(self) -> list[dict[str, str]]:
        """F6-01: fontes embutidas (licença verificada) para o ajuste de aparência."""
        from mcp_translate_img.render.fonts import BUNDLED

        return [{"ref": f.id, "family": f.family, "license": f.license}
                for f in BUNDLED.values()]  # fmt: skip

    @_safe
    def set_visual(self, project: str, unit_id: str, changes: Mapping[str, Any],
                   expected_version: int) -> dict[str, Any]:  # fmt: skip
        """F6-01 (E8/E9): grava ajustes de aparência no projeto (vale ao renderizar).

        ``None`` num campo volta ao automático. A aprovação visual não passa por
        aqui (use ``approve_visual``).
        """
        from mcp_translate_img import editor

        return editor.set_visual(Path(project), unit_id, dict(changes),
                                 expected_version=int(expected_version))  # fmt: skip

    @_safe
    def restore(self, project: str, unit_id: str, revision: int,
                expected_revision: int) -> dict[str, Any]:  # fmt: skip
        """E10: volta uma versão do histórico (cria uma versão nova; nada se perde)."""
        from mcp_translate_img import editor

        return editor.restore(Path(project), unit_id, int(revision),
                              expected_revision=int(expected_revision))  # fmt: skip

    @_safe
    def set_preserve(self, project: str, unit_id: str, preserve: bool | None,
                     expected_revision: int) -> dict[str, Any]:  # fmt: skip
        """ "Não traduzir": o balão fica com o original (preservação decidida pelo usuário).

        ``None`` desfaz a decisão. Vale ao aplicar a página; nada é apagado.
        """
        from mcp_translate_img import editor

        unit = editor.get_unit(Path(project), unit_id)
        return editor.set_classification(
            Path(project), unit_id, expected_revision=int(expected_revision),
            text_class=unit.get("text_class"),  # mantém a classe manual, se houver
            preserve=None if preserve is None else bool(preserve),
        )  # fmt: skip

    @_safe
    def exclude(
        self, project: str, unit_id: str, excluded: bool, expected_revision: int
    ) -> dict[str, Any]:
        """ "Excluir balão": detecção errada; não é texto, fica com o original e some da lista.

        Grava a classe ``ocr_false_positive`` com preservação decidida pelo usuário.
        ``excluded=False`` restaura (volta à classificação automática). Nada é apagado.
        """
        from mcp_translate_img import editor

        return editor.set_classification(
            Path(project),
            unit_id,
            expected_revision=int(expected_revision),
            text_class="ocr_false_positive" if excluded else None,
            preserve=True if excluded else None,
        )

    @_safe
    def create_unit(
        self, project: str, page_id: str, bbox: Mapping[str, Any], mode: str, text: str = ""
    ) -> dict[str, Any]:
        """Cria um balão na área marcada.

        ``mode="ocr"``: lê a área com o OCR local e traduz ao aplicar a página.
        ``mode="manual"``: ``text`` é o texto que vai no balão (tradução escrita pela
        pessoa); a origem é a leitura do OCR da área, se houver, senão o próprio texto.
        """
        from mcp_translate_img import editor

        path = Path(project)
        box = {k: int(bbox[k]) for k in ("x", "y", "width", "height")}
        if box["width"] < 4 or box["height"] < 4:
            raise ValueError("área pequena demais")
        digest = str(editor.page_structure(path, page_id)["digest"])
        if mode == "ocr":
            source = self._ocr_area(path, page_id, box)
            if not source:
                raise ValueError('o OCR não leu texto na área; use "Escrever o texto"')
            done = editor.add_unit(path, page_id, box, source, expected_digest=digest)
        elif mode == "manual":
            if not text.strip():
                raise ValueError("escreva o texto do balão")
            try:
                source = self._ocr_area(path, page_id, box)
            except Exception:  # sem original ou sem OCR: a origem fica o próprio texto
                source = ""
            done = editor.add_unit(path, page_id, box, source or text, expected_digest=digest,
                                   translation=text)  # fmt: skip
        else:
            raise ValueError("modo: 'ocr' ou 'manual'")
        return {**done, "source": source}

    @_safe
    def set_page_done(self, project: str, page_id: str, done: bool) -> dict[str, Any]:
        """Marca a página como concluída (só acompanhamento; não aprova nada)."""
        from mcp_translate_img import editor

        return editor.set_page_done(Path(project), page_id, bool(done))

    @_safe
    def cuts(self, project: str, page_id: str) -> list[list[int]]:
        """Faixas cortadas da imagem traduzida da página."""
        from mcp_translate_img import editor

        return editor.page_cuts(Path(project), page_id)

    @_safe
    def set_cuts(self, project: str, page_id: str, cuts: list[list[int]]) -> dict[str, Any]:
        """✂ Cortar faixa: grava os cortes (lista vazia desfaz). Original intacto."""
        from mcp_translate_img import editor

        return editor.set_page_cuts(Path(project), page_id, cuts)

    @_safe
    def redraw(self, project: str, page_id: str) -> list[dict[str, Any]]:
        """Traços do "Redesenhar" da página."""
        from mcp_translate_img import editor

        return editor.page_redraw(Path(project), page_id)

    @_safe
    def set_redraw(self, project: str, page_id: str, strokes: list[Any]) -> dict[str, Any]:
        """🖌 Redesenhar: grava os traços (lista vazia desfaz). Original intacto."""
        from mcp_translate_img import editor

        return editor.set_page_redraw(Path(project), page_id, strokes)

    @_safe
    def remove_unit(self, project: str, unit_id: str) -> dict[str, Any]:
        """Apaga um balão criado à mão (os do OCR usam "excluir")."""
        from mcp_translate_img import editor

        path = Path(project)
        digest = str(editor.page_structure(path, unit_id.split("/")[0])["digest"])
        return editor.remove_added_unit(path, unit_id, expected_digest=digest)

    @_safe
    def approve_visual(self, project: str, unit_id: str, expected_version: int) -> dict[str, Any]:
        """E6: aprovação visual, separada da linguística."""
        from mcp_translate_img import editor

        return editor.approve_visual(Path(project), unit_id,
                                     expected_version=int(expected_version))  # fmt: skip

    @_safe
    def unapprove_visual(self, project: str, unit_id: str,
                         expected_version: int) -> dict[str, Any]:  # fmt: skip
        from mcp_translate_img import editor

        return editor.unapprove_visual(Path(project), unit_id,
                                       expected_version=int(expected_version))  # fmt: skip

    @_safe
    def search(self, project: str, needle: str, case_sensitive: bool = False) -> list[Any]:
        """E13: ocorrências na tradução de todas as páginas (prévia da troca)."""
        from mcp_translate_img import editor

        if not needle:
            return []
        return editor.search(Path(project), needle, layer="current",
                             case_sensitive=bool(case_sensitive))  # fmt: skip

    @_safe
    def replace(self, project: str, needle: str, replacement: str, ids: list[str],
                case_sensitive: bool = False) -> dict[str, Any]:  # fmt: skip
        """E13: troca só nas unidades confirmadas; cada troca é uma edição com histórico."""
        from mcp_translate_img import editor

        return editor.replace_text(Path(project), needle, replacement,
                                   ids=[str(i) for i in ids],
                                   case_sensitive=bool(case_sensitive))  # fmt: skip

    @_safe
    def apply_page(self, project: str, page_id: str) -> dict[str, Any]:
        """Aplica as edições da página (retomada só dela) e a renderiza de novo."""
        path = Path(project)
        manifest = json.loads((path / "project.json").read_text(encoding="utf-8"))
        entry = (manifest.get("pages") or {}).get(page_id)
        if entry is None:
            raise ValueError("página virtual: aplique pelas imagens reais do par")
        rel = str(entry["path"])
        src = self._input_of(path)
        resume = ["project", "resume", str(path), "--pages", rel, *self._engine_args(path)]
        render = ["project", "render", str(path), "--pages", rel, *self._render_args(path)]
        if src is not None:
            resume += ["--input", str(src)]
            render += ["--input", str(src)]
        return self._start(f"Aplicar {rel}", resume, then=[render])

    # ------------------------------------------------------------------ sistema

    @_safe
    def open_path(self, path: str) -> bool:
        """Abre uma pasta ou arquivo do projeto no programa padrão do sistema."""
        target = Path(path)
        if not target.exists():
            raise ValueError(f"não encontrado: {path}")
        if sys.platform == "win32":
            os.startfile(target)
        else:  # pragma: no cover - fora do Windows
            import subprocess

            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, str(target)])
        return True


def _inside(root: Path, target: Path) -> Path | None:
    """O alvo resolvido, só se continuar dentro de ``root`` (sem escapar por ``..``)."""
    try:
        resolved = target.resolve()
        resolved.relative_to(root.resolve())
    except (OSError, ValueError):
        return None
    return resolved


def _read_limited(path: Path) -> bytes:
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError("imagem grande demais para o painel")
    return path.read_bytes()


def _data_url(suffix: str, data: bytes) -> str:
    mime = IMAGE_TYPES.get(suffix.lower(), "application/octet-stream")
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")
