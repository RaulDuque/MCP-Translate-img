"""Integração real da Fase 4: OCR (RapidOCR) + tradução offline + renderização.

Obra sintética **própria** com dois capítulos e balões de formas diferentes.
Requer os extras ``[ocr,translate,render]`` e o pacote ``en_pb`` preparado;
caso contrário é pulado (nunca dá falso sucesso). A rede é bloqueada.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("rapidocr", reason="extra [ocr] não instalado")
pytest.importorskip("ctranslate2", reason="extra [translate] não instalado")

from mcp_translate_img.config import AppConfig
from mcp_translate_img.ocr.models import prepare_models
from mcp_translate_img.render import project as rp
from mcp_translate_img.render.api import make_options
from mcp_translate_img.translation import packages as pk
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.argos import ArgosTranslationProvider
from tests.render_synthetic import Bubble, make_page
from tests.test_safe_output import snapshot

pytestmark = [pytest.mark.ocr, pytest.mark.translation]

PAGES = {
    "Cap 01/01.png": ("hatch", [Bubble(["WHO ARE YOU?"], (300, 200), "", font_ref="comic-neue-bold",
                                       size=(320, 160))]),
    "Cap 01/02.png": ("screentone", [Bubble(["WAIT FOR ME!"], (420, 300), "", shape="rect",
                                            font_ref="comic-neue-bold", size=(360, 160))]),
    "Cap 02/01.png": ("gradient", [Bubble(["WHERE IS", "THE KEY?"], (400, 300), "",
                                          font_ref="comic-neue-bold", size=(320, 190))]),
}  # fmt: skip


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_a: Any, **_k: Any) -> None:
        raise OSError("REDE BLOQUEADA no teste")

    monkeypatch.setattr(socket.socket, "connect", blocked)


def test_real_ocr_translation_render(tmp_path: Path, no_network: None) -> None:
    pytest.importorskip("cv2", reason="extra [render] não instalado")
    if not pk.check_package(pk.CATALOG["en_pb"]).ok:
        pytest.skip("pacote en_pb não preparado (translate-img mt-models prepare)")
    models = tmp_path / "ocr-models"
    prepare_models(["multi"], models, allow_download=False)
    work = tmp_path / "obra"
    for rel, (art, bubbles) in PAGES.items():
        image, _units = make_page((800, 600), bubbles, art=art)
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        image.save(work / rel)
    originals = snapshot(work)
    out = tmp_path / "projeto"
    options = pj.ProjectOptions(target_language="pt-BR", source_language="en", style_id="pt-BR-v9")
    report = pj.run_project(work, out, options, config=AppConfig(models_dir=models),
                            provider=ArgosTranslationProvider(threads=2))  # fmt: skip
    assert not report.failed
    render = rp.render_project(out, options=make_options(profile="pt-BR-v9"))
    assert snapshot(work) == originals, "originais intactos"
    assert not render.failed and len(render.rendered) == 3
    for rel in PAGES:
        doc = json.loads((out / "pages" / f"{rel}.render.json").read_text(encoding="utf-8"))
        assert doc["check"]["changed_outside_authorized"] == 0
        unit = doc["units"][0]
        assert unit["state"] == "rendered", (rel, unit["reasons"])
        assert unit["text"] == unit["text"].lower(), "v9: minúsculas"
        final = np.array(Image.open(out / "chapters" / rel).convert("RGB"))
        assert final.shape == (600, 800, 3)
    texts = [json.loads((out / "pages" / f"{r}.render.json").read_text("utf-8"))["units"][0]["text"]
             for r in PAGES]  # fmt: skip
    assert "chave" in texts[2], texts
    again = rp.render_project(out, options=make_options(profile="pt-BR-v9"))
    assert len(again.reused) == 3, "retomada reaproveita tudo"
