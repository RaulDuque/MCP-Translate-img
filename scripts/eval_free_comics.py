"""F4-02: avaliação em quadrinhos reais de licença livre (*Pepper&Carrot*, CC-BY 4.0).

Uso (depois de ``scripts/fetch_free_comics.py``)::

    python scripts/eval_free_comics.py --data M-teste/livre/pepper-carrot --out C:/tmp/evalPC

Para cada episódio: projeto en → pt-BR (motor rápido, perfil pt-BR-v9) e
renderização. Medidas:

- **Gabarito do texto, independente do nosso OCR:** os pixels que mudam entre a
  página em inglês e a página em português (mesma arte, outro texto). As manchas
  viram caixas de linhas de texto. Mede quantas o OCR encontrou e quantas foram
  desenhadas.
- **Tradução contra a tradução humana:** para cada unidade, o texto em português
  da página humana na mesma posição (lido pelo mesmo OCR) é a referência. A
  medida é o chrF (n-gramas de caracteres, 0 a 100). A linha de base é o chrF
  entre o próprio texto em inglês e a referência.
- **Cobertura oficial** (``coverage``), **pixels fora das máscaras** e
  **originais intactos.**

Nada é enviado para fora. As imagens e os resultados ficam nas pastas indicadas,
fora do Git (regra 19).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image  # noqa: E402

from mcp_translate_img import coverage  # noqa: E402
from mcp_translate_img.config import AppConfig  # noqa: E402
from mcp_translate_img.render import project as rp  # noqa: E402
from mcp_translate_img.render.api import make_options  # noqa: E402
from mcp_translate_img.translation import project as pj  # noqa: E402

DRAWN = ("rendered", "review")


# ----------------------------------------------------------------- chrF


def _ngrams(text: str, n: int) -> Counter[str]:
    s = " ".join(text.split())
    return Counter(s[i : i + n] for i in range(max(0, len(s) - n + 1)))


def chrf(hypothesis: str, reference: str, max_n: int = 6, beta: float = 2.0) -> float:
    """chrF (Popović, 2015), média das ordens 1..6, em 0..100. Sem dependências."""
    precisions, recalls = [], []
    for n in range(1, max_n + 1):
        hyp, ref = _ngrams(hypothesis.lower(), n), _ngrams(reference.lower(), n)
        if not hyp or not ref:
            continue
        overlap = sum((hyp & ref).values())
        precisions.append(overlap / sum(hyp.values()))
        recalls.append(overlap / sum(ref.values()))
    if not precisions:
        return 0.0
    p, r = sum(precisions) / len(precisions), sum(recalls) / len(recalls)
    if p == 0 and r == 0:
        return 0.0
    return round(100 * (1 + beta**2) * p * r / (beta**2 * p + r), 1)


# ----------------------------------------------------------------- gabarito


def text_boxes(en: Path, other: Path, min_area: int = 120) -> list[list[int]]:
    """Caixas das linhas de texto: pixels que mudam entre as duas línguas."""
    import cv2

    a = np.asarray(Image.open(en).convert("L"), dtype=np.int16)
    b = np.asarray(Image.open(other).convert("L"), dtype=np.int16)
    if a.shape != b.shape:
        return []
    diff = (np.abs(a - b) > 60).astype(np.uint8)
    # Junta as letras de uma linha sem juntar linhas diferentes.
    merged = cv2.morphologyEx(diff, cv2.MORPH_CLOSE, np.ones((3, 15), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
    boxes = []
    for x, y, w, h, area in np.asarray(stats)[1:]:
        if area >= min_area and h >= 6 and w >= 8:
            boxes.append([int(x), int(y), int(w), int(h)])
    return boxes


def _hit(box: list[int], unit_box: dict[str, int], pad: int = 6) -> bool:
    x, y, w, h = box
    ux, uy = unit_box["x"] - pad, unit_box["y"] - pad
    uw, uh = unit_box["width"] + 2 * pad, unit_box["height"] + 2 * pad
    iw = min(x + w, ux + uw) - max(x, ux)
    ih = min(y + h, uy + uh) - max(y, uy)
    return iw > 0 and ih > 0 and iw * ih >= 0.3 * w * h


# ----------------------------------------------------------------- execução


def _sha_tree(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}  # fmt: skip


def _reference_lines(engine: Any, image: Path) -> list[tuple[dict[str, int], str]]:
    result = engine.read(Image.open(image).convert("RGB"))
    return [(r.bbox.to_dict(), r.text) for r in result.regions]


def _inside(center: tuple[float, float], box: dict[str, int], pad: int = 25) -> bool:
    cx, cy = center
    return (box["x"] - pad <= cx <= box["x"] + box["width"] + pad
            and box["y"] - pad <= cy <= box["y"] + box["height"] + pad)  # fmt: skip


def evaluate_episode(data: Path, episode: str, out: Path, engine: Any) -> dict[str, Any]:
    work = data / episode / "en"
    project = out / episode
    options = pj.ProjectOptions(target_language="pt-BR", source_language="en",
                                style_id="pt-BR-v9")  # fmt: skip
    t0 = time.perf_counter()
    report = pj.run_project(work, project, options, config=AppConfig())
    t1 = time.perf_counter()
    render = rp.render_project(project, options=make_options(profile="pt-BR-v9",
                                                             include_unreviewed=True))  # fmt: skip
    t2 = time.perf_counter()

    gt_total = gt_detected = gt_drawn = 0
    scores: list[dict[str, Any]] = []
    outside = 0
    reasons: Counter[str] = Counter()
    for page in sorted(work.glob("*.jpg")):
        base = project / "pages" / page.name
        tpath = base.with_name(page.name + ".translation.json")
        rpath = base.with_name(page.name + ".render.json")
        if not tpath.exists() or not rpath.exists():
            continue
        units = json.loads(tpath.read_text("utf-8"))["units"]
        rdoc = json.loads(rpath.read_text("utf-8"))
        outside += int(rdoc["check"]["changed_outside_authorized"])
        state = {u["unit_id"]: u for u in rdoc["units"]}
        for u in rdoc["units"]:
            if u["state"] not in DRAWN:
                reasons.update(str(r).split(":")[0] for r in (u.get("reasons") or [u["state"]]))
        drawn_units = [u for u in units if state.get(u["id"], {}).get("state") in DRAWN]
        for box in text_boxes(page, data / episode / "pt" / page.name):
            gt_total += 1
            gt_detected += any(_hit(box, u["bbox"]) for u in units)
            gt_drawn += any(_hit(box, u["bbox"]) for u in drawn_units)
        refs = _reference_lines(engine, data / episode / "pt" / page.name)
        for u in units:
            ours = (u.get("final_translation") or u.get("styled_translation") or "").strip()
            if not ours:
                continue
            ref = " ".join(t for b, t in refs
                           if _inside((b["x"] + b["width"] / 2, b["y"] + b["height"] / 2),
                                      u["bbox"]))  # fmt: skip
            if not ref.strip():
                continue
            scores.append({"page": page.name, "source": u.get("source_text", ""),
                           "ours": ours, "human": ref,
                           "chrf": chrf(ours, ref),
                           "chrf_source": chrf(u.get("source_text", ""), ref),
                           "drawn": state.get(u["id"], {}).get("state") in DRAWN})  # fmt: skip
    total = coverage.compute(project)["total"]
    mean = lambda k: round(sum(s[k] for s in scores) / max(1, len(scores)), 1)  # noqa: E731
    return {
        "episode": episode,
        "pages": len(list(work.glob("*.jpg"))),
        "translation_failed": list(report.failed),
        "render_failed": list(render.failed),
        "seconds": {"translate": round(t1 - t0, 1), "render": round(t2 - t1, 1)},
        "ground_truth_lines": gt_total,
        "detected_lines": round(gt_detected / max(1, gt_total), 3),
        "drawn_lines": round(gt_drawn / max(1, gt_total), 3),
        "coverage_official": {k: total.get(k) for k in (
            "translatable", "drawn", "translatable_visual_coverage", "intentional",
            "completion_rate")},
        "not_drawn_reasons": dict(reasons.most_common()),
        "changed_outside_authorized": outside,
        "chrf_mean": mean("chrf"),
        "chrf_source_baseline": mean("chrf_source"),
        "units_compared": len(scores),
        "units": scores,
    }  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        print(f"{args.out} já existe; escolha uma pasta nova", file=sys.stderr)
        return 2
    from mcp_translate_img.ocr.models import resolve_models
    from mcp_translate_img.ocr.rapid import RapidOcrEngine

    engine = RapidOcrEngine(resolve_models("multi", None), min_score=0.3)
    before = _sha_tree(args.data)
    episodes = sorted(p.name for p in args.data.iterdir() if (p / "en").is_dir())
    results = [evaluate_episode(args.data, ep, args.out, engine) for ep in episodes]
    intact = _sha_tree(args.data) == before
    summary = {
        "schema": "mcp-translate-img/free-comics-eval",
        "episodes": [{k: v for k, v in r.items() if k != "units"} for r in results],
        "originals_intact": intact,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "metrics.json").write_text(
        json.dumps({**summary, "units": {r["episode"]: r["units"] for r in results}},
                   ensure_ascii=False, indent=1), encoding="utf-8")  # fmt: skip
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    ok = intact and all(r["changed_outside_authorized"] == 0 for r in results)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
