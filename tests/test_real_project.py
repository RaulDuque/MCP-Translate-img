"""Integração real: OCR (RapidOCR) + tradução offline (CTranslate2) numa obra
sintética própria com vários capítulos, retomada e consistência terminológica.

Requer os extras ``[ocr,translate]`` e o pacote ``en_pb`` preparado; caso
contrário é pulado (nunca dá falso sucesso). A rede é bloqueada.
"""

from __future__ import annotations

import json
import socket
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("rapidocr", reason="extra [ocr] não instalado")
pytest.importorskip("ctranslate2", reason="extra [translate] não instalado")

from mcp_translate_img.config import AppConfig
from mcp_translate_img.ocr.models import prepare_models
from mcp_translate_img.translation import packages as pk
from mcp_translate_img.translation import project as pj
from mcp_translate_img.translation.argos import ArgosTranslationProvider
from tests.synthetic_work import GLOSSARY_YAML, TERMS, build_work
from tests.test_safe_output import snapshot

pytestmark = [pytest.mark.ocr, pytest.mark.translation]


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_a: Any, **_k: Any) -> None:
        raise OSError("REDE BLOQUEADA no teste")

    monkeypatch.setattr(socket.socket, "connect", blocked)


def test_real_multi_chapter_project(tmp_path: Path, no_network: None) -> None:
    if not pk.check_package(pk.CATALOG["en_pb"]).ok:
        pytest.skip("pacote en_pb não preparado (translate-img mt-models prepare)")
    models = tmp_path / "ocr-models"
    prepare_models(["multi"], models, allow_download=False)
    work = tmp_path / "obra"
    expected = build_work(work, chapters=2)
    originals = snapshot(work)
    glossary = tmp_path / "g.yaml"
    glossary.write_text(GLOSSARY_YAML, encoding="utf-8")
    options = pj.ProjectOptions(target_language="pt-BR", source_language="en",
                                style_id="pt-BR-v9", work_glossary=glossary)  # fmt: skip
    config = AppConfig(models_dir=models)
    out = tmp_path / "projeto"
    provider = ArgosTranslationProvider(threads=2)
    # Interrompe depois do capítulo 1 (seleção) e retoma a obra inteira.
    partial = replace(options, chapters=("Capitulo-01",))
    report = pj.run_project(work, out, partial, config=config, provider=provider)
    assert len(report.processed) == 3 and not report.failed
    report = pj.run_project(work, out, options, config=config, provider=provider)
    assert len(report.reused) == 3 and len(report.processed) == 3 and not report.failed

    rendered: dict[str, set[str]] = {}
    for key, line in expected.items():
        page, index = key.split("#")
        data = json.loads((out / f"pages/{page}.translation.json").read_text(encoding="utf-8"))
        units = sorted(data["units"], key=lambda u: u["bbox"]["y"])
        unit = units[int(index)]
        text = unit["styled_translation"] or ""
        assert text, f"sem tradução: {line.source}"
        assert text == text.lower(), "v9: minúsculas"
        for term, target in TERMS.items():
            if term.lower() in line.source.lower():
                assert target.lower() in text.lower(), f"{term} → {target} em {text!r}"
                rendered.setdefault(term, set()).add(target.lower())
    assert all(len(v) == 1 for v in rendered.values()), "terminologia consistente"
    assert {"Jack Valantier", "Mira", "Ironhold", "warp drive"} <= set(rendered)
    manifest = pj.load_manifest(out)
    assert manifest is not None
    assert manifest["engines"]["translation"]["name"] == "argos-ct2"
    assert [c["id"] for c in manifest["chapters"]] == ["Capitulo-01", "Capitulo-02"]
    assert (out / "exports/Capitulo-02/capitulo.script.txt").is_file()
    assert snapshot(work) == originals
