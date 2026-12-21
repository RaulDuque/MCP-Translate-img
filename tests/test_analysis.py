"""Pipeline de análise com motor OCR falso (unitário: sem modelos, sem ONNX)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from mcp_translate_img.analysis import ANALYSIS_SCHEMA, SCHEMA_VERSION, analyze_batch, analyze_image
from mcp_translate_img.config import AppConfig
from mcp_translate_img.errors import (
    AnalysisOutputExistsError,
    InputValidationError,
    OcrUnavailableError,
)
from mcp_translate_img.models import BoundingBox, LanguageGuess, OcrResult, TextRegion
from mcp_translate_img.validation import sha256_file


class FakeEngine:
    """Devolve regiões pré-definidas conforme o tamanho da imagem."""

    name = "fake"
    is_remote = False

    def __init__(
        self, by_size: dict[tuple[int, int], list[TextRegion]], fail: set[Any] | None = None
    ):
        self.by_size = by_size
        self.fail = fail or set()
        self.calls = 0

    def read(self, image: Image.Image) -> OcrResult:
        self.calls += 1
        if image.size in self.fail:
            raise RuntimeError("motor falhou nesta página")
        regions = self.by_size.get(image.size, [])
        return OcrResult(
            regions=tuple(regions), width=image.size[0], height=image.size[1], elapsed_seconds=0.01
        )

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "version": "test"}


class FakeDetector:
    def detect(self, text: str) -> LanguageGuess:
        if "OLÁ" in text.upper():
            return LanguageGuess(language="pt", confidence=0.95, method="fake")
        if text.strip():
            return LanguageGuess(language="en", confidence=0.9, method="fake")
        return LanguageGuess(language="und", method="fake", reason="vazio")

    def describe(self) -> dict[str, Any]:
        return {"name": "fake-lang"}


def region(rid: str, x: int, y: int, text: str, conf: float = 0.95) -> TextRegion:
    return TextRegion(
        id=rid,
        bbox=BoundingBox(x, y, 120, 30),
        polygon=((x, y), (x + 120, y), (x + 120, y + 30), (x, y + 30)),
        text=text,
        confidence=conf,
    )


def save_png(path: Path, size: tuple[int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, "white").save(path)
    return path


@pytest.fixture
def engine() -> FakeEngine:
    return FakeEngine(
        {
            (400, 300): [
                region("r001", 50, 40, "HELLO THERE"),
                region("r002", 50, 72, "MY FRIEND"),
            ],
            (500, 300): [
                region("r001", 300, 40, "OLÁ AMIGO"),
                region("r002", 20, 200, "SEE YOU", conf=0.4),
            ],
        }
    )


def test_single_image_json_contract(tmp_path: Path, engine: FakeEngine) -> None:
    img = save_png(tmp_path / "in" / "page.png", (400, 300))
    before = sha256_file(img)
    report = analyze_image(
        img, output=tmp_path / "out", engine=engine, detector=FakeDetector(), diagnostics=True
    )
    data = json.loads(report.json_path.read_text(encoding="utf-8"))
    assert data == report.data
    assert data["schema"] == ANALYSIS_SCHEMA and data["schema_version"] == SCHEMA_VERSION
    assert data["tool"]["version"]
    assert data["engine"]["ocr"] == {"name": "fake", "version": "test"}
    assert data["settings"]["grouping_note"].startswith("agrupamento heurístico")
    image = data["images"][0]
    assert image["id"] == "img-0001"
    assert (image["width"], image["height"]) == (400, 300)
    assert image["sha256"] == before
    assert image["has_text"] is True
    assert image["language"]["language"] == "en"
    assert [r["id"] for r in image["regions"]] == ["r001", "r002"]
    assert image["regions"][0]["polygon"] == [[50, 40], [170, 40], [170, 70], [50, 70]]
    assert image["regions"][0]["group_id"] == "g001"
    assert len(image["groups"]) == 1
    assert image["groups"][0]["text"] == "HELLO THERE\nMY FRIEND"
    assert image["groups"][0]["text_joined"] == "HELLO THERE MY FRIEND"
    assert image["groups"][0]["method"] == "heuristic_proximity_v1"
    assert image["needs_review"] is False
    assert image["timing"]["ocr_seconds"] == 0.01
    assert image["diagnostic_image"] == "diagnostics/img-0001.png"
    diag = report.output_dir / "diagnostics" / "img-0001.png"
    assert Image.open(diag).size == (400, 300)
    assert sha256_file(img) == before, "original intocado"
    assert data["errors"] == []


def test_batch_zip_with_corrupt_and_failing_pages(tmp_path: Path, engine: FakeEngine) -> None:
    def png(size: tuple[int, int]) -> bytes:
        buf = io.BytesIO()
        Image.new("RGB", size, "white").save(buf, format="PNG")
        return buf.getvalue()

    archive = tmp_path / "ch.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("01.png", png((400, 300)))
        zf.writestr("02.png", png((400, 300))[:40])  # corrompida
        zf.writestr("03.png", png((500, 300)))
        zf.writestr("04.png", png((600, 300)))  # motor falha
        zf.writestr("05.png", png((700, 300)))  # sem texto
    engine.fail = {(600, 300)}
    before = sha256_file(archive)
    report = analyze_batch(archive, output=tmp_path / "out", engine=engine, detector=FakeDetector())
    data = report.data
    assert engine.calls == 4, "mesma instância reutilizada nas páginas decodificáveis"
    assert data["input"]["kind"] == "zip"
    assert data["summary"] == data["summary"] | {
        "images": 5, "analyzed": 3, "failed": 2, "with_text": 2, "needs_review": 1,
    }  # fmt: skip
    assert [e["id"] for e in data["images"]] == ["img-0001", "img-0003", "img-0005"]
    assert [(e["id"], e["stage"]) for e in data["errors"]] == [
        ("img-0002", "ingestion"),
        ("img-0004", "analysis"),
    ]
    page3 = data["images"][1]
    assert page3["languages"] == {"en": 1, "pt": 1}, "idiomas diferentes na mesma imagem"
    assert page3["needs_review"] is True
    assert any("r002" in reason for reason in page3["review_reasons"])
    assert [r["low_confidence"] for r in page3["regions"]] == [False, True]
    empty = data["images"][2]
    assert empty["has_text"] is False and empty["regions"] == [] and empty["groups"] == []
    assert "nenhum texto" in " ".join(empty["warnings"])
    assert not report.ok and report.failed == 2
    assert sha256_file(archive) == before


def test_manual_language_skips_detection(tmp_path: Path, engine: FakeEngine) -> None:
    img = save_png(tmp_path / "in" / "p.png", (500, 300))
    report = analyze_image(img, output=tmp_path / "out", engine=engine, source_language="pt-br")
    image = report.data["images"][0]
    assert image["language"]["method"] == "manual"
    assert {g["language"]["language"] for g in image["groups"]} == {"pt-BR"}
    assert report.data["engine"]["language"]["name"] == "manual"
    assert report.data["settings"]["source_language"] == "pt-BR"


def test_reading_direction_rtl(tmp_path: Path, engine: FakeEngine) -> None:
    img = save_png(tmp_path / "in" / "p.png", (500, 300))
    engine.by_size[(500, 300)] = [region("r001", 20, 40, "LEFT"), region("r002", 300, 40, "RIGHT")]
    ltr = analyze_image(img, output=tmp_path / "ltr", engine=engine, detector=FakeDetector())
    rtl = analyze_image(
        img,
        output=tmp_path / "rtl",
        engine=engine,
        detector=FakeDetector(),
        reading_direction="rtl",
    )
    assert [g["text"] for g in ltr.data["images"][0]["groups"]] == ["LEFT", "RIGHT"]
    assert [g["text"] for g in rtl.data["images"][0]["groups"]] == ["RIGHT", "LEFT"]


def test_existing_output_requires_overwrite(tmp_path: Path, engine: FakeEngine) -> None:
    img = save_png(tmp_path / "in" / "p.png", (400, 300))
    out = tmp_path / "out"
    analyze_image(img, output=out, engine=engine, detector=FakeDetector(), diagnostics=True)
    other = out / "notas-do-usuario.txt"
    other.write_text("não apagar")
    with pytest.raises(AnalysisOutputExistsError):
        analyze_image(img, output=out, engine=engine, detector=FakeDetector())
    analyze_image(
        img, output=out, engine=engine, detector=FakeDetector(), diagnostics=True, overwrite=True
    )
    assert other.read_text() == "não apagar", "--overwrite só remove arquivos gerados"


def test_models_missing_fails_before_writing(tmp_path: Path) -> None:
    img = save_png(tmp_path / "in" / "p.png", (400, 300))
    out = tmp_path / "out"
    config = AppConfig(models_dir=tmp_path / "no-models")
    with pytest.raises(OcrUnavailableError, match="models prepare"):
        analyze_image(img, output=out, config=config)
    assert not out.exists()


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"source_language": "english"}, "idioma"),
        ({"reading_direction": "ttb"}, "direção"),
    ],
)
def test_invalid_options(
    tmp_path: Path, engine: FakeEngine, kwargs: dict[str, str], match: str
) -> None:
    img = save_png(tmp_path / "in" / "p.png", (400, 300))
    with pytest.raises(InputValidationError, match=match):
        analyze_image(img, output=tmp_path / "out", engine=engine, **kwargs)  # type: ignore[arg-type]
    assert not (tmp_path / "out").exists()


def test_analyze_image_rejects_directory(tmp_path: Path, engine: FakeEngine) -> None:
    save_png(tmp_path / "in" / "p.png", (400, 300))
    with pytest.raises(InputValidationError, match="analyze_batch"):
        analyze_image(tmp_path / "in", output=tmp_path / "out", engine=engine)


def test_output_inside_input_rejected(tmp_path: Path, engine: FakeEngine) -> None:
    save_png(tmp_path / "in" / "p.png", (400, 300))
    with pytest.raises(InputValidationError, match="dentro da pasta de entrada"):
        analyze_batch(tmp_path / "in", output=tmp_path / "in" / "out", engine=engine)
