"""Segunda passagem seletiva de OCR (checkpoint 004-C §7 a §9, §33).

Arte sintética e frases inventadas. A maior parte dos testes usa um leitor falso
(respostas fixas por estratégia); os do fim usam o RapidOCR real, quando os
modelos estão preparados.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from mcp_translate_img.models import BoundingBox, OcrResult, TextRegion
from mcp_translate_img.ocr import second_pass as sp
from mcp_translate_img.ocr.second_pass import (
    SecondPassSettings,
    choose,
    find_missing_candidates,
    plausibility,
    run_second_pass,
    select_targets,
    strategies_for,
)


def _region(rid: str, x: int, y: int, w: int, h: int, text: str, conf: float = 0.99
            ) -> TextRegion:  # fmt: skip
    return TextRegion(id=rid, bbox=BoundingBox(x, y, w, h), text=text, confidence=conf)


class FakeReader:
    """Responde por estratégia; conta as chamadas."""

    def __init__(self, answers: dict[str, tuple[str, float]] | None = None,
                 default: tuple[str, float] = ("", 0.0)) -> None:  # fmt: skip
        self.answers = answers or {}
        self.default = default
        self.calls: list[tuple[int, int]] = []
        self.strategy: str | None = None

    def read_line(self, bgr: np.ndarray) -> tuple[str, float]:
        self.calls.append(bgr.shape[:2])
        return self.answers.get(self.strategy or "", self.default)


@pytest.fixture
def tracked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Registra a estratégia de cada tentativa (e a repassa ao leitor falso)."""
    used: list[str] = []
    original = sp.transform

    def spy(rgb: np.ndarray, strategy: str) -> np.ndarray:
        used.append(strategy)
        return original(rgb, strategy)

    monkeypatch.setattr(sp, "transform", spy)
    return used


def _blank(h: int = 400, w: int = 600) -> np.ndarray:
    return np.full((h, w, 3), 255, dtype=np.uint8)


def _run(reader: FakeReader, regions: list[TextRegion], tracked: list[str], **kw: Any
         ) -> tuple[list[TextRegion], Any, dict[str, Any]]:  # fmt: skip
    # O leitor falso responde pela última estratégia usada.
    class Bound(FakeReader):
        def read_line(self, bgr: np.ndarray) -> tuple[str, float]:
            reader.strategy = tracked[-1] if tracked else None
            return reader.read_line(bgr)

    settings = kw.pop("settings", SecondPassSettings(missing_text=False))
    return run_second_pass(Bound(), _blank(), regions, "en", settings, **kw)


# --------------------------------------------------------------- plausibilidade


@pytest.mark.parametrize(
    ("text", "low"),
    [
        ("THE LANTERN IS STILL BURNING.", False),
        ("AAAAH!", False),
        ("GRRR...", False),
        ("HMM?", False),
        ("QC", False),
        ("CHAPTER 12", False),
        ("204", False),
        ("XQZT PRK", True),
        ("WhyB", True),
        ("山山山", True),
        ("", True),
    ],
)
def test_plausibility(text: str, low: bool) -> None:
    assert (plausibility(text, "en") < 0.6) is low


# --------------------------------------------------------------- seleção e estratégias


def test_only_suspect_regions_are_selected_and_protected_ones_are_skipped() -> None:
    regions = [
        _region("r001", 10, 10, 200, 30, "THE GATE OPENS AT DAWN."),  # limpa
        _region("r002", 10, 60, 200, 30, "TH GTE OPNS", conf=0.55),  # suspeita
        _region("r003", 10, 110, 200, 30, "XQZT PRK", conf=0.5),  # suspeita, mas protegida
    ]
    found = select_targets(regions, 600, 400, "en", SecondPassSettings(), frozenset({"r003"}))
    assert [r.id for r, _ in found] == ["r002"]
    assert "low_confidence" in found[0][1]


def test_strategies_follow_the_reason_never_all() -> None:
    assert strategies_for(["vertical_text"], dark=False, limit=3)[:2] == ["rotate_cw", "rotate_ccw"]
    assert strategies_for(["low_confidence"], dark=True, limit=3)[0] == "invert"
    small = strategies_for(["small_text"], dark=False, limit=3)
    assert "upscale" in small and "rotate_cw" not in small
    assert len(strategies_for(["small_text", "large_lettering", "vertical_text"], True, 3)) == 3
    assert set(strategies_for(["large_lettering"], False, 6)) < set(sp.STRATEGIES)


# --------------------------------------------------------------- reconciliação


def test_higher_confidence_alone_does_not_win() -> None:
    original = _region("r001", 0, 0, 200, 30, "THE RIVER IS COLD", conf=0.7)
    alt = [("upscale", original.bbox, "XQZ RVR KLD", 0.99)]
    index, _ = choose(original, alt, "en", SecondPassSettings())
    assert index is None


def test_incomplete_text_is_recovered() -> None:
    original = _region("r001", 0, 0, 300, 30, "COS HS HIEEN", conf=0.62)
    alt = [("upscale", original.bbox, "COMMUNICATIONS HAVE BEEN", 0.99)]
    index, why = choose(original, alt, "en", SecondPassSettings())
    assert index == 0 and "plausibilidade" in why


def test_neighbour_duplicate_identical_and_letterless_are_refused() -> None:
    original = _region("r001", 0, 0, 200, 30, "TH LNTRN", conf=0.6)
    box = original.bbox
    settings = SecondPassSettings()
    assert choose(original, [("upscale", box, "THE LANTERN", 0.99)], "en", settings,
                  neighbours=["the lantern"])[0] is None  # fmt: skip
    assert choose(original, [("upscale", box, "th lntrn", 0.99)], "en", settings)[0] is None
    sym = _region("r002", 0, 0, 40, 30, "!!", conf=0.6)
    assert choose(sym, [("upscale", box, "1!", 0.99)], "en", settings)[0] is None
    url = _region("r003", 0, 0, 200, 30, "site.example/AbcdXyQwRt", conf=0.8)
    assert choose(url, [("upscale", box, "site.example/", 0.99)], "en", settings)[0] is None
    stroke = _region("r004", 0, 0, 40, 40, "X", conf=0.5)
    assert choose(stroke, [("upscale", box, "HH", 0.95)], "en", settings)[0] is None
    assert choose(stroke, [("upscale", box, "GRRR!", 0.97)], "en", settings)[0] == 0
    far = BoundingBox(500, 300, 50, 20)
    assert choose(original, [("upscale", far, "THE LANTERN", 0.99)], "en", settings)[0] is None


# --------------------------------------------------------------- execução e limites


def test_second_pass_replaces_records_raw_and_keeps_first_pass(tracked: list[str]) -> None:
    reader = FakeReader({"upscale": ("THE BRIDGE WILL HOLD.", 0.99)})
    regions = [
        _region("r001", 10, 10, 300, 30, "THE GATE OPENS AT DAWN."),
        _region("r002", 10, 60, 300, 30, "TH BRDG WLL HLD", conf=0.55),
    ]
    final, record, notes = _run(reader, regions, tracked)
    by_id = {r.id: r for r in final}
    assert by_id["r002"].text == "THE BRIDGE WILL HOLD."
    assert by_id["r001"].text == "THE GATE OPENS AT DAWN."
    assert notes["r002"] == {"ocr_pass": "second", "strategy": "upscale",
                             "first_pass_text": "TH BRDG WLL HLD"}  # fmt: skip
    data = record.to_dict()
    assert [r["text"] for r in data["first_pass_regions"]][1] == "TH BRDG WLL HLD"
    (target,) = data["targets"]
    assert target["selected"] == "upscale" and target["attempts"]
    assert all("text" in a for a in target["attempts"])


def test_attempt_limit_per_region_and_uncertain_flag(tracked: list[str]) -> None:
    reader = FakeReader(default=("XQ", 0.3))
    regions = [_region("r001", 10, 10, 200, 30, "XQZT PRK", conf=0.4)]
    settings = SecondPassSettings(missing_text=False, max_attempts=2)
    final, record, notes = _run(reader, regions, tracked, settings=settings)
    assert len(tracked) == 2
    assert final[0].text == "XQZT PRK"
    assert notes["r001"].get("uncertain") is True
    assert record.targets[0]["uncertain"] is True


def test_time_and_target_limits(tracked: list[str]) -> None:
    reader = FakeReader(default=("XQ", 0.3))
    regions = [_region(f"r{i:03d}", 10, 10 + 35 * i, 200, 30, "XQZT", conf=0.4)
               for i in range(8)]  # fmt: skip
    _, record, _ = _run(reader, regions, tracked,
                        settings=SecondPassSettings(missing_text=False, max_targets=3))  # fmt: skip
    assert len(record.targets) == 3 and "max_targets" in record.limits_hit
    tracked.clear()
    no_time = SecondPassSettings(missing_text=False, max_seconds=0.0)
    _, record, _ = _run(reader, regions, tracked, settings=no_time)
    assert "max_seconds" in record.limits_hit and not tracked


# --------------------------------------------------------------- texto ausente


def _font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


def _balloon_page(pattern: str = "text") -> np.ndarray:
    image = Image.new("RGB", (600, 500), (90, 110, 120))
    draw = ImageDraw.Draw(image)
    draw.ellipse((120, 120, 480, 380), fill="white", outline="black", width=4)
    if pattern == "text":
        draw.text((190, 210), "THE STORM IS", fill="black", font=_font(30))
        draw.text((200, 255), "COMING SOON", fill="black", font=_font(30))
    elif pattern == "screentone":
        for y in range(170, 330, 6):
            for x in range(170, 430, 6):
                draw.ellipse((x, y, x + 2, y + 2), fill="black")
    elif pattern == "hatch":
        for x in range(150, 450, 7):
            draw.line((x, 160, x + 60, 340), fill="black", width=2)
    return np.asarray(image)


def test_missing_text_candidate_found_only_where_there_is_no_ocr() -> None:
    page = _balloon_page("text")
    (box,) = find_missing_candidates(page, [], limit=5)
    assert 180 <= box.x <= 210 and 200 <= box.y <= 220
    covered = [_region("r001", 185, 205, 240, 85, "THE STORM IS COMING SOON")]
    assert find_missing_candidates(page, covered, limit=5) == []


@pytest.mark.parametrize("pattern", ["screentone", "hatch", "empty"])
def test_drawings_and_screentone_are_not_text_candidates(pattern: str) -> None:
    assert find_missing_candidates(_balloon_page(pattern), [], limit=5) == []


def test_missing_text_becomes_region_or_only_suggestion(tracked: list[str]) -> None:
    page = _balloon_page("text")
    answers = {"upscale": ("THE STORM IS", 0.97)}

    class Reader(FakeReader):
        def read_line(self, bgr: np.ndarray) -> tuple[str, float]:
            return answers.get(tracked[-1], ("", 0.0)) if tracked else ("", 0.0)

    settings = SecondPassSettings()
    final, record, notes = run_second_pass(Reader(), page, [], "en", settings)
    assert [r.id for r in final] == ["m001", "m002"]
    assert notes["m001"] == {"ocr_pass": "missing", "uncertain": True}
    assert record.missing[0]["accepted"] is True
    final, record, _ = run_second_pass(Reader(), page, [], "en", settings, allow_new=False)
    assert final == [] and "sugestão" in record.missing[0]["reason"]


def test_band_over_text_already_read_is_not_duplicated(
    tracked: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """F4-01: uma área clara grande (fundo do quadro) com texto já lido virava
    candidato; a faixa da linha, com a largura do quadro, era relida e duplicada."""
    page = _balloon_page("text")
    wide = BoundingBox(20, 200, 560, 100)
    monkeypatch.setattr(sp, "find_missing_candidates", lambda *_a, **_k: [wide])
    read = [_region("r001", 188, 207, 230, 34, "THE STORM IS"),
            _region("r002", 196, 252, 220, 34, "COMING SOON")]  # fmt: skip

    class Reader(FakeReader):
        def read_line(self, bgr: np.ndarray) -> tuple[str, float]:
            return ("THESTORMIS", 0.99)

    final, record, _ = run_second_pass(Reader(), page, read, "en", SecondPassSettings())
    assert [r.id for r in final] == ["r001", "r002"]
    lines = record.missing[0]["lines"]
    assert lines and all(line.get("skipped") for line in lines)
    assert record.missing[0]["accepted"] is False


def test_garbage_reading_does_not_hide_a_balloon_and_is_replaced(tracked: list[str]) -> None:
    """F4-03: um traço lido como "一" (confiança baixa) sobre o quadro inteiro fazia o
    balão parecer lido; a busca pulava o balão e o lixo disputava o espaço dele."""
    page = _balloon_page("text")
    garbage = _region("r001", 100, 100, 400, 300, "一", conf=0.31)
    assert not sp.is_credible(garbage, "en")
    assert find_missing_candidates(page, [], limit=5)
    answers = {"upscale": ("THE STORM IS", 0.97)}

    class Reader(FakeReader):
        def read_line(self, bgr: np.ndarray) -> tuple[str, float]:
            return answers.get(tracked[-1], ("", 0.0)) if tracked else ("", 0.0)

    settings = SecondPassSettings(max_targets=0)  # só a busca de texto ausente
    final, record, _ = run_second_pass(Reader(), page, [garbage], "en", settings)
    assert [r.id for r in final] == ["m001", "m002"]
    assert record.missing[0]["replaced_regions"][0]["id"] == "r001"


def test_credible_reading_still_covers_its_area() -> None:
    page = _balloon_page("text")
    read = _region("r001", 185, 205, 240, 85, "THE STORM IS COMING SOON", conf=0.4)
    assert sp.is_credible(read, "en")  # plausível, mesmo com confiança baixa
    assert find_missing_candidates(page, [read], limit=5) == []


def test_unreadable_candidate_is_not_invented(tracked: list[str]) -> None:
    final, record, _ = run_second_pass(FakeReader(default=("x1", 0.4)), _balloon_page("text"),
                                       [], "en", SecondPassSettings())  # fmt: skip
    assert final == [] and record.missing and record.missing[0]["accepted"] is False


# --------------------------------------------------------------- integração com o projeto


class _ReadLineEngine:
    """OCR falso com primeira passagem fixa e leitura de linha (segunda passagem)."""

    name = "fake"
    is_remote = False

    def __init__(self) -> None:
        self.read_calls = 0
        self.line_calls = 0

    def read(self, image: Image.Image) -> OcrResult:
        self.read_calls += 1
        regions = (
            _region("r001", 20, 20, 200, 30, "THE GATE OPENS AT DAWN."),
            _region("r002", 20, 120, 200, 30, "TH BRDG WLL HLD", conf=0.5),
        )
        return OcrResult(regions=regions, width=image.size[0], height=image.size[1],
                         elapsed_seconds=0.01)  # fmt: skip

    def read_line(self, bgr: np.ndarray) -> tuple[str, float]:
        self.line_calls += 1
        return "THE BRIDGE WILL HOLD.", 0.99

    def describe(self) -> dict[str, Any]:
        return {"name": "fake", "version": "test"}


def _work(root: Path) -> Path:
    path = root / "Obra" / "Cap-1" / "1.png"
    path.parent.mkdir(parents=True)
    Image.new("RGB", (400, 300), "white").save(path)
    return root / "Obra"


def _project(work: Path, out: Path, engine: _ReadLineEngine, second: bool) -> Any:
    from mcp_translate_img.translation import MockTranslationProvider
    from mcp_translate_img.translation import project as pj
    from tests.test_analysis import FakeDetector

    opts = pj.ProjectOptions(target_language="pt-BR", source_language="en",
                             ocr_second_pass=second)  # fmt: skip
    return pj.run_project(work, out, opts, engine=engine, detector=FakeDetector(),
                          provider=MockTranslationProvider())  # fmt: skip


def _analysis(out: Path) -> dict[str, Any]:
    (path,) = (out / "pages").rglob("*.analysis.json")
    return dict(json.loads(path.read_text(encoding="utf-8"))["images"][0])


def test_project_reuses_first_pass_when_only_second_pass_is_new(tmp_path: Path) -> None:
    work, out = _work(tmp_path), tmp_path / "saida"
    engine = _ReadLineEngine()
    _project(work, out, engine, second=False)
    assert engine.read_calls == 1 and engine.line_calls == 0
    assert "ocr_second_pass" not in _analysis(out)
    _project(work, out, engine, second=True)
    assert engine.read_calls == 1, "a primeira passagem foi reaproveitada"
    assert engine.line_calls >= 1
    image = _analysis(out)
    texts = {r["id"]: r for r in image["regions"]}
    assert texts["r002"]["text"] == "THE BRIDGE WILL HOLD."
    assert texts["r002"]["ocr_pass"] == "second"
    assert image["ocr_second_pass"]["first_pass_regions"][1]["text"] == "TH BRDG WLL HLD"
    manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
    (entry,) = manifest["pages"].values()
    assert entry["analysis_reused_first_pass"] is True
    _project(work, out, engine, second=True)
    assert engine.read_calls == 1 and engine.line_calls >= 1, "terceira execução: nada refeito"


def test_manual_ocr_correction_is_never_reread(tmp_path: Path) -> None:
    from mcp_translate_img.translation.review import REVIEW_FILE

    work, out = _work(tmp_path), tmp_path / "saida"
    engine = _ReadLineEngine()
    _project(work, out, engine, second=False)
    units = json.loads(next((out / "pages").rglob("*.translation.json")).read_text("utf-8"))
    target = next(u for u in units["units"] if "BRDG" in u["source_text"])
    review = {"schema": "mcp-translate-img/review", "version": 1, "units": {
        target["id"]: {"expected_source": target["source_text"],
                       "source_text": "THE OLD BRIDGE HOLDS."}}}  # fmt: skip
    (out / REVIEW_FILE).write_text(json.dumps(review), encoding="utf-8")
    _project(work, out, engine, second=True)
    image = _analysis(out)
    record = image["ocr_second_pass"]
    assert set(record["protected_regions"]) == {"r002"}
    assert all(t["region_id"] != "r002" for t in record["targets"])
    units = json.loads(next((out / "pages").rglob("*.translation.json")).read_text("utf-8"))
    corrected = next(u for u in units["units"] if u["id"] == target["id"])
    assert corrected["source_text_corrected"] == "THE OLD BRIDGE HOLDS."


# --------------------------------------------------------------- RapidOCR real

rapidocr = pytest.importorskip("rapidocr", reason="extra [ocr] não instalado")


@pytest.fixture(scope="module")
def engine(tmp_path_factory: pytest.TempPathFactory) -> Any:
    from mcp_translate_img.ocr.models import prepare_models, resolve_models
    from mcp_translate_img.ocr.rapid import RapidOcrEngine

    directory = tmp_path_factory.mktemp("models")
    try:
        prepare_models(["multi"], directory, allow_download=False)
    except Exception as exc:  # pragma: no cover - depende do cache local
        pytest.skip(f"modelos de OCR indisponíveis: {exc}")
    return RapidOcrEngine(resolve_models("multi", directory))


def _line(text: str, size: int, fg: str = "black", bg: str = "white") -> np.ndarray:
    font = _font(size)
    w = int(font.getlength(text)) + 16
    image = Image.new("RGB", (w, size + 12), bg)
    ImageDraw.Draw(image).text((8, 4), text, fill=fg, font=font)
    return np.asarray(image)


def _read(engine: Any, rgb: np.ndarray, strategy: str) -> str:
    text, _ = engine.read_line(sp.transform(rgb, strategy))
    return str(text).upper().replace(" ", "")


def test_real_small_text_with_upscale(engine: Any) -> None:
    assert "LANTERN" in _read(engine, _line("THE LANTERN", 9), "upscale")


def test_real_rotated_text_needs_rotation(engine: Any) -> None:
    vertical = np.ascontiguousarray(np.rot90(_line("NORTH TOWER", 28), k=1))
    assert "NORTHTOWER" in _read(engine, vertical, "rotate_cw")


def test_real_white_on_dark_with_invert(engine: Any) -> None:
    rgb = _line("SILENT NIGHT", 26, fg="white", bg="black")
    assert "SILENTNIGHT" in _read(engine, rgb, "invert")


def test_real_stylized_onomatopoeia_is_read(engine: Any) -> None:
    rgb = _line("KRAAAK!", 40)
    assert "KRA" in _read(engine, rgb, "binarize")
