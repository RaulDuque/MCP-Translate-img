"""Avaliação real da Fase 4: OCR + tradução + reconstrução visual, ponta a ponta, offline.

Uso (raiz do repositório; extras [ocr,translate,render] e pacotes preparados)::

    python scripts/eval_phase4.py --work-dir C:/tmp/obra4 --out C:/tmp/eval4 [--inpaint migan]

Gera uma obra sintética **própria** (Conjunto A, publicável: nenhuma arte de
terceiros) com vários capítulos e tipos de balão, executa o OCR real, a tradução
real (en→pt-BR, perfil pt-BR-v9) e a renderização, depois mede:

- tempo por página e total (tradução e renderização separados) e da retomada;
- memória (pico do processo, se ``psutil`` estiver instalado);
- estados de página/unidade, motivos de revisão e falhas;
- pixels alterados fora das máscaras autorizadas (deve ser sempre 0);
- CER do OCR contra o texto desenhado.

As métricas são **automáticas** e não substituem a avaliação visual humana.
Nada é enviado para fora; a rede não é usada (modelos já preparados).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image  # noqa: E402
from tests.render_synthetic import Bubble, make_page  # noqa: E402
from tests.synthetic import cer  # noqa: E402

from mcp_translate_img.config import AppConfig  # noqa: E402
from mcp_translate_img.render import project as rp  # noqa: E402
from mcp_translate_img.render.api import make_options  # noqa: E402
from mcp_translate_img.translation import project as pj  # noqa: E402

BOLD = "comic-neue-bold"


def b(lines: list[str], center: tuple[int, int], **kw: Any) -> Bubble:
    return Bubble(lines, center, "", font_ref=BOLD, **kw)


#: capítulo → páginas → (arte, balões). Textos em inglês, curtos, estilo mangá.
WORK: dict[str, list[tuple[str, list[Bubble]]]] = {
    "Capitulo 01": [
        (
            "hatch",
            [
                b(["NAH, I'D WIN."], (260, 170), size=(340, 160)),
                b(["WHO ARE YOU?"], (640, 420), size=(300, 150)),
                b(["THE CITY", "NEVER SLEEPS."], (300, 760), shape="rect", size=(360, 170)),
            ],
        ),
        (
            "screentone",
            [
                b(["WAIT FOR ME!"], (450, 200), size=(380, 170)),
                b(["I WILL NOT", "GIVE UP."], (300, 700), size=(330, 190)),
            ],
        ),
    ],
    "Capitulo 02": [
        (
            "gradient",
            [
                b(["RUN!"], (250, 220), shape="burst", size=(300, 220), font_size=40),
                b(["WHERE IS", "THE KEY?"], (620, 650), size=(320, 190)),
            ],
        ),
        (
            "hatch",
            [
                b(["THANK YOU."], (420, 260), size=(320, 150)),
                b(["LET'S GO HOME."], (420, 720), shape="rect", size=(400, 150)),
            ],
        ),
    ],
    "Capitulo 03": [
        (
            "screentone",
            [
                b(["IT IS TOO LATE."], (440, 250), size=(400, 170)),
                b(["I KNOW."], (300, 700), size=(260, 150)),
            ],
        ),
        # Texto fora de balão, direto sobre a arte: deve ser preservado ou limpo por IA.
        (
            "screentone",
            [
                b(["MEANWHILE..."], (300, 200), shape="none", ink=(255, 255, 255), font_size=34),
                b(["SILENCE."], (520, 700), size=(300, 150)),
            ],
        ),
        (
            "gradient",
            [
                b(["THE NEXT DAY"], (420, 300), shape="none", font_size=34),
            ],
        ),
    ],
}


def plan(chapters: int | None, per_chapter: int) -> dict[str, list[tuple[str, list[Bubble]]]]:
    """Sem ``chapters``: a obra base. Com ``chapters``: repete as páginas-modelo em ciclo."""
    if chapters is None:
        return WORK
    templates = [page for pages in WORK.values() for page in pages]
    return {
        f"Capitulo {c:02d}": [templates[(c * per_chapter + i) % len(templates)]
                              for i in range(per_chapter)]
        for c in range(1, chapters + 1)
    }  # fmt: skip


def build_work(root: Path, work: dict[str, list[tuple[str, list[Bubble]]]]) -> dict[str, list[str]]:
    expected: dict[str, list[str]] = {}
    for chapter, pages in work.items():
        for number, (art, bubbles) in enumerate(pages, start=1):
            image, _units = make_page((900, 1000), bubbles, art=art)
            rel = f"{chapter}/{number:02d}.png"
            (root / chapter).mkdir(parents=True, exist_ok=True)
            image.save(root / rel)
            expected[rel] = [" ".join(x.lines) for x in bubbles]
    return expected


def peak_memory_mib() -> float | None:
    try:
        import psutil
    except ImportError:
        return None
    info = psutil.Process().memory_info()
    return round((getattr(info, "peak_wset", None) or info.rss) / 2**20, 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--inpaint", choices=["none", "migan"], default="none")
    parser.add_argument("--side-by-side", action="store_true",
                        help="grava comparações original|renderizada (uso local)")  # fmt: skip
    parser.add_argument("--chapters", type=int, help="escala: número de capítulos")
    parser.add_argument("--pages-per-chapter", type=int, default=20)
    args = parser.parse_args()
    for folder in (args.work_dir, args.out):
        if folder.exists():
            print(f"{folder} já existe; escolha pastas novas", file=sys.stderr)
            return 2
    work = plan(args.chapters, args.pages_per_chapter)
    expected = build_work(args.work_dir, work)
    project = args.out / "projeto"
    options = pj.ProjectOptions(target_language="pt-BR", source_language="en",
                                style_id="pt-BR-v9")  # fmt: skip

    started = time.perf_counter()
    report = pj.run_project(args.work_dir, project, options, config=AppConfig())
    translate_s = time.perf_counter() - started

    provider = None
    if args.inpaint != "none":
        from mcp_translate_img.render.inpaint_models import load_provider

        provider = load_provider(args.inpaint, None)
    render_opts = make_options(profile="pt-BR-v9", inpainting=provider,
                               include_unreviewed=True)  # fmt: skip
    started = time.perf_counter()
    render = rp.render_project(project, options=render_opts)
    render_s = time.perf_counter() - started
    started = time.perf_counter()
    resumed = rp.render_project(project, options=render_opts)
    resume_s = time.perf_counter() - started

    rows: list[dict[str, Any]] = []
    unit_states: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    outside = 0
    errors = []
    for rel, lines in expected.items():
        doc_path = project / "pages" / f"{rel}.render.json"
        doc = json.loads(doc_path.read_text(encoding="utf-8"))
        outside += int(doc["check"]["changed_outside_authorized"])
        translated = json.loads((project / "pages" / f"{rel}.translation.json").read_text("utf-8"))
        ocr = [u.get("source_text", "") for u in translated["units"]]
        for unit in doc["units"]:
            unit_states[unit["state"]] += 1
            reasons.update(r.split(":")[0] for r in unit["reasons"])
        rows.append({
            "page": rel,
            "state": doc["state"],
            "seconds": doc.get("seconds"),
            "expected": lines,
            "ocr": ocr,
            "cer": round(cer(" ".join(ocr), " ".join(lines)), 3),
            "rendered": [u.get("text") for u in doc["units"]],
            "units": [(u["state"], (u.get("clean") or {}).get("method")) for u in doc["units"]],
        })  # fmt: skip
        if args.side_by_side:
            original = Image.open(args.work_dir / rel).convert("RGB")
            final = Image.open(project / "chapters" / rel).convert("RGB")
            sheet = Image.new("RGB", (original.width * 2 + 10, original.height), "white")
            sheet.paste(original, (0, 0))
            sheet.paste(final, (original.width + 10, 0))
            target = args.out / "comparacoes" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            sheet.save(target)
    errors.extend(render.failed)
    metrics = {
        "pages": len(expected),
        "chapters": len(work),
        "translation_seconds": round(translate_s, 2),
        "translation_failed": list(report.failed),
        "render_seconds": round(render_s, 2),
        "render_seconds_per_page": round(render_s / max(1, len(expected)), 3),
        "resume_seconds": round(resume_s, 2),
        "resume_reused": len(resumed.reused),
        "page_states": dict(render.states),
        "unit_states": dict(unit_states),
        "reasons": dict(reasons),
        "changed_outside_authorized": outside,
        "render_failed": errors,
        "mean_cer": round(sum(r["cer"] for r in rows) / max(1, len(rows)), 3),
        "inpainting": args.inpaint,
        "peak_memory_mib": peak_memory_mib(),
        "rows": rows,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for row in rows:
        print(f"{row['page']}: {row['state']} cer={row['cer']} {row['rendered']} {row['units']}")
    summary = {k: v for k, v in metrics.items() if k != "rows"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if outside == 0 and not errors else 1


if __name__ == "__main__":
    sys.exit(main())
