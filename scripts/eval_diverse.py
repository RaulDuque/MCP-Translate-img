"""Avaliação no Conjunto D (F4-01): páginas variadas, com resultado por categoria.

Uso (raiz do repositório; extras [ocr,translate,render] e pacotes preparados)::

    python scripts/eval_diverse.py --work-dir C:/tmp/conjD --out C:/tmp/evalD [--languages en es]

1. Gera o Conjunto D (``tests/diverse_set.py``): mangá, webtoon, HQ e tirinha,
   vários balões, fundos, estilos de texto, degradações e idiomas, com gabarito.
2. Roda o pipeline real e offline, um projeto por idioma: OCR, tradução para
   pt-BR (origem pt-BR vai para o inglês) e renderização.
3. Compara com o gabarito, item por item. Mede detecção, CER do OCR, tradução,
   desenho (cobertura) e motivo do não desenho, por eixo e por categoria.
   Confere os pixels fora das máscaras e a integridade dos originais.

Gera ``metrics.json`` e ``resumo.md`` em ``--out``. As métricas são automáticas
e não substituem a avaliação humana. Nada sai da máquina e o texto é inventado.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from tests.diverse_set import generate, match_target  # noqa: E402
from tests.synthetic import cer  # noqa: E402

from mcp_translate_img import coverage  # noqa: E402
from mcp_translate_img.config import AppConfig  # noqa: E402
from mcp_translate_img.render import project as rp  # noqa: E402
from mcp_translate_img.render.api import make_options  # noqa: E402
from mcp_translate_img.translation import project as pj  # noqa: E402

#: Como em ``coverage``: desenhada, aprovada ou pendente de revisão humana.
DRAWN = ("rendered", "review")
AXES = ("lang", "format", "degradation", "bubble", "bubble_bg", "text_style", "standard")


def _sha_tree(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}  # fmt: skip


def _not_drawn_reason(units: list[dict[str, Any]], renders: dict[str, dict[str, Any]]) -> str:
    for unit in units:
        if unit.get("preservation"):
            kind = unit["preservation"]
            return f"preservação:{kind.get('reason', kind) if isinstance(kind, dict) else kind}"
        doc = renders.get(unit["id"])
        if doc is None:
            return "sem renderização"
        if doc["state"] not in DRAWN:
            reasons = doc.get("reasons") or [doc["state"]]
            return str(reasons[0]).split(":")[0]
    return "?"


def evaluate_language(
    lang: str, pages: list[dict[str, Any]], project: Path
) -> list[dict[str, Any]]:
    rows = []
    for page in pages:
        base = project / "pages" / page["rel"]
        tdoc = json.loads(base.with_name(base.name + ".translation.json").read_text("utf-8"))
        rdoc = json.loads(base.with_name(base.name + ".render.json").read_text("utf-8"))
        units = tdoc["units"]
        renders = {u["unit_id"]: u for u in rdoc["units"]}
        matched = match_target(page["items"], units)
        for index, item in enumerate(page["items"]):
            mine = sorted((units[k] for k in matched.get(index, [])),
                          key=lambda u: (u["bbox"]["y"], u["bbox"]["x"]))  # fmt: skip
            read = " ".join(u.get("source_text") or "" for u in mine)
            translated = bool(mine) and all(
                (u.get("final_translation") or u.get("styled_translation") or "").strip()
                for u in mine
            )
            drawn = bool(mine) and all(renders.get(u["id"], {}).get("state") in DRAWN for u in mine)
            reason = ""
            if not mine:
                reason = "não detectado"
            elif not drawn:
                reason = _not_drawn_reason(mine, renders)
            rows.append({
                "lang": lang, "page": page["rel"], "format": page["format"],
                "degradation": page["degradation"], "bubble": item["bubble"],
                "bubble_bg": item["bubble_bg"], "text_style": item["text_style"],
                "standard": item["standard"], "text": item["text"], "read": read,
                "cer": round(cer(item["text"], read), 3) if mine else 1.0,
                "detected": bool(mine), "units": len(mine), "translated": translated,
                "drawn": drawn, "reason": reason,
                "outside_changed": int(rdoc["check"]["changed_outside_authorized"]),
            })  # fmt: skip
    return rows


def aggregate(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    table: dict[str, dict[str, dict[str, Any]]] = {}
    for axis in AXES:
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            groups[str(row[axis])].append(row)
        table[axis] = {}
        for value, group in sorted(groups.items()):
            n = len(group)
            table[axis][value] = {
                "items": n,
                "detected": round(sum(r["detected"] for r in group) / n, 3),
                "mean_cer": round(
                    sum(r["cer"] for r in group if r["detected"])
                    / max(1, sum(r["detected"] for r in group)),
                    3,
                ),
                "translated": round(sum(r["translated"] for r in group) / n, 3),
                "drawn": round(sum(r["drawn"] for r in group) / n, 3),
                "reasons": dict(Counter(r["reason"] for r in group if r["reason"])),
            }
    return table


def markdown(metrics: dict[str, Any]) -> str:
    out = ["# Conjunto D: resultado por categoria", ""]
    total = metrics["total"]
    standard = metrics["by"]["standard"].get("True", {}).get("drawn", 0.0)
    out += [
        f"- Páginas: {metrics['pages']}; itens do gabarito: {total['items']}",
        f"- Detectados: {total['detected']:.1%}; CER médio: {total['mean_cer']:.3f}; "
        f"traduzidos: {total['translated']:.1%}; **desenhados: {total['drawn']:.1%}**",
        f"- Itens padrão desenhados: **{standard:.1%}** (meta ≥ 90%)",
        f"- Pixels alterados fora das máscaras: **{metrics['changed_outside_authorized']}**; "
        f"originais intactos: **{metrics['originals_intact']}**",
        f"- Idiomas pulados: {metrics['skipped_languages'] or 'nenhum'}",
        f"- Tempo: geração {metrics['seconds']['generate']} s, tradução "
        f"{metrics['seconds']['translate']} s, renderização {metrics['seconds']['render']} s",
        "",
    ]  # fmt: skip
    for axis, groups in metrics["by"].items():
        out += [f"## {axis}", "", "| valor | itens | detectados | CER | traduzidos | desenhados "
                "| motivos do não desenho |", "|---|---|---|---|---|---|---|"]  # fmt: skip
        for value, g in groups.items():
            reasons = ", ".join(f"{k} {v}" for k, v in sorted(g["reasons"].items(),
                                                             key=lambda kv: -kv[1]))  # fmt: skip
            out.append(f"| {value} | {g['items']} | {g['detected']:.0%} | {g['mean_cer']:.3f} | "
                       f"{g['translated']:.0%} | {g['drawn']:.0%} | {reasons} |")  # fmt: skip
        out.append("")
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--languages", nargs="*", help="padrão: todos os disponíveis")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--reuse", action="store_true",
                        help="só refaz as métricas de uma execução anterior")  # fmt: skip
    args = parser.parse_args()
    if args.reuse:
        return report_only(args.work_dir, args.out)
    for folder in (args.work_dir, args.out):
        if folder.exists():
            print(f"{folder} já existe; escolha pastas novas", file=sys.stderr)
            return 2

    started = time.perf_counter()
    truth = generate(args.work_dir, args.languages, args.seed)
    gen_s = time.perf_counter() - started
    args.out.mkdir(parents=True)
    (args.out / "gabarito.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1),
                                            encoding="utf-8")  # fmt: skip
    originals = _sha_tree(args.work_dir)

    rows: list[dict[str, Any]] = []
    per_lang: dict[str, Any] = {}
    translate_s = render_s = 0.0
    for lang in truth["languages"]:
        target = "en" if lang == "pt-BR" else "pt-BR"
        style = "pt-BR-v9" if target == "pt-BR" else None
        project = args.out / lang
        options = pj.ProjectOptions(target_language=target, source_language=lang,
                                    style_id=style,
                                    ocr_profile="korean" if lang == "ko" else "auto")  # fmt: skip
        t0 = time.perf_counter()
        report = pj.run_project(args.work_dir / lang, project, options, config=AppConfig())
        t1 = time.perf_counter()
        render = rp.render_project(
            project,
            options=make_options(
                profile="pt-BR-v9" if target == "pt-BR" else "neutral", include_unreviewed=True
            ),
        )
        t2 = time.perf_counter()
        translate_s += t1 - t0
        render_s += t2 - t1
        pages = [p for p in truth["pages"] if p["lang"] == lang]
        lang_rows = evaluate_language(lang, pages, project)
        rows += lang_rows
        per_lang[lang] = {
            "target": target,
            "translation_failed": list(report.failed),
            "render_failed": list(render.failed),
            "page_states": dict(render.states),
            "coverage_official": coverage.compute(project)["total"],
        }
        print(f"{lang}: {len(pages)} páginas, {sum(r['drawn'] for r in lang_rows)}/"
              f"{len(lang_rows)} desenhados", flush=True)  # fmt: skip

    by = aggregate(rows)
    metrics: dict[str, Any] = {
        "schema": "mcp-translate-img/diverse-eval",
        "pages": len(truth["pages"]),
        "skipped_languages": truth["skipped_languages"],
        "total": _total(rows),
        "by": by,
        "changed_outside_authorized": sum(
            {(r["lang"], r["page"]): r["outside_changed"] for r in rows}.values()
        ),
        "originals_intact": _sha_tree(args.work_dir) == originals,
        "languages": per_lang,
        "seconds": {
            "generate": round(gen_s, 1),
            "translate": round(translate_s, 1),
            "render": round(render_s, 1),
        },
        "rows": rows,
    }
    (args.out / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1),
                                           encoding="utf-8")  # fmt: skip
    summary = markdown(metrics)
    (args.out / "resumo.md").write_text(summary, encoding="utf-8")
    print(summary)
    ok = metrics["changed_outside_authorized"] == 0 and metrics["originals_intact"]
    return 0 if ok else 1


def report_only(work: Path, out: Path) -> int:
    """Refaz as métricas a partir do gabarito e dos projetos de uma execução anterior."""
    previous = json.loads((out / "metrics.json").read_text("utf-8"))
    truth = json.loads((out / "gabarito.json").read_text("utf-8"))
    rows: list[dict[str, Any]] = []
    for lang in truth["languages"]:
        pages = [p for p in truth["pages"] if p["lang"] == lang]
        rows += evaluate_language(lang, pages, out / lang)
        previous["languages"][lang]["coverage_official"] = coverage.compute(out / lang)["total"]
    previous.update(total=_total(rows), by=aggregate(rows), rows=rows)
    (out / "metrics.json").write_text(json.dumps(previous, ensure_ascii=False, indent=1),
                                      encoding="utf-8")  # fmt: skip
    summary = markdown(previous)
    (out / "resumo.md").write_text(summary, encoding="utf-8")
    print(summary)
    return 0


def _total(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return aggregate([{**r, "standard": "all"} for r in rows])["standard"]["all"]


if __name__ == "__main__":
    sys.exit(main())
