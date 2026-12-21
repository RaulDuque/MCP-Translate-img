"""Gerador de imagens sintéticas próprias para testes e benchmark.

Todas as imagens são geradas na hora, com fontes do sistema. Nenhuma arte de
terceiros é usada. Cada caso traz o texto esperado (``expected``) por bloco,
para medir a precisão.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES: dict[str, list[str]] = {
    "latin": [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/comic.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ],
    "latin_comic": [
        "C:/Windows/Fonts/comicbd.ttf",
        "C:/Windows/Fonts/comic.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "ja": [
        "C:/Windows/Fonts/msgothic.ttc",
        "C:/Windows/Fonts/YuGothM.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    ],
    "ko": [
        "C:/Windows/Fonts/malgun.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    ],
    "zh": [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simsun.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    ],
}


def find_font(script: str) -> str | None:
    for candidate in FONT_CANDIDATES[script]:
        if Path(candidate).exists():
            return candidate
    return None


@dataclass
class Balloon:
    lines: Sequence[str]
    center: tuple[int, int]
    font_size: int = 36
    script: str = "latin"
    vertical: bool = False


@dataclass
class SyntheticCase:
    name: str
    image: Image.Image
    expected_blocks: list[str]
    language: str | None
    notes: str = ""
    tags: list[str] = field(default_factory=list)


def _font(script: str, size: int) -> ImageFont.FreeTypeFont:
    path = find_font(script)
    if path is None:
        raise FileNotFoundError(f"nenhuma fonte disponível para {script}")
    return ImageFont.truetype(path, size)


def draw_page(
    size: tuple[int, int],
    balloons: Sequence[Balloon],
    *,
    background: tuple[int, int, int] = (200, 200, 200),
) -> Image.Image:
    """Página cinza com balões brancos (elipses de contorno preto) e texto preto."""
    page = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(page)
    # Hachuras diagonais imitam arte de fundo, para não ser uma página "limpa demais".
    for x in range(-size[1], size[0], 40):
        draw.line([(x, 0), (x + size[1], size[1])], fill=(170, 170, 170), width=3)
    for balloon in balloons:
        font = _font(balloon.script, balloon.font_size)
        spacing = int(balloon.font_size * 0.25)
        cx, cy = balloon.center
        if balloon.vertical:
            col_w = int(balloon.font_size * 1.4)
            width = col_w * len(balloon.lines)
            height = max(len(line) for line in balloon.lines) * int(balloon.font_size * 1.15)
        else:
            boxes = [draw.textbbox((0, 0), line, font=font) for line in balloon.lines]
            width = max(b[2] - b[0] for b in boxes)
            line_h = max(b[3] - b[1] for b in boxes)
            height = len(balloon.lines) * line_h + (len(balloon.lines) - 1) * spacing
        pad_x, pad_y = int(width * 0.35) + 20, int(height * 0.45) + 20
        draw.ellipse(
            [cx - width // 2 - pad_x, cy - height // 2 - pad_y,
             cx + width // 2 + pad_x, cy + height // 2 + pad_y],
            fill=(255, 255, 255), outline=(0, 0, 0), width=4,
        )  # fmt: skip
        if balloon.vertical:
            # Colunas da direita para a esquerda, caracteres de cima para baixo.
            step = int(balloon.font_size * 1.15)
            for col, line in enumerate(balloon.lines):
                x = cx + width // 2 - (col + 1) * col_w + (col_w - balloon.font_size) // 2
                for i, ch in enumerate(line):
                    draw.text((x, cy - height // 2 + i * step), ch, font=font, fill=(0, 0, 0))
        else:
            draw.multiline_text(
                (cx, cy), "\n".join(balloon.lines), font=font, fill=(0, 0, 0),
                anchor="mm", align="center", spacing=spacing,
            )  # fmt: skip
    return page


def normalize_text(text: str) -> str:
    """Normalização para comparar: NFC, maiúsculas, espaços colapsados, sem espaço antes
    de pontuação."""
    text = unicodedata.normalize("NFC", text).upper()
    text = " ".join(text.split())
    for p in ",.!?;:":
        text = text.replace(" " + p, p)
    return text


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i]
        for j, cb in enumerate(b, start=1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(expected: str, got: str) -> float:
    """Character Error Rate após ``normalize_text`` (0 = perfeito)."""
    e, g = normalize_text(expected), normalize_text(got)
    if not e:
        return 0.0 if not g else 1.0
    return levenshtein(e, g) / len(e)


def build_cases() -> list[SyntheticCase]:
    """Casos padrão. Casos sem fonte disponível são omitidos (sem falso sucesso)."""
    cases: list[SyntheticCase] = []

    def add(name: str, script: str, factory: object) -> None:
        if find_font(script) is None:
            return
        assert callable(factory)
        cases.append(factory())

    add("english", "latin_comic", lambda: SyntheticCase(
        name="english",
        image=draw_page((900, 700), [
            Balloon(["WHAT ARE YOU", "DOING HERE?"], (450, 330), 44, "latin_comic"),
        ]),
        expected_blocks=["WHAT ARE YOU DOING HERE?"],
        language="en",
        tags=["en"],
    ))  # fmt: skip
    add("portuguese_accents", "latin", lambda: SyntheticCase(
        name="portuguese_accents",
        image=draw_page((900, 700), [
            Balloon(["NÃO, VOCÊ ESTÁ", "ENGANADO! ISSO É", "UMA AÇÃO INÚTIL."],
                    (450, 350), 40, "latin"),
        ]),
        expected_blocks=["NÃO, VOCÊ ESTÁ ENGANADO! ISSO É UMA AÇÃO INÚTIL."],
        language="pt",
        tags=["pt", "accents"],
    ))  # fmt: skip
    add("multi_balloon", "latin", lambda: SyntheticCase(
        name="multi_balloon",
        image=draw_page((1000, 1300), [
            Balloon(["I TOLD YOU", "ALREADY."], (280, 220), 38, "latin"),
            Balloon(["THEN WHY ARE", "YOU STILL HERE?"], (720, 330), 38, "latin"),
            Balloon(["BECAUSE I", "WANTED TO", "SEE YOU AGAIN."], (420, 950), 38, "latin"),
        ]),
        expected_blocks=[
            "I TOLD YOU ALREADY.",
            "THEN WHY ARE YOU STILL HERE?",
            "BECAUSE I WANTED TO SEE YOU AGAIN.",
        ],
        language="en",
        tags=["en", "multi"],
    ))  # fmt: skip
    add("small_text", "latin", lambda: SyntheticCase(
        name="small_text",
        image=draw_page((900, 600), [
            Balloon(["this is a very small", "line of text here"], (450, 300), 16, "latin"),
        ]),
        expected_blocks=["this is a very small line of text here"],
        language="en",
        tags=["en", "small"],
    ))  # fmt: skip

    def _tilted() -> SyntheticCase:
        page = draw_page((900, 700), [
            Balloon(["THIS TEXT IS", "SLIGHTLY TILTED"], (450, 350), 40, "latin"),
        ])  # fmt: skip
        page = page.rotate(8, resample=Image.Resampling.BICUBIC, expand=False,
                           fillcolor=(200, 200, 200))  # fmt: skip
        return SyntheticCase(
            name="tilted_8deg",
            image=page,
            expected_blocks=["THIS TEXT IS SLIGHTLY TILTED"],
            language="en",
            tags=["en", "tilted"],
        )

    add("tilted", "latin", _tilted)
    cases.append(
        SyntheticCase(
            name="no_text",
            image=draw_page((800, 600), []),
            expected_blocks=[],
            language=None,
            tags=["empty"],
        )
    )
    add("webtoon_tall", "latin", lambda: SyntheticCase(
        name="webtoon_tall",
        image=draw_page((720, 5200), [
            Balloon(["FIRST PANEL", "STARTS HERE."], (360, 400), 34, "latin"),
            Balloon(["MIDDLE OF THE", "LONG STRIP."], (360, 2600), 34, "latin"),
            Balloon(["AND THIS IS", "THE END."], (360, 4800), 34, "latin"),
        ]),
        expected_blocks=[
            "FIRST PANEL STARTS HERE.", "MIDDLE OF THE LONG STRIP.", "AND THIS IS THE END.",
        ],
        language="en",
        tags=["en", "tall", "tiling"],
    ))  # fmt: skip
    add("japanese_horizontal", "ja", lambda: SyntheticCase(
        name="japanese_horizontal",
        image=draw_page((900, 700), [
            Balloon(["お前は何をしているんだ？"], (450, 350), 40, "ja"),
        ]),
        expected_blocks=["お前は何をしているんだ？"],
        language="ja",
        tags=["ja"],
    ))  # fmt: skip
    add("japanese_vertical", "ja", lambda: SyntheticCase(
        name="japanese_vertical",
        image=draw_page((700, 900), [
            Balloon(["お前は", "何者だ"], (350, 450), 44, "ja", vertical=True),
        ]),
        expected_blocks=["お前は何者だ"],
        language="ja",
        notes="texto vertical: colunas da direita para a esquerda",
        tags=["ja", "vertical"],
    ))  # fmt: skip
    add("chinese", "zh", lambda: SyntheticCase(
        name="chinese",
        image=draw_page((900, 700), [Balloon(["你到底在做什么呢？"], (450, 350), 40, "zh")]),
        expected_blocks=["你到底在做什么呢？"],
        language="zh",
        tags=["zh"],
    ))  # fmt: skip
    add("korean", "ko", lambda: SyntheticCase(
        name="korean",
        image=draw_page((900, 700), [Balloon(["지금 뭐 하는 거야?"], (450, 350), 40, "ko")]),
        expected_blocks=["지금 뭐 하는 거야?"],
        language="ko",
        tags=["ko"],
    ))  # fmt: skip
    return cases


def save_case(case: SyntheticCase, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{case.name}.png"
    case.image.save(path, format="PNG")
    return path
