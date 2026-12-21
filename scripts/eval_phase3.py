"""Avaliação real da Fase 3: OCR + tradução offline numa obra sintética própria.

Uso (a partir da raiz do repositório, com os extras [ocr,translate] e os
pacotes preparados)::

    python scripts/eval_phase3.py --work-dir C:/tmp/obra --out C:/tmp/eval [--cjk]

Mede: tempo por página, por capítulo e total; memória (pico do processo);
falhas; unidades para revisão; preservação de nomes; consistência
terminológica entre capítulos; aderência ao estilo v9; qualidade automática
(chrF contra referências do desenvolvedor) e desempenho da retomada.

Métricas **automáticas**: não substituem a avaliação humana do proprietário.
Nada é enviado para fora; a rede não é usada.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from tests.synthetic import cer  # noqa: E402
from tests.synthetic_work import GLOSSARY_YAML, TERMS, build_work  # noqa: E402

from mcp_translate_img.config import AppConfig  # noqa: E402
from mcp_translate_img.translation import project as pj  # noqa: E402

ENCLISIS = re.compile(r"\b\w+-(me|te|se|lo|la|los|las|nos|lhe|lhes)\b", re.IGNORECASE)


def peak_memory_mib() -> float | None:
    try:
        import psutil
    except ImportError:
        return None
    info = psutil.Process().memory_info()
    peak = getattr(info, "peak_wset", None) or getattr(info, "rss", 0)
    return round(peak / 2**20, 1)


def chrf(hypothesis: str, reference: str, n: int = 6, beta: float = 2.0) -> float:
    """chrF (n-gramas de caracteres, sem espaços), 0 a 100."""
    hyp, ref = hypothesis.replace(" ", ""), reference.replace(" ", "")
    precisions, recalls = [], []
    for k in range(1, n + 1):
        h = Counter(hyp[i : i + k] for i in range(len(hyp) - k + 1))
        r = Counter(ref[i : i + k] for i in range(len(ref) - k + 1))
        if not h or not r:
            continue
        match = sum((h & r).values())
        precisions.append(match / sum(h.values()))
        recalls.append(match / sum(r.values()))
    if not precisions:
        return 0.0
    p, r = sum(precisions) / len(precisions), sum(recalls) / len(recalls)
    if p + r == 0:
        return 0.0
    return 100 * (1 + beta**2) * p * r / (beta**2 * p + r)


class Interrupt:
    def __init__(self, after: int) -> None:
        self.after = after
        self.seen = 0

    def __call__(self, message: str) -> None:
        print(message, flush=True)
        self.seen += 1
        if self.seen >= self.after:
            raise KeyboardInterrupt


def run(work: Path, out: Path, options: pj.ProjectOptions, **kw: Any) -> pj.ProjectReport:
    return pj.run_project(work, out, options, config=AppConfig(), **kw)


def evaluate(out: Path, expected: dict[str, Any]) -> dict[str, Any]:
    units_by_page: dict[str, list[dict[str, Any]]] = {}
    for path in sorted((out / "pages").rglob("*.translation.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        units = sorted(data["units"], key=lambda u: u["bbox"]["y"])
        units_by_page[data["page"]["path"]] = units
    rows = []
    untranslated_terms: Counter[str] = Counter()
    renderings: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for key, line in expected.items():
        page, index = key.split("#")
        units = units_by_page.get(page, [])
        unit = units[int(index)] if int(index) < len(units) else None
        source = line.source.replace("|", " ")
        text = (unit or {}).get("final_translation") or (unit or {}).get("styled_translation")
        raw = (unit or {}).get("raw_translation") or ""
        row: dict[str, Any] = {
            "page": page,
            "source": source,
            "ocr": (unit or {}).get("source_text", ""),
            "ocr_cer": round(cer(source, (unit or {}).get("source_text", "")), 3),
            "raw": raw,
            "styled": text or "",
            "reference": line.reference,
            "chrf_raw": round(chrf(raw.lower(), line.reference.lower()), 1),
            "needs_review": bool((unit or {}).get("needs_review", True)),
            "status": (unit or {}).get("status", "missing"),
        }
        terms_ok = []
        for term, target in TERMS.items():
            if term.lower() in source.lower():
                if not text:
                    untranslated_terms[term] += 1  # unidade sem tradução (ex.: idioma und)
                    continue
                present = target.lower() in text.lower()
                terms_ok.append(present)
                chapter = page.split("/")[0]
                found = re.search(re.escape(target), text, re.IGNORECASE)
                renderings[term][chapter].add(found.group(0).lower() if found else "(ausente)")
        row["terms"] = terms_ok
        if text:
            row["v9"] = {
                "lowercase": text == text.lower(),
                "no_enclisis": not ENCLISIS.search(text),
                "question_mark": ("?" in source) <= ("?" in text),
            }
        rows.append(row)
    term_hits = [ok for r in rows for ok in r["terms"]]
    consistency = {
        term: {
            "chapters": sorted(chapters),
            "consistent": len({v for vs in chapters.values() for v in vs}) == 1
            and "(ausente)" not in {v for vs in chapters.values() for v in vs},
        }
        for term, chapters in renderings.items()
    }
    v9 = [r["v9"] for r in rows if "v9" in r]
    return {
        "lines": len(rows),
        "ocr_exact_lines": sum(r["ocr_cer"] == 0 for r in rows),
        "ocr_mean_cer": round(sum(r["ocr_cer"] for r in rows) / max(len(rows), 1), 3),
        "chrf_raw_mean": round(sum(r["chrf_raw"] for r in rows) / max(len(rows), 1), 1),
        "needs_review": sum(r["needs_review"] for r in rows),
        "name_preservation": f"{sum(term_hits)}/{len(term_hits)}",
        "terminology_consistent": f"{sum(c['consistent'] for c in consistency.values())}/"
        f"{len(consistency)}",
        "terminology": consistency,
        "term_occurrences_untranslated": dict(untranslated_terms),
        "v9_adherence": {
            k: f"{sum(x[k] for x in v9)}/{len(v9)}"
            for k in ("lowercase", "no_enclisis", "question_mark")
        },
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cjk", action="store_true", help="incluir capítulos ko/ja (pivô en)")
    parser.add_argument("--interrupt-after", type=int, default=4)
    args = parser.parse_args()
    for folder in (args.work_dir, args.out):
        if folder.exists() and any(folder.iterdir()):
            print(f"{folder} precisa estar vazia", file=sys.stderr)
            return 2
    args.out.mkdir(parents=True, exist_ok=True)
    expected = build_work(args.work_dir, cjk=args.cjk)
    glossary = args.out / "glossario.yaml"
    glossary.write_text(GLOSSARY_YAML, encoding="utf-8")
    project = args.out / "projeto"
    options = pj.ProjectOptions(
        target_language="pt-BR", style_id="pt-BR-v9", work_glossary=glossary, work_id="obra"
    )
    timings: dict[str, Any] = {}
    started = time.perf_counter()
    try:
        run(args.work_dir, project, options, progress=Interrupt(args.interrupt_after))
    except KeyboardInterrupt:
        timings["interrupted_after_s"] = round(time.perf_counter() - started, 2)
    manifest = pj.load_manifest(project) or {}
    done = sum(e["state"] in ("translated", "needs_review") for e in manifest["pages"].values())
    t0 = time.perf_counter()
    resumed = run(args.work_dir, project, options, progress=print)
    timings["resume_s"] = round(time.perf_counter() - t0, 2)
    t0 = time.perf_counter()
    again = run(args.work_dir, project, options)
    timings["noop_rerun_s"] = round(time.perf_counter() - t0, 2)
    # Tempo de processamento real de cada página (gravado no manifesto quando a
    # página foi processada, antes ou depois da interrupção).
    final = pj.load_manifest(project) or {}
    per_page = {e["path"]: float(e.get("seconds", 0.0)) for e in final["pages"].values()}
    per_chapter: dict[str, float] = defaultdict(float)
    for page, seconds in per_page.items():
        per_chapter[page.split("/")[0]] += seconds
    pages_total = len(resumed.processed) + len(resumed.reused)
    result = {
        "pages": pages_total,
        "chapters": len(per_chapter),
        "interruption": {
            "pages_done_before": done,
            "resume_processed": len(resumed.processed),
            "resume_reused": len(resumed.reused),
        },
        "noop_rerun": {"processed": len(again.processed), "reused": len(again.reused)},
        "failed": resumed.failed,
        "timings": {
            **timings,
            "per_page_s": {k: round(v, 2) for k, v in sorted(per_page.items())},
            "per_chapter_s": {k: round(v, 2) for k, v in sorted(per_chapter.items())},
            "total_processing_s": round(sum(per_page.values()), 2),
            "mean_page_s": round(sum(per_page.values()) / max(len(per_page), 1), 2),
        },
        "peak_memory_mib": peak_memory_mib(),
        "quality": evaluate(project, expected),
        "engines": (pj.load_manifest(project) or {}).get("engines"),
    }
    (args.out / "metrics.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    q = result["quality"]
    print(json.dumps({k: v for k, v in result.items() if k not in ("quality", "engines")},
                     ensure_ascii=False, indent=1))  # fmt: skip
    print(json.dumps({k: v for k, v in q.items() if k != "rows"}, ensure_ascii=False, indent=1))
    for row in q["rows"]:
        print(f"{row['page']}: {row['ocr']!r} → {row['styled']!r} (ref {row['reference']!r}, "
              f"chrF {row['chrf_raw']})")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
