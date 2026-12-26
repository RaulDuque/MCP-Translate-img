"""F4-10: desempenho em computador modesto (só CPU, sem GPU e sem modelo de linguagem).

Uso::

    python scripts/bench_cpu.py --work C:/tmp/bench --cores 2 4

Para cada quantidade de núcleos, roda o pipeline real (``scripts/eval_diverse.py``,
inglês, 24 páginas do Conjunto D) num processo preso a esses núcleos (afinidade
de CPU) e mede:
- o tempo por página;
- a memória máxima (RSS do processo e dos filhos, amostrada a cada 0,2 s);
- a cobertura.

Simula um computador com poucos núcleos. Não simula disco ou memória mais lentos.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]


def _peak_rss(proc: psutil.Process, stop: threading.Event, out: list[int]) -> None:
    peak = 0
    while not stop.is_set():
        try:
            total = proc.memory_info().rss
            total += sum(c.memory_info().rss for c in proc.children(recursive=True))
            peak = max(peak, total)
        except psutil.Error:
            pass
        time.sleep(0.2)
    out.append(peak)


def run(work: Path, cores: int) -> dict[str, object]:
    target = work / f"cores-{cores}"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(ROOT / "src")}
    cmd = [sys.executable, str(ROOT / "scripts" / "eval_diverse.py"),
           "--work-dir", str(target / "conj"), "--out", str(target / "eval"),
           "--languages", "en"]  # fmt: skip
    started = time.perf_counter()
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    handle = psutil.Process(proc.pid)
    handle.cpu_affinity(list(range(cores)))
    stop, peak = threading.Event(), []  # type: ignore[var-annotated]
    sampler = threading.Thread(target=_peak_rss, args=(handle, stop, peak))
    sampler.start()
    _, err = proc.communicate()
    stop.set()
    sampler.join()
    elapsed = time.perf_counter() - started
    if proc.returncode != 0:
        raise SystemExit(err.decode("utf-8", "replace")[-2000:])
    metrics = json.loads((target / "eval" / "metrics.json").read_text(encoding="utf-8"))
    pages = len({(r["lang"], r["page"]) for r in metrics["rows"]})
    seconds = metrics["seconds"]
    return {
        "cores": cores,
        "pages": pages,
        "wall_seconds": round(elapsed, 1),
        "seconds_per_page": round((seconds["translate"] + seconds["render"]) / pages, 2),
        "translate_seconds": seconds["translate"],
        "render_seconds": seconds["render"],
        "peak_rss_mb": round(peak[0] / 2**20),
        "total": metrics["total"],
        "changed_outside_authorized": metrics["changed_outside_authorized"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--cores", type=int, nargs="+", default=[2, 4])
    args = parser.parse_args()
    if args.work.exists():
        print(f"{args.work} já existe; escolha uma pasta nova", file=sys.stderr)
        return 2
    available = len(psutil.Process().cpu_affinity() or [])
    results = [run(args.work, c) for c in args.cores if c <= available]
    print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
