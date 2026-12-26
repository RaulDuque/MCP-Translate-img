"""Janela do programa (Fase 6): pywebview com o painel em HTML local.

O painel (``gui/static``) é carregado do pacote, sem servidor HTTP e sem
recursos da internet. O JavaScript chama os métodos de :class:`GuiApi` pela
ponte do pywebview (``window.pywebview.api``).
"""

from __future__ import annotations

import io
import json
import logging
import sys
import threading
import time
from importlib import resources
from pathlib import Path
from typing import Any

from mcp_translate_img import __version__
from mcp_translate_img.gui.backend import GuiBackend, _safe

logger = logging.getLogger(__name__)

TITLE = "MCP Translate IMG"


def static_dir() -> Path:
    files = resources.files("mcp_translate_img").joinpath("gui", "static")
    return Path(str(files))


class GuiApi(GuiBackend):
    """Backend + diálogos nativos de arquivo (precisam da janela)."""

    def __init__(self) -> None:
        super().__init__()
        self._window: Any = None

    def _dialog(self, kind: str, **kwargs: Any) -> Any:
        import webview

        kinds = {"folder": webview.FileDialog.FOLDER, "open": webview.FileDialog.OPEN,
                 "save": webview.FileDialog.SAVE}  # fmt: skip
        return self._window.create_file_dialog(kinds[kind], **kwargs)

    @_safe
    def pick_folder(self) -> str | None:
        result = self._dialog("folder")
        return str(result[0]) if result else None

    @_safe
    def pick_input_file(self) -> str | None:
        types = ("Obras (*.zip;*.png;*.jpg;*.jpeg;*.webp)", "Todos os arquivos (*.*)")
        result = self._dialog("open", file_types=types)
        return str(result[0]) if result else None

    @_safe
    def pick_save(self, suggested: str = "") -> str | None:
        result = self._dialog("save", save_filename=suggested)
        if not result:
            return None
        return str(result if isinstance(result, str) else result[0])


def _ensure_streams() -> None:
    """No .exe sem console, ``sys.stdout``/``sys.stderr`` são None."""
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()


def main(argv: list[str] | None = None) -> int:
    _ensure_streams()
    try:
        import webview
    except ImportError:
        print('A interface precisa do pywebview: python -m pip install -e ".[gui]"',
              file=sys.stderr)  # fmt: skip
        return 2
    argv = list(argv or [])
    debug = "--debug" in argv
    report = next((a.split("=", 1)[1] for a in argv if a.startswith("--self-test=")), None)
    api = GuiApi()
    index = static_dir() / "index.html"
    window = webview.create_window(
        f"{TITLE} {__version__}", url=index.as_uri(), js_api=api,
        width=1400, height=900, min_size=(1000, 640),
    )  # fmt: skip
    api._window = window
    if report:
        threading.Thread(target=_self_test, args=(api, window, Path(report)), daemon=True).start()
    webview.start(debug=debug, private_mode=True)
    return 0


def _self_test(api: GuiApi, window: Any, report: Path) -> None:
    """Autoteste do pacote: painel carregado, ponte e uma tarefa pela CLI embutida."""
    result: dict[str, Any] = {}
    try:
        window.events.loaded.wait(60)
        time.sleep(3)
        result["panel_version"] = window.evaluate_js("document.getElementById('ver').textContent")
        result["status_ok"] = api.status().get("ok")
        job = api._jobs.start("autoteste", ["agent", "check", "--json"])
        api._jobs.wait(120)
        result["job_exit"] = job.exit_code
        result["job_lines"] = len(job.lines)
        text = "\n".join(job.lines[1:])
        result["check"] = json.loads(text[text.index("{") :]) if "{" in text else None
        if "--self-test-pipeline" in sys.argv:
            result["pipeline"] = _pipeline_test(api, report.parent / "selftest-obra")
    except Exception as exc:  # o relatório registra a falha
        result["error"] = f"{type(exc).__name__}: {exc}"
    report.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    window.destroy()


def _pipeline_test(api: GuiApi, root: Path) -> dict[str, Any]:
    """Obra sintética (texto inventado) processada pelo pacote: OCR, tradução e imagens."""
    from PIL import Image, ImageDraw, ImageFont

    from mcp_translate_img.render.fonts import bundled_dir

    work, out = root / "obra", root / "saida"
    work.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (900, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.ellipse((120, 140, 780, 460), outline="black", width=4, fill="white")
    font_path = next(bundled_dir().rglob("*.ttf"), None)
    font = ImageFont.truetype(str(font_path), 44) if font_path else ImageFont.load_default(44)
    draw.text((450, 270), "WHERE ARE YOU GOING?", fill="black", font=font, anchor="mm")
    draw.text((450, 330), "WAIT FOR ME!", fill="black", font=font, anchor="mm")
    image.save(work / "001.png")
    job = api._jobs.start("autoteste-obra", ["project", "run", str(work), "--output", str(out),
                                              "--from", "en", "--to", "pt-BR"],
                          then=[["project", "render", str(out), "--input", str(work),
                                 "--include-unreviewed"]])  # fmt: skip
    api._jobs.wait(900)
    units = json.loads(next((out / "pages").rglob("*.translation.json")).read_text("utf-8"))
    return {
        "exit": job.exit_code,
        "units": [(u.get("source_text"), u.get("styled_translation")) for u in units["units"]],
        "rendered": sorted(p.name for p in (out / "chapters").rglob("*.png")),
        "tail": job.lines[-4:],
    }


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1:]))
