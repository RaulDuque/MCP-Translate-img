"""Avaliação das rotas de espanhol (Fase 4): en↔es, es↔pt e es→pt-BR.

Uso (raiz do repositório, com os pacotes preparados)::

    python scripts/eval_spanish.py --out C:/tmp/eval-es.json

Falas curtas no estilo de quadrinhos, com referências escritas pelo
desenvolvedor (não são tradução profissional nem avaliação de falante nativo).
Mede chrF (automático), tempo e rota usada. Offline; nada é enviado para fora.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_phase3 import chrf  # noqa: E402

from mcp_translate_img.translation.argos import ArgosTranslationProvider  # noqa: E402

#: (inglês, espanhol, português do Brasil)
LINES = [
    ("Nah, I'd win.", "No, yo ganaría.", "Não, eu ganharia."),
    ("Who are you?", "¿Quién eres?", "Quem é você?"),
    ("Wait for me!", "¡Espérame!", "Espere por mim!"),
    ("I will not give up.", "No me rendiré.", "Eu não vou desistir."),
    ("Where is the key?", "¿Dónde está la llave?", "Onde está a chave?"),
    ("Thank you.", "Gracias.", "Obrigado."),
    ("Let's go home.", "Vamos a casa.", "Vamos para casa."),
    ("It is too late.", "Es demasiado tarde.", "É tarde demais."),
    ("The city never sleeps.", "La ciudad nunca duerme.", "A cidade nunca dorme."),
    ("Run!", "¡Corre!", "Corra!"),
]
COLUMN = {"en": 0, "es": 1, "pt": 2, "pt-BR": 2}
ROUTES = [("en", "es"), ("es", "en"), ("es", "pt"), ("es", "pt-BR"), ("pt-BR", "es")]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    provider = ArgosTranslationProvider()
    results = []
    for source, target in ROUTES:
        texts = [row[COLUMN[source]] for row in LINES]
        refs = [row[COLUMN[target]] for row in LINES]
        route = provider.route(source, target)
        started = time.perf_counter()
        out = provider.translate_texts(texts, source, target)
        seconds = time.perf_counter() - started
        scores = [chrf(h, r) for h, r in zip(out, refs, strict=True)]
        results.append({
            "route": f"{source}→{target}",
            "packages": route,
            "seconds": round(seconds, 2),
            "mean_chrf": round(sum(scores) / len(scores), 1),
            "lines": [{"source": s, "output": o, "reference": r, "chrf": round(c, 1)}
                      for s, o, r, c in zip(texts, out, refs, scores, strict=True)],
        })  # fmt: skip
        print(f"{source}→{target} via {route}: chrF {results[-1]['mean_chrf']} ({seconds:.2f}s)")
        for line in results[-1]["lines"]:
            print(f"   {line['source']!r} → {line['output']!r} (ref {line['reference']!r})")
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
