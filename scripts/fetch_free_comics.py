"""F4-02: baixa quadrinhos reais de licença livre para avaliação local.

Uso::

    python scripts/fetch_free_comics.py --dest D:/dados/quadrinhos-livres

* A lista de arquivos é fixa (`evaluation/free_comics.json`): endereço, tamanho
  e SHA-256 de cada arquivo, mais licença e atribuição. Arquivo com tamanho ou
  SHA-256 diferente é recusado e apagado.
* As imagens ficam **fora do Git**, na pasta indicada (regra 19). O repositório
  guarda só a lista.
* ``--update-manifest`` só é usado por quem mantém a lista: baixa os arquivos
  dos episódios listados e grava os SHA-256 encontrados (confiança no primeiro
  uso, registrada no relatório).

Obra usada: *Pepper&Carrot*, de David Revoy, licença CC-BY 4.0
(https://www.peppercarrot.com/en/license/index.html). Para cada página há a
versão em inglês (entrada), a tradução humana em português (referência) e a
arte sem texto (``gfx``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "evaluation" / "free_comics.json"
USER_AGENT = "mcp-translate-img-eval/1.0"
MAX_BYTES = 8 * 2**20


def _get(url: str) -> bytes:
    if not url.startswith("https://www.peppercarrot.com/"):
        raise ValueError(f"endereço fora da lista permitida: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:  # https fixo, conferido acima
        data: bytes = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"arquivo maior que {MAX_BYTES} bytes: {url}")
    return data


def _plan(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    files = []
    base = manifest["base_url"]
    for episode in manifest["episodes"]:
        for page in episode["pages"]:
            for variant, (folder, prefix) in manifest["variants"].items():
                code = f"E{episode['number']:02d}P{page:02d}"
                name = f"{prefix}_Pepper-and-Carrot_by-David-Revoy_{code}.jpg"
                files.append({
                    "episode": episode["slug"], "variant": variant, "page": page,
                    "url": f"{base}/{episode['slug']}/{folder}{name}",
                    "path": f"{episode['slug']}/{variant}/P{page:02d}.jpg",
                })  # fmt: skip
    return files


def fetch(dest: Path, update: bool = False) -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    known = {f["path"]: f for f in manifest.get("files", [])}
    files = _plan(manifest)
    recorded = []
    for item in files:
        target = dest / item["path"]
        expected = known.get(item["path"])
        if target.exists() and expected and _sha(target.read_bytes()) == expected["sha256"]:
            recorded.append(expected)
            continue
        if expected is None and not update:
            print(f"fora da lista fixa: {item['path']}", file=sys.stderr)
            return 2
        data = _get(item["url"])
        digest = _sha(data)
        if expected is not None and (digest != expected["sha256"] or len(data) != expected["size"]):
            print(f"SHA-256 ou tamanho diferente, recusado: {item['url']}", file=sys.stderr)
            return 1
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        recorded.append({"path": item["path"], "url": item["url"], "size": len(data),
                         "sha256": digest})  # fmt: skip
        print(f"ok {item['path']} ({len(data)} B)")
    if update:
        manifest["files"] = recorded
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n",
                            encoding="utf-8")  # fmt: skip
    (dest / "ATRIBUICAO.txt").write_text(manifest["attribution"] + "\n", encoding="utf-8")
    print(f"{len(recorded)} arquivos conferidos em {dest}")
    return 0


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dest", type=Path, required=True, help="pasta fora do repositório")
    parser.add_argument("--update-manifest", action="store_true")
    args = parser.parse_args()
    dest = args.dest.resolve()
    if dest == ROOT or (ROOT in dest.parents and "M-teste" not in dest.parts):
        print("use uma pasta fora do repositório (ou dentro de M-teste/, ignorada)",
              file=sys.stderr)  # fmt: skip
        return 2
    return fetch(dest, args.update_manifest)


if __name__ == "__main__":
    sys.exit(main())
