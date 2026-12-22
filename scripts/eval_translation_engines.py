"""Compara motores de tradução num conjunto controlado (004-B §27, 004-C §15).

Motores:

- ``fast``: Argos/OPUS-MT (CTranslate2), frase a frase;
- ``context``: modelo local via llama.cpp, página inteira como contexto;
- ``hybrid``: ``fast`` em tudo e ``context`` só nas unidades sinalizadas.

O conjunto é um JSON ``mcp-translate-img/translation-eval`` (veja
``evaluation/synthetic_translation_set.json``). Conjuntos privados (de obras)
ficam fora do repositório; o resultado deles também.

Métricas automáticas (alertas, termos obrigatórios, tempo, memória) **não**
substituem avaliação humana independente. O arquivo de saída traz as traduções
lado a lado para essa avaliação.

Uso::

    python scripts/eval_translation_engines.py --set evaluation/synthetic_translation_set.json \\
        --engine hybrid --server <llama-server.exe> --model <modelo.gguf> --gpu-layers 99 \\
        --out resultado.json
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any

from mcp_translate_img.config import load_style
from mcp_translate_img.translation.analysis_input import SourceUnit
from mcp_translate_img.translation.engine import TranslationSettings, translate_units
from mcp_translate_img.translation.glossary import Glossary, GlossaryEntry
from mcp_translate_img.translation.llm import LlmContextProvider, LlmSettings, PageContext


def _units(page: dict[str, Any], language: str) -> list[SourceUnit]:
    out = []
    for i, unit in enumerate(page["units"]):
        group = unit["id"].split("/")[-1]
        out.append(
            SourceUnit(
                id=unit["id"],
                page_id=page["id"],
                chapter_id=page.get("chapter", "eval"),
                group_id=group,
                region_ids=(f"r{i}",),
                bbox={"x": 0, "y": 0, "width": 10, "height": 10},
                reading_order=i,
                text=unit["text"],
                language=language,
                language_confidence=1.0,
            )
        )
    return out


def _glossary(data: dict[str, Any]) -> Glossary:
    entries = [
        GlossaryEntry(
            source=g["source"],
            target=g["target"],
            source_language=data["source_language"],
            target_language=data["target_language"],
            verified=True,
        )
        for g in data.get("glossary", [])
    ]
    return Glossary(
        entries=tuple(entries),
        source_language=data["source_language"],
        target_language=data["target_language"],
    )


def _vram_used_mb() -> int | None:
    """VRAM usada na GPU 0 (MB) via ``nvidia-smi``; ``None`` sem GPU NVIDIA."""
    import shutil
    import subprocess

    exe = shutil.which("nvidia-smi")
    if exe is None:
        return None
    try:
        out = subprocess.run(  # executável do sistema, argumentos fixos
            [exe, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout  # fmt: skip
        return int(out.strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


NEGATIONS = ("não", "nunca", "ningu", "nada", "nem")


class _Peak:
    """Pico de memória do processo, do servidor llama.cpp (se houver) e da VRAM
    (registrados separadamente, 004-C §21)."""

    def __init__(self) -> None:
        self.rss = 0
        self.server_rss = 0
        self.vram_base = _vram_used_mb()
        self.vram = self.vram_base or 0
        self._stop = threading.Event()

    def watch(self, server_pid: Any) -> None:
        import psutil

        me = psutil.Process()

        def loop() -> None:
            while not self._stop.is_set():
                self.rss = max(self.rss, me.memory_info().rss)
                pid = server_pid()
                if pid:
                    with contextlib.suppress(psutil.Error):
                        rss = psutil.Process(pid).memory_info().rss
                        self.server_rss = max(self.server_rss, rss)
                if self.vram_base is not None:
                    self.vram = max(self.vram, _vram_used_mb() or 0)
                self._stop.wait(0.5)

        threading.Thread(target=loop, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--set", type=Path, required=True)
    parser.add_argument("--engine", choices=("fast", "context", "hybrid"), required=True)
    parser.add_argument("--server", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--gpu-layers", type=int, default=0)
    parser.add_argument("--threads", type=int, default=0)
    parser.add_argument("--ctx", type=int, default=8192, help="tokens de contexto do servidor")
    parser.add_argument("--extra", default="", help="argumentos extras do llama-server")
    parser.add_argument("--style", default="pt-BR-v9")
    parser.add_argument("--accept-unverified-model", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]

    data = json.loads(args.set.read_text(encoding="utf-8"))
    src, tgt = data["source_language"], data["target_language"]
    settings = TranslationSettings(
        tgt, source_language=src, style=load_style(args.style), glossary=_glossary(data)
    )
    llm: LlmContextProvider | None = None
    if args.engine in ("context", "hybrid"):
        if not (args.server and args.model):
            parser.error("--server e --model são obrigatórios para context/hybrid")
        llm = LlmContextProvider(
            LlmSettings(
                server_binary=args.server,
                model_path=args.model,
                gpu_layers=args.gpu_layers,
                threads=args.threads,
                accept_unverified_model=args.accept_unverified_model,
                context_tokens=args.ctx,
                extra_args=tuple(args.extra.split()),
            )
        )
    fast = None
    if args.engine in ("fast", "hybrid"):
        from mcp_translate_img.translation.argos import ArgosTranslationProvider

        fast = ArgosTranslationProvider(threads=8)

    peak = _Peak()
    peak.watch(lambda: llm.server._proc.pid if llm and llm.server._proc else None)
    started = time.perf_counter()
    startup = 0.0
    if llm is not None:
        llm.server.start()
        startup = time.perf_counter() - started
    rows: list[dict[str, Any]] = []
    previous: tuple[tuple[str, str], ...] = ()
    glossary_pairs = tuple((g["source"], g["target"]) for g in data.get("glossary", []))
    try:
        chapter = None
        for page in data["pages"]:
            if page.get("chapter") != chapter:  # contexto nunca atravessa capítulos
                chapter, previous = page.get("chapter"), ()
            units = _units(page, src)
            ctx = PageContext(
                chapter=page.get("chapter", ""),
                page=page["id"],
                before=previous[-6:],
                glossary=glossary_pairs,
            )
            if args.engine == "fast":
                assert fast is not None
                results = translate_units(units, fast, settings)
            elif args.engine == "context":
                assert llm is not None
                results = translate_units(units, llm, settings, context=ctx)
            else:
                assert fast is not None and llm is not None
                results = translate_units(units, fast, settings, context=ctx, reviser=llm)
            previous = tuple((r.source_text, r.text or "") for r in results)
            for unit, res in zip(page["units"], results, strict=True):
                text = (res.text or "").casefold()
                must = [m for m in unit.get("must", []) if m.casefold() not in text]
                forbidden = [m for m in unit.get("must_not", []) if m.casefold() in text]
                negation = [m for m in unit.get("must", []) if m.casefold().startswith(NEGATIONS)]
                routed = next((a.get("routed") for a in res.alternatives if "routed" in a), [])
                decision = next((a for a in res.alternatives if "reason" in a), None)
                rows.append(
                    {
                        "id": unit["id"],
                        "source": unit["text"],
                        "reference": unit.get("reference"),
                        "translation": res.text,
                        "status": res.status,
                        "checks": [c.get("code") for c in res.checks],
                        "blocking": [
                            c.get("code") for c in res.checks if c.get("severity") != "aviso"
                        ],
                        "missing_terms": must,
                        "forbidden_terms": forbidden,
                        "negation_expected": bool(negation),
                        "negation_kept": bool(negation) and not any(m in must for m in negation),
                        "routed": routed,
                        "decision": decision.get("reason") if decision else None,
                        "divergent": bool(decision and decision.get("divergent")),
                        "needs_review": res.needs_review,
                        "alternatives": list(res.alternatives),
                        "adopted_context": any("motor contextual" in w for w in res.warnings),
                    }
                )
    finally:
        seconds = time.perf_counter() - started
        peak.stop()
        if llm is not None:
            llm.close()
    summary = {
        "engine": args.engine,
        "model": args.model.name if args.model else "argos",
        "gpu_layers": args.gpu_layers,
        "units": len(rows),
        "seconds_total": round(seconds, 1),
        "seconds_startup": round(startup, 1),
        "seconds_per_unit": round((seconds - startup) / max(len(rows), 1), 2),
        "peak_rss_mb": round(peak.rss / 2**20),
        "server_peak_rss_mb": round(peak.server_rss / 2**20),
        "vram_peak_extra_mb": (peak.vram - peak.vram_base if peak.vram_base is not None else None),
        "routed_units": sum(1 for r in rows if r["routed"]),
        "routing_reasons": dict(Counter(c for r in rows for c in r["routed"])),
        "decisions": dict(Counter(r["decision"] for r in rows if r["decision"])),
        "divergent_units": sum(1 for r in rows if r["divergent"]),
        "residual_language": sum(1 for r in rows if "residual_language" in r["checks"]),
        "possible_omission": sum(1 for r in rows if "possible_omission" in r["checks"]),
        "negation_expected": sum(1 for r in rows if r["negation_expected"]),
        "negation_kept": sum(1 for r in rows if r["negation_kept"]),
        "forbidden_terms": sum(len(r["forbidden_terms"]) for r in rows),
        "needs_review": sum(1 for r in rows if r["needs_review"]),
        "human_evaluation": "não realizada",
        "units_with_blocking_alerts": sum(1 for r in rows if r["blocking"]),
        "alert_counts": dict(Counter(c for r in rows for c in r["blocking"])),
        "missing_required_terms": sum(len(r["missing_terms"]) for r in rows),
        "failed": sum(1 for r in rows if r["status"] == "failed"),
        "adopted_context": sum(1 for r in rows if r["adopted_context"]),
        "model_problems": (llm.problems[:20] if llm else []),
    }
    args.out.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
