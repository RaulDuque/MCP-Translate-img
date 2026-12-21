"""Benchmark de OCR, idioma e agrupamento em imagens sintéticas próprias.

Uso:
    python scripts/benchmark_ocr.py --output outputs/benchmark
    python scripts/benchmark_ocr.py --references reference/   # + referências locais

Mede, por caso: CER por bloco (Character Error Rate, após normalização), blocos
esperados vs. grupos detectados, idioma detectado vs. esperado, ordem de leitura,
tempo de OCR e pico de memória do processo. Gera ``results.json`` e
``results.md`` na pasta de saída. As imagens de referência, se usadas, são
lidas no lugar e **não** são copiadas para a saída.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.synthetic import SyntheticCase, build_cases, cer, normalize_text  # noqa: E402

from mcp_translate_img.ingestion import load_rgb  # noqa: E402
from mcp_translate_img.language import LanguageDetector, aggregate_languages  # noqa: E402
from mcp_translate_img.layout import group_regions, join_lines  # noqa: E402
from mcp_translate_img.ocr.models import resolve_models  # noqa: E402
from mcp_translate_img.ocr.rapid import RapidOcrEngine  # noqa: E402

REFERENCE_EXPECTED = {
    "image-english.png": (["NAH, I'D WIN."], "en"),
    "image-portugues.png": (["NÃO, EU GANHARIA."], "pt"),
}


def peak_memory_mb() -> float | None:
    try:
        import psutil

        info = psutil.Process().memory_info()
        peak = getattr(info, "peak_wset", None)  # Windows
        if peak:
            return round(peak / 1024 / 1024, 1)
    except ImportError:
        pass
    try:
        import resource

        kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(kb / 1024, 1)  # Linux: KiB
    except ImportError:
        return None


def match_blocks(expected: list[str], groups: list[str]) -> list[dict[str, Any]]:
    """Casamento guloso bloco esperado → grupo detectado de menor CER."""
    available = list(range(len(groups)))
    rows = []
    for exp in expected:
        if not available:
            rows.append({"expected": exp, "got": None, "group_index": None, "cer": 1.0})
            continue
        best = min(available, key=lambda i: cer(exp, groups[i]))
        available.remove(best)
        rows.append(
            {
                "expected": exp,
                "got": groups[best],
                "group_index": best,
                "cer": round(cer(exp, groups[best]), 4),
            }
        )
    return rows


def run_case(
    engine: RapidOcrEngine,
    detector: LanguageDetector,
    name: str,
    image_path: Path,
    expected: list[str],
    language: str | None,
    direction: str,
    profile: str,
) -> dict[str, Any]:
    image = load_rgb(image_path)
    started = time.perf_counter()
    ocr = engine.read(image)
    ocr_seconds = time.perf_counter() - started
    grouping = group_regions(ocr.regions, direction=direction)
    texts = [join_lines(g.text.split("\n")) for g in grouping.groups]
    guesses = [detector.detect(g.text) for g in grouping.groups]
    image_lang = (
        aggregate_languages(detector, [g.text for g in grouping.groups], guesses)
        if grouping.groups
        else None
    )
    matches = match_blocks(expected, texts)
    indices = [m["group_index"] for m in matches if m["group_index"] is not None]
    total_chars = sum(len(normalize_text(e)) for e in expected)
    weighted_cer = (
        sum(m["cer"] * len(normalize_text(m["expected"])) for m in matches) / total_chars
        if total_chars
        else (0.0 if not texts else 1.0)
    )
    return {
        "case": name,
        "profile": profile,
        "size": list(image.size),
        "expected_blocks": len(expected),
        "detected_lines": len(ocr.regions),
        "detected_groups": len(grouping.groups),
        "blocks": matches,
        "cer": round(weighted_cer, 4),
        "exact": all(m["cer"] == 0 for m in matches) and len(texts) == len(expected),
        "reading_order_ok": indices == sorted(indices),
        "expected_language": language,
        "image_language": image_lang.to_dict() if image_lang else None,
        "group_languages": [g.language for g in guesses],
        "min_confidence": min((r.confidence or 0 for r in ocr.regions), default=None),
        "ocr_seconds": round(ocr_seconds, 3),
        "warnings": list(ocr.warnings),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "outputs" / "benchmark")
    parser.add_argument("--models-dir", type=Path)
    parser.add_argument("--references", type=Path, help="pasta com as referências locais")
    args = parser.parse_args()

    out = args.output
    inputs = out / "inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    detector = LanguageDetector()
    mem_start = peak_memory_mb()

    t0 = time.perf_counter()
    engines = {"multi": RapidOcrEngine(resolve_models("multi", args.models_dir))}
    try:
        engines["korean"] = RapidOcrEngine(resolve_models("korean", args.models_dir))
    except Exception as exc:  # perfil coreano é opcional
        print(f"perfil korean indisponível: {exc}")
    init_seconds = round(time.perf_counter() - t0, 3)

    cases: list[SyntheticCase] = build_cases()
    results = []
    # Aquecimento: a primeira inferência inclui alocação de sessões ONNX.
    warm = time.perf_counter()
    if cases:
        engines["multi"].read(cases[0].image)
    warmup_seconds = round(time.perf_counter() - warm, 3)

    for case in cases:
        path = inputs / f"{case.name}.png"
        case.image.save(path, format="PNG")
        direction = "rtl" if case.language in ("ja", "zh") else "ltr"
        extra = ["korean"] if case.language == "ko" and "korean" in engines else []
        profiles = ["multi", *extra]
        for profile in profiles:
            row = run_case(
                engines[profile], detector, case.name, path, case.expected_blocks,
                case.language, direction, profile,
            )  # fmt: skip
            row["tags"] = case.tags
            row["notes"] = case.notes
            results.append(row)
            print(f"{case.name:22} {profile:6} cer={row['cer']:.3f} exact={row['exact']} "
                  f"lang={row['image_language'] and row['image_language']['language']} "
                  f"t={row['ocr_seconds']}s")  # fmt: skip

    if args.references:
        for filename, (expected, language) in REFERENCE_EXPECTED.items():
            path = args.references / filename
            if not path.is_file():
                print(f"referência ausente: {path}")
                continue
            row = run_case(
                engines["multi"], detector, f"reference:{filename}", path, expected, language,
                "ltr", "multi",
            )  # fmt: skip
            row["tags"] = ["reference", "private-not-published"]
            results.append(row)
            lang = row["image_language"]["language"] if row["image_language"] else None
            print(f"{row['case']:22} multi  cer={row['cer']:.3f} exact={row['exact']} lang={lang}")

    summary = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "engine": engines["multi"].describe(),
        "engine_init_seconds": init_seconds,
        "warmup_seconds": warmup_seconds,
        "memory_mb_before": mem_start,
        "peak_memory_mb": peak_memory_mb(),
        "cases": results,
    }
    (out / "results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "| caso | perfil | blocos esp./grupos | CER | exato | ordem ok "
        "| idioma esp. → detectado | tempo OCR (s) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lang = r["image_language"]["language"] if r["image_language"] else "—"
        lines.append(
            f"| {r['case']} | {r['profile']} | {r['expected_blocks']}/{r['detected_groups']} | "
            f"{r['cer']:.3f} | {'sim' if r['exact'] else 'não'} | "
            f"{'sim' if r['reading_order_ok'] else 'não'} | {r['expected_language'] or '—'} → "
            f"{lang} | {r['ocr_seconds']} |"
        )
    lines.append("")
    lines.append(
        f"Inicialização do motor: {init_seconds} s; aquecimento: {warmup_seconds} s; "
        f"pico de memória do processo: {summary['peak_memory_mb']} MB."
    )
    (out / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nresultados: {out / 'results.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
