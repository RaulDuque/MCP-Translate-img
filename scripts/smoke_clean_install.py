"""Smoke test de instalação limpa: rode com o Python do venv onde o wheel foi instalado.

    python smoke_clean_install.py --workdir /tmp/smoke

Usa apenas o pacote instalado (não o checkout). Passos: prepara os modelos
``multi`` **sem rede** (cópia do wheel rapidocr), gera uma imagem própria com
a fonte embutida do Pillow, roda ``translate-img analyze`` e confere o texto,
o JSON e a preservação do original; traduz (simulado) e renderiza com as fontes
e perfis embutidos no wheel (Fase 4).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

EXPECTED = "HELLO WORLD FROM THE SMOKE TEST"


def run(*args: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "mcp_translate_img", *args]
    print("$ translate-img", " ".join(args), flush=True)
    # Força UTF-8 no processo filho: no Windows do CI o console usa cp1252.
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    print(result.stdout.strip())
    if result.stderr.strip():
        print(result.stderr.strip(), file=sys.stderr)
    if result.returncode != 0:
        raise SystemExit(f"falhou com código {result.returncode}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workdir", type=Path, required=True)
    args = parser.parse_args()
    work: Path = args.workdir
    if work.exists():
        shutil.rmtree(work)
    (work / "in").mkdir(parents=True)

    import mcp_translate_img

    pkg = Path(mcp_translate_img.__file__).resolve()
    print(f"pacote em: {pkg}")
    if (Path.cwd() / "src" / "mcp_translate_img").exists():
        raise SystemExit("execute fora do checkout para testar o wheel instalado")

    run("--version")
    models = work / "models"
    run("models", "prepare", "--offline", "--models-dir", str(models))

    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1100, 260), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 90), EXPECTED, font=ImageFont.load_default(size=52), fill="black")
    source = work / "in" / "smoke.png"
    image.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()

    out = work / "out"
    run("analyze", str(source), "--output", str(out), "--models-dir", str(models), "--json")
    data = json.loads((out / "analysis.json").read_text(encoding="utf-8"))
    groups = data["images"][0]["groups"]
    text = " ".join(g["text_joined"] for g in groups).upper()
    print(f"texto reconhecido: {text!r}")
    if text.replace(" ", "") != EXPECTED.replace(" ", ""):
        raise SystemExit(f"texto inesperado: {text!r}")
    if data["images"][0]["language"]["language"] != "en":
        raise SystemExit(f"idioma inesperado: {data['images'][0]['language']}")
    if hashlib.sha256(source.read_bytes()).hexdigest() != before:
        raise SystemExit("o original foi alterado!")
    # Fase 3: o comando translate e o perfil v9 embutido funcionam a partir do wheel
    # (provedor simulado: sem pacotes de tradução no ambiente limpo).
    translated = work / "translated"
    run("translate", str(out / "analysis.json"), "--to", "pt-BR", "--provider", "mock",
        "--style", "pt-BR-v9", "--output", str(translated))  # fmt: skip
    result = json.loads((translated / "translation.json").read_text(encoding="utf-8"))
    if result["summary"]["units"] < 1 or not (translated / "translation.script.txt").is_file():
        raise SystemExit(f"tradução simulada inesperada: {result['summary']}")
    # Fase 4: renderização a partir do wheel (fontes e perfis embutidos). A tradução
    # simulada fica pendente de revisão; --include-unreviewed a desenha sinalizada.
    rendered = work / "rendered"
    run("render", str(source), "--translation", str(translated / "translation.json"),
        "--output", str(rendered), "--profile", "pt-BR-v9", "--include-unreviewed",
        "--layers", "compare", "--json")  # fmt: skip
    doc = json.loads((rendered / "smoke.render.json").read_text(encoding="utf-8"))
    # O texto simulado tem "→" (fora das fontes embutidas): com fonte do sistema a
    # unidade é desenhada (review); sem ela, fica preservada (missing_glyphs).
    if doc["check"]["changed_outside_authorized"] != 0 or doc["state"] not in (
        "review", "preserved",
    ):  # fmt: skip
        raise SystemExit(f"renderização inesperada: {doc['state']} {doc['check']}")
    from mcp_translate_img.render.fonts import FontManager
    from mcp_translate_img.render.profile import load_profile

    fonts = FontManager()
    for font_id in ("comic-neue-bold", "comic-neue-regular", "bangers", "noto-sans"):
        if fonts.resolve(font_id).origin != "bundled":
            raise SystemExit(f"fonte embutida ausente no wheel: {font_id}")
    load_profile("pt-BR-v9")
    load_profile("neutral")
    run("render", "--validate", str(rendered / "smoke.render.json"))
    if hashlib.sha256(source.read_bytes()).hexdigest() != before:
        raise SystemExit("o original foi alterado!")
    ocr = data["engine"]["ocr"]
    ocr = ocr.get("primary", ocr)  # perfil "auto" (padrão) descreve o leitor principal
    print("smoke test OK:", ocr["rapidocr_version"], data["tool"]["version"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
