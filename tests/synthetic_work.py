"""Obra sintética própria (categoria A: compartilhável) para avaliação da Fase 3.

Roteiro original escrito para os testes, com nomes e termos recorrentes entre
capítulos (para medir consistência) e traduções de referência em PT-BR escritas
pelo desenvolvedor (referência automática, **não** avaliação humana do
proprietário). Imagens geradas na hora com fontes do sistema.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tests.synthetic import Balloon, draw_page, find_font

PAGE_SIZE = (800, 1100)
CENTERS = ((400, 210), (400, 560), (400, 910))


@dataclass(frozen=True)
class Line:
    source: str  # texto no balão (quebras com "|")
    reference: str  # tradução de referência PT-BR (sem estilo v9)


# Capítulo → páginas → balões. Nomes/termos recorrentes: Jack Valantier, Mira,
# Kestrel (nave), warp drive, Ironhold (cidade).
EN_STORY: dict[str, list[list[Line]]] = {
    "Capitulo-01": [
        [
            Line("WHERE IS JACK|VALANTIER?", "Onde está Jack Valantier?"),
            Line("HE WENT TO|IRONHOLD.", "Ele foi para Ironhold."),
            Line("WE NEED HIM|NOW!", "Precisamos dele agora!"),
        ],
        [
            Line("THE KESTREL IS|READY TO LAUNCH.", "A Kestrel está pronta para decolar."),
            Line("IS THE WARP|DRIVE ONLINE?", "O motor de dobra está ligado?"),
            Line("NOT YET, MIRA.", "Ainda não, Mira."),
        ],
        [
            Line("HUH? WHAT WAS|THAT NOISE?", "Hã? Que barulho foi esse?"),
            Line("STAY BEHIND ME!", "Fique atrás de mim!"),
        ],
    ],
    "Capitulo-02": [
        [
            Line("MIRA, CAN YOU|HEAR ME?", "Mira, você consegue me ouvir?"),
            Line("JACK VALANTIER!|YOU CAME BACK!", "Jack Valantier! Você voltou!"),
            Line("I PROMISED,|DIDN'T I?", "Eu prometi, não prometi?"),
        ],
        [
            Line("THE WARP DRIVE|IS DAMAGED.", "O motor de dobra está danificado."),
            Line("CAN YOU FIX IT?", "Você consegue consertar?"),
            Line("GIVE ME|ONE HOUR.", "Me dê uma hora."),
        ],
        [
            Line("WE LEAVE IRONHOLD|AT DAWN.", "Partimos de Ironhold ao amanhecer."),
            Line("THANK YOU, JACK.", "Obrigada, Jack."),
        ],
    ],
    "Capitulo-03": [
        [
            Line("THE KESTREL IS|UNDER ATTACK!", "A Kestrel está sob ataque!"),
            Line("ACTIVATE THE|WARP DRIVE!", "Ative o motor de dobra!"),
        ],
        [
            Line("IT WORKED!|WE ESCAPED!", "Funcionou! Escapamos!"),
            Line("WELL DONE, MIRA.", "Muito bem, Mira."),
            Line("WHERE ARE WE|GOING NOW?", "Para onde vamos agora?"),
        ],
        [
            Line("BACK TO IRONHOLD.", "De volta para Ironhold."),
            Line("I'M NOT SURE|ABOUT THIS.", "Não tenho certeza disso."),
        ],
    ],
}

#: Capítulos em coreano e japonês (rota com pivô pelo inglês).
CJK_STORY: dict[str, tuple[str, list[list[Line]]]] = {
    "Capitulo-KO": (
        "ko",
        [
            [
                Line("괜찮아?", "Você está bem?"),
                Line("빨리 도망쳐!", "Fuja rápido!"),
                Line("고마워.", "Obrigado."),
            ]
        ],
    ),
    "Capitulo-JA": (
        "ja",
        [
            [
                Line("大丈夫？", "Você está bem?"),
                Line("早く逃げて！", "Fuja rápido!"),
                Line("ありがとう。", "Obrigado."),
            ]
        ],
    ),
}

GLOSSARY_YAML = """\
schema: mcp-translate-img/glossary
version: 1
id: obra-sintetica
source_language: en
target_language: pt-BR
entries:
  - {source: Jack Valantier, keep: true, category: character}
  - {source: Mira, keep: true, category: character}
  - {source: Kestrel, keep: true, category: other, gender: f, notes: nome da nave}
  - {source: Ironhold, keep: true, category: place}
  - {source: warp drive, target: motor de dobra, category: science, gender: m}
"""

TERMS = {"Jack Valantier": "Jack Valantier", "Mira": "Mira", "Kestrel": "Kestrel",
         "Ironhold": "Ironhold", "warp drive": "motor de dobra"}  # fmt: skip


def _page(lines: list[Line], script: str, size: int = 34) -> object:
    balloons = [
        Balloon(lines=line.source.split("|"), center=CENTERS[i], font_size=size, script=script)
        for i, line in enumerate(lines)
    ]
    return draw_page(PAGE_SIZE, balloons)


def build_work(root: Path, *, cjk: bool = False, chapters: int | None = None) -> dict[str, Line]:
    """Grava a obra em ``root`` e devolve ``{caminho/índice: Line}`` para avaliação."""
    expected: dict[str, Line] = {}
    script = "latin_comic" if find_font("latin_comic") else "latin"
    story = list(EN_STORY.items())[:chapters]
    pages: list[tuple[str, list[list[Line]], str]] = [(c, p, script) for c, p in story]
    if cjk:
        for chapter, (lang, cpages) in CJK_STORY.items():
            if find_font(lang):
                pages.append((chapter, cpages, lang))
    for chapter, chapter_pages, page_script in pages:
        for number, lines in enumerate(chapter_pages, start=1):
            path = root / chapter / f"{number:02d}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            _page(lines, page_script).save(path)  # type: ignore[attr-defined]
            for index, line in enumerate(lines):
                expected[f"{chapter}/{number:02d}.png#{index}"] = line
    return expected
