"""F4-12: roteiro de avaliação humana (local) e agregação das notas.

Montar a avaliação (sorteio com semente fixa, tudo local)::

    python scripts/human_eval.py make --out M-teste/avaliacao-humana \\
        --set "D=C:/tmp/evalD/en:C:/tmp/conjD/en:10" \\
        --set "livre=C:/tmp/evalPC/ep06:M-teste/livre/pepper-carrot/ep06/en:5" \\
        --set "obra=M-teste/<obra>-PTBR-F4:M-teste/<obra>:10"

Cada ``--set`` é ``nome=pasta_do_projeto:pasta_das_originais:quantidade``. Para
cada página sorteada é gravada uma imagem com a original à esquerda e a
traduzida à direita, e uma linha em ``avaliacao.csv`` para as notas.
``TEXTOS.md`` lista, por página, o texto lido e a tradução de cada unidade,
inclusive as que não foram desenhadas: é ali que se avalia a tradução.

Agregar (só médias e contagens; os comentários não saem do arquivo)::

    python scripts/human_eval.py summarize M-teste/avaliacao-humana/avaliacao.csv

As imagens e o CSV ficam onde ``--out`` mandar. Use uma pasta fora do Git ou
``M-teste/`` (regra 19). Nada é enviado para fora.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from pathlib import Path
from statistics import mean

from PIL import Image

CRITERIA = ("fidelidade", "portugues", "legibilidade", "limpeza", "preservacao_arte")
FIELDS = ("id", "conjunto", "pagina", *CRITERIA, "observacoes")
MAX_HEIGHT = 2400
GUIDE = """# Avaliação humana da Fase 4 (F4-12)

Abra cada imagem `NN_<conjunto>.png`: à esquerda está a original, à direita a
traduzida. Em `TEXTOS.md` está o texto lido e a tradução de cada balão da página,
inclusive dos que não foram desenhados. Dê uma nota de 1 a 5 em cada coluna de `avaliacao.csv`:

| Coluna | 1 | 5 |
|---|---|---|
| fidelidade | sentido errado | sentido e tom corretos |
| portugues | gramática ou frase errada, soa traduzido | português correto e natural |
| legibilidade | não dá para ler | lê-se como um quadrinho publicado |
| limpeza | restos do texto original ou manchas | sem vestígio do original |
| preservacao_arte | a arte foi danificada | a arte está intacta |

- **O principal são `fidelidade` e `portugues`** (a tradução). As outras três
  avaliam o desenho automático, que o editor permite corrigir depois.
- Deixe em branco o que não se aplica (por exemplo, uma página sem texto).
- Em `observacoes`, anote o problema principal com poucas palavras. Esse texto
  fica só neste arquivo.
- Ao terminar: `python scripts/human_eval.py summarize <este>/avaliacao.csv`.
"""


def _pages(project: Path) -> list[tuple[str, Path, Path]]:
    """(página, imagem renderizada, ``render.json``) das páginas desenhadas."""
    out = []
    for doc in sorted((project / "pages").rglob("*.render.json")):
        data = json.loads(doc.read_text(encoding="utf-8"))
        output = (data.get("output") or {}).get("file")
        page = (data.get("page") or {}).get("path")
        if output and page and (project / output).is_file():
            out.append((str(page), project / output, doc))
    return out


def _cell(text: object) -> str:
    return " ".join(str(text or "").split()).replace("|", "\\|") or "—"


def _texts(key: str, page: str, render_doc: Path) -> str:
    """Tabela texto lido → tradução das unidades da página."""
    lines = [f"## {key} — {page}", "", "| # | Lido (origem) | Tradução | Desenhado |",
             "|---|---|---|---|"]  # fmt: skip
    doc = render_doc.with_name(render_doc.name.replace(".render.json", ".translation.json"))
    if not doc.is_file():
        return "\n".join([*lines, "", "(sem arquivo de tradução)", ""])
    render = json.loads(render_doc.read_text(encoding="utf-8"))
    states = {str(o.get("unit_id")): str(o.get("state")) for o in render.get("units") or []}
    units = json.loads(doc.read_text(encoding="utf-8")).get("units") or []
    for n, unit in enumerate(units, 1):
        source = unit.get("source_text_corrected") or unit.get("source_text")
        target = unit.get("final_translation") or unit.get("styled_translation")
        drawn = "sim" if states.get(str(unit.get("id"))) in ("rendered", "review") else "não"
        lines.append(f"| {n} | {_cell(source)} | {_cell(target)} | {drawn} |")
    if not units:
        lines.append("| — | (nenhum texto encontrado) | — | — |")
    return "\n".join([*lines, ""])


def _pair(original: Path, rendered: Path) -> Image.Image:
    left = Image.open(original).convert("RGB")
    right = Image.open(rendered).convert("RGB")
    if right.size != left.size:
        right = right.resize(left.size)
    gap = 16
    sheet = Image.new("RGB", (left.width * 2 + gap, left.height), (128, 128, 128))
    sheet.paste(left, (0, 0))
    sheet.paste(right, (left.width + gap, 0))
    if sheet.height > MAX_HEIGHT:
        scale = MAX_HEIGHT / sheet.height
        sheet = sheet.resize((round(sheet.width * scale), MAX_HEIGHT))
    return sheet


def make(out: Path, sets: list[str], seed: int) -> int:
    if out.exists() and any(out.iterdir()):
        print(f"{out} já existe e não está vazia; escolha outra pasta", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    rows = []
    texts = [
        "# Textos das páginas sorteadas",
        "",
        "Avalie aqui `fidelidade` e `portugues`: o texto lido e a tradução de cada",
        "unidade, inclusive as que não foram desenhadas na imagem.",
        "",
    ]
    number = 0
    for spec in sets:
        name, _, rest = spec.partition("=")
        # Caminhos do Windows têm ":" na unidade; o último ":" separa a quantidade.
        joined, _, count = rest.rpartition(":")
        project, source = _split_paths(joined)
        pages = _pages(Path(project))
        chosen = sorted(rng.sample(pages, min(int(count), len(pages))))
        for page, rendered, render_doc in chosen:
            number += 1
            key = f"{number:02d}_{name}"
            _pair(Path(source) / page, rendered).save(out / f"{key}.png")
            texts.append(_texts(key, page, render_doc))
            rows.append({"id": key, "conjunto": name, "pagina": page})
        print(f"{name}: {len(chosen)} de {len(pages)} páginas")
    with (out / "avaliacao.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (out / "ROTEIRO.md").write_text(GUIDE, encoding="utf-8")
    (out / "TEXTOS.md").write_text("\n".join(texts), encoding="utf-8")
    print(f"{number} páginas em {out}")
    return 0


def _split_paths(joined: str) -> tuple[str, str]:
    """Separa "projeto:originais" respeitando letras de unidade (C:/...)."""
    pieces = joined.split(":")
    paths: list[str] = []
    for piece in pieces:
        if paths and len(paths[-1]) == 1 and paths[-1].isalpha():
            paths[-1] += ":" + piece
        else:
            paths.append(piece)
    if len(paths) != 2:
        raise SystemExit(f"esperado projeto:originais, recebido {joined!r}")
    return paths[0], paths[1]


def summarize(path: Path) -> dict[str, dict[str, object]]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    groups: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        groups.setdefault(row["conjunto"], []).append(row)
    groups["total"] = rows
    result: dict[str, dict[str, object]] = {}
    for name, items in groups.items():
        entry: dict[str, object] = {"paginas": len(items)}
        for criterion in CRITERIA:
            notes = [int(r[criterion]) for r in items if (r.get(criterion) or "").strip()]
            if any(not 1 <= n <= 5 for n in notes):
                raise SystemExit(f"nota fora de 1..5 em {criterion} ({name})")
            entry[criterion] = round(mean(notes), 2) if notes else None
            entry[f"{criterion}_n"] = len(notes)
            entry[f"{criterion}_ate_2"] = sum(1 for n in notes if n <= 2)
        entry["com_observacao"] = sum(1 for r in items if (r.get("observacoes") or "").strip())
        result[name] = entry
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make")
    mk.add_argument("--out", type=Path, required=True)
    mk.add_argument("--set", action="append", required=True, dest="sets")
    mk.add_argument("--seed", type=int, default=20261226)
    sm = sub.add_parser("summarize")
    sm.add_argument("csv", type=Path)
    args = parser.parse_args()
    if args.cmd == "make":
        return make(args.out, args.sets, args.seed)
    print(json.dumps(summarize(args.csv), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
