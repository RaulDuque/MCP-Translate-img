"""Integração com OCR real (RapidOCR + ONNX Runtime, CPU).

Requer o extra ``[ocr]``. Os modelos do perfil ``multi`` são copiados do wheel
``rapidocr`` para uma pasta temporária, **sem rede**. O perfil ``korean`` só é
testado se já tiver sido preparado na pasta padrão do usuário (``translate-img
models prepare --profile korean``).

Limiares baseados em medições reais (relatório da Fase 2), com folga para
variações entre CPUs e sistemas. Casos sem fonte adequada no sistema são pulados
(nunca dão falso sucesso).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("rapidocr", reason="extra [ocr] não instalado")
pytest.importorskip("onnxruntime", reason="extra [ocr] não instalado")

from mcp_translate_img.analysis import analyze_batch, analyze_image
from mcp_translate_img.config import AppConfig
from mcp_translate_img.layout import join_lines
from mcp_translate_img.ocr.models import prepare_models, resolve_models
from mcp_translate_img.validation import sha256_file
from tests.synthetic import build_cases, cer, save_case

pytestmark = pytest.mark.ocr

# Limite de CER por caso (0 = perfeito). Medido: 0.0 em todos os casos listados.
MAX_CER = {
    "english": 0.02,
    "portuguese_accents": 0.03,
    "multi_balloon": 0.03,
    "small_text": 0.08,
    "tilted_8deg": 0.08,
    "webtoon_tall": 0.05,
    "japanese_horizontal": 0.1,
    "japanese_vertical": 0.25,
    "chinese": 0.1,
}


@pytest.fixture(scope="session")
def models_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("models")
    prepare_models(["multi"], directory, allow_download=False)
    return directory


@pytest.fixture(scope="session")
def batch_result(
    models_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[tuple[dict[str, Any], dict[str, Any], Path]]:
    cases = {c.name: c for c in build_cases() if c.language != "ko"}
    inputs = tmp_path_factory.mktemp("synthetic")
    for case in cases.values():
        save_case(case, inputs)
    hashes = {p.name: sha256_file(p) for p in inputs.iterdir()}
    out = tmp_path_factory.mktemp("out") / "analysis"
    report = analyze_batch(
        inputs,
        output=out,
        config=AppConfig(models_dir=models_dir),
        diagnostics=True,
        ocr_profile="multi",  # linha de base da Fase 2 (o padrão agora é "auto")
    )
    assert {p.name: sha256_file(p) for p in inputs.iterdir()} == hashes, "originais intocados"
    by_name = {Path(img["name"]).stem: img for img in report.data["images"]}
    yield report.data, {"cases": cases, "by_name": by_name}, out


def _blocks(image: dict[str, Any]) -> list[str]:
    return [join_lines(g["text"].splitlines()) for g in image["groups"]]


def _match_cer(expected: list[str], got: list[str]) -> float:
    if not expected:
        return 0.0 if not got else 1.0
    remaining = list(got)
    total = 0.0
    for exp in expected:
        if not remaining:
            total += 1.0
            continue
        best = min(remaining, key=lambda g: cer(exp, g))
        total += cer(exp, best)
        remaining.remove(best)
    return total / len(expected)


@pytest.mark.parametrize("case_name", sorted(MAX_CER))
def test_recognition_quality(
    batch_result: tuple[dict[str, Any], dict[str, Any], Path], case_name: str
) -> None:
    _data, ctx, _out = batch_result
    if case_name not in ctx["cases"]:
        pytest.skip(f"sem fonte do sistema para o caso {case_name}")
    case = ctx["cases"][case_name]
    image = ctx["by_name"][case_name]
    got = _blocks(image)
    error = _match_cer(case.expected_blocks, got)
    assert error <= MAX_CER[case_name], f"{case_name}: CER {error:.3f} ({got})"
    assert len(image["groups"]) == len(case.expected_blocks), got
    for region in image["regions"]:
        b = region["bbox"]
        assert b["x"] >= 0 and b["x"] + b["width"] <= image["width"]
        assert b["y"] >= 0 and b["y"] + b["height"] <= image["height"]
        assert 0.0 <= region["confidence"] <= 1.0


@pytest.mark.parametrize(
    ("case_name", "language"),
    [
        ("english", "en"),
        ("portuguese_accents", "pt"),
        ("multi_balloon", "en"),
        ("japanese_horizontal", "ja"),
        ("chinese", "zh"),
    ],
)
def test_language_detected(
    batch_result: tuple[dict[str, Any], dict[str, Any], Path], case_name: str, language: str
) -> None:
    _data, ctx, _out = batch_result
    if case_name not in ctx["by_name"]:
        pytest.skip("sem fonte do sistema")
    assert ctx["by_name"][case_name]["language"]["language"] == language


def test_reading_order_multi_balloon(
    batch_result: tuple[dict[str, Any], dict[str, Any], Path],
) -> None:
    _data, ctx, _out = batch_result
    if "multi_balloon" not in ctx["by_name"]:
        pytest.skip("sem fonte do sistema")
    got = _blocks(ctx["by_name"]["multi_balloon"])
    expected = ctx["cases"]["multi_balloon"].expected_blocks
    assert [cer(e, g) < 0.1 for e, g in zip(expected, got, strict=True)] == [True] * 3


def test_no_text_image(batch_result: tuple[dict[str, Any], dict[str, Any], Path]) -> None:
    _data, ctx, _out = batch_result
    image = ctx["by_name"]["no_text"]
    assert image["has_text"] is False
    assert image["regions"] == []
    assert image["language"]["language"] == "und"


def test_tall_image_tiled(batch_result: tuple[dict[str, Any], dict[str, Any], Path]) -> None:
    _data, ctx, _out = batch_result
    if "webtoon_tall" not in ctx["by_name"]:
        pytest.skip("sem fonte do sistema")
    image = ctx["by_name"]["webtoon_tall"]
    assert any("blocos sobrepostos" in w for w in image["warnings"])
    assert len(image["groups"]) == 3


def test_vertical_text_flagged_for_review(
    batch_result: tuple[dict[str, Any], dict[str, Any], Path],
) -> None:
    _data, ctx, _out = batch_result
    if "japanese_vertical" not in ctx["by_name"]:
        pytest.skip("sem fonte japonesa no sistema")
    image = ctx["by_name"]["japanese_vertical"]
    assert image["groups"][0]["orientation"] == "vertical"
    assert image["needs_review"] is True
    assert any("vertical" in r for r in image["review_reasons"])


def test_batch_json_and_diagnostics(
    batch_result: tuple[dict[str, Any], dict[str, Any], Path],
) -> None:
    data, ctx, out = batch_result
    assert data["summary"]["failed"] == 0
    assert data["engine"]["ocr"]["name"] == "rapidocr"
    assert data["engine"]["ocr"]["execution"] == "CPU"
    assert {m["sha256"][:12] for m in data["engine"]["ocr"]["models"]} == {
        "090f04abcd9d", "e47acedf6632", "6f327246b503",
    }  # fmt: skip
    on_disk = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
    assert on_disk["summary"] == data["summary"]
    assert len(list((out / "diagnostics").glob("img-*.png"))) == len(ctx["by_name"])


def test_ocr_works_with_network_blocked(models_dir: Path, tmp_path: Path) -> None:
    """Demonstra o funcionamento offline: sockets bloqueados no processo inteiro."""
    cases = {c.name: c for c in build_cases()}
    if "english" not in cases:
        pytest.skip("sem fonte do sistema")
    image = save_case(cases["english"], tmp_path / "in")
    out = tmp_path / "out"
    code = f"""
import json, socket, sys
def _blocked(*a, **k):
    raise RuntimeError("REDE BLOQUEADA PELO TESTE")
socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
from mcp_translate_img.cli import main
rc = main(["analyze", {str(image)!r}, "--output", {str(out)!r},
           "--models-dir", {str(models_dir)!r}, "--json"])
sys.exit(rc)
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("MCP_TRANSLATE_IMG_")}
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8",
        env=env, timeout=300, check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "REDE BLOQUEADA" not in result.stderr
    data = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
    text = " ".join(_blocks(data["images"][0]))
    assert cer("WHAT ARE YOU DOING HERE?", text) <= MAX_CER["english"]


def test_korean_profile_if_prepared(tmp_path: Path) -> None:
    try:
        models = resolve_models("korean")
    except Exception:
        pytest.skip("perfil korean não preparado (translate-img models prepare --profile korean)")
    cases = {c.name: c for c in build_cases()}
    if "korean" not in cases:
        pytest.skip("sem fonte coreana no sistema")
    image = save_case(cases["korean"], tmp_path / "in")
    multi = analyze_image(
        image,
        output=tmp_path / "multi",
        ocr_profile="multi",
        config=AppConfig(models_dir=models.models_dir),
    )
    korean = analyze_image(
        image,
        output=tmp_path / "ko",
        ocr_profile="korean",
        config=AppConfig(models_dir=models.models_dir),
    )
    got = " ".join(_blocks(korean.data["images"][0]))
    assert cer("지금 뭐 하는 거야?", got) <= 0.05
    assert korean.data["images"][0]["language"]["language"] == "ko"
    # Documentado: o perfil multi (PP-OCRv6) não tem Hangul no dicionário.
    multi_text = " ".join(_blocks(multi.data["images"][0]))
    assert cer("지금 뭐 하는 거야?", multi_text) > 0.5
    # Perfil auto (padrão, Fase 3): sem --from, a segunda leitura corrige o Hangul.
    auto = analyze_image(
        image, output=tmp_path / "auto", config=AppConfig(models_dir=models.models_dir)
    )
    assert auto.data["engine"]["ocr"]["name"] == "rapidocr-auto"
    auto_text = " ".join(_blocks(auto.data["images"][0]))
    assert cer("지금 뭐 하는 거야?", auto_text) <= 0.05
    assert any("segunda leitura" in w for w in auto.data["images"][0]["warnings"])
    # Com --from ko o perfil coreano é usado direto (sem segunda leitura).
    direct = analyze_image(
        image,
        output=tmp_path / "direct",
        source_language="ko",
        config=AppConfig(models_dir=models.models_dir),
    )
    assert direct.data["engine"]["ocr"]["profile"] == "korean"


REFERENCES = {
    "image-english.png": ("NAH, I'D WIN.", None),
    "image-portugues.png": ("NÃO, EU GANHARIA.", "pt"),
}


@pytest.mark.parametrize("filename", sorted(REFERENCES))
def test_private_references_if_available(models_dir: Path, tmp_path: Path, filename: str) -> None:
    """Referências do proprietário: só locais, nunca versionadas nem copiadas."""
    ref_dir = Path(os.environ.get("TRANSLATE_IMG_REFERENCE_DIR", "reference"))
    path = ref_dir / filename
    if not path.is_file():
        pytest.skip(f"referência local ausente: {path}")
    before = sha256_file(path)
    report = analyze_image(path, output=tmp_path / "out", config=AppConfig(models_dir=models_dir))
    image = report.data["images"][0]
    expected, language = REFERENCES[filename]
    assert len(image["groups"]) == 1
    assert cer(expected, _blocks(image)[0]) <= 0.05
    if language:
        assert image["language"]["language"] == language
    else:  # "NAH, I'D WIN." tem só 8 letras: o detector deve se recusar a adivinhar
        assert image["language"]["language"] == "und"
    assert sha256_file(path) == before


def test_line_reading_does_not_disable_detection_on_the_next_page(models_dir: Path) -> None:
    """F4-01: o RapidOCR guarda os parâmetros da chamada anterior. Depois da releitura
    de uma linha (segunda passagem, sem detecção), a página seguinte era lida sem
    detecção e perdia quase todo o texto."""
    import numpy as np

    from mcp_translate_img.ocr.rapid import RapidOcrEngine

    case = next(c for c in build_cases() if c.name == "multi_balloon")
    engine = RapidOcrEngine(resolve_models("multi", models_dir), min_score=0.3)
    before = engine.read(case.image)
    line = np.ascontiguousarray(np.asarray(case.image.convert("RGB"))[:60, :200, ::-1])
    engine.read_line(line)
    after = engine.read(case.image)
    assert len(before.regions) >= 2
    assert [(r.text, r.bbox) for r in after.regions] == [(r.text, r.bbox) for r in before.regions]
